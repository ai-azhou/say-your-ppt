"""Style-pack roles, slide geometry, and the documented capacity conventions."""

from dataclasses import dataclass
import math
from pathlib import Path
import re

from _deck import InputError, read_json


@dataclass(frozen=True)
class Box:
    """A slide rectangle in inches."""

    x: float
    y: float
    w: float
    h: float

    @property
    def right(self):
        return self.x + self.w

    @property
    def bottom(self):
        return self.y + self.h

    def intersect(self, other):
        x, y = max(self.x, other.x), max(self.y, other.y)
        return Box(x, y, max(0, min(self.right, other.right) - x),
                   max(0, min(self.bottom, other.bottom) - y))


COLOR_KEYS = (
    "bg", "bg_alt", "surface", "text_1", "text_2", "text_3", "rule", "hair",
    "accent", "accent_soft", "on_accent", "good", "warn", "bad",
)
SIZE_KEYS = ("display", "title", "subtitle", "body", "label", "caption",
             "footnote", "number_hero", "number")
FLOOR = {"title": 28, "body": 14, "footnote": 10, "label": 10.5, "chart_label": 10.5}
LABEL_ROLES = {"label", "chart_label"}
HAN_TEXT = re.compile(r"[\u3007\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U000323af]")
FONT_KEYS = ("title", "body", "number", "label")
COUNT_FIELD = {"agenda": "items", "kpi": "items", "compare": "rows", "timeline": "steps",
               "table": "rows", "closing": "items", "points": "items"}
EFFECT_NAMES = {"出现": "appear", "淡入": "fade", "颜色强调": "color", "字体颜色": "color",
                "appear": "appear", "fade": "fade", "color": "color"}


def default_floors(variant):
    if variant == "stage":
        return {**FLOOR, "body": 18, "label": 14, "chart_label": 14}
    return dict(FLOOR)


def contrast(foreground, background):
    def luminance(color):
        rgb = [int(color[index:index + 2], 16) / 255 for index in (0, 2, 4)]
        linear = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in rgb]
        return sum(component * weight for component, weight in zip(linear, (0.2126, 0.7152, 0.0722)))

    dark, light = sorted((luminance(foreground), luminance(background)))
    return (light + 0.05) / (dark + 0.05)


def _positive(value, field, allow_zero=False):
    if type(value) not in (float, int) or not math.isfinite(value) or value < 0 or (not allow_zero and not value):
        raise InputError(f"style.json 的 {field} 应是有效的{'非负' if allow_zero else '正'}数")
    return float(value)


