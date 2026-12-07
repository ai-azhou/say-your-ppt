"""Small CLI fixtures. Run with the target Python and -IB."""

from base64 import b64encode
from contextlib import redirect_stderr, redirect_stdout
import hashlib
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import runpy
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import unquote
from zipfile import ZipFile

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTCollection, TTFont, woff2
from lxml import html
from PIL import Image, ImageDraw, ImageFont
from PIL.PngImagePlugin import PngInfo


SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

from _common import InputError
from _font_files import CJK_HAN_LIMIT
from _style_html import chart_reference_number
import _local_fonts
import render_pages
import shoot_compare
import tokens_from_style
import validate_style_pack_v02

WORK = Path(tempfile.mkdtemp(prefix="lapian-tests-")).resolve()
PYTHON = [sys.executable, "-IB", "-X", "utf8"]
TOOLS = ("pdf_textlayer", "img_overview", "img_measure", "font_match", "tokens_from_style",
         "shoot_compare", "validate_style_pack", "validate_style_pack_v02", "make_report", "render_pages")


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    return path


def synthetic_font(path, *, family="Fixture", subfamily="Regular", han=0, flavor=None):
    cff = path.suffix == ".otf"
    postscript = f"{family}-{subfamily.replace(' ', '')}"
    builder = FontBuilder(1000, isTTF=not cff)
    builder.setupGlyphOrder([".notdef", "letter", "han"])
    builder.setupCharacterMap({ord("H"): "letter", **dict.fromkeys(range(0x4E00, 0x4E00 + han), "han")})
    pen = T2CharStringPen(500, None) if cff else TTGlyphPen(None)
    get_glyph = pen.getCharString if cff else pen.glyph
    blank = get_glyph()
    pen.moveTo((0, 0))
    pen.lineTo((320, 0))
    pen.lineTo((320, 640))
    pen.lineTo((0, 640))
    pen.closePath()
    outline = get_glyph()
    glyphs = {".notdef": blank, "letter": outline, "han": outline}
    if cff:
        builder.setupCFF(postscript, {"FullName": family, "FamilyName": family, "Weight": subfamily}, glyphs, {})
    else:
        builder.setupGlyf(glyphs)
    builder.setupHorizontalMetrics(dict.fromkeys(builder.font.getGlyphOrder(), (500, 0)))
    builder.setupHorizontalHeader(ascent=800, descent=-200)
    builder.setupNameTable({"familyName": family, "styleName": subfamily, "fullName": f"{family} {subfamily}",
                            "psName": postscript})
    builder.setupOS2()
    builder.setupPost()
    builder.font.flavor = flavor
    path.parent.mkdir(parents=True, exist_ok=True)
    builder.save(path)
    return path


def synthetic_pdf(path, flags, size=(160, 90), *, page_options="", image=True,
                  text_ops=b"BT /F0 18 Tf 20 40 Td (Ink 27) Tj ET"):
    def stream(data, fields=""):
        return f"<< /Length {len(data)} {fields} >>\nstream\n".encode("ascii") + data + b"\nendstream"

    page_ids = [5 + 2 * index for index in range(len(flags))]
    kids = " ".join(f"{index} 0 R" for index in page_ids)
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               f"<< /Type /Pages /Kids [{kids}] /Count {len(flags)} >>".encode("ascii"),
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Times-Roman >>",
               stream(bytes((10, 20, 30)), "/Type /XObject /Subtype /Image /Width 1 /Height 1 "
                                          "/ColorSpace /DeviceRGB /BitsPerComponent 8")]
    for ident, has_text in zip(page_ids, flags):
        width, height = size
        objects.append((f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {width} {height}] /Contents {ident + 1} 0 R "
                        f"/Resources << /XObject << /Picture 4 0 R >> /Font << /F0 3 0 R >> >> {page_options} >>"
                        ).encode("ascii"))
        data = f"q {width} 0 0 {height} 0 0 cm /Picture Do Q".encode("ascii") if image else b""
        if has_text:
            data += b"\n" + text_ops
        objects.append(stream(data))
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for index, entry in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf.extend(f"{index} 0 obj\n".encode("ascii") + entry + b"\nendobj\n")
    start = len(pdf)
    pdf.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode("ascii"))
    for offset in offsets[1:]:
        pdf.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    pdf.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n".encode("ascii"))
    path.write_bytes(pdf)
    return path


VALID_HTML = """<!doctype html>
<html><head><meta charset="utf-8"><link rel="stylesheet" href="../style/base.css"></head>
<body><main class="slide" data-page="p01">
<div data-layer="bg"></div>
<div data-layer="content"><div data-area="body" style="position:absolute; inset:100px">
<div class="c-block" data-el="text1">
<span data-part="text" data-field="text" data-role="body"><b>示例</b></span>
<span data-field="mark" data-role="label">→</span>
</div>
<div data-native="chart" data-el="chart1"><script type="application/json">{"kind": "column", "categories": ["A"], "series": [{"name": "S", "values": [1]}]}</script>
  <div class="preview" style="transform:translate(2px)">仅预览</div></div>
</div></div></main></body></html>"""

VALID_CSS = """:root { --measure: 400; }
html,body { margin:0; width:1920px; height:1080px; background:#FFF; }
.slide { position:relative; width:100%; height:100%; overflow:hidden; }
.c-block { background-image:radial-gradient(circle at center, #fff, #ddd);
font-weight:var(--measure); box-shadow:0 2px 3px rgba(0,0,0,.2); transform:rotate(0deg); }
.preview { transform:translate(0, 1px); }
"""


CHART_SAMPLE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<link rel="stylesheet" href="../style/fonts.css"><link rel="stylesheet" href="../style/tokens.css">
<link rel="stylesheet" href="../style/base.css"><link rel="stylesheet" href="../style/components.css">
</head><body><main class="slide" data-page="p01">
<div data-layer="bg"></div><div data-layer="decor"></div><div data-layer="frame"></div>
<div data-layer="content"><div data-area="body" style="position:absolute; inset:96px">
<div class="c-block" data-el="summary">
  <span data-part="text" data-field="text" data-role="body">Quarterly results</span>
</div>
<div data-native="chart" data-el="chart1">
  <script type="application/json">{"kind":"column","categories":["Q1","Q2","Q3"],
  "series":[{"name":"Sales","values":[1100,1400,1700]}],"reference":{"label":"Target","value":"＄１，３００.５０"}}</script>
