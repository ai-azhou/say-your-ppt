"""从原始材料读取文字、位置和局部上下文。"""

import csv
from contextlib import closing
from dataclasses import dataclass, replace
from functools import partial
from hashlib import file_digest
from pathlib import Path
import re
from zipfile import BadZipFile

from _deck import read_deck
from _exclusions import Exclusions, INTERNAL, compact
from _numbers import ARABIC, WIDTH, UnitHint, extract_numbers, unit_hint
from _office import Package, cell_position, nodes, q, read_workbook


SUPPORTED = {".md", ".txt", ".csv", ".docx", ".xlsx", ".pdf", ".pptx"}
SENTENCES = re.compile(r"(?<=[。！？!?；;])(?:[ \t]+|(?=\S))|\r?\n")
LIST_MARK = re.compile(r"^\s*(?:[-*+]\s+|\d+[.)]\s+|[一二三四五六七八九十]+、)")
MD_TABLE_RULE = re.compile(r"\s*:?-{3,}:?\s*")
MD_HEADING = re.compile(r"^\s*#{1,6}\s+(.+?)\s*#*\s*$")
SERIES_POINT = rf"[+-]?(?>{ARABIC})"
SERIES_VALUES = re.compile(rf"(?<![0-9.]){SERIES_POINT}(?:\s*[,、]\s*{SERIES_POINT})+(?![0-9])")
SECTION_BOUNDARY = re.compile(r"[|；;\r\n]")


@dataclass(frozen=True)
class SourceUnit:
    location: str
    text: str
    group: str
    context: str = ""
    hint: UnitHint | None = None
    list_id: str = ""
    item_label: str = ""
    from_series: bool = False
    series_start_month: int | None = None


@dataclass(frozen=True)
class Material:
    path: Path
    name: str
    units: list[SourceUnit]
    transcript: bool = False


def sentences(text):
    return [part.strip() for part in SENTENCES.split(text) if part.strip()]


def split_units(units):
    for unit in units:
        for segment in (unit,) if unit.hint else labeled_series(unit):
            if segment.list_id or segment.hint or not segment.text:
                yield segment
                continue
            parts = sentences(segment.text)
            for index, text in enumerate(parts, 1):
                detail = f"，第 {index} 句" if len(parts) > 1 else ""
                yield replace(segment, text=text, location=segment.location + detail)


def markdown_cells(line):
    if "|" not in line:
        return []
    return [cell.strip().replace(r"\|", "|") for cell in re.split(r"(?<!\\)\|", line.strip().strip("|"))]


def labeled_series(unit):
    """只把紧跟单位说明的连续数据点按该单位读取。"""
    normalized = unit.text.translate(WIDTH)
    consumed = 0
    for sequence in SERIES_VALUES.finditer(normalized):
        header_start = max(
            (marker.end() for marker in SECTION_BOUNDARY.finditer(normalized, consumed, sequence.start())),
            default=consumed,
        )
        header = unit.text[header_start:sequence.start()].rstrip(" \t：:")
        hint = unit_hint(header)
        if not hint:
            continue
        if prefix := unit.text[consumed:sequence.start()].strip():
            yield replace(unit, text=prefix, list_id=unit.list_id if consumed == 0 else "")
        context = "｜".join(filter(None, (unit.context, header)))
        points = unit.text[sequence.start():sequence.end()]
        intervals = [number.values for number in extract_numbers(header)
                     if number.dimension == "month-range" and not number.approx]
        first_month = None
        if len(intervals) == 1:
            first, last = intervals[0]
            if last - first + 1 == len(extract_numbers(points, hint)):
                first_month = int(first)
        yield replace(unit, text=points, context=context,
                      hint=hint, list_id="", from_series=True, series_start_month=first_month)
        consumed = sequence.end()
    if suffix := unit.text[consumed:].strip():
        yield replace(unit, text=suffix, list_id=unit.list_id if consumed == 0 else "")


