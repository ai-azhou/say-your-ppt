"""Estimate the paint immediately behind editable text and flag suspicious intersections."""

from collections import Counter
from dataclasses import dataclass
import math
import unicodedata

from _common import blend_color, color_value, contrast, is_east_asian, painted_shapes, shape_texts


def estimated_width(text, font_pt):
    return font_pt * sum(
        0.30 if char.isspace() else 0.47 if unicodedata.category(char).startswith("P")
        else 1 if is_east_asian(char) else 0.52
        for char in text
    )


def points_for(spacing, font, default=0.0):
    if not spacing:
        return default
    return spacing.get("pt", spacing.get("factor", 1.0) * font)


def intersection(a, b):
    if not a or not b:
        return None
    left, top = max(a[0], b[0]), max(a[1], b[1])
    width = min(a[0] + a[2], b[0] + b[2]) - left
    height = min(a[1] + a[3], b[1] + b[3]) - top
    return (left, top, width, height) if width > 0 and height > 0 else None


def covers(a, b, tolerance=0.04):
    x, y, w, h = a
    return (x <= b[0] + tolerance and y <= b[1] + tolerance and
            x + w >= b[0] + b[2] - tolerance and y + h >= b[1] + b[3] - tolerance)


@dataclass
class Paint:
    scope: str
    shape: dict
    box: tuple
    fill: dict
    corners: list | None = None
    cell: tuple | None = None
    has_text: bool = False

    def location(self):
        return {"scope": self.scope, "shape": self.shape["overlay_id"], "name": self.shape["name"],
                "box_in": self.box, **({"cell": self.cell} if self.cell else {})}

    def at(self, x, y):
        left, top, w, h = self.box
        if not (left <= x <= left + w and top <= y <= top + h):
            return None
        u, v = (x - left) / w, (y - top) / h
        if self.corners:
            (ax, ay), (bx, by), _, (dx, dy) = self.corners
            ux, uy, vx, vy = bx - ax, by - ay, dx - ax, dy - ay
            determinant = ux * vy - uy * vx
            if not determinant:
                return None
            u = ((x - ax) * vy - (y - ay) * vx) / determinant
            v = (ux * (y - ay) - uy * (x - ax)) / determinant
            if not (0 <= u <= 1 and 0 <= v <= 1):
                return None
        kind = self.shape.get("geometry") if not self.cell else "rect"
        fill_kind = self.fill.get("type")
        if kind == "ellipse" and (2 * u - 1) ** 2 + (2 * v - 1) ** 2 > 1:
            return None
        if kind == "roundRect":
            radius = self.shape.get("radius_in", min(w, h) / 6)
            rw, rh = min(0.5, radius / w), min(0.5, radius / h)
            if rw and rh and (max(0.0, abs(u - 0.5) - 0.5 + rw) / rw) ** 2 + (
                    max(0.0, abs(v - 0.5) - 0.5 + rh) / rh) ** 2 > 1:
                return None
        simple_polygon = False
        adj = self.shape.get("geometry_adjustments", {}).get("adj", "")
        if kind in ("trapezoid", "triangle"):
            factor = 0.25 if kind == "trapezoid" else 0.5
            if adj.startswith("val "):
                try:
                    factor = int(adj[4:]) / 100000
                except ValueError:
                    simple_polygon = False
                else:
                    simple_polygon = True
            else:
                simple_polygon = not adj
            if simple_polygon:
                inset = min(0.5, max(0, factor * min(w, h) / w))
                left = (inset if kind == "trapezoid" else factor) * (1 - v)
                right = (inset if kind == "trapezoid" else 1 - factor) * (1 - v)
                if not left <= u <= 1 - right:
                    return None
        paint = color_value(self.fill.get("color")) if fill_kind == "solid" else None
        if paint and paint[1] == 0:
            return None
        if kind in (None, "rect", "roundRect", "ellipse") or simple_polygon:
            return paint or (None, 1.0)
        # The outline may have cutouts unlike its bounding frame.
        return (None, 1.0)


