"""Report measurable differences and review candidates in a presentation."""

from collections import Counter
import colorsys
import math
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import (SAMPLE_TEXT, arg_parser, clipped_area, color_value, is_east_asian, read_structure, run_cli,
                     shape_texts, slide_shapes, stage_outputs, text_runs, write_json)
from _overlap import estimated_width, points_for, text_backgrounds
from measure_style import role_candidates, size_bands


CHART_NAME = re.compile(
    r"\bchart\b|\b(?:bar|line|pie|scatter)\s+(?:chart|graph|plot)\b|"
    r"图表|折线图|柱状图|条形图|饼图|散点图|组合图|直方图",
    re.I,
)
CAPTION = re.compile(r"^\s*(?:图\s*\d+|Figure\s*\d+|Chart\s*\d+)\b", re.I)
NEAR_EDGE = 0.3


def estimated_overflow(shape):
    block = shape.get("text")
    if not block or not block["text"].strip() or not shape["extent_in"] or block["text"].strip() in "“”‘’「」『』":
        return None
    frame = block["frame"]
    if frame["direction"] != "horz" or frame["columns"] != 1:
        return None
    margins = frame["margins_in"]
    width, height = shape["extent_in"]
    usable_width = max(1, (width - margins["left"] - margins["right"]) * 72)
    usable_height = max(0, (height - margins["top"] - margins["bottom"]) * 72)
    need_height, longest = 0.0, 0.0
    fully_measured = True
    for paragraph in block["paragraphs"]:
        if not paragraph["text"].strip():
            continue
        width_pt = max(1, usable_width - 72 * (paragraph["margin_left_in"] + paragraph["margin_right_in"]))
        runs = list(text_runs({"paragraphs": [paragraph]}))
        sizes = [item["effective_size_pt"] for item in runs if item["effective_size_pt"]]
        fully_measured = fully_measured and len(runs) == len(sizes)
        pt = max(sizes, default=18.0)
        lines = paragraph["text"].split("\n")
        widths = [estimated_width(text, pt) for text in lines]
        longest = max(longest, max(widths) + usable_width - width_pt)
        line_count = len(lines)
        if frame["wrap"] != "none":
            line_count = sum(max(1, math.ceil(value / width_pt)) for value in widths)
        need_height += (
            line_count * points_for(paragraph["line_spacing"], pt, pt * 1.2)
            + points_for(paragraph["space_before"], pt) + points_for(paragraph["space_after"], pt)
        )
    horizontal = frame["wrap"] == "none" and longest > usable_width * 1.02
    vertical = need_height > usable_height * 1.02
    if horizontal or vertical:
        return {"width_needed_pt": round(longest, 2) if horizontal else None,
                "width_available_pt": round(usable_width, 2),
                "height_needed_pt": round(need_height, 2), "height_available_pt": round(usable_height, 2),
                "horizontal": horizontal, "vertical": vertical, "fonts_resolved": fully_measured,
                "autofit": frame["autofit"],
                "method": "中文按 1em，西文按 0.52em，估计每段行数及行高。未应用字体字宽和实际换行。"}
    return None


def picture_chart_hint(shape, shapes):
    labels = " ".join(value for value in (shape["name"], shape["description"], shape["title"]) if value)
    if CHART_NAME.search(labels):
        return {"basis": "picture_metadata", "evidence": labels}
    if not shape["box_in"]:
        return None
    x, y, w, h = shape["box_in"]
    for neighbor in shapes:
        if not neighbor.get("text") or not neighbor["box_in"]:
            continue
        text = neighbor["text"]["text"]
        if not CAPTION.search(text):
            continue
        nx, ny, nw, nh = neighbor["box_in"]
        gap = min(abs(ny - y - h), abs(y - ny - nh))
        if gap < 0.35 and min(nx + nw, x + w) > max(nx, x):
            return {"basis": "nearby_caption", "evidence": text[:140], "caption_shape": neighbor["overlay_id"]}
    return None


def saturated(hex_color):
    channels = tuple(int(hex_color[i:i + 2], 16) / 255 for i in (0, 2, 4))
    _, light, saturation = colorsys.rgb_to_hls(*channels)
    return saturation >= 0.5 and 0.18 <= light <= 0.9 and max(channels) >= 0.42


