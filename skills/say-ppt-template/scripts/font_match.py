#!/usr/bin/env python3
"""List font faces and rank replacement fonts by matching ink height and width."""

from pathlib import Path
import json
import math
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

from PIL import Image, ImageChops, ImageDraw, ImageFont
from PIL.PngImagePlugin import PngInfo

from _common import InputError
from _lapian import Parser, region_arg, rgb, run
from _lapian_images import FONT_CROP_INFO, checked_region, load_rgb


MEASURE_SIZE = 1024
SUPERSAMPLE = 4
SFNT_SIGNATURES = {b"\x00\x01\x00\x00", b"OTTO", b"true", b"typ1"}


def font_spec(value):
    filename, delimiter, suffix = value.rpartition("::")
    if not delimiter:
        return Path(value), None
    if not suffix.isascii() or not suffix.isdecimal():
        raise InputError(f"字体索引应按 路径::index 写入：{value}")
    return Path(filename), int(suffix)


def face_offsets(data):
    if data.startswith(b"ttcf"):
        count, = struct.unpack_from(">I", data, 8)
        if count < 1 or count > (len(data) - 12) // 4:
            raise InputError("TTC 字体目录损坏")
        return struct.unpack_from(f">{count}I", data, 12)
    if data[:4] in SFNT_SIGNATURES:
        return (0,)
    raise InputError("应提供 TrueType、OpenType 或 TTC 字体")


def font_table(data, start, tag):
    count, = struct.unpack_from(">H", data, start + 4)
    for index in range(start + 12, start + 12 + count * 16, 16):
        name, _, offset, length = struct.unpack_from(">4sIII", data, index)
        if name == tag:
            return data[offset:offset + length]
    return b""


def glyph_map(cmap, offset, format_):
    """Read Unicode cmap records used by the supported SFNT fonts."""
    if format_ in (12, 13):
        count, = struct.unpack_from(">I", cmap, offset + 12)
        for index in range(offset + 16, offset + 16 + count * 12, 12):
            start, end, glyph = struct.unpack_from(">III", cmap, index)
            if format_ == 13 and glyph == 0:
                continue
            start += int(format_ == 12 and glyph == 0)
            yield from range(start, min(end, 0x10FFFF) + 1)
    elif format_ == 4:
        seg_count_x2, = struct.unpack_from(">H", cmap, offset + 6)
        count = seg_count_x2 // 2
        ends = offset + 14
        starts = ends + seg_count_x2 + 2
        deltas = starts + seg_count_x2
        offsets = deltas + seg_count_x2
        for j in range(0, count * 2, 2):
            end, = struct.unpack_from(">H", cmap, ends + j)
            start, = struct.unpack_from(">H", cmap, starts + j)
            delta, = struct.unpack_from(">h", cmap, deltas + j)
            glyph_offset, = struct.unpack_from(">H", cmap, offsets + j)
            for point in range(start, min(end, 0xFFFE) + 1):
                if glyph_offset:
                    glyph, = struct.unpack_from(">H", cmap, offsets + j + glyph_offset + (point - start) * 2)
                    if not glyph:
                        continue
                else:
                    glyph = point
                if (glyph + delta) & 0xFFFF:
                    yield point


def coverage(data, offset):
    cmap = font_table(data, offset, b"cmap")
    if not cmap:
        return None
    count, = struct.unpack_from(">H", cmap, 2)
    covered = set()
    seen = set()
    for index in range(4, 4 + count * 8, 8):
        platform, encoding, position = struct.unpack_from(">HHI", cmap, index)
        if position in seen or not (platform == 0 or (platform == 3 and encoding in (1, 10))):
            continue
        format_, = struct.unpack_from(">H", cmap, position)
        if format_ in (4, 12, 13):
            covered.update(glyph_map(cmap, position, format_))
            seen.add(position)
    return covered if seen else None


def ink(font, text):
    if not text:
        return Image.new("L", (0, 0))
    mask = font.getmask(text, mode="L")
    image = Image.frombytes("L", mask.size, bytes(mask))
    bounds = image.getbbox()
    return image.crop(bounds) if bounds else Image.new("L", (0, 0))


def face(path, index, size):
    return ImageFont.truetype(str(path), size=size, index=index)


def face_description(path, index, font, cap_ratio):
    family, style = font.getname()
    return {"file": str(path), "index": index, "family": family,
            "style": style, "cap_ratio": round(cap_ratio, 6)}


def missing_glyphs(covered, text):
    if covered is None:
        return None
    return [f"U+{point:04X}" for point in sorted({ord(char) for char in text if not char.isspace()} - covered)]