def screened_lines(text, omit, manual, *, keep_other_sentences=False):
    """按原行号保留空位，也识别被换行拆开的手写原话。"""
    spans = manual.spans(text)
    for start, end in spans:
        parts = text[start:end].splitlines()
        if len(parts) > 1:
            omit(" ".join(parts), record_only=True)
    hits = iter(spans)
    hit = next(hits, None)

    def overlaps(start, end):
        nonlocal hit
        while hit is not None and hit[1] <= start:
            hit = next(hits, None)
        return hit is not None and hit[0] < end

    cursor = 0
    for raw in text.splitlines(keepends=True):
        start, cursor = cursor, cursor + len(raw)
        line = raw.splitlines()[0]
        has_manual = overlaps(start, cursor)
        if keep_other_sentences and has_manual:
            if omit(line, manual=False):
                yield None
                continue
            stops = [match.end() for match in SENTENCES.finditer(line)] + [len(line)]
            kept, offset = [], 0
            for stop in stops:
                part = line[offset:stop]
                if not omit(part, manual=overlaps(start + offset, start + stop)):
                    kept.append(part)
                offset = stop
            yield "".join(kept) or None
        else:
            yield None if omit(line, manual=has_manual) else line


def screened_unit(text, omit, manual, hint=None, *, cell=False):
    if len(text.splitlines()) <= 1 or (cell and compact(text) == INTERNAL):
        return None if omit(text, hint, cell=cell) else text
    kept = [line for line in screened_lines(text, partial(omit, hint=hint), manual) if line is not None]
    return "\n".join(kept) if kept else None


def text_units(path, omit, manual):
    markdown = path.suffix.lower() == ".md"
    text = path.read_text(encoding="utf-8-sig")
    original = text.splitlines() if markdown else []
    lines = list(screened_lines(text, omit, manual, keep_other_sentences=not markdown))
    list_id = topic = ""
    i = 0
    while i < len(lines):
        line = lines[i]
        location = f"第 {i + 1} 行"
        i += 1
        if line is None:
            if markdown and MD_HEADING.fullmatch(original[i - 1]):
                topic = ""
            list_id = ""
            continue
        if not line.strip():
            list_id = ""
            continue
        heading = MD_HEADING.fullmatch(line) if markdown else None
        if heading:
            topic = heading.group(1)
            yield SourceUnit(location, topic, "正文")
            list_id = ""
            continue
        if markdown and i < len(lines):
            headers = markdown_cells(line)
            rules = markdown_cells(lines[i] or "")
            if headers and len(headers) == len(rules) and all(MD_TABLE_RULE.fullmatch(r) for r in rules):
                for col, label in enumerate(headers, 1):
                    yield SourceUnit(f"{location}第 {col} 列", label, "正文", topic)
                i += 1
                group = f"表格（{location}起）"
                while i < len(lines):
                    cells = markdown_cells(original[i])
                    if len(cells) != len(headers):
                        break
                    if lines[i] is None:
                        i += 1
                        continue
                    for col, (text, header) in enumerate(zip(cells, headers), 1):
                        row_context = [cells[0]] if col > 1 else headers[1:]
                        context = "｜".join(filter(None, [topic, header, *row_context]))
                        yield SourceUnit(f"第 {i + 1} 行第 {col} 列", text, group, context,
                                         unit_hint(header), group if col == 1 else "", headers[0])
                    i += 1
                list_id = ""
                continue
        marker = LIST_MARK.match(line)
        if marker:
            list_id = list_id or location
            unit = SourceUnit(location, line[marker.end():].strip(), "正文", topic, list_id=list_id,
                              item_label=topic)
        else:
            list_id = ""
            unit = SourceUnit(location, line, "正文", topic)
        yield unit