def decoration_edge(shape, distances, width, height, drawing_groups, has_text):
    if has_text or shape["kind"] not in ("shape", "picture", "line"):
        return False
    _, _, w, h = shape["box_in"]
    if (w >= 0.95 * width or h >= 0.95 * height) and clipped_area(shape["box_in"], width, height) > 0:
        return True
    if any(group in drawing_groups for group in shape.get("group_path", ())):
        return True
    # A filled primitive visibly cut at the page edge is commonly artwork.
    return (min(distances.values()) <= 0.002 and shape["kind"] == "shape" and
            (shape["fill"] or {}).get("type") not in (None, "none") and (w > 0.2 or h > 0.2))


def merge_findings(findings):
    merged = {}
    for row in findings:
        kind = row["kind"]
        position = tuple(round(value, 2) for value in (row.get("box_in") or ()))
        identity = kind, row.get("scope", "slide"), row["shape_name"], position
        if kind == "sample_text_candidate":
            identity += (tuple(row["matches"]),)
        elif kind == "text_under_10_pt":
            identity += (tuple(sorted(row["sizes_pt"])),)
        elif kind == "text_shape_overlap":
            other = row["other_shape"]
            identity += (other["scope"], other["name"], tuple(round(v, 2) for v in other["box_in"]),
                         row["other_in_front"])
        elif kind == "low_text_contrast":
            identity = (kind, row["foreground_hex"], row["background_hex"], row["minimum"])
        elif kind == "estimated_text_overflow":
            identity += (row["horizontal"], row["vertical"])
        group = merged.setdefault(identity, {**row, "pages": [], "occurrences": []})
        if row["page"] not in group["pages"]:
            group["pages"].append(row["page"])
        group["occurrences"].append({key: row[key] for key in
                                     ("page", "shape_id", "shape_name", "scope", "text", "text_shape", "other_shape",
                                      "characters", "sizes_pt", "matches", "box_in", "background_layers",
                                      "intersection_in", "basis") if key in row})
    return list(merged.values())


