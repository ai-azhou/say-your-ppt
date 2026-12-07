"""Native chart styling from v0.3 role tokens."""

import math
import re
import unicodedata

from pptx.chart.data import CategoryChartData
from pptx.chart.datalabel import DataLabels
from pptx.enum.chart import (XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION, XL_MARKER_STYLE,
                             XL_TICK_LABEL_POSITION, XL_TICK_MARK)
from pptx.enum.dml import MSO_LINE_DASH_STYLE
from pptx.util import Emu, Pt

from _charts import _chart_background, _fill, _line, _marker, _move_reference
from _deck import InputError
from _draw import font_xml
from _package import A, C, node, tag
from deck_html import field_at


TYPES = {'column': (XL_CHART_TYPE.COLUMN_CLUSTERED, 'bar'), 'bar': (XL_CHART_TYPE.BAR_CLUSTERED, 'barh'),
         'line': (XL_CHART_TYPE.LINE_MARKERS, 'line')}
POS = {'柱顶': 'OUTSIDE_END', '柱顶外': 'OUTSIDE_END', '条末': 'OUTSIDE_END', '条尾外': 'OUTSIDE_END',
       'outside_end': 'OUTSIDE_END', '柱内顶': 'INSIDE_END',
       'inside_end': 'INSIDE_END', '居中': 'CENTER', 'center': 'CENTER', '底部': 'INSIDE_BASE',
       '点的上方': 'ABOVE', '上方': 'ABOVE', 'above': 'ABOVE', '下方': 'BELOW', 'below': 'BELOW',
       '左侧': 'LEFT', 'left': 'LEFT', '右侧': 'RIGHT', 'right': 'RIGHT'}
LEGEND = {'底部': 'BOTTOM', '下方': 'BOTTOM', 'bottom': 'BOTTOM', '顶部': 'TOP', '上方': 'TOP', 'top': 'TOP',
          '左侧': 'LEFT', 'left': 'LEFT', '右侧': 'RIGHT', 'right': 'RIGHT'}
PATH = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)*$')
NUMBER = re.compile(r'^(.*?)([+\-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)([^\d]*)$')


def parse_chart_number(value):
    if type(value) in {int, float} and math.isfinite(value):
        return value, '', '', 0, False
    if isinstance(value, str):
        raw = unicodedata.normalize('NFKC', value).strip().replace('−', '-')
        if match := NUMBER.fullmatch(raw):
            prefix, literal, suffix = match.groups()
            if not any(char.isdigit() for char in prefix) and not prefix.endswith(('+', '-', '.')):
                integer, dot, decimals = literal.replace(',', '').partition('.')
                numeric = float(integer+dot+decimals) if dot else int(integer)
                if math.isfinite(numeric):
                    return numeric, prefix, suffix, len(decimals), ',' in literal
    raise InputError(f'图表数值应为有限数字或带单位的单个数值，读到 {value!r}')


def format_chart_number(values, unit=''):
    parts = [parse_chart_number(v) for v in values if v is not None]
    if not parts:
        return 'General'
    affixes = {(before, after) for _, before, after, _, _ in parts}
    if len(affixes) > 1:
        raise InputError('同一数据系列的数字应使用相同的单位和前缀')
    before, after = next(iter(affixes))
    if not (before or after or unit or any(p[4] for p in parts)):
        return 'General'
    digits = max((p[3] or (len(str(p[0]).partition('.')[2]) if isinstance(p[0], float) else 0) for p in parts))
    form = ('#,##0' if any(p[4] for p in parts) else '0') + ('.' + '#' * digits if digits else '')

    def quote(text):
        return '"' + text.replace('"', r'\"') + '"' if text else ''

    return quote(before) + form + quote(after or unit)


