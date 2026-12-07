"""Twelve general-purpose page renderers. Text and data stay editable."""

from pathlib import Path

from pptx.enum.text import MSO_ANCHOR
from pptx.parts.image import Image
from pptx.util import Inches

from _charts import add_chart, chart_texts
from _deck import InputError
from _draw import Text, char_units, rgb
from _metrics import NUMBER_TEXT
from _package import A, node, tag
from _style import Box


def _fits(used, box, what):
    if used > box.h + 0.001:
        raise InputError(f"{what}约需要 {used:.2f} 英寸，当前版面有 {box.h:.2f} 英寸，请改短或拆页")


def _cells(box, weights, gap):
    unit = (box.w - gap * (len(weights) - 1)) / sum(weights)
    x = box.x
    for weight in weights:
        width = weight * unit
        yield Box(x, box.y, width, box.h)
        x += width + gap


def _band(ctx, rows, weights, *, color="hair", top=0):
    """One editable column per item. Each item can become one animation target."""
    boxes = list(_cells(ctx.box, weights, ctx.gap * 1.65))
    for box, (name, texts) in zip(boxes, rows):
        ctx.rule(f"{name}.rule", box.x, box.y + top, box.w, color=color)
        ctx.elements[name] = ctx.stack(texts, box, gap=ctx.gap * 0.55, offset=top + ctx.gap)


def render_cover(ctx, page):
    ctx.stack([
        Text("kicker", page.get("kicker", ""), "label", "text_2"),
        Text("title", page["title"], "display"),
        Text("subtitle", page.get("subtitle", ""), "subtitle", "text_2"),
        Text("byline", page.get("byline", ""), "body", "text_2"),
    ], ctx.box, gap=ctx.gap * 0.62)


def render_agenda(ctx, page):
    ctx.title("目录")
    box = ctx.box
    rows = []
    for index, item in enumerate(page["items"]):
        name = f"items.{index}"
        rows.append((name, (
            Text(f"{name}.no", item["no"], "number", "text_2", size=ctx.style.sizes["subtitle"]),
            Text(f"{name}.title", item["title"] + ("：" if item["desc"] else ""), "label"),
            Text(f"{name}.desc", item["desc"], color="accent" if item.get("hero") else "text_1"),
        )))
    no_width = max(0.65 * ctx.scale, max(char_units(item["no"]) for item in page["items"])
                   * ctx.style.sizes["subtitle"] * ctx.scale / 72 * 1.15)
    label_size = ctx.measure("章", 1, "label").size / 72
    label_width = max(0.95 * ctx.scale, max(char_units(row[1][1].value) for row in rows) * label_size * 1.08)
    label_width = min(box.w * 0.41, label_width)
    desc_x = box.x + no_width + label_width + ctx.gap * 2
    widths = (no_width, label_width, box.right - desc_x)
    heights = [max(ctx.height(text, width) for text, width in zip(texts, widths))
               for _, texts in rows]
    padding = ctx.gap * 0.9
    required = sum(heights) + len(rows) * 2 * padding
    _fits(required, box, "目录")
    spacing = min(0.27 * ctx.scale, (box.h - required) / len(rows) + 2 * padding)
    y = box.y
    for (name, texts), height in zip(rows, heights):
        ctx.rule(f"{name}.rule", box.x, y, box.w)
        shapes = []
        for text, x, width in zip(texts, (box.x, box.x + no_width + ctx.gap, desc_x), widths):
            if text.value:
                center = (height - ctx.height(text, width)) / 2
                shapes.append(ctx.draw(text, Box(x, y + padding + center, width, height - center)))
        ctx.elements[name] = tuple(shapes)
        y += height + spacing


def render_section(ctx, page):
    ctx.stack([
        Text("no", page["no"], "display", "text_2", font="number"),
        Text("title", page["title"], "title"),
        Text("desc", page.get("desc", ""), "body", "text_2"),
    ], ctx.box, gap=ctx.gap * 0.45)


def render_statement(ctx, page):
    ctx.stack([
        Text("lead", page.get("lead", ""), "subtitle", "text_2"),
        Text("text", page["text"], "display"),
    ], ctx.box, gap=ctx.gap * 0.85)


