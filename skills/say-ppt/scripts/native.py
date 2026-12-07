"""Write the browser's measured geometry as native PresentationML."""

import json
import math
import re
import time
from itertools import groupby
from types import SimpleNamespace
from urllib.parse import unquote, urlsplit
from urllib.request import url2pathname

from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.util import Emu, Pt

from _charts import normalize_axis_ids
from _deck import InputError
from _draw import Context, font_xml, rgb, text_category
from _layouts import _table_rule
from _motion import add_fade, add_timing, animation_plan
from _package import (A, HTML_LAYOUT_CHECKS, P, base_presentation, clear_properties, ensure_notes_master,
                      get_contract, layout_digest, new_slide, node, set_contract, tag)
from _style import FLOOR
from chart_html import draw_chart


EMU_PER_PX = 6350
ALIGN = {'left': PP_ALIGN.LEFT, 'center': PP_ALIGN.CENTER, 'right': PP_ALIGN.RIGHT,
         'justify': PP_ALIGN.JUSTIFY}
DASH = {'solid': 'solid', 'dashed': 'dash', 'dotted': 'sysDot'}
ANCHOR = {'top': MSO_ANCHOR.TOP, 'middle': MSO_ANCHOR.MIDDLE, 'bottom': MSO_ANCHOR.BOTTOM,
          'baseline': MSO_ANCHOR.TOP}
FILL_TAGS = {'noFill', 'solidFill', 'gradFill', 'blipFill', 'pattFill', 'grpFill'}
EAST_ASIAN = re.compile(r'([\u2e80-\u9fff\uf900-\ufaff\uff00-\uffef]+)')


def emu(px):
    return Emu(round(px * EMU_PER_PX))


def hex_color(values):
    return ''.join(f'{round(max(0, min(255, v))):02X}' for v in values)


def paint(parent, name, color, alpha):
    value = node(node(parent, A, name), A, 'srgbClr', val=color)
    if alpha < 1:
        node(value, A, 'alpha', val=round(alpha * 100000))
    return value


def css_parts(value):
    return re.split(r',\s*(?![^()]*\))', value)


def gradient_stop(piece, scale):
    match = re.fullmatch(r'(rgba?\([^)]*\)|#[0-9a-fA-F]{6}|transparent)(?:\s+(-?[.\d]+)(%|px))?', piece)
    if not match:
        raise InputError(f'渐变色标不支持 {piece}')
    source, offset, unit = match.groups()
    alpha = 1
    if source == 'transparent':
        color, alpha = '000000', 0
    elif source.startswith('#'):
        color = source[1:].upper()
    else:
        channel = list(map(float, re.findall(r'[.\d]+', source)))
        color = hex_color(channel[:3])
        alpha = channel[3] if len(channel) == 4 else 1
    position = None if offset is None else float(offset) / (100 if unit == '%' else scale)
    return color, alpha, position


def position_axis(value, available):
    if value.endswith('%'):
        return float(value[:-1]) / 100 * available
    if value.endswith('px'):
        return float(value[:-2])
    if value in {'center', 'left', 'top', 'right', 'bottom'}:
        return {'center': 0.5, 'left': 0, 'top': 0, 'right': 1, 'bottom': 1}[value] * available
    if value.startswith('calc('):
        tokens = re.fullmatch(r'calc\((-?[.\d]+)% ([+-]) ([.\d]+)px\)', value)
        if tokens:
            percent, sign, pixels = tokens.groups()
            return float(percent) / 100 * available + (-1 if sign == '-' else 1) * float(pixels)
    raise InputError(f'无法换算位置 {value}')


