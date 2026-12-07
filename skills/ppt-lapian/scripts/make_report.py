#!/usr/bin/env python3
"""Build an offline style-pack report with optional opaque redaction of images."""

from argparse import ArgumentTypeError
from collections import defaultdict
from html import escape
import json
import math
from pathlib import Path
import re
import sys
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent))

from PIL import Image, ImageDraw

from _common import HEX, InputError, contrast, json_file
from _lapian import Parser, atomic_text, image_pages, output_lock, page_number, page_tag, region_arg, run
from _lapian_images import CANVAS, FONT_CROP_INFO, checked_region, fitted_region, load_rgb, normalize
from _style_html import css_entries


FLOOR = {"title": 28, "body": 14, "body_on_stage": 18, "footnote": 10, "label": 10.5}
MASK_COLOR = "#292D34"
PANELS = ("original", "sample", "overlay", "difference")
DASH = "—"
MISSING = "未填"
REPORT_IMAGE = re.compile(r"p\d{2,}-(?:thumb\.png|detail\.jpg|compare\.png|font-\d+\.png)")
FONT_TOKEN = re.compile(r"var\(\s*--f-([-\w]+)")
SIZE_TOKEN = re.compile(r"var\(\s*--s-([-\w]+)")
CSS = """
:root{color:#20242b;background:#f4f5f7;font:15px/1.55 system-ui,sans-serif}
body{max-width:1450px;margin:auto;padding:30px 28px 64px}
header,section{background:#fff;padding:21px 25px;margin-bottom:16px;border:1px solid #dde0e6}
h1,h2,h3,p{margin:0 0 .65em} h1{font-size:2.15rem;line-height:1.15} h2{font-size:1.35rem}
h3{font-size:1.05rem} .table{overflow-x:auto} table{border-collapse:collapse;width:100%}
td,th{vertical-align:top;text-align:left;padding:8px;border-bottom:1px solid #e0e3e8}
th{background:#f0f2f6;white-space:nowrap} code{color:#1d386c} .color{display:inline-block;width:1em;height:1em;
border:1px solid #b6bcc6;vertical-align:-.15em;margin-right:.36em}
img{display:block;width:auto;max-width:100%;height:auto;border:1px solid #dce0e6}
.thumb{width:128px;min-width:72px} .sample{margin-top:19px} figure{margin:10px 0 0}
small{color:#545d6a} summary{cursor:pointer;color:#2a466d} a{color:#243e69}
@page{size:A4 landscape;margin:11mm}
@media print{body,header,section{padding:0;margin:0 0 10px;border:0;background:white}
h2,h3{break-after:avoid} tr,figure{break-inside:avoid} thead{display:table-header-group}
.table{overflow:visible} .thumb{width:94px} figure img{max-height:130mm;object-fit:contain}
td,th{padding:4px;font-size:9pt}}
"""


def mapping(value):
    return value if isinstance(value, dict) else {}


def records(value):
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def value_text(value, default=DASH):
    if value is None or value == "":
        return default
    if isinstance(value, list):
        return "、".join(value_text(item) for item in value) or default
    if isinstance(value, dict):
        return "；".join(f"{key} {value_text(item)}" for key, item in value.items()) or default
    return str(value)


def cell(value, default=DASH):
    return escape(value_text(value, default))


def report_field(data, key, container, warnings):
    value = data.get(key)
    if value is None:
        warnings.append(f"{container}.{key} 未填" if container else f"{key} 未填")
    return value


def table(headers, rows):
    header = "".join(f"<th scope='col'>{escape(label)}</th>" for label in headers)
    body = "".join("<tr>" + "".join(f"<td>{value}</td>" for value in row) + "</tr>" for row in rows)
    if not body:
        body = f"<tr><td colspan='{len(headers)}'>未记录</td></tr>"
    return f"<div class='table'><table><thead><tr>{header}</tr></thead><tbody>{body}</tbody></table></div>"


def section(title, content):
    return f"<section><h2>{title}</h2>{content}</section>"


def source_for(style, key):
    origins = mapping(style.get("provenance"))
    parts = key.split(".")
    for length in range(len(parts), 0, -1):
        path = parts[:length]
        value = origins.get(".".join(path))
        if value is None:
            value = origins
            for part in path:
                value = mapping(value).get(part)
        if isinstance(value, str):
            return value
    return ""