def page_paint(structure, slide):
    """Yield a box and text block in the source drawing order."""
    for scope, shape in painted_shapes(structure, slide):
        box = shape["box_in"]
        if not box or min(box[2:]) <= 0:
            continue
        has_text = any(block["text"].strip() for block in shape_texts(shape))
        table = shape.get("table")
        if table and not (shape.get("rotation_deg") or shape.get("flip_h") or shape.get("flip_v")):
            rows, cols = table["rows"], table["column_widths_in"]
            heights = [row["height_in"] for row in rows]
            for row_index, row in enumerate(rows):
                for cell in row["cells"]:
                    if cell["h_merge"] or cell["v_merge"]:
                        continue
                    col = cell["column"] - 1
                    cell_box = (box[0] + sum(cols[:col]), box[1] + sum(heights[:row_index]),
                                sum(cols[col:col + cell["column_span"]]),
                                sum(heights[row_index:row_index + cell["row_span"]]))
                    if min(cell_box[2:]) > 0:
                        cell_fill = cell["fill"] or ({} if table["style_resolved"] else {"type": "table_style"})
                        yield Paint(scope, shape, cell_box, cell_fill, cell=(row_index + 1, col + 1),
                                    has_text=True), cell["text"]
            continue
        fill = shape["fill"] or {}
        if shape["kind"] in ("picture", "chart", "table", "smartart", "graphic_frame"):
            fill = {"type": shape["kind"]}
        yield Paint(scope, shape, tuple(box), fill, shape.get("corners_in"), has_text=has_text), shape.get("text")


def text_regions(block, box):
    """Approximate the ink rectangle of each run on each line, in page inches."""
    if not block or not block["text"].strip():
        return []
    frame = block["frame"]
    if frame["direction"] != "horz" or frame["columns"] != 1:
        return []
    margins = frame["margins_in"]
    x, y, w, h = box
    width = w - margins["left"] - margins["right"]
    if width <= 0:
        return []
    lines = []
    cursor = 0.0
    for paragraph in block["paragraphs"]:
        if not paragraph["text"].strip():
            continue
        text_left = margins["left"] + paragraph["margin_left_in"]
        limit = max(0.02, width - paragraph["margin_left_in"] - paragraph["margin_right_in"])
        sizes = [run["effective_size_pt"] for run in paragraph["runs"] if run["effective_size_pt"]]
        peak = max(sizes, default=18)
        line_height = points_for(paragraph["line_spacing"], peak, peak * 1.17) / 72
        cursor += points_for(paragraph["space_before"], peak) / 72
        paragraph_lines = [[]]
        used = 0.0
        for run in paragraph["runs"]:
            pt = run["effective_size_pt"] or peak
            for char in run["text"]:
                if char in "\n\r":
                    paragraph_lines.append([])
                    used = 0.0
                    continue
                advance = estimated_width(char, pt) / 72
                if frame["wrap"] != "none" and used and used + advance > limit:
                    paragraph_lines.append([])
                    used = 0.0
                if not paragraph_lines[-1] or paragraph_lines[-1][-1][0] is not run:
                    paragraph_lines[-1].append((run, []))
                paragraph_lines[-1][-1][1].append((char, advance))
                used += advance
        for line in paragraph_lines:
            advances = sum(advance for _, chars in line for _, advance in chars)
            spare = max(0.0, limit - advances)
            align = paragraph.get("alignment")
            left = x + text_left + (spare / 2 if align == "ctr" else spare if align == "r" else 0)
            for run, chars in line:
                content = "".join(char for char, _ in chars)
                count = len(content.strip())
                if count:
                    start = len(content) - len(content.lstrip())
                    end = len(content.rstrip())
                    shift = sum(advance for _, advance in chars[:start])
                    ink_width = sum(advance for _, advance in chars[start:end])
                    size = (run["effective_size_pt"] or peak) / 72
                    lines.append((run, content.strip(), (left + shift, cursor + max(0, line_height - size) / 2,
                                                         ink_width, size)))
                left += sum(advance for _, advance in chars)
            cursor += line_height
        cursor += points_for(paragraph["space_after"], peak) / 72
    usable_height = h - margins["top"] - margins["bottom"]
    free = max(0, usable_height - cursor)
    anchor = (free / 2 if frame["anchor"] == "ctr" else free if frame["anchor"] == "b" else 0)
    return [(run, content, (left, y + margins["top"] + anchor + top, wi, hi))
            for run, content, (left, top, wi, hi) in lines]


def current_background(paints, initial, point):
    translucent = []
    base, layers = initial, []
    for paint in reversed(paints):
        value = paint.at(*point)
        if not value:
            continue
        color, alpha = value
        layers.append(paint)
        if alpha == 1:
            base = color
            break
        translucent.append(value)
    if base is None:
        return None, layers
    for color, alpha in reversed(translucent):
        base = blend_color(color, alpha, base)
    return base, layers


def sample_points(box):
    x, y, w, h = box
    return [(x + u * w, y + v * h) for u in (0.15, 0.5, 0.85) for v in (0.2, 0.5, 0.8)]


def rounded_box(box):
    return [round(value, 3) for value in box]