def docx_units(path, omit, manual):
    with Package(path) as package:
        supplements = {"footnotes": "脚注", "endnotes": "尾注", "header": "页眉", "footer": "页脚"}
        parts = [("正文", "word/document.xml")]
        for part in sorted(package.names):
            match = re.fullmatch(r"word/(footnotes|endnotes|header|footer)(\d*)\.xml", part)
            if match:
                label, number = match.groups()
                parts.append((supplements[label] + (f" {number}" if number else ""), part))
        for label, part in parts:
            root = package.xml(part)
            for i, paragraph in enumerate(root.iter(q("w:p")), 1):
                text_parts = []
                for item in paragraph.iter():
                    if item.tag not in {q("w:t"), q("w:tab"), q("w:br"), q("w:cr")}:
                        continue
                    if next(item.iterancestors(q("w:p")), None) is not paragraph:
                        continue
                    text_parts.append(item.text or "" if item.tag == q("w:t")
                                      else "\t" if item.tag == q("w:tab") else "\n")
                prefix = f"{label}，" if label != "正文" else ""
                text = "".join(text_parts)
                cell = next(paragraph.iterancestors(q("w:tc")), None)
                whole_cell = cell is not None and len(nodes(cell, ".//w:p")) == 1
                text = screened_unit(text, omit, manual, cell=whole_cell)
                if text is not None:
                    yield SourceUnit(f"{prefix}第 {i} 段", text, label)


def xlsx_units(path, omit, manual):
    for sheet, cells in read_workbook(path).items():
        headers, grouped = {}, {}
        group = f"表「{sheet}」"
        positioned = [(pos, cell) for cell in cells.values() if (pos := cell_position(cell.address)) is not None]
        for (row, col), cell in sorted(positioned):
            grouped.setdefault(row, {})[col] = cell
        for row, row_cells in grouped.items():
            row_cells = {col: replace(cell, text=text) for col, cell in row_cells.items()
                         if (text := screened_unit(cell.text, omit, manual, unit_hint(headers.get(col, "")),
                                                   cell=True)) is not None}
            label = row_cells[1].text if 1 in row_cells else ""
            for col, cell in sorted(row_cells.items()):
                header = headers.get(col, "")
                row_label = label if col > 1 else ""
                context = "｜".join(filter(None, [sheet, header, row_label]))
                yield SourceUnit(f"{group} {cell.address}", cell.text, group, context, unit_hint(header))
                if col not in headers or (cell.kind != "n" and unit_hint(cell.text)):
                    headers[col] = cell.text


def csv_units(path, omit, manual):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream)
        headers = []
        end = 0
        for row in reader:
            begin, end = end + 1, reader.line_num
            if not row:
                continue
            location = f"第 {begin} 行" if begin == end else f"第 {begin}–{end} 行"
            row = [screened_unit(text, omit, manual, unit_hint(headers[i] or "") if i < len(headers) else None, cell=True)
                   for i, text in enumerate(row)]
            for index, text in enumerate(row, 1):
                if text is None:
                    continue
                header = (headers[index - 1] or "") if index <= len(headers) else ""
                context = "｜".join(filter(None, [header, row[0] if index > 1 else ""]))
                yield SourceUnit(f"{location}第 {index} 列", text, "CSV", context, unit_hint(header))
            if not headers:
                headers = row


def pdf_units(path, pdfium, omit, manual):
    with pdfium.PdfDocument(path) as doc:
        for i in range(len(doc)):
            with closing(doc[i]) as page:
                with closing(page.get_textpage()) as textpage:
                    text = textpage.get_text_bounded().strip()
            text = "\n".join(line or "" for line in screened_lines(text, omit, manual))
            if text.strip():
                label = f"第 {i + 1} 页"
                yield SourceUnit(label, text, "PDF")


def deck_units(path, omit, manual, safe_context):
    deck = read_deck(path, source_context=safe_context)
    units = [SourceUnit(f"第 {slide.page} 页，{block.location}", text, f"第 {slide.page} 页",
                        "｜".join(filter(None, [slide.title, block.context])), block.hint)
             for slide in deck.slides if not slide.pending for block in slide.blocks
             if block.audit
             if (text := screened_unit(block.text, omit, manual, block.hint, cell=block.whole_cell)) is not None
             if not block.skip_reason]
    return units, deck.warnings