def page_names(value):
    if type(value) is int and value > 0:
        return page_tag(value)
    if isinstance(value, list) and value and all(type(number) is int and number > 0 for number in value):
        ranges = []
        for number in sorted(set(value)):
            if ranges and number == ranges[-1][1] + 1:
                ranges[-1][1] = number
            else:
                ranges.append([number, number])
        return "、".join(page_tag(first) if first == last else f"{page_tag(first)}–{page_tag(last)}"
                        for first, last in ranges)
    if isinstance(value, list):
        return "、".join(page_names(item) for item in value)
    return value_text(value)


def capacity(value):
    if isinstance(value, dict):
        return f"{value_text(value.get('max'))} / {value_text(value.get('comfortable'))} {value_text(value.get('unit'), '')}".strip()
    return value_text(value)


def swatch(value):
    if not isinstance(value, str) or not HEX.fullmatch(value):
        return cell(value)
    return f'<span class="color" style="background-color:#{value}"></span><code>{value}</code>'


def as_ratio(value):
    return f"{value:.2f}:1" if type(value) in (float, int) else DASH


def picture(asset_path, alt, *, target=None, thumb=False):
    attribute = " class='thumb'" if thumb else ""
    image = f'<img{attribute} src="{asset_path}" alt="{escape(alt, quote=True)}">'
    return f'<a href="{target or asset_path}">{image}</a>'


def load_masks(path):
    if not path:
        return {}
    result = {}
    for tag, boxes in json_file(path).items():
        page = page_number(tag)
        if page is None or page in result or not isinstance(boxes, list) or not boxes:
            raise InputError(f"打码规则 {tag!r} 应对应一个未重复的页码和非空矩形列表")
        result[page] = []
        for box in boxes:
            if not isinstance(box, list) or len(box) != 4 or any(type(part) is not int for part in box):
                raise InputError(f"第 {page} 页的打码区域应为 [x,y,w,h] 整数列表")
            result[page].append(checked_region(box, CANVAS))
    return result


def cover(image, boxes):
    draw = ImageDraw.Draw(image)
    for left, top, right, bottom in boxes:
        draw.rectangle((left, top, right - 1, bottom - 1), fill=MASK_COLOR)


def panel_bounds(record, image):
    panels = mapping(record.get("panels"))
    result = {}
    for name in PANELS:
        box = panels.get(name)
        if not isinstance(box, list) or len(box) != 4 or any(type(n) is not int for n in box):
            continue
        try:
            checked_region(box, image.size)
        except InputError:
            continue
        result[name] = box
    return result


def cover_panels(image, panels, boxes):
    projected = []
    for x, y, width, height in panels.values():
        for left, top, right, bottom in boxes:
            # A small margin also covers pixels blended during panel downsampling.
            projected.append((x + max(0, math.floor(left * width / CANVAS[0]) - 3),
                              y + max(0, math.floor(top * height / CANVAS[1]) - 3),
                              x + min(width, math.ceil(right * width / CANVAS[0]) + 3),
                              y + min(height, math.ceil(bottom * height / CANVAS[1]) + 3)))
    cover(image, projected)


