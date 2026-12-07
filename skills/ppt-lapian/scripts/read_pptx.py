"""Read editable slide objects, inherited styling and media references from PPTX/POTX."""

from collections import Counter
from dataclasses import dataclass
import hashlib
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import (InputError, PAGE_HINT, arg_parser, clipped_area, from_emu, input_file,
                     run_cli, shape_texts, stage_outputs, text_runs, write_json)
from _graphics import Media, picture_geometry, read_chart, read_smartart, read_table
from _ooxml import (DEFAULT_MAP, Package, attr, child, children, effective_map, enabled, first, image_links,
                    integer, qn, read_fill, read_line, read_shadows, read_theme, referenced_fill, tag)
from _text import matching_placeholder, placeholder, source, speaker_notes, text_body


PRESENTATION = "ppt/presentation.xml"
SHAPES = {"sp", "pic", "cxnSp", "graphicFrame", "grpSp", "contentPart"}
IDENTITY = (1, 0, 0, 1, 0, 0)


def nodes(tree):
    for node in tree if tree is not None else ():
        if tag(node) in SHAPES:
            yield node
        elif tag(node) == "AlternateContent":
            alternatives = [*children(node, "mc:Choice"), child(node, "mc:Fallback")]
            # Read the first supported editable branch. Consume one branch only.
            for branch in alternatives:
                expanded = list(nodes(branch))
                if expanded:
                    yield from expanded
                    break


def motion_details(root, shapes):
    transition = child(root, ".//p:transition")
    cut = None
    if transition is not None:
        effect = next((node for node in transition if tag(node) not in ("sndAc", "extLst")), None)
        cut = {
            "effect": tag(effect) or None, "attributes": dict(effect.attrib) if effect is not None else {},
            "speed": transition.get("spd"), "auto_advance_ms": integer(transition.get("advTm"), None),
            "click_to_advance": enabled(transition.get("advClick", "1")),
        }
    timing = child(root, ".//p:timing")
    effects = []
    if timing is not None:
        overlay_ids = {shape["id"]: shape["overlay_id"] for shape in shapes}
        preset_actions = set()
        for node in children(timing, "p:tnLst//p:cTn"):
            if node in preset_actions or node.get("presetID") is None:
                continue
            actions = children(node, ".//p:animEffect")
            filters = sorted({action.get("filter") for action in actions if action.get("filter")})
            preset = node.get("presetID")
            transform = next((effect for effect in ("animMotion", "animScale", "animRot", "animClr")
                              if child(node, ".//p:" + effect) is not None), None)
            effects.append((node, {
                "effect": filters[0].partition("(")[0] if filters else transform or f"preset_{preset}",
                "class": node.get("presetClass"), "preset_id": preset, "filters": filters,
                "trigger": node.get("nodeType"), "duration_ms": integer(node.get("dur"), None),
            }))
            preset_actions.update(node.iter())
        actions = {"animEffect", "anim", "animMotion", "animScale", "animRot", "animClr", "cmd", "set"}
        for node in timing.iter():
            kind = tag(node)
            if kind not in actions:
                continue
            if kind == "set" and not any(item.text == "style.visibility"
                                         for item in children(node, ".//p:attrName")):
                continue
            if node in preset_actions:
                continue
            effect_filter = node.get("filter")
            effects.append((node, {
                "effect": effect_filter.partition("(")[0] if effect_filter else kind,
                "class": {"in": "entr", "out": "exit"}.get(node.get("transition")),
                "filters": [effect_filter] if effect_filter else [],
            }))
        for node, detail in effects:
            ids = sorted({target.get("spid") for target in children(node, ".//p:spTgt") if target.get("spid")})
            detail.update(target_ids=ids, shapes=sorted(overlay_ids[key] for key in ids if key in overlay_ids))
    records = [detail for _, detail in effects]
    return {"transition": cut, "animations": {"count": len(records),
            "by_effect": dict(Counter(detail["effect"] for detail in records)), "effects": records}}


def matrix_times(a, b):
    aa, ab, ac, ad, ax, ay = a
    ba, bb, bc, bd, bx, by = b
    return (
        aa * ba + ac * bb, ab * ba + ad * bb,
        aa * bc + ac * bd, ab * bc + ad * bd,
        aa * bx + ac * by + ax, ab * bx + ad * by + ay,
    )


