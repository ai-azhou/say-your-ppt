#!/usr/bin/env python3
"""Measure local HTML slides and write a presentation of editable native objects."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit
from urllib.request import url2pathname

from lxml import html

ROOT = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path[:0] = [str(ROOT), str(ROOT.parent / 'pptkit' / 'scripts')]

from _deck import InputError, click_marks, expected_marks, read_json
from _metrics import YAHEI, mac_yahei_files
from browser_driver import browser_path, cdp_node, dump_dom
from check_layout import check_report, examine
from deck_html import read_deck
from layout_contract import AUTO_FRAME_FIELDS
from native import write_deck
from style_html import HtmlStyle


CANVAS = {'w': 1920, 'h': 1080, 'pt_per_px': 0.5}
NETWORK = re.compile(r"(?:url\(\s*|@import\s+)['\"]?(?:https?:)?//", re.I)
FILE_LINK = re.compile(r"url\(\s*['\"]?([^'\")]+)['\"]?\s*\)|@import\s+['\"]([^'\"]+)['\"]", re.I)
CSP = "default-src 'none'; style-src 'unsafe-inline' file:; script-src 'unsafe-inline'; img-src file:; font-src file:; base-uri file:"
FONT_SUFFIXES = {'.ttf', '.otf', '.woff', '.woff2', '.ttc'}
VARIANTS = {'stage': '上台版', 'handout': '发给领导版'}
SCREENSHOT_NAME = re.compile(r'p[0-9]{2,}\.png')
YAHEI_FALLBACK_NOTICE = '未加载微软雅黑，浏览器已按页面字体栈回退，断行可能有出入。'


def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def stylesheet(path, page, seen, *, fonts=None):
    if path in seen:
        return
    seen.add(path)
    try:
        source = re.sub(r'/\*.*?\*/', '', path.read_text(encoding='utf-8-sig'), flags=re.S)
    except OSError as exc:
        raise InputError(f'{page} link href 无法读取样式表 {path}: {exc}') from exc
    if NETWORK.search(source):
        raise InputError(f'{page} {path.name} url()/@import 引用了网络资源')
    for match in FILE_LINK.finditer(source):
        url = urlsplit((match[1] or match[2]).strip())
        if url.scheme not in {'', 'file'} or url.netloc:
            raise InputError(f'{page} {path.name} url()/@import 需要本地路径')
        resource = (path.parent / url2pathname(url.path)).resolve()
        if resource.suffix.lower() == '.css':
            stylesheet(resource, page, seen, fonts=fonts)
        elif resource.suffix.lower() in FONT_SUFFIXES and not resource.is_file() and not (fonts and (fonts/resource.name).is_file()):
            raise InputError(f'{page} {path.name} @font-face 字体缺失 {resource.name}')


def stylesheet_override(path, directory, fonts, rewritten):
    if path in rewritten:
        return rewritten[path]
    key = hashlib.blake2s(str(path).encode(), digest_size=8).hexdigest()
    target = directory / f'style-{key}.css'
    rewritten[path] = target

    def resource_link(match):
        url = urlsplit((match[1] or match[2]).strip())
        original = (path.parent / url2pathname(url.path)).resolve()
        supplied = fonts / original.name
        if original.suffix.lower() in FONT_SUFFIXES and not original.is_file() and supplied.is_file():
            original = supplied
        elif original.suffix.lower() == '.css':
            original = stylesheet_override(original, directory, fonts, rewritten)
        uri = original.as_uri()
        return f'url("{uri}")' if match[1] else f'@import "{uri}"'

    source = re.sub(r'/\*.*?\*/', '', path.read_text(encoding='utf-8-sig'), flags=re.S)
    target.write_text(FILE_LINK.sub(resource_link, source), encoding='utf-8')
    return target


def stage_html(path, variant, temp, script, *, page_number, page_count, style=None, fonts=None,
               underlay_only=False, yahei_css=None):
    try:
        doc = html.document_fromstring(path.read_text(encoding='utf-8-sig'))
    except (ValueError, OSError) as exc:
        raise InputError(f'{path.stem} HTML 读取失败 {exc}') from exc
    head = doc.find('head')
    if head is None:
        head = html.Element('head')
        doc.insert(0, head)
    seen = set()
    stylesheet_links = []
    errors = []
    folio = {'page_number': page_number, 'page_count': page_count}
    for el in doc.iter():
        if not isinstance(el.tag, str):
            continue
        name = next((ancestor.get('data-el') for ancestor in (el, *el.iterancestors()) if ancestor.get('data-el')),
                    el.get('id') or el.tag)
        if el.tag in {'svg', 'canvas', 'video', 'iframe', 'object', 'embed', 'base'}:
            errors.append(f'{path.stem} {name} <{el.tag}> 禁用')
        if el.tag == 'script' and not (el.get('type') == 'application/json' and el.getparent().get('data-native') == 'chart' and not el.get('src')):
            errors.append(f'{path.stem} {name} <script> 只允许图表数据')
        if el.tag == 'meta' and el.get('http-equiv'):
            errors.append(f'{path.stem} {name} http-equiv 禁用')
        for attr, value in el.items():
            if attr.startswith('on'):
                errors.append(f'{path.stem} {name} {attr} 禁用事件脚本')
            if attr in {'src', 'href', 'poster'}:
                url = urlsplit(value)
                if url.scheme or url.netloc:
                    errors.append(f'{path.stem} {name} {attr} 需要相对路径 {value}')
                elif el.tag == 'link' and el.get('rel') == 'stylesheet':
                    css = (path.parent / url2pathname(url.path)).resolve()
                    stylesheet(css, path.stem, seen, fonts=fonts)
                    stylesheet_links.append((el, css))
                elif el.tag == 'img' and attr == 'src' and Path(url.path).suffix.lower() not in {'.png', '.jpg', '.jpeg'}:
                    errors.append(f'{path.stem} {name} src 只接受 PNG 或 JPG {value}')
        if el.get('srcset'):
            errors.append(f'{path.stem} {name} srcset 请使用一个相对路径 src')
        if (auto := el.get('data-auto')) is not None:
            layer = next((parent.get('data-layer') for parent in (el, *el.iterancestors())
                          if 'data-layer' in parent.attrib), None)
            placeholder = re.fullmatch(r'(\s*)([0-9]+)(\s*)', el.text or '')
            if auto not in AUTO_FRAME_FIELDS or layer != 'frame' or el.get('data-field') != 'frame' or el.get('data-split') is not None:
                errors.append(f'{path.stem} {name} data-auto 只在 frame 层的 data-field="frame" 上使用 page-no 或 page-total')
            elif len(el) or placeholder is None:
                errors.append(f'{path.stem} {name} data-auto 需要一个数字占位，例如 01')
            else:
                before, digits, after = placeholder.groups()
                el.text = before + str(folio[AUTO_FRAME_FIELDS[auto]]).zfill(len(digits)) + after
        if NETWORK.search(el.get('style', '') + (el.text or '' if el.tag == 'style' else '')):
            errors.append(f'{path.stem} {name} url()/@import 引用了网络资源')
    if errors:
        raise InputError('\n'.join(errors))
    packs = []
    for meta in {parent / 'style.json' for css in seen for parent in (css.parent, css.parent.parent)}:
        if meta.is_file():
            pack = read_json(meta)
            if str(pack.get('schema', '')).startswith('style-pack/'):
                packs.append(str(meta.parent))
    if fonts:
        rewritten = {}
        for link, css in stylesheet_links:
            link.set('href', stylesheet_override(css, temp, fonts, rewritten).as_uri())
    head.insert(0, html.Element('base', href=path.parent.as_uri() + '/'))
    head.insert(0, html.Element('meta', {'http-equiv': 'Content-Security-Policy', 'content': CSP}))
    head.insert(0, html.Element('meta', charset='utf-8'))
    body = doc.find('body')
    if body is None:
        raise InputError(f'{path.stem} HTML 缺少 body')
    body.set('data-variant', variant)
    injected = html.Element('script')
    injected.text = (f'window.__pageId = {json.dumps(path.stem)};\n'
                     f'window.__fontPairs = {json.dumps(style.font_pairs if style else ())};\n'
                     f'window.__eaFonts = {json.dumps(style.ea_fonts if style else ())};\n'
                     f'window.__stylePacks = {json.dumps(sorted(packs))};\n'
                     f'window.__yaheiCSS = {json.dumps(yahei_css)};\n'
                     f'window.__underlayOnly = {json.dumps(underlay_only)};\n' + script)
    body.append(injected)
    out = temp / f'{path.stem}.html'
    out.write_bytes(html.tostring(doc, encoding='utf-8', doctype='<!doctype html>', method='html'))
    return out


def run_browser(paths, variant, temp, *, driver=None, virtual_ms=3000, underlay=True, browser=None, fonts=None, style=None):
    temp.mkdir(parents=True, exist_ok=True)
    source = (ROOT / 'measure.js').read_text(encoding='utf-8')
    yahei_css = None
    if sys.platform == 'darwin' and style and any(ea.casefold() == YAHEI.casefold() for _, ea in style.font_pairs):
        # Empty CSS signals a missing regular/bold pair. Keep the page's system font stack.
        yahei_css = '\n'.join(
            f'@font-face {{ font-family: "{YAHEI}"; src: url("{path.as_uri()}"); font-weight: {weight}; }}'
            for weight, path in mac_yahei_files().items()
        )

    def stage(path, number, directory, *, underlay_only=False):
        return stage_html(path, variant, directory, source, page_number=number, page_count=len(paths),
                          style=style, fonts=fonts, underlay_only=underlay_only, yahei_css=yahei_css)

    staged = [stage(p, number, temp) for number, p in enumerate(paths, 1)]
    jobs = [{'id': p.stem, 'url': p.as_uri(), 'shot': str(temp / f'{p.stem}.png'),
             'underlay': str(temp / f'{p.stem}-underlay.png') if underlay else None} for p in staged]
    browser = browser_path(browser)
    node = cdp_node() if driver != 'cli' else None
    if not node:
        if driver == 'cdp':
            raise InputError('CDP 需要 Node 22 或更新版本以及内置 WebSocket/fetch，可先用无 Node 模式。')
        results = []
        for number, (input_, job) in enumerate(zip(paths, jobs), 1):
            result = dump_dom(browser, job['url'], Path(job['shot']), temp, job['id'], virtual_ms)
            result['id'], result['measureAndShotMs'] = job['id'], result['ms']
            if underlay and not result['manifest'].get('fatal'):
                extra = temp / 'underlay'
                extra.mkdir(exist_ok=True)
                underlay_page = stage(input_, number, extra, underlay_only=True)
                contrast = dump_dom(browser, underlay_page.as_uri(), Path(job['underlay']), temp, job['id']+'-underlay', virtual_ms)
                result['ms'] += contrast['ms']
                result['attempts'] += contrast['attempts']
            results.append(result)
        return {'driver': 'cli', 'results': results}, jobs
    request = temp / 'request.json'
    response = temp / 'response.json'
    dump(request, {'browser': browser, 'pages': jobs, 'driver': 'cdp', 'virtualMs': virtual_ms,
                   'temp': str(temp), 'response': str(response)})
    done = subprocess.run([node, str(ROOT / 'browser.mjs'), str(request)], capture_output=True, text=True,
                          encoding='utf-8', errors='replace')
    (temp / 'driver.stderr').write_text(done.stderr, encoding='utf-8')
    if done.returncode:
        raise InputError(f'浏览器退出 {done.returncode}\n{done.stdout}{done.stderr}')
    return read_json(response), jobs


def load_html_deck(path, names):
    raw = read_json(path) if path else {}
    pages = raw.get('pages', [])
    if not isinstance(pages, list) or any(not isinstance(p, dict) for p in pages):
        raise InputError('deck.pages 应为页面对象数组')
    if pages and len(pages) != len(names) and any('id' not in p for p in pages):
        raise InputError('deck 页数与 HTML 不同，无法用顺序配对，需填写页面 id')
    mapping = {}
    for i, page in enumerate(pages):
        key = page.get('id', names[i] if i < len(names) else None)
        if not isinstance(key, str) or key in mapping:
            raise InputError(f'deck 页面 id 缺失或重复 {key}')
        clicks, notes = page.get('clicks', []), page.get('notes', '')
        if (not isinstance(clicks, list) or any(not isinstance(step, list) or not step or
                any(not isinstance(el, str) or not el for el in step) for step in clicks)):
            raise InputError(f'{key} clicks 应为非空块名数组组成的列表')
        targets = [el for step in clicks for el in step]
        if len(set(targets)) != len(targets):
            raise InputError(f'{key} clicks 的目标重复')
        if not isinstance(notes, str) or click_marks(notes) != expected_marks(len(clicks)) or notes.count('〔点击') != len(clicks):
            raise InputError(f'{key} notes 的点击标记数量或顺序和 clicks 不一致')
        mapping[key] = page
    if path and set(names) - mapping.keys():
        raise InputError(f'deck 缺少 HTML 对应页面 {sorted(set(names) - mapping.keys())}')
    return {'meta': raw.get('meta', {}), 'by_page': mapping}


def schema_path():
    candidates = [ROOT / 'deck2' / 'deck.schema.json', ROOT / 'deck.schema.json', ROOT.parent / 'deck.schema.json']
    for candidate in candidates:
        if candidate.is_file() and read_json(candidate).get('$id') == 'deck/2':
            return candidate
    raise InputError('找不到 deck/2 的 deck.schema.json。请把主技能的 schema 和 scripts 一起复制。')


def choose_page_style(page, style, cache):
    candidates = [Path(p) for p in page.get('style_packs', [])]
    if len(candidates) == 1 and candidates[0] != style.directory:
        path = candidates[0]
        if path not in cache:
            cache[path] = HtmlStyle(path)
        return cache[path]
    return style


def run_variant(paths, style, data, variant, calibration, temp, browser, fonts, has_deck):
    response, jobs = run_browser(paths, variant, temp, browser=browser, fonts=fonts, style=style)
    pages, styles = [], {}
    cache = {}
    for number, (item, job) in enumerate(zip(response['results'], jobs), 1):
        page = item['manifest']
        if page.get('fatal'):
            raise InputError(f'{item["id"]} 浏览器排版失败 {page["fatal"]}')
        expected = page['viewport'] == [1920, 1080, 1]
        if not page['fonts_ready'] or any(f['status'] == 'error' for f in page['fonts']):
            raise InputError(f'{page["page"]} 字体未加载。检查 fonts.css 和随包字体文件。')
        fallback = page.get('yahei_fallback')
        if fallback:
            faces = page.get('yahei_fallback_fonts', [])
            families = sorted({face['family'] for face in faces})
            detail = (f'未加载微软雅黑，浏览器量字用的是 {"、".join(families)}，断行可能有出入。'
                      if families else YAHEI_FALLBACK_NOTICE)
            page['problems'].append({
                'page': page['page'], 'check': 'font-measurement', 'el': None, 'severity': 'warning',
                'value': {'browser': '、'.join(families) or None, 'browser_faces': faces,
                          'powerpoint': YAHEI, 'reason': fallback},
                'detail': detail,
            })
        if not expected:
            if response['driver'] != 'cli' or page['viewport'][0::2] != [1920, 1]:
                raise InputError(f'{page["page"]} 视口无法设到 1920×1080 {page["viewport"]}')
            page['problems'].append({'page': page['page'], 'check': 'browser-viewport', 'el': None, 'severity': 'warning',
                                     'value': page['viewport'], 'detail': '命令行 innerHeight 可能较矮，页面请用固定画布，别用 vh。'})
        styles[page['page']] = choose_page_style(page, style, cache)
        page['page_number'] = number
        page['page_count'] = len(jobs)
        start = time.monotonic()
        content = data['by_page'].get(page['page']) if has_deck else None
        examine(page, styles[page['page']], job['underlay'], content, data['meta'], ea_fonts=style.ea_fonts)
        page['browser_ms'] = item['ms']
        page['check_ms'] = round((time.monotonic()-start)*1000, 1)
        page['browser_pids'] = [record['pid'] for record in item.get('attempts', [])] or [response.get('pid')]
        pages.append(page)
    manifest = {'canvas': CANVAS, 'variant': variant, 'pages': pages, 'driver': response['driver'],
                'calibration': calibration, 'temp': str(temp), 'browser_pid': response.get('pid'),
                'browser_startup_ms': response.get('startupMs')}
    pptx = temp / f'{variant}.pptx'
    write_deck(manifest, style, variant, data, calibration, pptx, styles)
    return manifest, jobs, pptx


def publish_screenshots(jobs, shots):
    shots.mkdir(parents=True, exist_ok=True)
    names = set()
    for job in jobs:
        name = f'{job["id"]}.png'
        shutil.copyfile(job['shot'], shots / name)
        names.add(name)
    for old in sorted(shots.iterdir()):
        if old.name not in names and SCREENSHOT_NAME.fullmatch(old.name) and not old.is_symlink() and old.is_file():
            old.unlink()
            print(f'已删除旧截图 {old}')


def convert(pages, style, out, *, deck=None, variant='both', fonts=None, browser=None, keep_temp=False):
    """Convert a directory of HTML to editable files and return paths and check results."""
    pages, style, out = (Path(value).resolve() for value in (pages, style, out))
    paths = sorted(pages.glob('*.html'), key=lambda p: (int(p.stem[1:]) if p.stem[1:].isdigit() else 10**6, p.stem))
    if not paths:
        raise InputError(f'{pages} 里没有 HTML 页面。请把 --pages 指向页面目录。')
    if variant not in {*VARIANTS, 'both'}:
        raise InputError('variant 应为 both、stage 或 handout。')
    if fonts is not None:
        fonts = Path(fonts).resolve()
        if not fonts.is_dir():
            raise InputError(f'--fonts 不是目录 {fonts}，请指定包含字体文件的目录。')
    elif (ROOT.parent / 'fonts').is_dir():
        # Built-in style packs do not carry font files; use the skill's shared fonts/ directory.
        fonts = (ROOT.parent / 'fonts').resolve()
    pack = style.parent if style.name == 'style' and not (style/'style.json').is_file() else style
    style = HtmlStyle(pack)
    data = read_deck(Path(deck), schema_path(), [p.stem for p in paths]) if deck else {'meta': {}, 'by_page': {}}
    by_name = {p.stem: p for p in paths}
    browser = browser_path(browser)
    calibration_path = ROOT / 'calibration.json'
    calibration = read_json(calibration_path) if calibration_path.exists() else {}
    results = {}
    with tempfile.TemporaryDirectory(prefix='h2p-v1-', delete=not keep_temp) as directory:
        temp = Path(directory)
        if keep_temp:
            print(f'保留临时目录 {temp}')
        batches = {}
        for item in VARIANTS if variant == 'both' else (variant,):
            if data['by_page']:
                published = [by_name[id_] for id_, p in data['by_page'].items() if not p.get('hidden')]
                if item == 'stage':
                    published += [by_name[id_] for id_, p in data['by_page'].items() if p.get('hidden')]
            else:
                published = paths
            if not published:
                raise InputError(f'{VARIANTS[item]} 没有可导出的页面。请检查待核页设置。')
            batches[item] = run_variant(published, style, data, item, calibration, temp/item, browser, fonts, bool(deck))
        for item, (layout, jobs, source) in batches.items():
            name = VARIANTS[item]
            pptx, checks, manifest, shots = (out/f'{name}.pptx', out/f'检查-{name}.json',
                                             out/f'元素清单-{name}.json', out/'截图'/name)
            publish_screenshots(jobs, shots)
            shutil.copyfile(source, pptx)
            report = check_report(layout)
            dump(checks, report)
            if not keep_temp:
                layout.pop('temp', None)
            dump(manifest, layout)
            notices = dict.fromkeys(warning['detail'] for warning in report['warnings']
                                    if warning['check'] == 'font-measurement')
            results[item] = {'pptx': pptx, 'checks': checks, 'layout': manifest, 'shots': shots,
                             'errors': len(report['errors']), 'warnings': len(report['warnings']),
                             'font_notice': '\n'.join(notices) or None}
    return {'exit_code': int(any(v['errors'] for v in results.values())), 'variants': results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pages', type=Path, required=True)
    parser.add_argument('--style', type=Path, required=True)
    parser.add_argument('--variant', choices=('both', 'stage', 'handout'), default='both')
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--deck', type=Path)
    parser.add_argument('--fonts', type=Path)
    parser.add_argument('--browser', type=Path)
    parser.add_argument('--keep-temp', action='store_true', help='保留本次转换的临时目录，并打印路径。')
    args = parser.parse_args()
    try:
        converted = convert(args.pages, args.style, args.out, deck=args.deck, variant=args.variant,
                            fonts=args.fonts, browser=args.browser, keep_temp=args.keep_temp)
    except (InputError, OSError) as exc:
        print(f'无法转换。{exc}', file=sys.stderr)
        if 'scripts/README.md' not in str(exc):
            print('请按报错核对对应的 deck、HTML、风格包或路径，然后重跑。', file=sys.stderr)
        if not args.keep_temp:
            print('需要查看临时文件时，可加 --keep-temp 重跑。', file=sys.stderr)
        return 2
    for variant, result in converted['variants'].items():
        print(f'{VARIANTS[variant]} {result["errors"]} 个错误、{result["warnings"]} 个警告 → {result["pptx"]}')
    notices = dict.fromkeys(line for result in converted['variants'].values()
                            for line in (result['font_notice'] or '').splitlines())
    for notice in notices:
        print(notice, file=sys.stderr)
    if converted['exit_code']:
        print('PPTX 已写出。请按检查 JSON 修正页面，再重跑出稿。', file=sys.stderr)
        if not args.keep_temp:
            print('需要查看临时文件时，可加 --keep-temp 重跑。', file=sys.stderr)
    return converted['exit_code']


if __name__ == '__main__':
    raise SystemExit(main())
