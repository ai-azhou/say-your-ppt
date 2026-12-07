"""Native charts with editable data in their related Excel workbook."""

from copy import deepcopy

from lxml import etree
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION, XL_MARKER_STYLE, XL_TICK_LABEL_POSITION
from pptx.enum.dml import MSO_LINE_DASH_STYLE
from pptx.opc.constants import CONTENT_TYPE as CT
from pptx.util import Inches, Pt

from _deck import InputError
from _draw import Text, char_units, font_xml, rgb
from _package import A, C, node, tag


TYPES = {"column": XL_CHART_TYPE.COLUMN_CLUSTERED, "bar": XL_CHART_TYPE.BAR_CLUSTERED,
         "line": XL_CHART_TYPE.LINE_MARKERS}


def normalize_axis_ids(presentation):
    """Renumber every chart's axis ids to small positive integers.

    python-pptx's chart templates use negative ids for some chart types (-2068027336, -2113994440).
    They are invalid under ECMA-376 (xs:unsignedInt) and PowerPoint offers to repair the file
    (seen 12-07). Charts drawn by style plug-ins are covered too, because this walks every chart part.
    """
    for part in presentation.part.package.iter_parts():
        if part.content_type != CT.DML_CHART:
            continue
        ids = {}
        for name in ("axId", "crossAx"):
            for axis in part._element.iter(tag(C, name)):
                axis.set("val", ids.setdefault(axis.get("val"), str(100001 + len(ids))))


def _line(line, color, width=1.8, dash=None):
    line.color.rgb = rgb(color)
    line.width = Pt(width)
    if dash is not None:
        line.dash_style = dash


def _marker(marker, color, size):
    marker.style = XL_MARKER_STYLE.CIRCLE
    marker.size = size
    marker.format.fill.solid()
    marker.format.fill.fore_color.rgb = rgb(color)
    _line(marker.format.line, color, 0.7)


def _fill(format_, color):
    format_.fill.solid()
    format_.fill.fore_color.rgb = rgb(color)
    format_.line.fill.background()


def _chart_background(chart, color):
    space = chart._chartSpace
    props = etree.Element(tag(C, "spPr"))
    tx = space.find(tag(C, "txPr"))
    tx.addprevious(props)
    node(node(props, A, "solidFill"), A, "srgbClr", val=color)
    node(node(props, A, "ln"), A, "noFill")


def _move_reference(reference_series):
    """Use the same category and value axes as the native bars or columns."""
    series = reference_series._element
    inverted = series.find(tag(C, "invertIfNegative"))
    if inverted is not None:
        series.remove(inverted)
    props = series.find(tag(C, "spPr"))
    marker = etree.Element(tag(C, "marker"))
    node(marker, C, "symbol", val="none")
    props.addnext(marker)
    raw = series.getparent()
    line = etree.Element(tag(C, "lineChart"))
    node(line, C, "grouping", val="standard")
    line.append(series)
    node(line, C, "marker", val=0)
    node(line, C, "smooth", val=0)
    for axis in raw.findall(tag(C, "axId")):
        line.append(deepcopy(axis))
    raw.addnext(line)


