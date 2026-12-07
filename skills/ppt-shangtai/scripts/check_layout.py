"""Pre-export checks and measurements made from layout.json and captured paint."""

from itertools import combinations
import math

from PIL import Image

from _deck import InputError
from _style import HAN_TEXT, contrast
from chart_html import bind_chart, shows_chart_unit
from layout_contract import (CHECKS, NUMBERS, area, available_width, balance, layout_colors, overlap, paint_boxes,
                             press_box, root_name, rotated_box, text_content)


CANVAS = [0, 0, 1920, 1080]
EPS = 1.05  # Browser border collapse and raster sampling round to whole pixels.
BOUND_EPS = 0.05  # CSS layout coordinates have subpixel quantization.


def exceeds(a, bounds):
    return [round(max(0, bounds[0] - a[0]), 3), round(max(0, bounds[1] - a[1]), 3),
            round(max(0, a[0]+a[2]-bounds[0]-bounds[2]), 3), round(max(0, a[1]+a[3]-bounds[1]-bounds[3]), 3)]


def hit(a, b):
    return min(overlap(a, b)[2:]) > EPS


def boundary_box(element):
    if element['kind'] != 'text' or element['role'] not in NUMBERS:
        return element['visual_box']
    ink = element['ink_box']
    if element.get('rot_chain'):
        return rotated_box(ink, element['rot_chain'])
    if not (rotation := element['style']['rot']):
        return ink
    x, y, w, h = element['box']
    cx, cy = x + w/2, y + h/2
    angle = math.radians(rotation)
    cosine, sine = math.cos(angle), math.sin(angle)
    ix, iy, iw, ih = ink
    points = [(cx+(left-cx)*cosine-(top-cy)*sine, cy+(left-cx)*sine+(top-cy)*cosine)
              for left in (ix, ix+iw) for top in (iy, iy+ih)]
    xs, ys = zip(*points)
    return [min(xs), min(ys), max(xs)-min(xs), max(ys)-min(ys)]


def all_text(elements):
    for element in elements:
        if element['kind'] == 'text':
            yield element
        if element['kind'] == 'table':
            for cell in (c for row in element.get('table', {}).get('cells', []) for c in row):
                if cell is not None and 'text' in cell:
                    yield cell


def merged(intervals):
    result = []
    for start, end in sorted(intervals):
        if not result or start > result[-1][1]:
            result.append([start, end])
        else:
            result[-1][1] = max(result[-1][1], end)
    return result


def coverage(box, elements):
    clipped = [o for e in elements if e['layer'] == 'content' and e['kind'] != 'group'
               if (o := overlap(box, rotated_box(e['ink_box'], e.get('rot_chain')) if 'ink_box' in e
                                   else e['visual_box']))[2] > 0 and o[3] > 0]
    limits = sorted({b[0] + i * b[2] for b in clipped for i in (0, 1)})
    area = 0
    for left, right in zip(limits, limits[1:]):
        ys = merged((b[1], b[1] + b[3]) for b in clipped if b[0] < right and left < b[0] + b[2])
        area += (right - left) * sum(end - start for start, end in ys)
    return round(area, 3), clipped


def band_stats(content_box, elements):
    x, y, w, h = content_box
    halves = [[x, y, w/2, h], [x+w/2, y, w/2, h], [x, y, w, h/2], [x, y+h/2, w, h/2]]
    stats = {}
    for i, (name, box) in enumerate(zip(('left', 'right', 'top', 'bottom'), halves)):
        area, clipped = coverage(box, elements)
        axis = i // 2
        spans = merged((b[axis], b[axis] + b[axis+2]) for b in clipped)
        endpoints = [[box[axis], box[axis]], *spans, [box[axis]+box[axis+2]] * 2]
        blank = max(b[0]-a[1] for a, b in zip(endpoints, endpoints[1:]))
        stats[name] = {'box': box, 'covered_px2': area, 'coverage': round(area / (box[2]*box[3]), 6),
                       'largest_empty_band_px': round(blank, 3)}
    return stats