def line_metrics(font, has_cap, line_height):
    ascent, descent = font.getmetrics()
    line_height = line_height if line_height is not None else ascent + descent
    cap_height, cap_top = None, None
    if has_cap:
        mask, (_, y) = font.getmask2("H", mode="L", anchor="ls")
        bounds = Image.frombytes("L", mask.size, bytes(mask)).getbbox()
        if bounds:
            cap_height = bounds[3] - bounds[1]
            baseline = ascent + (line_height - ascent - descent) / 2
            cap_top = round(baseline + y + bounds[1], 4)
    return {"metrics_size_px": font.size, "ascent_px": ascent, "descent_px": descent,
            "cap_height_px": cap_height, "line_height_px": line_height,
            "cap_top_from_line_top_px": cap_top}


def list_faces(args):
    for name, value in (("--size-px", args.size_px), ("--line-height", args.line_height)):
        if value is not None and (not math.isfinite(value) or value <= 0):
            raise InputError(f"{name} 应为正数像素值")
    found, errors = [], []
    for value in args.fonts:
        try:
            path, index = font_spec(value)
            data = path.read_bytes()
            offsets = face_offsets(data)
            indices = range(len(offsets)) if index is None else (index,)
            for number in indices:
                if number >= len(offsets):
                    raise InputError(f"字体索引 {number} 超出 0–{len(offsets) - 1}")
                font = face(path, number, MEASURE_SIZE)
                covered = coverage(data, offsets[number])
                has_cap = covered is None or ord("H") in covered
                cap = ink(font, "H").height / MEASURE_SIZE if has_cap else 0
                record = face_description(path, number, font, cap)
                measured = font if args.size_px == MEASURE_SIZE else face(path, number, args.size_px)
                record.update(line_metrics(measured, has_cap, args.line_height))
                if args.glyphs:
                    record["glyphs"] = None if covered is None else [f"U+{point:04X}" for point in sorted(covered)]
                record["glyph_count"] = None if covered is None else len(covered)
                found.append(record)
        except (OSError, ValueError, struct.error) as exc:
            errors.append({"font": value, "message": str(exc)})
    return {"faces": found, "errors": errors,
            "cap_ratio_method": f"大写 H 非零墨迹高度 / {MEASURE_SIZE} px",
            "line_metrics_method": "按单字体字框估算。行距余量在上下均分，基线再加 H 墨迹相对基线的顶沿",
            "glyph_method": "Unicode cmap 格式 4、12、13，未识别的映射不推测覆盖"}