def cover_font_crop(image, source, explicit_region, boxes):
    if explicit_region is None:
        with Image.open(source) as file:
            metadata = file.info.get(FONT_CROP_INFO)
        if not metadata:
            return None
        crop = mapping(json.loads(metadata))
        size, region, tile = (crop.get(key) for key in ("image_size", "region", "tile"))
    else:
        size, region = CANVAS, explicit_region
        tile = (0, 0, *region[2:]) if tuple(region[2:]) == image.size else (12, 36, *region[2:])
    for values, count in ((size, 2), (region, 4), (tile, 4)):
        if not isinstance(values, (list, tuple)) or len(values) != count or any(type(v) is not int for v in values):
            raise InputError("字体裁图的坐标无效")
    if min(size) < 1:
        raise InputError("字体裁图的原图尺寸无效")
    x, y, _, _ = checked_region(region, size)
    checked_region(tile, image.size)
    fitted_x, fitted_y, fitted_w, fitted_h = fitted_region(size)
    sx, sy = fitted_w / size[0], fitted_h / size[1]
    source_x, source_y = fitted_x + x * sx, fitted_y + y * sy
    source_w, source_h = region[2] * sx, region[3] * sy
    tx, ty, tw, th = tile
    covered = []
    for left, top, right, bottom in boxes:
        x0, y0 = max(left, source_x), max(top, source_y)
        x1, y1 = min(right, source_x + source_w), min(bottom, source_y + source_h)
        if x1 > x0 and y1 > y0:
            covered.append((tx + math.floor((x0 - source_x) * tw / source_w),
                            ty + math.floor((y0 - source_y) * th / source_h),
                            tx + min(tw, math.ceil((x1 - source_x) * tw / source_w)),
                            ty + min(th, math.ceil((y1 - source_y) * th / source_h))))
    cover(image, covered)
    return len(covered)


class ReportImages:
    def __init__(self, output, compare, originals, masks, staging):
        self.output, self.compare, self.originals, self.masks = output, compare, originals, masks
        self.staging = staging
        self.assets = output.with_name(f"{output.stem}-图片")
        if self.assets.is_symlink():
            raise InputError("报告配图目录不可为符号链接")
        self.files = set()
        self.photos = {}
        self.masked_pages, self.masked_samples = set(), set()
        self.masked_fonts = []
        self.warnings = []
        manifest = compare / "numbers.json"
        self.numbers = (json_file(manifest) if manifest.is_file() else {})
        self.metrics = {record.get("page"): record for record in records(self.numbers.get("pages"))
                        if type(record.get("page")) is int}

    def save(self, image, name, *, photo=False):
        self.files.add(name)
        path = self.staging / name
        if photo:
            image.save(path, format="JPEG", quality=87)
        else:
            image.save(path, format="PNG")
        return quote(f"{self.assets.name}/{name}", safe="/")

    def publish(self):
        if not self.files and not self.assets.exists():
            return
        self.assets.mkdir(mode=0o755, exist_ok=True)
        for name in sorted(self.files):
            (self.staging / name).replace(self.assets / name)
        for path in self.assets.iterdir():
            if path.name not in self.files and REPORT_IMAGE.fullmatch(path.name) and (path.is_symlink() or path.is_file()):
                path.unlink()

    def discard_staged(self):
        for name in self.files:
            (self.staging / name).unlink(missing_ok=True)

    def compare_image(self, tag):
        path = self.compare / f"{tag}.png"
        return load_rgb(path) if path.is_file() else None

    def original(self, number):
        if number in self.originals:
            image, _ = normalize(load_rgb(self.originals[number]))
        else:
            image = None
            for tag, record in self.metrics.items():
                if record.get("source_page") != number:
                    continue
                panel = self.compare_image(page_tag(tag))
                if panel is not None and (box := panel_bounds(record, panel).get("original")):
                    image, _ = normalize(panel.crop(checked_region(box, panel.size)))
                    break
        if image is None:
            return DASH
        if boxes := self.masks.get(number):
            cover(image, boxes)
            self.masked_pages.add(number)
        tag = page_tag(number)
        detail = image.resize((1280, 720), Image.Resampling.LANCZOS)
        thumb = image.resize((480, 270), Image.Resampling.LANCZOS)
        full_link = self.save(detail, f"{tag}-detail.jpg", photo=True)
        thumb_link = self.save(thumb, f"{tag}-thumb.png")
        self.photos[number] = thumb_link
        return picture(thumb_link, f"{tag} 逐页图", target=full_link, thumb=True)

    def sample(self, tag, source_page):
        image = self.compare_image(tag)
        if image is None:
            if source_page in self.masks:
                self.warnings.append(f"{tag} 缺少并排图")
            return "<p>未找到并排图。</p>"
        if boxes := self.masks.get(source_page):
            record = self.metrics.get(page_number(tag), {})
            panels = panel_bounds(record, image)
            if len(panels) != 4 or self.numbers.get("canvas") != list(CANVAS):
                self.warnings.append(f"{tag} 的并排图没有可核对的四格坐标，已经略去整张图")
                return "<p>并排图需要四格坐标才能打码。</p>"
            cover_panels(image, panels, boxes)
            self.masked_samples.add(tag)
        link = self.save(image, f"{tag}-compare.png")
        return f'<figure>{picture(link, f"{tag} 原图、样张、叠图、差异")}</figure>'

    def font(self, spec, index):
        page, separator, filename = spec.partition("=")
        name, has_region, box = page.partition("@")
        number = page_number(name)
        if not separator or number is None or not filename:
            raise InputError("--font-comparison 应为 页码[ @x,y,w,h ]=图片路径，不含空格")
        tag = page_tag(number)
        try:
            region = region_arg(box) if has_region else None
        except ArgumentTypeError as exc:
            raise InputError(str(exc)) from exc
        source = Path(filename)
        image = load_rgb(source)
        if boxes := self.masks.get(number):
            try:
                count = cover_font_crop(image, source, region, boxes)
            except (OSError, ValueError) as exc:
                self.warnings.append(f"{tag} 的字体裁图坐标无效，已略去（{exc}）")
                return ""
            if count is None:
                self.warnings.append(f"{tag} 的字体对比图没有裁图坐标，已略去")
                return ""
            if count:
                self.masked_fonts.append({"page": tag, "regions": count})
        link = self.save(image, f"{tag}-font-{index}.png")
        return f'<figure>{picture(link, f"{tag} 字体比对")}<figcaption>{tag} 字体比对</figcaption></figure>'