</div>
</div></div></main></body></html>"""


def synthetic_pack(folder):
    pack = folder / "pack"
    (pack / "samples").mkdir(parents=True)
    (pack / "style").mkdir()
    (pack / "style" / "base.css").write_text(VALID_CSS, encoding="utf-8")
    (pack / "samples" / "p01.html").write_text(VALID_HTML, encoding="utf-8")
    (pack / "components.md").write_text("# 组件\n", encoding="utf-8")
    font = {"latin": "西文字体", "ea": "中文字形", "weight": "regular", "local": [],
            "original": {"guess": ["原字候选"], "status": "待核"}}
    style = {
        "schema": "style-pack/0.3", "id": "small-pack", "name": "小包", "idea": "使用黑白和留白",
        "origin": {"kind": "pulled", "from": "测试原图", "pages": 1, "made_at": "2026-12-07", "input": "images"},
        "fit": ["简报"], "avoid": ["长文"],
        "page": {"width_in": 13.333, "height_in": 7.5, "safe_margin_in": [0.5, 0.5, 0.5, 0.5],
                 "grid": {"columns": 2, "gutter_in": 0.5, "column_in": 5}, "rows_in": {"body_top": 1.8}},
        "color": {"bg": "FFFFFF", "text_1": "000000", "accent": "2222AA", "data": ["2222AA"], "paper": "FFFFFF"},
        "font": {key: font for key in ("title", "body", "number", "label")},
        "fallback": {"西文字体": {"mac": "西文备选一", "win": "西文备选二"},
                     "中文字形": {"mac": "中文备选一", "win": "中文备选二"}},
        "size_pt": {"body": 18}, "cap_px": {"body": 26}, "floor_pt": {"body": 14},
        "line_height": {"body": {"value": 1.2, "unit": "factor"}}, "shape": {"radius_in": 0},
        "chart": {"bar": {"series_colors": ["accent", "data_1"], "gap_width_pct": 250,
                          "gridlines": {"show": True, "color": "paper", "pt": 1},
                          "value_labels": {"show": True, "font": "number", "size_role": "body"}, "from_pages": []}},
        "motif": [{"what": "栏线", "where": "正文", "how": "灰色"}], "semantics": {"paper": "正文底色"},
        "rules": ["对齐左边"], "motion": {"allowed": ["出现"]},
        "components": [{"name": "block", "class": "c-block", "what_for": "短文字", "usage": "无",
                        "parts": [{"name": "text", "what": "正文", "width_px": 640, "width_from": "左栏",
                                   "chars_per_line": 15}], "repeat": "独立使用", "grows": "从一行长成两行",
                        "capacity": {"max": 2, "comfortable": 1, "unit": "行"}, "from_pages": [1],
                        "native_notes": "一个文本框", "css": True}],
        "samples": [{"file": "samples/p01.html", "from_pages": [1], "hint": ["数字"],
                     "what_for": "起点", "components": ["block"], "usage": "无", "fidelity": "照用"}],
        "conflicts": [],
        "checks": {"roles_confirmed_by_user": False, "text_layer": {"has_text_layer": False, "method": "测试像素图"},
                   "contrast": [{"foreground": "text_1", "background": "paper", "ratio": 21}],
                   "min_font_pt": {"measured": 18, "role": "body", "floor": 14}},
    }
    style["provenance"] = {key: "designed" for key in style if key != "schema"}
    style["provenance"]["cap_px"] = "measured:p01 [20,20,86,30] 行投影"
    style["provenance"]["size_pt"] = "converted:p01 字高除以候选字高比并换成磅"
    write_json(pack / "style.json", style)
    note = {"n": 1, "type": "正文", "hint": ["数字"], "same_as": None,
            "layers": {"bg": "白色", "decor": "无", "frame": "无", "content": "一个场景"},
            "fidelity": "照用", "components": ["block"], "fill": "少于 15 字", "sample": "samples/p01.html",
            "usage_original": "Use <one> line", "usage_zh": "用一行", "notes": ""}
    pages = write_json(folder / "pages.json", [note])
    return pack, style, pages


def use_v02_schema(style):
    style.update({
        "schema": "style-pack/0.2",
        "color": {**dict.fromkeys(validate_style_pack_v02.COLOR_ROLES, "FFFFFF"),
                  "text_1": "000000", "data": ["2222AA"]},
        "size_pt": dict.fromkeys(validate_style_pack_v02.SIZE_ROLES, 28),
        "floor_pt": {"body": 18, "title": 28, "footnote": 10},
        "pages": dict.fromkeys(validate_style_pack_v02.PAGE_ROLES, {
            "recipe": "在左上方排字", "capacity": {"max": 1, "comfortable": 1},
            "sample_slide": 1, "layout_name": "空白", "safe_box_in": [1, 1, 4, 4], "fidelity": "照用",
        }),
        "provenance": dict.fromkeys(validate_style_pack_v02.PROVENANCE_FIELDS, "designed"),
    })
    style["checks"]["contrast"][0]["background"] = "bg"


class ToolTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(prefix=f"{self._testMethodName}-", dir=WORK))

    def cli(self, tool, *args, code=0, help_text=False, plain=False):
        script = tool if isinstance(tool, Path) else SCRIPTS / f"{tool}.py"
        argv = [*PYTHON, str(script), *map(str, args)]
        with subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8") as process:
            with (WORK / "processes.jsonl").open("a", encoding="utf-8") as log:
                log.write(json.dumps({"tool": str(tool), "pid": process.pid}) + "\n")
            try:
                stdout, stderr = process.communicate(timeout=70)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
                self.fail(f"{tool} timed out (PID {process.pid})")
        self.assertEqual(process.returncode, code, f"{tool}\n{stdout}\n{stderr}")
        if help_text:
            self.assertIn("usage:", stdout)
            return None
        if plain:
            return stdout, stderr
        return json.loads(stdout)

    def chart_pack(self):
        pack, style, pages = synthetic_pack(self.folder)
        style["font"] = {role: {**spec, "latin": "sans-serif", "ea": "sans-serif"}
                         for role, spec in style["font"].items()}
        style["size_pt"]["body"] = 20
        style["chart"]["bar"].update({
            "legend": {"show": False},
            "reference": {"color": "text_2", "pt": 1.5, "dash": "虚线",
                          "label": {"position": "上方", "color": "text_3", "font": "label",
                                    "size_role": "body", "pt": 19}},
        })
        write_json(pack / "style.json", style)
        (pack / "samples/p01.html").write_text(CHART_SAMPLE, encoding="utf-8")
        (pack / "style/components.css").write_text(
            ".c-block { position:absolute; left:32px; top:32px; width:960px; }\n"
            '[data-native="chart"] { position:absolute; left:32px; top:180px; width:1150px; height:400px; }\n',
            encoding="utf-8")
        self.cli("tokens_from_style", pack, pack / "style", plain=True)
        return pack, style, pages

    def cli_with_mocks(self, tool, *args, code=0):
        argv = [str(SCRIPTS / f"{tool}.py"), *map(str, args)]
        output = StringIO()
        with patch.object(sys, "argv", argv), patch.object(sys, "path", sys.path[:]), redirect_stdout(output):
            with self.assertRaises(SystemExit) as exited:
                runpy.run_path(argv[0], run_name="__main__")
        self.assertEqual(exited.exception.code, code, output.getvalue())
        return json.loads(output.getvalue())

    def test_help(self):
        for tool in TOOLS:
            with self.subTest(tool=tool):
                self.cli(tool, "--help", help_text=True)

    def test_pdf_textlayer(self):
        only_image = synthetic_pdf(self.folder / "image.pdf", [False])
        mixed = synthetic_pdf(self.folder / "mixed.pdf", [False, True])
        blank = synthetic_pdf(self.folder / "blank.pdf", [False], image=False)
        empty = self.cli("pdf_textlayer", only_image)
        result = self.cli("pdf_textlayer", mixed)
        self.assertEqual(empty["conclusion"], "只有图")
        self.assertEqual(result["conclusion"], "混合")
        self.assertEqual(result["text_pages"], [2])
        self.assertEqual(result["image_only_pages"], [1])
        self.assertEqual(result["no_text_pages"], [1])
        self.assertEqual([page["conclusion"] for page in result["pages"]], ["只有图", "有文字层"])
        self.assertEqual([(r["characters"], r["image_objects"]) for r in result["pages"]], [(0, 1), (5, 1)])
        no_image = self.cli("pdf_textlayer", blank)
        self.assertEqual(no_image["conclusion"], "无可提取文字")
        self.assertEqual(no_image["no_text_pages"], [1])
        self.assertEqual(no_image["image_only_pages"], [])

    def test_pdf_text_dump_with_rotated_crop_and_styled_text(self):
        source = synthetic_pdf(self.folder / "原稿.pdf", [True, False], page_options="/CropBox [8 4 152 84] /Rotate 90",
                               text_ops=b"BT /F0 18 Tf 20 40 Td .2 .4 .8 rg (Ink 27) Tj ET\n"
                                        b"BT /F0 1 Tf 12 0 0 12 20 18 Tm .6 .2 .3 RG 1 Tr (Other) Tj ET")
        target = self.folder / "取字" / "逐页.json"
        result = self.cli("pdf_textlayer", source, "--dump", target)
        self.assertEqual(result["dump"], str(target))
        self.assertNotIn("segments", result["pages"][0])
        dump = json.loads(target.read_text(encoding="utf-8"))
        self.assertEqual(dump["coordinate_width_px"], 1920)
        text, image = dump["pages"]
        self.assertEqual(text["page_size_pt"], [80, 144])
        self.assertEqual(text["page_height_px"], 3456)
        self.assertEqual(image["conclusion"], "只有图")
        self.assertEqual(image["segments"], [])
        segments = {segment["text"]: segment for segment in text["segments"]}
        self.assertEqual(set(segments), {"Ink 27", "Other"})
        first, second = segments["Ink 27"], segments["Other"]
        self.assertEqual((first["text"], first["size_pt"], first["size_px"], first["color"]), ("Ink 27", 18, 432, "3366CC"))
        self.assertTrue(first["font"])
        self.assertEqual((second["text"], second["size_pt"], second["size_px"], second["color"]), ("Other", 12, 288, "99334D"))
        x, y, width, height = first["box_px"]
        self.assertTrue(800 < x < 900 and 280 < y < 320, first)
        self.assertGreater(height, width)
        original = source.read_bytes()
        self.cli("pdf_textlayer", source, "--dump", source, code=2)
        self.assertEqual(source.read_bytes(), original)

    def test_overview_images(self):
        images = self.folder / "images"
        images.mkdir()
        colors = Image.new("RGB", (160, 90))
        pen = ImageDraw.Draw(colors)
        pen.rectangle((0, 0, 79, 89), fill="#102030")
        pen.rectangle((80, 0, 131, 89), fill="#122232")
        pen.rectangle((132, 0, 159, 89), fill="#142434")
        colors.save(images / "slide-07.png")
        for i in range(8, 17):
            Image.new("RGB", (16, 9), "#ABCDEF").save(images / f"slide-{i}.png")
        result = self.cli("img_overview", images, "--out", self.folder / "out")
        self.assertEqual([item["page"] for item in result["pages"]], list(range(7, 17)))
        self.assertEqual(len(result["contact_sheets"]), 2)
        with Image.open(result["contact_sheets"][0]) as contact, Image.open(result["pages"][0]["image"]) as page:
            self.assertEqual(contact.size, (1200, 768))
            self.assertEqual(page.size, (1920, 1080))
        colors = result["pages"][0]["colors"]
        self.assertEqual(colors[0]["hex"], "102030")
        self.assertGreater(colors[0]["fraction"], 0.79)
        self.assertIn("142434", [color["hex"] for color in colors])

    def test_overview_pdf(self):
        source = synthetic_pdf(self.folder / "fixture.pdf", [False])
        result = self.cli("img_overview", source, "--out", self.folder / "out")
        self.assertEqual(result["pages"][0]["image_region"], [0, 0, 1920, 1080])
        self.assertEqual(result["pages"][0]["colors"][0]["hex"], "0A141E")

    def test_render_pdf_normalizes_rounding(self):
        source = synthetic_pdf(self.folder / "fixture.pdf", [False], size=(160, 90.04))
        out = self.folder / "out"
        result = self.cli("render_pages", source, "--out", out)
        self.assertEqual(result, json.loads((out / "render.json").read_text(encoding="utf-8")))
        self.assertEqual(result["pages"][0]["raw_size_px"], [1920, 1081])
        self.assertEqual(result["pages"][0]["image_region"], [0, 0, 1920, 1080])
        self.assertFalse((out / "overlay").exists())
        with Image.open(out / result["pages"][0]["image"]) as slide:
            self.assertEqual(slide.size, (1920, 1080))
            self.assertEqual(slide.getpixel((0, 0)), (10, 20, 30))

    def test_render_keep_temp_and_default_cleanup(self):
        pdf = synthetic_pdf(self.folder / "fixture.pdf", [False])
        pptx = self.folder / "fixture.pptx"
        with ZipFile(pptx, "w") as archive:
            archive.writestr("[Content_Types].xml", b"<Types/>")
        structure = write_json(self.folder / "structure.json", {
            "schema": "ppt-lapian/structure/0.1", "file": pptx.name,
            "sha256": hashlib.sha256(pptx.read_bytes()).hexdigest(),
            "size_in": {"width": 160 / 72, "height": 90 / 72},
            "slides": [{"index": 1, "hidden": False, "show_master_shapes": False, "shapes": []}],
        })
        stub = self.folder / "renderer.py"
        stub.write_text("import sys\nfrom pathlib import Path\n"
                        "out = Path(sys.argv[sys.argv.index('--outdir') + 1])\n"
                        f"(out / 'fixture.pdf').write_bytes(Path({str(pdf)!r}).read_bytes())\n", encoding="utf-8")
        real_popen = subprocess.Popen

        def run_stub(command, **kwargs):
            index = command.index(str(Path(sys.executable).resolve()))
            return real_popen([*command[:index], *PYTHON, str(stub), *command[index + 1:]], **kwargs)

        for keep in (True, False):
            output = self.folder / ("retained" if keep else "cleaned")
            flags = ["--keep-temp"] if keep else []
            with patch.object(subprocess, "Popen", side_effect=run_stub):
                result = self.cli_with_mocks("render_pages", pptx, "--structure", structure,
                                             "--soffice", sys.executable, "--out", output, "--width", 320, *flags)
            self.assertEqual(result["pages"][0]["raw_size_px"], [320, 180])
            self.assertTrue((output / "overlay/01.png").is_file())
            log = [json.loads(line) for line in Path(result["process_log"]).read_text(encoding="utf-8").splitlines()]
            self.assertEqual([entry["event"] for entry in log], ["start", "exit"])
            self.assertEqual(log[0]["pid"], log[1]["pid"])
            if keep:
                self.assertTrue(Path(result["temporary"]["profile"]).is_dir())
                self.assertTrue(Path(result["temporary"]["pdf"]).is_file())
            else:
                self.assertNotIn("temporary", result)
                self.assertFalse(Path(log[0]["temp_dir"]).exists())

    def test_render_without_converter_gives_two_user_paths(self):
        for suffix in (".pptx", ".potx"):
            source = self.folder / f"原件{suffix}"
            source.touch()
            output = self.folder / "out"
            with patch.object(sys, "platform", "linux"), patch("shutil.which", return_value=None):
                error = self.cli_with_mocks("render_pages", source, "--out", output, "--keep-temp", code=2)["error"]
            for phrase in ("另存为或导出为 PDF", "用该 PDF 重跑", "read_pptx.py", "没有逐页图、没做并排比"):
                self.assertIn(phrase, error)
            self.assertFalse(output.exists())

    def test_converter_discovery_in_windows_install_directories(self):
        for variable in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "LOCALAPPDATA"):
            root = self.folder / variable
            location = root / "Programs" if variable == "LOCALAPPDATA" else root
            program = location / render_pages.CONVERTER_DIR / "program"
            program.mkdir(parents=True)
            gui = program / "soffice.exe"
            gui.touch()
            with patch.object(sys, "platform", "win32"), patch.dict(os.environ, {variable: str(root)}, clear=True), \
                    patch("shutil.which", return_value=None), patch("os.access", return_value=True):
                self.assertEqual(render_pages.soffice_path(None), str(gui.resolve()))
                console = program / "soffice.com"
                console.touch()
                self.assertEqual(render_pages.soffice_path(None), str(console.resolve()))

    def test_measure_projections_components_and_lines(self):
        path = self.folder / "p07.png"
        image = Image.new("RGB", (30, 20), "white")
        draw = ImageDraw.Draw(image)
        draw.rectangle((2, 2, 7, 5), fill="#14283C")
        draw.rectangle((11, 10, 25, 10), fill="#14283C")
        draw.rectangle((20, 13, 20, 18), fill="#14283C")
        image.save(path)
        sample = self.cli("img_measure", "sample", path, "--region", "2,2,6,4")["results"][0]
        self.assertEqual(sample["colors"], [{"hex": "14283C", "pixels": 24, "fraction": 1.0}])
        self.assertEqual((sample["page"], sample["method"], sample["region"]), (7, "sample", [2, 2, 6, 4]))
        self.assertTrue(sample["provenance"].startswith("measured:p07"))
        for command, expected in (("rows", [2, 6]), ("cols", [2, 8])):
            result = self.cli("img_measure", command, path, "--region", "0,0,9,8",
                              "--color", "14283C")["results"][0]
            first = result["segments"][0]
            self.assertEqual([first["start"], first["end"]], expected)
            self.assertEqual(first["box"], [2, 2, 6, 4])
        boxes = self.cli("img_measure", "boxes", path, "--color", "13283C", "--tol", 1)["results"][0]["boxes"]
        self.assertEqual([box["match_pixels"] for box in boxes], [24, 15, 6])
        lines = self.cli("img_measure", "lines", path, "--color", "14283C",
                         "--min-length", 6, "--max-thickness", 1)["results"][0]["lines"]
        self.assertEqual([(item["orientation"], item["box"]) for item in lines],
                         [("horizontal", [11, 10, 15, 1]), ("vertical", [20, 13, 1, 6])])
        empty = self.cli("img_measure", "sample", path, "--color", "EE22DD")["results"][0]
        self.assertEqual(empty["colors"], [])
        brief = self.cli("img_measure", "--brief", "sample", path, "--region", "2,2,6,4", "--region", "11,10,15,1")
        self.assertEqual(brief, {"page": 7, "method": "sample", "results": [
            {"region": [2, 2, 6, 4], "match_pixels": 24, "colors": [["14283C", 24, 1.0]]},
            {"region": [11, 10, 15, 1], "match_pixels": 15, "colors": [["14283C", 15, 1.0]]},
        ]})
        brief = self.cli("img_measure", "rows", path, "--brief", "--region", "0,0,9,8", "--color", "14283C")
        self.assertEqual(brief["results"][0]["segments"], [[2, 2, 6, 4]])

    def test_font_list_and_match(self):
        bundled = getattr(ImageFont.load_default(), "font_bytes", None)
        if not bundled:
            self.skipTest("图像库未提供内置的可缩放字体样例")
        face = self.folder / "样例字体.ttf"
        face.write_bytes(bundled)
        fonts = self.cli("font_match", "list", face, "--glyphs")["faces"]
        self.assertIn("U+0048", fonts[0]["glyphs"])
        self.assertGreater(fonts[0]["cap_ratio"], 0.3)
        index = 0

        source, sheet = self.folder / "p01.png", self.folder / "matched.png"
        font = ImageFont.truetype(str(face), 40, index=index)
        metrics = self.cli("font_match", "list", f"{face}::{index}", "--size-px", 40, "--line-height", 56)["faces"][0]
        ascent, descent = font.getmetrics()
        top, bottom = font.getbbox("H", anchor="ls")[1::2]
        self.assertEqual((metrics["ascent_px"], metrics["descent_px"]), (ascent, descent))
        self.assertEqual(metrics["cap_height_px"], bottom - top)
        self.assertAlmostEqual(metrics["cap_top_from_line_top_px"], ascent + (56 - ascent - descent) / 2 + top)
        image = Image.new("L", (300, 70))
        ImageDraw.Draw(image).text((10, 0), "HH", font=font, fill=255)
        left, top, right, bottom = image.getbbox()
        clip = image.crop((left, top, right, bottom))
        Image.eval(clip, lambda value: 255 - value).save(source)
        results = self.cli("font_match", "match", f"{face}::{index}", "--text", "HH",
                           "--ref-cap", clip.height, "--ref-width", clip.width, "--image", source,
                           "--region", f"0,0,{clip.width},{clip.height}", "--out", sheet)
        self.assertEqual(results["ranked"][0]["index"], index)
        self.assertLess(abs(results["ranked"][0]["width_difference_percent"]), 6)
        with Image.open(sheet) as comparison:
            self.assertGreater(comparison.height, 2 * clip.height)
            crop_info = json.loads(comparison.info["lapian_reference"])
            self.assertEqual(crop_info["image_size"], list(clip.size))
            self.assertEqual(crop_info["tile"][2:], list(clip.size))

    def test_shoot_compare(self):
        try:
            browser = shoot_compare.find_browser(None)
        except InputError as exc:
            self.skipTest(str(exc))
        pack, style, _ = synthetic_pack(self.folder)
        assets = pack / "assets"
        assets.mkdir()
        Image.new("RGB", (48, 36), "#6543A2").save(assets / "色 块.png")
        sample = pack / "samples/p01.html"
        sample.write_text(VALID_HTML.replace("</body>", '''<img class="swatch" src="../assets/色%20块.png">
<script>document.querySelector(".swatch").style.display = "none";</script></body>'''), encoding="utf-8")
        original_sample = sample.read_bytes()
        (pack / "style/base.css").write_text('@import "extra.css";\n' + VALID_CSS, encoding="utf-8")
        (pack / "style/extra.css").write_text(
            ".swatch { position:absolute; left:800px; top:700px; width:48px; height:36px; }", encoding="utf-8")
        style["samples"].insert(0, {"file": "samples/p02.html", "from_pages": [2]})
        style["samples"].append({"file": "../p03.html"})
        write_json(pack / "style.json", style)
        original_dir = self.folder / "originals"
        original_dir.mkdir()
        original = Image.new("RGB", (96, 54), "white")
        ImageDraw.Draw(original).rectangle((0, 0, 31, 53), fill="#CC3344")
        original.save(original_dir / "slide-01.png")
        original.save(original_dir / "slide-02.png")
        original.save(original_dir / "p02.png")
        out = self.folder / "compare"
        result = self.cli("shoot_compare", pack, original_dir, "--out", out, "--browser", browser, "p01")
        missing = self.cli("shoot_compare", pack, original_dir, "--out", out, "p02", code=2)
        self.assertIn("p02.html", missing["error"])
        self.assertEqual(result, json.loads((out / "numbers.json").read_text(encoding="utf-8")))
        page = result["pages"][0]
        self.assertTrue(0.25 < page["large_difference_fraction"] < 0.48)
        self.assertGreater(page["mean_abs_rgb"], 25)
        self.assertEqual(set(page["panels"]), {"sample", "original", "overlay", "difference"})
        with Image.open(page["shot"]) as shot:
            self.assertEqual(shot.size, (1920, 1080))
            self.assertEqual(shot.getpixel((805, 706))[:3], (101, 67, 162))
        self.assertEqual(sample.read_bytes(), original_sample)
        process = page["process"]
        self.assertFalse(Path(process["profile"]).exists())
        self.assertNotIn("temporary", result)
        log = [json.loads(line) for line in Path(result["process_log"]).read_text(encoding="utf-8").splitlines()]
        self.assertEqual([(event["event"], event["pid"]) for event in log],
                         [("start", process["pid"]), ("exit", process["pid"])])

        stdout, stderr = self.cli("shoot_compare", pack, original_dir, "--out", self.folder / "kept",
                                  "--browser", browser, "--keep-temp", "p01", plain=True)
        retained = json.loads(stdout)
        profile, = retained["temporary"]
        self.assertEqual(profile, retained["pages"][0]["process"]["profile"])
        self.assertIn(f"保留浏览器配置目录 {profile}", stderr)
        self.assertTrue((Path(profile) / "screenshot.png").is_file())

    def test_shoot_cleans_its_profile_when_browser_fails_to_start(self):
        pack, _, _ = synthetic_pack(self.folder)
        originals = self.folder / "originals"
        originals.mkdir()
        Image.new("RGB", (160, 90), "white").save(originals / "p01.png")
        other = self.folder / "lapian-browser-other"
        other.mkdir()
        note = other / "保留.txt"
        note.write_text("另一轮的文件", encoding="utf-8")
        out = self.folder / "compare"
        with (patch.object(tempfile, "tempdir", str(self.folder)),
              patch.object(subprocess, "Popen", side_effect=OSError("模拟浏览器启动失败"))):
            result = self.cli_with_mocks("shoot_compare", pack, originals, "--browser", sys.executable,
                                         "--out", out, code=1)
        self.assertIn("模拟浏览器启动失败", result["errors"][0]["message"])
        event = json.loads(Path(result["process_log"]).read_text(encoding="utf-8"))
        self.assertEqual(event["event"], "start_error")
        self.assertFalse(Path(event["profile"]).exists())
        self.assertEqual(note.read_text(encoding="utf-8"), "另一轮的文件")

    def test_shoot_checks_every_selected_page_before_finding_a_browser(self):
        pack, style, _ = synthetic_pack(self.folder)
        style["samples"].append({"file": "samples/p02.html"})
        write_json(pack / "style.json", style)
        sample = pack / "samples/p02.html"
        sample.write_text(VALID_HTML.replace('data-page="p01"', 'data-page="p02"').replace(
            "仅预览", '<img src="https://example.invalid/p.png">'), encoding="utf-8")
        originals = self.folder / "原图"
        originals.mkdir()
        out = self.folder / "比图"
        result = self.cli("shoot_compare", pack, originals, "p01", "p02", "--out", out,
                          "--browser", self.folder / "不存在的浏览器", code=2)
        message = result["error"]
        for phrase in ("p02 samples/p02.html:", "img src", "网络资源", "p.png"):
            self.assertIn(phrase, message)
        self.assertFalse(out.exists())
        validation = self.cli("validate_style_pack", pack, code=1)
        self.assertIn("https://example.invalid/p.png",
                      [issue.get("value") for issue in validation["errors"] if issue["code"] == "html.resource"])

    def test_shoot_checks_inline_and_imported_resource_paths(self):
        pack, _, _ = synthetic_pack(self.folder)
        originals = self.folder / "originals"
        originals.mkdir()
        browser = self.folder / "missing"
        (self.folder / "outside.png").touch()
        sample = pack / "samples/p01.html"

        for markup, location in (('<link rel="icon" href="//example.invalid/p.png">', "link href"),
                                 ('<img src="../../outside.png">', "img src"),
                                 ('<style>img { background-image:url(../../outside.png); }</style>', "img background-image"),
                                 ('<img style="background-image: url(../../outside.png)">', "img background-image")):
            with self.subTest(markup=markup):
                sample.write_text(VALID_HTML.replace("</head>", markup + "</head>"), encoding="utf-8")
                result = self.cli("shoot_compare", pack, originals, "--browser", browser, code=2)
                self.assertIn("p01 samples/p01.html:", result["error"])
                self.assertIn(location, result["error"])

        sample.write_text(VALID_HTML, encoding="utf-8")
        (pack / "style/base.css").write_text('@IMPORT "more.css" screen;\n' + VALID_CSS, encoding="utf-8")
        nested = pack / "style/more.css"
        for stylesheet, location in ((r'@import url("https://example.invalid/nested.css");', "@import"),
                                     (r'.preview { background: u\72l("%2E%2E/%2e%2e/outside.png"); }', "background"),
                                     (r'img { background: image-set("../../outside.png" 1x); }', "background"),
                                     (r'@import "data:text/css,div%7Bcolor:red%7D";', "@import")):
            with self.subTest(stylesheet=stylesheet):
                nested.write_text("/* test */\n" + stylesheet, encoding="utf-8")
                result = self.cli("shoot_compare", pack, originals, "--browser", browser, code=2)
                self.assertIn("p01 style/more.css:2", result["error"])
                self.assertIn(location, result["error"])

    def test_shoot_rejects_symlink_escape_and_resolves_css_from_its_url(self):
        pack, _, _ = synthetic_pack(self.folder)
        outside = self.folder / "outside.png"
        outside.touch()
        sample = pack / "samples/p01.html"
        sample.write_text(VALID_HTML.replace("</body>", '<img src="../outside.png"></body>'), encoding="utf-8")
        try:
            (pack / "outside.png").symlink_to(outside)
        except OSError:
            self.skipTest("当前文件系统或账号无法创建符号链接")
        with self.assertRaisesRegex(InputError, "p01 samples/p01.html:.*越出风格包"):
            shoot_compare.stage_html(pack, 1, sample, self.folder)

        css = pack / "deeper/css/local.css"
        css.parent.mkdir(parents=True)
        (pack / "other.png").touch()
        css.write_text("img { background: url('../../other.png'); }", encoding="utf-8")
        (pack / "style/alias.css").symlink_to(css)
        sample.write_text(VALID_HTML.replace("base.css", "alias.css"), encoding="utf-8")
        with self.assertRaisesRegex(InputError, "p01 style/alias.css:1.*越出风格包"):
            shoot_compare.stage_html(pack, 1, sample, self.folder)

    def test_shoot_stages_a_copy_with_csp_before_the_local_base(self):
        pack, _, _ = synthetic_pack(self.folder)
        sample = pack / "samples/p01.html"
        original = sample.read_bytes()
        staged = shoot_compare.stage_html(pack, 1, sample, self.folder)
        self.assertNotEqual(staged, sample)
        self.assertEqual(sample.read_bytes(), original)
        parser = html.HTMLParser(encoding="utf-8")
        head = html.fromstring(staged.read_bytes(), parser=parser).find("head")
        self.assertEqual(head[0].get("charset"), "utf-8")
        self.assertEqual(head[1].get("http-equiv"), "Content-Security-Policy")
        policy = head[1].get("content")
        for directive in ("default-src 'none'", "style-src 'unsafe-inline' file:", "base-uri file:"):
            self.assertIn(directive, policy)
        self.assertEqual(head[2].get("href"), sample.parent.as_uri() + "/")

    def test_browser_prefers_explicit_then_environment(self):
        fallback = self.folder / "configured"
        fallback.touch()
        with patch.dict(os.environ, {"HTML2PPTX_BROWSER": str(fallback)}, clear=True), patch("os.access", return_value=True):
            self.assertEqual(shoot_compare.find_browser(sys.executable), Path(sys.executable).resolve())
            self.assertEqual(shoot_compare.find_browser(None), fallback.resolve())
            with self.assertRaisesRegex(InputError, "--browser"):
                shoot_compare.find_browser(str(self.folder / "missing"))
        with patch.dict(os.environ, {"HTML2PPTX_BROWSER": str(self.folder / "missing")}, clear=True):
            with self.assertRaisesRegex(InputError, "HTML2PPTX_BROWSER"):
                shoot_compare.find_browser(None)

    def test_browser_discovers_newest_platform_cache_and_flat_fallback(self):
        platforms = (("Windows", "AMD64", "win64", ".exe"), ("Linux", "aarch64", "linux-arm64", ""),
                     ("Darwin", "arm64", "mac-arm64", ""), ("Darwin", "x86_64", "mac-x64", ""))
        for system, machine, platform_suffix, extension in platforms:
            with self.subTest(platform=platform_suffix):
                home = self.folder / platform_suffix
                cache = home / ".cache/html2pptx/chrome-headless-shell"
                binary = f"chrome-headless-shell{extension}"
                old = cache / "2.9.0.0" / binary
                newest = cache / "2.10.0.0" / f"chrome-headless-shell-{platform_suffix}" / binary
                invalid = cache / "99.0.0.0-extra" / binary
                for candidate in (old, newest, invalid):
                    candidate.parent.mkdir(parents=True)
                    candidate.touch()
                with (patch.object(Path, "home", return_value=home), patch.dict(os.environ, {}, clear=True),
                      patch("platform.system", return_value=system), patch("platform.machine", return_value=machine),
                      patch("shutil.which", return_value=None), patch("os.access", side_effect=lambda path, _: path.is_relative_to(home))):
                    self.assertEqual(shoot_compare.find_browser(None), newest.resolve())
                    newest.unlink()
                    self.assertEqual(shoot_compare.find_browser(None), old.resolve())

    def test_archived_validation_command_uses_v02_schema(self):
        pack, style, _ = synthetic_pack(self.folder)
        structure = write_json(self.folder / "structure.json", {
            "schema": "ppt-lapian/structure/0.1", "layouts": [],
            "slides": [{"index": 1, "layout_part": "layout.xml", "layout_name": "空白"}],
        })
        out = self.folder / "验证"
        result = self.cli("validate_style_pack_v02", pack, "--structure", structure, "--out", out / "current", code=1)
        self.assertIn({"field": "schema", "message": "应为 style-pack/0.2"}, result["errors"])

        use_v02_schema(style)
        write_json(pack / "style.json", style)
        result = self.cli("validate_style_pack_v02", pack, "--structure", structure, "--out", out / "old", "--stage")
        self.assertTrue(result["ok"])
        self.assertTrue(result["stage_floor"])
        self.assertEqual(result, json.loads((out / "old/validation.json").read_text(encoding="utf-8")))

        synthetic_font(pack / "fonts/Legacy.ttf", han=CJK_HAN_LIMIT + 1)
        (pack / "fonts/broken.woff2").write_bytes(b"invalid font")
        result = self.cli("validate_style_pack_v02", pack, "--structure", structure, "--stage", code=1)
        self.assertEqual([issue["code"] for issue in result["errors"]], ["font.cjk"])
        self.assertEqual([issue["code"] for issue in result["warnings"]], ["font.unreadable"])

    def test_validator_valid_and_custom_vocab(self):
        pack, style, pages = synthetic_pack(self.folder)
        official = SCRIPTS.parent / "references" / "HTML页面约定.md"
        for options in ([], ["--vocab", official]):
            result = self.cli("validate_style_pack", pack, "--pages", pages, *options)
            self.assertEqual((result["errors"], result["warnings"]), ([], []))
            self.assertEqual(result["sample_html_checked"], 1)
        style["samples"][0]["hint"] = ["额外关系"]
        write_json(pack / "style.json", style)
        bad = self.cli("validate_style_pack", pack, code=1)
        self.assertIn("hint.unknown", {issue["code"] for issue in bad["errors"]})
        vocab = self.folder / "约定.md"
        vocab.write_text("## 六之一、排法提示词表\n\n| 页面功能 | 待核 |\n"
                         "| 内容关系 | 额外关系（甲、乙） |\n\n## 七、更多\n| 内容关系 | 旁项 |\n",
                         encoding="utf-8")
        result = self.cli("validate_style_pack", pack, "--vocab", vocab)
        self.assertEqual(result["vocabulary"], ["待核", "额外关系"])

    def test_validator_requires_manifest_and_css_fonts_in_style_fonts(self):
        pack, style, _ = synthetic_pack(self.folder)
        legacy = pack / "fonts"
        legacy.mkdir()
        source = synthetic_font(legacy / "试排 字体.ttf")
        body = style["font"]["body"] = {**style["font"]["body"], "file": ["fonts/试排 字体.ttf"]}
        write_json(pack / "style.json", style)
        sheet = pack / "style/fonts.css"
        sheet.write_text('@font-face { font-family:"Fixture"; src:url("../fonts/试排%20字体.ttf"); }\n', encoding="utf-8")
        invalid = self.cli("validate_style_pack", pack, code=1)
        errors = {issue["path"].replace("\\", "/"): issue for issue in invalid["errors"]}
        for path in ("style.json:font.body.file.0", "style/fonts.css"):
            self.assertIn("style/fonts/", errors[path]["message"])
        self.assertEqual(errors["style/fonts.css"]["line"], 1)

        font_dir = pack / "style/fonts"
        font_dir.mkdir()
        source.rename(font_dir / source.name)
        body["file"] = ["style/fonts/试排 字体.ttf"]
        write_json(pack / "style.json", style)
        sheet.write_text('@import url("font-faces.css");\n', encoding="utf-8")
        imported = pack / "style/font-faces.css"
        imported.write_text('@font-face { font-family:"Fixture"; src:url("fonts/试排%20字体.ttf"), local("Baskerville"); }',
                            encoding="utf-8")
        self.assertEqual(self.cli("validate_style_pack", pack)["errors"], [])
        synthetic_font(source)
        imported.write_text('@font-face { font-family:"Fixture"; src:url("../fonts/试排%20字体.ttf"); }', encoding="utf-8")
        issue, = self.cli("validate_style_pack", pack, code=1)["errors"]
        self.assertEqual(issue["path"].replace("\\", "/"), "style/font-faces.css")
        self.assertIn("style/fonts/", issue["message"])

    def test_validator_accepts_western_font_with_sparse_han(self):
        pack, _, _ = synthetic_pack(self.folder)
        synthetic_font(pack / "style/fonts/Latin.ttf")
        synthetic_font(pack / "style/fonts/Sparse.ttf", han=CJK_HAN_LIMIT)
        result = self.cli("validate_style_pack", pack)
        self.assertEqual((result["errors"], result["warnings"]), ([], []))

    def test_validator_checks_cjk_in_pack_declarations_and_imported_css(self):
        pack, style, _ = synthetic_pack(self.folder)
        sources = ("style/fonts/Unlisted.ttf", "style/fonts/Manifest", "style/fonts/From CSS", "assets/Stray.TTF")
        for reference in sources:
            synthetic_font(pack / reference, han=CJK_HAN_LIMIT + 1)
        style["font"]["body"] = {**style["font"]["body"], "file": ["fonts/Manifest"]}
        write_json(pack / "style.json", style)
        (pack / "style/fonts.css").write_text('@import "imported.css";', encoding="utf-8")
        (pack / "style/imported.css").write_text(
            '@font-face { font-family:"CJK"; src:url("fonts/From%20CSS"); }', encoding="utf-8")
        result = self.cli("validate_style_pack", pack, code=1)
        cjk = [issue for issue in result["errors"] if issue["code"] == "font.cjk"]
        self.assertCountEqual([issue["path"].replace("\\", "/") for issue in cjk], sources)
        self.assertIn("Microsoft YaHei", cjk[0]["message"])
        self.assertEqual(cjk[0]["faces"], [{"index": 0, "han": CJK_HAN_LIMIT + 1}])

    def test_validator_checks_every_face_in_a_collection(self):
        pack, _, _ = synthetic_pack(self.folder)
        latin = synthetic_font(self.folder / "Latin.ttf")
        cjk = synthetic_font(self.folder / "Mixed.ttf", family="Mixed", han=CJK_HAN_LIMIT + 1)
        collection_path = pack / "style/fonts/Collection.ttc"
        collection_path.parent.mkdir()
        with TTCollection() as collection:
            collection.fonts = [TTFont(latin), TTFont(cjk)]
            collection.save(collection_path)
        issue, = self.cli("validate_style_pack", pack, code=1)["errors"]
        self.assertEqual(issue["code"], "font.cjk")
        self.assertEqual(issue["faces"], [{"index": 1, "han": CJK_HAN_LIMIT + 1}])

    def test_validators_check_cff_collections_by_extension_and_header(self):
        pack, style, _ = synthetic_pack(self.folder)
        latin = synthetic_font(self.folder / "Latin.otf")
        cjk = synthetic_font(self.folder / "Mixed.otf", family="Mixed", han=100)
        folder = pack / "style/fonts"
        folder.mkdir()
        (folder / "OFL.txt").write_text("SIL OPEN FONT LICENSE", encoding="utf-8")
        (folder / "LICENSE.txt").write_text("true permission text", encoding="utf-8")
        collection_path = folder / "OpenType.otc"
        with TTCollection() as collection:
            collection.fonts = [TTFont(latin), TTFont(cjk)]
            collection.save(collection_path)
        (folder / "OpenType").write_bytes(collection_path.read_bytes())

        for tool, key in (("validate_style_pack", "path"), ("validate_style_pack_v02", "field")):
            with self.subTest(tool=tool):
                if tool.endswith("_v02"):
                    use_v02_schema(style)
                    write_json(pack / "style.json", style)
                result = self.cli(tool, pack, code=1)
                self.assertEqual(result["warnings"], [])
                self.assertEqual({Path(issue[key]).name for issue in result["errors"]}, {"OpenType", "OpenType.otc"})
                for issue in result["errors"]:
                    self.assertEqual(issue["code"], "font.cjk")
                    self.assertEqual(issue["faces"], [{"index": 1, "han": 100}])

    def test_western_collections_are_rejected_by_suffix_or_header(self):
        pack, style, _ = synthetic_pack(self.folder)
        bold = synthetic_font(self.folder / "Bold.ttf", family="CollectionWestern", subfamily="Bold")
        regular = synthetic_font(self.folder / "Regular.ttf", family="CollectionWestern")
        folder = pack / "style/fonts"
        folder.mkdir()
        collection_path = folder / "Western.ttc"
        with TTCollection() as collection:
            collection.fonts = [TTFont(bold), TTFont(regular)]
            collection.save(collection_path)
        (folder / "Western.otc").write_bytes(collection_path.read_bytes())
        hidden = folder / "Western.ttf"
        hidden.write_bytes(collection_path.read_bytes())
        style["font"]["body"] = {**style["font"]["body"], "latin": "CollectionWestern",
                                 "file": [f"fonts/{hidden.name}"], "local": ["CollectionWestern-Regular"]}
        write_json(pack / "style.json", style)
        out = self.folder / "generated"
        _, stderr = self.cli("tokens_from_style", pack, out, plain=True)
        self.assertIn("font.collection", stderr)
        self.assertNotIn("@font-face", (out / "fonts.css").read_text(encoding="utf-8"))

        for tool, field in (("validate_style_pack", "path"), ("validate_style_pack_v02", "field")):
            with self.subTest(tool=tool):
                if tool.endswith("_v02"):
                    use_v02_schema(style)
                    write_json(pack / "style.json", style)
                result = self.cli(tool, pack, code=1)
                self.assertEqual(result["warnings"], [])
                self.assertCountEqual([issue["code"] for issue in result["errors"]], ["font.collection"] * 3)
                self.assertEqual({Path(issue[field]).name for issue in result["errors"]},
                                 {"Western.ttc", "Western.otc", "Western.ttf"})
                self.assertIn("第一个字面", result["errors"][0]["message"])

    def test_validator_checks_cjk_in_woff_and_woff2(self):
        for flavor in ("woff", "woff2"):
            with self.subTest(flavor=flavor):
                if flavor == "woff2" and not woff2.haveBrotli:
                    self.skipTest("需要 Brotli 生成 WOFF2 测试字体")
                folder = self.folder / flavor
                pack, _, _ = synthetic_pack(folder)
                font = pack / f"style/fonts/Mixed.{flavor}"
                synthetic_font(font, han=CJK_HAN_LIMIT + 1, flavor=flavor)
                issue, = self.cli("validate_style_pack", pack, code=1)["errors"]
                self.assertEqual(issue["code"], "font.cjk")
                self.assertEqual(issue["path"].replace("\\", "/"), f"style/fonts/Mixed.{flavor}")

    def test_validator_warns_when_font_cmap_is_unreadable(self):
        pack, _, _ = synthetic_pack(self.folder)
        broken = pack / "style/fonts/Broken.woff2"
        broken.parent.mkdir()
        broken.write_bytes(b"invalid Web font")
        result = self.cli("validate_style_pack", pack)
        warning, = result["warnings"]
        self.assertTrue(result["valid"])
        self.assertEqual(warning["code"], "font.unreadable")
        self.assertRegex(warning["message"], r"字体信息读不了（.+）")

    def test_validator_warns_when_woff2_decoder_is_unavailable(self):
        if not woff2.haveBrotli:
            self.skipTest("需要 Brotli 预先生成 WOFF2 测试字体")
        pack, _, _ = synthetic_pack(self.folder)
        synthetic_font(pack / "style/fonts/Mixed.woff2", han=CJK_HAN_LIMIT + 1, flavor="woff2")
        with patch.object(woff2, "haveBrotli", False), patch.object(woff2.log, "error"):
            result = self.cli_with_mocks("validate_style_pack", pack)
        warning, = result["warnings"]
        self.assertEqual(warning["code"], "font.unreadable")
        self.assertIn("brotli", warning["message"].casefold())

    def test_generator_and_validator_block_local_cjk_and_unconfirmed_names(self):
        pack, style, _ = synthetic_pack(self.folder)
        cases = (("number", "SimSun", "SimSun"), ("body", "Microsoft YaHei", "MicrosoftYaHei"),
                 ("title", "PingFang SC", "PingFangSC-Regular"),
                 ("label", "UninstalledTestFace", "UninstalledTestFace-Regular"))
        for role, family, name in cases:
            style["font"][role] = {**style["font"][role], "latin": family, "ea": "Microsoft YaHei", "local": [name]}
        write_json(pack / "style.json", style)
        out = pack / "style"
        _, stderr = self.cli("tokens_from_style", pack, out, plain=True)
        sheet = out / "fonts.css"
        self.assertNotIn("@font-face", sheet.read_text(encoding="utf-8"))
        for role, family, name in cases:
            self.assertIn(f"local({name})", stderr)
            self.assertIn(f'--f-{role}: "{family}"', (out / "tokens.css").read_text(encoding="utf-8"))
        self.assertTrue(self.cli("validate_style_pack", pack)["valid"])

        sheet.write_text("\n".join(
            f'@font-face {{ src: local("{name}"); font-family: "{family}"; }}' for _, family, name in cases
        ), encoding="utf-8")
        errors = self.cli("validate_style_pack", pack, code=1)["errors"]
        self.assertEqual([issue["code"] for issue in errors], ["font.local"] * len(cases))
        self.assertEqual([issue["value"] for issue in errors], [name for _, _, name in cases])
        self.assertTrue(all("font-family" in issue["message"] and "删掉" in issue["message"] for issue in errors))

        for alias in ("宋體", "NSimSun", "SimHei", "等線", "KaiTi", "FangSong_GB2312", "PingFang TC",
                      "Hiragino Sans GB", "STXihei", "华文行楷", "Source Han Serif", "Noto Sans CJK JP"):
            with self.subTest(alias=alias):
                self.assertIn("中文", _local_fonts.local_font_problem("WesternAlias", alias))
                self.assertIn("中文", _local_fonts.local_font_problem(alias, "Baskerville"))

    def test_local_fonts_are_classified_by_the_installed_faces_cmap(self):
        pack, style, _ = synthetic_pack(self.folder)
        installed = self.folder / "installed"
        synthetic_font(installed / "one.ttf", family="UnlistedWestern")
        synthetic_font(installed / "two.ttf", family="UnlistedHan", han=CJK_HAN_LIMIT + 1)
        style["font"]["body"] = {**style["font"]["body"], "latin": "UnlistedWestern",
                                 "local": ["UnlistedWestern-Regular", "UnlistedHan-Regular"]}
        write_json(pack / "style.json", style)
        self.addCleanup(_local_fonts.installed_faces.cache_clear)
        _local_fonts.installed_faces.cache_clear()
        with patch.object(_local_fonts, "system_font_dirs", return_value=[installed]):
            stderr = StringIO()
            with redirect_stderr(stderr):
                tokens_from_style.build(pack, pack / "style", [])
            css = (pack / "style/fonts.css").read_text(encoding="utf-8")
            self.assertIn('local("UnlistedWestern-Regular")', css)
            self.assertNotIn("UnlistedHan", css)
            self.assertIn("cmap 覆盖", stderr.getvalue())

            # A manually added rule in a normal linked stylesheet uses the same check.
            with (pack / "style/base.css").open("a", encoding="utf-8") as sheet:
                sheet.write('\n@font-face { font-family: Alias; src: local(UnlistedHan-Regular); }')
            error, = self.cli_with_mocks("validate_style_pack", pack, code=1)["errors"]
            self.assertEqual(error["code"], "font.local")
            self.assertEqual(Path(error["path"]).as_posix(), "style/base.css")
            self.assertIn("cmap 覆盖", error["message"])

    def test_local_font_is_confirmed_by_the_same_src_bundled_face(self):
        pack, style, _ = synthetic_pack(self.folder)
        font = synthetic_font(pack / "style/fonts/Inter-Regular.ttf", family="Inter")
        sheet = pack / "style/fonts.css"
        url = f'url("fonts/{font.name}") format("truetype")'
        body = style["font"]["body"] = {**style["font"]["body"], "latin": "Inter", "file": [f"fonts/{font.name}"]}

        with patch.object(_local_fonts, "installed_faces", return_value=({}, {})):
            for postscript in ("Inter-Regular", "Inter Regular"):
                with self.subTest(postscript=postscript):
                    sheet.write_text(f'@font-face {{ font-family: Inter; src: local("{postscript}"), {url}; }}',
                                     encoding="utf-8")
                    self.assertEqual(self.cli_with_mocks("validate_style_pack", pack)["errors"], [])

            body["local"] = ["Inter-Regular"]
            write_json(pack / "style.json", style)
            stderr = StringIO()
            with redirect_stderr(stderr):
                tokens_from_style.build(pack, pack / "style", [])
            css = sheet.read_text(encoding="utf-8")
            self.assertIn(f'src: local("Inter-Regular"), {url};', css)
            self.assertEqual(css.count("@font-face"), 1)
            self.assertEqual(stderr.getvalue(), "")
            self.assertEqual(self.cli_with_mocks("validate_style_pack", pack)["errors"], [])

            body["local"] = ["Inter-Bold"]
            write_json(pack / "style.json", style)
            with redirect_stderr(stderr):
                tokens_from_style.build(pack, pack / "style", [])
            css = sheet.read_text(encoding="utf-8")
            self.assertIn(f"src: {url};", css)
            self.assertNotIn("local(", css)
            self.assertIn("找不到可确认的西文字面", stderr.getvalue())

    def test_tokens_use_internal_face_names_and_traits_after_a_font_is_renamed(self):
        for subfamily, weight, style_name in (("Regular", 400, "normal"), ("Bold Italic", 700, "italic")):
            with self.subTest(subfamily=subfamily), patch.object(_local_fonts, "installed_faces", return_value=({}, {})):
                folder = self.folder / subfamily
                pack, style, _ = synthetic_pack(folder)
                name = "Inter-" + subfamily.replace(" ", "")
                original = synthetic_font(pack / "style/fonts" / f"{name}.ttf", family="Inter", subfamily=subfamily)
                renamed = original.rename(original.with_name("f3b1a4.ttf"))
                style["font"]["body"] = {**style["font"]["body"], "latin": "Inter",
                                         "file": [f"fonts/{renamed.name}"], "local": [name]}
                write_json(pack / "style.json", style)
                stderr = StringIO()
                with redirect_stderr(stderr):
                    tokens_from_style.build(pack, pack / "style", [])
                css = (pack / "style/fonts.css").read_text(encoding="utf-8")
                self.assertEqual(stderr.getvalue(), "")
                self.assertEqual(css.count("@font-face"), 1)
                self.assertIn('font-family: "Inter"', css)
                self.assertIn(f'src: local("{name}"), url("fonts/f3b1a4.ttf")', css)
                self.assertIn(f"font-weight: {weight}; font-style: {style_name};", css)
                self.assertEqual(self.cli_with_mocks("validate_style_pack", pack)["errors"], [])

    def test_local_font_rejects_a_mismatched_or_separate_bundled_face(self):
        pack, _, _ = synthetic_pack(self.folder)
        font = synthetic_font(pack / "style/fonts/Inter-Bold.ttf", family="Inter")
        url = f'url("fonts/{font.name}")'
        sheet = pack / "style/fonts.css"

        with patch.object(_local_fonts, "installed_faces", return_value=({}, {})):
            for src in (f'local("Inter-Bold"), {url}', f'local("Inter"), {url}',
                        f'local("Inter-Regular"); src: {url}'):
                with self.subTest(src=src):
                    sheet.write_text(f"@font-face {{ font-family: Inter; src: {src}; }}", encoding="utf-8")
                    error, = self.cli_with_mocks("validate_style_pack", pack, code=1)["errors"]
                    self.assertEqual(error["code"], "font.local")
                    self.assertIn("找不到可确认的西文字面", error["message"])

            font.rename(pack / "style" / font.name)
            sheet.write_text(f'@font-face {{ font-family: Inter; src: local("Inter-Regular"), url("{font.name}"); }}',
                             encoding="utf-8")
            errors = self.cli_with_mocks("validate_style_pack", pack, code=1)["errors"]
            self.assertCountEqual([issue["code"] for issue in errors], ["font.local", "font.file"])

    def test_local_font_reports_missing_fonttools_before_looking_up_faces(self):
        pack, style, _ = synthetic_pack(self.folder)
        style["font"]["body"] = {**style["font"]["body"], "latin": "Arial", "local": ["ArialMT"]}
        write_json(pack / "style.json", style)
        sheet = pack / "style/fonts.css"
        sheet.write_text('@font-face { font-family: Arial; src: local("ArialMT"); }', encoding="utf-8")

        stderr = StringIO()
        with patch.dict(sys.modules, {"fontTools": None}), patch.object(_local_fonts, "installed_faces") as installed:
            error, = self.cli_with_mocks("validate_style_pack", pack, code=1)["errors"]
            with redirect_stderr(stderr):
                tokens_from_style.build(pack, pack / "style", [])
            installed.assert_not_called()
        self.assertEqual(error["message"], "缺 fonttools，没法确认字体，先装 fonttools。")
        self.assertIn(error["message"], stderr.getvalue())
        self.assertNotIn("删掉", stderr.getvalue())
        self.assertNotIn("local(", sheet.read_text(encoding="utf-8"))

    def test_validator_rejects_embedded_fonts_in_linked_imported_and_inline_css(self):
        pack, _, _ = synthetic_pack(self.folder)
        font = synthetic_font(self.folder / "source.ttf", han=100)
        encoded = b64encode(font.read_bytes()).decode("ascii")
        source = f'url("data:font/ttf;base64,{encoded}")'
        image = BytesIO()
        Image.new("RGB", (1, 1)).save(image, format="PNG")
        picture = f'data:image/png;base64,{b64encode(image.getvalue()).decode("ascii")}'
        folder = pack / "style"
        base = folder / "base.css"
        base.write_text(f'@import "imported.css";\n{VALID_CSS}\n'
                        f'@font-face {{ font-family: Linked; src: {source}; }}', encoding="utf-8")
        (folder / "imported.css").write_text(f'@font-face {{ src: {source}; font-family: Imported; }}', encoding="utf-8")
        embedded = rf'@\66 ont-face {{ font-family: Inline; s\72 c: {source}; }}'
        inline = f'<style>img {{ background-image: url("{picture}"); }}\n{embedded}</style></head>'
        sample = VALID_HTML.replace("</head>", inline).replace("仅预览", f'<img src="{picture}">')
        (pack / "samples/p01.html").write_text(sample, encoding="utf-8")
        errors = self.cli("validate_style_pack", pack, code=1)["errors"]
        self.assertCountEqual([Path(issue["path"]).as_posix() for issue in errors],
                              ["style/base.css", "style/imported.css", "samples/p01.html"])
        for issue in errors:
            self.assertEqual(issue["code"], "font.embedded")
            self.assertIn("style/fonts/", issue["message"])
            self.assertIn("font-family", issue["message"])
            self.assertNotIn("value", issue)

    def test_validator_checks_font_urls_from_normal_stylesheets(self):
        pack, _, _ = synthetic_pack(self.folder)
        synthetic_font(pack / "assets/UnknownSuffix", han=100)
        synthetic_font(pack / "style/fonts/Fixture.ttf")
        sheet = pack / "style/base.css"
        sheet.write_text(VALID_CSS
                         + '\n@font-face { font-family: Fixture; src: url("fonts/Fixture.ttf"); }',
                         encoding="utf-8")
        self.assertEqual(self.cli("validate_style_pack", pack)["errors"], [])
        with sheet.open("a", encoding="utf-8") as css:
            css.write('\n@font-face { font-family: Other; src: url("../assets/UnknownSuffix"); }')
        errors = self.cli("validate_style_pack", pack, code=1)["errors"]
        self.assertCountEqual([issue["code"] for issue in errors], ["font.cjk", "font.file"])

    def test_tokens_copies_fonts_and_emits_relative_urls(self):
        pack, style, _ = synthetic_pack(self.folder)
        source_dir = self.folder / "字体来源"
        source = synthetic_font(source_dir / "Fixture Regular #1.ttf")
        style["font"]["body"] = {**style["font"]["body"], "latin": "Fixture",
                                 "file": [f"style/fonts/{source.name}"]}
        style["page"]["footer_gap_in"] = 0.125
        write_json(pack / "style.json", style)
        out = pack / "style"
        self.cli("tokens_from_style", pack, out, "--fonts-dir", source_dir, plain=True)
        self.assertEqual((out / "fonts" / source.name).read_bytes(), source.read_bytes())
        css = (out / "fonts.css").read_text(encoding="utf-8")
        self.assertIn('url("fonts/Fixture%20Regular%20%231.ttf")', css)
        self.assertNotIn("file:", css)
        self.assertIn("--footer-gap: 18px;", (out / "tokens.css").read_text(encoding="utf-8"))
        self.assertTrue(self.cli("validate_style_pack", pack)["valid"])

    def test_tokens_skips_cjk_files_and_keeps_system_chinese_in_the_stack(self):
        pack, style, _ = synthetic_pack(self.folder)
        source_dir = self.folder / "字体来源"
        embedded = synthetic_font(pack / "style/fonts/Embedded.ttf", han=CJK_HAN_LIMIT + 1)
        external = synthetic_font(source_dir / "External.ttf", han=CJK_HAN_LIMIT + 1)
        unlisted = synthetic_font(source_dir / "nested/Unlisted.ttf", han=CJK_HAN_LIMIT + 1)
        western = synthetic_font(source_dir / "Fixture-Regular.ttf")
        broken = source_dir / "Broken.woff2"
        broken.write_bytes(b"invalid font")
        style["font"]["body"] = {**style["font"]["body"], "latin": "Fixture", "ea": "Microsoft YaHei",
                                 "file": [f"fonts/{p.name}" for p in (embedded, external, western, broken)],
                                 "local": ["MicrosoftYaHei-Bold", "HiraginoSansGB-W3",
                                           {"family": "PingFang SC", "postscript": "PingFangSC"},
                                           {"family": "Baskerville", "postscript": "Baskerville-Bold", "weight": 700}]}
        style["fallback"]["Microsoft YaHei"] = {"win": "Microsoft YaHei", "mac": "PingFang SC"}
        write_json(pack / "style.json", style)
        out = self.folder / "输出"
        _, stderr = self.cli("tokens_from_style", pack, out, "--fonts-dir", source_dir, plain=True)
        for font in (embedded, external, unlisted):
            self.assertIn(f"font.cjk 已跳过 {font}", stderr)
        self.assertEqual(stderr.count("font.cjk"), 3)
        self.assertIn(f"font.unreadable 已跳过 {broken}", stderr)
        self.assertIn("已跳过 Fixture 的 local(HiraginoSansGB-W3)", stderr)
        self.assertEqual([p.name for p in (out / "fonts").iterdir()], [western.name])
        css = (out / "fonts.css").read_text(encoding="utf-8")
        self.assertIn('url("fonts/Fixture-Regular.ttf")', css)
        self.assertIn('local("Baskerville-Bold")', css)
        self.assertEqual(css.count("@font-face"), 2)
        self.assertIn('"Microsoft YaHei", "PingFang SC", sans-serif', (out / "tokens.css").read_text(encoding="utf-8"))

    def test_tokens_does_not_reference_an_existing_cjk_destination(self):
        pack, style, _ = synthetic_pack(self.folder)
        source_dir = self.folder / "字体来源"
        western = synthetic_font(source_dir / "Fixture-Regular.ttf")
        out = self.folder / "输出"
        target = synthetic_font(out / "fonts" / western.name, han=CJK_HAN_LIMIT + 1)
        style["font"]["body"] = {**style["font"]["body"], "latin": "Fixture", "file": [f"fonts/{western.name}"]}
        write_json(pack / "style.json", style)
        _, stderr = self.cli("tokens_from_style", pack, out, "--fonts-dir", source_dir, plain=True)
        self.assertIn(f"font.cjk 已跳过 {target}", stderr)
        self.assertNotIn("@font-face", (out / "fonts.css").read_text(encoding="utf-8"))

    def test_chart_reference_value_uses_converter_number_grammar(self):
        for value in (0, -3.25, "＄１，２００.５０", "−12.5%", "约 1,200 万"):
            with self.subTest(value=value):
                self.assertTrue(chart_reference_number(value))
        for value in ("暂缺", True, None, "12–15", "1e3", ".5", "1,23", float("inf"), 10 ** 400):
            with self.subTest(value=value):
                self.assertFalse(chart_reference_number(value))
        pack, _, _ = self.chart_pack()
        (pack / "samples/p01.html").write_text(CHART_SAMPLE.replace("＄１，３００.５０", "暂缺"), encoding="utf-8")
        issue, = self.cli("validate_style_pack", pack, code=1)["errors"]
        self.assertEqual(issue["code"], "html.chart_json")
        self.assertIn("reference.value", issue["message"])
        self.assertIn("暂缺", issue["message"])

    def test_chart_reference_style_validates_position_colors_width_and_roles(self):
        pack, style, _ = self.chart_pack()
        style["chart"]["bar"].update({
            "reference": {"color": "data-1", "pt": 31, "dash": [],
                          "label": {"position": "沿线偏右", "color": "FFFFFF", "pt": 0,
                                    "font": "missing", "size_role": "missing"}},
            "variants": {"muted": {"reference": {"pt": -1, "label": {"show": False, "position": "沿线偏右"}}}},
        })
        write_json(pack / "style.json", style)
        issues = self.cli("validate_style_pack", pack, code=1)["errors"]
        self.assertEqual({issue["path"] for issue in issues}, {
            f"style.json:chart.bar.reference.{key}" for key in
            ("color", "pt", "dash", "label.position", "label.color", "label.pt", "label.font", "label.size_role")
        } | {"style.json:chart.bar.variants.muted.reference.pt"})
        style["chart"]["bar"].pop("variants")
        for legacy in ("使用 text_2 画 0 磅细线", {"label": "下方 text_3", "color": "data_1", "pt": 30}):
            style["chart"]["bar"]["reference"] = legacy
            write_json(pack / "style.json", style)
            self.assertEqual(self.cli("validate_style_pack", pack)["errors"], [])

    def test_native_chart_reference_validates(self):
        pack, _, pages = self.chart_pack()
        result = self.cli("validate_style_pack", pack, "--pages", pages)
        self.assertEqual(result["sample_html_checked"], 1)
        self.assertEqual((result["errors"], result["warnings"]), ([], []))

    def test_native_chart_reference_converts_both_variants(self):
        converter = next((path for name in ("能上台的PPT", "say-ppt", "ppt-shangtai")
                          if (path := SCRIPTS.parents[1] / name / "scripts/html2pptx.py").is_file()), None)
        if converter is None:
            self.skipTest("同级目录没有出稿转换脚本，已独立运行原生图表的静态校验")
        pack, _, _ = self.chart_pack()
        out = self.folder / "两版"
        self.cli(converter, "--pages", pack / "samples", "--style", pack, "--variant", "both", "--out", out, plain=True)
        for variant in ("上台版", "发给领导版"):
            report = json.loads((out / f"检查-{variant}.json").read_text(encoding="utf-8"))
            self.assertEqual(report["errors"], [])
            with ZipFile(out / f"{variant}.pptx") as deck:
                chart = deck.read("ppt/charts/chart1.xml")
                self.assertIn(b"<c:lineChart>", chart)
                self.assertIn(b"1300.5", chart)

    def test_validator_reports_metadata_markup_and_css(self):
        pack, style, pages = synthetic_pack(self.folder)
        style["samples"][0]["fidelity"] = "近似"
        style["provenance"]["size_pt"] = "measured:p1 直接取了像素"
        style["chart"]["bar"]["gap_width_pct"] = 801
        style["chart"]["bar"]["series_colors"] = ["#FFFFFF"]
        slot = style["components"][0]["parts"][0]
        for key in ("width_px", "width_from", "chars_per_line"):
            del slot[key]
        write_json(pack / "style.json", style)
        note = json.loads(pages.read_text(encoding="utf-8"))
        note[0]["same_as"] = 1
        note[0]["hint"] = "数字"
        write_json(pages, note)
        markup = VALID_HTML.replace('data-layer="bg"', 'data-layer="background"')
        markup = markup.replace('data-field="text"', 'style="overflow:hidden; filter:blur(2px)"')
        markup = markup.replace('<span data-field="mark"', '<canvas></canvas><span data-part="wrong" data-field="mark"')
        markup = markup.replace('position:absolute; inset:100px', 'position:absolute; inset:100px; backdrop-filter:blur(2px)')
        (pack / "samples" / "p01.html").write_text(markup, encoding="utf-8")
        (pack / "style" / "base.css").write_text(VALID_CSS + """
