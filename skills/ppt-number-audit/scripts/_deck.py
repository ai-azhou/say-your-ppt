"""按放映页序读取演示文稿里的文字和原生数据。"""

from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from decimal import Decimal, InvalidOperation
from io import BytesIO
import re
from zipfile import BadZipFile

from _numbers import UnitHint, WIDTH, unit_hint
from _office import Package, child, display_number, drawing_text, nodes, q, read_workbook, tag, value, workbook_refs


@dataclass(frozen=True)
class Block:
    kind: str
    text: str
    location: str
    context: str = ""
    hint: UnitHint | None = None
    audit: bool = True
    raw: str = ""
    key: str = ""
    skip_reason: str = ""
    whole_cell: bool = False


@dataclass
class Slide:
    page: int
    title: str = ""
    pending: bool = False
    blocks: list[Block] = field(default_factory=list)


@dataclass
class Deck:
    slides: list[Slide]
    warnings: list[str]
    skipped_shapes: Counter[str] = field(default_factory=Counter)


@dataclass(frozen=True)
class ChartPoint:
    level: int
    index: int
    text: str
    raw: str = ""
    exact: str = ""
    mirrored_cell: tuple[str, str] | None = None
    sheet: str = ""
    address: str = ""


PAGE_NAME_RE = re.compile(r"页码|頁碼|slide[ _:-]*num(?:ber)?|page[ _:-]*num(?:ber)?", re.I)
INDEX_NAME_RE = re.compile(r"章号|章號|章节号|编号|編號|chapter[ _:-]*(?:no|num|index)|list[ _:-]*index", re.I)
TITLE_NAME_RE = re.compile(r"(?:^|[: _-])(?:title|标题|標題)(?:$|[: _0-9-])", re.I)
PENDING_RE = re.compile(r"待核|待查证|待确认|尚无出处|暂无出处|没有(?:找到)?出处|(?:还|未|尚未|没|没有)(?:有)?找到出处|未找到出处")
PAGE_PAIR_RE = re.compile(r"(?:p(?:age)?\.?\s*)?0*(\d{1,4})\s*/\s*0*(\d{1,4})", re.I)
CHART_ROLES = {"cat": "分类", "val": "值", "xVal": "X 值", "yVal": "Y 值", "bubbleSize": "气泡大小"}
AXIS_LABEL = "坐标轴标签"
CACHE_TYPES = ("numCache", "numLit", "strCache", "strLit", "multiLvlStrCache")
MASTER_FLAGS = {"0", "false", "off"}
CONTRACT_NS = "urn:pptkit:deck:0.2"
CONTRACT_URI = "{5467A82D-9466-4EF9-AECF-FA049D728846}"
CONTRACT_PATH = f"a:extLst/a:ext[@uri='{CONTRACT_URI}']/{{{CONTRACT_NS}}}contract"


def shape_properties(shape):
    owner = next((node for node in shape if tag(node).startswith("nv")), None)
    return child(owner, "p:cNvPr")


def contract_skip_reason(shape):
    contract = child(shape_properties(shape), CONTRACT_PATH)
    if contract is None:
        return ""
    if contract.get("el") == "source":
        return "el_source"
    if (layer := contract.get("layer")) in {"bg", "decor", "frame"}:
        return f"layer_{layer}"
    if (source := contract.get("field")) in {"frame", "fixed"}:
        return f"field_{source}"
    return ""


def shape_nodes(tree, inherited_reason="", *, use_shape_roles=True):
    """按原顺序展开组合，子形状沿用组的跳过原因。"""
    if tree is None:
        return
    for shape in tree:
        kind = tag(shape)
        if kind == "AlternateContent":
            choices = [node for node in shape if tag(node) == "Choice"]
            choice = next((node for node in choices if any(tag(item) in {"sp", "grpSp", "graphicFrame"}
                                                           for item in node)), child(shape, "mc:Fallback"))
            yield from shape_nodes(choice, inherited_reason, use_shape_roles=use_shape_roles)
        elif kind in {"grpSp", "sp", "graphicFrame", "cxnSp", "pic"}:
            reason = inherited_reason or (contract_skip_reason(shape) if use_shape_roles else "")
            if kind == "grpSp":
                yield from shape_nodes(shape, reason, use_shape_roles=use_shape_roles)
            else:
                yield shape, reason


