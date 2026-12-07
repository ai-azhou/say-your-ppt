"""Shared slide helpers. All ordinary text remains native PowerPoint text."""

from collections.abc import Callable
from dataclasses import dataclass, field
import re

from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.util import Inches, Pt

from _deck import InputError
from _metrics import FontCatalog, char_units
from _package import A, NS, get_contract, node, set_contract, tag
from _style import Box, contrast


ROLE_FONT = {"display": "title", "title": "title", "subtitle": "body", "body": "body",
             "label": "label", "chart_label": "body", "caption": "body", "footnote": "body", "number_hero": "number",
             "number": "number"}
ALIGN = {"left": PP_ALIGN.LEFT, "right": PP_ALIGN.RIGHT, "center": PP_ALIGN.CENTER}
LATIN_WORD = re.compile(r"[!-~]+|\s+|.", re.DOTALL)
PAD_FACTOR = 1.065


def suggested_lines(text, units, advance=char_units):
    lines = 0
    for explicit_line in text.replace("\v", "\n").split("\n"):
        used = 0
        lines += 1
        pending_space = 0
        for token in LATIN_WORD.findall(explicit_line):
            width = advance(token)
            if token.isspace():
                pending_space += width
                continue
            if used and (used + pending_space + width > units) and width <= units:
                lines += 1
                used = 0
            if used:
                used += pending_space
            pending_space = 0
            if width > units:
                # A word wider than its box wraps at character boundaries in Office.
                for char in token:
                    cw = advance(char)
                    if used and used + cw > units:
                        lines += 1
                        used = 0
                    used += cw
            else:
                if used and used + width > units:
                    lines += 1
                    used = 0
                used += width
    return lines


def soft_wrap(text, fit):
    """For a two-line block, prefer a clause or space to a trailing glyph."""
    if fit.lines != 2 or "\n" in text or "\v" in text:
        return text
    advance = fit._advance
    middle = advance(text) * 0.56
    breaks = []
    for match in re.finditer(r"[，、；。！？：,; ]+", text):
        index = match.end()
        left = text[:index].rstrip()
        right = text[index:].lstrip()
        if left and left[-1].isdigit() and right.startswith(tuple("年月日个万亿元处条步名位项分秒")):
            continue
        before = advance(left)
        after = advance(right)
        if min(before, after) >= middle * 0.33 and max(before, after) <= fit.units:
            breaks.append((abs(before - middle), index))
    if not breaks:
        return text
    index = min(breaks)[1]
    return text[:index] + "\v" + text[index:]


def rgb(color):
    return RGBColor.from_string(color)


def text_category(role):
    if role in {"display", "title"}:
        return "title"
    if role in {"footnote", "source", "footer", "page-number", "page_number"}:
        return "footnote"
    if role in {"label", "chart_label"}:
        return role
    return "body"


def _bold_font(properties):
    return properties.get("weight", "").lower() in {"bold", "semibold", "heavy", "black"}


def font_xml(font, properties, size, color, bold=None):
    font.name = properties["latin"]
    font.size = Pt(size)
    font.bold = _bold_font(properties) if bold is None else bold
    font.color.rgb = rgb(color)
    rpr = font._element
    rpr.set("lang", "zh-CN")
    for script, family in (("ea", properties["ea"]), ("cs", properties["latin"])):
        child = rpr.find(tag(A, script))
        if child is None:
            child = node(rpr, A, script)
        child.set("typeface", family)


@dataclass(frozen=True)
class TextFit:
    size: float
    leading: float
    lines: int
    units: float
    first_height: float
    width: float = 0
    _advance: Callable[[str], float] = field(default=char_units, repr=False, compare=False)

    @property
    def height(self):
        return self.first_height + (self.lines - 1) * self.leading


@dataclass(frozen=True)
class Text:
    """One named text block supplied to a stack or row renderer."""

    name: str
    value: str | list[dict]
    role: str = "body"
    color: str = "text_1"
    size: float | None = None
    font: str | None = None
    align: str = "left"
    bold: bool | None = None


def _fragments(value):
    if isinstance(value, str):
        return [{"text": value}]
    if not isinstance(value, list):
        raise InputError("文字应是字符串或含 text、color、bold 的分段列表")
    for fragment in value:
        if (not isinstance(fragment, dict) or not isinstance(fragment.get("text"), str)
                or ("color" in fragment and not isinstance(fragment["color"], str))
                or ("bold" in fragment and type(fragment["bold"]) is not bool)):
            raise InputError("每个文字分段应填写 text，color 用文本，bold 用真假值")
    return value


