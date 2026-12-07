"""Tables, native charts, SmartArt and media facts in a presentation package."""

from io import BytesIO
from itertools import groupby
from pathlib import PurePosixPath
import re
import struct
from xml.etree.ElementTree import ParseError

from PIL import Image

from _common import from_emu, numeric
from _ooxml import (Package, attr, child, children, enabled, first, fraction, image_links,
                    integer, parse_xml, qn, read_fill, read_line, tag)
from _text import source, text_body


def node_text(node):
    return node.text or "" if node is not None else ""


def series_number(text):
    numeric_value = numeric(text, None)
    if numeric_value is None:
        return text or None
    return int(numeric_value) if numeric_value.is_integer() else numeric_value


def cell_coordinates(reference):
    col = 0
    for character in reference.group(1):
        col = col * 26 + ord(character) - ord("A") + 1
    return col, int(reference.group(2))


def workbook_ref(workbook, formula):
    """Use stored worksheet values when a chart's cache is missing."""
    if not workbook or "!" not in formula:
        return None
    sheet_name, address = formula.rsplit("!", 1)
    sheet_name = sheet_name.strip("'").replace("''", "'")
    if sheet_name not in workbook:
        return None
    cells = workbook[sheet_name]
    points = [re.fullmatch(r"([A-Z]+)([1-9]\d*)", ref) for ref in address.replace("$", "").upper().split(":")]
    if len(points) > 2 or any(point is None for point in points):
        return None
    left, top = cell_coordinates(points[0])
    right, bottom = cell_coordinates(points[-1])
    count = (right - left + 1) * (bottom - top + 1)
    if right < left or bottom < top or count > 100_000:
        return None
    return [cells.get((col, row)) for row in range(top, bottom + 1) for col in range(left, right + 1)]


def read_workbook(data):
    with Package(BytesIO(data)) as workbook:
        root_part = "xl/workbook.xml"
        if root_part not in workbook.names:
            return {}
        shared_part = workbook.related(root_part, "sharedStrings")
        strings = []
        if shared_part:
            strings = ["".join(node_text(text) for text in item.iter(qn("x", "t")))
                       for item in workbook.xml(shared_part)]
        sheets = {}
        for node in children(workbook.xml(root_part), "x:sheets/x:sheet"):
            target = workbook.target(root_part, node.get(qn("r", "id")))
            if not target or target not in workbook.names:
                continue
            cells = {}
            for cell in workbook.xml(target).iter(qn("x", "c")):
                address = re.fullmatch(r"([A-Z]+)([1-9]\d*)", cell.get("r", ""))
                if address is None:
                    continue
                value = child(cell, "x:v")
                kind = cell.get("t", "n")
                raw = node_text(value)
                if kind == "s":
                    index = integer(raw, -1)
                    actual = strings[index] if 0 <= index < len(strings) else None
                elif kind == "inlineStr":
                    actual = "".join(node_text(item) for item in cell.iter(qn("x", "t")))
                else:
                    actual = series_number(raw) if kind == "n" else raw
                cells[cell_coordinates(address)] = actual
            sheets[node.get("name")] = cells
        return sheets


def cached_values(cache, numeric_type):
    points = {integer(point.get("idx"), -1): node_text(child(point, "c:v")) for point in children(cache, "c:pt")}
    points = {index: value for index, value in points.items() if 0 <= index < 100_000}
    if not points:
        return []
    count = min(100_000, max(integer(attr(child(cache, "c:ptCount"), "val")), max(points) + 1))
    return [(series_number(points[index]) if numeric_type else points[index]) if index in points else None
            for index in range(count)]


def chart_values(node, workbook):
    if node is None:
        return None
    cell = child(node, "c:v")
    if cell is not None:
        return {"items": [node_text(cell)], "source": "literal", "formula": None}
    formula = next((node_text(item) for item in node.iter(qn("c", "f"))), None)
    for key in ("numCache", "numLit", "strCache", "strLit", "multiLvlStrCache"):
        cache = next(node.iter(qn("c", key)), None)
        if cache is None:
            continue
        data = ({"levels": [cached_values(level, False) for level in children(cache, "c:lvl")]}
                if key == "multiLvlStrCache" else {"items": cached_values(cache, key.startswith("num"))})
        if any(data.values()):
            return {"source": "cache" if "Cache" in key else "literal", "formula": formula,
                    "format_code": node_text(child(cache, "c:formatCode")) or None, **data}
    read = workbook_ref(workbook, formula) if formula else None
    return {"items": read or [], "source": "embedded_workbook" if read is not None else "unresolved",
            "formula": formula}


