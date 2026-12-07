"""Inspect the actual face and cmap of files a style pack can carry."""

from contextlib import contextmanager
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
import unicodedata

from _lapian import contained_file


FONT_FORMATS = {".ttf": "truetype", ".otf": "opentype", ".ttc": "collection", ".otc": "collection",
                ".woff": "woff", ".woff2": "woff2"}
COLLECTION_SUFFIXES = {".ttc", ".otc"}
FONT_HEADERS = {b"\x00\x01\x00\x00": "truetype", b"true": "truetype", b"OTTO": "opentype",
                b"ttcf": "collection", b"wOFF": "woff", b"wOF2": "woff2"}
SOURCE_NAME_IDS = {4, 6, 18}
FAMILY_NAME_IDS = {1, 16, 21}
NAME_IDS = SOURCE_NAME_IDS | FAMILY_NAME_IDS
# A few stray Han characters in a Western font do not make it a CJK font.
CJK_HAN_LIMIT = 32
FONTTOOLS_FIX = "缺 fonttools，没法确认字体，先装 fonttools。"
CJK_FIX = ("中文字体不随包带。删掉这个文件、style.json 的 file 引用和它的 @font-face，"
           "ea 只写中文字体名，兜底用 Microsoft YaHei，fallback 写系统字体。")
COLLECTION_FIX = "随包西文字体请用单个字面的字体文件。浏览器从字体集合的网址只读第一个字面。"


@dataclass(frozen=True)
class FontFace:
    family: str
    family_names: frozenset[str]
    source_names: frozenset[str]
    weight: int
    style: str
    format: str


@dataclass(frozen=True)
class FontInspection:
    collection: bool
    cjk_faces: list
    failures: list
    face: FontFace | None = None


def font_header_format(path):
    try:
        with path.open("rb") as stream:
            header = stream.read(16)
    except OSError:
        return None
    # The SFNT search fields, collection version, and WOFF reserved field all contain a zero byte.
    if b"\x00" in header[4:]:
        return FONT_HEADERS.get(header[:4])
    return None


def fonttools_available():
    try:
        import_module("fontTools")
        import_module("fontTools.ttLib")
    except ImportError:
        return False
    return True


def face_count(path):
    with path.open("rb") as stream:
        if stream.read(4) != b"ttcf":
            return 1
        from fontTools.ttLib.sfnt import readTTCHeader

        stream.seek(0)
        count = readTTCHeader(stream).numFonts
        if count == 0:
            raise ValueError("字体集合没有字面")
        return count


@contextmanager
def open_face(path, index):
    from fontTools.ttLib import TTFont

    with path.open("rb") as stream, TTFont(stream, fontNumber=index, lazy=True) as font:
        yield font


def count_han(font):
    # The coverage check needs glyph IDs, so give cmap names without decoding post or CFF.
    glyph_count = font["maxp"].numGlyphs
    font.setGlyphOrder([".notdef", *(f"glyph{index}" for index in range(1, glyph_count))])
    tables = [table for table in font["cmap"].tables if table.isUnicode() and table.format != 14]
    if not tables:
        raise ValueError("没有 Unicode cmap")
    return len({code for table in tables for code, glyph in table.cmap.items()
                if 0x4E00 <= code <= 0x9FFF and glyph != ".notdef"})


def name_key(name):
    return " ".join(unicodedata.normalize("NFKC", name).casefold().split())


def face_names(font):
    return [(record.nameID, name_key(record.toUnicode(errors="replace")))
            for record in font["name"].names if record.nameID in NAME_IDS]


def read_western_face(font):
    table = font["name"]
    family = (table.getBestFamilyName() or "").strip()
    if not family:
        raise ValueError("name 表缺少字体家族名")
    names = face_names(font)
    families = frozenset(name for name_id, name in names if name and name_id in FAMILY_NAME_IDS)
    sources = frozenset(name for name_id, name in names if name and name_id in SOURCE_NAME_IDS)
    subfamily = name_key(table.getBestSubFamilyName() or "")
    os2 = font.get("OS/2")
    bold = getattr(os2, "usWeightClass", 400) >= 600 or any(
        word in subfamily for word in ("bold", "black", "heavy"))
    # fsSelection bits 0 and 9 mark italic and oblique faces.
    italic = getattr(os2, "fsSelection", 0) & 0x201 or "italic" in subfamily or "oblique" in subfamily
    format_ = font.flavor or ("opentype" if font.sfntVersion == "OTTO" else "truetype")
    return FontFace(family, families, sources, 700 if bold else 400, "italic" if italic else "normal", format_)