def hex_color(channels):
    return ''.join(f'{round(max(0, min(255, value))):02X}' for value in channels)


def colors_at(run, image):
    if 'ink' not in run:
        return None
    x, y, w, h = run['ink']
    fg = run['color']
    alpha = run['alpha']
    if not alpha and run['stroke']:
        fg, alpha = run['stroke']['color'], run['stroke']['alpha']
    rgb = [int(fg[i:i+2], 16) for i in (0, 2, 4)]
    values = []
    for dx in (0.04, 0.25, 0.5, 0.75, 0.96):
        for dy in (0.2, 0.5, 0.8):
            xx, yy = math.floor(x + w*dx), math.floor(y + h*dy)
            if not (0 <= xx < image.width and 0 <= yy < image.height):
                continue
            bg = image.getpixel((xx, yy))
            seen = hex_color(a*alpha + b*(1-alpha) for a, b in zip(rgb, bg))
            background = hex_color(bg)
            values.append((contrast(seen, background), background, seen, [xx, yy]))
    return min(values, default=None)


def examine(page, style, underlay, data=None, meta=None, *, ea_fonts=None):
    variant = page['variant']
    reports = page['problems']
    elements = [e for e in page['elements'] if e['kind'] != 'group']
    texts = list(all_text(elements))
    allowed_ea = style.ea_fonts if ea_fonts is None else ea_fonts
    declared_ea = {name.casefold() for name in allowed_ea}
    m_left, m_top, m_right, m_bottom = [m if m is not None else default * 144
                                       for m, default in zip(page['layout_tokens']['margins_px'], style.margins)]
    safe = [m_left, m_top, 1920-m_left-m_right, 1080-m_top-m_bottom]
    with Image.open(underlay) as src:
        image = src.convert('RGB')
    page['skipped_checks'] = {}
    if data is not None and 'key' in data:
        page['key'] = data['key']

    def add(check, element, value, bad=False, detail=None, *, warn=False):
        element = element or {}
        reports.append({'page': page['page'], 'el': element.get('el') or element.get('id'), 'id': element.get('id'),
                        'check': check, 'severity': 'warning' if warn and bad else 'error' if bad else 'ok',
                        'value': value, 'detail': detail})

    body = page.get('content_box')
    title = page.get('title_box')
    footer = page.get('footer_box')
    if body and title and hit(body, title):
        add('bounds', {'el': 'body'}, {'overlap_px': overlap(body, title)}, True, '标题区与内容区重叠')
    if body and footer:
        gap = footer[1] - (body[1] + body[3])
        tokens = page['layout_tokens']
        required = tokens.get('footer_gap_px', tokens.get('gutter_px', 0))
        add('bounds', {'el': 'footer'}, {'gap_px': gap, 'minimum_px': required}, gap+BOUND_EPS < required,
            '内容区底边与页脚区应留足指定间距')

    for e in elements:
        box = boundary_box(e)
        if e['layer'] == 'decor':
            add('bounds', e, {'overflow_px': exceeds(box, CANVAS)}, detail='decor 可出血')
        else:
            limit = safe if e['layer'] == 'content' else CANVAS
            overflow = exceeds(box, limit)
            add('bounds', e, {'box': box, 'limit': limit, 'overflow_px': overflow}, max(overflow) > BOUND_EPS)

    for e in texts:
        text = e['text']
        if e['layer'] == 'decor':
            # Intentional clipping at the slide edge alone is allowed for decoration.
            clip_limit = [c for c in e['clipping'] if not c['root']]
        else:
            clip_limit = e['clipping']
        fit_delta = exceeds(e['flow_box'], e['fit_box'])
        removed = []
        for clip in clip_limit:
            d = exceeds(rotated_box(e['ink_box'], e.get('rot_chain'), clip.get('depth', -1)), clip['box'])
            if (clip['x'] and max(d[0::2]) > EPS) or (clip['y'] and max(d[1::2]) > EPS):
                removed.append(d)
        add('text-fit', e, {'flow_box': e['flow_box'], 'fit_box': e['fit_box'], 'overflow_px': fit_delta, 'clipped': removed},
            bool(removed) or max(fit_delta) > EPS, 'overflow:hidden/clip' if removed else None)
        ea = {run['ea'] for run in text['runs'] if not run.get('break') and HAN_TEXT.search(run['text'])}
        if ea:
            add('east-asian-font', e, {'actual': sorted(ea), 'declared': allowed_ea},
                any(name.casefold() not in declared_ea for name in ea), '中文字体写成了西文字体')
        if e['layer'] == 'decor':
            continue
        role = e['role']
        category = role if role in {'title', 'label', 'footnote'} else 'label' if role == 'caption' else 'body'
        limit = style.floor(category, variant) if role not in NUMBERS else 0
        if category == 'label':
            limit = max(limit, page['layout_tokens']['label_min_px'] / 2)
        path = (e.get('ref') or e.get('field') or '').split('.')[-1]
        if role == 'caption' and path not in {'note', 'caption'}:
            add('font-floor', e, {'role': role, 'field': e['field']}, True, 'caption 只给 note 和图注用')
        if e['el'] == 'source' and (e['layer'] != 'frame' or e.get('area') != 'footer'):
            add('bounds', e, {'layer': e['layer'], 'area': e.get('area')}, True, '出处应在 frame 层的页脚区')
        runs = [run for line in text['lines'] for run in line['runs']]
        minimum = min(r['size_px']/2 for r in runs)
        add('font-floor', e, {'actual_min_pt': minimum, 'minimum_pt': limit}, minimum < limit)
        comparisons = []
        for run in runs:
            sample = colors_at(run, image)
            if sample is None:
                continue
            ratio, bg, fg, point = sample
            threshold = 3 if run['size_px'] >= 48 else 4.5
            comparisons.append({'ratio': round(ratio, 4), 'threshold': threshold, 'background': bg, 'foreground': fg, 'sample': point})
        add('contrast', e, comparisons, not comparisons or any(c['ratio'] < c['threshold'] for c in comparisons),
            '去除可见文字后的浏览器底色，按文本段采样')
        if len(text['lines']) >= 2 and not text['vertical'] and e['layer'] == 'content':
            can_use = available_width(e, [*elements, *texts], page)
            width = e['fit_box'][2]
            delta = (can_use-width)/can_use if can_use else 0
            add('narrow-text', e, {'width_px': width, 'available_px': round(can_use, 3), 'unused_ratio': round(delta, 6)},
                delta > .15, '右侧同一行仍有空间', warn=True)

    for e, other in combinations(texts, 2):
        if e['layer'] == 'decor' and e['under_text'] or other['layer'] == 'decor' and other['under_text']:
            continue
        if e['layer'] == 'bg' or other['layer'] == 'bg':
            continue
        a, b = press_box(e), press_box(other)
        if hit(a, b):
            add('overlap', e, {'with': other['el'] or other['id'], 'intersection': overlap(a, b)}, True,
                '文字框重叠')
    shapes = [e for e in elements if e['kind'] in {'shape', 'line', 'image', 'chart', 'table'} and e['layer'] != 'bg']
    for e in texts:
        contacts = []
        if e['layer'] in {'bg', 'decor'}:
            continue
        for shape in shapes:
            if shape['kind'] == 'table' and e['id'].startswith(shape['id'] + '.r'):
                continue
            if shape['layer'] == 'decor' and shape['under_text'] and shape['z'] <= e['z']:
                continue
            a = press_box(e)
            if not hit(a, shape['visual_box']):
                continue
            crossing = max(exceeds(a, shape['visual_box'])) > EPS
            if shape['layer'] == 'decor' or shape['z'] > e['z'] or crossing:
                contacts.append({'with': shape['el'] or shape['id'], 'intersection': overlap(a, shape['visual_box'])})
        add('overlap', e, contacts, bool(contacts), '文字压到形状的边或被上层形状覆盖' if contacts else None)

    for e in [*elements, *(t for t in texts if '.r' in t['id'])]:
        if e['layer'] != 'content' or e['kind'] in {'image', 'chart'}:
            continue
        values = sorted(set(layout_colors(e)) - style.accepted_colors)
        if values:
            add('palette', e, {'colors': values}, True, warn=True)

    editor = data or {}
    metrics = balance(body, paint_boxes(page, include_panels=False)) if body and area(body) else None
    if metrics and any(e.get('panel') for e in elements):
        metrics['largest_empty'] = balance(body, paint_boxes(page))['largest_empty']
    page['balance'] = metrics
    if not metrics:
        page['skipped_checks']['empty-side'] = '缺少有效内容区'
    elif editor.get('hint') in {'标题页', '章节', '结论大字', '举例'}:
        page['skipped_checks']['empty-side'] = f'排法提示为 {editor["hint"]}'
    else:
        add('empty-side', {'el': 'body'}, metrics,
            min(metrics['ratio_lr'], metrics['ratio_tb']) < .3 and metrics['largest_empty']['fraction'] > .25, warn=True)

    blocks = {b['id']: b for b in editor.get('blocks', [])}
    images = []
    for e in elements:
        if e['kind'] == 'chart':
            try:
                bind_chart(e, blocks, variant)
                owner = root_name(e['el'])
                unit = e['chart'].get('unit')
                if unit and owner:
                    e['chart_unit_outside'] = any(
                        (t.get('ref') == owner+'.unit' or root_name(t['el']) == owner and t.get('field') == 'unit')
                        and t['text']['source'].strip() == unit.strip() for t in texts
                    )
                e['chart_unit_visible'] = shows_chart_unit(e, style)
            except (InputError, KeyError) as exc:
                raise InputError(f'{page["page"]} {e["el"] or e["id"]} 原生图表 {exc}') from exc
        if e['kind'] != 'image' or e['layer'] != 'content':
            continue
        natural = e['image']['natural']
        w, h = e['box'][2:]
        scale_w, scale_h = (w/natural[0], h/natural[1]) if all(natural) else (0, 0)
        scale = max(scale_w, scale_h) if e['image']['fit'] == 'cover' else min(scale_w, scale_h)
        if e['image']['fit'] == 'none':
            scale = 1
        elif e['image']['fit'] == 'scale-down':
            scale = min(1, scale)
        minimum = blocks.get(root_name(e['el']), {}).get('min_text_px')
        e['min_text_px'] = minimum
        shown = scale * minimum if minimum else None
        fraction = area(overlap(e['box'], body))/area(body) if body and area(body) else None
        info = {'id': e['id'], 'el': e['el'], 'scale': round(scale, 6), 'min_text_px': minimum,
                'visible_text_px': round(shown, 3) if shown is not None else None,
                'fraction_of_content': round(fraction, 6) if fraction is not None else None}
        images.append(info)
        if shown is not None or fraction is not None:
            add('image-readability', e, info, shown < 24 if shown is not None else fraction < .25)
    page['image_readability'] = images
    text_content(page, style, data, meta or {}, add, texts, elements)
    page['safe_box'] = safe


def check_report(manifest):
    errors, warnings, skipped, counts = [], [], [], {key: 0 for key in CHECKS}
    for page in manifest['pages']:
        for key, reason in page.get('skipped_checks', {}).items():
            skipped.append({'page': page['page'], 'check': key, 'reason': reason})
        for entry in page['problems']:
            if entry['check'] in counts:
                counts[entry['check']] += 1
            if entry['severity'] in {'error', 'warning'}:
                out = errors if entry['severity'] == 'error' else warnings
                out.append({**entry, 'name': CHECKS.get(entry['check'], entry['check'])})
    return {'schema': 'html-pptx-check/1', 'variant': manifest['variant'], 'pages': len(manifest['pages']),
            'checks': {key: {'name': name, 'observations': counts[key]} for key, name in CHECKS.items()},
            'errors': errors, 'warnings': warnings, 'skipped': skipped}