def point(matrix, x, y):
    a, b, c, d, tx, ty = matrix
    return a * x + c * y + tx, b * x + d * y + ty


def orientation(box, rotation, flip_h, flip_v):
    x, y, w, h = box
    cx, cy = x + w / 2, y + h / 2
    cosine, sine = math.cos(math.radians(rotation)), math.sin(math.radians(rotation))
    sx, sy = (-1 if flip_h else 1), (-1 if flip_v else 1)
    aa, ab, ac, ad = cosine * sx, sine * sx, -sine * sy, cosine * sy
    return aa, ab, ac, ad, cx - aa * cx - ac * cy, cy - ab * cx - ad * cy


def xfrm(shape):
    return first(child(shape, "p:spPr/a:xfrm"), child(shape, "p:grpSpPr/a:xfrm"), child(shape, "p:xfrm"))


def geometry(shape, inherited, parent):
    transforms = [("shape", xfrm(shape)), *((layer, xfrm(node)) for layer, node, _ in inherited)]
    off_layer, off = next(((layer, item) for layer, transform in transforms
                           if (item := child(transform, "a:off")) is not None), (None, None))
    ext_layer, ext = next(((layer, item) for layer, transform in transforms
                           if (item := child(transform, "a:ext")) is not None), (None, None))
    if off is None or ext is None:
        return {"box_in": None, "corners_in": None, "rotation_deg": None, "flip_h": None, "flip_v": None,
                "box_source": None, "extent_in": None}, parent

    def transform_attribute(key, default):
        return next((node.get(key) for _, node in transforms if attr(node, key) is not None), default)

    x, y = (integer(off.get(key)) for key in ("x", "y"))
    width, height = (integer(ext.get(key)) for key in ("cx", "cy"))
    angle = integer(transform_attribute("rot", "0")) / 60000
    flip_h, flip_v = (enabled(transform_attribute(key, "0")) for key in ("flipH", "flipV"))
    matrix = matrix_times(parent, orientation((x, y, width, height), angle, flip_h, flip_v))
    corners = [point(matrix, px, py) for px, py in ((x, y), (x + width, y), (x + width, y + height), (x, y + height))]
    xs, ys = zip(*corners)
    edges = (math.dist(corners[0], corners[1]), math.dist(corners[0], corners[3]))
    result = {
        "box_in": [from_emu(value) for value in (min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))],
        "corners_in": [[from_emu(px), from_emu(py)] for px, py in corners],
        "extent_in": [from_emu(edge) for edge in edges],
        "rotation_deg": round(angle, 3), "flip_h": flip_h, "flip_v": flip_v,
        "box_source": {"offset": off_layer, "extent": ext_layer},
    }
    group_transform = transforms[0][1]
    origin, extent = child(group_transform, "a:chOff"), child(group_transform, "a:chExt")
    if tag(shape) == "grpSp" and origin is not None and extent is not None:
        cx, cy = integer(extent.get("cx")), integer(extent.get("cy"))
        sx, sy = width / cx if cx else 1.0, height / cy if cy else 1.0
        return result, matrix_times(matrix, (sx, 0, 0, sy, x - sx * integer(origin.get("x")), y - sy * integer(origin.get("y"))))
    return result, parent


@dataclass
class Scope:
    part: str
    root: object
    theme: object
    color_map: dict
    master: object = None
    layout: object = None

    @property
    def tree(self):
        return child(self.root, "p:cSld/p:spTree")