def series_paint(node, theme, color_map, rels, plot_type):
    sppr = child(node, "c:spPr")
    fill = read_fill(sppr, theme, color_map, rels)
    line = read_line(child(sppr, "a:ln"), theme, color_map, rels)
    marker_fill = read_fill(child(node, "c:marker/c:spPr"), theme, color_map, rels)
    line_color = ((line or {}).get("fill") or {}).get("color")
    fill_color = (fill or {}).get("color")
    marker_color = (marker_fill or {}).get("color")
    color = ((line_color or fill_color) if plot_type.startswith(("line", "scatter", "radar"))
             else (fill_color or line_color)) or marker_color
    return fill, line, color


def read_chart(package, part, theme, color_map):
    if not part or part not in package.names:
        return {"part": part, "status": "chart_part_missing"}
    root = package.xml(part)
    rels = package.rels(part)
    workbook_part = package.target(part, attr(child(root, "c:externalData"), qn("r", "id")))
    workbook = None
    series_nodes = children(root, ".//c:ser")
    cached_nodes = ("numCache", "strCache", "multiLvlStrCache")
    needs_workbook = any(child(item, "c:f") is not None and
                         not any(child(item, f"c:{kind}") is not None for kind in cached_nodes)
                         for series in series_nodes for item in series.iter())
    workbook_issue = None
    if needs_workbook and workbook_part and workbook_part in package.names:
        try:
            workbook = read_workbook(package.read(workbook_part))
        except (OSError, ValueError, KeyError) as exc:
            workbook_issue = "无法读取嵌入工作表：" + str(exc)
    chart = child(root, "c:chart")
    area = child(chart, "c:plotArea")
    plots = []
    number_formats = []
    for plot in area if area is not None else ():
        kind = tag(plot)
        if not kind.endswith("Chart"):
            continue
        series = []
        for item in children(plot, "c:ser"):
            name = chart_values(child(item, "c:tx"), workbook)
            fill, line, color = series_paint(item, theme, color_map, rels, kind)
            data = {key: value for key, element in (("categories", "cat"), ("values", "val"), ("x", "xVal"),
                                                    ("y", "yVal"), ("bubble_size", "bubbleSize"))
                    if (value := chart_values(child(item, f"c:{element}"), workbook)) is not None}
            point_colors = []
            for point in children(item, "c:dPt"):
                _, _, point_color = series_paint(point, theme, color_map, rels, kind)
                if point_color:
                    point_colors.append({"index": integer(attr(child(point, "c:idx"), "val")), "color": point_color})
            order = integer(attr(child(item, "c:order"), "val"), len(series))
            series.append({
                "index": integer(attr(child(item, "c:idx"), "val"), len(series)), "order": order,
                "name": next(iter((name or {}).get("items", [])), None),
                "name_source": name, "data": data, "fill": fill, "line": line, "color": color,
                "color_source": "explicit_chart_series" if color else "automatic_or_unresolved",
                "point_colors": point_colors,
            })
            number_formats.extend(value["format_code"] for value in data.values() if value.get("format_code"))
        plots.append({"type": kind, "vary_colors": enabled(attr(child(plot, "c:varyColors"), "val")),
                      "series": series})
    axes = []
    for axis in area if area is not None else ():
        if tag(axis) not in ("catAx", "valAx", "dateAx", "serAx"):
            continue
        grid = child(axis, "c:majorGridlines")
        axes.append({"type": tag(axis), "major_gridlines": grid is not None,
                     "grid_line": read_line(child(grid, "c:spPr/a:ln"), theme, color_map, rels),
                     "label_sizes_pt": [numeric(node.get("sz")) / 100 for node in
                                        children(axis, "c:txPr/a:p/a:pPr/a:defRPr") if node.get("sz")]})
    return {
        "part": part, "types": [plot["type"] for plot in plots], "plots": plots, "axes": axes,
        "chart_style": attr(first(child(root, "c:style"), child(root, "mc:AlternateContent/mc:Fallback/c:style")), "val"),
        "embedded_workbook": workbook_part, "workbook_issue": workbook_issue,
        "format_codes": sorted(set(number_formats)),
        "images": image_links(root, rels),
    }


