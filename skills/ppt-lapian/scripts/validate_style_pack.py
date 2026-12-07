#!/usr/bin/env python3
"""Validate a v0.3 style pack, its sample HTML, and optional page notes."""

from datetime import date, datetime
import json
import math
from pathlib import Path
import re
import sys
import unicodedata

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import HEX, InputError, contrast, json_file
from _font_files import check_pack_fonts
from _lapian import Parser, atomic_json, contained_file, page_number, run
from _style_html import (check_css, classes, element_name, in_native_preview, inspect_markup,
                         slot_needs_width, strip_whitespace)


# references/HTML页面约定.md § 六之一、排法提示词表
PAGE_FUNCTIONS = {"标题页", "目录", "章节", "概述", "结论大字", "结尾", "待核"}
CONTENT_RELATIONS = {"数字", "对比", "并列", "先后", "问题 → 解法", "因果", "结果配做法", "举例", "看图", "表格", "图表"}
FIDELITY = {"照用", "近似", "降级"}
EXCLUDED_PAGE_TYPES = {"致谢", "说明", "广告"}
INPUT_TYPES = {"pptx", "pdf_text", "images"}
CONFLICT_KINDS = {"标题", "字号", "字体", "图片", "地图", "原生做不到", "页框", "其他"}
CHART_KINDS = {"bar", "barh", "line", "pie", "donut", "combo"}
# The converter only knows these words (chart_html.py POS / LEGEND); measured offsets go into a note.
LABEL_POSITIONS = ("柱顶", "柱顶外", "柱内顶", "条末", "条尾外", "居中", "底部", "点的上方", "上方", "下方",
                   "左侧", "右侧", "outside_end", "inside_end", "center", "above", "below", "left", "right")
