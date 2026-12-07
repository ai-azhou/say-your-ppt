"""Measure editable text against bundled or locally available font files."""

from dataclasses import dataclass
from functools import lru_cache
from itertools import groupby
import os
from pathlib import Path
import re
import sys
import unicodedata

try:
    from PIL import ImageFont
except ImportError:
    ImageFont = None


NUMBER_TEXT = re.compile(
    r"^[+\-−]?(?:[￥¥$])?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
    r"(?:[eE][+\-]?\d+)?\s*(?:[%％‰]|万元?|亿元?|元|年|月|日|小时|分钟|秒|倍|人|次|项|个|步)?$"
)
EM_PIXELS = 256
FONT_FILES = {".ttf", ".otf", ".ttc", ".otc"}
YAHEI = "Microsoft YaHei"


def _wide(char):
    return unicodedata.east_asian_width(char) in ("W", "F")


def char_units(text):
    """Estimate an advance in em when no matching font file can be read."""
    return sum(1 if _wide(char) else 0.5 for char in text if not unicodedata.combining(char))


def _family_key(family):
    key = re.sub(r"[\s_-]+", "", family.casefold())
    return {"微软雅黑": "microsoftyahei", "苹方简": "pingfangsc"}.get(key, key)


def bundled_font_dir():
    root = Path(__file__).resolve().parents[1]
    return next((directory for directory in (root / "fonts", root.parent / "fonts")
                 if directory.is_dir()), None)


def _open_face(path, index):
    if ImageFont is None:
        return None
    try:
        return ImageFont.truetype(str(path), EM_PIXELS, index=index)
    except (OSError, ValueError):
        return None


_load_face = lru_cache(maxsize=48)(_open_face)


@dataclass(frozen=True)
class FontFace:
    path: Path
    index: int
    family: str
    weight: str

    @property
    def bold(self):
        return any(word in self.weight for word in ("bold", "heavy", "black"))

    @property
    def italic(self):
        return any(word in self.weight for word in ("italic", "oblique"))

    @property
    def light(self):
        return "light" in self.weight or "thin" in self.weight


@lru_cache(maxsize=None)
def _face_names(path):
    faces = []
    index = 0
    while (face := _open_face(path, index)) is not None:
        name, weight = face.getname()
        faces.append(FontFace(path, index, _family_key(name), weight.casefold()))
        if path.suffix.lower() not in {".ttc", ".otc"}:
            break
        index += 1
    return tuple(faces)


def _font_paths(directory):
    return sorted(path for path in directory.rglob("*")
                  if path.suffix.lower() in FONT_FILES and path.is_file())


def _system_font_dirs():
    if sys.platform == "win32":
        dirs = [Path(os.environ.get("WINDIR") or os.environ.get("SystemRoot") or r"C:\Windows") / "Fonts"]
        if local := os.environ.get("LOCALAPPDATA"):
            dirs.append(Path(local) / "Microsoft/Windows/Fonts")
        return dirs
    if sys.platform != "darwin":
        return []
    apps = [app for root in (Path("/Applications"), Path.home() / "Applications")
            for app in sorted(root.glob("*.app"))]
    office = [app / "Contents/Resources/DFonts" for app in apps if app.name.casefold() == "microsoft powerpoint.app"]
    app_fonts = [app / "Contents" for app in apps if any(name in app.name.casefold() for name in ("wps", "kingsoft"))]
    system = [Path("/System/Library/Fonts"), Path("/Library/Fonts"), Path.home() / "Library/Fonts"]
    assets = [directory for root in (Path("/System/Library/AssetsV2"), Path("/System/Library/PreinstalledAssetsV2"),
                                      Path("/Library/Apple/System/Library/AssetsV2"))
              for directory in sorted(root.glob("com_apple_MobileAsset_Font*/*.asset/AssetData"))]
    return office + app_fonts + system + assets


@lru_cache(maxsize=1)
def _system_font_paths():
    return tuple(dict.fromkeys(path for directory in _system_font_dirs() for path in _font_paths(directory)))