def read_smartart(package, part, data, text_args):
    rel_ids = child(data, "dgm:relIds")
    rels = {name: package.target(part, attr(rel_ids, qn("r", name))) for name in ("dm", "lo", "qs", "cs")}
    model_part = rels["dm"]
    points = []
    if model_part and model_part in package.names:
        model = package.xml(model_part)
        for item in children(model, ".//dgm:ptLst/dgm:pt"):
            if item.get("type") == "pres":
                continue
            text = text_body(child(item, "dgm:t"), **{**text_args, "part": model_part})
            if text and text["text"].strip():
                points.append({"id": item.get("modelId"), "type": item.get("type", "node"), "text": text})
        drawing_part = package.related(model_part, "diagramDrawing")
        if not drawing_part:
            drawing_part = next((package.target(model_part, node.get("relId") or node.get(qn("r", "id")))
                                 for node in model.iter() if tag(node) == "dataModelExt"), None)
        if not points and drawing_part and drawing_part in package.names:
            for owner in package.xml(drawing_part).iter():
                for item in owner:
                    if tag(item) != "txBody":
                        continue
                    text = text_body(item, **{**text_args, "part": drawing_part})
                    if text and text["text"].strip():
                        points.append({"id": owner.get("modelId"), "type": "drawing_fallback", "text": text})
    return {"parts": rels, "part": model_part, "points": points}


def table_regions(properties, row, col, row_count, col_count):
    first_row = row == 0 and enabled(attr(properties, "firstRow"))
    last_row = row == row_count - 1 and enabled(attr(properties, "lastRow"))
    first_col = col == 0 and enabled(attr(properties, "firstCol"))
    last_col = col == col_count - 1 and enabled(attr(properties, "lastCol"))
    regions = [
        ("nwCell", first_row and first_col), ("neCell", first_row and last_col),
        ("swCell", last_row and first_col), ("seCell", last_row and last_col),
        ("firstRow", first_row), ("lastRow", last_row), ("firstCol", first_col), ("lastCol", last_col),
        (f"band{row % 2 + 1}H", enabled(attr(properties, "bandRow"))),
        (f"band{col % 2 + 1}V", enabled(attr(properties, "bandCol"))), ("wholeTbl", True),
    ]
    return [key for key, included in regions if included]


def read_table(package, part, table, table_styles, theme, color_map, text_args):
    rows = children(table, "a:tr")
    columns = [from_emu(integer(node.get("w"))) for node in children(table, "a:tblGrid/a:gridCol")]
    props = child(table, "a:tblPr")
    style_id = node_text(child(props, "a:tableStyleId")) or attr(table_styles, "def")
    style = next((node for node in children(table_styles, "a:tblStyle") if node.get("styleId") == style_id), None)
    grid = []
    for row_index, row in enumerate(rows):
        cells = []
        for column, cell in enumerate(children(row, "a:tc")):
            regions = table_regions(props, row_index, column, len(rows), len(columns))
            mapped_style = [child(style, f"a:{region}") for region in regions]
            tc_props = child(cell, "a:tcPr")
            rels = package.rels(part)
            fills = [read_fill(tc_props, theme, color_map, rels)]
            fills.extend(read_fill(first(child(item, "a:tcStyle/a:fill"), child(item, "a:tcStyle")),
                                   theme, color_map, rels) for item in mapped_style)
            tc_font = first(*(child(item, "a:tcTxStyle") for item in mapped_style))
            effective_ref = child(tc_font, "a:fontRef")
            ref_color = theme.color(first(effective_ref, tc_font), color_map)
            font_ref = None
            if effective_ref is not None or ref_color:
                font_origin = source("table.style", part)
                font_ref = ("majorFont" if attr(effective_ref, "idx") == "major" else "minorFont",
                            {**ref_color, "source": font_origin} if ref_color else None, font_origin)
            text = text_body(child(cell, "a:txBody"), **{**text_args, "font_ref": font_ref, "table_rpr": tc_font})
            cells.append({"column": column + 1, "column_span": integer(cell.get("gridSpan"), 1),
                          "row_span": integer(cell.get("rowSpan"), 1),
                          "h_merge": enabled(cell.get("hMerge")), "v_merge": enabled(cell.get("vMerge")),
                          "text": text, "fill": first(*fills)})
        grid.append({"index": row_index + 1, "height_in": from_emu(integer(row.get("h"))), "cells": cells})
    return {"row_count": len(rows), "column_count": len(columns), "column_widths_in": columns,
            "style_id": style_id, "style_resolved": style is not None, "rows": grid}


def media_size(data, suffix):
    """The natural width and height ratio. Units are meaningful only as a ratio for vectors."""
    if suffix == ".svg":
        root = parse_xml(data)
        dimensions = re.findall(r"[-+]?\d+(?:\.\d+)?", root.get("viewBox", ""))
        if len(dimensions) == 4:
            return tuple(float(value) for value in dimensions[2:])
        width, height = root.get("width", ""), root.get("height", "")
        match_w = re.fullmatch(r"(\d+(?:\.\d+)?)(?:px)?", width)
        match_h = re.fullmatch(r"(\d+(?:\.\d+)?)(?:px)?", height)
        return (float(match_w[1]), float(match_h[1])) if match_w and match_h else None
    if suffix == ".emf" and len(data) >= 44:
        x0, y0, x1, y1 = struct.unpack_from("<iiii", data, 24)
        return abs(x1 - x0), abs(y1 - y0)
    with Image.open(BytesIO(data)) as image:
        return image.size


