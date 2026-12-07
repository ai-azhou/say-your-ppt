#!/usr/bin/env python3
"""Measure exact color, projections, connected regions, and long rules in a slide."""

from argparse import SUPPRESS
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np

from _common import InputError
from _lapian import Parser, nonnegative_int, page_number, page_tag, positive_int, region_arg, rgb, run
from _lapian_images import checked_region, load_rgb, ranked_colors, rgb_counts


def color_arg(value):
    return value if value in ("dark", "light") else rgb(value)


def selected_pixels(pixels, color, tolerance, luminance_cutoff):
    if color is None:
        return np.ones(pixels.shape[:2], dtype=bool)
    if color in ("dark", "light"):
        luminance = pixels @ np.array([0.299, 0.587, 0.114])
        return luminance < luminance_cutoff if color == "dark" else luminance > luminance_cutoff
    if tolerance == 0:
        return (pixels == color).all(axis=2)
    return (np.abs(pixels.astype(np.int16) - np.array(color, dtype=np.int16))
            <= tolerance).all(axis=2)


def intervals(active, gap=0):
    positions = np.flatnonzero(active)
    if positions.size:
        cuts = np.flatnonzero(np.diff(positions) > gap + 1) + 1
        for band in np.split(positions, cuts):
            yield int(band[0]), int(band[-1]) + 1


def projection(mask, command, x, y, min_pixels, gap):
    transposed = command == "cols"
    scan = mask.T if transposed else mask
    origin = x if transposed else y
    found = []
    for start, end in intervals(scan.sum(1) >= min_pixels, gap):
        band = scan[start:end]
        cross = np.flatnonzero(band.any(0))
        a, b = int(cross[0]), int(cross[-1]) + 1
        box = (x + start, y + a, end - start, b - a) if transposed else (x + a, y + start, b - a, end - start)
        found.append({"start": origin + start, "end": origin + end, "box": box,
                      "match_pixels": int(band.sum())})
    return {"axis": "x" if transposed else "y", "segments": found}


class Components:
    """Union row runs to accumulate the exact extent and pixel area of each object."""

    def __init__(self):
        self.parents = []
        self.extents = []

    def add(self, start, end, row):
        index = len(self.parents)
        self.parents.append(index)
        self.extents.append([start, row, end, row + 1, end - start])
        return index

    def root(self, index):
        while self.parents[index] != index:
            self.parents[index] = self.parents[self.parents[index]]
            index = self.parents[index]
        return index

    def merge(self, first, second):
        first, second = self.root(first), self.root(second)
        if first == second:
            return
        if self.extents[first][4] < self.extents[second][4]:
            first, second = second, first
        left, top, right, bottom, area = self.extents[first]
        x0, y0, x1, y1, other_area = self.extents[second]
        self.parents[second] = first
        self.extents[first] = [min(left, x0), min(top, y0), max(right, x1), max(bottom, y1), area + other_area]


def connected(scanlines, connectivity):
    previous = []
    components = Components()
    extension = int(connectivity == 8)
    for row, runs in enumerate(scanlines):
        current, cursor = [], 0
        for start, end in runs:
            index = components.add(start, end, row)
            current.append((start, end, index))
            while cursor < len(previous) and previous[cursor][1] <= start - extension:
                cursor += 1
            scan = cursor
            while scan < len(previous) and previous[scan][0] < end + extension:
                components.merge(index, previous[scan][2])
                scan += 1
        previous = current
    return sorted((box for i, box in enumerate(components.extents) if components.parents[i] == i),
                  key=lambda box: (box[1], box[0]))


def row_runs(row):
    edges = np.flatnonzero(np.diff(row, prepend=False, append=False)).tolist()
    return zip(edges[::2], edges[1::2])


def boxes(mask, x, y, connectivity, min_area):
    return [{"box": (x + left, y + top, right - left, bottom - top), "match_pixels": area}
            for left, top, right, bottom, area in connected(map(row_runs, mask), connectivity)
            if area >= min_area]


def rules(mask, x, y, direction, min_length, max_thickness):
    found = []
    scans = []
    if direction in ("both", "horizontal"):
        scans.append(("horizontal", mask))
    if direction in ("both", "vertical"):
        scans.append(("vertical", mask.T))
    for orientation, scan in scans:
        runs = [[(a, b) for a, b in row_runs(row) if b - a >= min_length] for row in scan]
        for left, top, right, bottom, area in connected(runs, connectivity=4):
            length, thickness = right - left, bottom - top
            if thickness > max_thickness:
                continue
            box = ((x + left, y + top, length, thickness) if orientation == "horizontal"
                   else (x + top, y + left, thickness, length))
            found.append({"orientation": orientation, "box": box, "length_px": length,
                          "thickness_px": thickness, "match_pixels": area})
    return found