def render_kpi(ctx, page):
    ctx.title(page["title"])
    sizes = ctx.style.sizes
    weights, rows = [], []
    for index, item in enumerate(page["items"]):
        hero = item.get("hero", False)
        role = "number_hero" if hero else "number"
        size = min(sizes[role], sizes["display"] if hero else sizes["title"])
        name = f"items.{index}"
        if "status" in item:
            ink, bold = ctx.style.status(item["status"])
        else:
            ink, bold = ("accent" if hero else "text_1"), None
        texts = [
            Text(f"{name}.value", item["value"], role, ink, size=size, bold=bold),
            Text(f"{name}.label", item["label"], "label"),
        ]
        sub = item.get("sub", "")
        comparison = item.get("compare")
        if comparison:
            value = f"{comparison['label']} {comparison['value']}"
            if "".join(value.split()) not in "".join(sub.split()):
                texts.append(Text(f"{name}.compare", value, "body", "text_2"))
        texts.append(Text(f"{name}.sub", sub, "body", "text_2"))
        rows.append((name, texts))
        weights.append(1.38 if hero else 1)
    _band(ctx, rows, weights, top=ctx.gap)


def render_compare(ctx, page):
    ctx.title(page["title"])
    box = ctx.box
    columns = list(_cells(box, [1.2, 1, 1], ctx.gap * 1.4))
    label_h = max(ctx.height(Text("label", label, "label"), cell.w)
                  for label, cell in zip(page["labels"], columns[1:]))
    rows = []
    for index, row in enumerate(page["rows"]):
        name = f"rows.{index}"
        hero = row.get("hero", False)
        size = ctx.style.sizes["title"] if hero else ctx.style.sizes["subtitle"]
        before, after = map(str, row["values"])
        if "status" in row:
            ink, bold = ctx.style.status(row["status"])
        else:
            ink, bold = ("accent" if hero else "text_1"), None
        rows.append((name, [
            Text(f"{name}.label", row["label"], "label"),
            Text(f"{name}.before", before, "number", "text_2", size=size, align="right"),
            Text(f"{name}.after", after, "number", ink, size=size, align="right", bold=bold),
        ]))
    heights = [max(ctx.height(text, cell.w) for text, cell in zip(texts, columns))
               for _, texts in rows]
    padding = ctx.gap
    _fits(label_h + padding + sum(heights) + len(rows) * 2 * padding, box, "对比行")
    for index, (label, cell) in enumerate(zip(page["labels"], columns[1:])):
        ctx.text(f"labels.{index}", label, Box(cell.x, box.y, cell.w, label_h), role="label",
                 color="text_2", align="right")
    y = box.y + label_h + padding
    for (name, texts), height in zip(rows, heights):
        ctx.rule(f"{name}.rule", box.x, y, box.w)
        shapes = []
        for text, cell in zip(texts, columns):
            natural = ctx.height(text, cell.w)
            shapes.append(ctx.draw(text, Box(cell.x, y + padding + (height - natural) / 2, cell.w, natural)))
        ctx.elements[name] = tuple(shapes)
        y += height + 2 * padding
    ctx.rule("compare-end", box.x, y, box.w)


def render_timeline(ctx, page):
    ctx.title(page["title"])
    rows = []
    for index, item in enumerate(page["steps"]):
        name = f"steps.{index}"
        rows.append((name, [
            Text(f"{name}.when", item["when"], "number", "accent" if item.get("hero") else "text_1",
                 size=ctx.style.sizes["title"]),
            Text(f"{name}.tag", item.get("tag", ""), "label"),
            Text(f"{name}.text", item["text"], "body", "text_2"),
        ]))
    _band(ctx, rows, [1] * len(rows), color="rule", top=ctx.gap)


def render_chart(ctx, page):
    ctx.title(page["title"])
    box = ctx.box
    label, note = chart_texts(page["chart"])
    top = ctx.height(label, box.w) + ctx.gap * 0.55
    bottom = ctx.height(note, box.w) + ctx.gap * 0.55 if note.value else 0
    _fits(top + bottom, box, "图表说明")
    ctx.draw(label, box)
    add_chart(ctx, page["chart"], Box(box.x, box.y + top, box.w, box.h - top - bottom))
    if note.value:
        ctx.draw(note, Box(box.x, box.bottom - bottom + ctx.gap * 0.55, box.w, bottom - ctx.gap * 0.55))


def _numbers(rows, index):
    missing = {"", "—", "–", "-", "N/A", "NA"}
    values = [str(row[index]).strip() for row in rows if str(row[index]).strip() not in missing]
    return bool(values) and all(NUMBER_TEXT.fullmatch(value) for value in values)