class Media:
    def __init__(self, package):
        self.package = package
        self.sizes = {}
        self.qr_candidates = {}

    def dimensions(self, path):
        if not path or path not in self.package.names:
            return None
        if path not in self.sizes:
            suffix = PurePosixPath(path).suffix.lower()
            try:
                self.sizes[path] = media_size(self.package.read(path), suffix)
            except (OSError, ValueError, ParseError, Image.DecompressionBombError):
                self.sizes[path] = None
        return self.sizes[path]

    def qr_candidate(self, path):
        if not path or path not in self.package.names:
            return False
        if path not in self.qr_candidates:
            size = self.dimensions(path)
            value = False
            if size and min(size) >= 21 and 0.85 <= size[0] / size[1] <= 1.18:
                try:
                    with Image.open(BytesIO(self.package.read(path))) as image:
                        value = has_qr_finders(image)
                except (OSError, ValueError, Image.DecompressionBombError):
                    pass
            self.qr_candidates[path] = value
        return self.qr_candidates[path]


def finder_centers(samples):
    segments = [(ink, sum(1 for _ in group)) for ink, group in groupby(samples)]
    position = 0
    for i, (ink, length) in enumerate(segments):
        window = segments[i:i + 5]
        if ink and len(window) == 5:
            lengths = [count for _, count in window]
            unit = sum(lengths) / 7
            if unit >= 1 and all(abs(count / unit - target) <= 0.65
                                 for count, target in zip(lengths, (1, 1, 3, 1, 1))):
                yield position + lengths[0] + lengths[1] + lengths[2] / 2, unit
        position += length


def has_qr_finders(image):
    """Check for three QR-like position markers without decoding the image."""
    rgba = image.convert("RGBA")
    rgba.thumbnail((192, 192), Image.Resampling.NEAREST)
    sample = Image.alpha_composite(Image.new("RGBA", rgba.size, "white"), rgba).convert("L")
    sample = sample.point(lambda value: 255 if value < 128 else 0)
    bounds = sample.getbbox()
    if not bounds:
        return False
    sample = sample.crop(bounds)
    width, height = sample.size
    if min(width, height) < 21 or not 0.85 <= width / height <= 1.18:
        return False
    pixels = sample.load()
    columns = {}
    corners = set()
    for y in range(height):
        if height * 0.36 < y < height * 0.64:
            continue
        for x, unit in finder_centers(pixels[x, y] > 0 for x in range(width)):
            corner = "tl" if x < width * 0.36 and y < height * 0.36 else (
                "tr" if x > width * 0.64 and y < height * 0.36 else
                "bl" if x < width * 0.36 and y > height * 0.64 else None)
            if not corner or corner in corners:
                continue
            col = int(x)
            if col not in columns:
                columns[col] = list(finder_centers(pixels[col, row] > 0 for row in range(height)))
            if any(abs(center - y) <= max(1, unit * 1.4) and 0.7 <= v_unit / unit <= 1.4
                   for center, v_unit in columns[col]):
                corners.add(corner)
                if len(corners) == 3:
                    return True
    return False


def picture_geometry(blip_fill, links, width, height, media):
    crop = {side: round(fraction(attr(child(blip_fill, "a:srcRect"), side)), 5) for side in ("l", "t", "r", "b")}
    local = [link for link in links if not link["external"]]
    dimensions = next((size for link in local if (size := media.dimensions(link["part"]))), None)
    original = None
    if dimensions and min(dimensions) > 0:
        original = dimensions[0] / dimensions[1]
    visible_height = 1 - crop["t"] - crop["b"]
    visible_width = 1 - crop["l"] - crop["r"]
    cropped = original * visible_width / visible_height if original and min(visible_width, visible_height) > 0 else None
    displayed = width / height if width and height else None
    return {
        "images": links, "crop": crop, "natural_size": dimensions,
        "natural_aspect": round(original, 4) if original else None,
        "crop_aspect": round(cropped, 4) if cropped else None,
        "box_aspect": round(displayed, 4) if displayed else None,
        "aspect_changed": abs(displayed / cropped - 1) > 0.03 if cropped and displayed else None,
    }