class Presentation:
    def __init__(self, package):
        self.package = package
        self.root = package.xml(PRESENTATION)
        size = child(self.root, "p:sldSz")
        self.width, self.height = (from_emu(integer(attr(size, key))) for key in ("cx", "cy"))
        if self.width <= 0 or self.height <= 0:
            raise InputError("演示文稿缺少有效的页面尺寸")
        self.media = Media(package)
        self.default_style = child(self.root, "p:defaultTextStyle")
        table_styles_part = package.related(PRESENTATION, "tableStyles")
        self.table_styles = package.xml(table_styles_part) if table_styles_part in package.names else None
        self.masters = {}
        self.layouts = {}
        self.charts = {}

    def get_master(self, part):
        if part and part not in self.masters:
            doc = self.package.xml(part)
            theme = read_theme(self.package, self.package.related(part, "theme"))
            self.masters[part] = Scope(part, doc, theme, effective_map(doc, DEFAULT_MAP))
        return self.masters.get(part)

    def get_layout(self, part, fallback_master=None):
        if part and part not in self.layouts:
            root = self.package.xml(part)
            master = self.get_master(self.package.related(part, "slideMaster")) or fallback_master
            if master is None:
                raise InputError(f"版式 {part} 没有可读取的母版")
            theme = read_theme(self.package, self.package.related(part, "themeOverride"), master.theme)
            self.layouts[part] = Scope(part, root, theme, effective_map(root, master.color_map, master.color_map), master)
        return self.layouts.get(part)

    def list_ids(self, scope, path):
        for item in children(scope.root, path):
            target = self.package.target(scope.part, item.get(qn("r", "id")))
            if target:
                yield target

    def background(self, scope, style_scope=None):
        style_scope = style_scope or scope
        background = child(scope.root, "p:cSld/p:bg")
        result = read_fill(child(background, "p:bgPr"), style_scope.theme, style_scope.color_map, self.package.rels(scope.part))
        if result is None:
            result = referenced_fill(self.package, child(background, "p:bgRef"), style_scope.theme, style_scope.color_map)
        return result

    def inheritance(self, scope, ph):
        if not ph:
            return [], ph
        layout = scope.layout
        ancestor = matching_placeholder(ph, nodes(layout.tree), by_index=True) if layout else None
        matched_ph = placeholder(ancestor) if ancestor is not None else None
        if matched_ph and not ph["type_explicit"]:
            ph = {**ph, "type": matched_ph["type"], "type_from": "layout"}
        master = scope.master
        top = matching_placeholder(ph, nodes(master.tree), by_index=False) if master else None
        chain = []
        if ancestor is not None:
            chain.append(("layout", ancestor, layout.part))
        if top is not None:
            chain.append(("master", top, master.part))
        return chain, ph

    def shape_paint(self, elements, scope, group_fill):
        theme, color_map = scope.theme, scope.color_map
        fill = None
        line_ref = first(*(child(item, "p:style/a:lnRef") for _, item, _ in elements))
        line = None
        outline_layer = None
        for layer, item, part in elements:
            props = first(child(item, "p:spPr"), child(item, "p:grpSpPr"))
            rels = self.package.rels(part)
            if fill is None:
                fill = read_fill(props, theme, color_map, rels)
                if fill and fill["type"] == "group" and group_fill is not None:
                    fill = {**group_fill, "inherited_group_fill": True}
                if fill is None:
                    fill = referenced_fill(self.package, child(item, "p:style/a:fillRef"), theme, color_map)
                if fill is not None:
                    fill = {**fill, "source": source(layer, part)}
            if line is None:
                line_value = child(props, "a:ln")
                if line_value is not None:
                    line = read_line(line_value, theme, color_map, rels, line_ref)
                    outline_layer = source(layer, part)
        if line is None and line_ref is not None:
            line = read_line(None, theme, color_map, self.package.rels(scope.part), line_ref)
            outline_layer = source("theme.line_style", theme.format_part)
        if line:
            line["source"] = outline_layer
        return fill, line

    def shape_shadows(self, elements, scope):
        ref = first(*(child(item, "p:style/a:effectRef") for _, item, _ in elements))
        index = integer(attr(ref, "idx"))
        styles = children(scope.theme.format_scheme, "a:effectStyleLst/a:effectStyle")
        theme_shadow = None
        if 0 < index <= len(styles):
            theme_shadow = {"source": source("theme.effect_style", scope.theme.format_part), "reference": index,
                            "shadows": read_shadows(styles[index - 1], scope.theme, scope.color_map,
                                                    scope.theme.color(ref, scope.color_map))}
        for layer, item, part in elements:
            props = first(child(item, "p:spPr"), child(item, "p:grpSpPr"))
            effects = first(child(props, "a:effectLst"), child(props, "a:effectDag"))
            if effects is not None:
                return {"source": source(layer, part), "shadows": read_shadows(effects, scope.theme, scope.color_map),
                        **({"theme_reference": theme_shadow} if theme_shadow else {})}
        return theme_shadow or {"source": None, "shadows": []}

    def text_args(self, scope, ph, inherited, elements):
        font_ref = None
        for layer, item, part in elements:
            style = child(item, "p:style/a:fontRef")
            if attr(style, "idx") in ("minor", "major"):
                origin = source(layer + ".font_ref", part)
                value = scope.theme.color(style, scope.color_map)
                font_ref = (style.get("idx") + "Font", {**value, "source": origin} if value else None, origin)
                break
        master = scope.master or scope
        return {
            "part": scope.part, "inherited": inherited, "master": master.root, "master_part": master.part,
            "ph": ph, "default_style": self.default_style, "theme": scope.theme, "color_map": scope.color_map,
            "font_ref": font_ref,
        }

    def get_chart(self, part, scope):
        key = (part, scope.theme.part, tuple(sorted(scope.color_map.items())))
        if key not in self.charts:
            override = self.package.related(part, "themeOverride") if part else None
            theme = read_theme(self.package, override, scope.theme)
            self.charts[key] = read_chart(self.package, part, theme, scope.color_map)
        return self.charts[key]

    def graphic_frame(self, node, scope, text_args):
        data = child(node, "a:graphic/a:graphicData")
        native_chart = child(data, "c:chart")
        native_table = child(data, "a:tbl")
        uri = attr(data, "uri", "")
        if native_chart is not None:
            target = self.package.target(scope.part, native_chart.get(qn("r", "id")))
            return {"kind": "chart", "chart": self.get_chart(target, scope)}
        if native_table is not None:
            return {"kind": "table", "table": read_table(self.package, scope.part, native_table, self.table_styles,
                                                         scope.theme, scope.color_map, text_args)}
        if child(data, "dgm:relIds") is not None or uri.endswith("/diagram"):
            return {"kind": "smartart", "smartart": read_smartart(self.package, scope.part, data, text_args)}
        return {"kind": "graphic_frame", "graphic_uri": uri}

    def walk(self, tree, scope, results, parent=IDENTITY, ancestry=(), hidden=False, group_fill=None):
        part = scope.part
        rels = self.package.rels(part)
        for shape in nodes(tree):
            xml_kind = tag(shape)
            nv = child(shape, "./*/p:cNvPr")
            identifier = attr(nv, "id")
            number = len(results) + 1
            is_hidden = hidden or enabled(attr(nv, "hidden"))
            inherit, ph = self.inheritance(scope, placeholder(shape))
            box, child_transform = geometry(shape, inherit, parent)
            elements = [("shape", shape, part), *inherit]
            fill, line = self.shape_paint(elements, scope, group_fill)
            sppr = child(shape, "p:spPr")
            geom = first(*(child(item, "p:spPr/a:prstGeom") for _, item, _ in elements))
            preset = attr(geom, "prst", "custom" if child(sppr, "a:custGeom") is not None else None)
            adjustments = {node.get("name"): node.get("fmla") for node in children(geom, "a:avLst/a:gd")}
            record = {
                "id": identifier, "overlay_id": number, "name": attr(nv, "name", ""), "description": attr(nv, "descr"),
                "title": attr(nv, "title"), "depth": len(ancestry), "group_path": list(ancestry),
                "hidden": is_hidden, "placeholder": ph, "xml_type": xml_kind, **box,
                "geometry": preset, "fill": fill, "line": line,
                **({"geometry_adjustments": adjustments} if adjustments else {}),
                "effects": self.shape_shadows(elements, scope),
            }
            if preset == "roundRect" and box["extent_in"]:
                adj = attr(child(geom, "a:avLst/a:gd[@name='adj']"), "fmla")
                if adj is None or adj.startswith("val "):
                    factor = min(0.5, max(0, integer(adj[4:], 16667) / 100000)) if adj else 0.16667
                    record["radius_in"] = round(factor * min(box["extent_in"]), 3)
                    record["radius_source"] = "shape.adjustment" if adj else "preset.roundRect"
            text_args = self.text_args(scope, ph, inherit, elements)
            if xml_kind == "grpSp":
                record["kind"] = "group"
                results.append(record)
                self.walk(shape, scope, results, child_transform, (*ancestry, identifier or str(number)), is_hidden, fill)
                continue
            if xml_kind == "graphicFrame":
                record.update(self.graphic_frame(shape, scope, text_args))
            elif xml_kind == "pic":
                blip_fill = child(shape, "p:blipFill")
                picture_links = image_links(blip_fill, rels)
                width, height = box["extent_in"] or (None, None)
                picture = picture_geometry(blip_fill, picture_links, width, height, self.media)
                coverage = clipped_area(box["box_in"], self.width, self.height) / (self.width * self.height)
                picture["coverage"] = round(coverage, 4)
                record.update({"kind": "picture", "picture": picture})
            elif xml_kind == "cxnSp":
                record["kind"] = "line"
            else:
                txt = text_body(child(shape, "p:txBody"), **text_args)
                if txt is not None:
                    record["text"] = txt
                is_textbox = enabled(attr(child(shape, "p:nvSpPr/p:cNvSpPr"), "txBox"))
                record["kind"] = "placeholder" if ph else "text" if is_textbox else "shape"
            results.append(record)
        return results

    def scope_record(self, scope, layout_parts=None):
        root = scope.root
        shapes = self.walk(scope.tree, scope, [])
        placeholder_fields = ("id", "overlay_id", "name", "placeholder", "box_in", "box_source", "hidden")
        return {
            "part": scope.part, "name": attr(child(root, "p:cSld"), "name"),
            "theme_part": scope.theme.part, "color_map": scope.color_map,
            **({"theme": scope.theme.record()} if not scope.master or scope.theme.part != scope.master.theme.part else {}),
            "background": self.background(scope),
            "placeholders": [{key: item[key] for key in placeholder_fields} for item in shapes if item["placeholder"]],
            "shapes": shapes,
            **({"layouts": layout_parts} if layout_parts is not None else {
                "master_part": scope.master.part, "layout_type": root.get("type"),
                "show_master_shapes": root.get("showMasterSp", "1") not in ("0", "false"),
            }),
        }

    def slide_record(self, index, part, fallback_master):
        root = self.package.xml(part)
        layout = self.get_layout(self.package.related(part, "slideLayout"), fallback_master)
        master = layout.master if layout else fallback_master
        inherited_theme = (layout or master).theme
        theme = read_theme(self.package, self.package.related(part, "themeOverride"), inherited_theme)
        maps = (layout or master).color_map
        scope = Scope(part, root, theme, effective_map(root, maps, master.color_map), master, layout)
        shapes = self.walk(scope.tree, scope, [])
        background = self.background(scope)
        backgrounds = [("slide", part, background)]
        if layout:
            backgrounds.append(("layout", layout.part, self.background(layout, scope)))
        backgrounds.append(("master", master.part, self.background(master, scope)))
        effective = next(({**value, "origin": source(layer, origin)} for layer, origin, value in backgrounds if value), None)
        hints = []
        for sh in shapes:
            run_text = (sh.get("text") or {}).get("text", "")
            metadata = " ".join(value for value in (sh["name"], sh["description"], sh["title"]) if value)
            hits = sorted({match.group() for match in PAGE_HINT.finditer(run_text + " " + metadata)})
            if hits:
                hints.append({"kind": "keyword", "shape": sh["overlay_id"], "matches": hits})
            if sh["kind"] == "picture":
                images = sh["picture"]["images"]
                by_name = (any(key in metadata.lower() for key in ("qrcode", "qr code", "二维码")) or
                           any("qrcode" in item["part"].lower() for item in images))
                if by_name or any(self.media.qr_candidate(item["part"]) for item in images if not item["external"]):
                    hints.append({"kind": "qr_image_candidate", "shape": sh["overlay_id"],
                                  "source": "image_metadata" if by_name else "three_finder_patterns"})
        return {
            "index": index, "part": part, "layout_part": layout.part if layout else None,
            "layout_name": attr(child(layout.root, "p:cSld"), "name") if layout else None,
            "layout_type": attr(layout.root, "type") if layout else None,
            "master_part": master.part, "color_map": scope.color_map, "theme_part": theme.part,
            **({"theme": theme.record()} if theme.part != inherited_theme.part else {}),
            "hidden": root.get("show", "1") in ("0", "false"),
            "show_master_shapes": root.get("showMasterSp", "1") not in ("0", "false") and
            (not layout or layout.root.get("showMasterSp", "1") not in ("0", "false")),
            "background": background, "effective_background": effective, "shapes": shapes, "page_hints": hints,
            "notes": speaker_notes(self.package, self.package.related(part, "notesSlide")),
            "has_timing": child(root, ".//p:timing") is not None,
            "has_transition": child(root, ".//p:transition") is not None,
            **motion_details(root, shapes),
        }

    def read(self, path):
        pres = Scope(PRESENTATION, self.root, None, {})
        master_parts = list(self.list_ids(pres, "p:sldMasterIdLst/p:sldMasterId"))
        fallback = self.get_master(master_parts[0]) if master_parts else None
        if fallback is None:
            fallback = Scope(PRESENTATION, self.root, read_theme(self.package, self.package.related(PRESENTATION, "theme")),
                             DEFAULT_MAP)
        records = []
        for part in master_parts:
            master = self.get_master(part)
            layout_parts = list(self.list_ids(master, "p:sldLayoutIdLst/p:sldLayoutId"))
            for layout in layout_parts:
                self.get_layout(layout, master)
            records.append(self.scope_record(master, layout_parts))
        slides = [self.slide_record(i, part, fallback) for i, part in
                  enumerate(self.list_ids(pres, "p:sldIdLst/p:sldId"), 1)]
        with path.open("rb") as stream:
            sha256 = hashlib.file_digest(stream, "sha256").hexdigest()
        return {
            "schema": "ppt-lapian/structure/0.1", "file": path.name, "sha256": sha256,
            "size_in": {"width": self.width, "height": self.height}, "n_slides": len(slides),
            "theme": fallback.theme.record(), "masters": records,
            "layouts": [self.scope_record(item) for item in self.layouts.values()], "slides": slides,
            "embedded_fonts": [font.get("typeface") for font in
                               children(self.root, "p:embeddedFontLst/p:embeddedFont/p:font")],
        }


