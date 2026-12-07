"""Deck provenance, coverage, and editorial checks on measured slide geometry."""

import math
import re
import unicodedata
from urllib.parse import unquote

from deck_html import field_at


NUMBERS = {'number', 'number-hero', 'display'}
AUTO_FRAME_FIELDS = {'page-no': 'page_number', 'page-total': 'page_count'}
CHECKS = {'bounds': '出界', 'text-fit': '字放不下', 'overlap': '压字', 'contrast': '颜色对比',
          'narrow-text': '字框比容器窄', 'palette': '颜色不在风格包里', 'font-floor': '字号下限',
          'east-asian-font': '中文字体',
          'empty-side': '一侧大块空', 'image-readability': '图里的字看不清', 'content-missing': '内容漏放',
          'text-origin': '字都来自内容', 'accent': '强调色'}
METADATA = {'id', 'role', 'fact', 'show', 'status', 'kind', 'columns', 'min_text_px'}


def overlap(a, b):
    x, y = max(a[0], b[0]), max(a[1], b[1])
    return [x, y, max(0, min(a[0]+a[2], b[0]+b[2])-x), max(0, min(a[1]+a[3], b[1]+b[3])-y)]


def area(box):
    return box[2] * box[3]


def paint_boxes(page, *, include_panels=True):
    bounds = page['content_box']
    for e in page['elements']:
        layer, kind, style = e['layer'], e['kind'], e['style']
        if kind == 'group' or layer not in {'content', 'decor'} or style.get('alpha', 1) == 0:
            continue
        if e.get('panel') and not include_panels:
            continue
        if layer == 'decor':
            if area(overlap(e['visual_box'], bounds)) >= area(bounds)*0.1:
                yield e['visual_box']
        elif kind == 'text':
            yield rotated_box(e['ink_box'], e.get('rot_chain'))
        elif kind in {'image', 'chart'} or (kind == 'shape' and (style['fill'] or style.get('gradient'))):
            yield e['visual_box']
        elif kind == 'line' and style['line']['width'] >= 8:
            yield e['visual_box']
        elif kind == 'table':
            for row in e['table']['cells']:
                for cell in row:
                    if cell and cell['fill']['alpha']:
                        yield cell['box']
                    elif cell and cell.get('ink_box'):
                        yield cell['ink_box']


def balance(box, boxes):
    """Exact union and largest empty rectangle on the boxes' edge coordinates."""
    if not box or not area(box):
        return None
    x, y, w, h = box
    half_x, half_y = x+w/2, y+h/2
    rs = [clip for b in boxes if area(clip := overlap(b, box))]
    xs = sorted({x, half_x, x+w, *(v for b in rs for v in (b[0], b[0]+b[2]))})
    ys = sorted({y, half_y, y+h, *(v for b in rs for v in (b[1], b[1]+b[3]))})
    xi, yi = ({value: i for i, value in enumerate(axis)} for axis in (xs, ys))
    events = [[] for _ in ys]
    for l, t, width, height in rs:
        events[yi[t]].append((xi[l], xi[l+width], 1))
        events[yi[t+height]].append((xi[l], xi[l+width], -1))
    active = [0]*(len(xs)-1)
    blanks = [0.0]*len(active)
    cover = [0.0]*4
    best_area, best_box = 0.0, [x, y, 0, 0]
    for j, (top, bottom) in enumerate(zip(ys, ys[1:])):
        height = bottom-top
        for left, right, change in events[j]:
            for i in range(left, right):
                active[i] += change
        for i, filled in enumerate(active):
            blanks[i] = 0 if filled else blanks[i]+height
            if filled:
                cell = (xs[i+1]-xs[i])*height
                cover[int(xs[i] >= half_x)] += cell
                cover[2 + int(top >= half_y)] += cell
        stack = []
        for i, gap in enumerate([*blanks, 0]):
            start = i
            while stack and stack[-1][1] > gap:
                start, prior = stack.pop()
                available = (xs[i]-xs[start])*prior
                if available > best_area:
                    best_area, best_box = available, [xs[start], bottom-prior, xs[i]-xs[start], prior]
            if not stack or stack[-1][1] < gap:
                stack.append((start, gap))
    lr, tb = (min(a, b)/max(a, b) if max(a, b) else 1 for a, b in (cover[:2], cover[2:]))
    return {'coverage': dict(zip(('left', 'right', 'top', 'bottom'), (round(v/(w*h/2), 6) for v in cover))),
            'ratio_lr': round(lr, 6), 'ratio_tb': round(tb, 6),
            'largest_empty': {'fraction': round(best_area/(w*h), 6), 'box_px': [round(v, 3) for v in best_box]}}