def check(structure):
    width, height = structure["size_in"]["width"], structure["size_in"]["height"]
    findings, page_facts = [], []
    contrasts = {}
    unresolved = []
    edge_exceptions = Counter()
    role_evidence = role_candidates(structure)
    sizes, colors, font_names = Counter(), set(), set()
    for slide in structure["slides"]:
        page = slide["index"]
        shapes = list(slide_shapes(slide))
        groups_with_text = {group for shape in shapes if any(b["text"].strip() for b in shape_texts(shape))
                            for group in shape["group_path"]}
        drawing_groups = {shape["id"] for shape in slide["shapes"]
                          if shape["kind"] == "group" and shape["id"] not in groups_with_text and shape["box_in"] and
                          clipped_area(shape["box_in"], width, height) < math.prod(shape["box_in"][2:]) - 0.01}
        empty = []
        for shape in shapes:
            location = {"page": page, "shape_id": shape["overlay_id"], "shape_name": shape["name"]}

            def issue(kind, **evidence):
                findings.append({**location, "kind": kind, **evidence})

            bounds = shape["box_in"]
            if bounds:
                x, y, w, h = bounds
                distances = {"left": round(x, 3), "top": round(y, 3),
                             "right": round(width - x - w, 3), "bottom": round(height - y - h, 3)}
                beyond = {key: value for key, value in distances.items() if value < -0.002}
                close = {key: value for key, value in distances.items() if -0.002 <= value < NEAR_EDGE}
                if beyond or close:
                    has_text = any(block["text"].strip() for block in shape_texts(shape))
                    if decoration_edge(shape, distances, width, height, drawing_groups, has_text):
                        edge_exceptions["outside_page" if beyond else "near_page_edge"] += 1
                    else:
                        if beyond:
                            issue("outside_page", box_in=bounds, signed_distances_in=beyond)
                        if close and not beyond:
                            issue("near_page_edge", box_in=bounds, signed_distances_in=close, threshold_in=NEAR_EDGE)
            text = shape.get("text")
            if shape["kind"] == "placeholder" and (not text or not text["text"].strip()):
                empty.append(shape["overlay_id"])
            overflow = estimated_overflow(shape)
            if overflow:
                issue("estimated_text_overflow", box_in=bounds, **overflow)
            small = Counter()
            for block in shape_texts(shape):
                matches = sorted({match.group() for match in SAMPLE_TEXT.finditer(block["text"])})
                if matches:
                    issue("sample_text_candidate", box_in=bounds, matches=matches)
                for run in text_runs(block):
                    chars = [char for char in run["text"] if not char.isspace()]
                    size = run["effective_size_pt"]
                    if size:
                        if chars:
                            sizes[round(size, 3)] += len(chars)
                        if size < 10:
                            small[size] += len(chars)
                    for slot, actual in (("latin", any(not is_east_asian(c) for c in chars)),
                                         ("ea", any(is_east_asian(c) for c in chars))):
                        if actual and run[slot]:
                            font_names.add(run[slot])
                    color = color_value(run["color"])
                    if color and color[1] > 0:
                        colors.add(color[0])
            if small:
                issue("text_under_10_pt", box_in=bounds, sizes_pt=dict(small), characters=small.total())
            for paint in (shape["fill"], (shape["line"] or {}).get("fill")):
                color = color_value((paint or {}).get("color"))
                if color and color[1] > 0:
                    colors.add(color[0])
            if shape.get("chart"):
                for plot in shape["chart"].get("plots", []):
                    for series in plot["series"]:
                        paint = color_value(series["color"])
                        if paint:
                            colors.add(paint[0])
            picture = shape.get("picture")
            if picture:
                if picture["aspect_changed"]:
                    issue("picture_aspect_changed", box_in=bounds, box_aspect=picture["box_aspect"],
                          crop_aspect=picture["crop_aspect"])
                hint = picture_chart_hint(shape, shapes)
                if hint:
                    issue("chart_image_candidate", box_in=bounds, **hint)
        pairs, overlaps, missing = text_backgrounds(structure, slide)
        if missing:
            unresolved.append({"page": page, "counts": dict(missing)})
        for pair in pairs:
            key = tuple(pair[name] for name in ("foreground_hex", "background_hex", "minimum", "foreground_declared_hex",
                                                "foreground_alpha"))
            focus = pair["text_shape"]
            group = contrasts.setdefault(key, {name: pair[name] for name in
                                               ("foreground_hex", "background_hex", "minimum", "ratio", "passes",
                                                "foreground_declared_hex", "foreground_alpha")})
            evidence = {name: pair[name] for name in ("text_shape", "background_layers", "text", "ink_samples")}
            group.setdefault("occurrences", []).append({"page": page, **evidence})
            if not pair["passes"]:
                findings.append({"kind": "low_text_contrast", "page": page, "shape_id": focus["shape"],
                                 "shape_name": focus["name"], "scope": focus["scope"], "box_in": focus["box_in"], **pair})
        for hit in overlaps:
            focus = hit["text_shape"]
            findings.append({"kind": "text_shape_overlap", "page": page, "shape_id": focus["shape"],
                             "shape_name": focus["name"], "scope": focus["scope"], "box_in": focus["box_in"], **hit})
        role_page = role_evidence[page]
        page_facts.append({"page": page, "hidden": slide["hidden"], "page_hint": role_page["page_hint"],
                           "title_candidates": role_page["titles"], "empty_placeholders": empty})
    grouped = merge_findings(findings)
    visible_colors = sorted(hex_color for hex_color in colors if saturated(hex_color))
    return {
        "schema": "ppt-lapian/consistency/0.2", "file": structure["file"],
        "font_names": sorted(font_names), "font_count": len(font_names), "saturated_colors": visible_colors,
        "saturated_color_count": len(visible_colors), "size_bands": size_bands(sizes), "pages": page_facts,
        "candidate_counts": Counter(row["kind"] for row in grouped), "issues": grouped,
        "distinct_candidates": len(grouped), "candidate_occurrences": len(findings),
        "edge_exceptions": dict(edge_exceptions), "text_contrast": list(contrasts.values()),
        "contrast_unresolved": unresolved,
        "scope_note": "按文字行、填充和堆叠位置估算纯色对比与碰撞。图片、渐变、未知底色和精确字形需看图复核。",
    }


def main(args):
    findings = check(read_structure(args.input))
    with stage_outputs(args.out, ("issues.json",)) as folder:
        write_json(folder / "issues.json", findings)


if __name__ == "__main__":
    sys.exit(run_cli(arg_parser("列出对齐、越界、字号、占位符和图片比例的核对候选。",
                                "read_pptx.py 生成的 structure.json"), main))