def shape_name(shape):
    properties = shape_properties(shape)
    return properties.get("name", "") if properties is not None else ""


def mark_skipped(blocks, reason, counts):
    if not reason:
        return blocks
    if any(block.text.strip() or block.raw.strip() for block in blocks):
        counts[reason] += 1
    return [replace(block, skip_reason=reason) for block in blocks]


def placeholder_node(shape):
    owner = next((node for node in shape if tag(node).startswith("nv")), None)
    return child(owner, "p:nvPr/p:ph")


def shape_placeholder(shape, inherited=None):
    ph = placeholder_node(shape)
    return ph.get("type") or (inherited or {}).get(ph.get("idx", "0"), "obj") if ph is not None else ""


def position(shape, size):
    offset = child(shape, "p:spPr/a:xfrm/a:off")
    if offset is None or not all(size):
        return 0, 0
    try:
        return int(offset.get("x", "0")) / size[0], int(offset.get("y", "0")) / size[1]
    except ValueError:
        return 0, 0


def bounds(shape, size):
    transform = child(shape, "p:xfrm")
    if transform is None:
        transform = child(shape, "p:spPr/a:xfrm")
    offset, extent = child(transform, "a:off"), child(transform, "a:ext")
    if offset is None or extent is None or not all(size):
        return None
    try:
        x, y = (int(offset.get(key, "0")) / size[i] for i, key in enumerate(("x", "y")))
        w, h = (int(extent.get(key, "0")) / size[i] for i, key in enumerate(("cx", "cy")))
        return x, y, x + w, y + h
    except ValueError:
        return None


def chart_distance(box, frame):
    dx = max(box[0] - frame[2], frame[0] - box[2], 0)
    dy = max(box[1] - frame[3], frame[1] - box[3], 0)
    # 一行图名常从图表的左边缘起排。相同空隙时，优先和它对齐的图表。
    alignment = min(abs(box[0] - frame[0]), abs((box[0] + box[2] - frame[0] - frame[2]) / 2))
    return dx + dy, alignment


def nearby_chart_labels(shapes, size):
    frames = {}
    for shape in shapes:
        graphic = child(shape, "a:graphic/a:graphicData")
        if graphic is not None and any(item.tag in {q("c:chart"), q("cx:chart")} for item in graphic):
            frames[shape] = bounds(shape, size)
    labels = defaultdict(list)
    for shape in shapes:
        if not frames:
            break
        text = "\n".join(drawing_text(p) for p in nodes(shape, "p:txBody/a:p")).strip()
        hint = unit_hint(text)
        if not hint:
            continue
        box = bounds(shape, size)
        distances = sorted((chart_distance(box, frame), i, chart)
                           for i, (chart, frame) in enumerate(frames.items()) if box and frame)
        if not distances:
            continue
        (gap, alignment), _, nearest = distances[0]
        tied = len(distances) > 1 and distances[1][0] == (gap, alignment)
        if gap <= 0.14 and not tied:
            labels[nearest].append((text, hint))
    return labels


def unambiguous_unit(labels, metric=""):
    if metric:
        metric = re.split(r"[\(（\[【]", metric, maxsplit=1)[0].strip()
        relevant = [(text, hint) for text, hint in labels if metric and metric in text]
        labels = relevant or labels
    kinds = {(hint.dimension, hint.scale) for _, hint in labels}
    return labels[0] if len(kinds) == 1 else ("", None)


def structure_number(text, name, page, total, coordinates):
    text = text.translate(WIDTH).strip()
    if PAGE_NAME_RE.search(name) and re.fullmatch(r"(?:第\s*)?[\d\s/页.]+", text):
        return True
    pair = PAGE_PAIR_RE.fullmatch(text)
    if pair:
        current, maximum = map(int, pair.groups())
        if 1 <= current <= maximum and (current == page or maximum == total or coordinates[1] >= 0.8
                                        or bool(re.search(r"\s/\s", text))):
            return True
    if not re.fullmatch(r"[0-9]{1,4}", text):
        return False
    if INDEX_NAME_RE.search(name) or re.fullmatch(r"0[0-9]{1,2}", text):
        return True
    x, y = coordinates
    return int(text) == page and y >= 0.82 and (x >= 0.74 or x <= 0.09)


def numeric_equal(first, second):
    try:
        return Decimal(first) == Decimal(second)
    except InvalidOperation:
        return False


