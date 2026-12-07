from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import tempfile
import unittest
from unittest.mock import patch

from pptx import Presentation
from pptx.enum.chart import XL_TICK_LABEL_POSITION
from pptx.util import Inches, Pt

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

from _deck import InputError
from _inspect import visible_shapes
from _metrics import FONT_FILES, YAHEI, FontCatalog, FontFace, _system_faces, mac_yahei_files
from _package import NS, P, get_contract, set_contract
from _style import HAN_TEXT
from chart_html import draw_chart
from check_deck import check
from html2pptx import VARIANTS, YAHEI_FALLBACK_NOTICE, convert, publish_screenshots, stylesheet_override
from style_html import HtmlStyle


CHART_STYLE = Path(__file__).resolve().parent / 'fixtures' / 'chart-style'
A_STYLE = SCRIPTS.parent / 'styles' / 'A-年报网格'
DEFERRED = '版面以转换器的 检查-*.json 为准'


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def write_page(directory, page='p01', *, text='Sample', face='sans-serif', left='80px',
               role='number', size='32px', footer_gap='--footer-gap: 0px;', folio=False,
               bad_auto=False):
    directory.mkdir(parents=True, exist_ok=True)
    footer = ('<div class="folio" data-el="pno">'
              '<span data-auto="page-no" data-field="frame" data-role="footnote">01</span>'
              '<span data-field="mark" data-role="footnote"> / </span>'
              '<span data-auto="page-total" data-field="frame" data-role="footnote">001</span></div>'
              if folio else '')
    auto = ' data-auto="page-no"' if bad_auto else ''
    (directory / f'{page}.html').write_text(f"""<!doctype html>
<html lang="zh">
<head>
  <meta charset="utf-8">
  <style>
    body {{ margin: 0; }}
    .slide {{ width: 1920px; height: 1080px; position: relative; background: #fff; color: #141414;
              font-family: {face}; line-height: 1.2; --m-left: 72px; --grid-gutter: 140px; {footer_gap} }}
    [data-area="body"] {{ position: absolute; left: {left}; top: 150px; bottom: 100px; width: 640px; }}
    [data-area="footer"] {{ position: absolute; top: 1000px; left: 80px; width: 1760px; height: 36px; }}
    .folio {{ position: absolute; right: 0; width: 240px; text-align: right; white-space: nowrap; font-size: 24px; }}
    .copy {{ width: 100%; font-size: {size}; }}
  </style>
</head>
<body>
<main class="slide" data-page="{page}">
  <div data-layer="frame"><div data-area="footer">{footer}</div></div>
  <div data-layer="content">
    <div data-area="body">
      <div class="copy" data-el="copy" data-field="text" data-role="{role}"{auto}>{text}</div>
    </div>
  </div>
</main>
</body>
</html>
""", encoding='utf-8')


class ConversionTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.pages = self.root / 'project' / 'pages'
        self.out = self.root / 'delivered'

    def test_minimal_chart_in_both_versions(self):
        with patch.object(tempfile, 'tempdir', str(self.root)):
            result = convert(CHART_STYLE / 'samples', CHART_STYLE, self.out)
        self.assertEqual(result['exit_code'], 0)
        self.assertEqual(list(self.root.iterdir()), [self.out])
        self.assertEqual(result['variants'].keys(), VARIANTS.keys())
        for variant, item in result['variants'].items():
            with self.subTest(variant=variant):
                self.assertEqual(read(item['checks'])['errors'], [])
                deck = Presentation(item['pptx'])
                chart = next(item.shape.chart for item in visible_shapes(deck.slides[0].shapes) if item.shape.has_chart)
                self.assertEqual(chart.category_axis.tick_labels.font.size, Pt(22))
                self.assertEqual(chart.value_axis.tick_labels.font.size, Pt(22))
                self.assertEqual(check(item['pptx'])['errors'], 0)

    def test_chart_role_order_and_hidden_axes(self):
        style = HtmlStyle(CHART_STYLE)
        style.fonts = {'body': style.fonts['body'], 'footnote': style.fonts['label']}
        page = {'chart': {'kind': 'column', 'categories': ['Q1'], 'series': [{'name': 'Total', 'values': [5]}]},
                'box': [100, 100, 1000, 700]}

        def chart():
            deck = Presentation()
            return draw_chart(deck.slides.add_slide(deck.slide_layouts[6]), page, style, 'handout', 'FFFFFF', {}).chart

        for sizes, expected in (({'body': 22}, 22), ({'footnote': 17, 'body': 22}, 17),
                                ({'label': 19, 'footnote': 17, 'body': 22}, 19)):
            with self.subTest(sizes=sizes):
                style.sizes = sizes
                rendered = chart()
                self.assertEqual(rendered.category_axis.tick_labels.font.size, Pt(expected))
                self.assertEqual(rendered.value_axis.tick_labels.font.size, Pt(expected))

        for category, key in (('category_labels', 'font'), ('value_axis', 'size_role')):
            with self.subTest(category=category):
                style.chart['bar'][category][key] = 'missing'
                with self.assertRaisesRegex(InputError, '不存在的字体或字号角色'):
                    chart()
                style.chart['bar'][category]['show'] = False
        rendered = chart()
        for axis in (rendered.category_axis, rendered.value_axis):
            self.assertEqual(axis.tick_label_position, XL_TICK_LABEL_POSITION.NONE)
            self.assertIsNone(axis._element.find('c:txPr', NS))

    def test_page_numbers_follow_published_order_and_fade(self):
        deck = {'schema': 'deck/2', 'meta': {'title': 'Sample', 'report': 'Sample', 'team': 'Sample'}, 'pages': []}
        for page in ('p03', 'p02', 'p01'):
            write_page(self.pages, page, folio=True)
            item = {'id': page, 'title': '', 'blocks': [{'id': 'copy', 'role': '结论', 'text': 'Sample'}], 'notes': ''}
            if page == 'p02':
                item.update(hint='待核', hidden=True)
            deck['pages'].append(item)
        deck_file = self.root / 'deck.json'
        deck_file.write_text(json.dumps(deck, ensure_ascii=False), encoding='utf-8')
        result = convert(self.pages, CHART_STYLE, self.out, deck=deck_file)
        self.assertEqual(result['exit_code'], 0)
        for variant, ids in (('stage', ['p03', 'p01', 'p02']), ('handout', ['p03', 'p01'])):
            with self.subTest(variant=variant):
                item = result['variants'][variant]
                pages = read(item['layout'])['pages']
                self.assertEqual([p['page'] for p in pages], ids)
                for number, page in enumerate(pages, 1):
                    folio = {e['auto']: e['text']['source'] for e in page['elements'] if 'auto' in e}
                    self.assertEqual(folio, {'page-no': f'{number:02}', 'page-total': f'{len(ids):03}'})
                deck = Presentation(item['pptx'])
                self.assertEqual([slide._element.get('show') for slide in deck.slides],
                                 [None, None, '0'] if variant == 'stage' else [None, None])
                for slide in deck.slides:
                    fade = slide._element.find('p:transition/p:fade', NS)
                    self.assertEqual(fade is not None, variant == 'stage')
                report = check(item['pptx'])
                self.assertEqual(report['transitions'], len(ids) if variant == 'stage' else 0)
                self.assertEqual(report['errors'], 0)

    def test_shrink_replaces_only_old_screenshot_files(self):
        shots = self.root / 'shots'
        shots.mkdir()
        (shots / 'p03.png').mkdir()
        (shots / 'p03.png' / 'keep.txt').write_text('keep', encoding='utf-8')
        first = [self.root / name for name in ('p01.png', 'p02.png', 'p100.png', 'extra.png')]
        for path in first:
            path.write_bytes(b'old')
        publish_screenshots([{'id': path.stem, 'shot': path} for path in first], shots)
        first[0].write_bytes(b'new')
        with redirect_stdout(StringIO()) as output:
            publish_screenshots([{'id': 'p01', 'shot': first[0]}], shots)
        self.assertEqual({p.name for p in shots.iterdir()}, {'p01.png', 'p03.png', 'extra.png'})
        self.assertEqual((shots / 'p01.png').read_bytes(), b'new')
        self.assertEqual((shots / 'extra.png').read_bytes(), b'old')
        self.assertTrue((shots / 'p03.png' / 'keep.txt').is_file())
        for name in ('p02.png', 'p100.png'):
            self.assertIn(str(shots / name), output.getvalue())

    def test_failed_conversion_cleans_only_its_temp_and_can_keep_it(self):
        write_page(self.pages, bad_auto=True)
        untouched = self.root / 'h2p-v1-neighbor'
        untouched.mkdir()
        command = [sys.executable, '-B', str(SCRIPTS / 'html2pptx.py'), '--pages', str(self.pages),
                   '--style', str(CHART_STYLE), '--out', str(self.out)]
        variables = dict(os.environ, TMPDIR=str(self.root), TEMP=str(self.root), TMP=str(self.root))
        failed = subprocess.run(command, capture_output=True, text=True, encoding='utf-8', env=variables, timeout=20)
        self.assertEqual(failed.returncode, 2)
        self.assertIn('可加 --keep-temp 重跑', failed.stderr)
        self.assertEqual(list(self.root.glob('h2p-v1-*')), [untouched])
        kept = subprocess.run([*command, '--keep-temp'], capture_output=True, text=True, encoding='utf-8',
                              env=variables, timeout=20)
        self.assertEqual(kept.returncode, 2)
        temps = set(self.root.glob('h2p-v1-*')) - {untouched}
        self.assertEqual(len(temps), 1)
        self.assertIn(f'保留临时目录 {temps.pop()}', kept.stdout)

    def test_valid_html_reuses_layout_and_legacy_keeps_native_checks(self):
        write_page(self.pages, left='72px')
        item = convert(self.pages, CHART_STYLE, self.out, variant='stage')['variants']['stage']
        self.assertEqual(item['errors'], 0)
        report = check(item['pptx'])
        self.assertEqual(report['errors'], 0)
        self.assertNotIn(DEFERRED, report['conclusion'])

        deck = Presentation(item['pptx'])
        slide = deck.slides[0]
        text = next(item.shape for item in visible_shapes(slide.shapes)
                    if item.shape.has_text_frame and item.shape.text == 'Sample')
        text.left = Inches(0.2)
        edited = self.root / 'edited.pptx'
        deck.save(edited)
        report = check(edited)
        self.assertEqual(report['errors'], 0)
        self.assertIn(DEFERRED, report['conclusion'])

        root = deck.part._element
        properties = dict(get_contract(root, P))
        properties.pop('pipeline')
        set_contract(root, P, **properties)
        legacy = self.root / 'legacy.pptx'
        deck.save(legacy)
        report = check(legacy)
        self.assertTrue({'margin', 'font-size'} <= {issue['code'] for issue in report['issues']})
        self.assertNotIn(DEFERRED, report['conclusion'])

    def test_html_layout_errors_are_reused_or_deferred(self):
        write_page(self.pages, left='50px', role='body', size='30px', footer_gap='')
        item = convert(self.pages, CHART_STYLE, self.out, variant='stage')['variants']['stage']
        errors = read(item['checks'])['errors']
        self.assertTrue(any(e['check'] == 'bounds' and e['el'] == 'copy' for e in errors))
        self.assertTrue(any(e['check'] == 'bounds' and e['el'] == 'footer' and e['value']['minimum_px'] == 140 for e in errors))
        self.assertTrue(any(e['check'] == 'font-floor' and e['el'] == 'copy' for e in errors))
        report = check(item['pptx'])
        self.assertCountEqual([e['code'] for e in report['issues'] if e['severity'] == 'error'], [e['check'] for e in errors])
        self.assertNotIn(DEFERRED, report['conclusion'])

        deck = Presentation(item['pptx'])
        slide = deck.slides[0]
        props = dict(get_contract(slide._element, P))
        for field in ('layout_digest', 'layout_issues'):
            props.pop(field)
        set_contract(slide._element, P, **props)
        old = self.root / 'old-html.pptx'
        deck.save(old)
        report = check(old)
        self.assertEqual(report['errors'], 0)
        self.assertIn(DEFERRED, report['conclusion'])

    def test_pack_faces_win_over_western_fallback_and_checker_reads_native_ea(self):
        if sys.platform == 'darwin' and not mac_yahei_files():
            self.skipTest('未找到本机微软雅黑常规体和粗体，无法核对真实量字。')
        if sys.platform != 'darwin' and not FontCatalog(system=True).face(YAHEI, False):
            self.skipTest('未找到本机微软雅黑，无法核对真实量字。')
        write_page(self.pages, text='汉字', face='"Inter", "West Fallback", "Microsoft YaHei", "PingFang SC"')
        css = self.pages.parent / 'fonts.css'
        css.write_bytes((A_STYLE / 'style/fonts.css').read_bytes())
        page = self.pages / 'p01.html'
        page.write_text(page.read_text(encoding='utf-8').replace(
            '  <style>', '  <link rel="stylesheet" href="../fonts.css">\n  <style>'), encoding='utf-8')
        item = convert(self.pages, A_STYLE, self.out, variant='stage')['variants']['stage']
        self.assertEqual(item['errors'], 0)
        fonts = read(item['layout'])['pages'][0]['fonts']
        self.assertIn(('Inter', '400', 'loaded'), {(f['family'], f['weight'], f['status']) for f in fonts})
        if sys.platform == 'darwin':
            self.assertEqual({f['weight'] for f in fonts if f['family'] == YAHEI and f['status'] == 'loaded'}, {'400', '700'})
        deck = Presentation(item['pptx'])
        slide = deck.slides[0]
        runs = [r for r in slide._element.findall('.//a:r', NS) if HAN_TEXT.search(r.findtext('a:t', '', NS))]
        self.assertTrue(runs)
        for run in runs:
            ea = run.find('a:rPr/a:ea', NS)
            self.assertEqual(ea.get('typeface'), YAHEI)
            ea.set('typeface', 'West Fallback')
        self.assertEqual(check(item['pptx'])['errors'], 0)
        edited = self.root / 'wrong-font.pptx'
        deck.save(edited)
        report = check(edited)
        self.assertTrue(any('中文字体写成了西文字体' in issue['message'] for issue in report['issues']))

        write_page(self.pages, text='汉字', face='"West", "West Fallback", "另一中文字体"')
        item = convert(self.pages, A_STYLE, self.out, variant='stage')['variants']['stage']
        errors = read(item['checks'])['errors']
        self.assertEqual([(e['check'], e['value']['actual']) for e in errors],
                         [('east-asian-font', ['另一中文字体'])])

    def test_only_the_four_western_font_files_ship(self):
        skill = SCRIPTS.parent
        expected = {skill / 'fonts' / f'{family}-{weight}.ttf'
                    for family in ('Inter', 'JetBrainsMono') for weight in ('Regular', 'Bold')}
        files = {path for path in skill.rglob('*') if path.is_file()
                 and path.suffix.casefold() in FONT_FILES | {'.woff', '.woff2', '.dfont'}}
        self.assertEqual(files, expected)
        for family in ('Inter', 'JetBrains Mono'):
            for bold in (False, True):
                font = FontCatalog(expected).face(family, bold)
                self.assertIsNotNone(font)
                self.assertEqual(font.getname(), (family, 'Bold' if bold else 'Regular'))
        for metadata in (skill / 'styles').glob('*/style.json'):
            with self.subTest(metadata=metadata):
                faces = read(metadata)['font']
                self.assertTrue(all(spec['ea'] == YAHEI for spec in faces.values()))
                declared = {skill / path for spec in faces.values() for path in spec.get('file', [])}
                self.assertTrue(declared)
                self.assertLessEqual(declared, expected)

    def test_renamed_yahei_bold_is_found_after_regular(self):
        regular = self.root / 'msyh.ttc'
        bold = self.root / '中文 有空格#字重.ttc'
        faces = {
            regular: (FontFace(regular, 0, 'microsoftyahei', 'regular'),),
            bold: (FontFace(bold, 0, 'microsoftyahei', 'bold'),),
        }
        _system_faces.cache_clear()
        self.addCleanup(_system_faces.cache_clear)
        with patch('_metrics._system_font_paths', return_value=(bold, regular)), \
             patch('_metrics._face_names', side_effect=faces.__getitem__), \
             patch('_metrics._load_face', side_effect=lambda path, index: faces[path][index]):
            self.assertEqual(mac_yahei_files(), {400: regular, 700: bold})
            catalog = FontCatalog(system=True)
            self.assertEqual(catalog.face(YAHEI, False), faces[regular][0])
            self.assertEqual(catalog.face(YAHEI, True), faces[bold][0])

    @unittest.skipUnless(sys.platform == 'darwin', '只有 macOS 需要浏览器临时引用微软雅黑。')
    def test_optional_yahei_file_failure_reports_font_stack(self):
        write_page(self.pages, text='汉字', face='"Inter", "Microsoft YaHei", "PingFang SC"')
        invalid = self.root / 'broken.ttc'
        invalid.write_bytes(b'not a font')
        for paths in ({}, {400: invalid, 700: invalid}):
            with self.subTest(paths=paths), patch('html2pptx.mac_yahei_files', return_value=paths), \
                 patch('html2pptx.cdp_node', return_value=None):
                item = convert(self.pages, A_STYLE, self.out, variant='stage')['variants']['stage']
                self.assertEqual(item['errors'], 0)
                warnings = [warning for warning in read(item['checks'])['warnings']
                            if warning['check'] == 'font-measurement']
                self.assertEqual(len(warnings), 1)
                self.assertIsNone(warnings[0]['value']['browser'])
                self.assertEqual(warnings[0]['value']['powerpoint'], YAHEI)
                self.assertEqual(item['font_notice'], YAHEI_FALLBACK_NOTICE)

    def test_checker_skips_missing_chinese_ink_with_a_count(self):
        write_page(self.pages, text='35万', face='"Inter", "Microsoft YaHei", "PingFang SC"', size='80px')
        item = convert(self.pages, A_STYLE, self.out, variant='handout')['variants']['handout']
        presentation = Presentation(item['pptx'])
        root = presentation.part._element
        properties = dict(get_contract(root, P))
        properties.pop('pipeline')
        set_contract(root, P, **properties)
        old = self.root / 'legacy-with-number.pptx'
        presentation.save(old)
        with patch('_metrics._system_faces', return_value=()):
            report = check(old)
        skipped = [issue for issue in report['issues'] if issue['code'] == 'number-ink-skipped']
        self.assertEqual(report['errors'], 0)
        self.assertEqual(len(skipped), 1)
        self.assertIn('跳过 1 处', skipped[0]['message'])
        self.assertIn(YAHEI, skipped[0]['message'])

    def test_stylesheet_prefers_pack_font_then_shared_font(self):
        local = self.root / 'pack'
        shared = self.root / 'shared'
        staged = self.root / 'staged'
        for directory in (local, shared, staged):
            directory.mkdir()
        css = local / 'fonts.css'
        names = ['font-a.otf', 'font-b.otf']
        css.write_text('\n'.join(f'@font-face {{ src: url("{name}"); }}' for name in names), encoding='utf-8')
        (local / names[0]).touch()
        for name in names:
            (shared / name).touch()
        result = stylesheet_override(css, staged, shared, {}).read_text(encoding='utf-8')
        self.assertIn((local / names[0]).resolve().as_uri(), result)
        self.assertIn((shared / names[1]).as_uri(), result)
        self.assertNotIn((shared / names[0]).as_uri(), result)


if __name__ == '__main__':
    unittest.main()