def gradient(parent, value, alpha, box):
    kind, specification = value.split('(', 1)
    segments = css_parts(specification[:-1])
    clause = '' if re.match(r'^(rgba?\(|#|transparent)', segments[0]) else segments.pop(0)
    w, h = box[2:]
    angle = 180.0
    if kind == 'linear-gradient':
        if clause.endswith('deg'):
            angle = float(clause[:-3])
        elif clause.startswith('to '):
            direction = clause.split()[1:]
            dx = (('right' in direction) - ('left' in direction)) * h
            dy = (('bottom' in direction) - ('top' in direction)) * w
            angle = math.degrees(math.atan2(dx, -dy))
        radians = math.radians(angle)
        scale = w * abs(math.sin(radians)) + h * abs(math.cos(radians))
    else:
        dims = (h, w) if 'circle' in clause else (w, h)
        scale = math.hypot(*dims) / 2

    stops = [gradient_stop(piece, max(1, scale)) for piece in segments]
    offsets = [v[2] for v in stops]
    offsets[0] = 0 if offsets[0] is None else offsets[0]
    offsets[-1] = 1 if offsets[-1] is None else offsets[-1]
    i = 0
    while i < len(offsets) - 1:
        j = next(j for j in range(i + 1, len(offsets)) if offsets[j] is not None)
        offsets[j] = max(offsets[i], offsets[j])
        for k in range(i + 1, j):
            offsets[k] = offsets[i] + (offsets[j] - offsets[i]) * (k - i) / (j - i)
        i = j
    fill = node(parent, A, 'gradFill', rotWithShape='1')
    gs = node(fill, A, 'gsLst')
    indices = range(len(stops)) if kind == 'linear-gradient' else reversed(range(len(stops)))
    for i in indices:
        color, opacity, _ = stops[i]
        pos = max(0, min(1, offsets[i]))
        point = node(gs, A, 'gs', pos=round((pos if kind == 'linear-gradient' else 1 - pos) * 100000))
        color_el = node(point, A, 'srgbClr', val=color)
        if alpha * opacity < 1:
            node(color_el, A, 'alpha', val=round(alpha * opacity * 100000))
    if kind == 'linear-gradient':
        node(fill, A, 'lin', ang=round(((angle - 90) % 360) * 60000), scaled='0')
    else:
        center = clause.partition(' at ')[2] or (clause[3:] if clause.startswith('at ') else '50% 50%')
        x, y = center.split()[:2]
        left = round(position_axis(x, w) / w * 100000)
        top = round(position_axis(y, h) / h * 100000)
        node(node(fill, A, 'path', path='circle'), A, 'fillToRect', l=left, t=top, r=100000-left, b=100000-top)


def outer_shadow(props, shadow, alpha):
    if not shadow:
        return
    x, y = shadow['x'], shadow['y']
    effects = node(props, A, 'effectLst')
    raw = node(effects, A, 'outerShdw', blurRad=emu(shadow['blur']), dist=emu(math.hypot(x, y)),
               dir=round((math.degrees(math.atan2(y, x)) % 360) * 60000), algn='ctr', rotWithShape='1')
    node(node(raw, A, 'srgbClr', val=shadow['color']), A, 'alpha', val=round(shadow['alpha'] * alpha * 100000))


def set_line(props, line, alpha):
    ln = props.find(tag(A, 'ln'))
    if ln is None:
        ln = node(props, A, 'ln')
    ln[:] = []
    ln.set('cap', 'flat')
    if line:
        ln.set('w', str(emu(line['width'])))
        paint(ln, 'solidFill', line['color'], line['alpha'] * alpha)
        node(ln, A, 'prstDash', val=DASH.get(line['dash'], 'solid'))
    else:
        node(ln, A, 'noFill')


def write_shape(slide, element):
    style = element['style']
    x, y, w, h = element['box']
    border = (style['line']['width'] / 2) if style['line'] else 0
    bbox = [x + border, y + border, w - 2 * border, h - 2 * border]
    radius = max(0, style['radius'] - border)
    kind = MSO_SHAPE.OVAL if style.get('ellipse') else MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE
    shape = slide.shapes.add_shape(kind, *map(emu, bbox))
    if kind == MSO_SHAPE.ROUNDED_RECTANGLE:
        shape.adjustments[0] = min(0.5, radius / min(bbox[2:]))
    props = shape._element.spPr
    for child in list(props):
        if child.tag.rsplit('}', 1)[-1] in FILL_TAGS:
            props.remove(child)
    alpha = style['alpha']
    if style.get('gradient'):
        gradient(props, style['gradient'], alpha, bbox)
    elif style['fill']:
        paint(props, 'solidFill', style['fill'], alpha * style['fill_alpha'])
    else:
        node(props, A, 'noFill')
    set_line(props, style['line'], alpha)
    outer_shadow(props, style['shadow'], alpha)
    style_ref = shape._element.find(tag(P, 'style'))
    if style_ref is not None:
        shape._element.remove(style_ref)
    return shape