def bind_chart(element, blocks, variant):
    """Resolve a chart's input paths from its owning visible deck block."""
    raw = element['chart']
    if not isinstance(raw, dict):
        raise InputError('图表 JSON 应为对象')
    if raw.get('unit') is not None and not isinstance(raw['unit'], str):
        raise InputError('图表 unit 应为文字')
    if 'bind' not in raw:
        return
    name = element.get('chart_el')
    if not name:
        raise InputError('按路径取数的原生图表盒子应明确写 data-el')
    block = blocks.get(name.partition('.')[0])
    if not block or block.get('show', variant) != variant:
        raise InputError(f'图表 {name} 需要同版本 deck 中可见的所属块')
    bindings = {}

    def read(path):
        if not isinstance(path, str) or not PATH.fullmatch(path):
            raise InputError(f'图表字段应为块内路径，读到 {path!r}')
        value = field_at(block, path)
        if value is None:
            raise InputError(f'图表字段 {path} 在所属块中不存在或没有值')
        bindings[path] = value
        return value

    def label(path):
        value = read(path)
        if not isinstance(value, str) or not value.strip():
            raise InputError(f'图表文字字段 {path} 应为非空字符串')
        return value

    if set(raw) - {'kind', 'variant', 'bind', 'highlight'}:
        raise InputError('按路径取数时，请在 bind 里给出数据路径，外层只留 kind、variant、highlight')
    bind = raw['bind']
    if not isinstance(bind, dict) or set(bind) != {'categories', 'series'}:
        raise InputError('bind 需要 categories 和 series')
    categories, series = bind['categories'], bind['series']
    if not isinstance(categories, list) or not categories or not isinstance(series, list) or not series:
        raise InputError('bind.categories 和 bind.series 应为非空数组')
    resolved = []
    for item in series:
        if (not isinstance(item, dict) or set(item) != {'name', 'values'} or not isinstance(item['values'], list)
                or len(item['values']) != len(categories)):
            raise InputError('bind.series 每项需要 name 路径和与类目数量相同的 values 路径')
        values = [read(path) for path in item['values']]
        resolved.append({'name': label(item['name']), 'values': [parse_chart_number(value)[0] for value in values],
                         'number_format': format_chart_number(values)})
    element['chart_bindings'] = bindings
    element['chart'] = {**raw, 'categories': [label(path) for path in categories], 'series': resolved}


def chart_profile(config, variant):
    if not isinstance(config, dict):
        raise InputError('风格包图表种类的配置应为对象')
    variants = config.get('variants', {})
    if not isinstance(variants, dict):
        raise InputError('风格包图表 variants 应为对象')
    if variant is not None and (not isinstance(variant, str) or not variant.strip()):
        raise InputError('图表 variant 应为非空文字')
    override = variants.get(variant, {})
    if not isinstance(override, dict):
        raise InputError(f'风格包图表 variant {variant} 应为对象')
    merged = {key: value for key, value in config.items() if key != 'variants'}
    for key, value in override.items():
        original = merged.get(key)
        merged[key] = {**original, **value} if isinstance(original, dict) and isinstance(value, dict) else value
    return merged, variant if variant in variants else None


def chart_settings(style, payload):
    kind = payload.get('kind')
    if kind not in TYPES:
        raise InputError(f'未知原生图表类型 {kind}')
    role = TYPES[kind][1]
    profile = 'combo' if payload.get('reference') and kind != 'line' and 'combo' in style.chart else role
    config, variant = chart_profile(style.chart.get(profile) or {}, payload.get('variant'))
    return profile, config, variant


def shows_chart_unit(element, style):
    payload = element['chart']
    unit = payload.get('unit')
    if not unit or element.get('chart_unit_outside'):
        return False
    _, config, _ = chart_settings(style, payload)
    labels = config.get('value_labels', {})
    if not isinstance(labels, dict):
        raise InputError('风格包图表 value_labels 应为对象')
    return bool(labels.get('show', True))


def reference_axis(values, from_zero):
    low, high = min(values), max(values)
    span = high - low or max(1, abs(high) * .2)
    floor = 0 if from_zero and low >= 0 else low - .1 * span
    ceiling = 0 if from_zero and high < 0 else high + .1 * span
    target = (ceiling - floor) / 5
    magnitude = 10 ** math.floor(math.log10(target))
    step = next(n * magnitude for n in (1, 2, 2.5, 5, 10) if n * magnitude >= target)
    return math.floor(floor / step) * step, math.ceil(ceiling / step) * step, step


def chart_data(data):
    try:
        kind, cats, series = data['kind'], data['categories'], data['series']
        if kind not in TYPES or not cats or not all(isinstance(v, str) for v in cats) or not series:
            raise InputError('图表需要支持的种类、类目和数据系列')
        for item in series:
            if (not isinstance(item['name'], str) or len(item['values']) != len(cats) or
                    any(v is not None and (type(v) not in (int, float) or not math.isfinite(v)) for v in item['values'])):
                raise InputError('系列名称应为文字，数值个数应与类目一致')
        if any(type(i) is not int or not 0 <= i < len(cats) for i in data.get('highlight', [])):
            raise InputError('highlight 索引超出类目范围')
        reference = data.get('reference')
        if reference:
            if not isinstance(reference['label'], str) or not reference['label'].strip():
                raise InputError('参考线需要名称和数值')
            reference = {**reference, 'value': parse_chart_number(reference['value'])[0]}
    except (KeyError, TypeError) as exc:
        raise InputError(f'原生图表数据无效 {exc}') from exc
    return kind, cats, series, reference


