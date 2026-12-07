"""Confirm a Western local() face using installed fonts or its bundled fallback."""

from functools import lru_cache
import os
from pathlib import Path
import sys

from _font_files import (CJK_HAN_LIMIT, FONT_FORMATS, FONTTOOLS_FIX, SOURCE_NAME_IDS, count_han,
                         face_count, face_names, fonttools_available, name_key, open_face)


CJK_PREFIXES = (
    "simsun", "nsimsun", "宋体", "宋體", "新宋体", "新宋體", "songti",
    "simhei", "heiti", "黑体", "黑體",
    "microsoftyahei", "msyh", "微软雅黑", "微軟雅黑", "microsoftjhenghei", "msjh", "微软正黑体", "微軟正黑體",
    "dengxian", "等线", "等線", "kaiti", "楷体", "楷體", "fangsong", "仿宋",
    "mingliu", "pmingliu", "细明体", "細明體", "新细明体", "新細明體", "dfkai", "标楷体", "標楷體",
    "lisu", "隶书", "隸書", "youyuan", "幼圆", "幼圓",
    "pingfang", "苹方", "蘋方", "hiragino", "冬青",
    "华文", "華文", "stheiti", "stkaiti", "stsong", "stfangsong", "stxihei", "stxingkai",
    "stxinwei", "sthupo", "stliti", "stcaiyun", "styuanti", "stbaoli",
    "yuanti", "lantinghei", "hannotate", "hanzipen", "wawati", "weibei", "baolisc", "libiansc",
    "sourcehan", "思源", "wenquanyi", "文泉驿", "文泉驛", "lxgwwenkai", "霞鹜文楷", "霞鶩文楷",
    "notosanscjk", "notoserifcjk", "notosanssc", "notoserifsc", "notosanstc", "notoseriftc",
    "notosanshk", "notoserifhk", "notosansjp", "notoserifjp", "notosanskr", "notoserifkr",
    "notosanshans", "notosanshant", "notoserifhans", "notoserifhant",
    "meiryo", "yugothic", "yumincho", "msgothic", "mspgothic", "msmincho", "mspmincho",
    "malgungothic", "applesdgothicneo", "batang", "dotum", "gulim", "gungsuh",
)
# Exact face names used by the recording pack, including on machines without the macOS fonts.
KNOWN_WESTERN_FACES = {"baskerville", "baskerville-italic", "baskerville-bold", "futura-condensedmedium"}
LOCAL_FIX = "删掉对应的 local()，字体名只写进 font-family 栈。可再分发的西文字体放 style/fonts/，用相对路径引用。"


def cjk_alias(key):
    return "".join(char for char in key if char.isalnum()).startswith(CJK_PREFIXES)


def system_font_dirs():
    home = Path.home()
    if sys.platform == "win32":
        windows = Path(os.environ.get("WINDIR") or os.environ.get("SystemRoot") or r"C:\Windows")
        dirs = [windows / "Fonts"]
        if local := os.environ.get("LOCALAPPDATA"):
            dirs.append(Path(local) / "Microsoft/Windows/Fonts")
        return dirs
    if sys.platform == "darwin":
        assets = Path("/System/Library/AssetsV2")
        roots = (assets, assets / "PreinstalledAssetsV2/InstallWithOs", Path("/Library/Apple/System/Library/AssetsV2"))
        return [home / "Library/Fonts", Path("/Library/Fonts"), Path("/System/Library/Fonts"),
                *(folder for root in roots for folder in root.glob("com_apple_MobileAsset_Font*/*.asset/AssetData"))]
    data_home = Path(os.environ.get("XDG_DATA_HOME") or (home / ".local/share"))
    return [data_home / "fonts", home / ".fonts", Path("/usr/local/share/fonts"), Path("/usr/share/fonts")]


def named_faces(path):
    try:
        count = face_count(path)
    except Exception:
        return
    for index in range(count):
        try:
            with open_face(path, index) as face:
                names = face_names(face)
        except Exception:
            continue
        yield index, names


@lru_cache(maxsize=1)
def installed_faces():
    paths = {path.resolve() for root in system_font_dirs() for path in root.rglob("*")
             if path.suffix.lower() in FONT_FORMATS and path.is_file()}
    sources, families = {}, {}
    for path in sorted(paths):
        for index, names in named_faces(path):
            for name_id, name in names:
                if name:
                    catalog = sources if name_id in SOURCE_NAME_IDS else families
                    catalog.setdefault(name, set()).add((path, index))
    return sources, families


def face_han(path, index):
    try:
        with open_face(path, index) as face:
            return count_han(face)
    except Exception:
        return None


installed_han = lru_cache(maxsize=256)(face_han)


def local_font_problem(family, postscript, *, bundled=()):
    """Return the reason a CSS family or its local source cannot be used."""
    family_key, source_key = name_key(family), name_key(postscript)
    if cjk_alias(family_key) or cjk_alias(source_key):
        return "识别到中文系统字体。" + LOCAL_FIX
    if not fonttools_available():
        return FONTTOOLS_FIX
    sources, families = installed_faces()
    source_faces = sources.get(source_key, set())
    related_faces = source_faces | families.get(family_key, set())
    counts = [installed_han(path, index) for path, index in related_faces]
    if any(count is not None and count > CJK_HAN_LIMIT for count in counts):
        return f"本机字面的 cmap 覆盖超过 {CJK_HAN_LIMIT} 个 CJK 统一汉字。" + LOCAL_FIX
    if None in counts:
        return "本机字面的 cmap 读不了。" + LOCAL_FIX
    if source_faces or source_key in KNOWN_WESTERN_FACES:
        return None
    if any(source_key in face.source_names for face in bundled):
        return None
    return "找不到可确认的西文字面。" + LOCAL_FIX
