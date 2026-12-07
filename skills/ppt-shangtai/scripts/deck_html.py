"""Read deck/2 and verify the schema vocabulary used by the bundled definition."""

import re

from _deck import InputError, KINDS, click_marks, expected_marks, read_json


def check_schema(value, spec, path='deck'):
    if not isinstance(spec, dict):
        if spec is False:
            raise InputError(f'{path} 不允许出现')
        return
    kind = spec.get('type')
    if kind and not any(KINDS[k](value) for k in ([kind] if isinstance(kind, str) else kind)):
        raise InputError(f'{path} 类型应为 {kind}')
    if 'const' in spec and value != spec['const']:
        raise InputError(f'{path} 应为 {spec["const"]!r}')
    if 'enum' in spec and value not in spec['enum']:
        raise InputError(f'{path} 取值 {value!r} 不在允许范围内 {spec["enum"]}')
    if 'not' in spec and matches(value, spec['not'], path):
        raise InputError(f'{path} 的值 {value!r} 禁用')
    if 'anyOf' in spec and not any(matches(value, branch, path) for branch in spec['anyOf']):
        alternatives = ' 或 '.join('、'.join(b['required']) for b in spec['anyOf'] if 'required' in b)
        raise InputError(f'{path} 不满足任何一个允许的结构' + (f'，应提供 {alternatives}' if alternatives else ''))
    for branch in spec.get('allOf', []):
        check_schema(value, branch, path)
    if 'if' in spec and matches(value, spec['if'], path):
        check_schema(value, spec.get('then', {}), path)
    if isinstance(value, dict):
        for key in spec.get('required', []):
            if key not in value:
                raise InputError(f'{path} 缺少字段 {key}')
        props = spec.get('properties', {})
        for key, item in value.items():
            check_schema(item, props.get(key, spec.get('additionalProperties', True)), f'{path}.{key}')
    if isinstance(value, list):
        if 'minItems' in spec and len(value) < spec['minItems']:
            raise InputError(f'{path} 至少要有 {spec["minItems"]} 项')
        if 'maxItems' in spec and len(value) > spec['maxItems']:
            raise InputError(f'{path} 最多允许 {spec["maxItems"]} 项')
        for i, item in enumerate(value):
            check_schema(item, spec.get('items', True), f'{path}[{i}]')
    if isinstance(value, str):
        if 'pattern' in spec and not re.search(spec['pattern'], value):
            raise InputError(f'{path} 应匹配 {spec["pattern"]}')
        if 'maxLength' in spec and len(value) > spec['maxLength']:
            raise InputError(f'{path} 最多允许 {spec["maxLength"]} 个字符')
        if 'minLength' in spec and len(value) < spec['minLength']:
            raise InputError(f'{path} 至少需要 {spec["minLength"]} 个字符')
    if type(value) in (int, float):
        if 'minimum' in spec and value < spec['minimum']:
            raise InputError(f'{path} 应不小于 {spec["minimum"]}')
        if 'exclusiveMinimum' in spec and value <= spec['exclusiveMinimum']:
            raise InputError(f'{path} 应大于 {spec["exclusiveMinimum"]}')


def matches(value, spec, path):
    try:
        check_schema(value, spec, path)
    except InputError:
        return False
    return True


def field_at(root, field):
    for key in field.split('.') if field else ():
        if isinstance(root, list) and key.isdecimal() and int(key) < len(root):
            root = root[int(key)]
        elif isinstance(root, dict):
            root = root.get(key)
        else:
            return None
    return root


def read_deck(path, schema_path, names):
    schema = read_json(schema_path)
    deck = read_json(path)
    check_schema(deck, schema)
    by_page = {}
    for page in deck['pages']:
        id_ = page['id']
        if id_ in by_page:
            raise InputError(f'deck 页号重复 {id_}')
        by_page[id_] = page
        blocks = {b['id']: b for b in page['blocks']}
        if len(blocks) != len(page['blocks']):
            raise InputError(f'{id_} 块 id 重复')
        key = page.get('key')
        if key and key not in blocks:
            raise InputError(f'{id_} key {key} 不是该页的块')
        if page.get('title_em') and page['title_em'] not in page['title']:
            raise InputError(f'{id_} title_em 应原样出现在标题中')
        if page.get('hidden', False) != (page.get('hint') == '待核'):
            raise InputError(f'{id_} 只有待核页应写 hidden: true')
        clicks = page.get('clicks', [])
        asks = [target for step in clicks for target in step]
        if len(set(asks)) != len(asks):
            raise InputError(f'{id_} clicks 的目标重复')
        for target in asks:
            block, _, sub = target.partition('.')
            if block not in blocks or field_at(blocks[block], sub) is None or blocks[block].get('show') == 'handout':
                raise InputError(f'{id_} clicks 目标无法显示在上台版 {target}')
        marks = expected_marks(len(clicks))
        if click_marks(page['notes']) != marks or page['notes'].count('〔点击') != len(marks):
            raise InputError(f'{id_} notes 点击标记应按顺序为 {marks}')
        for block in page['blocks']:
            if block['role'] == '表' and any(len(row) != len(block['header']) for row in block['rows']):
                raise InputError(f'{id_}/{block["id"]} 表头和表体的列数不同')
            if block['role'] == '图表' and any(len(series['values']) != len(block['categories']) for series in block['series']):
                raise InputError(f'{id_}/{block["id"]} 数值个数与类目数不同')
    if set(by_page) != set(names):
        raise InputError(f'HTML 与 deck 页号不同，HTML 缺 {sorted(by_page.keys() - set(names))}，deck 缺 {sorted(set(names) - by_page.keys())}')
    click_limit = schema['properties']['pages']['items']['properties']['clicks'].get('maxItems')
    return {'meta': deck['meta'], 'by_page': by_page, 'click_limit': click_limit}