def inspect(path):
    with Package(input_file(path, {".pptx", ".potx"})) as package:
        return Presentation(package).read(path)


def structure_summary(deck):
    lines = [f'{deck["file"]} | {deck["n_slides"]} 页 | {deck["size_in"]["width"]} × {deck["size_in"]["height"]} 英寸']
    for slide in deck["slides"]:
        layout = "空白" if slide["layout_type"] == "blank" else slide["layout_name"] or "未命名"
        transition = slide["transition"] or {}
        auto = transition.get("auto_advance_ms")
        effects = "、".join(f"{key} × {count}" for key, count in slide["animations"]["by_effect"].items())
        lines.append(f'\n第 {slide["index"]} 页{ "（隐藏）" if slide["hidden"] else ""} | {layout} | '
                     f'切换 {transition.get("effect") or "—"}，自动 {str(auto) + " ms" if auto is not None else "—"} | '
                     f'动画 {slide["animations"]["count"]} 个 {effects}')
        for shape in slide["shapes"]:
            fill = shape["fill"] or {}
            color = (fill.get("color") or {}).get("hex")
            paint = f'#{color}' if color else fill.get("type", "—")
            blocks = [block for block in shape_texts(shape) if block and block["text"].strip()]
            runs = [run for block in blocks for run in text_runs(block)]
            sizes = sorted({run["effective_size_pt"] for run in runs if run["effective_size_pt"]})
            colors = sorted({(run["color"] or {}).get("hex") for run in runs} - {None})
            notes = []
            if shape["effects"]["shadows"]:
                notes.append("阴影")
            elif (shape["effects"].get("theme_reference") or {}).get("shadows"):
                notes.append("主题有阴影引用")
            if any(block["frame"]["autofit"] == "normAutofit" for block in blocks):
                notes.append("自动缩字")
            label = " ".join(" ".join(block["text"].split()) for block in blocks)[:20]
            bounds = ", ".join(f"{value:g}" for value in shape["box_in"]) if shape["box_in"] else "—"
            lines.append(f'  {shape["overlay_id"]:>3} {shape["kind"]:<12} [{bounds}] 填 {paint} | '
                         f'字 {",".join(f"{pt:g}" for pt in sizes) or "—"} pt '
                         f'{",".join(colors) or "—"} | {label} {" ".join(notes)}'.rstrip())
    return "\n".join(lines) + "\n"


def main(args):
    deck = inspect(args.input)
    with stage_outputs(args.out, ("structure.json", "structure.txt")) as working:
        write_json(working / "structure.json", deck)
        (working / "structure.txt").write_text(structure_summary(deck), encoding="utf-8")


if __name__ == "__main__":
    sys.exit(run_cli(arg_parser("从原件只读提取主题、母版、页面结构、动效、备注和图表数据。",
                                "原件 PPTX 或 POTX"), main))
