#!/usr/bin/env python3
"""Inspect a saved PPTX and write a concise check.json."""

import argparse
from collections import Counter
from io import BytesIO
import json
import math
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile
from zipfile import BadZipFile, ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parent))
if not Path(__file__).with_name('_inspect.py').is_file():
    sys.path.append(str(Path(__file__).resolve().parent.parent / 'pptkit' / 'scripts'))
sys.dont_write_bytecode = True

try:
    from lxml.etree import XMLSyntaxError
    from pptx import Presentation
    from pptx.exc import PackageNotFoundError
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
except ImportError as exc:
    raise SystemExit(f"缺少 PPTX 依赖，请使用具备 python-pptx 和 lxml 的 Python 环境（{exc}）") from exc

from _deck import InputError, click_marks, expected_marks
from _inspect import check_visuals, etree_name, source_on_slide
from _metrics import FontCatalog, bundled_font_dir
from _package import A, HTML_LAYOUT_CHECKS, NS, P, R, VERSION_TITLE, get_contract, layout_digest, tag, xml
from _style import LABEL_ROLES, default_floors


SUPPORTED_EFFECTS = {("entr", "1"), ("entr", "10"), ("emph", "3")}


def _check_motion(slide, issue, limit=None):
    root = slide._element
    effects = clicks = 0
    transitions = root.findall(".//p:transition", NS)
    for transition in transitions:
        if any(etree_name(child) not in {"fade", "sndAc", "extLst"} for child in transition):
            issue("error", "transition", "", "只允许使用淡入换页")
        if transition.get("advTm") is not None:
            issue("error", "transition", "", "换页使用单击，文件中含自动换页时间")
    timings = root.findall(".//p:timing", NS)
    if len(timings) > 1:
        issue("error", "timing", "", "同一页出现多个动画时间树")
    ids = {element.get("id") for element in root.findall(".//p:cNvPr", NS)}
    for timing in timings:
        sequences = [ctn for ctn in timing.findall(".//p:cTn", NS) if ctn.get("nodeType") == "mainSeq"]
        if len(sequences) != 1:
            issue("error", "timing", "", "动画时间树应只含一个主序列")
            continue
        sequence = sequences[0]
        groups = sequence.findall("p:childTnLst/p:par", NS)
        for group in groups:
            nodes = group.findall(".//p:cTn[@nodeType='clickEffect']", NS)
            if len(nodes) != 1:
                issue("error", "click-group", "", "每个动画分组应恰好有一个单击起点")
            clicks += len(nodes)
        timings_ids = [el.get("id") for el in timing.findall(".//p:cTn", NS)]
        if None in timings_ids or len(set(timings_ids)) != len(timings_ids):
            issue("error", "timing-ids", "", "动画时间节点 ID 有缺失或重复")
        for effect in timing.findall(".//p:cTn[@presetClass]", NS):
            effects += 1
            kind = effect.get("presetClass"), effect.get("presetID")
            if kind not in SUPPORTED_EFFECTS:
                issue("error", "effect", "", f"动画使用了未支持的效果 {kind[0]} / {kind[1]}")
            if effect.get("repeatCount") or effect.find("p:iterate", NS) is not None:
                issue("error", "effect", "", "动画使用了重复或逐字构建")
            for target in effect.findall(".//p:spTgt", NS):
                if target.get("spid") not in ids:
                    issue("error", "animation-target", "", f"动画指向不存在的形状 ID {target.get('spid')}")
    if limit is not None and clicks > limit:
        issue("error", "click-count", "", f"共 {clicks} 次页内单击，超过出稿配置的 {limit} 次")
    return clicks, effects, min(1, len(transitions))


