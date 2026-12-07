"""Measure candidate styles without assigning slide or branding roles."""

from collections import Counter, defaultdict
from pathlib import Path
from statistics import median
import re
import sys

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import (InputError, arg_parser, clipped_area, color_value, is_east_asian, painted_shapes,
                     read_structure, run_cli, shape_texts, slide_shapes, stage_outputs, text_runs, write_json)
from _text import TITLE_TYPES


REF_WIDTH = 13.333
BIG_PT = 30
NOTE_NAME = re.compile(r"footer|page.?num|footnote|citation|caption|chrome:|表头|注释|页码|页脚|图注|出处", re.I)
BACK_MATTER = re.compile(r"^(?:致谢|谢谢(?:观看|聆听)?|感谢(?:观看|聆听)|thanks|thank you)[ !！。]*$", re.I)
AGENDA = re.compile(r"^(?:目录(?:\s+(?:contents|agenda))?|大纲|contents|agenda|table of contents)$", re.I)


def characters(phrase):
    return sum(not char.isspace() for char in phrase)


def role_candidates(structure):
    """Suggest title and body locations. Keep their evidence separate from all-run stats."""
    height = structure["size_in"]["height"]
    scale = REF_WIDTH / structure["size_in"]["width"]
    result = {}
    locations = defaultdict(set)
    for slide in structure["slides"]:
        page = slide["index"]
        entries = []
        for shape in slide_shapes(slide):
            block, box = shape.get("text"), shape["box_in"]
            if not block or not box or not block["text"].strip():
                continue
            ph = (shape["placeholder"] or {}).get("type")
            if ph in ("ftr", "sldNum", "dt", "hdr") or NOTE_NAME.search(shape["name"]) or box[1] >= height * 0.9:
                continue
            value = block["text"].strip()
            position = (*[round(elem, 2) for elem in box], value)
            locations[position].add(page)
            size = max((run["effective_size_pt"] for run in text_runs(block) if run["effective_size_pt"]), default=None)
            entries.append((shape, value, ph, box, size, position))
        named = [entry for entry in entries if entry[2] in TITLE_TYPES]
        upper = [entry for entry in entries if 0 <= entry[3][1] < height * 0.31 and
                 entry[4] and any(char.isalpha() for char in entry[1])]
        display = any(entry[4] and entry[4] * scale >= 36 and characters(entry[1]) < 24 for entry in entries)
        if display:
            upper = [entry for entry in upper if entry[4] * scale >= 18]
        titles = named or sorted(upper, key=lambda entry: (-entry[4], entry[3][1]))[:1]
        if any(AGENDA.fullmatch(" ".join(entry[1].split())) for entry in titles):
            hint = "agenda_candidate"
        elif (page == 1 or slide.get("layout_type") in ("title", "secHead") or
              any(BACK_MATTER.fullmatch(entry[1]) for entry in entries) or
              (not titles and display)):
            hint = "cover_section_or_display_candidate"
        else:
            hint = "content_candidate"
        result[page] = {"page_hint": hint,
                        "titles": [{"shape_id": shape["overlay_id"], "size_pt": size, "box_in": box,
                                    "text": value[:140],
                                    "basis": "title_placeholder" if ph in TITLE_TYPES else "large_worded_text_in_header"}
                                   for shape, value, ph, box, size, _ in titles],
                        "entries": entries}
    for page in result.values():
        title_ids = {title["shape_id"] for title in page["titles"]}
        body = []
        for shape, value, ph, box, size, position in page.pop("entries"):
            if (page["page_hint"] != "content_candidate" or shape["overlay_id"] in title_ids
                    or not size or size * scale >= 28 or len(locations[position]) >= 3
                    or box[1] < height * 0.22 or not any(char.isalpha() for char in value)):
                continue
            if box[2] >= structure["size_in"]["width"] * 0.22 or ph in ("body", "obj") or "\n" in value:
                body.append(shape["overlay_id"])
        page["body_shapes"] = body
    return result


