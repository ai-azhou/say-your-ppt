"""读取 Office 包里的 XML 和 Excel 已保存的单元格值。"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
from functools import lru_cache
from pathlib import PurePosixPath
import posixpath
import re
from urllib.parse import unquote
from zipfile import ZipFile

try:
    from lxml import etree
except ImportError:
    etree = None


NS = {
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "c": "http://schemas.openxmlformats.org/drawingml/2006/chart",
    "cx": "http://schemas.microsoft.com/office/drawing/2014/chartex",
    "dgm": "http://schemas.openxmlformats.org/drawingml/2006/diagram",
    "mc": "http://schemas.openxmlformats.org/markup-compatibility/2006",
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "x": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
}
STRICT_NS = {
    f"http://purl.oclc.org/ooxml/{suffix}": NS[key]
    for key, suffix in {
        "a": "drawingml/main", "c": "drawingml/chart", "dgm": "drawingml/diagram",
        "p": "presentationml/main", "r": "officeDocument/relationships",
        "w": "wordprocessingml/main", "x": "spreadsheetml/main",
    }.items()
}


def q(name):
    prefix, local = name.split(":")
    return "{" + NS[prefix] + "}" + local


def tag(node):
    return node.tag.rsplit("}", 1)[-1] if isinstance(node.tag, str) else ""


def nodes(node, path):
    return [] if node is None else node.findall(path, NS)


def child(node, path):
    return None if node is None else node.find(path, NS)


def value(node, path):
    element = child(node, path)
    return "" if element is None else element.text or ""


class Package:
    def __init__(self, file):
        if etree is None:
            raise ValueError("缺少 lxml，请在运行脚本的 Python 环境中安装 lxml。")
        self.zip = ZipFile(file)
        self.names = set(self.zip.namelist())
        self._rels = {}

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.zip.close()

    def xml(self, part):
        try:
            data = self.zip.read(part)
            root = etree.fromstring(data, parser=etree.XMLParser(resolve_entities=False, no_network=True))
        except KeyError:
            raise ValueError(f"Office 文件缺少部件 {part}。") from None
        except etree.XMLSyntaxError:
            raise ValueError(f"Office 部件 {part} 的 XML 无法读取。") from None
        if any(uri in STRICT_NS for uri in root.nsmap.values()):
            for node in root.iter():
                if not isinstance(node.tag, str):
                    continue
                for name in [node.tag, *node.attrib]:
                    uri, _, suffix = name.partition("}")
                    if uri[1:] not in STRICT_NS:
                        continue
                    new = "{" + STRICT_NS[uri[1:]] + "}" + suffix
                    if name == node.tag:
                        node.tag = new
                    else:
                        node.attrib[new] = node.attrib.pop(name)
        return root

    def relationships(self, part):
        if part not in self._rels:
            path = PurePosixPath(part)
            rels = str(path.parent / "_rels" / (path.name + ".rels"))
            targets = {}
            if rels in self.names:
                for relation in self.xml(rels):
                    target = relation.get("Target")
                    if not target or relation.get("TargetMode", "").lower() == "external":
                        continue
                    target = unquote(target.split("#", 1)[0])
                    target = (posixpath.normpath(target.lstrip("/")) if target.startswith("/")
                              else posixpath.normpath(posixpath.join(str(path.parent), target)))
                    targets[relation.get("Id")] = (relation.get("Type", "").rsplit("/", 1)[-1], target)
            self._rels[part] = targets
        return self._rels[part]

    def target(self, part, rel_id):
        return self.relationships(part).get(rel_id, (None, None))[1]

    def related(self, part, kind):
        return next((target for role, target in self.relationships(part).values() if role == kind), None)


def drawing_text(paragraph, include_page_fields=False):
    parts = []
    for run in paragraph:
        if run.tag == q("a:br"):
            parts.append("\n")
        elif include_page_fields or not is_page_field(run):
            parts.append(value(run, "a:t"))
    return "".join(parts)


def is_page_field(node):
    return node.tag == q("a:fld") and node.get("type", "").lower() in {"slidenum", "sldnum"}


BUILTIN_FORMATS = {
    0: "General", 1: "0", 2: "0.00", 3: "#,##0", 4: "#,##0.00", 9: "0%", 10: "0.00%",
    11: "0.00E+00", 14: "m/d/yy", 15: "d-mmm-yy", 16: "d-mmm", 17: "mmm-yy",
    18: "h:mm AM/PM", 19: "h:mm:ss AM/PM", 20: "h:mm", 21: "h:mm:ss",
    22: "m/d/yy h:mm", 27: 'yyyy"年"m"月"d"日"', 28: 'm"月"d"日"',
    30: "m/d/yy", 36: 'yyyy"年"m"月"', 37: "#,##0;(#,##0)", 38: "#,##0;(#,##0)",
    39: "#,##0.00;(#,##0.00)", 40: "#,##0.00;(#,##0.00)", 45: "mm:ss", 47: "mm:ss.0",
}
FORMAT_TOKEN = re.compile(r'"([^"]*)"|\\(.)|\[\$([^\]-]*)(?:-[^\]]*)?\]|\[[^\]]*\]|_.|\*.|.')
DATE_TOKEN = re.compile(r"AM/PM|A/P|y{2,4}|m{1,5}|d{1,4}|h{1,2}|s{1,2}", re.I)
FORMAT_SEPARATORS = re.compile(r';(?=(?:[^"]*"[^"]*")*[^"]*$)')


@lru_cache(maxsize=256)
def format_parts(code):
    sections = []
    for section in FORMAT_SEPARATORS.split(code):
        tokens = []
        for match in FORMAT_TOKEN.finditer(section):
            literal = next((text for text in match.groups() if text is not None), None)
            if literal is not None:
                tokens.append((literal, True))
            elif match.group()[0] not in "[_*":
                tokens.append((match.group(), False))
        sections.append(tuple(tokens))
    return tuple(sections)


def excel_date(n, code, literals, date1904):
    # 跳过 Excel 虚构的 1900-02-29，保留它在表里的日历写法。
    if date1904:
        epoch = datetime(1904, 1, 1)
    else:
        epoch = datetime(1899, 12, 31) if n < 60 else datetime(1899, 12, 30)
    dt = epoch + timedelta(days=float(n))
    h12 = bool(re.search("AM/PM|A/P", code, re.I))
    date_output = []
    prev = ""
    index = 0
    for match in DATE_TOKEN.finditer(code):
        date_output.append(code[index:match.start()])
        token = match.group().lower()
        index = match.end()
        key = token[0]
        if key == "a":
            date_output.append("AM" if dt.hour < 12 else "PM")
        elif key == "y":
            date_output.append(str(dt.year)[-len(token):])
        elif key == "m" and (prev == "h" or re.match(r":s", code[index:], re.I)):
            date_output.append(str(dt.minute).zfill(len(token)))
        elif key in {"m", "d"} and len(token) in {3, 4}:
            date_output.append(dt.strftime({("m", 3): "%b", ("m", 4): "%B",
                                            ("d", 3): "%a", ("d", 4): "%A"}[key, len(token)]))
        else:
            components = {"m": dt.month, "d": 29 if not date1904 and int(n) == 60 else dt.day,
                          "h": (dt.hour % 12 or 12) if h12 else dt.hour, "s": dt.second}
            date_output.append(str(components[key]).zfill(len(token)))
        prev = key
    date_output.append(code[index:])
    text = "".join(date_output)
    for placeholder, literal in literals.items():
        text = text.replace(placeholder, literal)
    return text


def display_number(raw, fmt, date1904=False, exact=False):
    """还原常见格式的显示值。遇到复杂格式保留缓存数。"""
    if not fmt or fmt.lower() in {"general", "@"}:
        return raw
    try:
        n = Decimal(raw)
        if not n.is_finite():
            return raw
        sections = format_parts(fmt)
        index = 1 if n < 0 and len(sections) > 1 else 2 if n == 0 and len(sections) > 2 else 0
        tokens = sections[index]
        literals = {chr(0xE000 + i): text for i, (text, literal) in enumerate(tokens) if literal}
        code = "".join(chr(0xE000 + i) if literal else text for i, (text, literal) in enumerate(tokens))
        if DATE_TOKEN.search(code) and not re.search(r"[#?0]", code):
            return excel_date(n, code, literals, date1904)
        match = re.search(r"[#0]+(?:,[#0]+)*(?:\.[#0]+)?", code)
        if not match or len(code) > 128 or re.search(r"[Ee][+-]0|\?|\d?/\d?", code):
            return raw
        whole, _, fraction = match.group().partition(".")
        tail = code[match.end():]
        scale_commas = len(tail) - len(tail.lstrip(","))
        amount = abs(n) / 1000**scale_commas
        if "%" in code:
            amount *= 100**code.count("%")
        if (amount and abs(amount.adjusted()) > 100) or len(fraction) > 30:
            return raw
        precision = len(fraction)
        if exact and amount != amount.to_integral_value():
            precision = max(precision, -amount.normalize().as_tuple().exponent)
        if precision > 30:
            return raw
        with localcontext() as ctx:
            ctx.prec = 150
            amount = amount.quantize(Decimal(1).scaleb(-precision), rounding=ROUND_HALF_UP)
        rendering = f"{amount:,.{precision}f}" if "," in whole else f"{amount:.{precision}f}"
        mandatory = len(fraction.rstrip("#"))
        if precision > mandatory:
            whole_text, _, fraction_text = rendering.partition(".")
            fraction_text = fraction_text[:mandatory] + fraction_text[mandatory:].rstrip("0")
            rendering = whole_text + ("." + fraction_text if fraction_text else "")
        if "," not in whole:
            rendering = rendering.zfill(whole.count("0") + (len(rendering.split(".")[-1]) + 1
                                                             if "." in rendering else 0))
        sign = "-" if n < 0 and index == 0 else ""
        text = sign + code[:match.start()] + rendering + tail[scale_commas:]
        for placeholder, literal in literals.items():
            text = text.replace(placeholder, literal)
        return text
    except (InvalidOperation, KeyError, OverflowError, ValueError):
        return raw


@dataclass(frozen=True)
class Cell:
    address: str
    text: str
    raw: str
    kind: str
    format_code: str = ""
    exact: str = ""


def rich_text(node):
    return "".join((item.text or "") for item in nodes(node, "x:t") + nodes(node, "x:r/x:t"))


def read_workbook(file):
    """按表、地址返回有已保存值的单元格，并保留原始数据以供比较。"""
    sheets = {}
    with Package(file) as package:
        part = "xl/workbook.xml"
        root = package.xml(part)
        shared = package.related(part, "sharedStrings")
        strings = [] if shared is None else [rich_text(item) for item in nodes(package.xml(shared), "x:si")]
        styles = package.related(part, "styles")
        styles_root = package.xml(styles) if styles else None
        formats = BUILTIN_FORMATS | {
            int(item.get("numFmtId")): item.get("formatCode", "")
            for item in nodes(styles_root, "x:numFmts/x:numFmt")
        }
        cell_formats = [formats.get(int(item.get("numFmtId", "0")), "")
                        for item in nodes(styles_root, "x:cellXfs/x:xf")]
        props = child(root, "x:workbookPr")
        date1904 = props is not None and props.get("date1904") in {"1", "true"}
        for sheet in nodes(root, "x:sheets/x:sheet"):
            target = package.target(part, sheet.get(q("r:id")))
            if not target:
                continue
            sheet_root = package.xml(target)
            if sheet_root.tag != q("x:worksheet"):
                continue
            cells = {}
            for node in nodes(sheet_root, "x:sheetData/x:row/x:c"):
                address = node.get("r")
                if not address:
                    continue
                kind = node.get("t", "n")
                raw = value(node, "x:v")
                fmt = ""
                if kind == "s" and raw:
                    raw = strings[int(raw)]
                elif kind == "inlineStr":
                    raw = rich_text(child(node, "x:is"))
                if not raw or kind in {"b", "e"}:
                    continue
                if kind == "n":
                    index = int(node.get("s", "0"))
                    fmt = cell_formats[index] if 0 <= index < len(cell_formats) else ""
                cells[address] = Cell(address, display_number(raw, fmt, date1904), raw, kind, fmt,
                                      display_number(raw, fmt, date1904, exact=True) if fmt else "")
            sheets[sheet.get("name", "")] = cells
    return sheets


CELL_ADDRESS = re.compile(r"([A-Z]{1,3})([1-9][0-9]{0,6})$")


def cell_position(address):
    match = CELL_ADDRESS.fullmatch(address.replace("$", "").upper())
    if not match:
        return None
    column = 0
    for letter in match.group(1):
        column = column * 26 + ord(letter) - ord("A") + 1
    return int(match.group(2)), column


def workbook_refs(sheets, formula):
    """返回简单 A1 引用的单元格及位置，包括缓存中可能没有的空格。"""
    if "!" not in formula:
        return []
    name, refs = formula.rsplit("!", 1)
    name = name.strip("'").replace("''", "'")
    if name not in sheets:
        return []
    refs = refs.split(":")
    if len(refs) > 2:
        return []
    start, end = cell_position(refs[0]), cell_position(refs[-1])
    if start is None or end is None:
        return []
    top, left = start
    bottom, right = end
    if bottom < top or right < left or (bottom - top + 1) * (right - left + 1) > 100_000:
        return []
    result = []
    cells = sheets[name]
    for row in range(top, bottom + 1):
        for col in range(left, right + 1):
            letters = []
            while col:
                col, remainder = divmod(col - 1, 26)
                letters.append(chr(ord("A") + remainder))
            address = "".join(reversed(letters)) + str(row)
            result.append((name, address, cells.get(address)))
    return result