def write_line(slide, element):
    x, y, w, h = element['box']
    if element['direction'] == 'horizontal':
        coords = [x, y + h / 2, x + w, y + h / 2]
    else:
        coords = [x + w / 2, y, x + w / 2, y + h]
    shape = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, *map(emu, coords))
    set_line(shape._element.spPr, element['style']['line'], element['style']['alpha'])
    return shape


def apply_run(font, run):
    font_xml(font, run, run['size_px'] / 2, run['color'], run['bold'])
    font.italic = run['italic']
    raw = font._element
    if run['spc_px']:
        raw.set('spc', str(round(run['spc_px'] * 50)))
    if run['cap']:
        raw.set('cap', 'all')
    if 'underline' in run['decoration']:
        raw.set('u', 'sng')
    if 'line-through' in run['decoration']:
        raw.set('strike', 'sngStrike')
    color = raw.find(f'{tag(A, "solidFill")}/{tag(A, "srgbClr")}')
    if run['stroke']:
        stroke = run['stroke']
        outline = node(raw, A, 'ln', w=emu(stroke['width'] * 2), cap='flat')
        raw.insert(0, outline)
        paint(outline, 'solidFill', stroke['color'], stroke['alpha'])
    if run['alpha'] < 1:
        node(color, A, 'alpha', val=round(run['alpha'] * 100000))


def set_marker(paragraph, marker, sample):
    props = paragraph._p.get_or_add_pPr()
    ending = props.find(tag(A, 'defRPr'))
    color = node(node(props, A, 'buClr'), A, 'srgbClr', val=marker['color'])
    bullet = (node(props, A, 'buChar', char=marker['char']) if 'char' in marker else
              node(props, A, 'buAutoNum', type={'decimal': 'arabicPeriod', 'lower-alpha': 'alphaLcPeriod',
                   'upper-alpha': 'alphaUcPeriod', 'lower-roman': 'romanLcPeriod', 'upper-roman': 'romanUcPeriod'}.get(marker['type'], 'arabicPeriod'),
                   startAt=marker['start']))
    if ending is not None:
        ending.addprevious(color.getparent())
        ending.addprevious(bullet)
    props.set('marL', '0')
    props.set('indent', str(-emu(sample['size_px'] * 0.75)))


def write_frame(frame, text, *, margins=True):
    frame.clear()
    frame.auto_size = MSO_AUTO_SIZE.NONE
    frame.word_wrap = not text['keep_lines']
    if margins:
        frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = 0
        frame.vertical_anchor = MSO_ANCHOR.TOP
    if text['vertical']:
        frame._txBody.bodyPr.set('vert', 'eaVert')
    paragraph = frame.paragraphs[0]
    paragraph.alignment = ALIGN.get(text['align'], PP_ALIGN.LEFT)
    paragraph.line_spacing = Pt(text['line_px'] / 2)
    paragraph.space_after = paragraph.space_before = Pt(0)
    first = max(text['lines'][0]['runs'], key=lambda run: run['size_px'])
    apply_run(paragraph.font, first)
    if text['marker']:
        set_marker(paragraph, text['marker'], first)
    lines = text['lines'] if text['keep_lines'] else [{'runs': text['runs']}]
    for i, line in enumerate(lines):
        if i:
            paragraph.add_line_break()
        for run in line['runs']:
            if run.get('break'):
                paragraph.add_line_break()
            else:
                for i, fragment in enumerate(EAST_ASIAN.split(run['text'])):
                    if not fragment:
                        continue
                    out = paragraph.add_run()
                    out.text = fragment
                    # Some importers select the Latin family even for explicitly marked CJK runs.
                    apply_run(out.font, {**run, 'latin': run['ea']} if i % 2 else run)


def main_face(run):
    return run['ea'] if EAST_ASIAN.search(run['text']) else run['latin']


def calibration_key(run):
    return f'{main_face(run)}|{700 if run["bold"] else 400}|{"italic" if run["italic"] else "normal"}'