class Style:
    def __init__(self, directory, fonts_dir=None):
        self.directory = directory
        self.data = read_json(directory / "style.json")
        try:
            if self.data["schema"] not in {"style-pack/0.1", "style-pack/0.2"}:
                raise InputError("style.json 的 schema 应为 style-pack/0.1 或 style-pack/0.2")
            self.colors = self.data["color"]
            optional_colors = [key for key in ("title", "accent_2") if key in self.colors]
            for key, value in [(key, self.colors[key]) for key in (*COLOR_KEYS, *optional_colors)] + [
                ("data", color) for color in self.colors["data"]
            ]:
                if not isinstance(value, str) or re.fullmatch(r"[0-9a-fA-F]{6}", value) is None:
                    raise InputError(f"style.json 的 color.{key} 应使用六位十六进制颜色")
            if not self.colors["data"]:
                raise InputError("style.json 的 color.data 至少应有一个系列色")
            self.colors = {key: value.upper() if isinstance(value, str) else value
                           for key, value in self.colors.items()}

            self.fonts = self.data["font"]
            for key in FONT_KEYS:
                for script in ("latin", "ea"):
                    value = self.fonts[key][script]
                    if not isinstance(value, str) or not value.strip():
                        raise InputError(f"style.json 的 font.{key}.{script} 应填写字体名")
            self.fonts_dir, self.font_files, self.font_warnings = self._locate_fonts(fonts_dir)
            self.sizes = {key: _positive(self.data["size_pt"][key], f"size_pt.{key}")
                          for key in SIZE_KEYS}
            self.floors = {key: _positive(value, f"floor_pt.{key}")
                           for key, value in self.data.get("floor_pt", {}).items()}
            self.leading = {key: value
                            for key, value in self.data.get("line_height", {}).items()
                            if key in ("title", "body", "number", "quote")}

            page = self.data["page"]
            self.width = _positive(page["width_in"], "page.width_in")
            self.height = _positive(page["height_in"], "page.height_in")
            values = page.get("safe_margin_in", page.get("safe_in"))
            if isinstance(values, dict):
                values = [values[side] for side in ("left", "top", "right", "bottom")]
            if len(values) != 4:
                raise InputError("style.json 的四边页边距应分别填写左、上、右、下")
            self.margins = tuple(_positive(value, "page.safe_in", allow_zero=True) for value in values)
            self.pages = self.data["pages"]
            self.semantics = self.data.get("semantics", {})
            motion = self.data.get("motion", {})
            allowed = self._effect_names(motion.get("allowed", list(EFFECT_NAMES)))
            self.effects = allowed - self._effect_names(motion.get("not_allowed", []))
        except InputError:
            raise
        except (KeyError, TypeError, AttributeError) as exc:
            raise InputError(f"style.json 缺少有效的风格字段（{exc}）") from exc

    @staticmethod
    def _effect_names(values):
        if not isinstance(values, list) or not all(isinstance(value, str) for value in values):
            raise InputError("style.json 的 motion.allowed 和 motion.not_allowed 应为效果名数组")
        names = [re.split(r"[（(]", value, maxsplit=1)[0].strip().lower() for value in values]
        return {EFFECT_NAMES[name] for name in names if name in EFFECT_NAMES}

    def _locate_fonts(self, explicit):
        script_root = Path(__file__).resolve().parents[1]
        if explicit is not None:
            if not explicit.is_dir():
                raise InputError(f"--fonts 目录不存在：{explicit}")
            directory = explicit.resolve()
        else:
            choices = (self.directory.resolve().parent.parent / "fonts", script_root / "fonts",
                       script_root.parent / "fonts")
            directory = next((path for path in choices if path.is_dir()), None)
        files = {}
        missing = set()
        for role, font in self.fonts.items():
            refs = font.get("file", [])
            if isinstance(refs, str):
                refs = [refs]
            paths = []
            for ref in refs:
                relative = Path(ref)
                if relative.is_absolute() or ".." in relative.parts or not relative.parts:
                    raise InputError(f"font.{role}.file 应填写技能根目录下的相对字体路径")
                parts = relative.parts[1:] if relative.parts[0] == "fonts" else relative.parts
                path = directory.joinpath(*parts) if directory else None
                if path is not None and path.is_file():
                    paths.append(path)
                else:
                    missing.add(ref)
            files[role] = tuple(paths)
        return directory, files, sorted(missing)

    def line_points(self, role, size, scale):
        value = self.leading.get(role, 1.2)
        if isinstance(value, dict):
            unit = value.get("unit")
            value = _positive(value.get("value"), f"line_height.{role}.value")
            if unit in {"pt", "points"}:
                return max(1.12 * size, value * scale)
            if unit in {"%", "percent"}:
                value /= 100
        else:
            value = _positive(value, f"line_height.{role}")
            if value > 4:
                return max(1.12 * size, value * scale)
        return max(1.12, value) * size

    def floor(self, category, variant):
        if category in LABEL_ROLES:
            floor = self.floors.get("label", FLOOR[category])
            return max(floor, 14) if variant == "stage" else floor
        floor = max(FLOOR[category], self.floors.get(category, 0))
        if category == "body" and variant == "stage":
            floor = max(18, floor, self.floors.get("body_on_stage", 0))
        return floor

    def boxes(self, page_type, width, height):
        factor = width / self.width
        margins = [max(0.5, x * factor) for x in self.margins]
        left, top, right, bottom = margins
        safe = Box(left, top, width - left - right, height - top - bottom)
        if page_type in {"points", "picture"} and page_type not in self.pages:
            body = Box(safe.x, safe.y + 0.85 * factor, safe.w, safe.h - 0.85 * factor)
            return safe, body, factor
        try:
            values = self.pages[page_type]["safe_box_in"]
            if not isinstance(values, list) or len(values) != 4:
                raise InputError(f"pages.{page_type}.safe_box_in 应有四个尺寸")
            design = Box(*(_positive(value, f"pages.{page_type}.safe_box_in", i < 2) * factor
                           for i, value in enumerate(values)))
        except (KeyError, TypeError) as exc:
            raise InputError(f"style.json 缺少 pages.{page_type}.safe_box_in") from exc

        area = safe.intersect(design)
        if area.w <= 0 or area.h <= 0:
            raise InputError(f"pages.{page_type}.safe_box_in 在安全页边距内没有可用空间")
        return safe, area, factor

    def capacity(self, page):
        """Older packs provide guidance in prose. Only structured capacities are limits."""
        kind = page["type"]
        capacity = self.pages.get(kind, {}).get("capacity", "")
        if isinstance(capacity, dict):
            self._structured_capacity(page, capacity)
        elif not isinstance(capacity, str):
            raise InputError(f"pages.{kind}.capacity 应是容量对象或旧版说明文本")

    @staticmethod
    def _structured_capacity(page, capacity):
        maximum = capacity.get("max")
        if type(maximum) is not int or maximum < 1:
            raise InputError("风格包的 capacity.max 应为正整数")
        comfortable = capacity.get("comfortable")
        if comfortable is not None and (type(comfortable) is not int or not 1 <= comfortable <= maximum):
            raise InputError("风格包的 capacity.comfortable 应是小于或等于 max 的正整数")
        unit = capacity.get("unit", "项")
        if not isinstance(unit, str):
            raise InputError("风格包的 capacity.unit 应为文字")
        kind = page["type"]
        field = COUNT_FIELD.get(kind)
        if kind == "table" and "列" in unit:
            count = len(page["header"])
        elif field:
            count = len(page[field])
        elif kind == "chart":
            count = len(page["chart"]["series" if "系列" in unit else "categories"])
        elif kind == "checklist":
            count = len(page["unsourced"])
        elif "字" in unit:
            count = len(page.get("text", page.get("title", page.get("caption", ""))).replace("\n", ""))
        else:
            return
        if count > maximum:
            raise InputError(f"页面内容有 {count} {unit}，超过此风格包上限 {maximum}，请改短或拆页")

    def status(self, role):
        """Return the ink role and bold flag for a supplied semantic status."""
        if role is None:
            return "text_1", False
        status = self.semantics.get("status", {})
        if role in status:
            rule = status[role]
            if not isinstance(rule, dict) or rule.get("color", "text_1") not in COLOR_KEYS:
                raise InputError(f"style.json 的 semantics.status.{role} 须指定有效的颜色角色")
            return rule.get("color", "text_1"), bool(rule.get("bold", False))
        if "good_warn_bad" in self.semantics:
            if role == "good" and "bold_black" in self.semantics:
                return "text_1", True
            return "text_3", False
        if role == "neutral":
            return "text_2", False
        if role == "bad" and "坏的状态" in self.semantics:
            return "bad", True
        if "坏的状态" in self.semantics:
            return "text_1", True
        return role, True