def cache_points(node):
    return {int(point.get("idx")): value(point, "c:v")
            for point in nodes(node, "c:pt") if (point.get("idx") or "").isdigit()}


def data_points(container, workbook, default_fmt):
    """每个图表字段返回层、点号、显示值、存储值，以及它引用的格。"""
    if container is None:
        return []
    literal = value(container, "c:v")
    if literal:
        return [ChartPoint(0, 0, literal)]
    ref = next((item for item in container if tag(item) in {"numRef", "strRef", "multiLvlStrRef"}), None)
    formula = value(ref, "c:f")
    cells = workbook_refs(workbook, formula)
    cache = next((node for kind in CACHE_TYPES
                  for node in (child(ref, f"c:{kind}"), child(container, f"c:{kind}")) if node is not None), None)
    levels = nodes(cache, "c:lvl") if cache is not None and tag(cache) == "multiLvlStrCache" else [cache]
    result = []
    for level, cache_level in enumerate(levels):
        points = cache_points(cache_level)
        numeric = cache_level is not None and tag(cache_level) in {"numCache", "numLit"}
        fmt = value(cache_level, "c:formatCode") or default_fmt
        for idx in sorted(set(points) | (set(range(len(cells))) if len(levels) == 1 else set())):
            cell_ref = cells[idx] if len(levels) == 1 and idx < len(cells) else None
            sheet, address, cell = cell_ref or ("", "", None)
            if idx in points and points[idx]:
                raw = points[idx]
                actual_fmt = fmt if fmt.lower() != "general" else default_fmt
                txt = display_number(raw, actual_fmt) if numeric else raw
                exact = display_number(raw, actual_fmt, exact=True) if numeric else ""
                same_cell = cell is not None and (cell.text == txt and not (numeric and cell.kind == "n")
                                                  or numeric and cell.kind == "n" and numeric_equal(raw, cell.raw))
                result.append(ChartPoint(level, idx, txt, raw if numeric else "", exact,
                                         (sheet, address) if same_cell else None, sheet, address))
            elif cell:
                result.append(ChartPoint(level, idx, cell.text, cell.raw if cell.kind == "n" else "", cell.exact,
                                         (sheet, address), sheet, address))
    return result


def chart_rich(node):
    return "\n".join(drawing_text(paragraph) for paragraph in nodes(node, "c:tx/c:rich/a:p"))


def chart_title_text(node, book, mirrored):
    rich = chart_rich(node)
    if rich.strip():
        return rich
    points = data_points(child(node, "c:tx"), book, "")
    mirrored.update(item.mirrored_cell for item in points if item.mirrored_cell)
    return "\n".join(item.text for item in points)


def label_format(series, point=None):
    labels = child(series, "c:dLbls")
    if point is not None:
        for label in nodes(labels, "c:dLbl"):
            index = child(label, "c:idx")
            fmt = child(label, "c:numFmt")
            if index is not None and index.get("val") == str(point) and fmt is not None:
                return fmt.get("formatCode", "")
    fmt = child(labels, "c:numFmt")
    return fmt.get("formatCode", "") if fmt is not None else ""


