"""Checks on visible shape geometry and DrawingML text styling."""

from collections import Counter
from dataclasses import dataclass
import math

from pptx.enum.shapes import MSO_SHAPE_TYPE, PP_PLACEHOLDER
from pptx.enum.text import PP_ALIGN

from _metrics import NUMBER_TEXT
from _package import A, NS, get_contract, tag, text_runs, xml
from _style import FLOOR, HAN_TEXT, Box, contrast


UNKNOWN = object()
EMU_PER_INCH = 914400
TOLERANCE = 0.005
TITLE_TYPES = {PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE, PP_PLACEHOLDER.VERTICAL_TITLE}
FOOT_TYPES = {PP_PLACEHOLDER.FOOTER, PP_PLACEHOLDER.SLIDE_NUMBER, PP_PLACEHOLDER.DATE}
FILL_TAGS = {"noFill", "solidFill", "gradFill", "blipFill", "pattFill", "grpFill"}
DEFAULT_MAP = {"bg1": "lt1", "tx1": "dk1", "bg2": "lt2", "tx2": "dk2"}


def _bbox(points):
    xs, ys = zip(*points)
    return Box(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))


def _corners(box):
    return ((box.x, box.y), (box.right, box.y), (box.right, box.bottom), (box.x, box.bottom))


def _identity(x, y):
    return x, y


@dataclass(frozen=True)
class Visible:
    shape: object
    box: Box
    margin_box: Box | None = None
    decor: bool = False


def visible_shapes(shapes, *, inherited=False, transform=_identity, measure_ink=None, decor=False):
    for shape in shapes:
        properties = shape._element.find("./*/p:cNvPr", NS)
        if (inherited and shape.is_placeholder) or (
            properties is not None and properties.get("hidden") in ("1", "true")
        ):
            continue
        exempt = decor or (properties is not None and get_contract(properties, A).get("decor") == "bleed")
        try:
            box = Box(*(length.inches for length in (shape.left, shape.top, shape.width, shape.height)))
        except AttributeError:
            # An empty placeholder can inherit all dimensions or have no fixed bounds.
            yield Visible(shape, None)
            continue
        xfrm = shape._element.find("./*/a:xfrm", NS)
        flip_x = -1 if xfrm is not None and xfrm.get("flipH") in ("1", "true") else 1
        flip_y = -1 if xfrm is not None and xfrm.get("flipV") in ("1", "true") else 1
        radians = math.radians(shape.rotation)
        sine, cosine = math.sin(radians), math.cos(radians)
        cx, cy = box.x + box.w / 2, box.y + box.h / 2

        def oriented(x, y):
            dx, dy = (x - cx) * flip_x, (y - cy) * flip_y
            return transform(cx + dx * cosine - dy * sine, cy + dx * sine + dy * cosine)

        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            offset = xfrm.find(tag(A, "chOff")) if xfrm is not None else None
            extent = xfrm.find(tag(A, "chExt")) if xfrm is not None else None
            if offset is None or extent is None:
                yield from visible_shapes(shape.shapes, inherited=inherited, transform=oriented,
                                          measure_ink=measure_ink, decor=exempt)
                continue
            ox, oy = (int(offset.get(key)) / EMU_PER_INCH for key in ("x", "y"))
            width, height = (int(extent.get(key)) / EMU_PER_INCH for key in ("cx", "cy"))

            def child_space(x, y):
                return oriented(box.x + (x - ox) * (box.w / width if width else 1),
                                box.y + (y - oy) * (box.h / height if height else 1))

            yield from visible_shapes(shape.shapes, inherited=inherited, transform=child_space,
                                      measure_ink=measure_ink, decor=exempt)
        else:
            ink = measure_ink(shape, box) if measure_ink is not None and not exempt else None
            bounds = _bbox([oriented(x, y) for x, y in _corners(box)])
            margin = _bbox([oriented(x, y) for x, y in _corners(ink)]) if ink is not None else None
            yield Visible(shape, bounds, margin, exempt)


def _layers(slide, measure_ink=None):
    layout = slide.slide_layout
    master = layout.slide_master
    if slide._element.get("showMasterSp") not in ("0", "false"):
        if layout._element.get("showMasterSp") not in ("0", "false"):
            yield from visible_shapes(master.shapes, inherited=True, measure_ink=measure_ink)
        yield from visible_shapes(layout.shapes, inherited=True, measure_ink=measure_ink)
    yield from visible_shapes(slide.shapes, measure_ink=measure_ink)