def normalized(value):
    return ''.join(value.split())


def string_fields(obj, parent=''):
    if isinstance(obj, dict):
        for field, value in obj.items():
            if field not in METADATA:
                yield from string_fields(value, f'{parent}.{field}' if parent else field)
    elif isinstance(obj, list):
        for i, value in enumerate(obj):
            yield from string_fields(value, f'{parent}.{i}')
    elif isinstance(obj, str) and obj:
        yield parent, obj


def declared_fixed(style):
    value = style.data.get('fixed_text', [])
    if not isinstance(value, list):
        return set(), [{'index': None, 'actual': value}]
    valid, errors = set(), []
    for i, entry in enumerate(value):
        if not isinstance(entry, dict):
            errors.append({'index': i, 'actual': entry})
            continue
        for field in ('text', 'original'):
            if field == 'original' and field not in entry:
                continue
            raw = entry.get(field)
            if not isinstance(raw, str):
                errors.append({'index': i, 'field': field, 'actual': raw})
                continue
            stripped = raw.strip()
            item = normalized(stripped)
            body = item[:-1] if item.endswith((':', '：')) else item
            length = len(body)
            if field == 'original':
                maximum = 24
                length = len(stripped) - int(stripped.endswith((':', '：')))
            else:
                maximum = 16 if re.fullmatch(r'[A-Za-z]+', body) else 8
            if not body or length > maximum or any(unicodedata.category(ch)[0] in {'N', 'P'} for ch in body):
                errors.append({'index': i, 'field': field, 'actual': raw, 'maximum': maximum})
            else:
                valid.add(item)
    return valid, errors


def root_name(value):
    return value.partition('.')[0] if value else None


def rotated_box(box, chain, below=-1):
    """Map a box measured with CSS rotation removed onto the slide, as axis-aligned bounds.

    `chain` comes from the element list (innermost rotation first). Only rotations of elements deeper than
    `below` are applied, so a box can also be compared with a clipping ancestor in that ancestor's own frame.
    """
    steps = [step for step in chain or () if step[3] > below]
    if not box or not steps:
        return box
    x, y, w, h = box
    points = [(x, y), (x + w, y), (x, y + h), (x + w, y + h)]
    for ox, oy, degrees, _ in steps:
        angle = math.radians(degrees)
        cosine, sine = math.cos(angle), math.sin(angle)
        points = [(ox + (px - ox) * cosine - (py - oy) * sine, oy + (px - ox) * sine + (py - oy) * cosine)
                  for px, py in points]
    xs, ys = zip(*points)
    return [round(min(xs), 3), round(min(ys), 3), round(max(xs) - min(xs), 3), round(max(ys) - min(ys), 3)]


def press_box(e):
    box = (e.get('baseline_box') or e['ink_box']) if e['role'] in NUMBERS else e['fit_box']
    return rotated_box(box, e.get('rot_chain'))


def layout_colors(e, *, structural=()):
    s = e['style']
    if e.get('part') not in structural:
        if e.get('fill') and e['fill']['alpha']:
            yield e['fill']['color']
        if s['fill']:
            yield s['fill']
        if s['line']:
            yield s['line']['color']
        for edge in e.get('border', []):
            if edge['width']:
                yield edge['color']
        for channels in re.findall(r'rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)', s.get('gradient') or ''):
            yield ''.join(f'{int(c):02X}' for c in channels)
    if text := e.get('text'):
        for line in text['lines']:
            for run in line['runs']:
                if (run.get('part') or e.get('part')) in structural:
                    continue
                if run['alpha'] or not run['stroke']:
                    yield run['color']
                if run['stroke']:
                    yield run['stroke']['color']