def _check_notes(slide, variant, clicks, issue):
    raw = get_contract(slide._element, P).get("stage_clicks")
    if raw is not None and (not raw.isascii() or not raw.isdecimal()):
        issue("error", "note-plan", "", "PPTX 内记录的上台版点击数无效")
        raw = None
    planned = int(raw) if raw is not None else clicks
    if variant == "stage" and planned != clicks:
        issue("error", "note-plan", "", f"记录计划 {planned} 次单击，实际 {clicks} 次")
    expected = expected_marks(planned if variant == "handout" else clicks)
    if not slide.has_notes_slide or slide.notes_slide.notes_text_frame is None:
        issue("error", "notes-missing", "", "没有可编辑的备注页正文")
        return []
    notes = slide.notes_slide.notes_text_frame.text
    found = click_marks(notes)
    if found != expected or notes.count("〔点击") != len(expected):
        issue("error", "notes-click", "", f"备注标记应为 {expected}，读到 {found}")
    return found


def _notes_master(presentation):
    part = presentation.part
    ids = part._element.findall("./p:notesMasterIdLst/p:notesMasterId", NS)
    if not ids:
        return False
    registered = set()
    for item in ids:
        relation = part.rels.get(item.get(tag(R, "id")))
        if relation is None or relation.reltype != RT.NOTES_MASTER or relation.is_external:
            return False
        registered.add(relation.target_part)
    for slide in presentation.slides:
        if slide.has_notes_slide:
            rels = slide.notes_slide.part.rels.values()
            if not any(rel.reltype == RT.NOTES_MASTER and not rel.is_external
                       and rel.target_part in registered for rel in rels):
                return False
    return True


def _clean_properties(pptx, issue):
    with ZipFile(pptx) as zip_:
        names = set(zip_.namelist())
        fields = []
        if "docProps/core.xml" in names:
            core = xml(zip_.read("docProps/core.xml"))
            fields.extend(etree_name(c) for c in core if etree_name(c) != "title" and (c.text or "").strip())
        for name in ("docProps/app.xml", "docProps/custom.xml"):
            if name in names:
                root = xml(zip_.read(name))
                fields.extend(etree_name(c) for c in root if "".join(c.itertext()).strip())
    if fields:
        issue("error", "properties", "", f"仍有标题以外的文档属性：{'、'.join(fields)}")
    return not fields


def _chart_workbooks(slide, issue):
    count = 0
    pending = list(slide.shapes)
    while pending:
        shape = pending.pop()
        if hasattr(shape, "shapes"):
            pending.extend(shape.shapes)
        if not shape.has_chart:
            continue
        count += 1
        external = shape.chart._chartSpace.find("./c:externalData", NS)
        rel = shape.chart.part.rels.get(external.get(tag(R, "id"))) if external is not None else None
        if rel is None or rel.is_external or rel.reltype != RT.PACKAGE:
            issue("error", "workbook", shape.name, "原生图表没有关联内嵌数据表")
            continue
        try:
            with ZipFile(BytesIO(rel.target_part.blob)) as workbook:
                if "xl/workbook.xml" not in workbook.namelist():
                    raise BadZipFile("missing Excel workbook part")
        except BadZipFile:
            issue("error", "workbook", shape.name, "图表的内嵌数据表无法作为 XLSX 读取")
    return count


def _font_floors(contract, variant, issue):
    floors = default_floors(variant)
    for role, default in floors.items():
        minimum = 0 if variant == "handout" and role in LABEL_ROLES else default
        raw = contract.get(f"floor_{role}")
        if raw is not None:
            try:
                value = float(raw)
            except ValueError:
                value = 0
            if not math.isfinite(value) or value <= 0 or value < minimum:
                issue("error", "font-floor", "", f"记录的 {role} 字号下限 {raw} 无效")
            else:
                floors[role] = value
    return floors


def _html_layout_issues(slide, presentation, contract):
    digest = contract.get("layout_digest")
    if not digest or digest != layout_digest(slide, presentation):
        return None
    try:
        issues = json.loads(contract.get("layout_issues", ""))
    except ValueError:
        return None
    if not isinstance(issues, list) or any(
        not isinstance(entry, dict) or not isinstance(entry.get("check"), str)
        or entry["check"] not in HTML_LAYOUT_CHECKS or "value" not in entry
        or (entry.get("el") is not None and not isinstance(entry["el"], str))
        or (entry.get("detail") is not None and not isinstance(entry["detail"], str))
        for entry in issues
    ):
        return None
    return issues