def source_on_slide(slide, presentation, source):
    """Find the expected attribution in editable text drawn on the slide."""
    expected = "".join(source.split())
    width, height = presentation.slide_width.inches, presentation.slide_height.inches
    for item in _layers(slide):
        shape, box = item.shape, item.box
        if box is None or not (box.w and box.h):
            continue
        if min(box.x, box.y, width - box.right, height - box.bottom) < -TOLERANCE:
            continue
        if shape.has_text_frame and expected in "".join(shape.text_frame.text.split()):
            return True
        if shape.has_table and any(expected in "".join(cell.text.split())
                                   for cell in shape.table.iter_cells() if not cell.is_spanned):
            return True
    return False


def _mix(foreground, background, opacity):
    if not isinstance(background, str):
        return UNKNOWN
    pairs = [(int(foreground[i:i + 2], 16), int(background[i:i + 2], 16)) for i in (0, 2, 4)]
    return "".join(f"{round(f * opacity + b * (1 - opacity)):02X}" for f, b in pairs)


class Colors:
    def __init__(self, slide):
        layout = slide.slide_layout
        master = layout.slide_master
        theme_relation = next((r for r in master.part.rels.values() if r.reltype.endswith("/theme")), None)
        theme = xml(theme_relation.target_part.blob) if theme_relation else None
        self.scheme = {}
        self.fonts = {}
        self.fills = self.bg_fills = ()
        if theme is not None:
            scheme = theme.find(".//a:clrScheme", NS)
            if scheme is not None:
                self.scheme = {etree_name(element): element[0] for element in scheme if len(element)}
            self.fills = theme.findall(".//a:fillStyleLst/*", NS)
            self.bg_fills = theme.findall(".//a:bgFillStyleLst/*", NS)
            for group, prefix in (("majorFont", "mj"), ("minorFont", "mn")):
                path = f".//a:fontScheme/a:{group}"
                for script, part in (("latin", "lt"), ("ea", "ea")):
                    face = theme.find(f"{path}/a:{script}", NS)
                    family = face.get("typeface", "") if face is not None else ""
                    if not family and script == "ea":
                        face = theme.find(f"{path}/a:font[@script='Hans']", NS)
                        family = face.get("typeface", "") if face is not None else ""
                    self.fonts[f"+{prefix}-{part}"] = family
        self.mapping = dict(DEFAULT_MAP)
        color_map = master._element.find("./p:clrMap", NS)
        if color_map is not None:
            self.mapping.update(color_map.attrib)
        for element in (layout._element, slide._element):
            override = element.find("./p:clrMapOvr/a:overrideClrMapping", NS)
            if override is not None:
                self.mapping.update(override.attrib)

    def color(self, element, bg="FFFFFF", placeholder=None):
        if element is None:
            return UNKNOWN
        name, value = etree_name(element), element.get("val")
        if name == "sysClr":
            value = element.get("lastClr")
        elif name == "schemeClr":
            if value == "phClr":
                value = placeholder
            else:
                value = self.color(self.scheme.get(self.mapping.get(value, value)), bg)
        elif name != "srgbClr":
            return UNKNOWN
        if not isinstance(value, str) or len(value) != 6:
            return UNKNOWN
        for effect in element:
            name, raw = etree_name(effect), effect.get("val")
            if name in {"alpha", "tint", "shade"} and raw is not None:
                blend = int(raw) / 100000
                base = {"alpha": bg, "tint": "FFFFFF", "shade": "000000"}[name]
                value = _mix(value, base, blend)
                if value is UNKNOWN:
                    break
            else:
                return UNKNOWN
        return value

    def fill_element(self, fill, bg, placeholder=None):
        if fill is None or etree_name(fill) == "noFill":
            return None
        if etree_name(fill) != "solidFill":
            return UNKNOWN
        return self.color(fill[0] if len(fill) else None, bg, placeholder)

    def fill(self, properties, bg):
        return self.fill_element(next((child for child in properties if etree_name(child) in FILL_TAGS), None),
                                 bg) if properties is not None else None

    def fill_ref(self, reference, bg):
        if reference is None:
            return None
        index = int(reference.get("idx", "0"))
        if index in (0, 1000):
            return None
        palette, position = (self.bg_fills, index - 1001) if index > 1000 else (self.fills, index - 1)
        if not 0 <= position < len(palette):
            return UNKNOWN
        color = self.color(reference[0] if len(reference) else None, bg)
        return self.fill_element(palette[position], bg, color)

    def backdrop(self, slide):
        inheritance = (slide._element, slide.slide_layout._element, slide.slide_layout.slide_master._element)
        for element in inheritance:
            props = element.find("./p:cSld/p:bg/p:bgPr", NS)
            if props is not None:
                return self.fill(props, "FFFFFF") or "FFFFFF"
            ref = element.find("./p:cSld/p:bg/p:bgRef", NS)
            if ref is not None:
                return self.fill_ref(ref, "FFFFFF") or "FFFFFF"
        return "FFFFFF"