def draw_chart(slide, e, style, variant, background, tokens):
    kind, categories, series, reference = chart_data(e['chart'])
    chart_type, _ = TYPES[kind]
    profile, config, variant_name = chart_settings(style, e['chart'])
    palette = style.colors

    def color(name):
        if name not in palette or not isinstance(palette[name], str):
            raise InputError(f'风格包图表引用了不存在的颜色角色 {name}')
        return palette[name]

    def number(value, label, low, high):
        if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
            raise InputError(f'风格包图表 {label} 应在 {low} 至 {high} 之间')
        return value

    def section(name):
        value = config.get(name, {})
        if not isinstance(value, dict):
            raise InputError(f'风格包图表 {name} 应为对象')
        return value

    label_roles = ('label', 'footnote', 'body')
    label_font = next((role for role in label_roles if role in style.fonts), None)
    label_size = next((role for role in label_roles if role in style.sizes), None)

    def text(font, spec, *, default='label'):
        family = spec.get('font', default if default in style.fonts else label_font)
        size_role = spec.get('size_role', label_size)
        if (not isinstance(family, str) or family not in style.fonts
                or not isinstance(size_role, str) or size_role not in style.sizes):
            raise InputError(f'风格包图表引用了不存在的字体或字号角色 {family}/{size_role}')
        declared = number(spec.get('pt', style.sizes[size_role]), 'labels.pt', 1, 400)
        font_size = max(style.floor('chart_label', variant), declared)
        faces = style.fonts[family]
        font_xml(font, faces, font_size, color(spec.get('color', 'text_1')),
                 bool(spec.get('bold', faces.get('weight') in {'bold', '700', 700})))
        if spec.get('case') in {'全大写', 'uppercase', 'all'}:
            font._element.set('cap', 'all')

    native_data = CategoryChartData()
    uppercase = section('category_labels').get('case') in {'全大写', 'uppercase', 'all'}
    native_data.categories = [label.upper() for label in categories] if uppercase else categories
    for item in series:
        native_data.add_series(item['name'], item['values'])
    if reference:
        native_data.add_series(reference['label'], [reference['value']] * len(categories))
    frame = slide.shapes.add_chart(chart_type, *(Emu(round(v*6350)) for v in e['box']), native_data)
    chart = frame.chart
    chart.has_title = False
    plot = chart.plots[0]
    if kind != 'line':
        requested = number(config.get('gap_width_pct', 90), 'gap_width_pct', 0, 100000)
        plot.gap_width = min(500, round(requested))
        if requested > 500:
            e.setdefault('write_warnings', []).append({'check': 'chart-gap', 'value': {'requested_pct': requested, 'actual_pct': 500},
                                                       'detail': '原生柱宽下限约为类目宽度的 1/6，已采用最窄柱。'})
    roles = config.get('series_colors', ['accent', 'hair'])
    if not isinstance(roles, list) or not roles:
        raise InputError('风格包图表 series_colors 应为颜色角色数组')
    point_colors = config.get('point_colors', [])
    if not isinstance(point_colors, list):
        raise InputError('风格包图表 point_colors 应为颜色角色数组')
    for name in [*roles, *point_colors]:
        if not isinstance(name, str):
            raise InputError('图表颜色角色应为文字')
        color(name)
    markers = section('markers')
    marker_size = round(number(markers.get('size_px', 12), 'markers.size_px', 4, 144) / 2)
    line_width = number(config.get('line_pt', 1.5), 'line_pt', 0, 30)
    main = list(plot.series)
    highlight = config.get('highlight', {'color': 'accent', 'others': 'hair'} if not config and kind != 'line' else 'accent')
    if isinstance(highlight, dict):
        hero, supporting = highlight.get('color', 'accent'), highlight.get('others')
    else:
        description = str(highlight)
        names = [name for name in re.findall(r'[a-z_][a-z_0-9]*', description) if name in palette and name != 'data']
        hero = 'accent' if 'accent' in names else (names + ['accent'])[0]
        others = re.search(r'其余\s+([a-z_][a-z_0-9]*)', description)
        supporting = others[1] if others and others[1] in palette else None
        series_role = re.search(r'data\s*第\s*(\d+)', description)
        if series_role:
            supporting = f'data_{series_role[1]}'
    selected = e['chart'].get('highlight', [])
    for i, current in enumerate(main[:len(series)]):
        ink = color(supporting if supporting and i == 0 and selected else roles[i % len(roles)])
        if kind == 'line':
            _line(current.format.line, ink, line_width)
            if markers.get('show', True):
                _marker(current.marker, ink, marker_size)
            else:
                current.marker.style = XL_MARKER_STYLE.NONE
        else:
            _fill(current.format, ink)
            inverted = current._element.find(tag(C, 'invertIfNegative'))
            if inverted is None:
                inverted = node(current._element, C, 'invertIfNegative', val='0')
                current._element.find(tag(C, 'spPr')).addnext(inverted)
            inverted.set('val', '0')
        if i == 0:
            points = range(len(categories)) if point_colors else selected
            for index in points:
                point = current.points[index]
                ink = color(hero if index in selected else point_colors[index % len(point_colors)])
                if kind == 'line':
                    if markers.get('show', True):
                        _marker(point.marker, ink, marker_size)
                else:
                    _fill(point.format, ink)
    if reference:
        current = main[-1]
        ref_style = config.get('reference', {})
        if isinstance(ref_style, str):
            prose = ref_style
            match = re.search(r'(\d+(?:\.\d+)?)\s*磅', prose)
            roles_in_prose = [name for name in re.findall(r'[a-z_][a-z_0-9]*', prose) if name in palette]
            ref_style = {'color': (roles_in_prose + ['text_2'])[0],
                         'pt': float(match[1]) if match else line_width,
                         'label': {'show': '签' not in prose}}
        if not isinstance(ref_style, dict):
            raise InputError('风格包图表 reference 应为对象')
        dash = {'虚线': MSO_LINE_DASH_STYLE.DASH, 'dash': MSO_LINE_DASH_STYLE.DASH,
                '点线': MSO_LINE_DASH_STYLE.ROUND_DOT, 'dot': MSO_LINE_DASH_STYLE.ROUND_DOT}
        _line(current.format.line, color(ref_style.get('color', 'text_2')),
              number(ref_style.get('pt', line_width), 'reference.pt', 0, 30),
              dash.get(ref_style.get('dash', '虚线')))
        if kind == 'line':
            current.marker.style = XL_MARKER_STYLE.NONE
        else:
            _move_reference(current)
        ref_labels = DataLabels(current._element.get_or_add_dLbls())
        ref_labels.show_series_name = False
        ref_labels.show_value = False
        ref_labels.show_category_name = False
        ref_spec = ref_style.get('label', {})
        if isinstance(ref_spec, str):
            ref_spec = {'position': '下方' if '下' in ref_spec else '左侧',
                        'color': 'text_3' if 'text_3' in ref_spec else 'text_2'}
        if not isinstance(ref_spec, dict):
            raise InputError('风格包图表 reference.label 应为对象')
        if ref_spec.get('show', True):
            index = len(categories)-1
            last = current.points[index].data_label
            last.text_frame.text = reference['label']
            position = ref_spec.get('position', '下方')
            if position not in POS:
                raise InputError(f'未知参照线标签位置 {position}')
            last.position = XL_LABEL_POSITION[POS[position]]
            text(last.text_frame.paragraphs[0].font, ref_spec)

    val = section('value_labels')
    plot.has_data_labels = bool(val.get('show', True))
    unit = '' if e.get('chart_unit_outside') else e['chart'].get('unit') or ''
    if plot.has_data_labels:
        labels = plot.data_labels
        labels.show_value = True
        number_format = val.get('number_format')
        if number_format is not None and not isinstance(number_format, str):
            raise InputError('风格包图表 value_labels.number_format 应为文字')
        if number_format is None:
            number_format = format_chart_number([v for row in series for v in row['values']], unit)
        if number_format.startswith('单位是 %'):
            number_format = format_chart_number([v for row in series for v in row['values']], unit)
        elif unit and unit not in number_format:
            if number_format == 'General':
                number_format = format_chart_number([v for row in series for v in row['values']], unit)
            else:
                suffix = '"' + unit.replace('"', r'\"') + '"'
                sections = re.split(r';(?=(?:[^"]*"[^"]*")*[^"]*$)', number_format)
                number_format = ';'.join(section + suffix if section and section != '@' else section for section in sections)
        labels.number_format = number_format
        position = val.get('position', '点的上方' if kind == 'line' else '柱顶')
        if position not in POS:
            raise InputError(f'未知图表数值标签位置 {position}')
        labels.position = XL_LABEL_POSITION[POS[position]]
        text(labels.font, val, default='number')
        for i, row in enumerate(series):
            if row.get('number_format', 'General') != 'General' and 'number_format' not in val:
                local_labels = DataLabels(main[i]._element.get_or_add_dLbls())
                local_labels.show_value = True
                local_labels.position = labels.position
                local_labels.number_format = row['number_format']
                text(local_labels.font, val, default='number')
    text(chart.font, {})
    _chart_background(chart, background)

    cat, value = chart.category_axis, chart.value_axis
    val_axis = section('value_axis')
    values = [v for series_ in series for v in series_['values'] if v is not None]
    if reference:
        minimum, maximum, step = reference_axis([*values, reference['value']], val_axis.get('from_zero', kind != 'line'))
        value.minimum_scale, value.maximum_scale, value.major_unit = minimum, maximum, step
    elif val_axis.get('from_zero') and values:
        if min(values) >= 0:
            value.minimum_scale = 0
        elif max(values) <= 0:
            value.maximum_scale = 0
    if isinstance(val_axis.get('min'), (int, float)):
        value.minimum_scale = val_axis['min']
    maximum = val_axis.get('max')
    if isinstance(maximum, (int, float)):
        value.maximum_scale = maximum
    elif match := re.match(r'最高值\s*×\s*([0-9.]+)', str(maximum)):
        peak = max(values, default=0)
        if peak > 0:
            value.maximum_scale = peak * float(match[1])
    if 'major_unit' in val_axis:
        value.major_unit = number(val_axis['major_unit'], 'value_axis.major_unit', .000001, 1e15)
    cat_label = section('category_labels')
    if cat_label.get('show', True):
        text(cat.tick_labels.font, cat_label)
        cat.tick_label_position = XL_TICK_LABEL_POSITION.LOW
    else:
        cat.tick_label_position = XL_TICK_LABEL_POSITION.NONE
    if val_axis.get('show', False):
        tick_labels = val_axis.get('tick_labels', {})
        if not isinstance(tick_labels, dict):
            raise InputError('风格包图表 value_axis.tick_labels 应为对象')
        text(value.tick_labels.font, {**val_axis, **tick_labels})
        value.tick_label_position = XL_TICK_LABEL_POSITION.NEXT_TO_AXIS
    else:
        value.tick_label_position = XL_TICK_LABEL_POSITION.NONE
    cat.major_tick_mark = cat.minor_tick_mark = value.major_tick_mark = value.minor_tick_mark = XL_TICK_MARK.NONE
    if kind == 'bar':
        cat.reverse_order = True
    axis_line = section('axis_line')
    for axis in (cat, value):
        if axis_line.get('show', True) and (axis is not value or val_axis.get('line', True)):
            _line(axis.format.line, color(axis_line.get('color', 'hair')), number(axis_line.get('pt', 0.6), 'axis_line.pt', 0, 30))
        else:
            axis.format.line.fill.background()
    grid = section('gridlines')
    value.has_major_gridlines = bool(grid.get('show', True))
    if value.has_major_gridlines:
        _line(value.major_gridlines.format.line, color(grid.get('color', 'hair')), number(grid.get('pt', 0.5), 'gridlines.pt', 0, 30))

    legend = section('legend')
    chart.has_legend = bool(legend.get('show', False))
    if chart.has_legend:
        position = legend.get('position', 'bottom')
        if position not in LEGEND:
            raise InputError(f'未知图例位置 {position}')
        chart.legend.position = XL_LEGEND_POSITION[LEGEND[position]]
        chart.legend.include_in_layout = bool(legend.get('inside', False))
        text(chart.legend.font, legend)
    e['chart_render'] = {'profile': profile if config else 'default', 'variant': variant_name,
                         'series_roles': roles, 'point_colors': point_colors,
                         'value_labels': plot.has_data_labels, 'legend': chart.has_legend,
                         'value_axis_numbers': value.tick_label_position != XL_TICK_LABEL_POSITION.NONE}
    return frame