LEGEND_POSITIONS = ("底部", "下方", "顶部", "上方", "左侧", "右侧", "bottom", "top", "left", "right")
# These color names also exist when omitted from the palette (style_html.HtmlStyle).
CHART_COLOR_FALLBACKS = {"bg_alt", "surface", "text_2", "text_3", "title", "rule", "hair", "accent_soft", "on_accent"}
COLOR_REQUIRED = {"accent", "bg", "data", "text_1"}
FLOOR_DEFAULTS = {"title": 28, "body": 14, "body_on_stage": 18, "footnote": 10, "label": 10.5}
ROLE_CONFIRMATIONS = ("yes", "no", "skipped")
ROLE_NAME = re.compile(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*\Z")
COMPONENT_NAME = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*\Z")
SAMPLE_NAME = re.compile(r"samples/p[0-9]{2,}\.html\Z")
SOURCE = re.compile(r"(?:designed|theme|default|(?:measured|converted|judged):\s*\S.*)\Z", re.S)


def text(value):
    return isinstance(value, str) and bool(value.strip())


def number(value):
    try:
        return type(value) in (float, int) and math.isfinite(value)
    except OverflowError:
        return False


def positive(value):
    return number(value) and value > 0


def strings(value):
    return isinstance(value, list) and all(text(item) for item in value)


def valid_hex(value):
    return isinstance(value, str) and bool(HEX.fullmatch(value))


def fixed_label_error(value, *, original=False):
    label = value.strip()
    body = strip_whitespace(label[:-1] if label.endswith((":", "：")) else label)
    if any(unicodedata.category(char).startswith("N") for char in body):
        return "固定标签不能带数字"
    if not body or not all(char.isalpha() or unicodedata.category(char).startswith("M") for char in body):
        return "固定标签只能写文字，末尾可带一个冒号，句中不能有标点"
    letters = [char for char in body if char.isalpha()]
    if not letters:
        return "固定标签应包含文字"
    if original:
        return "原文不能超过 24 个字符" if len(label) > 24 else None
    latin = all(unicodedata.name(char, "").startswith("LATIN ") for char in letters)
    if len(letters) > (16 if latin else 8):
        return "纯英文标签不能超过 16 个字母" if latin else "中文或混合标签不能超过 8 个字"
    return None


def read_vocab(path):
    if path is None:
        return PAGE_FUNCTIONS, CONTENT_RELATIONS
    categories = {}
    inside = False
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if re.match(r"^##\s+六之一、", line):
            inside = True
            continue
        if inside and line.startswith("## "):
            break
        if not inside or not line.strip().startswith("|"):
            continue
        cells = [cell.strip().strip("\x60") for cell in line.strip().strip("|").split("|")]
        if len(cells) != 2 or cells[0] not in ("页面功能", "内容关系"):
            continue
        terms = re.sub(r"（[^）]*）|\([^)]*\)", "", cells[1])
        categories[cells[0]] = {word.strip().strip("\x60") for word in terms.split("、") if word.strip()}
    if not categories.get("页面功能") or not categories.get("内容关系"):
        raise InputError(f"{path} 的第六节之一找不到完整的排法提示词表")
    return categories["页面功能"], categories["内容关系"]


class Issues:
    def __init__(self, pack):
        self.pack = pack
        self.errors, self.warnings = [], []
        self.saved = {}

    def add(self, code, path, message, *, warning=False, sample=None, **details):
        if isinstance(path, Path):
            path = str(path.relative_to(self.pack) if path.is_relative_to(self.pack) else path)
        result = {"code": code, "path": path, "message": message, **details}
        key = (warning, json.dumps(result, sort_keys=True, ensure_ascii=False))
        if key not in self.saved:
            self.saved[key] = result
            (self.warnings if warning else self.errors).append(result)
        if sample:
            pages = self.saved[key].setdefault("samples", [])
            if sample not in pages:
                pages.append(sample)


class StyleCheck:
    def __init__(self, pack, style, issues, function_words, relation_words):
        self.pack, self.style, self.issues = pack, style, issues
        self.page_functions = function_words
        self.page_types = function_words | {"正文"} | EXCLUDED_PAGE_TYPES
        self.hints = function_words | relation_words
        origin = style.get("origin")
        self.origin = origin if isinstance(origin, dict) else {}
        self.total = self.origin.get("pages")
        self.input = self.origin.get("input")
        self.components = {}
        self.classes = {}
        self.samples = {}
        self.provenance = {}
        self.fixed_text = set()
        self.check_font_file = None
        self.checked_samples = 0
        self.source = "style.json"

    def add(self, code, key, message, **details):
        self.issues.add(code, f"{self.source}:{key}", message, **details)

    def require(self, mapping, key, parent, predicate, description, code="field.invalid"):
        path = f"{parent}.{key}" if parent else key
        if key not in mapping:
            self.add("field.required", path, "缺少必填字段")
            return None
        value = mapping[key]
        if not predicate(value):
            self.add(code, path, description)
            return None
        return value

    def object(self, key, *, optional=False):
        if optional and key not in self.style:
            return {}
        return self.require(self.style, key, "", lambda value: isinstance(value, dict), "应为对象") or {}

    def list(self, key, *, optional=False):
        if optional and key not in self.style:
            return []
        return self.require(self.style, key, "", lambda value: isinstance(value, list), "应为列表") or []

    def page(self, value):
        return type(value) is int and value > 0 and (type(self.total) is not int or self.total <= 0 or value <= self.total)

    def page_list(self, value, *, allow_empty=False):
        return (isinstance(value, list) and (allow_empty or bool(value)) and all(map(self.page, value))
                and len(value) == len(set(value)))

    def paragraphs(self, mapping, fields, parent=""):
        for key in fields:
            self.require(mapping, key, parent, text, "应为非空文字")

    def check_hint(self, mapping, path):
        hints = self.require(mapping, "hint", path, strings, "应为共用排法提示词的列表", "hint.format")
        if hints is not None:
            for index, hint in enumerate(hints):
                if hint not in self.hints:
                    self.add("hint.unknown", f"{path}.hint.{index}", f"共用词表没有「{hint}」")

    def check_origin_page(self):
        origin = self.object("origin")
        if origin:
            self.require(origin, "kind", "origin", lambda v: v in ("builtin", "pulled"), "应为 builtin 或 pulled")
            self.paragraphs(origin, ("from",), "origin")
            self.require(origin, "pages", "origin", lambda v: type(v) is int and v > 0, "应为正整数")
            self.require(origin, "input", "origin", lambda v: isinstance(v, str) and v in INPUT_TYPES,
                         "应为 pptx、pdf_text 或 images")

            def is_date(value):
                if not text(value):
                    return False
                try:
                    if "T" in value:
                        datetime.fromisoformat(value)
                    else:
                        date.fromisoformat(value)
                except ValueError:
                    return False
                return True

            self.require(origin, "made_at", "origin", is_date, "应为 ISO 日期或时间")
        if not isinstance(self.input, str) or self.input not in INPUT_TYPES:
            self.add("image_fields.unchecked", "origin.input", "原件类型未定，无法决定是否必填 cap_px 或检查字号换算来源",
                     warning=True)

        page = self.object("page")
        if not page:
            return
        width = self.require(page, "width_in", "page", positive, "应为正数英寸值")
        height = self.require(page, "height_in", "page", positive, "应为正数英寸值")

        def sides(value):
            if isinstance(value, dict):
                value = [value.get(key) for key in ("left", "top", "right", "bottom")]
            return value if isinstance(value, list) and len(value) == 4 else ()

        margins = self.require(page, "safe_margin_in", "page",
                               lambda v: bool(sides(v)) and all(number(n) and n >= 0 for n in sides(v)),
                               "应为左、上、右、下四个非负英寸值")
        if margins is not None and width and height:
            left, top, right, bottom = sides(margins)
            if left + right >= width or top + bottom >= height:
                self.add("page.margin", "page.safe_margin_in", "边距没有留下有效内容区")
        grid = self.require(page, "grid", "page", lambda v: isinstance(v, dict), "应为栅格对象")
        if grid is not None:
            self.require(grid, "columns", "page.grid", lambda v: type(v) is int and v >= 1, "应为正整数")
            self.require(grid, "gutter_in", "page.grid", lambda v: number(v) and v >= 0, "应为非负数")
            self.require(grid, "column_in", "page.grid", positive, "应为正数")
        if "footer_gap_in" in page:
            self.require(page, "footer_gap_in", "page", lambda v: number(v) and v >= 0, "应为非负英寸值")
        rows = self.require(page, "rows_in", "page", lambda v: isinstance(v, dict) and bool(v), "应填写各横线位置")
        for key, value in (rows or {}).items():
            if not number(value) or value < 0:
                self.add("page.row", f"page.rows_in.{key}", "应为非负英寸值")

    def check_colors(self):
        palette = self.object("color")
        for name in sorted(COLOR_REQUIRED - palette.keys()):
            self.add("field.required", f"color.{name}", "缺少必填颜色角色")
        for name, value in palette.items():
            key = f"color.{name}"
            if not ROLE_NAME.fullmatch(name):
                self.add("color.role", key, "颜色角色用小写英文和下划线命名")
            if name == "data":
                if not isinstance(value, list) or not all(map(valid_hex, value)):
                    self.add("color.hex", key, "应为六位大写十六进制色值的列表")
            elif not valid_hex(value):
                self.add("color.hex", key, "应为六位大写十六进制色值，不带井号")
        if "title" in palette and palette["title"] == palette.get("text_1"):
            self.add("color.title", "color.title", "标题与正文同色时可省去 title", warning=True)
        adjustments = self.style.get("color_adjusted", {})
        if not isinstance(adjustments, dict):
            self.add("color.adjusted_format", "color_adjusted",
                     "应按颜色角色写对象，如 {\"text_1\": {\"original\": \"666666\", \"adjusted\": \"444444\", \"why\": \"提高对比度\"}}")
            return
        for name, value in adjustments.items():
            key = f"color_adjusted.{name}"
            if not valid_hex(palette.get(name)):
                self.add("color.adjusted_role", key, "应对应已填写的单色角色")
            if not isinstance(value, dict):
                self.add("field.invalid", key, "应为含 original、adjusted、why 的对象")
                continue
            original = self.require(value, "original", key, valid_hex, "应为六位大写十六进制色值")
            adjusted = self.require(value, "adjusted", key, valid_hex, "应为六位大写十六进制色值")
            self.paragraphs(value, ("why",), key)
            if adjusted and adjusted != palette.get(name):
                self.add("color.adjusted_value", f"{key}.adjusted", f"新色必须与 color.{name} 的值相同")
            if adjusted and adjusted == original:
                self.add("color.adjusted_value", f"{key}.original", "原色与新色应不同")

    def check_fonts(self):
        fonts = self.object("font")
        self.check_font_file = check_pack_fonts(self.pack, fonts, self.issues.add, enforce_paths=True)
        for name in ("title", "body", "number", "label"):
            if name not in fonts:
                self.add("field.required", f"font.{name}", "缺少必填字体角色")
        for name, item in fonts.items():
            key = f"font.{name}"
            if not isinstance(item, dict):
                self.add("field.invalid", key, "应为字体角色对象")
                continue
            self.paragraphs(item, ("latin", "ea"), key)
            self.require(item, "weight", key, lambda v: (type(v) is int and v in (400, 700))
                         or v in ("regular", "bold", "400", "700"),
                         "字重应为 regular、bold、400 或 700")
            if "file" in item and not strings(item["file"]):
                self.add("field.invalid", f"{key}.file", "应为 style/fonts/ 中字体文件的相对路径列表，允许空列表")
            if "local" in item:
                self.check_local_fonts(item["local"], f"{key}.local")
            original = item.get("original")
            if "original" in item:
                if not isinstance(original, dict):
                    self.add("field.invalid", f"{key}.original", "应为候选字体对象")
                else:
                    self.require(original, "guess", f"{key}.original", lambda v: strings(v) and bool(v),
                                 "应列出候选字体")
                    self.require(original, "status", f"{key}.original", lambda v: v == "待核", "候选原字体的状态写「待核」")
                    if "open_source" in original:
                        self.require(original, "open_source", f"{key}.original",
                                     lambda v: text(v) or strings(v), "应为开源替代字体名或列表")
            elif self.input == "images":
                self.add("font.original_unrecorded", f"{key}.original",
                         "原件是图片；若原字体未知，补候选并标「待核」", warning=True)
        for family, item in self.object("fallback").items():
            key = f"fallback.{family}"
            if not isinstance(item, dict):
                self.add("field.invalid", key, "应为 mac 和 win 兜底字体对象")
            else:
                self.paragraphs(item, ("mac", "win"), key)

    def check_local_fonts(self, values, key):
        if not isinstance(values, list):
            self.add("field.invalid", key, "应为 PostScript 名或字面对象的列表")
            return
        for index, value in enumerate(values):
            if text(value):
                continue
            path = f"{key}.{index}"
            if not isinstance(value, dict):
                self.add("field.invalid", path, "应为 PostScript 名或字面对象")
                continue
            self.paragraphs(value, ("postscript",), path)
            if "family" in value:
                self.paragraphs(value, ("family",), path)
            if "weight" in value:
                self.require(value, "weight", path, lambda v: type(v) is int and v in (400, 700),
                             "字面字重应为数字 400 或 700")
            if "style" in value:
                self.require(value, "style", path, lambda v: v in ("normal", "italic"),
                             "字面样式应为 normal 或 italic")

    def check_sizes(self):
        sizes = self.object("size_pt")
        for name, size in sizes.items():
            if not positive(size):
                self.add("size.positive", f"size_pt.{name}", "应为正数字号")
        if "size_pt" in self.style and isinstance(self.style["size_pt"], dict) and not sizes:
            self.add("size.empty", "size_pt", "应至少填写一个字号角色")
        caps = self.object("cap_px", optional=self.input != "images")
        if self.input == "images" and isinstance(self.style.get("cap_px"), dict) and not caps:
            self.add("size.empty", "cap_px", "只有图时应填写实测字高")
        for name, value in caps.items():
            if not positive(value):
                self.add("size.positive", f"cap_px.{name}", "应为量到的正数像素高度")
        for name, value in self.object("floor_pt").items():
            if not positive(value):
                self.add("size.positive", f"floor_pt.{name}", "应为正数磅值")
            elif name in FLOOR_DEFAULTS and value < FLOOR_DEFAULTS[name]:
                self.add("size.floor", f"floor_pt.{name}", f"低于出稿约定的默认下限 {FLOOR_DEFAULTS[name]} 磅",
                         warning=True)
        for name, value in self.object("line_height").items():
            key = f"line_height.{name}"
            if not isinstance(value, dict):
                self.add("field.invalid", key, "应为带 unit 和 value 的对象")
            else:
                self.require(value, "value", key, positive, "行距应为正数")
                self.require(value, "unit", key, lambda v: v in ("factor", "pt"), "单位应为 factor 或 pt", "line_height.unit")

    def check_checks(self):
        checks = self.object("checks")
        if "checks" not in self.style or not isinstance(self.style["checks"], dict):
            return
        confirmation = self.require(checks, "roles_confirmed_by_user", "checks",
                                    lambda v: type(v) is bool or v in ROLE_CONFIRMATIONS,
                                    "应为 yes、no 或 skipped，兼容旧布尔值")
        if confirmation in ROLE_CONFIRMATIONS or "roles_note" in checks:
            self.require(checks, "roles_note", "checks", lambda v: isinstance(v, str), "应为确认情况说明")
        minimum = self.require(checks, "min_font_pt", "checks", lambda v: positive(v) or isinstance(v, dict),
                               "应为正数磅值，或记录最小字号及角色的对象")
        if isinstance(minimum, dict):
            self.require(minimum, "measured", "checks.min_font_pt", positive, "应填写实际的最小磅值")
            if "floor" in minimum:
                self.require(minimum, "floor", "checks.min_font_pt", positive, "应为正数磅值")
            if "role" in minimum:
                self.paragraphs(minimum, ("role",), "checks.min_font_pt")
        layer = self.require(checks, "text_layer", "checks", lambda v: text(v) or isinstance(v, dict),
                             "应写文字层结论和判法，支持文字或对象")
        if isinstance(layer, dict):
            has_text = layer.get("has_text_layer")
            if type(has_text) is not bool and not any(text(layer.get(k)) for k in ("conclusion", "result")):
                self.add("checks.text_layer", "checks.text_layer", "应写有无文字层的结论")
            if not any(text(layer.get(k)) for k in ("method", "evidence", "note")):
                self.add("checks.text_layer", "checks.text_layer", "应写文字层的判法")
            if (self.input == "pdf_text" and has_text is False) or (self.input == "images" and has_text is True):
                self.add("checks.text_layer", "checks.text_layer", "文字层结论和 origin.input 冲突")
        pairs = self.require(checks, "contrast", "checks", lambda v: isinstance(v, list), "应为对比度列表")
        palette = self.style.get("color")
        palette = palette if isinstance(palette, dict) else {}

        def color(value):
            if value == "title" and "title" not in palette:
                return palette.get("text_1")
            return palette.get(value, value) if isinstance(value, str) else None

        for index, pair in enumerate(pairs or []):
            path = f"checks.contrast.{index}"
            if not isinstance(pair, dict):
                self.add("field.invalid", path, "应为前景、底色、比值对象")
                continue
            if "note" in pair:
                self.require(pair, "note", path, lambda v: isinstance(v, str), "对比度备注应为文字")
            front = self.require(pair, "foreground", path, lambda v: valid_hex(color(v)), "应为单色角色或大写色值")
            back = self.require(pair, "background", path, lambda v: valid_hex(color(v)), "应为单色角色或大写色值")
            ratio = self.require(pair, "ratio", path, lambda v: number(v) and 1 <= v <= 21, "比值应在 1 到 21 之间")
            if front is not None and back is not None:
                actual = contrast(color(front), color(back))
                if ratio is not None and abs(ratio - actual) > 0.0051:
                    self.add("contrast.ratio", f"{path}.ratio", f"按实际前景和底色重算是 {actual:.4f}:1")
                role = pair.get("size_role")
                sizes = self.style.get("size_pt")
                if text(role) and isinstance(sizes, dict) and positive(sizes.get(role)):
                    minimum = 3 if sizes[role] >= 24 else 4.5
                    if actual < minimum:
                        self.add("contrast.minimum", path, f"{role} 的配色只有 {actual:.2f}:1，约定下限 {minimum}:1",
                                 warning=True)
        if "issues" in checks:
            entries = self.require(checks, "issues", "checks", lambda v: isinstance(v, list), "应为毛病清单")
            for index, entry in enumerate(entries or []):
                key = f"checks.issues.{index}"
                if not isinstance(entry, dict):
                    self.add("field.invalid", key, "应为毛病记录对象")
                    continue
                self.require(entry, "pages", key, self.page_list, "应为范围内的原稿页码列表")
                self.paragraphs(entry, ("what", "impact", "fix"), key)

    def check_misc(self):
        self.paragraphs(self.style, ("id", "name", "idea"))
        for name in ("fit", "avoid", "rules"):
            self.require(self.style, name, "", strings, "应为文字列表")
        for name in ("shape", "semantics"):
            self.object(name)
        for name in ("motif", "motion"):
            self.require(self.style, name, "", lambda v: isinstance(v, (dict, list)) and bool(v), "应填写对象或列表")
        motion = self.style.get("motion")
        if self.input == "images" and isinstance(motion, dict) and isinstance(motion.get("allowed"), list):
            if any(level not in ("出现", "淡入", "字变色") for level in motion["allowed"]):
                self.add("motion.images", "motion.allowed", "只有图时用克制档：出现、淡入、字变色")
        for index, item in enumerate(self.list("decor", optional=True)):
            key = f"decor.{index}"
            if not isinstance(item, dict):
                self.add("field.invalid", key, "应为素材说明对象")
                continue
            self.paragraphs(item, ("file", "source", "license"), key)
            if text(item.get("file")) and not contained_file(self.pack, item["file"]):
                self.add("decor.file", f"{key}.file", "素材文件不存在或越出风格包")
        limits = self.object("limits", optional=True)
        if "accent_per_page" in limits:
            self.require(limits, "accent_per_page", "limits", lambda v: type(v) is int and v >= 0, "应为非负整数")
        if "accent_structural_parts" in limits:
            self.require(limits, "accent_structural_parts", "limits", strings, "应为槽名列表")
        if "pages" in self.style:
            self.add("legacy.pages", "pages", "v0.3 使用 components 和 samples，舍弃旧的 pages 清单", warning=True)
        if "layout_name" in self.style:
            self.add("legacy.layout_name", "layout_name", "原件为 pptx 时可在样张中记录 layout_name", warning=True)

    def check_fixed_text(self):
        for index, entry in enumerate(self.list("fixed_text", optional=True)):
            key = f"fixed_text.{index}"
            if not isinstance(entry, dict):
                self.add("field.invalid", key, "应为含 text、use 和可选 original 的对象")
                continue
            self.paragraphs(entry, ("use",), key)
            for field in ("text", "original"):
                if field == "original" and field not in entry:
                    continue
                label = self.require(entry, field, key, text, "应为非空标签")
                if label is None:
                    continue
                if reason := fixed_label_error(label, original=field == "original"):
                    self.add("fixed_text.label", f"{key}.{field}", reason)
                else:
                    self.fixed_text.add(strip_whitespace(label))

    def check_charts(self):
        charts = self.object("chart")
        if "chart" in self.style and isinstance(self.style["chart"], dict) and not charts:
            self.add("chart.empty", "chart", "至少填写模板用到的一种图表，无图表时填写一套默认样式")
        palette = self.style.get("color")
        fonts = self.style.get("font")
        sizes = self.style.get("size_pt")
        roles = {key: mapping if isinstance(mapping, dict) else {} for key, mapping in
                 (("color", palette), ("font", fonts), ("size_role", sizes))}

        def color_role(value):
            if not text(value):
                return False
            if valid_hex(roles["color"].get(value)):
                return True
            series = roles["color"].get("data")
            indexed = re.fullmatch(r"data[-_]([1-9][0-9]*)", value)
            return bool(indexed and isinstance(series, list) and int(indexed[1]) <= len(series))

        def reference_color(value):
            return text(value) and (value in CHART_COLOR_FALLBACKS
                                    or (not value.startswith("data-") and color_role(value)))

        def check_reference(reference, key):
            if isinstance(reference, str):
                # The converter still accepts prose and extracts an explicitly written width.
                if (width := re.search(r"(\d+(?:\.\d+)?)\s*磅", reference)) and float(width[1]) > 30:
                    self.add("field.invalid", f"{key}.pt", "参照线线宽应在 0 至 30 磅之间")
                return
            if not isinstance(reference, dict):
                self.add("field.invalid", key, "参照线样式应为对象，可兼容旧版说明文字")
                return
            if "color" in reference:
                self.require(reference, "color", key, reference_color, "应为转换器认得的颜色角色名", "chart.color_role")
            if "pt" in reference:
                self.require(reference, "pt", key, lambda v: number(v) and 0 <= v <= 30, "参照线线宽应在 0 至 30 磅之间")
            if "dash" in reference:
                self.require(reference, "dash", key, lambda v: isinstance(v, str) or v is None, "线型应为文字或 null")
            label = reference.get("label", {})
            if isinstance(label, str):
                return
            label_key = f"{key}.label"
            if not isinstance(label, dict):
                self.add("field.invalid", label_key, "参照线标签应为对象，可兼容旧版说明文字")
                return
            if "show" in label:
                self.require(label, "show", label_key, lambda v: type(v) is bool, "应为布尔值")
            if label.get("show") is False:
                return
            if "position" in label:
                self.require(label, "position", label_key, lambda v: v in LABEL_POSITIONS,
                             "应为转换器认得的标签位置，如上方、下方、左侧、右侧。量到的偏移写进 note", "chart.position")
            if "color" in label:
                self.require(label, "color", label_key, reference_color, "应为转换器认得的颜色角色名", "chart.color_role")
            if "pt" in label:
                self.require(label, "pt", label_key, lambda v: number(v) and 1 <= v <= 400, "标签字号应在 1 至 400 磅之间")
            for role in ("font", "size_role"):
                if role in label:
                    self.require(label, role, label_key, lambda v: text(v) and v in roles[role],
                                 "应为已声明的角色名", "chart.role")

        for name, design in charts.items():
            path = f"chart.{name}"
            if name not in CHART_KINDS:
                self.add("chart.kind", path, "图表类型应为 bar、barh、line、pie、donut 或 combo")
            if not isinstance(design, dict):
                self.add("field.invalid", path, "应为图表样式对象")
                continue
            self.require(design, "series_colors", path, lambda v: strings(v) and bool(v) and all(map(color_role, v)),
                         "应列出 color 中的颜色角色名", "chart.color_role")
            if "gap_width_pct" in design:
                self.require(design, "gap_width_pct", path, lambda v: number(v) and 0 <= v <= 500,
                             "原生柱间距应为 0–500；做不到的形状另记 conflicts", "chart.gap_width")
            if "line_pt" in design:
                self.require(design, "line_pt", path, positive, "应为正数磅值")
            if "from_pages" in design:
                self.require(design, "from_pages", path, lambda v: self.page_list(v, allow_empty=True),
                             "应为范围内的原稿页码列表，默认样式可用空列表")
            if "reference" in design:
                check_reference(design["reference"], f"{path}.reference")
            variants = design.get("variants")
            if isinstance(variants, dict):
                for variant, override in variants.items():
                    if isinstance(override, dict) and "reference" in override:
                        check_reference(override["reference"], f"{path}.variants.{variant}.reference")
            for part in ("value_labels", "category_labels", "value_axis", "gridlines", "axis_line", "legend", "markers"):
                if part not in design:
                    continue
                key = f"{path}.{part}"
                record = self.require(design, part, path, lambda v: isinstance(v, dict), "应为图表子样式对象")
                if not record:
                    continue
                if "show" in record:
                    self.require(record, "show", key, lambda v: type(v) is bool, "应为布尔值")
                for field in ("pt", "size_px"):
                    if field in record:
                        self.require(record, field, key, positive, "应为正数")
                if "color" in record:
                    self.require(record, "color", key, color_role, "应为 color 中的颜色角色名", "chart.color_role")
                for role in ("font", "size_role"):
                    if role in record:
                        self.require(record, role, key, lambda v: text(v) and v in roles[role], "应为已声明的角色名", "chart.role")
                if part == "value_labels" and "position" in record:
                    self.require(record, "position", key, lambda v: v in LABEL_POSITIONS,
                                 "应为转换器认得的位置词：柱顶、柱顶外、柱内顶、居中、底部（柱和条），点的上方、下方、左侧、右侧"
                                 "（折线）；量到的偏移写进 note", "chart.position")
                if part == "legend" and "position" in record:
                    self.require(record, "position", key, lambda v: v in LEGEND_POSITIONS,
                                 "应为转换器认得的位置词：底部、顶部、左侧、右侧", "chart.position")

    def check_provenance(self):
        root = self.object("provenance")
        if not isinstance(self.style.get("provenance"), dict):
            return

        def read_sources(mapping, prefix=""):
            for key, value in mapping.items():
                path = f"{prefix}.{key}" if prefix else key
                if isinstance(value, dict):
                    read_sources(value, path)
                elif text(value) and SOURCE.fullmatch(value.strip()):
                    self.provenance[path] = value.strip()
                else:
                    self.add("provenance.format", f"provenance.{path}",
                             "应为 designed、theme、default 或有说明的 measured:、converted:、judged:")

        def check(value, path):
            if self.source_for(path):
                return
            if isinstance(value, dict) and value and any(key.startswith(path + ".") for key in self.provenance):
                for key, item in value.items():
                    check(item, f"{path}.{key}")
            elif isinstance(value, list) and value and any(key.startswith(path + ".") for key in self.provenance):
                for index, item in enumerate(value):
                    check(item, f"{path}.{index}")
            else:
                self.add("provenance.missing", f"provenance.{path}", "缺少此字段的来源")

        read_sources(root)
        for name, value in self.style.items():
            if name not in ("schema", "provenance", "pages", "layout_name"):
                check(value, name)
        sizes = self.style.get("size_pt")
        if self.input == "images" and isinstance(sizes, dict):
            missed = [role for role in sizes if not self.source_for(f"size_pt.{role}").startswith("converted:")]
            if missed:
                self.add("provenance.converted", "provenance.size_pt",
                         "只有图时，换算字号来源要用 converted: 并交代方法", roles=missed)

    def source_for(self, path):
        while path:
            if path in self.provenance:
                return self.provenance[path]
            path = path.rpartition(".")[0]
        return ""

    def check_components(self):
        for i, value in enumerate(self.list("components")):
            key = f"components.{i}"
            if not isinstance(value, dict):
                self.add("field.invalid", key, "应为组件对象")
                continue
            name = self.require(value, "name", key, lambda v: text(v) and COMPONENT_NAME.fullmatch(v),
                                "组件名应为英文小写，词之间用连字符")
            cls = self.require(value, "class", key,
                               lambda v: text(v) and bool(re.fullmatch(r"c-[a-z0-9][a-z0-9-]*", v)),
                               "类名应以 c- 开头")
            self.paragraphs(value, ("what_for", "repeat", "grows", "usage", "native_notes"), key)
            css = self.require(value, "css", key, lambda v: type(v) is bool, "应为布尔值，表示是否写了样式")
            self.require(value, "from_pages", key, lambda v: self.page_list(v, allow_empty=self.origin.get("kind") == "builtin"),
                         "应为范围内的原稿页码列表")
            capacity = self.require(value, "capacity", key, lambda v: isinstance(v, dict), "应为含 max、comfortable、unit 的对象")
            if capacity is not None:
                for entry in ("max", "comfortable"):
                    self.require(capacity, entry, f"{key}.capacity", lambda v: type(v) is int and v >= 0, "应为非负整数")
                self.paragraphs(capacity, ("unit",), f"{key}.capacity")
                largest, comfortable = capacity.get("max"), capacity.get("comfortable")
                if type(largest) is int and type(comfortable) is int and largest < comfortable:
                    self.add("component.capacity", f"{key}.capacity", "comfortable 不能大于 max")
            raw_parts = self.require(value, "parts", key, lambda v: isinstance(v, list), "应为槽对象列表")
            parts, slots = set(), {}
            if raw_parts and all(isinstance(part, str) for part in raw_parts):
                self.add("component.parts_shape", f"{key}.parts", "每个槽应改成 {name, what} 对象，写明槽用途")
                parts.update(raw_parts)
            else:
                for j, part in enumerate(raw_parts or []):
                    part_key = f"{key}.parts.{j}"
                    if not isinstance(part, dict):
                        self.add("component.parts_shape", part_key, "应为含 name、what 的槽对象")
                        continue
                    slot = self.require(part, "name", part_key, text, "应为非空槽名")
                    self.paragraphs(part, ("what",), part_key)
                    if slot in parts:
                        self.add("component.part_duplicate", part_key, f"槽名重复：{slot}")
                    if slot:
                        parts.add(slot)
                        slots[slot] = part, part_key
                        self.check_slot_size(part, part_key, required=False)
            if name in self.components or cls in self.classes:
                self.add("component.duplicate", key, "组件名和类名应各自唯一")
            elif name:
                self.components[name] = {"parts": parts, "slots": slots, "class": cls, "css": css,
                                         "seen": set(), "text_slots": set(), "samples": set()}
                if cls:
                    self.classes[cls] = name
        if self.components and not (self.pack / "components.md").is_file():
            self.add("component.docs", "components", "缺少 components.md 组件说明", warning=True)

    def check_slot_size(self, part, key, *, required):
        if required or "width_px" in part:
            self.require(part, "width_px", key, positive, "文字槽应填写可用宽度（像素）")
        if required or "width_from" in part:
            self.paragraphs(part, ("width_from",), key)
        if required or "chars_per_line" in part:
            self.require(part, "chars_per_line", key, lambda v: type(v) is int and v > 0, "应为每行可放的正整数字数")

    def component_refs(self, value, key):
        values = self.require(value, "components", key, strings, "应为组件名列表")
        for name in values or []:
            if name not in self.components:
                self.add("component.unknown", f"{key}.components", f"组件未声明：{name}")
        return set(values or [])

    def check_sample_parts(self, path, slide, declared, report):
        seen = set()
        for node in slide.iterdescendants():
            if not isinstance(node.tag, str) or in_native_preview(node):
                continue
            owners = [self.classes[name] for name in classes(node) if name in self.classes]
            seen.update(owners)
            slot = node.get("data-part")
            if slot is None:
                continue
            scope = owners
            if not scope:
                for level in node.iterancestors():
                    if level is slide:
                        break
                    scope = [self.classes[name] for name in classes(level) if name in self.classes]
                    if scope:
                        break
            details = {"line": node.sourceline, "selector": element_name(node), "attribute": "data-part", "value": slot}
            fitting = [name for name in scope if slot in self.components[name]["parts"]]
            if fitting:
                for name in fitting:
                    self.components[name]["seen"].add(slot)
                    if slot_needs_width(node, slide):
                        self.components[name]["text_slots"].add(slot)
            elif scope:
                report("html.part_unknown", path, f"槽没有在组件 {' / '.join(scope)} 中声明", **details)
            else:
                report("html.part_unowned", path, "槽没有落在已声明的组件类内", **details)
        for name in sorted(seen):
            self.components[name]["samples"].add(path)
        if declared is not None:
            for name in sorted((declared & self.components.keys()) - seen):
                report("html.component_missing", path, f"样张声明用了 {name}，HTML 找不到该组件类")
            for name in sorted(seen - declared):
                report("html.component_unlisted", path, f"HTML 用了组件 {name}，样张清单未列出")
            for name in sorted(seen & declared):
                if self.components[name]["css"] is False:
                    report("html.component_without_css", path, f"{name} 标为 css:false，出稿时不可用", warning=True)

    def inspect_sample(self, path, declared):
        sample = str(path.relative_to(self.pack))

        def report(code, place, message, **details):
            self.issues.add(code, place, message, sample=sample, **details)

        slide, nodes = inspect_markup(path, report, self.fixed_text)
        if slide is not None:
            self.check_sample_parts(path, slide, declared, report)
        if nodes:
            check_css(self.pack, path, nodes, report, on_font_file=self.check_font_file)
        self.checked_samples += 1

    def check_samples(self):
        samples = self.list("samples")
        if len(samples) > 12:
            self.add("sample.count", "samples", "样张超过默认上限 12 页", warning=True)
        files = set()
        for i, value in enumerate(samples):
            key = f"samples.{i}"
            if not isinstance(value, dict):
                self.add("field.invalid", key, "应为样张对象")
                continue
            ref = self.require(value, "file", key, lambda v: text(v) and SAMPLE_NAME.fullmatch(v)
                               and page_number(Path(v).stem) is not None, "应为 samples/pNN.html")
            self.paragraphs(value, ("what_for", "usage"), key)
            self.require(value, "from_pages", key, self.page_list, "应为范围内的原稿页码列表")
            fidelity = self.require(value, "fidelity", key, lambda v: isinstance(v, str) and v in FIDELITY,
                                    "应为照用、近似或降级")
            if fidelity in ("近似", "降级"):
                self.require(value, "gaps", key, text, "说明和原页的差距")
            if "layout_name" in value and self.input != "pptx":
                self.add("sample.layout_name", f"{key}.layout_name", "layout_name 只给 pptx 原件的样张使用")
            self.check_hint(value, key)
            declared = self.component_refs(value, key)
            if ref and (path := contained_file(self.pack, ref)):
                if ref in self.samples:
                    self.add("sample.duplicate", f"{key}.file", "样张文件重复")
                    continue
                self.samples[ref] = value
                files.add(path)
                self.inspect_sample(path, declared if strings(value.get("components")) else None)
            elif ref:
                self.add("sample.file", f"{key}.file", f"样张文件不存在或越出风格包：{ref}")

        for path in sorted((self.pack / "samples").glob("p*.html")):
            if not path.resolve().is_relative_to(self.pack) or path.resolve() in files:
                continue
            self.issues.add("sample.unlisted", path, "文件在 samples 目录中，样张清单未声明", warning=True)
            self.inspect_sample(path.resolve(), None)

        for name, entry in self.components.items():
            missing = sorted(entry["parts"] - entry["seen"])
            if missing and entry["samples"]:
                self.add("component.parts_unseen", f"components.{name}.parts",
                         "这些声明的槽还没在现有样张里出现，确认是否为可选槽",
                         warning=True, parts=missing)
            for slot in sorted(entry["text_slots"] & entry["slots"].keys()):
                value, key = entry["slots"][slot]
                self.check_slot_size(value, key, required=True)

    def check_conflicts(self):
        for i, value in enumerate(self.list("conflicts")):
            key = f"conflicts.{i}"
            if not isinstance(value, dict):
                self.add("field.invalid", key, "应为冲突项对象")
                continue
            self.require(value, "pages", key, self.page_list, "应为范围内的原稿页码列表")
            self.require(value, "kind", key, lambda v: isinstance(v, str) and v in CONFLICT_KINDS,
                         "应为标题、字号、字体、图片、地图、原生做不到、页框或其他")
            self.paragraphs(value, ("what", "recommend", "cost"), key)
            if "user_choice" in value:
                self.require(value, "user_choice", key, lambda v: isinstance(v, str), "用户选择应为文字")

    def check_pages(self, path):
        self.source = str(path)
        try:
            pages = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            self.add("pages.file", "$", f"逐页记录读不了：{exc}")
            return 0
        if isinstance(pages, dict):
            pages = pages.get("pages")
        if not isinstance(pages, list):
            self.add("pages.format", "$", "逐页记录应为列表或包含 pages 列表的对象")
            return 0
        indexed, relations = set(), []
        for index, record in enumerate(pages):
            key = f"rows.{index}"
            if not isinstance(record, dict):
                self.add("pages.record", key, "应为逐页记录对象")
                continue
            page = self.require(record, "n", key, self.page, "应为范围内的原稿页码")
            if page is not None:
                if page in indexed:
                    self.add("pages.duplicate", f"{key}.n", f"页码重复：{page}")
                indexed.add(page)
            kind = self.require(record, "type", key, lambda v: isinstance(v, str) and v in self.page_types,
                                "应用共用页功能词、正文、致谢、说明或广告", "pages.type")
            self.check_hint(record, key)
            same = self.require(record, "same_as", key, lambda v: v is None or self.page(v),
                                "应为代表页的页码，自己是代表页时写 null")
            if same is not None:
                relations.append((page, same, key))
            layers = self.require(record, "layers", key, lambda v: isinstance(v, dict),
                                  "应为有 bg、decor、frame、content 的对象", "pages.layers")
            if layers is not None:
                self.paragraphs(layers, ("bg", "decor", "frame", "content"), f"{key}.layers")
            self.component_refs(record, key)
            if "size_roles" in record:
                sizes = self.style.get("size_pt")
                roles = self.require(record, "size_roles", key, strings, "应为字号角色列表")
                if roles is not None and isinstance(sizes, dict):
                    for index, role in enumerate(roles):
                        if role not in sizes:
                            self.add("size.unknown_role", f"{key}.size_roles.{index}", "字号角色未在 size_pt 声明")
            self.paragraphs(record, ("fill",), key)
            for field in ("usage_original", "usage_zh", "notes"):
                self.require(record, field, key, lambda v: isinstance(v, str), "应为文字，无内容时写空字符串")
            fidelity = self.require(record, "fidelity", key, lambda v: isinstance(v, str) and v in FIDELITY | {"不收"},
                                    "应为照用、近似、降级或不收")
            sample = self.require(record, "sample", key, lambda v: v is None or (text(v) and SAMPLE_NAME.fullmatch(v)),
                                  "应为 samples/pNN.html 或 null", "pages.sample_format")
            if kind in EXCLUDED_PAGE_TYPES or fidelity == "不收":
                if kind in EXCLUDED_PAGE_TYPES and fidelity != "不收":
                    self.add("pages.excluded_fidelity", f"{key}.fidelity", f"「{kind}」页的档位应为「不收」")
                if not text(record.get("notes")):
                    self.add("pages.excluded_note", f"{key}.notes", "不收的页应写明理由")
            if "no_sample_reason" in record:
                self.paragraphs(record, ("no_sample_reason",), key)
            elif ("same_as" in record and record["same_as"] is None and "sample" in record and
                  record["sample"] is None and fidelity in FIDELITY):
                self.add("pages.no_sample_reason", f"{key}.no_sample_reason",
                         "独立排法未写样张时，要把理由放在 no_sample_reason",
                         warning=text(record.get("notes")))
            if sample is not None and sample not in self.samples:
                self.add("pages.sample", f"{key}.sample", "样张未在 style.json 声明或文件不存在")
            if sample is not None and self.samples.get(sample, {}).get("from_pages"):
                declared = self.samples[sample]["from_pages"]
                if isinstance(declared, list) and page is not None and page not in declared:
                    self.add("pages.sample_source", f"{key}.sample", "页码不在该样张的 from_pages 中", warning=True)
            if "borrowed_for" in record:
                function = self.require(record, "borrowed_for", key,
                                        lambda v: isinstance(v, str) and v in self.page_functions,
                                        "应写借用到的共用页面功能，如「结尾」")
                if function is not None and page is not None and not any(
                        isinstance(entry.get("from_pages"), list) and page in entry["from_pages"]
                        for entry in self.samples.values()):
                    self.add("pages.borrowed_for", f"{key}.borrowed_for", "源页应列在对应样张的 from_pages 中")
        for page, same, key in relations:
            if same == page or same not in indexed:
                self.add("pages.same_as", f"{key}.same_as", "应指向另一条已记录的代表页")
        if type(self.total) is int and self.total > 0 and len(indexed) != self.total:
            self.add("pages.count", "$", f"逐页记录应覆盖原稿 {self.total} 页，实有 {len(indexed)} 个有效页码")
        return len(pages)

    def check(self):
        self.require(self.style, "schema", "", lambda v: v == "style-pack/0.3", "应为 style-pack/0.3", "schema.version")
        self.check_origin_page()
        self.check_misc()
        self.check_fixed_text()
        self.check_colors()
        self.check_fonts()
        self.check_sizes()
        self.check_charts()
        self.check_checks()
        self.check_components()
        self.check_samples()
        self.check_conflicts()
        self.check_provenance()


def validate(args):
    pack = args.pack.resolve()
    functions, relations = read_vocab(args.vocab)
    issues = Issues(pack)
    try:
        style = json_file(pack / "style.json")
    except InputError as exc:
        issues.add("style.file", "style.json", str(exc))
        checked, samples = 0, 0
    else:
        check = StyleCheck(pack, style, issues, functions, relations)
        check.check()
        checked = check.check_pages(args.pages) if args.pages else 0
        samples = check.checked_samples
    result = {"pack": str(pack), "valid": not issues.errors, "sample_html_checked": samples,
              "page_records_checked": checked, "vocabulary": sorted(functions | relations),
              "errors": issues.errors, "warnings": issues.warnings}
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        atomic_json(args.out, result)
    return result


if __name__ == "__main__":
    parser = Parser(description=__doc__)
    parser.add_argument("pack", type=Path, help="风格包目录")
    parser.add_argument("--pages", type=Path, help="可选逐页记录 pages.json")
    parser.add_argument("--vocab", type=Path, help="从 HTML 约定第六节之一读取词表")
    parser.add_argument("--out", type=Path, help="另外写一份校验结果 JSON")
    sys.exit(run(parser, validate))