def check(path, variant=None, *, fonts_dir=None, click_limit=None):
    if fonts_dir is not None and not fonts_dir.is_dir():
        raise InputError(f"--fonts 目录不存在：{fonts_dir}")
    catalog = FontCatalog.from_directory(fonts_dir if fonts_dir is not None else bundled_font_dir(), system=True)
    presentation = Presentation(path)
    problems, pages = [], []

    def issue(severity, code, shape, message, page=None):
        problems.append({"severity": severity, "code": code, "page": page, "shape": shape or None,
                         "message": message})

    root = presentation.part._element
    contract = get_contract(root, P)
    html_pipeline = contract.get("pipeline") == "html"
    raw_limit = contract.get("click_limit")
    if click_limit is None and raw_limit is not None:
        if not raw_limit.isascii() or not raw_limit.isdecimal():
            issue("error", "click-limit", "", f"无效的点击上限 {raw_limit}")
        else:
            click_limit = int(raw_limit)
    if click_limit is not None and (type(click_limit) is not int or click_limit < 0):
        raise InputError("点击上限应为非负整数")
    declared = contract.get("variant")
    if declared is not None and declared not in VERSION_TITLE:
        issue("error", "variant", "", f"未知的文件版本：{declared}")
    if variant and declared in VERSION_TITLE and variant != declared:
        issue("error", "variant", "", f"文件标记为 {declared}，检查参数给出 {variant}")
    if variant is None:
        variant = declared if declared in VERSION_TITLE else (
            "stage" if any(slide._element.findall(".//p:timing", NS)
                           or slide._element.findall(".//p:transition", NS) for slide in presentation.slides)
            else "handout"
        )
    notes_master = _notes_master(presentation)
    if not notes_master:
        issue("error", "notes-master", "", "缺少有效的 notesMasterIdLst 备注母版登记")
    properties_clean = _clean_properties(path, issue)
    if not len(presentation.slides):
        issue("error", "slides", "", "PPTX 中没有幻灯片")
    floors = None if html_pipeline else _font_floors(contract, variant, issue)
    ea_fonts = set()
    if html_pipeline and "ea_fonts" in contract:
        try:
            names = json.loads(contract["ea_fonts"])
        except ValueError:
            names = None
        if not isinstance(names, list) or not names or any(not isinstance(name, str) or not name.strip() for name in names):
            issue("error", "east-asian-font", "", "文件内记录的中文字体名单无效")
        else:
            ea_fonts = {name.casefold() for name in names}
    layout_deferred = False
    ink_skipped = Counter()
    for number, slide in enumerate(presentation.slides, start=1):
        slide_contract = get_contract(slide._element, P)
        shape_layers = {}
        for props in slide._element.iter(tag(P, "cNvPr")):
            name = props.get("name")
            layer = get_contract(props, A).get("layer")
            shape_layers.setdefault(name, set()).add(layer)

        def slide_issue(severity, code, shape, message):
            if code == "contrast" and shape_layers.get(shape) == {"decor"}:
                return
            issue(severity, code, shape, message, number)

        clicks, effects, transitions = _check_motion(slide, slide_issue, click_limit)
        expected_clicks = slide_contract.get("clicks")
        if html_pipeline and expected_clicks != str(clicks):
            slide_issue("error", "click-plan", "", f"HTML 契约写了 {expected_clicks} 次，文件实际有 {clicks} 次")
        if variant == "handout" and slide._element.findall(".//p:timing", NS):
            slide_issue("error", "handout-animation", "", "发给领导版含有页内动画")
        if variant == "handout" and transitions:
            slide_issue("error", "handout-transition", "", "发给领导版含有换页动画")
        marks = _check_notes(slide, variant, clicks, slide_issue)
        charts = _chart_workbooks(slide, slide_issue)
        ink_skipped.update(check_visuals(slide, presentation, floors, slide_issue, catalog, ea_fonts=ea_fonts))
        if html_pipeline:
            layout = _html_layout_issues(slide, presentation, slide_contract)
            if layout is None:
                layout_deferred = True
            else:
                for entry in layout:
                    name = HTML_LAYOUT_CHECKS[entry["check"]]
                    detail = entry.get("detail") or name
                    value = json.dumps(entry["value"], ensure_ascii=False)
                    slide_issue("error", entry["check"], entry.get("el"), f"{detail} {value}")
        source = slide_contract.get("source")
        source_present = source_on_slide(slide, presentation, source) if source else None
        if source_present is False:
            slide_issue("error", "source-missing", "", f"页面缺少出处「{source}」")
        hidden = slide._element.get("show") in {"0", "false"}
        pages.append({"page": number, "hidden": hidden, "clicks": clicks, "animations": effects, "transitions": transitions,
                      "notes_clicks": marks, "editable_charts": charts, "source_present": source_present})

    if ink_skipped:
        issue("warning", "number-ink-skipped", "",
              f"大字墨迹跳过 {sum(ink_skipped.values())} 处：找不到同名字体文件（{'、'.join(sorted(ink_skipped))}），"
              "按原文字框边界检查。")
    errors = sum(problem["severity"] == "error" for problem in problems)
    warnings = len(problems) - errors
    animations = sum(page["animations"] for page in pages)
    conclusion = (f"{VERSION_TITLE[variant]}共 {len(pages)} 页，"
                  f"{'通过检查' if not errors else '未通过检查'}，"
                  f"{errors} 项错误、{warnings} 项提醒，{animations} 个页内动画。")
    if layout_deferred:
        conclusion += " 版面以转换器的 检查-*.json 为准。"
    return {
        "schema": "pptkit-check/0.2", "file": path.name, "variant": variant,
        "click_limit": click_limit, "pipeline": contract.get("pipeline"),
        "slide_count": len(pages), "animations": animations,
        "hidden_slides": sum(page["hidden"] for page in pages),
        "total_clicks": sum(page["clicks"] for page in pages),
        "transitions": sum(page["transitions"] for page in pages),
        "editable_charts": sum(page["editable_charts"] for page in pages),
        "notes_master_registered": notes_master, "properties_clean": properties_clean,
        "errors": errors, "warnings": warnings, "conclusion": conclusion,
        "issues": problems, "pages": pages,
    }