def _system_font_candidates(key):
    prefixes = {"microsoftyahei": ("msyh", key), "pingfangsc": ("pingfang", key)}.get(key, (key,))
    paths = _system_font_paths()
    likely = tuple(path for path in paths if _family_key(path.stem).startswith(prefixes))
    preferred = set(likely)
    return likely, (path for path in paths if path not in preferred)


def _yahei_weight(face):
    if face.italic or face.light:
        return None
    if face.weight == "bold":
        return 700
    return None if face.bold else 400


def _system_yahei_faces(*, first_only=False):
    key = _family_key(YAHEI)
    needed = {400, 700}
    for candidates in _system_font_candidates(key):
        for path in candidates:
            faces = _face_names(path)
            for face in faces[:1] if first_only else faces:
                if face.family == key:
                    yield face
                    needed.discard(_yahei_weight(face))
            if not needed:
                return


@lru_cache(maxsize=32)
def _system_faces(key):
    if key == _family_key(YAHEI):
        return tuple(_system_yahei_faces())
    for candidates in _system_font_candidates(key):
        matches = tuple(face for path in candidates for face in _face_names(path)
                        if face.family == key)
        if matches:
            return matches
    return ()


def mac_yahei_files():
    """Find the regular and bold file whose first face is the PowerPoint family."""
    selected = {}
    for face in _system_yahei_faces(first_only=True):
        if weight := _yahei_weight(face):
            selected.setdefault(weight, face.path)
    return selected if len(selected) == 2 else {}


@lru_cache(maxsize=8192)
def _advance(face, text):
    return face.getlength(text) / EM_PIXELS


@lru_cache(maxsize=1024)
def _ink_box(face, text):
    mask, offset = face.getmask2(text, mode="L", anchor="ls")
    box = mask.getbbox()
    if box is None:
        return None
    return (offset[0] + box[0]) / EM_PIXELS, (offset[0] + box[2]) / EM_PIXELS


@dataclass(frozen=True)
class InkWidth:
    advance: float
    left: float
    right: float


class FontCatalog:
    def __init__(self, paths=(), *, system=False):
        self.paths = tuple(dict.fromkeys(paths))
        self.system = system
        self._families = None

    @classmethod
    def from_directory(cls, directory, *, system=False):
        return cls(() if directory is None else _font_paths(directory), system=system)

    def face(self, family, bold, italic=False):
        if not family:
            return None
        if self._families is None:
            self._families = {}
            for path in self.paths:
                for face in _face_names(path):
                    self._families.setdefault(face.family, []).append(face)
        key = _family_key(family)
        candidates = self._families.get(key, ())
        if not candidates and self.system:
            candidates = _system_faces(key)
        if not candidates:
            return None
        face = min(candidates, key=lambda entry: (entry.bold != bold, entry.italic != italic, entry.light))
        return _load_face(face.path, face.index)

    def _pieces(self, text, latin, ea, *, bold, italic=False):
        for family, chars in groupby(text, key=lambda c: ea if _wide(c) else latin):
            yield family, self.face(family, bold, italic), "".join(chars)

    def advance(self, text, latin, ea, *, bold=False):
        return sum(_advance(face, part) if face is not None else char_units(part)
                   for _, face, part in self._pieces(text, latin, ea, bold=bold))

    def ink(self, text, latin, ea, *, bold=False, italic=False, tracking=0, missing=None):
        """Return the horizontal outline bearings and advance in em."""
        advance = 0
        intervals = []
        for family, face, part in self._pieces(text, latin, ea, bold=bold, italic=italic):
            if face is None:
                if missing is not None:
                    missing.add(family or "未声明")
                return None
            for piece in part if tracking else (part,):
                bounds = _ink_box(face, piece)
                if bounds is not None:
                    intervals.append((advance + bounds[0], advance + bounds[1]))
                advance += _advance(face, piece) + tracking
        if not intervals:
            return InkWidth(max(0, advance - tracking), 0, 0)
        return InkWidth(advance - tracking, min(left for left, _ in intervals),
                        max(right for _, right in intervals))