def chart_blocks(package, part, label, key, warnings, captions=()):
    root = package.xml(part)
    if root.tag == q("cx:chartSpace"):
        return extended_chart_blocks(package, part, root, label, key, warnings, captions)

    book = {}
    external = child(root, "c:externalData")
    book_part = package.target(part, external.get(q("r:id"))) if external is not None else None
    if book_part:
        try:
            book = read_workbook(BytesIO(package.zip.read(book_part)))
        except (BadZipFile, ValueError, KeyError, IndexError, OSError) as exc:
            warnings.append(f"{label}的内嵌表无法读取（{exc}）。")
    chart = child(root, "c:chart")
    if chart is None:
        warnings.append(f"{label}的图表结构无法读取。")
        return []

    blocks, mirrored, category_groups, embedded_hints = [], set(), set(), {}
    chart_title = chart_title_text(child(chart, "c:title"), book, mirrored)
    if chart_title:
        blocks.append(Block("图表", chart_title, f"{label}标题", key=f"{key}:title"))
    area = child(chart, "c:plotArea")
    axis_units = {}
    axes = [node for node in area if tag(node) in {"catAx", "dateAx", "serAx", "valAx"}] if area is not None else []
    for i, axis in enumerate(axes, 1):
        text = chart_title_text(child(axis, "c:title"), book, mirrored)
        if text:
            blocks.append(Block("图表", text, f"{label}坐标轴标题 {i}", key=f"{key}:axis:{i}"))
        axis_id, axis_position = child(axis, "c:axId"), child(axis, "c:axPos")
        if tag(axis) == "valAx" and axis_id is not None and (hint := unit_hint(text)):
            axis_units[axis_id.get("val")] = (axis_position.get("val") if axis_position is not None else "", text, hint)
    series_items = nodes(area, "*/c:ser")
    for idx, series in enumerate(series_items, 1):
        series_key = f"{key}:{idx}"
        series_label = f"{label}，系列 {idx}"
        names = data_points(child(series, "c:tx"), book, "")
        for item in names:
            blocks.append(Block("图表", item.text, f"{series_label}名称", raw=item.raw,
                                key=f"{series_key}:name:{item.index}"))
            if item.mirrored_cell:
                mirrored.add(item.mirrored_cell)
        series_name = names[0].text if names else ""
        caption, caption_unit = unambiguous_unit(captions, series_name)
        series_unit = unit_hint(series_name)
        default_unit = unit_hint(chart_title) or caption_unit
        axis_ids = {node.get("val") for node in nodes(series.getparent(), "c:axId")}
        relevant_axes = [axis for axis_id, axis in axis_units.items() if not axis_ids or axis_id in axis_ids]
        categories = {}
        for role, role_label in CHART_ROLES.items():
            container = child(series, f"c:{role}")
            if container is None:
                continue
            default = label_format(series) if role in {"val", "yVal"} else ""
            points = data_points(container, book, default)
            if not points and nodes(container, ".//c:f"):
                warnings.append(f"{series_label}的{role_label}只有引用，未找到缓存或可读的内嵌单元格。")
            category_key = tuple((item.level, item.index, item.text) for item in points)
            duplicate = role == "cat" and category_key in category_groups
            if role == "cat":
                category_groups.add(category_key)
            axis_label, axis_hint = unambiguous_unit(
                [(text, hint) for pos, text, hint in relevant_axes
                 if role == "val" or role == "xVal" and pos in {"b", "t"} or role == "yVal" and pos in {"l", "r"}]
            )
            if role == "xVal":
                series_hint = axis_hint
            elif role in {"val", "yVal"}:
                series_hint = series_unit or axis_hint or default_unit
            else:
                series_hint = None
            kind = AXIS_LABEL if role == "cat" else "图表"
            for item in points:
                level, point = item.level, item.index
                text, raw, exact = item.text, item.raw, item.exact
                linked, sheet, address = item.mirrored_cell, item.sheet, item.address
                if role in {"val", "yVal"} and raw and (override := label_format(series, point)) and override != default:
                    cache_fmt = value(child(container, "c:numRef/c:numCache"), "c:formatCode")
                    if not cache_fmt or cache_fmt.lower() == "general":
                        text = display_number(raw, override)
                        exact = display_number(raw, override, exact=True)
                if role == "cat":
                    categories.setdefault(point, []).append(text)
                context = "｜".join(filter(None, [series_name, chart_title, axis_label, caption,
                                                   " ".join(categories.get(point, [])) if role != "cat" else ""]))
                location = f"{series_label}，{role_label}第 {point + 1} 项"
                if level:
                    location += f"，分类第 {level + 1} 层"
                point_key = f"{series_key}:{role}:{level}:{point}"
                if sheet and address:
                    location += f"（内嵌表「{sheet}」{address}）"
                    if series_hint:
                        embedded_hints[sheet, address] = series_hint
                    if not linked and (cell := book.get(sheet, {}).get(address)):
                        context = f"{context}｜内嵌表另存 {cell.text}".strip("｜")
                blocks.append(Block(kind, text, location, context, series_hint, not duplicate, raw, point_key))
                if exact and exact != text:
                    blocks.append(Block(kind, exact, f"{location}的原始精度", context, series_hint,
                                        not duplicate, raw, f"{point_key}:precision"))
                if linked:
                    mirrored.add(linked)
        for label_idx, item in enumerate(nodes(series, "c:dLbls/c:dLbl"), 1):
            text = chart_title_text(item, book, mirrored)
            if text:
                blocks.append(Block("图表", text, f"{series_label}自定义标签 {label_idx}",
                                    series_name, key=f"{series_key}:label:{label_idx}"))
    blocks.extend(embedded_blocks(book, mirrored, label, key, embedded_hints))
    return blocks