def brief_values(command, result):
    if command == "sample":
        return {"match_pixels": result["match_pixels"],
                "colors": [(item["hex"], item["pixels"], item["fraction"]) for item in result["colors"]]}
    if command in ("rows", "cols"):
        return {"segments": [item["box"] for item in result["segments"]]}
    if command == "boxes":
        return {"boxes": [(item["box"], item["match_pixels"]) for item in result["boxes"]]}
    return {"lines": [(item["orientation"], item["box"]) for item in result["lines"]]}


def measure(args):
    if args.tol > 255 or args.lumcut > 255:
        raise InputError("--tol 和 --lumcut 应在 0 到 255 之间")
    image = load_rgb(args.image)
    page = args.page or page_number(args.image.stem) or 1
    regions = args.region or [(0, 0, *image.size)]
    color = args.color if isinstance(args.color, str) or args.color is None else bytes(args.color).hex().upper()
    found = []
    for region in regions:
        x, y = region[:2]
        pixels = np.asarray(image.crop(checked_region(region, image.size)))
        mask = selected_pixels(pixels, args.color, args.tol, args.lumcut)
        params = {"color": color}
        if isinstance(args.color, tuple):
            params["tolerance_rgb_per_channel"] = args.tol
        if args.color in ("dark", "light"):
            params["luminance_cutoff"] = args.lumcut

        if args.command == "sample":
            count = int(mask.sum())
            codes, counts = rgb_counts(pixels[mask])
            result = {"match_pixels": count, "colors": ranked_colors(codes, counts, count, args.top)}
            params["top"] = args.top
        elif args.command in ("rows", "cols"):
            result = projection(mask, args.command, x, y, args.min_pixels, args.gap)
            params.update(min_pixels=args.min_pixels, gap=args.gap)
        elif args.command == "boxes":
            result = {"boxes": boxes(mask, x, y, args.connectivity, args.min_area)}
            params.update(connectivity=args.connectivity, min_area=args.min_area)
        else:
            result = {"lines": rules(mask, x, y, args.direction, args.min_length, args.max_thickness)}
            params.update(direction=args.direction, min_length_px=args.min_length,
                          max_thickness_px=args.max_thickness)

        if args.brief:
            found.append({"region": region, **brief_values(args.command, result)})
            continue
        settings = ", ".join(f"{name}={value}" for name, value in params.items())
        source = f"measured:{page_tag(page)} 区域 {','.join(map(str, region))} px；{args.command}({settings})"
        found.append({"page": page, "region": region, "method": args.command,
                      "parameters": params, "provenance": source, **result})
    if args.brief:
        return {"page": page, "method": args.command, "results": found}
    return {"image": str(args.image), "image_size": image.size,
            "coordinates": "左上为原点，box=[x,y,w,h]，投影 end 不含在结果内", "results": found}


def cli():
    parser = Parser(description=__doc__)
    parser.add_argument("--brief", action="store_true", help="只输出页、区域和测量关键数")
    commands = parser.add_subparsers(dest="command", required=True)
    descriptions = {"sample": "精确颜色计数", "rows": "行投影", "cols": "列投影",
                    "boxes": "相连区域的外框", "lines": "长横线和长竖线"}
    for command, description in descriptions.items():
        sub = commands.add_parser(command, help=description, description=description)
        sub.add_argument("image", type=Path, help="单页图片")
        sub.add_argument("--brief", action="store_true", default=SUPPRESS, help="只输出页、区域和测量关键数")
        sub.add_argument("--page", type=positive_int, help="页码，默认从文件名解析，解析不到用 1")
        sub.add_argument("--region", type=region_arg, action="append", help="x,y,w,h；可重复，默认整页")
        sub.add_argument("--color", type=color_arg, default=None if command == "sample" else "dark",
                         help="六位色值或 dark / light。sample 默认不过滤，其他命令默认 dark")
        sub.add_argument("--tol", type=nonnegative_int, default=0, help="RGB 每通道容差（默认 0）")
        sub.add_argument("--lumcut", type=nonnegative_int, default=128, help="dark/light 亮度阈值（默认 128）")
        if command == "sample":
            sub.add_argument("--top", type=positive_int, default=6, help="列出的颜色数（默认 6）")
        if command in ("rows", "cols"):
            sub.add_argument("--min-pixels", type=positive_int, default=2, help="一行或一列的最少命中像素")
            sub.add_argument("--gap", type=nonnegative_int, default=0, help="允许跨过的连续空行或空列数")
        if command == "boxes":
            sub.add_argument("--connectivity", type=int, choices=(4, 8), default=8, help="按 4 或 8 邻接")
            sub.add_argument("--min-area", type=positive_int, default=1, help="区域最少命中像素")
        if command == "lines":
            sub.add_argument("--direction", choices=("horizontal", "vertical", "both"), default="both")
            sub.add_argument("--min-length", type=positive_int, default=100, help="最短连续线段像素数")
            sub.add_argument("--max-thickness", type=positive_int, default=6, help="线条最大厚度（像素）")
    return run(parser, measure)


if __name__ == "__main__":
    sys.exit(cli())