def input_type(style):
    kind = mapping(style.get("origin")).get("input")
    return kind if isinstance(kind, str) else None


def heading(style, pages, has_originals, warnings):
    origin, checks = mapping(style.get("origin")), mapping(style.get("checks"))
    kind = input_type(style)
    formats = {"pptx": "结构化演示文稿", "pdf_text": "有文字层的 PDF", "images": "只有图"}
    variant = formats.get(kind, "原件类型未记录")
    confirmed = report_field(checks, "roles_confirmed_by_user", "checks", warnings)
    states = {True: "颜色角色已由用户确认", False: "颜色角色未由用户确认",
              "yes": "颜色角色已由用户确认", "no": "颜色角色经用户修改", "skipped": "用户选择跳过确认"}
    roles = states.get(confirmed, "颜色角色确认情况未填") if isinstance(confirmed, (str, bool)) else "颜色角色确认情况未填"
    note = report_field(checks, "roles_note", "checks", warnings)
    font_condition = "原字体待核" if kind == "images" else "原字体见字体节"
    images = "提供了逐页图或四格原图" if has_originals else "未提供逐页图"
    layer = report_field(checks, "text_layer", "checks", warnings)
    conditions = f'原稿 {cell(origin.get("pages", len(pages)))} 页 · {variant} · {images} · {font_condition} · {roles}'
    if isinstance(layer, dict):
        conclusion = layer.get("conclusion")
        if conclusion is None and type(layer.get("has_text_layer")) is bool:
            conclusion = "有文字层" if layer["has_text_layer"] else "没有文字层"
        details = " · ".join(value_text(item) for item in (conclusion, layer.get("method")) if item)
    else:
        details = value_text(layer, MISSING)
    return (f'<header><h1>{cell(style.get("name"), "拉片报告")}</h1>'
            f'<p>{cell(style.get("idea"))}</p><p>{conditions}</p><p>确认说明 {cell(note, MISSING)}</p>'
            f'<small>文字层 {cell(details, MISSING)}</small></header>')


def issues_section(style, warnings):
    checks = mapping(style.get("checks"))
    sources = report_field(checks, "issues", "checks", warnings)
    if sources is None:
        return "<p>未填</p>"
    if sources == []:
        return "<p>无</p>"
    grouped = {}
    for i, item in enumerate(records(sources)):
        prefix = f"checks.issues[{i}]"
        text = tuple(value_text(report_field(item, key, prefix, warnings), MISSING) for key in ("what", "impact", "fix"))
        pages = report_field(item, "pages", prefix, warnings)
        grouped.setdefault(text, []).extend(pages if isinstance(pages, list) else [])
    rows = [(cell(page_names(numbers) if numbers else MISSING), *(cell(field) for field in text))
            for text, numbers in grouped.items()]
    return table(("页码", "看到什么", "影响", "怎么改"), rows)