def embedded_blocks(workbook, mirrored, label, key, linked_hints=None):
    blocks = []
    for sheet, cells in workbook.items():
        for address, cell in cells.items():
            match = re.fullmatch(r"([A-Z]+)([0-9]+)", address)
            header = cells.get(f"{match.group(1)}1") if match else None
            category = cells.get(f"A{match.group(2)}") if match else None
            context = "｜".join(other.text for other in (header, category) if other and other.address != address)
            hint = unit_hint(header.text) if header and header.address != address else None
            hint = hint or (linked_hints or {}).get((sheet, address))
            blocks.append(Block("图表内嵌表", cell.text, f"{label}内嵌表「{sheet}」{address}", context, hint,
                                (sheet, address) not in mirrored, cell.raw if cell.kind == "n" else "",
                                f"{key}:workbook:{sheet}:{address}"))
            if (sheet, address) not in mirrored and cell.exact and cell.exact != cell.text:
                blocks.append(Block("图表内嵌表", cell.exact, f"{label}内嵌表「{sheet}」{address}的原始精度",
                                    context, hint, raw=cell.raw, key=f"{key}:workbook:{sheet}:{address}:precision"))
    return blocks


def extended_chart_blocks(package, part, root, label, key, warnings, captions):
    """读取常见扩展图表（如瀑布图）中存好的字符串、数字和内嵌表。"""
    blocks, mirrored, embedded_hints = [], set(), {}
    data = child(root, "cx:chartData")
    embedded = child(data, "cx:externalData")
    book_part = package.target(part, embedded.get(q("r:id"))) if embedded is not None else None
    book = {}
    if book_part:
        try:
            book = read_workbook(BytesIO(package.zip.read(book_part)))
        except (BadZipFile, ValueError, KeyError, IndexError, OSError) as exc:
            warnings.append(f"{label}的内嵌表无法读取（{exc}）。")
    for i, paragraph in enumerate(nodes(root, ".//a:p"), 1):
        text = drawing_text(paragraph)
        if text.strip():
            blocks.append(Block("图表", text, f"{label}文字 {i}", key=f"{key}:text:{i}"))
    caption, value_hint = unambiguous_unit(
        [(block.text, hint) for block in blocks if (hint := unit_hint(block.text)) is not None] or captions
    )
    for dataset in nodes(data, "cx:data"):
        number = dataset.get("id", "0")
        for col, dim in enumerate(dataset, 1):
            if tag(dim) not in {"numDim", "strDim"}:
                continue
            numeric = tag(dim) == "numDim"
            category = dim.get("type") in {"cat", "category"}
            kind = AXIS_LABEL if category else "图表"
            hint = value_hint if numeric and not category else None
            links = workbook_refs(book, value(dim, "cx:f"))
            levels = nodes(dim, "cx:lvl")
            for layer, level in enumerate(levels or [None], 1):
                fmt = level.get("formatCode", "") if level is not None else ""
                points = {int(point.get("idx", i)): point.text or value(point, "cx:v")
                          for i, point in enumerate(nodes(level, "cx:pt"))}
                indices = set(points) | (set(range(len(links))) if len(levels) <= 1 else set())
                if not indices and child(dim, "cx:f") is not None:
                    warnings.append(f"{label}的扩展图表数据只有引用，未找到可读取的值。")
                for pos in sorted(indices):
                    sheet, address, cell = links[pos] if len(levels) <= 1 and pos < len(links) else ("", "", None)
                    raw = points.get(pos, "")
                    if raw:
                        text = display_number(raw, fmt) if numeric else raw
                        if cell and (numeric and numeric_equal(raw, cell.raw) or not numeric and text == cell.text):
                            mirrored.add((sheet, address))
                    elif cell:
                        text, raw = cell.text, cell.raw
                        mirrored.add((sheet, address))
                    else:
                        continue
                    if sheet and address and hint:
                        embedded_hints[sheet, address] = hint
                    blocks.append(Block(kind, text, f"{label}，数据组 {number}，第 {col} 列第 {pos + 1} 项",
                                        caption, hint, raw=raw if numeric else "", key=f"{key}:{number}:{col}:{layer}:{pos}"))
    blocks.extend(embedded_blocks(book, mirrored, label, key, embedded_hints))
    if not blocks:
        warnings.append(f"{label}的扩展图表没有可读文字或数据。")
    return blocks