def etree_name(element):
    return element.tag.rsplit("}", 1)[-1]


def _bands(box, previous, bottom):
    """Sample actual painted layers at interior points and intersecting solid shapes."""
    points = [(box.x + box.w * x, box.y + box.h * y) for x in (0.06, 0.5, 0.94) for y in (0.18, 0.5, 0.82)]
    layers = []
    for earlier, color in previous:
        overlap = box.intersect(earlier)
        if overlap.w > 0.002 and overlap.h > 0.002:
            layers.append((earlier, color))
            points.append((overlap.x + overlap.w / 2, overlap.y + overlap.h / 2))

    def background(x, y):
        return next((color for area, color in reversed(layers)
                     if area.x <= x <= area.right and area.y <= y <= area.bottom), bottom)

    return {background(x, y) for x, y in points}


def _role(shape):
    nv = shape._element.find("./*/p:cNvPr", NS)
    contract = get_contract(nv, A) if nv is not None else {}
    if contract.get("role") in FLOOR:
        return contract["role"]
    if shape.name in {"title", "标题"} or (shape.is_placeholder and shape.placeholder_format.type in TITLE_TYPES):
        return "title"
    if shape.name in {"source", "page-number", "出处", "页码"} or (
        shape.is_placeholder and shape.placeholder_format.type in FOOT_TYPES
    ):
        return "footnote"
    return "body"


def _font_color(props, colors, bg):
    for style in props:
        if style is None:
            continue
        fill = next((child for child in style if etree_name(child) in FILL_TAGS), None)
        if fill is not None:
            return colors.fill_element(fill, bg)
    return colors.color(colors.scheme.get(colors.mapping["tx1"]), bg)


def _font_attribute(props, name, default=None):
    return next((prop.get(name) for prop in props if prop is not None and prop.get(name) is not None), default)


def _font(props, colors, backgrounds, floor, label, issue, seen, animated=()):
    raw = _font_attribute(props, "sz")
    size = int(raw) / 100 if raw else None

    def record(severity, code, message):
        signature = code, label, message
        if signature not in seen:
            issue(severity, code, label, message)
            seen.add(signature)

    if size is None:
        record("warning", "unknown-size", "无法从文件内解析继承的字号")
        return
    if floor is not None and size + 0.005 < floor:
        record("error", "font-size", f"字号 {size:g} 磅，低于 {floor:g} 磅")
    required = 3 if size >= 24 else 4.5
    ratios = []
    dynamic_ratios = []
    for bg in backgrounds:
        fg = _font_color(props, colors, bg)
        if not isinstance(fg, str) or not isinstance(bg, str):
            record("warning", "unknown-contrast", "背景或字色含图片、渐变或未解析的主题效果，需看渲染图")
        else:
            ratios.append(contrast(fg, bg))
            dynamic_ratios.extend(contrast(animated_color, bg) for animated_color in animated)
    if ratios and min(ratios) + 0.00001 < required:
        record("error", "contrast", f"文字与底色最低对比度 {min(ratios):.2f}:1，低于 {required:g}:1")
    if dynamic_ratios and min(dynamic_ratios) + 0.00001 < required:
        record("error", "animation-contrast",
               f"动画颜色与底色最低对比度 {min(dynamic_ratios):.2f}:1，低于 {required:g}:1")