def suspect_overlap(focus, other, ink_boxes, in_front):
    if not in_front and (other.has_text or covers(other.box, focus.box)):
        return None
    if focus.cell and focus.shape is other.shape:
        return None
    hit = next((box for box in ink_boxes if intersection(box, other.box) and
                any(other.at(*point) for point in sample_points(box))), None)
    if hit is not None and (in_front or not all(all(other.at(*point) for point in sample_points(box))
                                                for box in ink_boxes)):
        return {"basis": "estimated_ink", "intersection_in": rounded_box(intersection(hit, other.box))}
    # A small dot can intrude on the edge of the number's box while missing
    # the sampled ink, especially after a font substitution.
    cut = intersection(focus.box, other.box)
    if (not in_front and hit is None and cut and other.shape.get("geometry") == "ellipse" and
            min(cut[2:]) >= 0.035 and max(other.box[2:]) <= 0.6 and
            any(box[0] < other.box[0] + other.box[2] and box[0] + box[2] > other.box[0] for box in ink_boxes)):
        return {"basis": "dot_intersects_text_frame", "intersection_in": rounded_box(cut)}
    return None


def text_backgrounds(structure, slide):
    background = slide.get("effective_background") or {}
    initial = "FFFFFF" if background.get("type") in (None, "none") else None
    color = color_value(background.get("color")) if background.get("type") == "solid" else None
    if color:
        initial = blend_color(*color, "FFFFFF")
    stack = list(page_paint(structure, slide))
    paint_objects = [(index, paint) for index, (paint, _) in enumerate(stack)
                     if paint.fill.get("type") not in (None, "none")
                     and (paint.fill.get("color") or {}).get("alpha") != 0]
    width, height = (structure["size_in"][key] for key in ("width", "height"))
    page_box = (0, 0, width, height)
    pairs, overlaps, unresolved = [], [], Counter()
    for index, (focus, block) in enumerate(stack):
        if not block or not block["text"].strip() or not intersection(page_box, focus.box):
            continue
        if focus.shape.get("rotation_deg") or focus.shape.get("flip_h") or focus.shape.get("flip_v"):
            unresolved["rotated_or_flipped_text"] += 1
            continue
        regions = text_regions(block, focus.box)
        if not regions:
            unresolved["unsupported_text_frame"] += 1
            continue
        ink_boxes = [box for _, _, region in regions if (box := intersection(page_box, region))]
        if not ink_boxes:
            continue
        areas = [focus.box, *ink_boxes]
        left, top = min(box[0] for box in areas), min(box[1] for box in areas)
        region_box = (left, top, max(box[0] + box[2] for box in areas) - left,
                      max(box[1] + box[3] for box in areas) - top)
        layer_candidates = [(j, paint) for j, paint in paint_objects
                            if j != index and intersection(paint.box, region_box)]
        for j, paint in layer_candidates:
            if hit := suspect_overlap(focus, paint, ink_boxes, j > index):
                overlaps.append({"text_shape": focus.location(), "other_shape": paint.location(),
                                 "text": block["text"][:32], "other_in_front": j > index, **hit})
        behind = [paint for j, paint in layer_candidates if j < index]
        if focus.fill.get("type") not in (None, "none"):
            behind.append(focus)
        front = [paint for j, paint in layer_candidates if j > index]
        for run, content, region in regions:
            foreground = color_value(run["color"])
            if not foreground or not run["effective_size_pt"]:
                unresolved["unknown_text_color_or_size"] += 1
                continue
            if foreground[1] == 0:
                continue
            region = intersection(page_box, region)
            if not region:
                continue
            seen = Counter()
            layers_by_pair = {}
            for point in sample_points(region):
                if any(paint.at(*point) for paint in front):
                    unresolved["foreground_shape_over_text"] += 1
                    continue
                underneath, layers = current_background(behind, initial, point)
                if underneath is None:
                    unresolved["image_gradient_or_unknown_paint"] += 1
                    continue
                key = underneath, tuple((p.scope, p.shape["overlay_id"], p.cell) for p in layers)
                seen[key] += 1
                layers_by_pair[key] = layers
            for key, count in seen.items():
                underneath, _ = key
                shown = blend_color(*foreground, underneath)
                ratio = contrast(shown, underneath)
                minimum = 3 if run["effective_size_pt"] >= 24 else 4.5
                pairs.append({
                    "text_shape": focus.location(), "text": content[:32],
                    "foreground_declared_hex": foreground[0], "foreground_alpha": foreground[1],
                    "foreground_hex": shown, "background_hex": underneath,
                    "background_layers": [paint.location() for paint in layers_by_pair[key]],
                    "ratio": round(ratio, 4), "minimum": minimum, "passes": ratio >= minimum,
                    "ink_samples": count,
                })
    return pairs, overlaps, unresolved