def write_report(report, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", encoding="utf-8", dir=destination.parent, prefix=".check-",
                            delete=False) as handle:
        temp = Path(handle.name)
        try:
            json.dump(report, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            temp.replace(destination)
        finally:
            temp.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description="检查 PPTX 的出处、边距、字号、对比度、动画、备注和文档属性，输出 check.json。")
    parser.add_argument("pptx", type=Path)
    parser.add_argument("--out", type=Path, metavar="报告路径",
                        help="默认写在 PPTX 同目录下的 check.json。")
    parser.add_argument("--variant", choices=list(VERSION_TITLE), help="明确指定待查版本，默认读取文件标记。")
    parser.add_argument("--fonts", type=Path, metavar="字体目录",
                        help="大字墨迹检查先查此目录（默认技能的 fonts/），再按字体名查本机。")
    parser.add_argument("--click-limit", type=int, help="覆盖文件中记录的出稿点击上限。")
    args = parser.parse_args(argv)
    destination = args.out or args.pptx.parent / "check.json"
    if destination.resolve() == args.pptx.resolve():
        parser.error("报告路径不能指向原 PPTX")
    try:
        report = check(args.pptx, args.variant, fonts_dir=args.fonts, click_limit=args.click_limit)
        write_report(report, destination)
    except (InputError, OSError, XMLSyntaxError, BadZipFile, PackageNotFoundError, ValueError) as exc:
        print(f"检查失败：{exc}", file=sys.stderr)
        return 2
    print(report["conclusion"])
    return int(bool(report["errors"]))


if __name__ == "__main__":
    raise SystemExit(main())