def smartart_blocks(package, part, rels, location, key, warnings):
    target = package.target(part, rels.get(q("r:dm")))
    if not target:
        warnings.append(f"{location}没有可读取的 SmartArt 数据部件。")
        return []
    root = package.xml(target)
    bodies = [child(node, "dgm:t") for node in nodes(root, ".//dgm:ptLst/dgm:pt")
              if node.get("type") != "pres"]
    texts = [drawing_text(p) for body in bodies for p in nodes(body, "a:p")]
    if not any(text.strip() for text in texts):
        graphic = package.related(target, "diagramDrawing")
        if not graphic:
            extension = next((node for node in root.iter() if tag(node) == "dataModelExt"), None)
            if extension is not None:
                graphic = package.target(target, extension.get("relId") or extension.get(q("r:id")))
        if graphic:
            texts = [drawing_text(p) for p in nodes(package.xml(graphic), ".//a:p")]
    return [Block("SmartArt", text, f"{location}文字 {i}", key=f"{key}:{i}")
            for i, text in enumerate(texts, 1) if text.strip()]


def table_blocks(table, number, source_context=None):
    def cell_context(cell):
        texts = [drawing_text(p) for p in nodes(cell, "a:txBody/a:p")]
        return source_context("\n".join(texts), cell=True) if source_context else " ".join(texts)

    rows = nodes(table, "a:tr")
    headers = [cell_context(cell) for cell in nodes(rows[0], "a:tc")] if rows else []
    for row, node in enumerate(rows, 1):
        cells = nodes(node, "a:tc")
        row_label = cell_context(cells[0]) if cells else ""
        for col, cell in enumerate(cells, 1):
            header = headers[col - 1] if row > 1 and col <= len(headers) else ""
            strings = [drawing_text(p) for p in nodes(cell, "a:txBody/a:p")]
            whole_cell = sum(bool(text.strip()) for text in strings) == 1
            for i, text in enumerate(strings, 1):
                if text.strip():
                    location = f"表格 {number}，第 {row} 行第 {col} 列"
                    if len(strings) > 1:
                        location += f"，第 {i} 段"
                    context = "｜".join(filter(None, (header, row_label if col > 1 else "")))
                    yield Block("表格", text, location, context, unit_hint(header),
                                key=f"table:{number}:{row}:{col}:{i}", whole_cell=whole_cell)


def notes_blocks(package, part, skipped, use_shape_roles):
    root = package.xml(part)
    index = 0
    for shape, reason in shape_nodes(child(root, "p:cSld/p:spTree"), use_shape_roles=use_shape_roles):
        ph = shape_placeholder(shape)
        if ph and ph not in {"body", "obj", "sldNum"}:
            continue
        paras = nodes(shape, "p:txBody/a:p")
        context = "\n".join(drawing_text(p) for p in paras)
        blocks = []
        for paragraph in paras:
            visible = drawing_text(paragraph, include_page_fields=True)
            text = drawing_text(paragraph)
            if visible.strip():
                index += 1
                audit = ph != "sldNum" and bool(text.strip())
                blocks.append(Block("备注", text if audit else visible, f"备注第 {index} 段", context,
                                    audit=audit, raw=visible if text != visible and audit else "", key=f"note:{index}"))
        yield from mark_skipped(blocks, reason, skipped)


def static_blocks(package, part, kind, page, total, size, skipped, use_shape_roles):
    root = package.xml(part)
    shapes = shape_nodes(child(root, "p:cSld/p:spTree"), use_shape_roles=use_shape_roles)
    for i, (shape, reason) in enumerate(shapes, 1):
        if shape_placeholder(shape):
            continue
        name = shape_name(shape) or f"对象 {i}"
        blocks = []
        for p in nodes(shape, "p:txBody/a:p"):
            text = drawing_text(p, include_page_fields=True)
            if text.strip():
                audit = bool(drawing_text(p).strip()) and not structure_number(text, name, page, total, position(shape, size))
                blocks.append(Block(kind, text, f"{kind}「{name}」", audit=audit))
        yield from mark_skipped(blocks, reason, skipped)