def conflicts_section(style, warnings):
    return table(("页码", "是什么", "推荐", "代价", "用户的选择"),
                 [(cell(page_names(item.get("pages"))), cell(item.get("what")), cell(item.get("recommend")),
                   cell(item.get("cost")),
                   cell(report_field(item, "user_choice", f"conflicts[{index}]", warnings), MISSING))
                  for index, item in enumerate(records(style.get("conflicts")))])


def usage_instructions(style, pack_name):
    charts = mapping(style.get("chart"))
    chart_info = ""
    if charts:
        chart_info = table(("图表", "系列角色", "参考页", "来源"),
                           [(cell(role), cell(mapping(value).get("series_colors")),
                             cell(page_names(mapping(value).get("from_pages"))),
                             cell(source_for(style, f"chart.{role}"))) for role, value in charts.items()])
    return (f'<p>出稿时将目录 <code>{escape(pack_name)}</code> 交给排版技能。'
            "先按内容关系挑样张，再从组件清单选可用的组件和槽。手动排时用配色表设背景、"
            "正文、标题和强调元素，按字体角色设字体，再按字号阶梯和出稿下限设字号。</p>"
            f'<p>适合 {cell(style.get("fit"))}。不适合 {cell(style.get("avoid"))}。</p>{chart_info}')


def color_section(style, warnings):
    palette, adjusted = mapping(style.get("color")), mapping(style.get("color_adjusted"))
    semantics = report_field(style, "semantics", "", warnings)
    checks = records(mapping(style.get("checks")).get("contrast"))
    uses = defaultdict(list)
    pair_rows = []

    def color(value, original=False):
        if value == "title" and "title" not in palette:
            value = "text_1"
        if not isinstance(value, str):
            return None
        if original:
            before = mapping(adjusted.get(value)).get("original")
            if isinstance(before, str):
                return before
        return palette.get(value, value)

    for index, pair in enumerate(checks):
        fore, back = pair.get("foreground"), pair.get("background")
        if isinstance(fore, str):
            uses[fore].append(f"{value_text(back)} {as_ratio(pair.get('ratio'))}")
        old_fg, old_bg = color(fore, True), color(back, True)
        new_fg, new_bg = color(fore), color(back)
        old_ratio = contrast(old_fg, old_bg) if all(isinstance(v, str) and HEX.fullmatch(v) for v in (old_fg, old_bg)) else None
        new_ratio = contrast(new_fg, new_bg) if all(isinstance(v, str) and HEX.fullmatch(v) for v in (new_fg, new_bg)) else pair.get("ratio")
        note = report_field(pair, "note", f"checks.contrast[{index}]", warnings)
        pair_rows.append((cell(fore), f"{cell(back)} {swatch(new_bg)}", f"{swatch(old_fg)} / {swatch(old_bg)} · {as_ratio(old_ratio)}",
                          f"{swatch(new_fg)} / {swatch(new_bg)} · {as_ratio(new_ratio)}", cell(note, MISSING)))
    palette_rows = []
    for role, value in palette.items():
        colors = " ".join(map(swatch, value)) if isinstance(value, list) else swatch(value)
        change = mapping(adjusted.get(role))
        if change and change.get("original"):
            colors = f"{swatch(change['original'])} → {colors} · {cell(change.get('why'))}"
        palette_rows.append((cell(role), colors, cell(source_for(style, f"color.{role}")), cell(uses[role])))
    usages = table(("颜色或记号", "含义和用法"), [(cell(k), cell(v)) for k, v in mapping(semantics).items()])
    return (table(("角色", "色值", "来源", "实际底色和比值"), palette_rows)
            + "<h3>颜色和记号的用法</h3>"
            + (usages if semantics is not None else "<p>未填</p>")
            + "<h3>实际对比度</h3>"
            + table(("前景角色", "底色角色", "原前景 / 原底色", "出稿前景 / 出稿底色", "记录"), pair_rows))


