"""Pixel and canvas operations shared by the image tools."""

import numpy as np
from PIL import Image, ImageOps

from _common import InputError

CANVAS = (1920, 1080)
FONT_CROP_INFO = "lapian_reference"


def load_rgb(path):
    with Image.open(path) as image:
        image = ImageOps.exif_transpose(image)
        if image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info:
            return Image.alpha_composite(Image.new("RGBA", image.size, "white"),
                                         image.convert("RGBA")).convert("RGB")
        return image.convert("RGB")


def fitted_region(size):
    scale = min(CANVAS[0] / size[0], CANVAS[1] / size[1])
    width, height = (max(1, round(side * scale)) for side in size)
    return ((CANVAS[0] - width) // 2, (CANVAS[1] - height) // 2, width, height)


def normalize(image):
    """Fit without stretching. Return the slide and the occupied rectangle."""
    if image.size == CANVAS:
        return image, (0, 0, *CANVAS)
    x, y, width, height = fitted_region(image.size)
    fitted = image.resize((width, height), Image.Resampling.LANCZOS)
    slide = Image.new("RGB", CANVAS, "white")
    slide.paste(fitted, (x, y))
    return slide, (x, y, width, height)


def checked_region(region, size):
    x, y, w, h = region
    if x < 0 or y < 0 or w < 1 or h < 1 or x + w > size[0] or y + h > size[1]:
        raise InputError(f"区域 {region} 超出 {size[0]}×{size[1]} 图像，或宽、高无效")
    return x, y, x + w, y + h


def rgb_counts(pixels):
    packed = pixels.reshape(-1, 3).astype(np.uint32)
    encoded = (packed[:, 0] << 16) | (packed[:, 1] << 8) | packed[:, 2]
    codes, counts = np.unique(encoded, return_counts=True)
    return codes, counts


def unpack_rgb(code):
    code = int(code)
    return code >> 16, (code >> 8) & 255, code & 255


def print_rgb(code):
    return f"{int(code):06X}"


def ranked_colors(codes, counts, total, top):
    order = np.lexsort((codes, -counts))[:top]
    return [{"hex": print_rgb(codes[i]), "pixels": int(counts[i]),
             "fraction": round(int(counts[i]) / total, 8)} for i in order]