def page_edge_colors(directory, indexes):
    if not directory.is_dir():
        raise InputError(f"找不到页面图目录 {directory}")
    images = sorted(directory.glob("*.png"))
    if not images:
        raise InputError(f"{directory} 中没有 PNG 页面图")
    result = []
    for ordinal, path in enumerate(images, 1):
        with Image.open(path) as image:
            reduced = image.convert("RGB")
            reduced.thumbnail((300, 300))
            width, height = reduced.size
            dx, dy = max(1, width // 60), max(1, height // 60)
            pixels = reduced.load()
            edges = set(
                [(x, y) for x in (min(dx, width - 1), max(0, width - 1 - dx)) for y in range(0, height, dy)]
                + [(x, y) for y in (min(dy, height - 1), max(0, height - 1 - dy)) for x in range(0, width, dx)]
            )
            counts = Counter(pixels[x, y] for x, y in edges)
        bins = defaultdict(Counter)
        for rgb, count in counts.items():
            bins[tuple(channel // 12 for channel in rgb)][rgb] = count
        for cluster in sorted(bins.values(), key=lambda c: (-c.total(), c.most_common(1)[0][0]))[:3]:
            rgb, _ = cluster.most_common(1)[0]
            rgb = "".join(f"{channel:02X}" for channel in rgb)
            index = int(path.stem) if path.stem.isdecimal() else ordinal
            if index in indexes:
                result.append({"page": index, "hex": rgb, "samples": cluster.total(),
                               "fraction": round(cluster.total() / max(1, len(edges)), 4),
                               "source": "measured:渲染页四边内缩采样，按 RGB 邻近色合并"})
    return result


def size_bands(counts):
    """Group nearby values with a maximum band width of 2 normalized points."""
    groups = []
    for size in sorted(counts):
        if not groups or size - groups[-1][0] > 2:
            groups.append([])
        groups[-1].append(size)
    result = []
    for group in reversed(groups):
        weight = sum(counts[size] for size in group)
        result.append({"min_pt": group[0], "max_pt": group[-1],
                       "center_pt": round(sum(size * counts[size] for size in group) / weight, 3),
                       "characters": weight, "source": "measured:按字数加权，档内最大差 2 pt"})
    return result


def collect_color(bucket, color, amount, page):
    key = color_value(color)
    if key and amount > 0:
        bucket[key]["amount"] += amount
        bucket[key]["pages"].add(page)
        bucket[key]["origins"].add((color.get("raw") or {}).get("kind", "unknown"))


def color_rows(bucket, field, source):
    return [{"hex": key[0], "alpha": key[1], field: round(value["amount"], 3),
             "pages": sorted(value["pages"]), "declared_as": sorted(value["origins"]), "source": source}
            for key, value in sorted(bucket.items(), key=lambda entry: (-entry[1]["amount"], entry[0]))]


def fills(shape, width, height):
    box = shape["box_in"]
    fill = shape["fill"]
    if fill and fill["type"] == "solid":
        yield fill["color"], clipped_area(box, width, height)
    table = shape.get("table")
    if not table:
        return
    columns = table["column_widths_in"]
    rows = table["rows"]
    for row_index, row in enumerate(rows):
        for cell in row["cells"]:
            cell_fill = cell["fill"]
            if not cell_fill or cell_fill["type"] != "solid" or cell["h_merge"] or cell["v_merge"]:
                continue
            column = cell["column"] - 1
            w = sum(columns[column:column + cell["column_span"]])
            h = sum(item["height_in"] for item in rows[row_index:row_index + cell["row_span"]])
            x = (box or [0, 0])[0] + sum(columns[:column])
            y = (box or [0, 0])[1] + sum(item["height_in"] for item in rows[:row_index])
            yield cell_fill["color"], clipped_area((x, y, w, h), width, height)


def size_rows(counts, method):
    return [{"pt": value, "characters": count, "source": method}
            for value, count in sorted(counts.items(), reverse=True)]


def median_fact(values, source):
    return {"value": round(median(values), 3) if values else None,
            "samples": len(values), "source": source if values else "default"}


def spacing_samples(shapes, horizontal, gutters, lefts, width, height):
    proper = [shape for shape in shapes if shape["box_in"] and
              shape["box_in"][2] > 0 and shape["box_in"][3] > 0 and
              clipped_area(shape["box_in"], width, height) > 0 and
              shape["box_in"][2] < 0.95 * width]
    for first in proper:
        x, y, w, h = first["box_in"]
        lefts.append(max(0, x))
        right = []
        for other in proper:
            a, b, c, d = other["box_in"]
            gap = a - (x + w)
            if gap <= 0.01 or gap > width * 0.4:
                continue
            if abs(h - d) <= max(0.08, 0.15 * max(h, d)) and abs(y - b) <= 0.12:
                right.append(gap)
            if (first.get("text") or {}).get("text", "").strip() and (other.get("text") or {}).get("text", "").strip():
                overlap = min(y + h, b + d) - max(y, b)
                if overlap >= 0.6 * min(h, d):
                    gutters.append(gap)
        if right:
            horizontal.append(min(right))


def measure(structure, pages=None):
    width, height = structure["size_in"]["width"], structure["size_in"]["height"]
    factor = REF_WIDTH / width

    def make_bucket():
        return defaultdict(lambda: {"amount": 0, "pages": set(), "origins": set()})

    text_colors, fill_colors, outlines, backgrounds, series_colors = [make_bucket() for _ in range(5)]
    body_colors = make_bucket()
    fonts = defaultdict(lambda: {"chars": Counter(), "runs": Counter(), "sources": set()})
    role_fonts = defaultdict(Counter)
    role_sizes = defaultdict(Counter)
    line_heights = defaultdict(Counter)
    sizes = Counter()
    bold_runs, known_runs = Counter(), Counter()
    radius, strokes = Counter(), Counter()
    lefts, gaps, gutters, per_page, native_charts = [], [], [], [], []
    motion, shadows, autofit = [], [], []
    roles = role_candidates(structure)
    for slide in structure["slides"]:
        index = slide["index"]
        clues = roles[index]
        title_ids = {item["shape_id"] for item in clues["titles"]}
        body_ids = set(clues["body_shapes"])
        body_page = clues["page_hint"] == "content_candidate"
        local_sizes = Counter()
        background = slide["effective_background"]
        if background and background["type"] == "solid":
            collect_color(backgrounds, background["color"], 1, index)
        spacing_samples(list(slide_shapes(slide)), gaps, gutters, lefts, width, height)
        motion.append({"page": index, "transition": slide.get("transition"),
                       "animations": slide.get("animations")})
        for layer, shape in painted_shapes(structure, slide):
            number = shape["overlay_id"]
            location = {"page": index, "scope": layer, "shape": number}
            shadow = shape.get("effects") or {}
            if shadow.get("shadows") or (shadow.get("theme_reference") or {}).get("shadows"):
                shadows.append({**location, **shadow})
            role = ("title" if body_page and number in title_ids else "body" if number in body_ids else "other"
                    ) if layer == "slide" else "other"
            for color, area in fills(shape, width, height):
                collect_color(fill_colors, color, area, index)
            if shape.get("radius_in") is not None:
                radius[shape["radius_in"]] += 1
            line = shape["line"]
            if line and (line["fill"] or {}).get("type") not in ("none", None):
                collect_color(outlines, line["fill"].get("color"), 1, index)
                if line["width_in"] is not None:
                    strokes[(line["width_in"], line["width_pt"])] += 1
            for block in shape_texts(shape):
                frame = block["frame"]
                if block["text"].strip() and frame["autofit"] in ("normAutofit", "spAutoFit"):
                    autofit.append({**location, "mode": frame["autofit"], "font_scale": frame["font_scale"],
                                    "font_scale_declared": frame.get("font_scale_declared"),
                                    "line_spacing_reduction": frame.get("line_spacing_reduction")})
                for p in block["paragraphs"]:
                    if p["text"].strip():
                        line = p["line_spacing"] or {"undefined": None}
                        unit, value = next(iter(line.items()))
                        line_source = (p.get("line_spacing_source") or {}).get("layer", "未声明或旧结构")
                        if unit == "pt":
                            value = round(value * factor, 3)
                        line_heights[role][(unit, value, line_source)] += 1
                for run in text_runs(block):
                    chars = [char for char in run["text"] if not char.isspace()]
                    east = sum(is_east_asian(char) for char in chars)
                    collect_color(text_colors, run["color"], len(chars), index)
                    if role == "body":
                        collect_color(body_colors, run["color"], len(chars), index)
                    pt = run["effective_size_pt"]
                    normalized = round(pt * factor, 3) if pt else None
                    bucket = "30_pt_or_more" if normalized and normalized >= BIG_PT else "under_30_pt" if normalized else "unknown"
                    for slot, count in (("latin", len(chars) - east), ("ea", east)):
                        if run[slot] and count:
                            entry = fonts[(slot, run[slot])]
                            entry["chars"][bucket] += count
                            entry["runs"][bucket] += 1
                            entry["sources"].add(run["font_sources"][slot]["layer"])
                            role_fonts[role][(slot, run[slot])] += count
                    if normalized:
                        local_sizes[normalized] += len(chars)
                        role_sizes[role][normalized] += len(chars)
                        known_runs[bucket] += 1
                        bold_runs[bucket] += int(run["bold"])
            if shape.get("chart"):
                chart = shape["chart"]
                for plot in chart.get("plots", []):
                    for series in plot["series"]:
                        collect_color(series_colors, series["color"], 1, index)
                        for item in series["point_colors"]:
                            collect_color(series_colors, item["color"], 1, index)
                native_charts.append({"page": index, "shape": shape["overlay_id"], "types": chart.get("types", []),
                                      "axes": chart.get("axes", []), "source": "measured:原生图表轴和网格 XML"})
        sizes.update(local_sizes)
        per_page.append({"page": index, "max_pt": max(local_sizes, default=None),
                         "mode_pt": min(local_sizes, key=lambda key: (-local_sizes[key], key)) if local_sizes else None,
                         "source": "measured:本页文字片段有效字号及实际字数"})
    theme_values = []
    theme_fonts = []
    seen_themes = set()
    for theme in [structure["theme"], *(parent["theme"] for parent in
                                         structure["masters"] + structure["layouts"] + structure["slides"]
                                         if "theme" in parent)]:
        if theme["part"] in seen_themes:
            continue
        seen_themes.add(theme["part"])
        theme_values.extend({"slot": slot, "hex": value, "part": theme["part"], "source": "theme"}
                            for slot, value in theme["colors"].items() if value)
        theme_fonts.extend({"family": family, **typefaces, "source": "theme"}
                           for family, typefaces in theme["fonts"].items())
    edges = page_edge_colors(pages, {s["index"] for s in structure["slides"]}) if pages else []
    lefts.sort()
    return {
        "schema": "ppt-lapian/style-candidates/0.2", "file": structure["file"],
        "colors": {
            "theme": theme_values, "text": color_rows(text_colors, "characters", "measured:片段按非空白字符数"),
            "body_text_candidates": color_rows(body_colors, "characters", "measured:排除标题、页脚和重复框后的段落候选"),
            "fills": color_rows(fill_colors, "area_in2", "measured:纯色区域的页内外接框面积，重叠各计"),
            "lines": color_rows(outlines, "objects", "measured:含实线颜色的形状次数"),
            "backgrounds": color_rows(backgrounds, "occurrences", "measured:页的有效纯色背景声明"),
            "chart_series": color_rows(series_colors, "occurrences", "measured:原生图表系列及数据点的显式配色"),
            "page_edges": edges,
        },
        "fonts": {"theme": theme_fonts, "used": [
            {"slot": key[0], "name": key[1], "characters": value["chars"].total(),
             "characters_by_size": value["chars"], "runs_by_size": value["runs"],
             "inheritance_layers": sorted(value["sources"]),
             "source": "measured:区分东亚和西文字符，按归一化 30 pt 阈值统计，不分角色"}
            for key, value in sorted(fonts.items(), key=lambda row: (-row[1]["chars"].total(), row[0]))
        ], "by_role_candidate": {role: [{"slot": slot, "name": name, "characters": count}
                                         for (slot, name), count in role_fonts[role].most_common()]
                                  for role in ("title", "body", "other")}},
        "sizes": {
            "reference_width_in": REF_WIDTH, "scale": round(factor, 6),
            "distribution": size_rows(sizes, "measured:字数加权，按原页宽换算到 13.333 英寸"),
            "bands": size_bands(sizes), "per_page": per_page,
            "median_page_max_pt": median_fact([row["max_pt"] for row in per_page if row["max_pt"]],
                                             "measured:各页最大字号的中位数"),
            "median_page_mode_pt": median_fact([row["mode_pt"] for row in per_page if row["mode_pt"]],
                                              "measured:各页占字符最多字号的中位数"),
            "by_role_candidate": {role: size_rows(role_sizes[role], "measured:候选角色内按字数加权")
                                  for role in ("title", "body", "other")},
        },
        "role_candidates": [{"page": page, **clues} for page, clues in roles.items()],
        "line_height": {role: [{"unit": unit, "value": value, "source_layer": layer, "paragraphs": count}
                               for (unit, value, layer), count in line_heights[role].most_common()]
                        for role in ("title", "body", "other")},
        "autofit": autofit,
        "shadows": shadows,
        "motion": motion,
        "weight": [{"size_class": key, "runs": count, "bold_runs": bold_runs[key],
                    "bold_share": round(bold_runs[key] / count, 4), "source": "measured:已知字号的片段"}
                   for key, count in sorted(known_runs.items())],
        "spacing": {
            "left_edge_p05_in": {"value": lefts[int((len(lefts) - 1) * 0.05)] if lefts else None,
                                 "source": "measured:页内形状左缘的第 5 百分位" if lefts else "default"},
            "sibling_gap_in": median_fact(gaps, "measured:同顶且相近高度的最近右侧形状间距"),
            "text_gutter_in": median_fact(gutters, "measured:上下显著重叠的并排文本框水平间距"),
        },
        "radius": [{"radius_in": value, "objects": count, "source": "measured:roundRect 调整值乘短边"}
                   for value, count in radius.most_common()],
        "stroke": [{"width_in": value[0], "width_pt": value[1], "objects": count,
                    "source": "measured:可见轮廓和连接线声明的线宽"} for value, count in strokes.most_common()],
        "native_charts": native_charts,
    }


def main(args):
    candidates = measure(read_structure(args.input), args.pages)
    with stage_outputs(args.out, ("style_candidates.json",)) as folder:
        write_json(folder / "style_candidates.json", candidates)


if __name__ == "__main__":
    parser = arg_parser("量颜色、字体、字号、轮廓和间距候选及用量。", "read_pptx.py 生成的 structure.json")
    parser.add_argument("--pages", type=Path, metavar="目录", help="render_pages.py 生成的逐页 PNG 目录，用于采样页边。")
    sys.exit(run_cli(parser, main))