def comparison_image(path, original, candidates, foreground, background, image_size, region):
    margin, label_height = 12, 24
    difference = ImageChops.difference(original, Image.new("RGB", original.size, foreground)).split()
    largest_delta = ImageChops.lighter(ImageChops.lighter(difference[0], difference[1]), difference[2])
    cutoff = max(8, max(abs(a - b) for a, b in zip(foreground, background)) // 3)
    bounds = largest_delta.point(lambda value: 255 if value <= cutoff else 0).getbbox()
    x, top = bounds[:2] if bounds else (0, 0)
    width = max(original.width, 520, *(x + tile.width for _, tile in candidates)) + 2 * margin
    row_height = max(original.height, *(top + tile.height for _, tile in candidates))
    height = len(candidates) * (row_height + label_height + margin) + original.height + label_height + 2 * margin
    sheet = Image.new("RGB", (width, height), "#EBEDF0")
    draw = ImageDraw.Draw(sheet)
    draw.text((margin, margin), "Original", fill="black")
    sheet.paste(original, (margin, margin + label_height))
    y = original.height + label_height + 2 * margin
    for description, tile in candidates:
        draw.text((margin, y), description, fill="black")
        row = Image.new("RGB", (width - 2 * margin, row_height), background)
        row.paste(foreground, (x, top, x + tile.width, top + tile.height), tile)
        sheet.paste(row, (margin, y + label_height))
        y += row_height + label_height + margin
    path.parent.mkdir(parents=True, exist_ok=True)
    crop = {"image_size": image_size, "region": region, "tile": (margin, margin + label_height, *original.size)}
    metadata = PngInfo()
    metadata.add_text(FONT_CROP_INFO, json.dumps(crop, separators=(",", ":")))
    sheet.save(path, format="PNG", pnginfo=metadata)


def match(args):
    if not args.text.strip() or "\n" in args.text or "\r" in args.text:
        raise InputError("--text 应是一行非空文字")
    if not all(math.isfinite(n) and n > 0 for n in (args.ref_cap, args.ref_width)):
        raise InputError("原图字高和字宽应为正数")
    if any((args.image, args.region, args.out)) and not all((args.image, args.region, args.out)):
        raise InputError("出图时要同时提供 --image、--region 和 --out")
    original = None
    if args.image:
        if args.image.resolve() == args.out.resolve():
            raise InputError("比对图不能覆盖原图")
        image = load_rgb(args.image)
        original = image.crop(checked_region(args.region, image.size))

    found, errors = [], []
    for value in args.fonts:
        try:
            path, number = font_spec(value)
            number = number or 0
            data = path.read_bytes()
            offsets = face_offsets(data)
            if number >= len(offsets):
                raise InputError(f"字体索引 {number} 超出 0–{len(offsets) - 1}")
            covered = coverage(data, offsets[number])
            test_glyph = "H" if args.measure == "cap" else "h"
            missing = missing_glyphs(covered, args.text + test_glyph)
            if missing:
                raise InputError("候选字体缺少字形 " + ", ".join(missing))
            font = face(path, number, MEASURE_SIZE)
            ratio = ink(font, test_glyph).height / MEASURE_SIZE
            if not ratio:
                raise InputError(f"测不到 {test_glyph} 的墨迹")
            size = args.ref_cap / ratio
            glyphs = ink(face(path, number, max(1, round(size * SUPERSAMPLE))), args.text)
            width = glyphs.width / SUPERSAMPLE
            observed = glyphs.height / SUPERSAMPLE
            if not width:
                raise InputError("测不到候选文字的墨迹")
            candidate = face_description(path, number, font,
                                         ink(font, "H").height / MEASURE_SIZE
                                         if covered is None or ord("H") in covered else 0)
            candidate.update(height_ratio=round(ratio, 6), size_px=round(size, 2),
                             size_pt=round(size / 2, 2), width_px=width, rendered_height_px=observed,
                             width_difference_px=round(width - args.ref_width, 3),
                             width_difference_percent=round(100 * (width / args.ref_width - 1), 3),
                             coverage_checked=covered is not None)
            tile = glyphs.resize((max(1, round(width)), max(1, round(observed))),
                                 Image.Resampling.LANCZOS) if original is not None else None
            found.append((candidate, tile))
        except (OSError, ValueError, struct.error) as exc:
            errors.append({"font": value, "message": str(exc)})

    found.sort(key=lambda item: (abs(item[0]["width_difference_px"]), item[0]["file"], item[0]["index"]))
    if original is not None and found:
        rows = [(f'{f["family"]} {f["style"]}   {f["size_px"]:g}px   width {f["width_px"]:g}px'
                 f' ({f["width_difference_percent"]:+g}%)', tile) for f, tile in found]
        comparison_image(args.out, original, rows, args.fg, args.bg, image.size, args.region)
    return {"text": args.text, "reference_height_px": args.ref_cap, "reference_width_px": args.ref_width,
            "reference_image": str(args.image) if args.image else None, "reference_region": args.region,
            "measure_glyph": "H" if args.measure == "cap" else "h",
            "method": "按同高换算字号，以整行非零墨迹宽度的绝对差排序；PPT 磅数按 2 px/pt 换算",
            "ranked": [candidate for candidate, _ in found], "errors": errors,
            "comparison": str(args.out) if original is not None and found else None}


def cli():
    parser = Parser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    listing = commands.add_parser("list", help="列字体文件中的字面及索引")
    listing.add_argument("fonts", nargs="+", help="字体文件或 路径::index")
    listing.add_argument("--glyphs", action="store_true", help="同时列出已识别的 Unicode 码位")
    listing.add_argument("--size-px", type=float, default=MEASURE_SIZE, help="度量字号（px，默认 1024）")
    listing.add_argument("--line-height", type=float, help="行距（px，默认 ascent + descent）")
    ranking = commands.add_parser("match", help="按墨迹高度和宽度对比候选字体")
    ranking.add_argument("fonts", nargs="+", help="字体文件或 路径::index，省略索引时用 0")
    ranking.add_argument("--text", required=True)
    ranking.add_argument("--ref-cap", type=float, required=True, help="原图量到的大写 H 高，或 --measure asc 时小写 h 高")
    ranking.add_argument("--ref-width", "--ref-w", type=float, required=True, help="原图同一行的墨迹宽")
    ranking.add_argument("--measure", choices=("cap", "asc"), default="cap")
    ranking.add_argument("--image", type=Path, help="原图，出对比图时使用")
    ranking.add_argument("--region", type=region_arg, help="原图裁切区域 x,y,w,h，出对比图时使用")
    ranking.add_argument("--out", type=Path, help="上下比较图 PNG")
    ranking.add_argument("--fg", type=rgb, default=(34, 34, 36), help="候选渲染字色")
    ranking.add_argument("--bg", type=rgb, default=(255, 255, 255), help="候选渲染底色")
    return run(parser, lambda args: list_faces(args) if args.command == "list" else match(args))


if __name__ == "__main__":
    sys.exit(cli())
