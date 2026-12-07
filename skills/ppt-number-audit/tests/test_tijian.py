#!/usr/bin/env python3
"""生成小样，验证读取、判色、复核及换皮比字。"""

import csv
from datetime import datetime
from decimal import Decimal
import hashlib
from io import BytesIO, StringIO
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from lxml import etree
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches
from xlsxwriter import Workbook


TESTS = Path(__file__).resolve().parent
SCRIPTS = TESTS.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

from _deck import read_deck
from _exclusions import FINGERPRINTS_FIELD, REDACTED, compact
from _match import SourceIndex, assess
from _numbers import extract_numbers
from _office import NS, q
from _reports import OUTPUTS, csv_text, json_text, main_markdown, review_markdown
from _sources import Material, SourceUnit, load_materials
from audit_numbers import audit
from compare_text import compare


def textbox(container, text, y=1, name=None, x=0.6):
    box = container.shapes.add_textbox(Inches(x), Inches(y), Inches(5), Inches(0.2))
    box.text_frame.text = text
    if name:
        box.name = name
    return box


def build_deck(path, restyle=False, changed=False):
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[5])
    slide.shapes.title.text = "经营数据"
    statements = [
        "激活率 54%" if not changed else "激活率 55%",
        "付费转化率 35%", "新增用户 3.2 万", "达标率下降 17%", "留存提升 11 个百分点",
        "凭空满意度 987654.321%", "出货已达成 66%", "活动用户 30 个", "份额 33%", "覆盖率 72.50%",
    ]
    if restyle:
        statements.reverse()
    for i, text in enumerate(statements):
        shape = textbox(slide, text, y=1 + i * 0.2, x=0.9 if restyle else 0.6)
        if restyle:
            shape.text_frame.paragraphs[0].runs[0].font.bold = True
    textbox(slide, "05")
    textbox(slide, "2 / 12")
    field_shape = textbox(slide, "26", name="模板中的页码")
    nv_props = field_shape._element.find("p:nvSpPr/p:nvPr", NS)
    ph = etree.SubElement(nv_props, q("p:ph"))
    ph.set("type", "sldNum")
    group = slide.shapes.add_group_shape()
    textbox(group, "小组进度 75%")
    table = slide.shapes.add_table(6, 2, Inches(0), Inches(3), Inches(4), Inches(2)).table
    table.cell(0, 0).text, table.cell(0, 1).text = "分类", "数量"
    for row in range(1, 6):
        table.cell(row, 0).text = "已入库" if row == 5 else "尚无"
    table.cell(5, 1).text = "276" if not changed else "277"
    chart_data = CategoryChartData()
    chart_data.categories = ["6 月", "7 月"]
    chart_data.add_series("达标率", (0.654, 0.82 if not changed else 0.83), "0.0%")
    slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(5), Inches(3), Inches(4), Inches(2), chart_data)
    slide.notes_slide.notes_text_frame.text = "剩余样品 804 个" if not changed else "剩余样品 805 个"
    pending = deck.slides.add_slide(deck.slide_layouts[5])
    pending.shapes.title.text = "这些数字还没找到出处"
    textbox(pending, "估计满意度 99.8%")
    textbox(pending, "时长 15 分钟")
    deck.save(path)


def build_docx(path, lines=("先看本季供应情况。", "付费转化率 35.4%。", "预计本季出货 66%。", "月底再核实实绩。")):
    root = etree.Element(q("w:document"), nsmap={"w": NS["w"]})
    body = etree.SubElement(root, q("w:body"))
    for line in lines:
        paragraph = etree.SubElement(body, q("w:p"))
        for part in (line[:4], line[4:]):
            run = etree.SubElement(paragraph, q("w:r"))
            etree.SubElement(run, q("w:t")).text = part
    with ZipFile(path, "w") as docx:
        docx.writestr("word/document.xml", etree.tostring(root))


def build_xlsx(path):
    with Workbook(path) as book:
        sheet = book.add_worksheet("业务数据")
        sheet.write_row("A1", ["名称", "数值"])
        sheet.write("A2", "新增用户")
        sheet.write_number("B2", 32000)
        sheet.write("A3", "已入库")
        sheet.write_number("B3", 276)
        sheet.write("A4", "覆盖率")
        sheet.write_number("B4", 0.725, book.add_format({"num_format": "0.00%"}))
        sheet.write("A5", "日期")
        sheet.write_datetime("B5", datetime(2026, 5, 12), book.add_format({"num_format": "yyyy-mm-dd"}))
        sheet.write("A6", "金额")
        sheet.write_number("B6", 32000, book.add_format({"num_format": '"¥"#,##0'}))
        sheet.write_row("D1", ["月份", "达标率"])
        sheet.write("D2", "6 月")
        sheet.write_number("E2", 0.654, book.add_format({"num_format": "0.0%"}))
        sheet.write("D3", "7 月")
        sheet.write_number("E3", 0.82, book.add_format({"num_format": "0.0%"}))


def rewrite_package(original, target, replacements):
    with ZipFile(original) as origin, ZipFile(target, "w") as output:
        for item in origin.infolist():
            edit = replacements.get(item.filename)
            data = origin.read(item)
            output.writestr(item, edit(data) if edit else data)
        for name, data in replacements.items():
            if name not in origin.namelist():
                output.writestr(name, data)


def add_smartart(original, target):
    diagram = "ppt/diagrams/data1.xml"
    rels_ns = "http://schemas.openxmlformats.org/package/2006/relationships"

    def add_frame(data):
        root = etree.fromstring(data)
        tree = root.find("p:cSld/p:spTree", NS)
        frame = etree.SubElement(tree, q("p:graphicFrame"))
        graphic = etree.SubElement(frame, q("a:graphic"))
        payload = etree.SubElement(graphic, q("a:graphicData"))
        etree.SubElement(payload, q("dgm:relIds")).set(q("r:dm"), "rId900")
        return etree.tostring(root)

    def add_relation(data):
        root = etree.fromstring(data)
        etree.SubElement(root, "{" + rels_ns + "}Relationship", Id="rId900", Target="../diagrams/data1.xml",
                         Type=NS["r"] + "/diagramData")
        return etree.tostring(root)

    model = etree.Element(q("dgm:dataModel"), nsmap={"a": NS["a"], "dgm": NS["dgm"]})
    points = etree.SubElement(model, q("dgm:ptLst"))
    point = etree.SubElement(points, q("dgm:pt"))
    body = etree.SubElement(point, q("dgm:t"))
    paragraph = etree.SubElement(body, q("a:p"))
    etree.SubElement(etree.SubElement(paragraph, q("a:r")), q("a:t")).text = "方案进度 67%"
    rewrite_package(original, target, {"ppt/slides/slide1.xml": add_frame,
                                      "ppt/slides/_rels/slide1.xml.rels": add_relation,
                                      diagram: etree.tostring(model)})