def font_section(style, images, requested, warnings):
    fonts, fallback = mapping(style.get("font")), mapping(style.get("fallback"))
    rows = []
    for role, item in fonts.items():
        item = mapping(item)
        original = mapping(item.get("original"))
        candidate = original.get("guess")
        status = original.get("status")
        original_text = value_text(candidate, "待核" if input_type(style) == "images" else MISSING)
        if status and status != original_text:
            original_text += f"（{status}）"
        families = [family for family in (item.get("latin"), item.get("ea")) if isinstance(family, str)]
        platform_fonts = []
        for platform, label in (("win", "Windows"), ("mac", "Mac")):
            choices = [mapping(fallback.get(family)).get(platform) for family in families]
            platform_fonts.append(f"{label} {value_text([s for s in choices if s], '未记录')}")
        alternatives = report_field(original, "open_source", f"font.{role}.original", warnings)
        rows.append((cell(role), cell(original_text), cell(families), cell(platform_fonts),
                     cell(alternatives, MISSING), cell(source_for(style, f"font.{role}"))))
    figures = "".join(images.font(spec, i) for i, spec in enumerate(requested, 1))
    return table(("角色", "原字体或候选", "代替用的", "兜底", "开源替代", "来源"), rows) + figures


def size_font_roles(pack, sizes, fonts):
    font_keys = {role.replace("_", "-"): role for role in fonts}
    size_keys = {role.replace("_", "-"): role for role in sizes}
    matches = defaultdict(set)
    for name in ("base.css", "components.css"):
        path = (pack / "style" / name).resolve()
        if not path.is_relative_to(pack) or not path.is_file():
            continue
        declarations = defaultdict(dict)
        for decl in css_entries(path.read_text(encoding="utf-8-sig"), path):
            if decl.block is not None and decl.property in ("font-family", "font-size"):
                declarations[decl.block][decl.property] = decl.value
        for rule in declarations.values():
            face_roles = {font_keys[key] for key in FONT_TOKEN.findall(rule.get("font-family", "")) if key in font_keys}
            for key in SIZE_TOKEN.findall(rule.get("font-size", "")):
                if key in size_keys:
                    matches[size_keys[key]].update(face_roles)
    return {role: sorted(matches[role]) or ([role] if role in fonts else []) for role in sizes}


def size_section(style, pages, pack, warnings):
    sizes, caps = mapping(style.get("size_pt")), mapping(style.get("cap_px"))
    floors, leading = {**FLOOR, **mapping(style.get("floor_pt"))}, mapping(style.get("line_height"))
    fonts = mapping(style.get("font"))
    font_roles = size_font_roles(pack, sizes, fonts)
    floor_roles = {"display": "title", "body_small": "body", "caption": "label"}
    rows = []
    missing_pages = [page["n"] for page in pages if not isinstance(page.get("size_roles"), list)]
    if missing_pages:
        warnings.append(f"pages.json size_roles 未填（{page_names(missing_pages)}）")
    for role, size in sizes.items():
        families = (mapping(fonts[name]).get("latin") for name in font_roles[role])
        faces = list(dict.fromkeys(name for name in families if isinstance(name, str) and name.strip()))
        if not faces:
            warnings.append(f"{role} 的字号未找到字体角色，未填")
        floor_role = floor_roles.get(role, role)
        floor = cell(floors.get(floor_role))
        if floor_role == "body":
            floor += f' / 上台 {cell(floors.get("body_on_stage"))}'
        used = [page["n"] for page in pages if isinstance(page.get("size_roles"), list) and role in page["size_roles"]]
        line = value_text(leading.get(role), "")
        rendered = f'{cell(size)} pt · {cell(faces, MISSING)}'
        rows.append((cell(role), cell(caps.get(role), MISSING), rendered, floor,
                     cell(page_names(used)) if used else (MISSING if missing_pages else DASH),
                     cell(f"{line} · {source_for(style, f'size_pt.{role}')}".strip(" ·"))))
    note = f"<p>字号使用页未填 {cell(page_names(missing_pages))}。</p>" if missing_pages else ""
    return note + table(("角色", "字高 px", "磅数和字体", "出稿下限 pt", "用在哪", "行距和字号来源"), rows)