class Context:
    """Per-slide public renderer context. Coordinates and dimensions are inches."""

    def __init__(self, slide, style, presentation, page, variant, number, deck_dir, *,
                 total, chapter, chapters, meta, has_chrome=False):
        self.slide = slide
        self.style = style
        self.variant = variant
        self.number = number
        self.total = total
        self.chapter = chapter
        self.chapters = chapters
        self.meta = meta
        self.has_chrome = has_chrome
        self.allow_emphasis = True
        self._title = page.get("title")
        self._title_em = page.get("title_em")
        self._font_catalog = FontCatalog(path for files in style.font_files.values() for path in files)
        self.deck_dir = deck_dir
        self.palette = style.colors
        self.safe, self._layout_box, self.scale = style.boxes(
            page["type"], presentation.slide_width.inches, presentation.slide_height.inches
        )
        self.gap = 0.16 * self.scale
        self.background = self.palette["bg"]
        self.slide.background.fill.solid()
        self.slide.background.fill.fore_color.rgb = rgb(self.background)
        self.elements = {}

        self._footer = Text("source", page.get("source", ""), "footnote", "text_3")
        self._page_number = Text("page-number", f"{number:02}", "footnote", "text_3", align="right")
        height = self.measure(self._page_number.value, 0.65, "footnote").height
        self._footer_y = self.safe.bottom - height
        self._handout = Text("handout", page.get("handout", ""), "body", "text_2")
        self.handout_box = None
        self.own_handout = False
        self._content_top = self.safe.y
        self._footer_clearance = self._footer_y - self.gap * 1.2
        self._default_handout_box = None
        if variant == "handout" and self._handout.value:
            fit = self.measure(self._handout.value, self.safe.w, "body")
            self._default_handout_box = Box(self.safe.x, self._footer_clearance - fit.height,
                                            self.safe.w, fit.height)

    @property
    def _body_bottom(self):
        if self._default_handout_box is not None and self.handout_box is None and not self.own_handout:
            return self._default_handout_box.y - self.gap * 1.65
        return self._footer_clearance

    @property
    def box(self):
        top = self._content_top
        box = self._layout_box.intersect(Box(self.safe.x, top, self.safe.w, self._body_bottom - top))
        if not (box.w and box.h):
            if top > self.safe.y:
                raise InputError("标题占满正文区，请改短标题或拆页")
            raise InputError("页面正文区被页脚和补充说明占满，请缩短 handout 或拆页")
        return box

    @box.setter
    def box(self, box):
        self._layout_box = box

    def floor(self, role):
        """Return the effective point-size floor for this text role and version."""
        return self.style.floor(text_category(role), self.variant)

    def mark_role(self, shape, role):
        """Record the font role for a native text shape created by a plugin."""
        category = text_category(role)
        if not shape.has_text_frame and not (shape.has_chart and category == "chart_label"):
            raise InputError("字号角色只能登记在原生文字形状上")
        return self._mark_shape(shape, role=category)

    def mark_decor(self, shape):
        """Permit a deliberately cropped or edge-to-edge decoration."""
        return self._mark_shape(shape, decor="bleed")

    @staticmethod
    def _mark_shape(shape, **marks):
        properties = shape._element.find("./*/p:cNvPr", NS)
        if properties is None:
            raise InputError("无法在这个形状上登记检查信息")
        set_contract(properties, A, **{**get_contract(properties, A), **marks})
        return shape

    def _font_spec(self, role, font):
        fonts = self.style.fonts
        if font and font not in fonts and self._font_catalog.face(font, False) is not None:
            return {"latin": font, "ea": font, "weight": "regular"}
        return fonts.get(font or ROLE_FONT[role], fonts["body"])

    def measure(self, text, width=None, role="body", size=None, *, font=None, bold=None):
        """Return line fit and intrinsic width in inches at the effective point size."""
        if width is not None and width <= 0:
            raise InputError("文本框的宽度应大于零")
        if size is None:
            size = self.style.sizes["caption" if role == "chart_label" else role]
        size = max(self.floor(role), size * self.scale)
        size = round(size, 2)
        font_spec = self._font_spec(role, font)
        default_bold = _bold_font(font_spec) if bold is None else bold
        fragments = _fragments(text)
        raw = "".join(part["text"] for part in fragments)
        needs_bold = any(part.get("bold", default_bold) for part in fragments)

        def advance(value):
            return self._font_catalog.advance(value, font_spec["latin"], font_spec["ea"], bold=needs_bold)

        leading_kind = "number" if role.startswith("number") else "title" if text_category(role) == "title" else "body"
        leading = self.style.line_points(leading_kind, size, self.scale) / 72
        units = width * 72 / (size * PAD_FACTOR) if width is not None else float("inf")
        lines = suggested_lines(raw, units, advance)
        natural = max(advance(line) for line in raw.replace("\v", "\n").split("\n")) * size / 72
        return TextFit(size, leading, lines, units, size * 1.25 / 72, natural, advance)

    def ink(self, color, size, background=None):
        foreground = self.palette.get(color)
        if not isinstance(foreground, str):
            value = color.removeprefix("#")
            if re.fullmatch(r"[0-9a-fA-F]{6}", value):
                return value.upper()
            raise InputError(f"未知的颜色角色或色值「{color}」")
        background = self.background if background is None else background
        if color in {"text_2", "text_3", "good", "warn", "bad"}:
            if contrast(foreground, background) < (3 if size >= 24 else 4.5):
                return self.palette["text_1"]
        return foreground

    def write_frame(self, frame, text, fit, role, color, font=None, align="left",
                    bold=None, background=None):
        frame.auto_size = MSO_AUTO_SIZE.NONE
        frame.word_wrap = True
        font_spec = self._font_spec(role, font)
        use_title_ink = color == "text_1" and text_category(role) == "title" and "title" in self.palette
        ink = self.ink("title" if use_title_ink else color, fit.size, background)
        if isinstance(text, str):
            frame.text = soft_wrap(text, fit)
            for paragraph in frame.paragraphs:
                for run in paragraph.runs:
                    font_xml(run.font, font_spec, fit.size, ink, bold)
        else:
            frame.clear()
            paragraph = frame.paragraphs[0]
            for part in _fragments(text):
                tone = self.ink(part["color"], fit.size, background) if "color" in part else ink
                for chunk in re.split(r"([\n\v])", part["text"]):
                    if chunk == "\n":
                        paragraph = frame.add_paragraph()
                    elif chunk == "\v":
                        paragraph.add_line_break()
                    elif chunk:
                        run = paragraph.add_run()
                        run.text = chunk
                        font_xml(run.font, font_spec, fit.size, tone, part.get("bold", bold))
        for paragraph in frame.paragraphs:
            paragraph.alignment = ALIGN[align]
            paragraph.space_before = Pt(0)
            paragraph.space_after = Pt(0)
            paragraph.line_spacing = Pt(fit.leading * 72)
            font_xml(paragraph.font, font_spec, fit.size, ink, bold)

    def text(self, name, value, box, *, role="body", color="text_1", size=None, font=None,
             align="left", bold=None):
        """Add a text box and return its shape. Check fit before emitting it."""
        if not value or not any(part["text"] for part in _fragments(value)):
            return None
        if name == "title" and self._title_em and value == self._title:
            before, focused, after = value.partition(self._title_em)
            value = [{"text": before}, {"text": focused, "color": "accent"}, {"text": after}]
        fit = self.measure(value, box.w, role, size, font=font, bold=bold)
        if fit.height > box.h + 0.001 or fit.units < 1:
            allowed = max(0, 1 + int((box.h - fit.first_height) // fit.leading)) if box.h >= fit.first_height else 0
            raise InputError(f"「{name}」按 {fit.size:g} 磅约需 {fit.lines} 行，框内约容 {allowed} 行，请改短或拆页")
        shape = self.slide.shapes.add_textbox(Inches(box.x), Inches(box.y), Inches(box.w), Inches(fit.height))
        shape.name = name
        self.mark_role(shape, role)
        frame = shape.text_frame
        frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = 0
        frame.vertical_anchor = MSO_ANCHOR.TOP
        self.write_frame(frame, value, fit, role, color, font, align, bold)
        self.elements[name] = shape
        return shape

    def draw(self, text, box):
        return self.text(text.name, text.value, box, role=text.role, color=text.color,
                         size=text.size, font=text.font, align=text.align, bold=text.bold)

    def height(self, text, width):
        return self.measure(text.value, width, text.role, text.size,
                            font=text.font, bold=text.bold).height if text.value else 0

    def stack(self, texts, box, *, gap=None, offset=0):
        """Stack editable text boxes. Blank optional fields occupy no space."""
        y = box.y + offset
        gap = self.gap if gap is None else gap
        result = []
        for text in texts:
            if text.value:
                result.append(self.draw(text, Box(box.x, y, box.w, box.bottom - y)))
                y += self.height(text, box.w) + gap
        return tuple(result)

    def rule(self, name, x, y, width, *, color="hair", pt=0.8):
        shape = self.slide.shapes.add_connector(
            MSO_CONNECTOR.STRAIGHT, Inches(x), Inches(y), Inches(x + width), Inches(y)
        )
        shape.name = name
        shape.line.fill.solid()
        shape.line.color.rgb = rgb(self.palette[color])
        shape.line.width = Pt(pt)
        return shape

    def title(self, value):
        y = self.safe.y + self.gap
        box = Box(self.safe.x, y, self.safe.w, self._body_bottom - y)
        shape = self.text("title", value, box, role="title")
        self._content_top = y + shape.height.inches + self.gap * 1.65
        if self._content_top >= min(self._layout_box.bottom, self._body_bottom):
            raise InputError("标题占满正文区，请改短标题或拆页")
        return shape

    def finish(self, *, source_in_body=False):
        if self.variant == "handout" and self._handout.value and not self.own_handout:
            box = self.handout_box
            if box is None:
                box = self._default_handout_box
                if box.y < self.safe.y:
                    raise InputError("handout 高度超出安全区，请缩短或指定 handout_box")
                self.rule("handout-rule", box.x, box.y - self.gap * 0.65, box.w)
            elif not isinstance(box, Box):
                raise InputError("handout_box 应填写 Box(x, y, w, h)")
            self.draw(self._handout, box)
        if self.has_chrome:
            return
        height = self.safe.bottom - self._footer_y + 0.001
        if self._footer.value and not source_in_body:
            self.draw(self._footer, Box(self.safe.x, self._footer_y, self.safe.w - 0.85, height))
        self.draw(self._page_number, Box(self.safe.right - 0.65, self._footer_y, 0.65, height))
