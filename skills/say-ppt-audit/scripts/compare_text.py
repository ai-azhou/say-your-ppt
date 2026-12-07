#!/usr/bin/env python3
"""换皮前后逐页比对可读内容。"""

import argparse
from collections import Counter, defaultdict
from itertools import zip_longest
from pathlib import Path
import sys
from zipfile import BadZipFile

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _deck import read_deck


def signature(block):
    return block.text, block.raw


def surplus(blocks, common):
    left = common.copy()
    for block in blocks:
        token = signature(block)
        if left[token]:
            left[token] -= 1
        else:
            yield block


def show(block):
    if block is None:
        return "（空）"
    text = block.text.replace("\n", r"\n")
    if block.raw and block.raw != block.text:
        text += f"〔存储值或完整文字 {block.raw}〕"
    return f"{block.location}「{text}」"


def page_differences(before, after):
    matched, free = {}, defaultdict(lambda: ([], []))
    for side, slide in enumerate((before, after)):
        for block in slide.blocks:
            if block.key:
                matched.setdefault((block.kind, block.key), [None, None])[side] = block
            else:
                free[block.kind][side].append(block)
    for (kind, _), (original, updated) in matched.items():
        if original is None or updated is None or signature(original) != signature(updated):
            yield f"第 {before.page} 页 · {kind}，换皮前 {show(original)}，换皮后 {show(updated)}"
    for kind, (original, updated) in free.items():
        common = Counter(map(signature, original)) & Counter(map(signature, updated))
        for block in surplus(original, common):
            yield f"第 {before.page} 页 · {kind}，换皮后缺少 {show(block)}"
        for block in surplus(updated, common):
            yield f"第 {before.page} 页 · {kind}，换皮后新增 {show(block)}"


def compare(before, after):
    for path in (before, after):
        if not path.is_file() or path.suffix.lower() != ".pptx":
            raise ValueError(f"请指定一个现有的 .pptx，收到「{path}」。")
    a = read_deck(before, use_shape_roles=False)
    b = read_deck(after, use_shape_roles=False)
    diffs = []
    for left, right in zip_longest(a.slides, b.slides):
        if right is None:
            diffs.append(f"第 {left.page} 页 · 换皮后少了整页「{left.title}」")
        elif left is None:
            diffs.append(f"第 {right.page} 页 · 换皮后新增整页「{right.title}」")
        else:
            diffs.extend(page_differences(left, right))
    warnings = [f"换皮前的{i}" for i in a.warnings] + [f"换皮后的{i}" for i in b.warnings]
    return len(a.slides), diffs, warnings


def main(argv=None):
    parser = argparse.ArgumentParser(description="逐页比较 PPTX 文字、表格、图表数据、SmartArt 和备注，列出差异。")
    parser.add_argument("before", type=Path, metavar="换皮前.pptx")
    parser.add_argument("after", type=Path, metavar="换皮后.pptx")
    args = parser.parse_args(argv)
    try:
        pages, diffs, warnings = compare(args.before, args.after)
    except BadZipFile:
        print("错误：有一份 PPTX 无法解包，请确认文件能正常打开且未加密。", file=sys.stderr)
        return 2
    except (KeyError, OSError, ValueError, IndexError) as exc:
        print(f"错误：{' '.join(str(exc).splitlines())}", file=sys.stderr)
        return 2
    if diffs:
        print("\n".join(diffs))
    if warnings:
        print("有内容未能读取，无法确认全套文件是否一字未改。")
        print("\n".join(warnings))
        return 2
    if not diffs:
        print(f"一字未改。已逐页比对 {pages} 页可读取的内容。")
    return 1 if diffs else 0


if __name__ == "__main__":
    sys.exit(main())