def part_description(value):
    if not isinstance(value, list):
        return DASH
    parts = []
    for part in value:
        if isinstance(part, dict):
            line = f"{cell(part.get('name'))} {cell(part.get('what'), '')}"
            if part.get("width_px") is not None:
                line += (f" · {cell(part['width_px'])} px · 每行 {cell(part.get('chars_per_line'))} 字"
                         f" · {cell(part.get('width_from'))}")
            parts.append(line)
        else:
            parts.append(cell(part))
    return "<br>".join(parts) or DASH


def component_section(components):
    return table(("组件", "干什么", "槽", "最多 / 舒服", "长法", "模板写的用法", "参考页", "有样式"),
                 [(cell(name), cell(item.get("what_for")), part_description(item.get("parts")),
                   cell(capacity(item.get("capacity"))), cell([item[key] for key in ("repeat", "grows") if key in item]),
                   cell(item.get("usage")), cell(page_names(item.get("from_pages"))),
                   {True: "已写", False: "未写"}.get(item.get("css"), "未记录"))
                  for name, item in components.items()])


def page_section(pages, components, images):
    rows = []
    for page in pages:
        n = page["n"]
        same = page.get("same_as")
        component_ids = page.get("components")
        capacities = [f'{name} {capacity(mapping(components.get(name)).get("capacity"))}'
                      for name in component_ids if isinstance(name, str) and name in components] if isinstance(component_ids, list) else []
        detail = f'<details><summary>层与容量</summary><p>{cell(page.get("layers"))}</p>'
        detail += f'<p>最多 / 舒服 {cell(capacities)}</p></details>'
        sample = cell(page.get("sample"))
        for field, label in (("no_sample_reason", "无样张理由"), ("borrowed_for", "借用于"), ("notes", "备注")):
            if page.get(field):
                sample += f'<br><small>{label} {cell(page[field])}</small>'
        rows.append((page_tag(n), images.original(n), cell(page.get("type")), cell(page.get("hint")),
                     cell(component_ids), cell(page.get("fill")) + detail,
                     cell(page_names(same)), cell(page.get("fidelity")), sample))
    return table(("页", "缩略图", "干啥的", "关系", "组件", "怎么填", "同第几页", "档位", "样张"), rows)


def samples_section(samples, images):
    sections = []
    for sample in samples:
        file = value_text(sample.get("file"), "")
        n = page_number(Path(file).stem)
        if n is None:
            continue
        tag = page_tag(n)
        measured = images.metrics.get(n, {})
        origins = sample.get("from_pages")
        primary = origins[0] if isinstance(origins, list) and origins else None
        source_page = measured.get("source_page", primary)
        source_page = source_page if type(source_page) is int else n
        mean = measured.get("mean_abs_rgb")
        fraction = measured.get("large_difference_fraction")
        display_mean = f"{mean:.2f}/255" if type(mean) in (int, float) else "未记录"
        display_large = f"{fraction:.2%}" if type(fraction) in (int, float) else "未记录"
        summary = (f'<p>原页 {cell(page_names(source_page))} · 档位 {cell(sample.get("fidelity"))}'
                   f' · 平均差 {display_mean} · 大差像素 {display_large}</p>'
                   f'<p>差距 {cell(sample.get("gaps"), "未记录")} · <code>{cell(file)}</code></p>')
        sections.append(f'<article class="sample"><h3>{tag} {cell(sample.get("what_for"), "")}</h3>'
                        f'{summary}{images.sample(tag, source_page)}</article>')
    return "".join(sections) or "<p>未记录样张。</p>"


def template_usage(pages):
    notes = [(cell(page_names(page["n"])), cell(page.get("usage_original")), cell(page.get("usage_zh")))
             for page in pages if page.get("usage_original") or page.get("usage_zh")]
    return table(("页", "原话", "中文"), notes)


def judgments_section(style, warnings):
    value = report_field(mapping(style.get("checks")), "judgments", "checks", warnings)
    if isinstance(value, list) and value:
        return "<ul>" + "".join(f"<li>{cell(note, MISSING)}</li>" for note in value) + "</ul>"
    return f"<p>{cell(value, MISSING)}</p>"