def _table_rule(cell, side, color=None, weight=0):
    tc = cell._tc.get_or_add_tcPr()
    name = tag(A, f"ln{side}")
    line = tc.find(name)
    if line is not None:
        tc.remove(line)
    line = node(tc, A, f"ln{side}", w=round(weight * 12700))
    # Cell lines have a fixed order and precede the cell fill.
    border_tags = [tag(A, f"ln{edge}") for edge in ("L", "R", "T", "B", "TlToBr", "BlToTr")]
    position = border_tags.index(name)
    for index, child in enumerate(tc):
        if child is line:
            break
        if child.tag not in border_tags[:position]:
            tc.remove(line)
            tc.insert(index, line)
            break
    if color is None:
        node(line, A, "noFill")
    else:
        node(node(line, A, "solidFill"), A, "srgbClr", val=color)


def render_table(ctx, page):
    ctx.title(page["title"])
    box = ctx.box
    rows = [page["header"], *page["rows"]]
    columns = len(rows[0])
    status = page.get("status", {})
    status_col = status.get("col", -1)
    roles = page.get("columns")
    if roles is None:
        numeric = [_numbers(page["rows"], index) and index != status_col for index in range(columns)]
    else:
        numeric = [role in {"number", "time"} for role in roles]
    weights = [max(3.8, min(17, max(char_units(str(row[index])) for row in rows)))
               for index in range(columns)]
    widths = [cell.w for cell in _cells(box, weights, 0)]
    pad_x = ctx.gap * 0.65
    pad_y = ctx.gap * 0.6
    fits = [[ctx.measure(str(value), width - 2 * pad_x, "label" if index == 0 else "body",
                         bold=index == 0 or index - 1 == page.get("hero"))
             for value, width in zip(row, widths)] for index, row in enumerate(rows)]
    for row_index, row_fits in enumerate(fits):
        for column_index, fit in enumerate(row_fits):
            if numeric[column_index] and fit.lines > 1:
                raise InputError(f"表格第 {row_index + 1} 行第 {column_index + 1} 列的数字放不进一行，请拆列表格")
    heights = [max(fit.height for fit in row_fits) + 2 * pad_y for row_fits in fits]
    _fits(sum(heights), box, "表格")
    extra = min(ctx.gap * 0.45, (box.h - sum(heights)) / len(heights))
    heights = [height + extra for height in heights]

    frame = ctx.slide.shapes.add_table(len(rows), columns, Inches(box.x), Inches(box.y),
                                       Inches(box.w), Inches(sum(heights)))
    frame.name = "table"
    table = frame.table
    table.first_row = table.last_row = table.first_col = table.last_col = False
    table.horz_banding = table.vert_banding = False
    for col, width in zip(table.columns, widths):
        col.width = Inches(width)
    for row, height in zip(table.rows, heights):
        row.height = Inches(height)
    for row_index, row in enumerate(rows):
        header = row_index == 0
        hero = page.get("hero") == row_index - 1
        last = row_index == len(rows) - 1
        for col, value in enumerate(row):
            cell = table.cell(row_index, col)
            cell.fill.solid()
            cell.fill.fore_color.rgb = rgb(ctx.background)
            cell.margin_left = cell.margin_right = Inches(pad_x)
            cell.margin_top = cell.margin_bottom = Inches(pad_y)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            status_role = None
            if not header and col == status_col:
                status_role = status["map"].get(str(value))
            ink, strong = ctx.style.status(status_role)
            ctx.write_frame(cell.text_frame, str(value), fits[row_index][col], "label" if header else "body", ink,
                            align="right" if numeric[col] else "left", bold=header or strong or hero)
            for side in ("L", "R", "TlToBr", "BlToTr"):
                _table_rule(cell, side)
            top = "rule" if row_index < 2 else "hair"
            _table_rule(cell, "T", ctx.palette[top], 1.4 if header else 0.65)
            bottom = "rule" if header or last else "hair"
            _table_rule(cell, "B", ctx.palette[bottom], 1.4 if last else 0.65)
    ctx.elements["table"] = frame


def render_quote(ctx, page):
    size = ctx.style.sizes["title"]
    texts = [Text("text", page["text"], "title", size=size, font="quote", bold=False)]
    if not ctx.has_chrome:
        texts.append(Text("source", page["source"], "footnote", "text_3"))
    ctx.stack(texts, ctx.box, gap=ctx.gap * 1.5)


