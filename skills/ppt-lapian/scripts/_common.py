"""Local CLI, output files and shared measurements."""

import argparse
from contextlib import contextmanager
import json
import math
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
import unicodedata


class InputError(ValueError):
    """An error that can be reported without a Python traceback."""


HEX = re.compile(r"[0-9A-F]{6}\Z")
EMU_PER_INCH = 914400
SAMPLE_TEXT = re.compile(
    r"\blorem ipsum\b|\bdolor sit amet\b|\bconsectetur adipiscing\b|"
    r"\bclick to (?:add|edit)\b|\b(?:title|subtitle|sample text|your (?:name|text|title)) here\b|"
    r"\b(?:placeholder|sample text|presentation title)\b|"
    r"单击此处|点击(?:此处)?(?:添加|输入)|在此(?:输入|添加)|请(?:在此)?(?:替换|输入)|"
    r"标题文字|你的标题|输入(?:标题|文字|内容)|右键[^\n]{0,12}编辑数据",
    re.I,
)
PAGE_HINT = re.compile(
    r"使用说明|编辑说明|模板说明|更多模板|扫码|二维码|关注公众号|感谢(?:观看|聆听)|谢谢(?:观看|聆听)?|致谢|"
    r"\b(?:thanks|thank you|usage instructions|template instructions|QR code)\b", re.I,
)


def arg_parser(description, input_help, *, out_required=True):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("input", type=Path, metavar="输入", help=input_help)
    parser.add_argument("--out", type=Path, required=out_required, metavar="目录",
                        help="产物目录。同一流程可共用目录，已有产物不会被覆盖。")
    return parser


def run_cli(parser, action):
    args = parser.parse_args()
    try:
        return action(args) or 0
    except Exception as exc:
        message = " ".join(str(exc).split()) or type(exc).__name__
        print(f"{parser.prog}: {message}", file=sys.stderr)
        return 1


def input_file(path, suffixes):
    if not path.is_file():
        raise InputError(f"找不到文件 {path}")
    if path.suffix.lower() not in suffixes:
        raise InputError(f"{path.name} 的格式不受支持，请提供 {' / '.join(sorted(suffixes))}")
    return path


def json_file(path):
    try:
        result = json.loads(input_file(path, {".json"}).read_text(encoding="utf-8"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise InputError(f"{path.name} 不是有效的 UTF-8 JSON（{exc}）") from exc
    if not isinstance(result, dict):
        raise InputError(f"{path.name} 的根节点应为 JSON 对象")
    return result


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


@contextmanager
def stage_outputs(out, names):
    """Stage a producer's files before publishing them into the shared run folder."""
    out.mkdir(parents=True, exist_ok=True)
    lock = out / f".{names[0]}.lock"
    try:
        lock.mkdir()
    except FileExistsError as exc:
        raise InputError(f"{out} 下已有写入任务或中断的锁 {lock.name}") from exc
    try:
        for name in names:
            if (out / name).exists() or (out / name).is_symlink():
                raise InputError(f"{out / name} 已存在，请换一个产物目录")
        with TemporaryDirectory(dir=out, prefix=".lapian-") as temporary:
            working = Path(temporary)
            yield working
            if not all((working / name).exists() for name in names):
                raise InputError("产物未全部生成")
            for name in names:
                (working / name).rename(out / name)
    finally:
        lock.rmdir()


def from_emu(value):
    return round(value / EMU_PER_INCH, 3)


def numeric(value, default=0):
    try:
        parsed = float(value)
        return parsed if math.isfinite(parsed) else default
    except (TypeError, ValueError):
        return default


def is_east_asian(char):
    return (
        0x3400 <= ord(char) <= 0x9FFF or 0xF900 <= ord(char) <= 0xFAFF
        or 0x20000 <= ord(char) <= 0x323AF or 0x3040 <= ord(char) <= 0x30FF
        or 0xAC00 <= ord(char) <= 0xD7AF or 0x3000 <= ord(char) <= 0x303F
        or unicodedata.east_asian_width(char) in ("F", "W")
    )


def text_runs(text):
    if text:
        for paragraph in text["paragraphs"]:
            for run in paragraph["runs"]:
                if run["text"].strip():
                    yield run


def shape_texts(shape):
    if shape.get("text"):
        yield shape["text"]
    if shape.get("table"):
        for row in shape["table"]["rows"]:
            yield from (cell["text"] for cell in row["cells"] if cell["text"])
    if shape.get("smartart"):
        yield from (point["text"] for point in shape["smartart"]["points"])


def slide_shapes(slide):
    """Visible leaf shapes from the slide part, including group descendants."""
    return (shape for shape in slide["shapes"] if shape["kind"] != "group" and not shape["hidden"])


def painted_shapes(structure, slide):
    """Back to front. Prompts in master or layout placeholders aren't slide text."""
    if slide.get("show_master_shapes", True):
        for layer in ("master", "layout"):
            part = slide.get(layer + "_part")
            for scope in structure.get(layer + "s", ()):
                if scope["part"] == part:
                    yield from ((layer, shape) for shape in slide_shapes(scope) if not shape["placeholder"])
                    break
    yield from (("slide", shape) for shape in slide_shapes(slide))


def color_value(color):
    if color and color.get("hex") and HEX.fullmatch(color["hex"]):
        return color["hex"], color.get("alpha", 1.0)
    return None


def blend_color(hex_color, alpha, background):
    if alpha >= 1:
        return hex_color
    if alpha <= 0:
        return background
    return "".join(f"{int(alpha * int(hex_color[i:i+2], 16) + (1 - alpha) * int(background[i:i+2], 16) + 0.5):02X}"
                   for i in (0, 2, 4))


def clipped_area(box, width, height):
    if box is None:
        return 0.0
    x, y, w, h = box
    return max(0, min(x + w, width) - max(x, 0)) * max(0, min(y + h, height) - max(y, 0))


def srgb_to_linear(value):
    return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4


def contrast(a, b):
    def luminance(hex_color):
        return sum(weight * srgb_to_linear(int(hex_color[index:index + 2], 16) / 255)
                   for weight, index in zip((0.2126, 0.7152, 0.0722), (0, 2, 4)))

    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def read_structure(path):
    structure = json_file(path)
    if structure.get("schema") != "ppt-lapian/structure/0.1":
        raise InputError(f"{path.name} 不是 read_pptx.py 生成的结构文件")
    return structure