def _run_fonts(frame, paragraph, run, defaults):
    styles = frame._txBody.find("./a:lstStyle", NS)
    prop = paragraph._p.find("a:pPr/a:defRPr", NS)
    level = paragraph.level + 1
    text_body_default = styles.find(f"./a:lvl{level}pPr/a:defRPr", NS) if styles is not None else None
    document_default = defaults.find(f"./a:lvl{level}pPr/a:defRPr", NS) if defaults is not None else None
    return run.find("a:rPr", NS), prop, text_body_default, document_default


def _frame(frame, colors, backgrounds, floor, label, issue, seen, defaults, animated=(), *, ea_fonts=()):
    for paragraph, run, content, (start, end) in text_runs(frame):
        if content.strip():
            paints = [color for span, color in animated if span is None or span[0] <= end and start <= span[1]]
            fonts = _run_fonts(frame, paragraph, run, defaults)
            if ea_fonts and HAN_TEXT.search(content):
                ea = _typeface(fonts, "ea", colors.fonts, "+mn-ea")
                signature = "east-asian-font", label, ea
                if (ea or "").casefold() not in ea_fonts and signature not in seen:
                    issue("error", "east-asian-font", label,
                          f"中文字体写成了西文字体：{ea or '未设置'}，应使用风格包声明的中文字体")
                    seen.add(signature)
            _font(fonts, colors, backgrounds, floor, label, issue, seen, paints)


def _typeface(props, script, theme, default):
    for prop in props:
        face = prop.find(tag(A, script)) if prop is not None else None
        if face is not None and face.get("typeface"):
            name = face.get("typeface")
            return theme.get(name, name)
    return theme.get(default)


def _number_ink(shape, box, catalog, theme_fonts, defaults, skipped):
    """Narrow the horizontal edge check to the ink of large one-line numbers."""
    if shape.shape_type != MSO_SHAPE_TYPE.TEXT_BOX:
        return None
    props = shape._element.find("p:spPr", NS)
    if props is not None and any(
        etree_name(fill) in FILL_TAGS - {"noFill"}
        for fill in (*props, *props.findall("a:ln/*", NS))
    ):
        return None
    frame = shape.text_frame
    text = frame.text
    if not NUMBER_TEXT.fullmatch(text.strip()) or "\n" in text or "\v" in text:
        return None
    body = frame._txBody.find("a:bodyPr", NS)
    if body.get("vert", "horz") != "horz" or body.find("a:normAutofit", NS) is not None:
        return None
    runs = [(paragraph, content, _run_fonts(frame, paragraph, run, defaults))
            for paragraph, run, content, _ in text_runs(frame)]
    sizes = [int(_font_attribute(props, "sz", 0)) / 100 for _, _, props in runs]
    if not sizes or max(sizes) < 36 or not all(sizes):
        return None
    advance = 0
    intervals = []
    for (_, content, props), size in zip(runs, sizes):
        latin = _typeface(props, "latin", theme_fonts, "+mn-lt")
        ea = _typeface(props, "ea", theme_fonts, "+mn-ea")
        tracking = int(_font_attribute(props, "spc", 0)) / 100 / size
        missing = set()
        ink = catalog.ink(content, latin, ea, bold=_font_attribute(props, "b") in ("1", "true"),
                          italic=_font_attribute(props, "i") in ("1", "true"), tracking=tracking, missing=missing)
        if ink is None:
            skipped.update(missing)
            return None
        intervals.append((advance + ink.left * size / 72, advance + ink.right * size / 72))
        advance += ink.advance * size / 72
    paragraph = runs[0][0]
    props = paragraph._p.find("a:pPr", NS)
    left = frame.margin_left.inches
    if props is not None:
        left += (int(props.get("marL", 0)) + int(props.get("indent", 0))) / EMU_PER_INCH
    room = box.w - left - frame.margin_right.inches - advance
    if frame.word_wrap is not False and room < -TOLERANCE:
        return None
    align = paragraph.alignment
    if align == PP_ALIGN.CENTER:
        left += room / 2
    elif align == PP_ALIGN.RIGHT:
        left += room
    elif align not in (None, PP_ALIGN.LEFT):
        return None
    x1 = min(start for start, _ in intervals)
    x2 = max(end for _, end in intervals)
    return Box(box.x + left + x1, box.y, x2 - x1, box.h)