def render_closing(ctx, page):
    ctx.title(page["title"])
    rows = []
    for index, item in enumerate(page["items"]):
        name = f"items.{index}"
        rows.append((name, [
            Text(f"{name}.when", item["when"], "number", "accent" if item.get("hero") else "text_1",
                 size=ctx.style.sizes["title"]),
            Text(f"{name}.text", item["text"], "body"),
            Text(f"{name}.owner", item.get("owner", ""), "body", "text_2"),
        ]))
    _band(ctx, rows, [1] * len(rows), color="rule", top=ctx.gap)


def _checklist_column(ctx, rows, box):
    y = box.y
    for name, texts in rows:
        ctx.rule(f"{name}.rule", box.x, y, box.w)
        y += ctx.gap * 0.72
        ctx.elements[name] = ctx.stack(texts, Box(box.x, y, box.w, box.bottom - y), gap=ctx.gap * 0.32)
        y += sum(ctx.height(text, box.w) for text in texts) + ctx.gap * (1.2 if len(texts) > 1 else 0.95)


def render_checklist(ctx, page):
    ctx.title(page["title"])
    rows = []
    for index, item in enumerate(page["unsourced"]):
        name = f"unsourced.{index}"
        rows.append((name, [Text(f"{name}.text", item["text"], "label", "text_2"),
                            Text(f"{name}.why", item["why"], "body", "text_2")]))
    assumptions = [(f"assumptions.{i}", [Text(f"assumptions.{i}.text", value)])
                   for i, value in enumerate(page["assumptions"])]
    box = ctx.box
    if rows and assumptions:
        left, right = _cells(box, [1, 1.08], ctx.gap * 2.5)
    else:
        left = right = box
    heading = Text("assumptions-heading", "我替你假设了这些：", "label")
    top = ctx.height(heading, right.w) + ctx.gap * 0.8 if assumptions else 0
    if rows:
        _checklist_column(ctx, rows, Box(left.x, left.y + top, left.w, left.h - top))
    if assumptions:
        ctx.draw(heading, right)
        _checklist_column(ctx, assumptions, Box(right.x, right.y + top, right.w, right.h - top))


def render_points(ctx, page):
    ctx.title(page["title"])
    box = ctx.box
    rows = []
    for index, item in enumerate(page["items"]):
        name = f"items.{index}"
        rows.append((name, [Text(f"{name}.title", item["title"], "label"),
                            Text(f"{name}.text", item["text"], "body", "text_2")]))
    gap = ctx.gap * 0.55
    heights = [sum(ctx.height(text, box.w) for text in texts) + gap for _, texts in rows]
    padding = ctx.gap * 0.8
    _fits(sum(heights) + 2 * padding * len(rows), box, "要点列表")
    y = box.y
    for (name, texts), height in zip(rows, heights):
        ctx.rule(f"{name}.rule", box.x, y, box.w)
        ctx.elements[name] = ctx.stack(texts, Box(box.x, y + padding, box.w, height), gap=gap)
        y += height + 2 * padding


def render_picture(ctx, page):
    if page.get("title"):
        ctx.title(page["title"])
    box = ctx.box
    path = ctx.deck_dir / Path(page["image"])
    caption = Text("caption", page["caption"], "caption", "text_2")
    caption_height = ctx.height(caption, box.w)
    height = box.h - caption_height - ctx.gap
    if height <= 0.65 * ctx.scale:
        raise InputError("图片空间不足，请缩短图注或拆页")
    try:
        width_px, height_px = Image.from_file(str(path)).size
        if not (width_px and height_px):
            raise ValueError("图片为空")
        factor = min(box.w / width_px, height / height_px)
        width, used = width_px * factor, height_px * factor
        shape = ctx.slide.shapes.add_picture(str(path), Inches(box.x), Inches(box.y), Inches(width), Inches(used))
    except (OSError, ValueError, KeyError) as exc:
        raise InputError(f"无法打开图片 {page['image']}（{exc}）") from exc
    shape.name = "image"
    ctx.elements["image"] = shape
    ctx.draw(caption, Box(box.x, box.y + used + ctx.gap, box.w, caption_height))


RENDERERS = {
    "cover": render_cover, "agenda": render_agenda, "section": render_section,
    "statement": render_statement, "kpi": render_kpi, "compare": render_compare,
    "timeline": render_timeline, "chart": render_chart, "table": render_table,
    "quote": render_quote, "closing": render_closing, "checklist": render_checklist,
    "points": render_points, "picture": render_picture,
}