def material_paths(inputs, target, out, blocked_names, transcript=None, exclusion_file=None):
    files = {}
    for source in [*inputs, *([transcript] if transcript else [])]:
        if not source.exists():
            raise ValueError(f"找不到材料「{source}」。")
        if source == transcript and not source.is_file():
            raise ValueError("口述转写需要指向一个文件。")
        if source.is_dir():
            candidates = ((p, p.relative_to(source).as_posix()) for p in source.rglob("*")
                          if p.is_file() and p.suffix.lower() in SUPPORTED)
        elif source.suffix.lower() in SUPPORTED:
            candidates = ((source, source.name),)
        else:
            raise ValueError(f"材料「{source.name}」格式不支持。")
        for path, name in candidates:
            resolved = path.resolve()
            if resolved in {target, exclusion_file} or (resolved.is_relative_to(out) and
                                      (resolved.name in blocked_names or "备份" in resolved.relative_to(out).parts)):
                continue
            files.setdefault(resolved, name)
    names = {}
    for path, name in files.items():
        names[name] = names.get(name, 0) + 1
    return [(path, name if names[name] == 1 else f"{path.parent.name}/{name}")
            for path, name in sorted(files.items(), key=lambda item: (item[1], item[0].as_posix()))]


def load_materials(files, transcript, target_digest, exclusions=None):
    if exclusions is None:
        exclusions = Exclusions()
    warnings, loaded = [], []
    pdfium = None
    if any(p.suffix.lower() == ".pdf" for p, _ in files):
        try:
            import pypdfium2 as pdfium
        except (ImportError, OSError):
            warnings.append("当前环境没有可用的 pypdfium2，已跳过 PDF。")

    def omit_context(text, hint=None, manual=None, *, record_only=False, cell=False):
        return record_only or exclusions.marked(text, cell=cell) or (
            bool(exclusions.manual.spans(text)) if manual is None else manual
        )

    def safe_context(text, *, cell=False):
        if cell:
            return screened_unit(text, omit_context, exclusions.manual, cell=True) or ""
        return "｜".join(filter(None, (screened_unit(part, omit_context, exclusions.manual)
                                       for part in text.split("｜"))))

    for path, name in files:
        suffix = path.suffix.lower()

        def omit(text, hint=None, manual=None, *, record_only=False, cell=False):
            cells = markdown_cells(text) if suffix == ".md" else ()
            if not record_only and not exclusions.omit(name, text, manual, cell=cell, cells=cells):
                return False
            unit = SourceUnit("", text, "", hint=hint)
            for piece in split_units([unit]):
                exclusions.numbers.update((n.dimension, n.values) for n in extract_numbers(piece.text, piece.hint))
            return True

        try:
            if suffix == ".pdf":
                if pdfium is None:
                    continue
                units = pdf_units(path, pdfium, omit, exclusions.manual)
            elif suffix == ".pptx":
                with path.open("rb") as stream:
                    if file_digest(stream, "sha256").hexdigest() == target_digest:
                        warnings.append(f"材料「{name}」与待检原件相同，已跳过。")
                        continue
                units, issues = deck_units(path, omit, exclusions.manual, safe_context)
                warnings.extend(f"材料「{name}」{issue}" for issue in issues)
            elif suffix in {".md", ".txt"}:
                units = text_units(path, omit, exclusions.manual)
            else:
                units = {".csv": csv_units, ".docx": docx_units, ".xlsx": xlsx_units}[suffix](path, omit, exclusions.manual)
            pieces = list(split_units(replace(unit, context=safe_context(unit.context), item_label=safe_context(unit.item_label))
                                      for unit in units if unit.text.strip()))
            if not pieces:
                warnings.append(f"材料「{name}」没有读到可核对的文字。")
            else:
                loaded.append(Material(path, name, pieces, path == transcript))
        except (BadZipFile, OSError, ValueError, KeyError, IndexError, csv.Error, RuntimeError) as exc:
            warnings.append(f"材料「{name}」无法读取（{exc}）。")
    if not loaded:
        warnings.append("没有读到可核对的原始材料，出处状态需要人工确认。")
    return loaded, warnings