def build_pdf(path, text=b"BT /F1 14 Tf 30 80 Td (Planned units 347.) Tj ET", unicode_map=b""):
    def pdf_stream(content):
        return b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"\nendstream"

    font = b"/ToUnicode 6 0 R " if unicode_map else b""
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               b"<< /Type /Pages /Count 1 /Kids [3 0 R] >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 360 180] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica " + font + b">>", pdf_stream(text)]
    if unicode_map:
        objects.append(pdf_stream(unicode_map))
    blob = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objects, 1):
        offsets.append(len(blob))
        blob.extend(f"{i} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(blob)
    blob.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    for offset in offsets:
        blob.extend(f"{offset:010} 00000 n \n".encode())
    blob.extend(f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    path.write_bytes(blob)


def invoke(script, *args):
    return subprocess.run([sys.executable, "-I", "-B", str(SCRIPTS / script), *map(str, args)],
                          encoding="utf-8", capture_output=True, check=False)


class NumbersTest(unittest.TestCase):
    def test_chinese_and_fraction(self):
        text = "百分之三十、三分之一、两成、一半、三十五"
        result = extract_numbers(text)
        self.assertEqual([n.raw for n in result], text.split("、"))
        self.assertEqual([n.value for n in result], [30, Decimal(100) / 3, 20, 50, 35])

    def test_currency_and_full_width(self):
        text = "超过 ￥３．２ 万元，¥32,000，32k"
        result = extract_numbers(text)
        self.assertEqual([n.raw for n in result], ["超过 ￥３．２ 万元", "¥32,000", "32k"])
        self.assertEqual([n.value for n in result], [32000] * 3)
        self.assertEqual((result[0].approx, result[0].dimension), ("超过", "cny"))

    def test_dates_ranges_and_arrow(self):
        result = extract_numbers("2026 年 1–11 月，7 → 3，2026-05-12，Q1–Q4，2026-05")
        self.assertEqual([n.dimension for n in result], ["year", "month-range", "scalar", "scalar",
                                                        "date", "quarter-range", "date-month"])
        self.assertEqual([n.values for n in result], [(2026,), (1, 11), (7,), (3,), (2026, 5, 12), (1, 4), (2026, 5)])

    def test_skip_number_word_fragments_and_page_references(self):
        result = extract_numbers("千分位，千万别乱写，详见第 3 页。1. 留存 45%")
        self.assertEqual([n.raw for n in result], ["1", "45%"])
        self.assertEqual([n.raw for n in extract_numbers("1. 留存 45%")], ["45%"])

    def test_skip_only_bracketed_click_markers(self):
        text = "〔点击 1〕留存 42%，〔点击２〕点击 3 次。"
        numbers = extract_numbers(text)
        self.assertEqual([n.raw for n in numbers], ["42%", "3"])
        self.assertTrue(all(text[n.start:n.end] == n.raw for n in numbers))


class MatchingTest(unittest.TestCase):
    def check(self, slide_text, *material_texts):
        index = SourceIndex([
            Material(Path(f"{i}.md"), f"{i}.md", [SourceUnit("第 1 行", text, "正文")])
            for i, text in enumerate(material_texts, 1)
        ])
        return assess(extract_numbers(slide_text)[0], index, slide_text, "")

    def test_sum_ratio_and_multiple_are_candidates(self):
        material = "上期处理 8 件、本期处理 20 件。"
        for statement, operands in (
            ("共处理 28 件", {"8", "20"}),
            ("上期占本期 40%", {"8", "20"}),
            ("本期是上期的 2.5 倍", {"8", "20"}),
        ):
            with self.subTest(statement=statement):
                result = self.check(statement, material)
                self.assertEqual((result["color"], result["method"]), ("黄", "arithmetic"))
                self.assertEqual({entry["number"] for entry in result["evidence"]}, operands)

    def test_split_sources_do_not_make_a_calculation(self):
        result = self.check("共处理 28 件", "上期处理 8 件。", "本期处理 20 件。")
        self.assertEqual((result["color"], result["method"]), ("红", "missing"))

    def test_qualifier_change_and_half_unit_limit(self):
        result = self.check("库存 40 万件", "库存约 40 万件。")
        self.assertEqual((result["color"], result["method"]), ("黄", "equivalent"))
        self.assertEqual(result["evidence"][0]["number"], "约 40 万")
        result = self.check("付费率 35%", "付费率 35.51%。")
        self.assertEqual(result["color"], "红")

    def test_prioritize_rounding_in_the_relevant_metric(self):
        result = self.check("激活转化率 35%", "优惠 35%。", "激活转化率 35.4%。")
        self.assertEqual((result["color"], result["method"]), ("黄", "rounding"))
        self.assertEqual(result["evidence"][0]["number"], "35.4%")

    def test_planned_period_matches_the_same_period(self):
        result = self.check("明年实验平台 Q1", "当年 Q1 初建实验平台。", "明年 Q1 开放。")
        self.assertEqual(result["evidence"][0]["file"], "2.md")

    def test_reversed_values_need_context_review(self):
        result = self.check("步骤数 3 → 7", "新手引导步骤数 7 → 3。")
        self.assertTrue(any("前后数字" in reason for reason in result["review_reasons"]))


class ChartContextTest(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory(prefix=".图表上下文测试-", dir=TESTS)
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)

    def audit(self, deck, notes):
        deck_path = self.root / "图表.pptx"
        deck.save(deck_path)
        source = self.root / "材料.md"
        source.write_text(notes, encoding="utf-8")
        return audit(deck_path, [source], None, self.root / "报告")

    def chart(self, slide, series_name, categories, numbers, x=0.3):
        points = CategoryChartData()
        points.categories = categories
        points.add_series(series_name, numbers)
        return slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(x), Inches(1.5),
                                      Inches(2.9), Inches(3), points).chart

    def test_calendar_ranges_support_axis_labels(self):
        examples = (("1–11 月", ["1 月", "3 月", "11 月"]),
                    ("1 至 11 月", ["1 月", "3 月", "10 月"]),
                    ("Q1–Q4", ["Q1", "Q2", "Q4"]))
        for interval, labels in examples:
            with self.subTest(interval=interval):
                deck = Presentation()
                slide = deck.slides.add_slide(deck.slide_layouts[6])
                self.chart(slide, "观测数", labels, [31] * len(labels))
                result = self.audit(deck, f"观测区间 {interval}，观测数 31。\n")
                axes = [r for r in result["rows"] if r["kind"] == "坐标轴标签"]
                self.assertEqual([r["number"] for r in axes], labels)
                self.assertEqual({(r["color"], r["method"], r["evidence"][0]["number"]) for r in axes},
                                 {("绿", "axis_range", interval)})
                self.assertEqual(result["summary"]["totals"]["绿"], 3)
                self.assertEqual(result["summary"]["axis_labels"]["绿"], 3)

    def test_axis_outside_range_and_dates_in_body_are_separate(self):
        deck = Presentation()
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        self.chart(slide, "测试量", ["3 月", "12 月"], [7, 7])
        textbox(slide, "新品 12 月上市")
        result = self.audit(deck, "测试量 7，统计期间 1–11 月。\n")
        axis = {r["number"]: r for r in result["rows"] if r["kind"] == "坐标轴标签"}
        self.assertEqual((axis["3 月"]["color"], axis["12 月"]["color"]), ("绿", "红"))
        body = next(r for r in result["rows"] if r["kind"] == "正文")
        self.assertEqual((body["number"], body["color"]), ("12 月", "红"))
        self.assertEqual(result["summary"]["totals"]["红"], 1)
        self.assertEqual(result["summary"]["risks"][0]["红"], 1)
        self.assertEqual(result["summary"]["axis_labels"]["红"], 1)
        markdown = (self.root / "报告" / "体检表.md").read_text(encoding="utf-8")
        self.assertIn("### 坐标轴标签", markdown)
        with (self.root / "报告" / "体检表.csv").open(encoding="utf-8", newline="") as stream:
            self.assertEqual(sum(row["类型"] == "坐标轴标签" for row in csv.DictReader(stream)), 2)

    def test_nearby_titles_with_percent_ten_thousand_and_minutes(self):
        deck = Presentation()
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        self.chart(slide, "完成率", ["甲", "乙"], [31, 30], x=0.3)
        self.chart(slide, "线上成交", ["乙"], [3.2], x=3.5)
        self.chart(slide, "平均耗时", ["丙"], [7], x=6.7)
        for x, caption in ((0.3, "完成率（%）"), (3.5, "线上成交（万）"), (6.7, "平均耗时 分钟")):
            item = slide.shapes.add_textbox(Inches(x), Inches(1.15), Inches(2.9), Inches(0.2))
            item.text_frame.text = caption
        notes = ("去年完成率 31%。\n- **图表**：完工结果｜完成率（%）：31、30｜记录日期 2025 年 6 月\n"
                 "线上成交 3.2 万。\n平均耗时 7 分钟。\n")
        result = self.audit(deck, notes)
        values = {r["text"]: r for r in result["rows"] if r["kind"] == "图表"}
        for label, unit, dimension, color in (("31", "%", "percent", "绿"), ("30", "%", "percent", "绿"),
                                               ("3.2", "万", "scalar", "绿"), ("7", "分钟", "second", "绿")):
            with self.subTest(unit=unit):
                self.assertEqual((values[label]["unit"], values[label]["dimension"], values[label]["color"]),
                                 (unit, dimension, color))
        self.assertEqual(values["31"]["evidence"][0]["quote"], "31、30")
        self.assertEqual(values["3.2"]["method"], "chart_unit")
        self.assertEqual(values["7"]["values"], ["420"])

    def test_value_axis_title_precedes_nearby_caption(self):
        deck = Presentation()
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        chart = self.chart(slide, "成功率", ["甲"], [31])
        chart.value_axis.has_title = True
        chart.value_axis.axis_title.text_frame.text = "成功率 %"
        textbox(slide, "另一个指标（分钟）", y=1.15, x=0.3)
        result = self.audit(deck, "成功率 31%。\n")
        value = next(r for r in result["rows"] if r["kind"] == "图表" and r["text"] == "31")
        self.assertEqual((value["color"], value["method"], value["unit"]), ("绿", "chart_unit", "%"))

    def test_chart_units_do_not_hide_precision_change(self):
        deck = Presentation()
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        self.chart(slide, "通过率", ["甲"], [31])
        textbox(slide, "通过率（%）", y=1.15, x=0.3)
        result = self.audit(deck, "通过率 31.0%。\n")
        value = next(r for r in result["rows"] if r["kind"] == "图表" and r["text"] == "31")
        self.assertEqual((value["color"], value["method"]), ("黄", "equivalent"))

    def test_decorative_year_can_omit_year_suffix(self):
        deck = Presentation()
        cover = deck.slides.add_slide(deck.slide_layouts[5])
        cover.shapes.title.text = "2026 年度总结"
        textbox(cover, "2026")
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        textbox(slide, "2026", name="装饰年份", y=2)
        textbox(slide, "累计交付 2026 个")
        result = self.audit(deck, "报告年份为 2026 年。\n")
        decorative = [r for r in result["rows"] if r["text"] == "2026"]
        self.assertEqual([(r["page"], r["color"], r["method"]) for r in decorative],
                         [(1, "绿", "year"), (2, "绿", "year")])
        total = next(r for r in result["rows"] if r["text"] == "累计交付 2026 个")
        self.assertEqual(total["color"], "红")

    def test_draft_notes_skip_click_markers_and_keep_original_text(self):
        deck = Presentation()
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        original_text = "〔点击 1〕\n〔点击２〕留存 42%。"
        slide.notes_slide.notes_text_frame.text = original_text
        result = self.audit(deck, "留存 42%。\n")
        rows = [r for r in result["rows"] if r["kind"] == "备注"]
        self.assertEqual([(r["number"], r["color"]) for r in rows], [("42%", "绿")])
        self.assertEqual(rows[0]["text"], "〔点击２〕留存 42%。")
        edited = self.root / "调整点击.pptx"
        slide.notes_slide.notes_text_frame.text = original_text.replace("点击 1", "点击 9")
        deck.save(edited)
        _, differences, _ = compare(self.root / "图表.pptx", edited)
        self.assertTrue(any("〔点击 9〕" in difference for difference in differences))

    def test_body_and_notes_months_use_the_range_or_exact_date(self):
        deck = Presentation()
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        textbox(slide, "监测区间到 11 月")
        slide.notes_slide.notes_text_frame.text = "客服组在 5 月周报里记录了投诉。"
        result = self.audit(deck, "监测区间 2026 年 1–11 月。\n客服组周报，2026 年 5 月。\n")
        rows = {r["number"]: r for r in result["rows"]}
        self.assertEqual((rows["11 月"]["color"], rows["11 月"]["method"], rows["11 月"]["evidence"][0]["number"]),
                         ("绿", "month_range", "1–11 月"))
        self.assertEqual((rows["5 月"]["color"], rows["5 月"]["method"], rows["5 月"]["evidence"][0]["number"]),
                         ("绿", "month_date", "2026 年 5 月"))

    def test_month_lookup_does_not_cross_explicit_years(self):
        deck = Presentation()
        slide = deck.slides.add_slide(deck.slide_layouts[5])
        slide.shapes.title.text = "2025 年发布安排"
        textbox(slide, "产品在 5 月发布")
        slide.notes_slide.notes_text_frame.text = "产品在 11 月发布。"
        result = self.audit(deck, "2026 年 5 月发布产品。\n产品发布期为 2025 年 1–4 月，2026 年 1–11 月。\n")
        rows = [r for r in result["rows"] if r["dimension"] == "month"]
        self.assertEqual([(r["number"], r["color"]) for r in rows], [("5 月", "红"), ("11 月", "红")])

    def test_source_unit_list_supports_body_and_notes_and_prefers_the_monthly_record(self):
        deck = Presentation()
        slide = deck.slides.add_slide(deck.slide_layouts[5])
        slide.shapes.title.text = "次月留存趋势"
        textbox(slide, "次月留存 4 月是 31%，5 月是 33%。")
        slide.notes_slide.notes_text_frame.text = "〔点击 1〕次月留存 6 月的柱子是 38%。"
        notes = ("去年次月留存为 38%。\n"
                 "- **图表**：4–6 月次月留存（%）：31、33、38……｜数据：增长看板。\n")
        result = self.audit(deck, notes)
        values = {r["number"]: r for r in result["rows"] if r["dimension"] == "percent"}
        self.assertEqual(set(values), {"31%", "33%", "38%"})
        self.assertEqual({(r["color"], r["method"], r["evidence"][0]["quote"]) for r in values.values()},
                         {("绿", "series_unit", "31、33、38")})
        self.assertEqual({r["kind"] for r in values.values()}, {"正文", "备注"})

    def test_series_unit_does_not_remove_precision_or_month_review(self):
        deck = Presentation()
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        textbox(slide, "次月留存 5 月为 31.0%。")
        slide.notes_slide.notes_text_frame.text = "次月留存 5 月为 38%。"
        notes = "5–6 月次月留存（%）：31、38。\n"
        result = self.audit(deck, notes)
        values = {r["number"]: r for r in result["rows"] if r["dimension"] == "percent"}
        self.assertEqual(values["31.0%"]["color"], "黄")
        self.assertTrue(any("材料的这个点是 6 月" in reason for reason in values["38%"]["review_reasons"]))


class AuditTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = TemporaryDirectory(prefix=".数字体检测试-", dir=TESTS)
        cls.addClassCleanup(cls.work.cleanup)
        cls.root = Path(cls.work.name)
        cls.original = cls.root / "原件.pptx"
        cls.restyle = cls.root / "换皮.pptx"
        cls.changed = cls.root / "改字.pptx"
        build_deck(cls.original)
        build_deck(cls.restyle, restyle=True)
        build_deck(cls.changed, changed=True)
        cls.files = cls.root / "材料"
        cls.files.mkdir()
        (cls.files / "原文.md").write_text(
            "激活率 54%。\n达标率下降 17 个百分点。\n留存从 31% 提到 42%。\n"
            "份额三分之一。\n小组进度 75%。\n剩余样品 804 个。\n方案进度 67%。\n", encoding="utf-8",
        )
        build_docx(cls.files / "原始稿.docx")
        build_xlsx(cls.files / "账册.xlsx")
        cls.transcript = cls.root / "口述.txt"
        cls.transcript.write_text("活动用户大概三十个，不对，三十五个。\n", encoding="utf-8")
        cls.reports = cls.root / "报告"
        cls.data = audit(cls.original, [cls.files], cls.transcript, cls.reports)

    def find(self, text):
        return next(row for row in self.data["rows"] if row["text"] == text)

    def test_exact_and_reference_line(self):
        row = self.find("激活率 54%")
        self.assertEqual(row["color"], "绿")
        self.assertEqual((row["evidence"][0]["file"], row["evidence"][0]["location"]), ("原文.md", "第 1 行"))

    def test_rounding_and_docx_paragraph(self):
        row = self.find("付费转化率 35%")
        self.assertEqual((row["color"], row["method"]), ("黄", "rounding"))
        self.assertEqual((row["evidence"][0]["number"], row["evidence"][0]["location"]), ("35.4%", "第 2 段"))

    def test_unit_conversion_and_xlsx_cell(self):
        row = self.find("新增用户 3.2 万")
        self.assertEqual((row["color"], row["method"]), ("黄", "equivalent"))
        self.assertEqual((row["evidence"][0]["number"], row["evidence"][0]["location"]), ("32000", "表「业务数据」 B2"))

    def test_percentage_point_mistake(self):
        row = self.find("达标率下降 17%")
        self.assertEqual((row["color"], row["method"]), ("黄", "equivalent"))
        self.assertEqual(row["evidence"][0]["number"], "17 个百分点")
        self.assertIn("混用", row["explanation"])

    def test_derived_difference(self):
        row = self.find("留存提升 11 个百分点")
        self.assertEqual((row["color"], row["method"]), ("黄", "arithmetic"))
        self.assertEqual([item["number"] for item in row["evidence"]], ["42%", "31%"])

    def test_missing_value(self):
        row = self.find("凭空满意度 987654.321%")
        self.assertEqual((row["color"], row["method"]), ("红", "missing"))

    def test_forecast_needs_review_with_context(self):
        row = self.find("出货已达成 66%")
        self.assertEqual(row["color"], "绿")
        self.assertTrue(any("说过头" in reason for reason in row["review_reasons"]))
        self.assertIn("月底再核实实绩。", row["evidence"][0]["after"])
        self.assertIn("先看本季供应情况。", row["evidence"][0]["before"])
        md = (self.reports / "需要你判断.md").read_text(encoding="utf-8")
        self.assertIn("出货已达成 66%", md)
        self.assertIn("预计本季出货 66%", md)

    def test_correction(self):
        row = self.find("活动用户 30 个")
        self.assertEqual((row["color"], row["method"]), ("黄", "correction"))
        self.assertEqual([item["number"] for item in row["evidence"]], ["大概三十", "三十五"])
        self.assertTrue(row["evidence"][1]["transcript"])

    def test_fraction_approximation(self):
        row = self.find("份额 33%")
        self.assertEqual((row["color"], row["method"]), ("黄", "rounding"))
        self.assertEqual(row["evidence"][0]["number"], "三分之一")

    def test_xlsx_display_format(self):
        row = self.find("覆盖率 72.50%")
        self.assertEqual((row["color"], row["evidence"][0]["number"]), ("绿", "72.50%"))
        files, warnings = load_materials([(self.files / "账册.xlsx", "账册.xlsx")], None, "")
        self.assertEqual(warnings, [])
        cell_texts = {unit.location: unit.text for unit in files[0].units}
        self.assertEqual(cell_texts["表「业务数据」 B5"], "2026-05-12")
        self.assertEqual(cell_texts["表「业务数据」 B6"], "¥32,000")

    def test_ignore_page_numbers_and_read_group(self):
        self.assertFalse({"05", "2 / 12", "26"} & {row["text"] for row in self.data["rows"]})
        self.assertEqual(self.find("小组进度 75%")["color"], "绿")

    def test_all_table_rows(self):
        row = self.find("276")
        self.assertEqual((row["kind"], row["color"]), ("表格", "绿"))
        self.assertIn("第 6 行", row["location"])

    def test_chart_categories_and_formatted_values(self):
        for expected, kind in (("6 月", "坐标轴标签"), ("7 月", "坐标轴标签"), ("65.4%", "图表"), ("82.0%", "图表")):
            rows = [row for row in self.data["rows"] if row["kind"] == kind and row["text"] == expected]
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["color"], "绿")
        self.assertEqual(self.find("65.4%")["stored_chart_value"], "0.654")
        self.assertFalse(any(row["kind"] == "图表内嵌表" for row in self.data["rows"]))

    def test_chart_without_cache_and_changed_workbook(self):
        def remove_cache(data):
            root = etree.fromstring(data)
            cache = root.find(".//c:val/c:numRef/c:numCache", NS)
            cache.getparent().remove(cache)
            return etree.tostring(root)

        no_cache = self.root / "无缓存.pptx"
        chart_name = "ppt/charts/chart1.xml"
        rewrite_package(self.original, no_cache, {chart_name: remove_cache})
        categories = [block.text for block in read_deck(no_cache).slides[0].blocks if block.kind == "图表"]
        self.assertIn("65.4%", categories)
        self.assertEqual(read_deck(no_cache).warnings, [])

        def change_workbook(data):
            result = BytesIO()
            with ZipFile(BytesIO(data)) as original, ZipFile(result, "w") as output:
                for item in original.infolist():
                    content = original.read(item)
                    if item.filename == "xl/worksheets/sheet1.xml":
                        root = etree.fromstring(content)
                        root.find(".//x:c[@r='B2']/x:v", NS).text = "0.791"
                        content = etree.tostring(root)
                    output.writestr(item, content)
            return result.getvalue()

        with ZipFile(self.original) as package:
            workbook_path = next(name for name in package.namelist() if name.endswith(".xlsx"))
        stale = self.root / "缓存和工作表不同.pptx"
        rewrite_package(self.original, stale, {workbook_path: change_workbook})
        blocks = read_deck(stale).slides[0].blocks
        self.assertTrue(any(b.kind == "图表" and b.text == "65.4%" for b in blocks))
        self.assertTrue(any(b.kind == "图表内嵌表" and b.text == "79.1%" and b.audit for b in blocks))
        _, differences, warnings = compare(self.original, stale)
        self.assertEqual(warnings, [])
        self.assertTrue(any("内嵌表" in difference and "79.1%" in difference for difference in differences))

    def test_chart_hidden_precision(self):
        def round_labels(data):
            root = etree.fromstring(data)
            fmt = root.find(".//c:val/c:numRef/c:numCache/c:formatCode", NS)
            fmt.text = "0%"
            return etree.tostring(root)

        target = self.root / "隐藏精度.pptx"
        rewrite_package(self.original, target, {"ppt/charts/chart1.xml": round_labels})
        blocks = read_deck(target).slides[0].blocks
        self.assertTrue(any(b.kind == "图表" and b.text == "65%" for b in blocks))
        self.assertTrue(any(b.kind == "图表" and b.text == "65.4%" and "原始精度" in b.location for b in blocks))

    def test_read_smartart(self):
        target = self.root / "含图示.pptx"
        add_smartart(self.original, target)
        data = audit(target, [self.files], self.transcript, self.root / "图示报告")
        row = next(row for row in data["rows"] if row["kind"] == "SmartArt")
        self.assertEqual((row["number"], row["color"]), ("67%", "绿"))

    def test_notes_can_be_disabled(self):
        row = self.find("剩余样品 804 个")
        self.assertEqual((row["kind"], row["color"]), ("备注", "绿"))
        data = audit(self.original, [self.files], self.transcript, self.root / "不读备注", include_notes=False)
        self.assertFalse(any(row["kind"] == "备注" for row in data["rows"]))

    def test_pending_page(self):
        self.assertEqual(self.data["summary"]["totals"]["已标待核"], 2)
        self.assertEqual({(row["number"], row["color"]) for row in self.data["rows"] if row["page"] == 2},
                         {("99.8%", "已标待核"), ("15 分钟", "已标待核")})

    def test_backup_and_all_reports(self):
        backup = self.reports / self.data["backup"]
        self.assertEqual(backup.read_bytes(), self.original.read_bytes())
        self.assertEqual(self.data["sha256"], hashlib.sha256(self.original.read_bytes()).hexdigest())
        self.assertTrue(all((self.reports / name).is_file() for name in OUTPUTS))
        with (self.reports / "体检表.csv").open(encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), len(self.data["rows"]))
        self.assertEqual(next(row["备注"] for row in rows if row["数字"] == "804"), "是")

    def test_apply_review_synchronizes_reports(self):
        row = self.find("出货已达成 66%")
        review = self.root / "复核记录.json"
        review.write_text(json.dumps([{"id": row["id"], "color": "红", "fact_issue": "说过头",
                                       "reason": "原文说预计，PPT 写成已达成。"}], ensure_ascii=False), encoding="utf-8")
        updated = self.root / "复核后"
        receipt = invoke("apply_review.py", self.reports / "体检.json", review, "--out", updated)
        self.assertEqual(receipt.returncode, 0, receipt.stderr)
        output = json.loads((updated / "体检.json").read_text(encoding="utf-8"))
        item = next(r for r in output["rows"] if r["id"] == row["id"])
        self.assertEqual((item["color"], item["fact_issue"], item["review"]["initial_color"]), ("红", "说过头", "绿"))
        self.assertEqual(output["summary"]["totals"]["红"], self.data["summary"]["totals"]["红"] + 1)
        self.assertTrue((updated / output["backup"]).is_file())
        self.assertIn("原文说预计，PPT 写成已达成。", (updated / "体检表.md").read_text(encoding="utf-8"))

    def test_compare_reskin(self):
        completed = invoke("compare_text.py", self.original, self.restyle)
        self.assertEqual(completed.returncode, 0, completed.stdout)
        self.assertIn("一字未改", completed.stdout)

    def test_compare_changed_text_table_chart_and_notes(self):
        completed = invoke("compare_text.py", self.original, self.changed)
        self.assertEqual(completed.returncode, 1, completed.stdout)
        for word in ("第 1 页", "激活率 55%", "第 6 行第 2 列", "83.0%", "剩余样品 805 个"):
            self.assertIn(word, completed.stdout)

    def test_pdf_availability_and_skip_warning(self):
        path = self.root / "记录.pdf"
        build_pdf(path)
        try:
            import pypdfium2  # noqa: F401
        except (ImportError, OSError):
            self.skipTest("当前环境未安装可用的 pypdfium2")
        files, warnings = load_materials([(path, path.name)], None, "")
        self.assertEqual(warnings, [])
        self.assertEqual((files[0].units[0].location, files[0].units[0].text), ("第 1 页", "Planned units 347."))
        with patch.dict(sys.modules, {"pypdfium2": None}):
            files, warnings = load_materials([(path, path.name)], None, "")
        self.assertFalse(files)
        self.assertEqual(sum("已跳过 PDF" in warning for warning in warnings), 1)

    def test_csv_and_pptx_as_material(self):
        path = self.root / "值.csv"
        path.write_text('项目,覆盖率（%）\n招募,72.5\n', encoding="utf-8")
        files, warnings = load_materials([(path, path.name), (self.original, self.original.name)], None, "")
        self.assertEqual(warnings, [])
        cell = next(unit for unit in files[0].units if unit.text == "72.5")
        self.assertEqual((cell.location, cell.hint.dimension), ("第 2 行第 2 列", "percent"))
        self.assertFalse(any("99.8%" in unit.text for unit in files[1].units))

    def test_cli_help_and_errors(self):
        for script in ("audit_numbers.py", "compare_text.py", "apply_review.py"):
            with self.subTest(script=script):
                result = invoke(script, "--help")
                self.assertEqual(result.returncode, 0)
                self.assertIn("usage:", result.stdout)
        result = invoke("audit_numbers.py", self.root / "不存在.pptx", "--materials", self.files, "--out", self.reports)
        self.assertEqual(result.returncode, 1)
        self.assertIn("请指定一个现有的 .pptx", result.stderr)
        self.assertNotIn("Traceback", result.stderr)