def _chart(chart, colors, backgrounds, floor, name, issue, seen):
    space = chart._chartSpace
    back = colors.fill(space.find("./c:spPr", NS), next(iter(backgrounds)))
    plot = colors.fill(space.find("./c:chart/c:plotArea/c:spPr", NS), back)
    if plot is not None or back is not None:
        backgrounds = {plot if plot is not None else back}
    default = space.find("./c:txPr/a:p/a:pPr/a:defRPr", NS)
    found = False
    for path, label in (
        (".//c:catAx/c:txPr", "类目轴"), (".//c:valAx/c:txPr", "数值轴"),
        (".//c:dLbls/c:txPr", "数值标签"), (".//c:legend/c:txPr", "图例"),
    ):
        for item in space.findall(path, NS):
            prop = item.find("./a:p/a:pPr/a:defRPr", NS)
            _font((prop, default), colors, backgrounds, floor, f"{name} {label}", issue, seen)
            found = True
    if not found:
        _font((default,), colors, backgrounds, floor, f"{name} 图中文字", issue, seen)


def check_visuals(slide, presentation, floors, issue, catalog, *, ea_fonts=()):
    width, height = presentation.slide_width.inches, presentation.slide_height.inches
    colors = Colors(slide)
    background = colors.backdrop(slide)
    defaults = presentation.part._element.find("./p:defaultTextStyle", NS)
    painted = []
    seen = set()
    skipped = Counter()
    animation_colors = {}
    for animation in slide._element.findall(".//p:animClr", NS):
        target = animation.find("./p:cBhvr/p:tgtEl/p:spTgt", NS)
        color = animation.find("./p:to/a:srgbClr", NS)
        value = color.get("val", "") if color is not None else ""
        if target is not None and len(value) == 6 and all(ch in "0123456789ABCDEFabcdef" for ch in value):
            raw = target.find("p:txEl/p:charRg", NS)
            span = (int(raw.get("st")), int(raw.get("end"))) if raw is not None else None
            animation_colors.setdefault(target.get("spid"), set()).add((span, value))

    def measure_ink(shape, box):
        return _number_ink(shape, box, catalog, colors.fonts, defaults, skipped)

    for item in _layers(slide, measure_ink if floors is not None else None):
        shape, box = item.shape, item.box
        if box is None:
            if floors is not None and shape.has_text_frame and shape.text_frame.text.strip():
                issue("warning", "unknown-bounds", shape.name, "无法解析文字形状的边界")
            continue
        if floors is not None and not item.decor:
            bounds = item.margin_box or box
            edges = min(bounds.x, bounds.y, width - bounds.right, height - bounds.bottom)
            if edges < -TOLERANCE:
                issue("error", "outside", shape.name, f"形状超出页边约 {-edges:.2f} 英寸")
            elif edges + TOLERANCE < 0.5:
                issue("error", "margin", shape.name, f"离页边仅 {edges:.2f} 英寸，低于 0.50 英寸")
        outer = _bands(box, painted, background)
        size = floors[_role(shape)] if floors is not None else None
        props = shape._element.find("./p:spPr", NS)
        has_fill = props is not None and any(etree_name(prop) in FILL_TAGS for prop in props)
        fills = [colors.fill(props, bg) if has_fill else colors.fill_ref(
            shape._element.find("./p:style/a:fillRef", NS), bg) for bg in outer]
        if shape.shape_type in (MSO_SHAPE_TYPE.PICTURE, MSO_SHAPE_TYPE.LINKED_PICTURE):
            fills = [UNKNOWN]
        own = {fill for fill in fills if fill is not None}
        backgrounds = own or outer
        if shape.has_text_frame:
            _frame(shape.text_frame, colors, backgrounds, size, shape.name, issue, seen, defaults,
                   animation_colors.get(str(shape.shape_id), ()), ea_fonts=ea_fonts)
        if shape.has_table:
            for j, cell in enumerate(shape.table.iter_cells()):
                color = colors.fill(cell._tc.find(tag(A, "tcPr")), background)
                category = "label" if j < len(shape.table.columns) else "body"
                _frame(cell.text_frame, colors, {color} if color is not None else backgrounds,
                       floors[category] if floors is not None else None, f"{shape.name} 第 {j + 1} 格", issue, seen,
                       defaults, ea_fonts=ea_fonts)
        if shape.has_chart:
            _chart(shape.chart, colors, backgrounds, floors["chart_label"] if floors is not None else None,
                   shape.name, issue, seen)
        if own:
            painted.append((box, next(iter(own)) if len(own) == 1 else UNKNOWN))
    return skipped