def write_text(slide, element, calibration):
    text = element['text']
    x, y, w, h = element['box']
    sample = max(text['lines'][0]['runs'], key=lambda run: run['size_px'])
    rule = calibration.get('baseline', {}).get(calibration_key(sample), [])
    # Coefficients are in CSS px per font px / leading px, respectively.
    dy = sum(value * metric for value, metric in zip(rule, (sample['size_px'], text['line_px'])))
    if not text['vertical'] and not element['style']['rot']:
        y = text['lines'][0]['y'] + dy
    if not text['keep_lines'] and not text['vertical']:
        ratio = element.get('reserve_override', calibration.get('body_reserve', 0))
        extra = w * ratio
        if text['align'] == 'center':
            x -= extra / 2
        elif text['align'] == 'right':
            x -= extra
        w += extra
    shape = slide.shapes.add_textbox(*map(emu, (x, y, w, h)))
    write_frame(shape.text_frame, text)
    element['baseline_comp_px'] = round(dy, 3) if not text['vertical'] and not element['style']['rot'] else 0
    return shape


def write_table(slide, element):
    data = element['table']
    grid = data['cells']
    shape = slide.shapes.add_table(len(grid), len(grid[0]), *map(emu, data['grid_box']))
    table = shape.table
    table.first_row = table.last_row = table.first_col = table.last_col = False
    table.horz_banding = table.vert_banding = False
    for col, width in zip(table.columns, data['col_widths']):
        col.width = emu(width)
    for row, height in zip(table.rows, data['row_heights']):
        row.height = emu(height)
    for i, row in enumerate(grid):
        for j, source in enumerate(row):
            cell = table.cell(i, j)
            cell.margin_top, cell.margin_right, cell.margin_bottom, cell.margin_left = map(emu, source['padding'])
            cell.vertical_anchor = ANCHOR.get(source['vertical_align'], MSO_ANCHOR.TOP)
            if source['fill']['alpha']:
                cell.fill.solid()
                cell.fill.fore_color.rgb = rgb(source['fill']['color'])
                alpha = source['fill']['alpha'] * source['style']['alpha']
                if alpha < 1:
                    color = cell._tc.tcPr.find(f'{tag(A, "solidFill")}/{tag(A, "srgbClr")}')
                    node(color, A, 'alpha', val=round(alpha * 100000))
            else:
                cell.fill.background()
            for side, border in zip(('T', 'R', 'B', 'L'), source['border']):
                color = border['color'] if border['width'] else None
                _table_rule(cell, side, color, border['width'] / 2)
                if color:
                    ln = cell._tc.tcPr.find(tag(A, f'ln{side}'))
                    ln.set('cap', 'flat')
                    node(ln, A, 'prstDash', val=DASH.get(border['dash'], 'solid'))
                    alpha = border['alpha'] * source['style']['alpha']
                    if alpha < 1:
                        rgb_el = ln.find(f'{tag(A, "solidFill")}/{tag(A, "srgbClr")}')
                        node(rgb_el, A, 'alpha', val=round(alpha * 100000))
            for side in ('TlToBr', 'BlToTr'):
                _table_rule(cell, side)
            if 'text' in source:
                write_frame(cell.text_frame, source['text'], margins=False)
    return shape


def write_image(slide, element):
    data, style = element['image'], element['style']
    x, y, w, h = element['box']
    iw, ih = data['natural']
    src = urlsplit(data['src'])
    if src.scheme != 'file':
        raise InputError(f'图片需要本地文件路径 {data["src"]}')
    fit = data['fit']
    contain = min(w / iw, h / ih)
    scale = {'cover': max(w / iw, h / ih), 'contain': contain, 'none': 1, 'scale-down': min(1, contain)}.get(fit)
    dw, dh = (iw * scale, ih * scale) if scale is not None else (w, h)
    pos = re.findall(r'calc\([^)]*\)|[^\s]+', data['position'])
    if len(pos) == 4 and pos[0] in {'left', 'right'} and pos[2] in {'top', 'bottom'}:
        ix, iy = position_axis(pos[1], w - dw), position_axis(pos[3], h - dh)
        ix = w - dw - ix if pos[0] == 'right' else ix
        iy = h - dh - iy if pos[2] == 'bottom' else iy
    elif len(pos) == 2:
        ix, iy = position_axis(pos[0], w - dw), position_axis(pos[1], h - dh)
    else:
        raise InputError(f'无法换算 object-position {data["position"]}')
    lx, ty, rx, by = max(0, ix), max(0, iy), min(w, ix + dw), min(h, iy + dh)
    if lx >= rx or ty >= by:
        raise InputError('object-position 把图片完全移出可见框')
    file = url2pathname(unquote(src.path)) if src.netloc else url2pathname(src.path)
    shape = slide.shapes.add_picture(file, *map(emu, (x + lx, y + ty, rx - lx, by - ty)))
    shape.crop_left, shape.crop_right = (lx - ix) / dw, (dw + ix - rx) / dw
    shape.crop_top, shape.crop_bottom = (ty - iy) / dh, (dh + iy - by) / dh
    props = shape._element.spPr
    geom = props.find(tag(A, 'prstGeom'))
    if style.get('ellipse'):
        geom.set('prst', 'ellipse')
    elif style['radius']:
        geom.set('prst', 'roundRect')
        node(geom.find(tag(A, 'avLst')), A, 'gd', name='adj', fmla=f'val {round(100000 * min(0.5, style["radius"] / min(w, h)))}')
    blip = shape._element.find(f'{tag(P, "blipFill")}/{tag(A, "blip")}')
    if style['alpha'] < 1:
        node(blip, A, 'alphaModFix', amt=round(style['alpha'] * 100000))
    if data['grayscale']:
        node(blip, A, 'grayscl')
    set_line(props, style['line'], style['alpha'])
    outer_shadow(props, style['shadow'], style['alpha'])
    return shape


