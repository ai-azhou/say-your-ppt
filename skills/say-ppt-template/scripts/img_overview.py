#!/usr/bin/env python3
"""Normalize slide images or a PDF, build 3×3 contact sheets, and count colors."""

from contextlib import closing
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np
from PIL import Image, ImageDraw
import pypdfium2 as pdfium

from _common import InputError
from _lapian import Parser, atomic_json, chosen_pages, image_pages, output_lock, page_tag, positive_int, run
from _lapian_images import CANVAS, load_rgb, normalize, ranked_colors, rgb_counts, unpack_rgb


TOLERANCE = 2


def palette(image, top):
    codes, counts = rgb_counts(np.asarray(image))
    order = np.lexsort((codes, -counts))
    # Padding supplies a zero border for the 5×5×5 neighborhood at the RGB limits.
    histogram = np.zeros((260, 260, 260), dtype=np.uint32)
    reds = (codes >> 16) + TOLERANCE
    greens = ((codes >> 8) & 255) + TOLERANCE
    blues = (codes & 255) + TOLERANCE
    histogram[reds, greens, blues] = counts
    representatives, totals = [], []
    for index in order:
        code = codes[index]
        red, green, blue = unpack_rgb(code)
        if not histogram[red + TOLERANCE, green + TOLERANCE, blue + TOLERANCE]:
            continue
        group = histogram[red:red + 5, green:green + 5, blue:blue + 5]
        representatives.append(code)
        totals.append(group.sum())
        group.fill(0)
    return ranked_colors(np.asarray(representatives), np.asarray(totals, dtype=np.int64),
                         image.width * image.height, top)


def slides(path, selection):
    if path.is_dir():
        inputs = image_pages(path)
        for number in chosen_pages(selection, inputs):
            yield number, load_rgb(inputs[number]), str(inputs[number])
        return

    with pdfium.PdfDocument(path) as document:
        for number in chosen_pages(selection, range(1, len(document) + 1)):
            with closing(document[number - 1]) as page:
                width, height = page.get_size()
                scale = min(CANVAS[0] / width, CANVAS[1] / height)
                with closing(page.render(scale=scale)) as bitmap:
                    image = bitmap.to_pil().convert("RGB")
            yield number, image, str(path)


def contact_sheet(tiles, path):
    width, height = 384, 216
    gap, label = 12, 24
    sheet = Image.new("RGB", (3 * width + 4 * gap, 3 * (height + label) + 4 * gap), "#ECEEF1")
    draw = ImageDraw.Draw(sheet)
    for index, (number, image) in enumerate(tiles):
        x = gap + index % 3 * (width + gap)
        y = gap + index // 3 * (height + label + gap)
        draw.text((x, y + 4), page_tag(number), fill="#333333")
        sheet.paste(image, (x, y + label))
    sheet.save(path)


def overview(args):
    output = args.out.resolve()
    if args.input.resolve() in (output / "pages", output / "contact"):
        raise InputError("原图目录与输出子目录相同，请另选输出目录")
    records, sheets, tiles = [], [], []
    with output_lock(output, "overview"):
        (output / "pages").mkdir(exist_ok=True)
        (output / "contact").mkdir(exist_ok=True)
        for number, raw_image, source in slides(args.input, args.pages):
            image, occupied = normalize(raw_image)
            path = output / "pages" / f"{page_tag(number)}.png"
            if Path(source).resolve() == path.resolve():
                raise InputError(f"输出会覆盖输入文件 {path}")
            image.save(path)
            records.append({"page": number, "source": source, "source_size": raw_image.size,
                            "image": str(path), "image_region": occupied,
                            "colors": palette(image, args.top)})
            tiles.append((number, image.resize((384, 216), Image.Resampling.LANCZOS)))
            if len(tiles) == 9:
                path = output / "contact" / f"contact-{len(sheets) + 1:02d}.png"
                contact_sheet(tiles, path)
                sheets.append(str(path))
                tiles.clear()
        if not records:
            raise InputError("没有找到可处理的页面")
        if tiles:
            path = output / "contact" / f"contact-{len(sheets) + 1:02d}.png"
            contact_sheet(tiles, path)
            sheets.append(str(path))
        summary = {"canvas": CANVAS, "tolerance_rgb_per_channel": TOLERANCE,
                   "color_method": "统计归一化后全页像素；以原始计数最多的色值为中心，"
                                   "合并每通道相差不超过 2 的未归组色，保留中心色，不传递合并",
                   "pages": records, "contact_sheets": sheets, "manifest": str(output / "overview.json")}
        atomic_json(output / "overview.json", summary)
    return summary


if __name__ == "__main__":
    parser = Parser(description=__doc__)
    parser.add_argument("input", type=Path, help="图片目录或 PDF 原件")
    parser.add_argument("--out", type=Path, required=True, help="写入 pages/、contact/ 和 overview.json 的目录")
    parser.add_argument("--pages", nargs="+", help="可选页码，例如 --pages 7 14 17 或 --pages 7,14,17")
    parser.add_argument("--top", type=positive_int, default=8, help="每页列出的颜色数（默认 8）")
    sys.exit(run(parser, overview))