class ShapeRolesTest(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.material = self.root / "材料.txt"
        self.material.write_text("投诉率 0.31%。\n", encoding="utf-8")

    def mark(self, shape, *, uri="{5467A82D-9466-4EF9-AECF-FA049D728846}",
             namespace="urn:pptkit:deck:0.2", **attributes):
        properties = shape._element.find("./*/p:cNvPr", NS)
        extensions = etree.SubElement(properties, q("a:extLst"))
        ext = etree.SubElement(extensions, q("a:ext"), uri=uri)
        etree.SubElement(ext, f"{{{namespace}}}contract", attributes)

    def sample(self, filename, *, marked, header="2026 年度述职"):
        deck = Presentation()
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        shapes = [
            (textbox(slide, header, y=0.2, name="书眉"), {"layer": "frame"}),
            (textbox(slide, "26", y=0.5, name="水印"), {"layer": "decor"}),
            (textbox(slide, "数据：第 38 周周报", y=5, name="出处"), {"layer": "content", "el": "source"}),
            (textbox(slide, "投诉率 0.31%", name="正文"), {"layer": "content", "field": "rows.0.label"}),
        ]
        if marked:
            for shape, attributes in shapes:
                self.mark(shape, **attributes)
        path = self.root / filename
        deck.save(path)
        return path

    def test_tagged_book_header_watermark_and_source_are_not_audited(self):
        path = self.sample("带标记.pptx", marked=True)
        out = self.root / "体检"
        result = invoke("audit_numbers.py", path, "--materials", self.material, "--out", out)
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads((out / "体检.json").read_text(encoding="utf-8"))
        self.assertEqual([(row["number"], row["color"]) for row in data["rows"]], [("0.31%", "绿")])
        self.assertEqual(data["skipped_shapes"], {
            "total": 3, "by_reason": {"layer_frame": 1, "layer_decor": 1, "el_source": 1},
        })
        self.assertNotIn("2026 年度述职", data["rows"][0]["ppt_context"])
        text = (out / "体检表.md").read_text(encoding="utf-8")
        self.assertIn("页框、出处、水印上的字没有当数据查，共 3 处。", text.split("## 第 1 页")[0])

    def test_untagged_shapes_are_audited_as_before(self):
        path = self.sample("无标记.pptx", marked=False)
        data = audit(path, [self.material], None, self.root / "体检")
        self.assertEqual([row["number"] for row in data["rows"]], ["2026 年", "26", "38 周", "0.31%"])
        self.assertEqual(data["skipped_shapes"], {"total": 0, "by_reason": {}})

    def test_nested_groups_inherit_skip_and_fields_skip_individually(self):
        deck = Presentation()
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        group = slide.shapes.add_group_shape()
        self.mark(group, layer="bg")
        textbox(group, "待核 45%\n另一段 74%", name="标题")
        textbox(group, "")
        inner = group.shapes.add_group_shape()
        self.mark(inner, layer="content")
        self.mark(textbox(inner, "内层 55%"), layer="content", field="rows.1.label")
        self.mark(textbox(slide, "固定 75%"), layer="content", field="fixed")
        self.mark(textbox(slide, "页框 77%"), layer="content", field="frame")
        self.mark(textbox(slide, "其他扩展 35%"), uri="{00000000-0000-0000-0000-000000000000}", layer="frame")
        self.mark(textbox(slide, "其他命名空间 47%"), namespace="urn:example:deck", layer="frame")
        textbox(slide, "投诉率 0.31%")
        path = self.root / "组合.pptx"
        deck.save(path)

        data = audit(path, [self.material], None, self.root / "体检")
        self.assertEqual([row["number"] for row in data["rows"]], ["35%", "47%", "0.31%"])
        self.assertFalse(data["slides"][0]["pending"])
        self.assertEqual(data["rows"][-1]["color"], "绿")
        self.assertEqual(data["skipped_shapes"], {
            "total": 4, "by_reason": {"layer_bg": 2, "field_frame": 1, "field_fixed": 1},
        })

    def test_excluded_frame_is_still_visible_to_text_comparison_and_backup_check(self):
        before = self.sample("换皮前.pptx", marked=True)
        after = self.sample("换皮后.pptx", marked=True, header="2027 年度述职")
        _, differences, warnings = compare(before, after)
        self.assertEqual(warnings, [])
        self.assertTrue(any("2026 年度述职" in difference for difference in differences))
        self.assertTrue(any("2027 年度述职" in difference for difference in differences))
        materials, warnings = load_materials([(before, before.name)], None, "")
        self.assertEqual(warnings, [])
        self.assertEqual([unit.text for unit in materials[0].units], ["投诉率 0.31%"])

        exclusions = self.root / "排除.txt"
        exclusions.write_text("2026 年度述职\n", encoding="utf-8")
        out = self.root / "体检"
        data = audit(before, [self.material], None, out, exclude=exclusions)
        self.assertEqual(data["backup"], "")
        self.assertFalse(list(out.rglob("*.pptx")))


class RestrictedAuditTest(unittest.TestCase):
    manual = "去年预算超了 12 万，这个别写"
    marked = "总部会员年报（内部，勿外传）：华东区会员人均年消费 486 元，比全国平均高 18%。"
    cell = "未公布库存 773 箱（保 密）"
    normal = "内部系统上线了 3 个功能"
    public_line = "公开：仓库本周登记 48 件。"
    private_line = "内部：暂存配件待核 35 件。"

    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.materials = self.root / "资料"
        self.materials.mkdir()
        self.transcript = self.materials / "口述.txt"
        self.transcript.write_text(f"{self.manual}。{self.normal}。\n本季度预计新增 7 个功能。\n", encoding="utf-8")
        self.exclude = self.materials / "排除.txt"
        self.exclude.write_text("\ufeff   # 清单注释 9876\n\n  去 年预算超了12\t万，这个别写  \n", encoding="utf-8")
        (self.materials / "周报.md").write_text(f"# 周报\n{self.marked}\n正常数据已归档。\n", encoding="utf-8")
        with Workbook(self.materials / "清点.xlsx") as book:
            sheet = book.add_worksheet("盘点")
            sheet.write_row("A1", ["类别", "公开数字"])
            sheet.write_row("A2", [self.cell, "当前公开盘点 29 项"])

    def deck(self, name, *statements, title="经营简报", notes=""):
        path = self.root / name
        deck = Presentation()
        slide = deck.slides.add_slide(deck.slide_layouts[5])
        slide.shapes.title.text = title
        for i, statement in enumerate(statements):
            textbox(slide, statement, y=1 + i * 0.3)
        if notes:
            slide.notes_slide.notes_text_frame.text = notes
        deck.save(path)
        return path

    def run_audit(self, deck, name, *options):
        out = self.root / name
        run = invoke("audit_numbers.py", deck, "--materials", self.materials, "--transcript", self.transcript,
                     "--exclude", self.exclude, "--out", out, *options)
        self.assertEqual(run.returncode, 0, run.stderr)
        return out, json.loads((out / "体检.json").read_text(encoding="utf-8"))

    def assert_reports_clean(self, out, *phrases):
        for name in OUTPUTS:
            with self.subTest(report=name):
                text = compact((out / name).read_text(encoding="utf-8"))
                for phrase in phrases:
                    normalized = compact(phrase)
                    size = min(8, len(normalized))
                    for start in range(len(normalized) - size + 1):
                        self.assertNotIn(normalized[start:start + size], text)

    def assert_multiline_material_matches_txt(self, material):
        reference = self.root / "换行.txt"
        reference.write_text(f"{self.public_line}\n{self.private_line}\n", encoding="utf-8")
        deck = self.deck("换行核对.pptx", "仓库本周登记 48 件", "暂存配件 35 件")
        for path in (reference, material):
            with self.subTest(material=path.name):
                out = self.root / f"体检-{path.suffix[1:]}"
                data = audit(deck, [path], None, out)
                self.assertEqual(data["exclusions"]["automatic"], 1)
                public, private = data["rows"]
                self.assertEqual((public["number"], public["color"]), ("48", "绿"))
                self.assertEqual(public["evidence"][0]["quote"], self.public_line)
                self.assertEqual((private["number"], private["color"], private["method"]), ("35", "红", "restricted"))
                self.assertEqual(private["evidence"], [])
                self.assert_reports_clean(out, self.private_line)

    def test_multiline_workbook_cell_matches_plain_text(self):
        path = self.root / "换行.xlsx"
        with Workbook(path) as book:
            book.add_worksheet("摘要").write("A1", f"{self.public_line}\n{self.private_line}")
        self.assert_multiline_material_matches_txt(path)

    def test_multiline_csv_field_matches_plain_text(self):
        path = self.root / "换行.csv"
        with path.open("w", encoding="utf-8", newline="") as stream:
            csv.writer(stream).writerow([f"{self.public_line}\r\n{self.private_line}"])
        self.assert_multiline_material_matches_txt(path)

    def test_document_soft_break_matches_plain_text(self):
        path = self.root / "换行.docx"
        document = etree.Element(q("w:document"), nsmap={"w": NS["w"]})
        body = etree.SubElement(document, q("w:body"))
        paragraph = etree.SubElement(body, q("w:p"))
        run = etree.SubElement(paragraph, q("w:r"))
        etree.SubElement(run, q("w:t")).text = self.public_line
        etree.SubElement(run, q("w:br"))
        etree.SubElement(run, q("w:t")).text = self.private_line
        with ZipFile(path, "w") as package:
            package.writestr("word/document.xml", etree.tostring(document))
        self.assert_multiline_material_matches_txt(path)

    def test_presentation_soft_break_matches_plain_text(self):
        path = self.deck("换行材料.pptx", title=f"{self.public_line}\v{self.private_line}")
        self.assert_multiline_material_matches_txt(path)

    def test_presentation_table_standalone_label_stays_out_of_neighbor_context(self):
        path = self.root / "整格.pptx"
        source = Presentation()
        slide = source.slides.add_slide(source.slide_layouts[5])
        slide.shapes.title.text = "数据表"
        table = slide.shapes.add_table(2, 2, Inches(0), Inches(2), Inches(5), Inches(1)).table
        table.cell(0, 0).text, table.cell(0, 1).text = "类别", "内部"
        table.cell(1, 0).text, table.cell(1, 1).text = "内部", self.public_line
        source.save(path)
        deck = self.deck("核对.pptx", "仓库本周登记 48 件")
        out = self.root / "体检"
        data = audit(deck, [path], None, out)
        self.assertEqual(data["exclusions"]["automatic"], 2)
        row, = data["rows"]
        self.assertEqual(row["color"], "绿")
        self.assertEqual(row["evidence"][0]["quote"], self.public_line)
        self.assertEqual(row["evidence"][0]["context"], "数据表")
        self.assertNotIn("内部", row["evidence"][0]["before"] + row["evidence"][0]["after"])

    def test_unused_restricted_passages_stay_out_of_all_reports(self):
        deck = self.deck("未使用.pptx", self.normal, "当前公开盘点 29 项", "本季度已新增 7 个功能")
        out, data = self.run_audit(deck, "体检")
        self.assertEqual(list(data)[:2], ["schema", "exclusions"])
        self.assertEqual(data["exclusions"], {
            "manual": 1, "manual_file": "排除.txt", "automatic": 2,
            "automatic_by_file": [{"file": "周报.md", "count": 1}, {"file": "清点.xlsx", "count": 1}],
            "fallback_replacements": 0,
        })
        by_number = {row["number"]: row for row in data["rows"]}
        self.assertEqual(by_number["3"]["color"], "绿")
        self.assertEqual(by_number["3"]["evidence"][0]["quote"], self.normal + "。")
        self.assertEqual(by_number["29"]["color"], "绿")
        self.assert_reports_clean(out, self.manual, self.marked, self.cell)
        for name in OUTPUTS:
            content = (out / name).read_text(encoding="utf-8")
            self.assertIsNone(re.search(r"\b486\b|18%|12\s*万|\b773\b|\b9876\b", content))
        self.assertNotIn("排除.txt", {material["file"] for material in data["materials"]})

    def test_restricted_values_are_red_without_quotes_or_neighbors(self):
        deck = self.deck("使用.pptx", "华东区消费 486", "预算超支 12 万", "库存 773 箱", self.normal)
        out, data = self.run_audit(deck, "体检")
        red = [row for row in data["rows"] if row["color"] == "红"]
        self.assertEqual({row["number"] for row in red}, {"486", "12 万", "773"})
        for row in red:
            self.assertEqual(row["explanation"], "只在受限内容里出现（用户说别写，或者材料标着不外传）")
            self.assertEqual(row["evidence"], [])
            self.assertEqual(row["alternatives"], [])
        with (out / "体检表.csv").open(encoding="utf-8", newline="") as stream:
            self.assertTrue(all(not row["出处或原值"] for row in csv.DictReader(stream) if row["颜色"] == "红"))
        self.assert_reports_clean(out, self.manual, self.marked, self.cell)
        self.assertEqual(data["exclusions"]["fallback_replacements"], 0)

    def test_automatic_switch_still_honors_manual_exclusion(self):
        deck = self.deck("使用.pptx", "华东区会员人均年消费 486 元", "预算超支 12 万")
        out, data = self.run_audit(deck, "关闭自动", "--no-auto-exclude")
        by_number = {row["number"]: row for row in data["rows"]}
        self.assertEqual(by_number["486 元"]["color"], "绿")
        self.assertIn("勿外传", by_number["486 元"]["evidence"][0]["quote"])
        self.assertEqual(by_number["12 万"]["method"], "restricted")
        self.assertEqual(data["exclusions"]["automatic"], 0)
        self.assertEqual(data["exclusions"]["fallback_replacements"], 0)
        self.assert_reports_clean(out, self.manual)

    def test_internal_tags_and_group_markers_preserve_normal_business_words(self):
        private = (
            ("【仅限本组】积压货物尚有 815 件。", "积压货物 815 件", "815"),
            ("（内部）清点误差合计 916 件。", "清点误差 916 件", "916"),
            ("内部：上月丢件达到 817 件。", "上月丢件 817 件", "817"),
            ("内部: 本月补发数量为 918 件。", "本月补发 918 件", "918"),
            ("复盘付费率 [内部] 91.19%。", "复盘付费率 91.19%", "91.19%"),
            ("未发布调拨数量 (内部) 920 件。", "计划调拨 920 件", "920"),
        )
        normal = (self.normal, "内部流程平均耗时 45 秒", "内部培训覆盖 46%", "公开产能 61 件")
        (self.materials / "标签.txt").write_text(
            "\n".join([*(line for line, _, _ in private), *normal[1:3]]), encoding="utf-8"
        )
        table_row = "| 内部 | 复盘增量 923 件 |"
        (self.materials / "表.md").write_text(f"| 分类 | 摘要 |\n| --- | --- |\n{table_row}\n", encoding="utf-8")
        with Workbook(self.materials / "标签.xlsx") as book:
            sheet = book.add_worksheet("数据")
            sheet.write_row("A1", ["内 部", normal[-1]])
        document = etree.Element(q("w:document"), nsmap={"w": NS["w"]})
        cell = document
        for node in ("body", "tbl", "tr", "tc", "p", "r", "t"):
            cell = etree.SubElement(cell, q(f"w:{node}"))
        cell.text = "内部"
        with ZipFile(self.materials / "标签.docx", "w") as package:
            package.writestr("word/document.xml", etree.tostring(document))

        deck = self.deck("使用.pptx", *(claim for _, claim, _ in private), "增量 923 件", *normal)
        out, data = self.run_audit(deck, "体检")
        by_number = {row["number"]: row for row in data["rows"]}
        for number in [*(number for _, _, number in private), "923"]:
            self.assertEqual(by_number[number]["method"], "restricted")
            self.assertEqual(by_number[number]["evidence"], [])
        for number, wording in zip(("3", "45 秒", "46%", "61"), normal):
            row = by_number[number]
            self.assertEqual(row["color"], "绿")
            self.assertIn(wording, row["evidence"][0]["quote"])
        self.assert_reports_clean(out, *(line for line, _, _ in private), table_row)
        selected = {row["file"]: row["count"] for row in data["exclusions"]["automatic_by_file"]}
        self.assertEqual((selected["表.md"], selected["标签.xlsx"], selected["标签.docx"]), (1, 1, 1))
        self.assertIn("2", data[FINGERPRINTS_FIELD]["short_sha256"])

    def test_public_occurrence_of_same_value_takes_precedence(self):
        (self.materials / "可引用.txt").write_text("公开消费数据为 486 元。\n", encoding="utf-8")
        out, data = self.run_audit(self.deck("使用.pptx", "公开消费数据为 486 元"), "体检")
        row, = data["rows"]
        self.assertEqual((row["color"], row["evidence"][0]["file"]), ("绿", "可引用.txt"))
        self.assertEqual(data["exclusions"]["fallback_replacements"], 0)
        self.assert_reports_clean(out, self.manual, self.marked, self.cell)

    def test_copied_ppt_text_and_unchecked_notes_stay_out(self):
        deck = self.deck("使用.pptx", "预算超支 12 万", title=self.marked, notes=self.manual)
        out, data = self.run_audit(deck, "体检", "--no-notes")
        self.assertIn(REDACTED, data["slides"][0]["title"])
        self.assertEqual(data["backup"], "")
        self.assertFalse(list(out.rglob("*.pptx")))
        self.assert_reports_clean(out, self.manual, self.marked, self.cell)
        self.assertEqual(data["exclusions"]["fallback_replacements"], 0)
        notes_only = self.deck("仅备注.pptx", self.normal, notes=self.manual)
        notes_out, notes_data = self.run_audit(notes_only, "忽略备注", "--no-notes")
        self.assertFalse(list(notes_out.rglob("*.pptx")))
        self.assertEqual(notes_data["exclusions"]["fallback_replacements"], 0)

    def test_reused_output_removes_only_tool_backups(self):
        deck = self.deck("原件.pptx", self.normal, title=self.manual)
        out = self.root / "复用输出"
        run = invoke("audit_numbers.py", deck, "--materials", self.materials, "--transcript", self.transcript, "--out", out)
        self.assertEqual(run.returncode, 0, run.stderr)
        first = json.loads((out / "体检.json").read_text(encoding="utf-8"))
        self.assertEqual(first["old_backups_removed"], 0)
        old_backup = out / first["backup"]
        self.assertEqual(old_backup.read_bytes(), deck.read_bytes())
        other_file = old_backup.parent / "手工副本.pptx"
        matching_dir = old_backup.parent / "目录.0123456789abcdef.pptx"
        matching_dir.mkdir()
        nested_file = matching_dir / "子文件.0123456789abcdef.pptx"
        for file in (other_file, nested_file):
            file.write_bytes(b"keep this copy")

        _, second = self.run_audit(deck, out.name)
        self.assertEqual(second["old_backups_removed"], 1)
        self.assertEqual(second["backup"], "")
        self.assertFalse(old_backup.exists())
        self.assertEqual(set(old_backup.parent.iterdir()), {other_file, matching_dir})
        for file in (other_file, nested_file):
            self.assertEqual(file.read_bytes(), b"keep this copy")
        self.assert_reports_clean(out, self.manual, self.marked, self.cell)

    def test_only_recorded_backups_are_removed_and_digest_mismatches_are_kept(self):
        first_out, first = self.run_audit(self.deck("先前.pptx", self.normal), "体检")
        recorded = first_out / first["backup"]
        fake = recorded.parent / f"外来副本.{first['sha256'][:16]}.pptx"
        fake.write_bytes(b"not the recorded digest")
        _, second = self.run_audit(self.deck("本轮.pptx", self.normal), first_out.name)
        self.assertEqual((second["old_backups_removed"], second["old_backups_skipped"]), (1, 1))
        self.assertFalse(recorded.exists())
        self.assertEqual(fake.read_bytes(), b"not the recorded digest")

        recorded = first_out / second["backup"]
        recorded.write_bytes(b"a different file now")
        _, third = self.run_audit(self.root / "本轮.pptx", first_out.name)
        self.assertEqual((third["old_backups_removed"], third["old_backups_skipped"]), (0, 2))
        self.assertEqual(recorded.read_bytes(), b"a different file now")
        self.assertNotEqual(third["backup"], second["backup"])
        self.assertEqual((first_out / third["backup"]).read_bytes(), (self.root / "本轮.pptx").read_bytes())

    def test_report_salt_is_unique_and_stores_only_fragment_digests(self):
        deck = self.deck("原件.pptx", self.normal)
        out, first = self.run_audit(deck, "初检一")
        _, second = self.run_audit(deck, "初检二")
        index = first[FINGERPRINTS_FIELD]
        self.assertEqual(set(index), {"salt", "sha256", "short_sha256", "initial_sha256"})
        self.assertEqual(index["short_sha256"], {})
        self.assertRegex(index["salt"], r"^[0-9a-f]{32}$")
        self.assertNotEqual(index["salt"], second[FINGERPRINTS_FIELD]["salt"])
        salt = bytes.fromhex(index["salt"])
        passages = [compact(text) for text in (self.manual, self.marked, self.cell)]
        expected = {hashlib.sha256(salt + passage[i:i + 8].encode("utf-8")).hexdigest()
                    for passage in passages for i in range(len(passage) - 7)}
        self.assertEqual(index["sha256"], sorted(expected))
        self.assertEqual(index["initial_sha256"], sorted(hashlib.sha256(salt + passage.encode("utf-8")).hexdigest()
                                                        for passage in passages))
        self.assert_reports_clean(out, self.manual, self.marked, self.cell)

    def test_review_masks_saved_excerpts_without_exclude_and_counts_them(self):
        out, first = self.run_audit(self.deck("原件.pptx", self.normal), "初检")
        self.exclude.unlink()
        auto_excerpt = "华 东区会员\t人均年消费"
        manual_excerpt = compact(self.manual)[:10]
        decisions = self.root / "复核.json"
        decisions.write_text(json.dumps([{
            "id": first["rows"][0]["id"], "color": "红", "fact_issue": "编的",
            "reason": f"需要补证。{auto_excerpt}。",
            "evidence": [{"file": "手工复核.md", "location": "第 1 行", "quote": f"摘录 {manual_excerpt}"}],
        }], ensure_ascii=False), encoding="utf-8")
        run = invoke("apply_review.py", out / "体检.json", decisions)
        self.assertEqual(run.returncode, 0, run.stderr)
        updated = json.loads((out / "体检.json").read_text(encoding="utf-8"))
        self.assertEqual(first[FINGERPRINTS_FIELD], updated[FINGERPRINTS_FIELD])
        self.assertEqual(updated["exclusions"]["fallback_replacements"], 2)
        self.assertEqual(updated["rows"][0]["review"]["reason"], f"需要补证。{REDACTED}。")
        self.assertEqual(updated["rows"][0]["evidence"][0]["quote"], f"摘录 {REDACTED}")
        self.assert_reports_clean(out, self.marked, self.manual, self.cell)
        for name in OUTPUTS:
            self.assertIn(REDACTED, (out / name).read_text(encoding="utf-8"))

    def test_review_uses_narrower_exclude_alongside_saved_fingerprints(self):
        extra = "复核新增未公开记录"
        self.exclude.write_text(f"{self.manual}\n{extra}\n", encoding="utf-8")
        out, first = self.run_audit(self.deck("原件.pptx", self.normal), "初检")
        self.exclude.write_text("复核 新增未公开记录", encoding="utf-8")
        decisions = self.root / "复核.json"
        decisions.write_text(json.dumps([{
            "id": first["rows"][0]["id"], "color": "红", "fact_issue": "编的",
            "reason": f"待查。华东区会员人均年消费。{extra}。",
        }], ensure_ascii=False), encoding="utf-8")
        updated_dir = self.root / "复核后"
        run = invoke("apply_review.py", out / "体检.json", decisions, "--exclude", self.exclude, "--out", updated_dir)
        self.assertEqual(run.returncode, 0, run.stderr)
        data = json.loads((updated_dir / "体检.json").read_text(encoding="utf-8"))
        self.assertEqual(data["exclusions"]["fallback_replacements"], 1)
        self.assertEqual(data["rows"][0]["review"]["reason"], f"待查。{REDACTED}。{REDACTED}。")
        self.assert_reports_clean(updated_dir, self.marked, self.manual, extra)
        self.assertEqual(data[FINGERPRINTS_FIELD], first[FINGERPRINTS_FIELD])

    def test_refuses_an_expanded_exclude_without_writing_files(self):
        passage = "本季度调配新增 345 个名额"
        material = self.materials / "名额.txt"
        material.write_text(passage + "。\n", encoding="utf-8")
        deck = self.deck("原件.pptx", passage)
        out = self.root / "初检"
        data = audit(deck, [self.materials], self.transcript, out)
        self.assertEqual(data["rows"][0]["color"], "绿")
        self.assertTrue((out / data["backup"]).is_file())
        decisions = self.root / "复核.json"
        decisions.write_text("[]", encoding="utf-8")
        new_dir = self.root / "未生成"

        def snapshot():
            return {path.relative_to(out): (path.stat().st_mtime_ns, path.read_bytes() if path.is_file() else None)
                    for path in [out, *out.rglob("*")]}

        before = snapshot()
        for new_passage, options in ((passage, ()), ("华东区会员人均年消费", ("--out", new_dir))):
            self.exclude.write_text(new_passage, encoding="utf-8")
            run = invoke("apply_review.py", out / "体检.json", decisions, "--exclude", self.exclude, *options)
            self.assertEqual(run.returncode, 3, run.stderr)
            self.assertEqual(run.stderr.strip(), "排除范围比初检时大：请带着新清单重新初检，再复核")
            self.assertEqual(snapshot(), before)
            self.assertFalse(new_dir.exists())

        self.exclude.write_text(passage, encoding="utf-8")
        _, refreshed = self.run_audit(deck, out.name)
        self.assertEqual(refreshed["rows"][0]["method"], "restricted")
        self.assertEqual(refreshed["backup"], "")
        self.assertFalse(list((out / "备份").iterdir()))

    def test_review_masks_short_manual_and_automatic_passages(self):
        manual, automatic = "青砂回执", "机密件"
        self.exclude.write_text(f"{self.manual}\n青 砂回执\n", encoding="utf-8")
        (self.materials / "短标记.txt").write_text(automatic + "\n", encoding="utf-8")
        out, data = self.run_audit(self.deck("原件.pptx", self.normal), "体检")
        fingerprints = data[FINGERPRINTS_FIELD]
        salt = bytes.fromhex(fingerprints["salt"])
        for passage in (manual, automatic):
            digest = hashlib.sha256(salt + passage.encode("utf-8")).hexdigest()
            self.assertIn(digest, fingerprints["short_sha256"][str(len(passage))])
        self.exclude.unlink()
        decisions = self.root / "复核.json"
        decisions.write_text(json.dumps([{
            "id": data["rows"][0]["id"], "color": "红", "fact_issue": "编的",
            "reason": "待查青 砂\t回执和机 密件。",
        }], ensure_ascii=False), encoding="utf-8")
        run = invoke("apply_review.py", out / "体检.json", decisions, "--no-auto-exclude")
        self.assertEqual(run.returncode, 0, run.stderr)
        updated = json.loads((out / "体检.json").read_text(encoding="utf-8"))
        self.assertEqual(updated["rows"][0]["review"]["reason"], f"待查{REDACTED}和{REDACTED}。")
        self.assertEqual(updated["exclusions"]["fallback_replacements"], 2)
        self.assert_reports_clean(out, manual, automatic)

    def test_review_requires_new_audit_for_protected_legacy_report(self):
        self.exclude.write_text("青砂回执\n", encoding="utf-8")
        out, data = self.run_audit(self.deck("原件.pptx", self.normal), "旧初检")
        report = out / "体检.json"
        decisions = self.root / "复核.json"
        decisions.write_text(json.dumps([{
            "id": data["rows"][0]["id"], "color": "红", "fact_issue": "编的", "reason": "查证青砂回执。",
        }], ensure_ascii=False), encoding="utf-8")
        new_out = self.root / "未写"

        def snapshot():
            return {path.relative_to(out): (path.stat().st_mtime_ns, path.read_bytes() if path.is_file() else None)
                    for path in [out, *out.rglob("*")]}

        for manual, automatic, retain_old_hashes in ((1, 0, True), (0, 1, False)):
            with self.subTest(manual=manual, automatic=automatic):
                old = {**data, "exclusions": {**data["exclusions"], "manual": manual, "automatic": automatic}}
                hashes = old.pop(FINGERPRINTS_FIELD)
                if retain_old_hashes:
                    old[FINGERPRINTS_FIELD] = {key: hashes[key] for key in ("salt", "sha256")}
                report.write_text(json.dumps(old, ensure_ascii=False), encoding="utf-8")
                before = snapshot()
                for options in ((), ("--out", new_out)):
                    run = invoke("apply_review.py", report, decisions, *options)
                    self.assertEqual(run.returncode, 3, run.stderr)
                    self.assertEqual(run.stderr.strip(), "这份报告是旧版程序做的，排除内容没法带到复核，请用新版重新初检，再复核")
                    self.assertEqual(snapshot(), before)
                    self.assertFalse(new_out.exists())

    def test_review_can_open_legacy_report_with_no_exclusions(self):
        material = self.root / "公开.txt"
        material.write_text(self.normal, encoding="utf-8")
        out = self.root / "旧初检"
        data = audit(self.deck("原件.pptx", self.normal), [material], None, out)
        self.assertEqual((data["exclusions"]["manual"], data["exclusions"]["automatic"]), (0, 0))
        data.pop(FINGERPRINTS_FIELD)
        report = out / "体检.json"
        report.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        decisions = self.root / "复核.json"
        decisions.write_text("[]", encoding="utf-8")
        run = invoke("apply_review.py", report, decisions)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn(FINGERPRINTS_FIELD, json.loads(report.read_text(encoding="utf-8")))

    def test_fallback_counts_a_deliberately_injected_fragment(self):
        fragment = "华 东 区 会员人均\n年消费"
        deck = self.deck("未使用.pptx", self.normal)
        out = self.root / "兜底小样"

        def inject_csv(data):
            rows = list(csv.reader(StringIO(csv_text(data), newline="")))
            rows[1][-1] = fragment
            buffer = StringIO(newline="")
            csv.writer(buffer).writerows(rows)
            return buffer.getvalue()

        def inject_json(data):
            if data["exclusions"]["fallback_replacements"] == 0 and not data["warnings"]:
                data = {**data, "warnings": [fragment]}
            return json_text(data)

        with (patch("_reports.main_markdown", side_effect=lambda data: main_markdown(data) + fragment),
              patch("_reports.csv_text", side_effect=inject_csv), patch("_reports.json_text", side_effect=inject_json),
              patch("_reports.review_markdown", side_effect=lambda data: review_markdown(data) + fragment)):
            audit(deck, [self.materials], self.transcript, out, exclude=self.exclude)
        persisted = json.loads((out / "体检.json").read_text(encoding="utf-8"))
        self.assertEqual(persisted["exclusions"]["fallback_replacements"], 4)
        self.assertEqual(persisted["warnings"], [REDACTED])
        with (out / "体检表.csv").open(encoding="utf-8", newline="") as stream:
            self.assertEqual(next(csv.DictReader(stream))["复核状态"], REDACTED)
        for name in ("体检表.md", "需要你判断.md"):
            self.assertTrue((out / name).read_text(encoding="utf-8").endswith(REDACTED))
        self.assert_reports_clean(out, self.manual, self.marked, self.cell)

    def test_word_paragraph_and_markdown_table_row_are_excluded(self):
        paragraph = "生产计划 715 件。保　密，原先计划 815 件。"
        table = "| 仅限内部 | 823 元 |"
        build_docx(self.materials / "排产.docx", (paragraph, "单独公开排产 76 件。"))
        (self.materials / "指标.md").write_text("| 名称 | 比例（%） |\n| --- | --- |\n"
                                                  f"{table}\n| 公开比例 | 62 |\n", encoding="utf-8")
        statements = ("生产计划 715 件", "原先计划 815 件", "费用 823 元", "公开排产 76 件", "公开比例 62%")
        out, data = self.run_audit(self.deck("使用.pptx", *statements), "体检")
        by_number = {row["number"]: row for row in data["rows"]}
        for number in ("715", "815", "823 元"):
            self.assertEqual(by_number[number]["method"], "restricted")
        self.assertEqual(by_number["76"]["color"], "绿")
        self.assertTrue(by_number["62%"]["evidence"])
        self.assertEqual(by_number["62%"]["evidence"][0]["location"], "第 4 行第 2 列")
        self.assert_reports_clean(out, paragraph, table)
        self.assertEqual(data["exclusions"]["fallback_replacements"], 0)

    def test_pdf_excludes_only_the_marked_line(self):
        try:
            import pypdfium2  # noqa: F401
        except (ImportError, OSError):
            self.skipTest("当前环境未安装可用的 PDF 文字读取依赖")
        text = b"BT /F1 14 Tf 30 80 Td (XZ Secret batch 913.) Tj 0 -20 Td (Public batch 76.) Tj ET"
        unicode_map = (b"begincmap\n1 begincodespacerange\n<00> <FF>\nendcodespacerange\n"
                       b"2 beginbfchar\n<58> <4FDD>\n<5A> <5BC6>\nendbfchar\nendcmap")
        build_pdf(self.materials / "盘点.pdf", text, unicode_map)
        out, data = self.run_audit(self.deck("使用.pptx", "Secret batch 913", "Public batch 76"), "体检")
        by_number = {row["number"]: row for row in data["rows"]}
        self.assertEqual(by_number["913"]["method"], "restricted")
        self.assertEqual(by_number["76"]["color"], "绿")
        self.assertEqual(by_number["76"]["evidence"][0]["quote"], "Public batch 76.")
        self.assert_reports_clean(out, "保密 Secret batch 913.")
        self.assertEqual(data["exclusions"]["fallback_replacements"], 0)

    def test_manual_match_can_cross_line_breaks(self):
        self.transcript.write_text(f"去年预算超了 12\n万，这个别写。{self.normal}。\n", encoding="utf-8")
        out, data = self.run_audit(self.deck("使用.pptx", "预算超支 12 万", self.normal), "体检")
        self.assertEqual([row["method"] for row in data["rows"]], ["restricted", "exact"])
        self.assert_reports_clean(out, self.manual)
        self.assertEqual(data["exclusions"]["fallback_replacements"], 0)

    def test_review_can_exclude_new_quotes_and_keep_reports_clean(self):
        out, data = self.run_audit(self.deck("使用.pptx", "预算超支 12 万"), "体检")
        decisions = self.root / "复核.json"
        decisions.write_text(json.dumps([{
            "id": data["rows"][0]["id"], "color": "红", "fact_issue": "编的",
            "reason": f"复核记录：{self.manual}\n{self.marked}",
            "evidence": [{"file": "清点.xlsx", "location": "原处", "quote": self.cell}],
        }], ensure_ascii=False), encoding="utf-8")
        updated = self.root / "复核后"
        run = invoke("apply_review.py", out / "体检.json", decisions, "--exclude", self.exclude, "--out", updated)
        self.assertEqual(run.returncode, 0, run.stderr)
        data = json.loads((updated / "体检.json").read_text(encoding="utf-8"))
        self.assertEqual(data["rows"][0]["evidence"], [])
        self.assertIn(REDACTED, data["rows"][0]["review"]["reason"])
        self.assertEqual(data["exclusions"]["fallback_replacements"], 0)
        self.assert_reports_clean(updated, self.manual, self.marked, self.cell)


if __name__ == "__main__":
    unittest.main(verbosity=2)