@import url("https://example.invalid/fonts.css");
:root { --bad-shadow: 0 2px 3px 4px rgba(0,0,0,.2); }
.c-block { box-shadow:var(--bad-shadow); mask-image:url("https://example.invalid/m.png");
background-image:conic-gradient(#eee,#fff); transition:color .2s; }
.c-block::after{ content:"text with ; punctuation"; }
""", encoding="utf-8")
        result = self.cli("validate_style_pack", pack, "--pages", pages, code=1)
        errors, warnings = result["errors"], result["warnings"]
        self.assertTrue({"field.required", "provenance.converted", "chart.gap_width", "chart.color_role",
                         "html.layer", "html.text_field", "html.part_unknown", "html.forbidden_element",
                         "html.css_forbidden", "html.resource", "hint.format", "pages.same_as"} <=
                        {issue["code"] for issue in errors})
        required = {issue["path"] for issue in errors if issue["code"] == "field.required"}
        self.assertIn("style.json:samples.0.gaps", required)
        self.assertIn("style.json:components.0.parts.0.width_px", required)
        attrs = {issue["attribute"] for issue in errors if issue["code"] == "html.css_forbidden"}
        self.assertTrue({"filter", "backdrop-filter", "box-shadow", "mask-image", "background-image",
                         "transition", "content"} <= attrs)
        self.assertIn("html.possible_text_clip", {issue["code"] for issue in warnings})

    def test_validator_fixed_text_confirmation_and_local_fonts(self):
        pack, style, _ = synthetic_pack(self.folder)
        style["checks"].update(roles_confirmed_by_user="skipped", roles_note="按原设定")
        style["font"]["body"]["local"] = [
            "Family-Regular",
            {"family": "西文字体", "postscript": "Family-Bold", "weight": 700, "style": "normal"},
            {"postscript": "Family-Italic", "style": "italic"},
        ]
        style["fixed_text"] = [
            {"text": "更新于：", "original": "Last Updated:", "use": "日期标签"},
            {"text": "ABCDEFGHIJKLM NOP:", "original": "ABCDEFGHIJKLMNOPQRSTUVW:", "use": "字母边界"},
        ]
        style["provenance"]["fixed_text"] = "designed"
        markup = VALID_HTML.replace("<b>示例</b>", '''<span data-field="fixed">Last <b>Up</b>dated:</span>
                    <span data-field="fixed">更新于：</span>''')
        sample = pack / "samples" / "p01.html"
        sample.write_text(markup, encoding="utf-8")
        for confirmation in ("skipped", "yes", "no", False, True):
            style["checks"]["roles_confirmed_by_user"] = confirmation
            write_json(pack / "style.json", style)
            self.assertTrue(self.cli("validate_style_pack", pack)["valid"])

        style["fixed_text"] += [
            {"text": "简报正文详细说明栏", "use": "中文超过八字"},
            {"text": "ABCDEFGHIJKLMNOPQ", "use": "英文超过十六字母"},
            {"text": "标签。正文", "use": "句中标点"},
            {"text": "日期４", "use": "小数码"},
            {"text": "月份", "original": "Month 4:", "use": "原文数字"},
            {"text": "说明", "original": "ABCDEFGHIJKLMNOPQRSTUVWX:", "use": "原文超过二十四字符"},
            {"text": "行内", "original": "In-line note", "use": "原文句中标点"},
        ]
        style["font"]["body"]["local"][1]["weight"] = 500
        style["checks"]["roles_confirmed_by_user"] = "maybe"
        write_json(pack / "style.json", style)
        sample.write_text(markup.replace("更新于：", "时间："), encoding="utf-8")
        result = self.cli("validate_style_pack", pack, code=1)
        self.assertEqual(sum(issue["code"] == "fixed_text.label" for issue in result["errors"]), 7)
        self.assertEqual([issue["value"] for issue in result["errors"] if issue["code"] == "html.text_fixed"], ["时间："])
        self.assertIn("style.json:font.body.local.1.weight", {issue["path"] for issue in result["errors"]})
        self.assertIn("style.json:checks.roles_confirmed_by_user", {issue["path"] for issue in result["errors"]})

    def test_validator_width_exemptions_and_chart_json(self):
        pack, style, _ = synthetic_pack(self.folder)
        style["components"][0]["parts"] += [{"name": key, "what": key} for key in ("grid", "mark", "page", "year")]
        style["components"][0]["parts"][-2]["width_px"] = 28
        write_json(pack / "style.json", style)
        markup = VALID_HTML.replace('data-layer="bg"></div>', '''data-layer="bg"></div>
<div data-layer="frame" class="c-block" data-el="frame"><span data-part="page" data-field="frame"
  data-role="label" style="writing-mode:vertical-rl">01</span></div>
<div data-layer="decor" class="c-block" data-el="decor"><span data-part="year" data-field="frame"
  data-role="label">2026</span></div>''')
        markup = markup.replace('<span data-field="mark"', '<span data-part="mark" data-field="mark"')
        markup = markup.replace('→</span>', '''→</span>
  <table data-part="grid"><tr><td data-field="entries.0" data-role="body">表格内容</td></tr></table>''')
        sample = pack / "samples" / "p01.html"
        sample.write_text(markup, encoding="utf-8")
        result = self.cli("validate_style_pack", pack)
        self.assertEqual(result["warnings"], [])
        for invalid in ('<script type="application/json">{"x": NaN}</script>', '',
                        '<script type="application/json">{"type": "bar", "categories": ["A"], '
                        '"series": [{"name": "S", "values": [1]}]}</script>',
                        '<script type="application/json">{"kind": "column", "categories": ["A"], '
                        '"series": [{"name": "S", "values": ["$1K"]}]}</script>'):
            sample.write_text(markup.replace('<script type="application/json">{"kind": "column", "categories": ["A"], "series": [{"name": "S", "values": [1]}]}</script>', invalid), encoding="utf-8")
            result = self.cli("validate_style_pack", pack, code=1)
            self.assertEqual([entry["code"] for entry in result["errors"]], ["html.chart_json"])

    def test_validator_new_page_fields_and_color_adjustment(self):
        pack, style, pages = synthetic_pack(self.folder)
        style["origin"]["pages"] = 3
        style["color_adjusted"] = {"text_1": {"original": "999999", "adjusted": "000000", "why": "加强对比"}}
        style["provenance"]["color_adjusted"] = "designed"
        write_json(pack / "style.json", style)
        first = json.loads(pages.read_text(encoding="utf-8"))[0]
        notes = [
            {**first, "borrowed_for": "结尾"},
            {**first, "n": 2, "sample": None, "no_sample_reason": "留给排法较难的页"},
            {**first, "n": 3, "sample": None, "type": "广告", "fidelity": "不收", "notes": "只留演示页"},
        ]
        write_json(pages, notes)
        result = self.cli("validate_style_pack", pack, "--pages", pages)
        self.assertEqual(result["warnings"], [])

        del notes[1]["no_sample_reason"]
        notes[1]["borrowed_for"] = "标题页"
        notes[2]["fidelity"] = "近似"
        notes[2]["notes"] = ""
        write_json(pages, notes)
        style["color_adjusted"]["text_1"]["adjusted"] = "222222"
        write_json(pack / "style.json", style)
        result = self.cli("validate_style_pack", pack, "--pages", pages, code=1)
        self.assertTrue({"pages.no_sample_reason", "pages.borrowed_for", "pages.excluded_fidelity",
                         "pages.excluded_note", "color.adjusted_value"} <= {entry["code"] for entry in result["errors"]})
        style["color_adjusted"] = []
        write_json(pack / "style.json", style)
        result = self.cli("validate_style_pack", pack, code=1)
        self.assertIn("color.adjusted_format", {entry["code"] for entry in result["errors"]})

    def test_report_masks_full_preview_and_all_panels(self):
        pack, _, pages = synthetic_pack(self.folder)
        originals, compare = self.folder / "originals", self.folder / "compare"
        originals.mkdir()
        compare.mkdir()
        Image.new("RGB", (192, 108), (235, 15, 35)).save(originals / "p01.png")
        panel_boxes = {"original": [0, 0, 100, 60], "sample": [100, 0, 100, 60],
                       "overlay": [0, 60, 100, 60], "difference": [100, 60, 100, 60]}
        Image.new("RGB", (200, 120), "#E00F23").save(compare / "p01.png")
        write_json(compare / "numbers.json", {"canvas": [1920, 1080],
                   "pages": [{"page": 1, "source_page": 1, "mean_abs_rgb": 2.25,
                              "large_difference_fraction": 0.01, "panels": panel_boxes}]})
        mask = write_json(self.folder / "mask.json", {"p01": [[480, 270, 960, 540]]})
        output = self.folder / "offline.html"
        first = self.cli("make_report", pack, "--pages", pages, "--originals", originals, "--compare", compare, "--out", output)
        result = self.cli("make_report", pack, "--pages", pages, "--originals", originals, "--compare", compare,
                          "--mask", mask, "--out", output)
        self.assertEqual(first["assets"], result["assets"])
        if os.name != "nt":
            self.assertEqual(stat.S_IMODE(output.stat().st_mode), 0o644)
        self.assertEqual((result["masked_pages"], result["masked_samples"]), ([1], ["p01"]))
        assets = Path(result["assets"])
        self.assertEqual(assets.name, "offline-图片")
        with Image.open(assets / "p01-thumb.png") as thumb:
            self.assertEqual(thumb.getpixel((240, 135)), (41, 45, 52))
            self.assertEqual(thumb.getpixel((12, 12)), (235, 15, 35))
        with Image.open(assets / "p01-detail.jpg") as detail:
            self.assertTrue(all(abs(value - reference) < 4
                                for value, reference in zip(detail.getpixel((640, 360)), (41, 45, 52))))
        with Image.open(assets / "p01-compare.png") as sheet:
            for x, y, w, h in panel_boxes.values():
                self.assertEqual(sheet.getpixel((x + w // 2, y + h // 2)), (41, 45, 52))
                self.assertEqual(sheet.getpixel((x + 1, y + 1)), (224, 15, 35))
        document = html.fromstring(output.read_text(encoding="utf-8"))
        self.assertEqual(len(document.xpath("//section[h2='逐页总览']//tbody/tr")), 1)
        self.assertIn("Use <one> line", document.xpath("string(//section[h2='模板自己写的用法'])"))
        self.assertIn("2.25/255", document.xpath("string(//section[h2='样张'])"))
        for relative in document.xpath("//img/@src | //a/@href"):
            self.assertTrue((output.parent / unquote(relative)).is_file())
            self.assertNotIn("samples/", relative)
        (compare / "numbers.json").unlink()
        keep = assets / "keep.txt"
        keep.write_text("保留", encoding="utf-8")
        fallback = self.cli("make_report", pack, "--pages", pages, "--originals", originals, "--compare", compare,
                            "--mask", mask, "--out", output)
        self.assertEqual(fallback["masked_samples"], [])
        self.assertTrue(any("略去" in message for message in fallback["warnings"]))
        self.assertFalse((assets / "p01-compare.png").exists())
        self.assertTrue(keep.is_file())

    def test_report_reads_documented_fields_and_font_roles(self):
        pack, style, pages = synthetic_pack(self.folder)
        notes = json.loads(pages.read_text(encoding="utf-8"))
        notes[0].update(issues=[{"what": "逐页旧字段"}], size_roles=["caption", "body"], borrowed_for="结尾")
        write_json(pages, notes)
        style["checks"].update(roles_confirmed_by_user="skipped", roles_note="本次采用默认",
                               judgments=["字号来自一次实量"], issues=[
                                   {"pages": [1], "what": "毛病甲", "impact": "影响甲", "fix": "改法甲"},
                                   {"pages": [1], "what": "毛病甲", "impact": "影响甲", "fix": "改法甲"},
                               ])
        style["checks"]["contrast"][0]["note"] = "原尺寸比值"
        style["conflicts"] = [{"what": "需调整", "user_choice": "采用完整选择", "choice": "旧别名"}]
        style["font"]["body"]["original"]["open_source"] = ["开源字体一"]
        style["font"]["label"] = {**style["font"]["label"], "latin": "标注专用字体"}
        style["size_pt"]["caption"] = 17
        style["semantics"]["时段标志"] = "单独说明"
        style["checks"]["embedded_fonts"] = {"names": ["未入规格的字体名"]}
        write_json(pack / "style.json", style)
        (pack / "style" / "components.css").write_text(
            ".c-caption {font-family: var(--f-body);font-size: var(--s-caption)}", encoding="utf-8")
        output = self.folder / "offline.html"
        result = self.cli("make_report", pack, "--out", output)
        self.assertEqual(result["warnings"], [])
        page = html.fromstring(output.read_text(encoding="utf-8"))
        text = page.xpath("string(//body)")
        for phrase in ("用户选择跳过确认", "本次采用默认", "时段标志", "单独说明", "开源字体一",
                       "原尺寸比值", "字号来自一次实量", "采用完整选择", "借用于 结尾"):
            self.assertIn(phrase, text)
        for phrase in ("旧别名", "未入规格的字体名", "逐页旧字段"):
            self.assertNotIn(phrase, text)
        self.assertEqual(len(page.xpath("//section[h2='毛病清单']//tbody/tr")), 1)
        caption = page.xpath("//section[h2='字号阶梯']//tr[td[1]='caption']/td/text()")
        self.assertIn("17 pt · 西文字体", caption)
        self.assertIn("p01", caption)
        self.assertNotIn("标注专用字体", " ".join(caption))

        del style["checks"]["judgments"]
        del style["checks"]["issues"]
        del style["checks"]["contrast"][0]["note"]
        del style["conflicts"][0]["user_choice"]
        del style["font"]["body"]["original"]["open_source"]
        del notes[0]["size_roles"]
        write_json(pages, notes)
        write_json(pack / "style.json", style)
        warnings = self.cli("make_report", pack, "--out", output)["warnings"]
        for key in ("checks.judgments", "checks.issues", "checks.contrast[0].note",
                    "conflicts[0].user_choice", "font.body.original.open_source", "size_roles"):
            self.assertTrue(any(key in warning and "未填" in warning for warning in warnings))
        page = html.fromstring(output.read_text(encoding="utf-8"))
        self.assertEqual(page.xpath("string(//section[h2='判断、默认值和限制']/p)"), "未填")
        self.assertEqual(page.xpath("string(//section[h2='毛病清单']/p)"), "未填")

    def test_report_font_crop_masks_only_intersections(self):
        pack, _, _ = synthetic_pack(self.folder)
        source = self.folder / "caption.png"
        other = self.folder / "clear.png"
        raw = Image.new("RGB", (100, 80), "#E00F23")
        for path, region in ((source, [10, 10, 40, 30]), (other, [160, 200, 40, 30])):
            metadata = PngInfo()
            metadata.add_text("lapian_reference", json.dumps(
                {"image_size": [1920, 1080], "region": region, "tile": [9, 18, 40, 30]}))
            raw.save(path, pnginfo=metadata)
        mask = write_json(self.folder / "mask.json", {"p01": [[40, 30, 20, 20]]})
        result = self.cli("make_report", pack, "--mask", mask,
                          "--font-comparison", f"p01={source}", "--font-comparison", f"p01={other}",
                          "--out", self.folder / "offline.html")
        self.assertEqual(result["masked_fonts"], [{"page": "p01", "regions": 1}])
        assets = Path(result["assets"])
        with Image.open(assets / "p01-font-1.png") as masked:
            self.assertEqual(masked.getpixel((43, 44)), (41, 45, 52))
            self.assertEqual(masked.getpixel((38, 44)), (224, 15, 35))
            self.assertEqual(masked.getpixel((48, 48)), (224, 15, 35))
        with Image.open(assets / "p01-font-2.png") as unchanged:
            self.assertEqual(unchanged.tobytes(), raw.tobytes())


if __name__ == "__main__":
    print(f"Test work: {WORK}", flush=True)
    unittest.main(verbosity=2)