def set_identity(shape, element, name=None):
    owner = element['el'] or element['id']
    name = name or owner
    shape.name = name
    fields = {'el': owner, 'html_id': element['id'], 'layer': element['layer'], 'kind': element['kind']}
    if element['field'] is not None:
        fields['field'] = element['field']
    for key in ('part', 'ref', 'area', 'show'):
        if element.get(key):
            fields[key] = element[key]
    if element['fact']:
        fields['fact'] = ' '.join(element['fact'])
    if element['kind'] == 'text':
        fields['role'] = 'label' if element['role'] == 'caption' else text_category(element['role'])
    if element['kind'] == 'chart':
        fields['role'] = 'chart_label'
    if element['layer'] in {'bg', 'decor', 'frame'}:
        fields['decor'] = 'bleed'
    Context._mark_shape(shape, **fields)
    element['ppt'] = {'id': shape.shape_id, 'name': name,
                      'box': [round(v / EMU_PER_PX, 4) for v in (shape.left, shape.top, shape.width, shape.height)]}


def write_groups(slide, groups, shapes, click_targets):
    pinned = set()
    mapping = {}
    for element in groups:
        children = [shape for id_ in element['children'] for shape in shapes[id_]]
        members, owned, fragments = [], [], []
        for is_target, run in groupby(children, key=lambda shape: shape.shape_id in pinned):
            segment = list(run)
            if is_target:
                members.extend(segment)
                continue
            first = segment[0]._element
            parent = first.getparent()
            index = parent.index(first)
            group = slide.shapes.add_group_shape(segment)
            parent.insert(index, group._element)
            name = element['el'] if not owned else f'{element["el"]} ({len(owned) + 1})'
            set_identity(group, element, name)
            fragments.append(element['ppt'])
            owned.append(group)
            members.append(group)
        # Independently animated groups have to stay at slide level for PowerPoint.
        # Keep the neighboring objects in their original paint order.
        shapes[element['id']] = members
        if owned:
            element['ppt'] = fragments[0]
            if len(fragments) > 1:
                element['ppt_fragments'] = fragments
            mapping[element['el']] = owned
            if element['el'] in click_targets:
                pinned.update(group.shape_id for group in owned)
    return mapping


