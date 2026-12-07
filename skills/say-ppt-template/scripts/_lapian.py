"""Shared command-line, page numbering, and file handling for the tools."""

import argparse
from contextlib import contextmanager
import json
from pathlib import Path
import re
import sys
import tempfile

from _common import HEX, InputError


PAGE_NAME = re.compile(r"(?:p|page[-_ ]?|slide[-_ ]?)?0*([1-9][0-9]*)", re.I)
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp"}


def emit(value, *, stream=None, compact=False):
    print(json.dumps(value, ensure_ascii=False, indent=None if compact else 2, allow_nan=False,
                     separators=(",", ":") if compact else None), file=stream)


class Parser(argparse.ArgumentParser):
    def error(self, message):
        emit({"error": message}, stream=sys.stderr)
        raise SystemExit(2)


def run(parser, action, *, intermixed=False):
    try:
        args = parser.parse_intermixed_args() if intermixed else parser.parse_args()
        value = action(args)
    except (OSError, ValueError, RuntimeError) as exc:
        emit({"error": str(exc) or type(exc).__name__})
        return 2
    emit(value, compact=getattr(args, "brief", False))
    return int(bool(value.get("errors")))


def positive_int(value):
    n = int(value)
    if n < 1:
        raise argparse.ArgumentTypeError("应为正整数")
    return n


def nonnegative_int(value):
    n = int(value)
    if n < 0:
        raise argparse.ArgumentTypeError("应为非负整数")
    return n


def rgb(value):
    value = value.removeprefix("#").upper()
    if not HEX.fullmatch(value):
        raise argparse.ArgumentTypeError("颜色应为六位十六进制值")
    return tuple(bytes.fromhex(value))


def region_arg(value):
    try:
        bounds = tuple(map(int, value.split(",")))
        if len(bounds) == 4 and min(bounds[:2]) >= 0 and min(bounds[2:]) > 0:
            return bounds
    except ValueError:
        pass
    raise argparse.ArgumentTypeError("区域应为 x,y,w,h，宽和高为正整数")


def page_number(value):
    match = PAGE_NAME.fullmatch(value.strip())
    return int(match[1]) if match else None


def page_tag(number):
    return f"p{number:02d}"


def chosen_pages(values, available=None):
    if not values:
        return sorted(available or ())
    selected = []
    for value in values:
        for item in value.split(","):
            number = page_number(item)
            if number is None or (available is not None and number not in available):
                raise InputError(f"找不到页 {item!r}")
            if number not in selected:
                selected.append(number)
    return sorted(selected)


def image_pages(folder, *, selected=None):
    if not folder.is_dir():
        raise InputError(f"找不到图片目录 {folder}")

    def natural_key(path):
        return [int(part) if part.isdigit() else part.casefold()
                for part in re.split(r"([0-9]+)", path.name)], path.name

    files = sorted((path for path in folder.iterdir()
                    if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES),
                   key=natural_key)
    result, unnumbered = {}, []
    for path in files:
        number = page_number(path.stem)
        if number is None:
            unnumbered.append(path)
        elif number in result:
            if selected is None or number in selected:
                raise InputError(f"第 {number} 页对应两张图：{result[number].name}、{path.name}")
        else:
            result[number] = path
    number = 1
    for path in unnumbered:
        while number in result:
            number += 1
        result[number] = path
    return result if selected is None else {number: result[number] for number in selected if number in result}


def contained_file(folder, reference):
    """Resolve a relative reference and reject absolute paths and escaping symlinks."""
    if not isinstance(reference, str) or not reference.strip() or "\\" in reference:
        return None
    relative = Path(reference)
    if relative.is_absolute():
        return None
    root = folder.resolve()
    path = (root / relative).resolve()
    return path if path.is_relative_to(root) and path.is_file() else None


@contextmanager
def output_lock(folder, name):
    folder.mkdir(parents=True, exist_ok=True)
    lock = folder / f".{name}.lock"
    try:
        lock.mkdir()
    except FileExistsError as exc:
        raise InputError(f"{folder} 下已经有写入任务或遗留锁 {lock.name}") from exc
    try:
        yield lock
    finally:
        lock.rmdir()


def atomic_text(path, value, *, mode=None):
    """Publish a complete UTF-8 text file even if a previous run used this name."""
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.",
                                     mode="w", encoding="utf-8", delete=False) as handle:
        temp = Path(handle.name)
        try:
            handle.write(value)
            handle.close()
            if mode is not None:
                temp.chmod(mode)
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def atomic_json(path, value):
    atomic_text(path, json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