def allowed_title_accent(e, accent, data, structural):
    if e['kind'] != 'text' or e['el'] != 'title' or e['field'] != 'title' or not data.get('title_em'):
        return False
    copy = normalized(e['text']['source'])
    emphasis = normalized(data['title_em'])
    if copy != normalized(data['title']) or not emphasis:
        return False
    offset, colored = 0, set()
    for run in e['text']['runs']:
        if run.get('break'):
            continue
        length = len(normalized(run['text']))
        if (run.get('part') or e.get('part')) not in structural:
            stroke = run['stroke']
            if (run['color'] == accent and (run['alpha'] or not stroke)) or (stroke and stroke['color'] == accent):
                colored.update(range(offset, offset+length))
        offset += length
    return any(colored <= set(range(match.start(), match.end()))
               for match in re.finditer(re.escape(emphasis), copy)) if colored else False


def check_split_marks(texts, meta, has_deck, add):
    parts_by_field = {}
    for e in texts:
        field = e.get('split')
        if field is None:
            continue
        allowed = field in {'report', 'team', 'period'} or re.fullmatch(r'chapters\.\d+\.(?:no|title)', field)
        if not allowed or e['layer'] != 'decor' or e['field'] != 'frame':
            add('text-origin', e, {'data-split': field}, True, 'data-split 只给 decor 的 frame 字标注允许的 meta 字段')
            continue
        parts_by_field.setdefault(field, []).append(e)
    for field, parts in parts_by_field.items():
        parts.sort(key=lambda e: e['dom_order'])
        actual = normalized(''.join(part['text']['source'] for part in parts))
        expected = field_at(meta, field) if has_deck else None
        mismatch = has_deck and (not isinstance(expected, str) or not expected or normalized(expected) != actual)
        add('text-origin', parts[0], {'data-split': field, 'parts': len(parts), 'actual': actual, 'expected': expected},
            len(parts) < 2 or mismatch, '水印要有至少两块，按 DOM 顺序拼成同一个 meta 字段的完整值')


def available_width(e, elements, page):
    block = page.get('blocks', {}).get(e['el'])
    if not block or not area(block['inner']):
        return e['fit_box'][2]
    x, y, w, h = e['fit_box']
    bx, _, bw, _ = block['inner']
    neighbors = [part.get('fit_box', part['box'])[0] for part in elements
                 if part is not e and part['kind'] != 'group' and root_name(part['el']) == root_name(e['el']) and
                 part.get('fit_box', part['box'])[0] >= x+w-0.05 and
                 overlap([x, y, max(bx+bw-x, w), h], part.get('fit_box', part['box']))[3] > 1.05]
    return max(w, min([bx+bw, *neighbors])-x)