def read_deck(path, include_notes=True, *, use_shape_roles=True, source_context=None):
    warnings = []
    slides = []
    skipped = Counter()
    with Package(path) as package:
        part = "ppt/presentation.xml"
        root = package.xml(part)
        index = nodes(root, "p:sldIdLst/p:sldId")
        slide_size = child(root, "p:sldSz")
        size = tuple(int(slide_size.get(axis, "0")) for axis in ("cx", "cy")) if slide_size is not None else (0, 0)
        for page, reference in enumerate(index, 1):
            target = package.target(part, reference.get(q("r:id")))
            if not target:
                raise ValueError(f"第 {page} 页的部件引用缺失。")
            slide_root = package.xml(target)
            layout = package.related(target, "slideLayout")
            layout_root = package.xml(layout) if layout else None
            inherited = {
                ph.get("idx", "0"): ph.get("type", "obj")
                for shape, _ in shape_nodes(child(layout_root, "p:cSld/p:spTree"), use_shape_roles=False)
                if (ph := placeholder_node(shape)) is not None
            }
            slide = Slide(page)
            slides.append(slide)
            num_table = num_chart = num_smartart = 0
            shapes = list(shape_nodes(child(slide_root, "p:cSld/p:spTree"), use_shape_roles=use_shape_roles))
            chart_labels = nearby_chart_labels([shape for shape, reason in shapes if not reason], size)
            for i, (shape, reason) in enumerate(shapes, 1):
                blocks = []
                name = shape_name(shape) or f"对象 {i}"
                ph = shape_placeholder(shape, inherited)
                paras = nodes(shape, "p:txBody/a:p")
                full_text = "\n".join(drawing_text(p) for p in paras)
                coords = position(shape, size)
                is_title = ph in {"title", "ctrTitle"} or bool(TITLE_NAME_RE.search(name))
                title_text = source_context(full_text) if source_context else full_text
                if not reason and title_text.strip():
                    near_top = coords[1] <= 0.28
                    if is_title or not slide.title and near_top:
                        slide.title = title_text.strip()
                    if is_title or near_top and not ph:
                        slide.pending |= bool(PENDING_RE.search(title_text))
                for p in paras:
                    visible = drawing_text(p, include_page_fields=True)
                    text = drawing_text(p)
                    if not visible.strip():
                        continue
                    audit = (bool(text.strip()) and ph != "sldNum"
                             and not structure_number(full_text, name, page, len(index), coords))
                    blocks.append(Block("正文", text if audit else visible, f"「{name}」", full_text, audit=audit,
                                        raw=visible if text != visible and audit else ""))
                data = child(shape, "a:graphic/a:graphicData")
                for item in data if data is not None else ():
                    if item.tag == q("a:tbl"):
                        num_table += 1
                        blocks.extend(table_blocks(item, num_table, source_context))
                    elif item.tag in {q("c:chart"), q("cx:chart")}:
                        num_chart += 1
                        label = f"图表 {num_chart}"
                        chart_part = package.target(target, item.get(q("r:id")))
                        if not chart_part:
                            warnings.append(f"第 {page} 页{label}没有可读取的关联部件。")
                            continue
                        chart_warnings = []
                        blocks.extend(chart_blocks(package, chart_part, label, f"chart:{num_chart}",
                                                   chart_warnings, chart_labels.get(shape, ())))
                        warnings.extend(f"第 {page} 页{warning}" for warning in chart_warnings)
                    elif item.tag == q("dgm:relIds"):
                        num_smartart += 1
                        art_warnings = []
                        blocks.extend(smartart_blocks(package, target, item, f"SmartArt {num_smartart}",
                                                      f"art:{num_smartart}", art_warnings))
                        warnings.extend(f"第 {page} 页{warning}" for warning in art_warnings)
                slide.blocks.extend(mark_skipped(blocks, reason, skipped))
            if layout:
                slide.blocks.extend(static_blocks(package, layout, "版式", page, len(index), size,
                                                  skipped, use_shape_roles))
                if all(node.get("showMasterSp", "1") not in MASTER_FLAGS for node in (slide_root, layout_root)):
                    master = package.related(layout, "slideMaster")
                    if master:
                        slide.blocks.extend(static_blocks(package, master, "母版", page, len(index), size,
                                                          skipped, use_shape_roles))
            if include_notes and (notes := package.related(target, "notesSlide")):
                slide.blocks.extend(notes_blocks(package, notes, skipped, use_shape_roles))
    return Deck(slides, warnings, skipped)