def inspect_font(path):
    """Return the metadata of an accepted single face, or why the file cannot ship."""
    collection = path.suffix.lower() in COLLECTION_SUFFIXES or font_header_format(path) == "collection"
    if not fonttools_available():
        return FontInspection(collection, [], [FONTTOOLS_FIX])
    cjk_faces, failures, face = [], [], None
    try:
        count = face_count(path)
    except Exception as exc:
        return FontInspection(collection, [], [str(exc) or type(exc).__name__])

    for index in range(count):
        try:
            with open_face(path, index) as font:
                han = count_han(font)
                if han > CJK_HAN_LIMIT:
                    cjk_faces.append({"index": index, "han": han})
                elif not collection:
                    face = read_western_face(font)
        except Exception as exc:
            # Malformed cmap tables and missing or failing Brotli decoders can raise different exceptions.
            reason = str(exc) or type(exc).__name__
            failures.append(f"字面 {index}：{reason}" if count > 1 else reason)
    return FontInspection(collection, cjk_faces, failures, face)


def check_pack_fonts(pack, fonts, report, *, enforce_paths):
    """Check font files in the tree and in declarations. v0.3 also checks their placement."""
    font_dir = pack / "style/fonts"
    actual_font_dir = font_dir.resolve()
    checked = {}

    def check(path):
        target = path.resolve()
        if not target.is_relative_to(pack):
            return None
        key = (target, path.suffix.lower() in COLLECTION_SUFFIXES)
        if key not in checked:
            result = inspect_font(path)
            if result.cjk_faces:
                report("font.cjk", path, CJK_FIX, faces=result.cjk_faces)
            elif result.collection:
                report("font.collection", path, COLLECTION_FIX)
            if result.failures:
                report("font.unreadable", path, f"字体信息读不了（{'；'.join(result.failures)}）", warning=True)
            checked[key] = result
        return checked[key]

    def checked_face(path):
        result = check(path)
        return result.face if result else None

    for path in sorted(pack.rglob("*")):
        if not path.is_file():
            continue
        target = path.resolve()
        in_font_dir = target.is_relative_to(actual_font_dir)
        if path.suffix.lower() not in FONT_FORMATS and not (
                in_font_dir and target.is_relative_to(pack) and font_header_format(target)):
            continue
        result = check(path)
        rejected = result and (result.cjk_faces or result.collection)
        if enforce_paths and not rejected and not in_font_dir:
            report("font.stray", path, "字体文件放在 style/fonts/ 以外，出稿时不会带上。西文字体可挪进 style/fonts/。",
                   warning=True)

    for role, spec in fonts.items():
        if not isinstance(spec, dict):
            continue
        references = spec.get("file")
        if isinstance(references, str) and not enforce_paths:
            references = [references]
        if not isinstance(references, list):
            continue
        for index, reference in enumerate(references):
            if not isinstance(reference, str) or not reference.strip():
                continue
            field = f"style.json:font.{role}.file.{index}"
            relative = Path(reference)
            # fonts/X is relative to style/; style/fonts/X is relative to the pack.
            if not relative.is_absolute() and relative.parts[:1] != ("style",):
                relative = Path("style") / relative
            normalized = relative.as_posix()
            is_relative = not (relative.is_absolute() or ".." in relative.parts)
            target = None
            if is_relative:
                target = contained_file(pack, normalized)
                if target is None and not enforce_paths:
                    target = contained_file(pack, reference)
                if target is not None:
                    check(target)
            if enforce_paths and (not is_relative or not (pack / relative).is_relative_to(font_dir)):
                report("font.file", field, "随包的西文字体应放在 style/fonts/，路径写 style/fonts/… 或 fonts/…",
                       value=normalized)
            elif enforce_paths and (target is None or not target.is_relative_to(font_dir)):
                report("font.file", field, "请确认字体文件实际位于 style/fonts/，并填写正确的相对路径",
                       value=normalized)

    stylesheet = pack / "style/fonts.css"
    if stylesheet.is_file() or stylesheet.is_symlink():
        target = contained_file(pack, "style/fonts.css")
        if target is not None and target.is_relative_to(stylesheet.parent):
            from _style_html import check_resources

            def report_css(code, path, message, **details):
                if enforce_paths or code in ("font.local", "font.embedded"):
                    report(code, path, message, **details)

            check_resources(pack, stylesheet, (), report_css, font_sheet=stylesheet, on_font_file=checked_face)
        elif enforce_paths:
            report("font.file", stylesheet, "字体样式表应放在 style/，字体文件应挪进 style/fonts/")
    return checked_face