def read_pages(path):
    raw = json.loads(path.read_text(encoding="utf-8-sig"))
    if isinstance(raw, dict):
        raw = raw.get("pages")
    if not isinstance(raw, list):
        raise InputError("pages.json 应为列表或包含 pages 列表的对象")
    result = {}
    for item in raw:
        if not isinstance(item, dict) or type(item.get("n")) is not int or item["n"] < 1 or item["n"] in result:
            raise InputError("逐页记录应为对象，并带唯一正整数页码 n")
        result[item["n"]] = item
    return result


def report(args):
    pack = args.pack.resolve()
    style = json_file(pack / "style.json")
    source = args.pages or pack.parent / "pages.json"
    out = (args.out or pack.parent / "拉片报告.html").resolve()
    if out.suffix.lower() != ".html" or out.is_relative_to(pack):
        raise InputError("报告应写为风格包外的 .html 文件")
    indexed = read_pages(source)
    total = mapping(style.get("origin")).get("pages")
    if type(total) is int and total > 0:
        for number in range(1, total + 1):
            indexed.setdefault(number, {"n": number, "notes": "未提供该页的逐页记录"})
    pages = [indexed[number] for number in sorted(indexed)]
    masks = load_masks(args.mask)
    originals = image_pages(args.originals) if args.originals else {}
    components = {item["name"]: item for item in records(style.get("components")) if isinstance(item.get("name"), str)}
    with output_lock(out.parent, out.name) as staging:
        images = ReportImages(out, args.compare or pack / "compare", originals, masks, staging)
        warnings = images.warnings
        try:
            content = [
                heading(style, pages, bool(originals or images.metrics), warnings),
                section("毛病清单", issues_section(style, warnings)),
                section("冲突清单", conflicts_section(style, warnings)),
                section("怎么用这个风格包", usage_instructions(style, pack.name)),
                section("配色和对比度", color_section(style, warnings)),
                section("字体", font_section(style, images, args.font_comparison, warnings)),
                section("字号阶梯", size_section(style, pages, pack, warnings)),
                section("逐页总览", page_section(pages, components, images)),
                section("组件清单", component_section(components)),
                section("样张", samples_section(records(style.get("samples")), images)),
                section("模板自己写的用法", template_usage(pages)),
                section("判断、默认值和限制", judgments_section(style, warnings)),
            ]
            unused = sorted(set(masks) - images.masked_pages)
            if unused:
                warnings.append(f"这些打码页没有可供生成缩略图的原图 {'、'.join(map(page_tag, unused))}。")
            images.publish()
            atomic_text(out, f'<!doctype html><html lang="zh-Hans"><head><meta charset="utf-8">'
                        f'<meta name="viewport" content="width=device-width, initial-scale=1">'
                        f'<title>{cell(style.get("name"))} · 拉片报告</title><style>{CSS}</style></head>'
                        f'<body>{"".join(content)}</body></html>\n', mode=0o644)
        finally:
            images.discard_staged()
    return {"report": str(out), "assets": str(images.assets) if images.files else None,
            "pages": len(pages), "thumbnails": len(images.photos), "masked_pages": sorted(images.masked_pages),
            "masked_samples": sorted(images.masked_samples), "masked_fonts": images.masked_fonts, "warnings": warnings}


if __name__ == "__main__":
    parser = Parser(description=__doc__)
    parser.add_argument("pack", type=Path, help="风格包目录，读取 style.json")
    parser.add_argument("--pages", type=Path, help="逐页记录，默认风格包旁的 pages.json")
    parser.add_argument("--compare", type=Path, help="并排图目录，默认 <风格包>/compare")
    parser.add_argument("--originals", type=Path, help="原图目录，建议提供以生成每页缩略图")
    parser.add_argument("--out", type=Path, help="输出 HTML，默认风格包旁的 拉片报告.html")
    parser.add_argument("--mask", type=Path, help="需要遮盖的区域，形如 {\"p09\":[[x,y,w,h]]}，使用 1920×1080 坐标")
    parser.add_argument("--font-comparison", action="append", default=[], metavar="页码[@x,y,w,h]=图片",
                        help="加入字体对比图，可重复。旧图可附原图裁切坐标以便打码。")
    sys.exit(run(parser, report))
