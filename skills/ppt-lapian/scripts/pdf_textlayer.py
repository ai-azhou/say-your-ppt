#!/usr/bin/env python3
"""Inspect the text layer of each PDF page without OCR."""

from contextlib import closing
import ctypes
from itertools import groupby
from math import hypot
from pathlib import Path
import sys
import unicodedata

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pypdfium2 as pdfium
from pypdfium2 import raw

from _common import InputError
from _lapian import Parser, atomic_json, run


WIDTH_PX = 1920


def readable(char):
    return not char.isspace() and char != "\uFFFD" and not unicodedata.category(char).startswith("C")


def pixel_box(bounds, crop, rotation, scale):
    left, bottom, right, top = bounds
    crop_left, crop_bottom, crop_right, crop_top = crop
    width, height = right - left, top - bottom
    if rotation == 90:
        x, y, width, height = bottom - crop_bottom, left - crop_left, height, width
    elif rotation == 180:
        x, y = crop_right - right, bottom - crop_bottom
    elif rotation == 270:
        x, y, width, height = crop_top - top, crop_right - right, height, width
    else:
        x, y = left - crop_left, crop_top - top
    return [round(value * scale, 3) for value in (x, y, width, height)]


def text_style(text_page, index, scale):
    length = raw.FPDFText_GetFontInfo(text_page, index, None, 0, None)
    font = None
    if length:
        name = ctypes.create_string_buffer(length)
        if raw.FPDFText_GetFontInfo(text_page, index, name, length, None):
            font = name.value.decode("utf-8", errors="replace") or None

    size = raw.FPDFText_GetFontSize(text_page, index)
    matrix = raw.FS_MATRIX()
    if raw.FPDFText_GetMatrix(text_page, index, matrix):
        size *= hypot(matrix.c, matrix.d)
    result = {"font": font, "size_pt": round(size, 3), "size_px": round(size * scale, 3)}

    obj = raw.FPDFText_GetTextObject(text_page, index)
    mode = raw.FPDFTextObj_GetTextRenderMode(obj)
    if mode not in (raw.FPDF_TEXTRENDERMODE_INVISIBLE, raw.FPDF_TEXTRENDERMODE_CLIP):
        stroke = mode in (raw.FPDF_TEXTRENDERMODE_STROKE, raw.FPDF_TEXTRENDERMODE_STROKE_CLIP)
        get_color = getattr(raw, "FPDFText_GetStrokeColor" if stroke else "FPDFText_GetFillColor", None)
        if get_color:
            red, green, blue, alpha = (ctypes.c_uint() for _ in range(4))
            if get_color(text_page, index, red, green, blue, alpha):
                result["color"] = f"{red.value:02X}{green.value:02X}{blue.value:02X}"
    return result


def text_segments(page, text_page, scale):
    crop = page.get_bbox()
    rotation = page.get_rotation()

    def object_address(index):
        return ctypes.cast(raw.FPDFText_GetTextObject(text_page, index), ctypes.c_void_p).value

    for address, indices in groupby(range(text_page.count_chars()), key=object_address):
        if not address:
            continue
        text, boxes = [], []
        first = None
        for index in indices:
            codepoint = raw.FPDFText_GetUnicode(text_page, index)
            if not 0 < codepoint <= 0x10FFFF or 0xD800 <= codepoint <= 0xDFFF:
                continue
            char = chr(codepoint)
            left, bottom, right, top = text_page.get_charbox(index)
            box = (max(left, crop[0]), max(bottom, crop[1]), min(right, crop[2]), min(top, crop[3]))
            if box[0] > box[2] or box[1] > box[3]:
                continue
            text.append(char)
            if readable(char):
                if first is None:
                    first = index
                boxes.append(box)
        if boxes:
            left, bottom, right, top = zip(*boxes)
            bounds = (min(left), min(bottom), max(right), max(top))
            yield {"text": "".join(text).strip(), "box_px": pixel_box(bounds, crop, rotation, scale),
                   **text_style(text_page, first, scale)}


def inspect_pdf(path, *, include_segments=False):
    pages = []
    with pdfium.PdfDocument(path) as document:
        if not len(document):
            raise InputError("PDF 没有页面")
        for index in range(len(document)):
            with closing(document[index]) as page:
                images = sum(1 for _ in page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE]))
                with closing(page.get_textpage()) as text_page:
                    count = sum(readable(char) for char in text_page.get_text_bounded())
                    conclusion = "有文字层" if count else "只有图" if images else "无可提取文字"
                    record = {"page": index + 1, "characters": count, "image_objects": images,
                              "has_text_layer": count > 0, "conclusion": conclusion}
                    if include_segments:
                        width, height = page.get_size()
                        scale = WIDTH_PX / width
                        record.update(page_size_pt=[width, height], page_height_px=round(height * scale, 3),
                                      segments=list(text_segments(page, text_page, scale)) if count else [])
                pages.append(record)
    classifications = {page["conclusion"] for page in pages}
    text_pages = [page["page"] for page in pages if page["has_text_layer"]]
    return {"pdf": str(path), "has_text_layer": bool(text_pages),
            "conclusion": next(iter(classifications)) if len(classifications) == 1 else "混合",
            "text_pages": text_pages,
            "image_only_pages": [page["page"] for page in pages if page["conclusion"] == "只有图"],
            "no_text_pages": [page["page"] for page in pages if not page["has_text_layer"]],
            "method": "逐页取字，计非空白、非控制、非替代字符，并统计页面和嵌套表单中的图片。没有做 OCR。",
            "pages": pages}


def main(args):
    if args.dump and args.dump.resolve() == args.pdf.resolve():
        raise InputError("--dump 应写到 PDF 原件之外")
    result = inspect_pdf(args.pdf, include_segments=args.dump is not None)
    if args.dump:
        args.dump.parent.mkdir(parents=True, exist_ok=True)
        atomic_json(args.dump, {**result, "coordinate_width_px": WIDTH_PX})
        result["dump"] = str(args.dump)
        for page in result["pages"]:
            del page["segments"]
    return result


if __name__ == "__main__":
    parser = Parser(description=__doc__)
    parser.add_argument("pdf", type=Path, help="原件 PDF")
    parser.add_argument("--dump", type=Path, help="将逐页文字、位置、字体、字号和可取的颜色写入 UTF-8 JSON")
    sys.exit(run(parser, main))