def text_content(page, style, data, meta, add, texts, elements):
    fixed, invalid = declared_fixed(style)
    for entry in invalid:
        add('text-origin', None, entry, True,
            'fixed_text.text 中文至多 8 字、英文至多 16 字母，original 至多 24 字符；数字或句中标点禁用，末尾可带冒号')
    blocks = {b['id']: b for b in (data or {}).get('blocks', [])}
    active = {k: v for k, v in blocks.items() if v.get('show', page['variant']) == page['variant']}
    materialized = set()
    id_ = page['page']
    pgno = id_[1:] if id_.startswith('p') else id_
    numbers = {pgno, pgno.lstrip('0')} if pgno.isdecimal() else {pgno}
    number = page.get('page_number')
    if number:
        numbers |= {str(number), f'{number:02}'}
    compounds = set()
    if number and (total := page.get('page_count')):
        compounds = {f'{num}/{count}' for num in (str(number), f'{number:02}') for count in (str(total), f'{total:02}')}
    frames = numbers | compounds | {str(meta.get(k, '')) for k in ('report', 'team', 'period')}
    frames |= {v for chapter in meta.get('chapters', []) for v in (chapter.get('no', ''), chapter.get('title', ''))}
    normalized_frames = {normalized(v) for v in frames if v}
    check_split_marks(texts, meta, data is not None, add)
    fragments = {}
    for e in texts:
        if e['layer'] == 'frame' and e['el'] and e['field'] in {'frame', 'mark'}:
            fragments.setdefault(e['el'], []).append(e)
    page_folio_ids = {e['id'] for parts in fragments.values()
                     if normalized(''.join(part['text']['source'] for part in parts)) in compounds for e in parts}
    for e in texts:
        value, ref, fld = e['text']['source'], e.get('ref'), e.get('field')
        if fld == 'fixed':
            add('text-origin', e, {'field': fld, 'actual': value}, normalized(value) not in fixed, '检查风格包 fixed_text')
        elif fld == 'mark':
            add('text-origin', e, {'field': fld, 'actual': value}, any(unicodedata.category(ch)[0] in {'L', 'N'} for ch in value),
                'mark 只允许符号')
        elif fld == 'frame':
            if auto := e.get('auto'):
                expected = page[AUTO_FRAME_FIELDS[auto]]
                add('text-origin', e, {'data-auto': auto, 'actual': value, 'expected': expected},
                    normalized(value).lstrip('0') != str(expected), '由转换器按该版页序填入')
                continue
            if data is not None and e.get('split') is None:
                add('text-origin', e, {'field': fld, 'actual': value},
                    e['id'] not in page_folio_ids and normalized(value) not in normalized_frames,
                    '页框和水印只用 report、team、period、chapters 或页码的完整值')
        elif not (fld or ref):
            add('text-origin', e, {'actual': value}, True, '可见字缺少 data-field 或 data-ref')
        elif data is not None:
            owner, _, path = ref.partition('.') if ref else (root_name(e['el']), '.', fld)
            expected = data.get(path) if owner in {'title', 'source'} and owner == path else field_at(active.get(owner), path)
            equal = isinstance(expected, str) and normalized(expected) == normalized(value)
            add('text-origin', e, {'path': '.'.join(filter(None, (owner, path))), 'actual': value, 'expected': expected}, not equal)
            if equal:
                materialized.add((owner, path))
    for e in elements:
        block = root_name(e['el'])
        source = active.get(block)
        if e['kind'] == 'image' and source:
            expected = source.get('image')
            if expected and unquote(e['image']['src']).replace('\\', '/').endswith('/'+expected.removeprefix('./')):
                materialized.add((block, 'image'))
            else:
                add('text-origin', e, {'expected': expected, 'actual': e['image']['src']}, True, '图片和 deck 的路径不同')
        if e['kind'] == 'chart' and source:
            payload = e['chart']
            if bindings := e.get('chart_bindings'):
                for field, value in bindings.items():
                    expected = field_at(source, field)
                    add('text-origin', e, {'field': field, 'expected': expected, 'actual': value},
                        value != expected, '原生图表按块字段路径取值')
                    if value == expected:
                        materialized.add((block, field))
                continue
            if source.get('role') != '图表':
                add('text-origin', e, {'role': source.get('role')}, True, '非图表块的原生图表请用 bind 路径取数')
                continue
            for field in ('kind', 'categories', 'series', 'highlight', 'reference', 'unit'):
                if source.get(field) != payload.get(field):
                    add('text-origin', e, {'field': field, 'expected': source.get(field), 'actual': payload.get(field)}, True, '原生图表的数据与 deck 不同')
            for field, value in string_fields(payload):
                shown = field.startswith(('categories.', 'series.', 'reference.')) or field == 'unit' and e.get('chart_unit_visible')
                if shown and field_at(source, field) == value:
                    materialized.add((block, field))
    if data is None:
        for check in ('text-origin', 'content-missing', 'accent'):
            page['skipped_checks'][check] = '没给 deck，跳过 deck 核对'
        return
    for name, block in blocks.items():
        rendered = any(root_name(e['el']) == name for e in elements)
        if name not in active:
            if rendered:
                add('content-missing', {'el': name}, {'show': block['show'], 'variant': page['variant']}, True, '此版本应隐藏该块')
            continue
        if not rendered:
            add('content-missing', {'el': name}, {'block': name}, True, '该块没有可见的 data-el')
        for field, value in string_fields(block):
            if (name, field) not in materialized:
                add('content-missing', {'el': name}, {'field': field, 'text': value}, True)
    for field in ('title', 'source'):
        if data.get(field) and (field, field) not in materialized:
            add('content-missing', {'el': field}, {'field': field, 'text': data[field]}, True)
    accent = style.colors['accent']
    exempt = set(style.limits.get('accent_structural_parts', []))
    used = {root_name(e['el']) or e['id'] for e in [*elements, *texts] if e['layer'] == 'content' and e['kind'] not in {'chart','image'}
            and accent in set(layout_colors(e, structural=exempt))
            and not (e['kind'] == 'text' and e.get('area') == 'title' and style.colors['title'] == accent)
            and not allowed_title_accent(e, accent, data, exempt)}
    key = data.get('key')
    maximum = style.limits.get('accent_per_page', 1)
    add('accent', {'el': key}, {'color': accent, 'blocks': sorted(used), 'maximum': maximum, 'key': key},
        bool(used - {key} or len(used) > maximum))