def add_chart(ctx, data, box):
    kind = data["kind"]
    n_data = len(data["series"])
    n_categories = len(data["categories"])
    reference = data.get("reference")
    label_size = ctx.measure("0", 1, "chart_label").size
    legend_height = label_size / 72 * 1.5 if reference or n_data > 1 else 0
    if box.h < 2.05 + legend_height:
        raise InputError("原生图表的可用高度不足，请缩短图注或把图表拆页")
    category_width = max(char_units(label) for label in data["categories"]) * label_size / 72
    if kind == "bar":
        bands = (box.h - legend_height - 0.55) / n_categories
        if bands < (n_data * 0.9 + 0.3) * label_size / 72 or category_width > box.w * 0.38:
            raise InputError("条形图的类目或数值标签放不下，请缩短类目名称或拆页")
    else:
        band_width = (box.w - 0.9) / n_categories
        if band_width < category_width * 0.93:
            raise InputError("横轴类目名称放不下，请缩短类目名称或拆页")
        if kind == "column":
            widest = max(char_units(str(value)) for series in data["series"] for value in series["values"])
            if band_width < widest * label_size * n_data / 72:
                raise InputError("柱顶数值标签放不下，请减少类目或系列数并拆页")

    chart_data = CategoryChartData()
    chart_data.categories = data["categories"]
    for series in data["series"]:
        chart_data.add_series(series["name"], series["values"])
    if reference:
        chart_data.add_series(reference["label"], [reference["value"]] * n_categories)

    frame = ctx.slide.shapes.add_chart(TYPES[kind], Inches(box.x), Inches(box.y),
                                       Inches(box.w), Inches(box.h), chart_data)
    frame.name = "chart"
    chart = frame.chart
    chart.has_title = False
    plot = chart.plots[0]
    main = list(plot.series)
    colors = [color.upper() for color in ctx.palette["data"][1:]
              if color.upper() != ctx.palette["accent"]]
    colors = colors or [ctx.palette["text_2"]]
    highlight = set(data.get("highlight", []))
    for series_number, series in enumerate(main[:n_data]):
        color = colors[series_number % len(colors)]
        if kind == "line":
            _line(series.format.line, color, 2.5)
            _marker(series.marker, color, 6)
        else:
            _fill(series.format, color)
            # Show the same chosen ink for a negative column or bar.
            invert = series._element.find(tag(C, "invertIfNegative"))
            if invert is None:
                props = series._element.find(tag(C, "spPr"))
                invert = etree.Element(tag(C, "invertIfNegative"))
                props.addnext(invert)
            invert.set("val", "0")
        if series_number == 0:
            for index in highlight:
                point = series.points[index]
                if kind == "line":
                    _marker(point.marker, ctx.palette["accent"], 9)
                    point.format.fill.solid()
                    point.format.fill.fore_color.rgb = rgb(ctx.palette["accent"])
                    _line(point.format.line, ctx.palette["accent"], 0.9)
                else:
                    _fill(point.format, ctx.palette["accent"])

    if reference:
        series = main[-1]
        _line(series.format.line, ctx.palette["text_2"], 1.6, MSO_LINE_DASH_STYLE.DASH)
        if kind == "line":
            series.marker.style = XL_MARKER_STYLE.NONE
        else:
            _move_reference(series)

    chart.has_legend = bool(reference or n_data > 1)
    ink = ctx.ink("text_1", label_size)
    fonts = ctx.style.fonts["body"]
    font_xml(chart.font, fonts, label_size, ink, False)
    _chart_background(chart, ctx.background)
    if chart.has_legend:
        chart.legend.position = XL_LEGEND_POSITION.BOTTOM
        chart.legend.include_in_layout = False
        font_xml(chart.legend.font, fonts, label_size, ink, False)

    for axis in (chart.category_axis, chart.value_axis):
        font_xml(axis.tick_labels.font, fonts, label_size, ink, False)
        _line(axis.format.line, ctx.palette["hair"], 0.7)
    chart.value_axis.has_major_gridlines = True
    _line(chart.value_axis.major_gridlines.format.line, ctx.palette["hair"], 0.5)
    chart.category_axis.tick_label_position = XL_TICK_LABEL_POSITION.LOW

    if kind in ("column", "bar"):
        plot.has_data_labels = True
        labels = plot.data_labels
        labels.show_value = True
        labels.position = XL_LABEL_POSITION.OUTSIDE_END
        labels.number_format = "General"
        font_xml(labels.font, fonts, label_size, ink, False)
        plot.gap_width = 65
        if kind == "bar":
            # Reading order is top to bottom even though values extend to the right.
            chart.category_axis.reverse_order = True
            chart.value_axis.tick_label_position = XL_TICK_LABEL_POSITION.LOW
    ctx.elements["chart"] = frame
    return frame


def chart_texts(chart):
    label = chart["label"]
    unit = chart["unit"]
    if not label.endswith((f"（{unit}）", f"({unit})", f"（单位：{unit}）")):
        label = f"{label}（单位：{unit}）"
    return Text("chart.label", label, "chart_label", "text_2"), Text(
        "chart.note", chart.get("note", ""), "chart_label", "text_2"
    )