def write_deck(manifest, style, variant, deck, calibration, output, page_styles=None):
    presentation = base_presentation(style, variant)
    presentation.slide_width = emu(1920)
    presentation.slide_height = emu(1080)
    clear_properties(presentation, (deck.get('meta', {}).get('title') or 'HTML 页面'))
    core = presentation.part._element
    policy = style.limits.get('clicks_per_page', deck.get('click_limit'))
    attrs = {'pipeline': 'html', 'ea_fonts': json.dumps(style.ea_fonts, ensure_ascii=False)}
    if policy is not None:
        if type(policy) is not int or policy < 0:
            raise InputError('style.json 的 limits.clicks_per_page 应为非负整数')
        attrs['click_limit'] = str(policy)
    set_contract(core, P, **{**get_contract(core, P), **attrs})
    pages = manifest['pages']
    for page in pages:
        started = time.monotonic()
        page_style = (page_styles or {}).get(page['page'], style)
        slide = new_slide(presentation, '空白')
        slide._element.set('showMasterSp', '0')
        slide.background.fill.solid()
        slide.background.fill.fore_color.rgb = rgb('FFFFFF')
        data = deck['by_page'].get(page['page'], {})
        if data.get('hidden'):
            slide._element.set('show', '0')
        shapes, groups = {}, []
        background = next((e['style']['fill'] for e in page['elements'] if e['kind'] == 'shape' and
                           e['layer'] == 'bg' and e['box'] == [0, 0, 1920, 1080] and e['style']['fill']), 'FFFFFF')
        for element in page['elements']:
            kind = element['kind']
            if kind == 'group':
                groups.append(element)
                continue
            try:
                if kind == 'text':
                    shape = write_text(slide, element, calibration)
                elif kind == 'chart':
                    shape = draw_chart(slide, element, page_style, variant, background, page['layout_tokens'])
                    for notice in element.get('write_warnings', []):
                        page['problems'].append({'page': page['page'], 'el': element['el'], 'id': element['id'],
                                                 'severity': 'warning', **notice})
                else:
                    shape = {'shape': write_shape, 'line': write_line, 'table': write_table, 'image': write_image}[kind](slide, element)
                rotation = element['style']['rot']
                if rotation and kind in {'shape', 'text', 'image', 'line'}:
                    shape.rotation = rotation % 360
                elif rotation:
                    raise InputError(f'原生 {kind} 框不能旋转')
                set_identity(shape, element)
                shapes[element['id']] = [shape]
            except (InputError, ValueError, OSError) as exc:
                raise InputError(f'{page["page"]} {element["el"] or element["id"]} {kind} {exc}') from exc
        intended = data.get('clicks', [])
        targets = {target for step in intended for target in step} if variant == 'stage' else set()
        mapping = write_groups(slide, groups, shapes, targets)
        page['shape_mapping'] = {
            name: {'group_id': owned[0].shape_id, 'group_ids': [group.shape_id for group in owned],
                   'children': [member.shape_id for group in owned for member in group.shapes]}
            for name, owned in mapping.items()
        }
        steps = [filtered for step in intended if (filtered := [name for name in step if name in mapping])]
        if variant == 'stage' and steps != intended:
            page['problems'].append({'page': page['page'], 'el': None, 'severity': 'error', 'check': 'content-missing',
                                     'value': [target for step in intended for target in step if target not in mapping],
                                     'detail': '这些点击目标在这一版本没有可用的原生形状'})
        if variant == 'stage' and policy is not None and len(intended) > policy:
            page['problems'].append({'page': page['page'], 'el': None, 'severity': 'error', 'check': 'click-limit',
                                     'value': {'actual': len(intended), 'limit': policy}})
        if variant == 'stage':
            add_fade(slide)
        if steps and variant == 'stage':
            ctx = SimpleNamespace(style=page_style, variant=variant, palette=page_style.colors, slide=slide,
                                  allow_emphasis=True, background=background)
            try:
                add_timing(slide, animation_plan(ctx, {**data, 'clicks': steps}, mapping))
            except InputError as exc:
                raise InputError(f'{page["page"]} clicks {exc}') from exc
        slide.notes_slide.notes_text_frame.text = data.get('notes', '')
        layout = {}
        if 'safe_box' in page:
            issues = [{key: entry[key] for key in ('check', 'el', 'value', 'detail')} for entry in page['problems']
                      if entry['check'] in HTML_LAYOUT_CHECKS and entry['severity'] == 'error']
            layout = {'layout_digest': layout_digest(slide, presentation),
                      'layout_issues': json.dumps(issues, ensure_ascii=False, separators=(',', ':'))}
        set_contract(slide._element, P, clicks=str(len(steps) if variant == 'stage' else 0), stage_clicks=str(len(intended)),
                     source=data.get('source', ''), page=page['page'],
                     fact=' '.join(sorted({fact for element in page['elements'] for fact in element['fact']})),
                     **{f'floor_{role}': str(page_style.floor(role, variant)) for role in FLOOR}, **layout)
        page['write_ms'] = round((time.monotonic() - started)*1000, 1)
    ensure_notes_master(presentation)
    normalize_axis_ids(presentation)
    presentation.save(output)
