"""Read local Open XML parts and resolve DrawingML colors and styles."""

from dataclasses import dataclass
import colorsys
from pathlib import PurePosixPath
import posixpath
import re
from urllib.parse import unquote
from xml.etree import ElementTree as etree
from zipfile import BadZipFile, ZipFile

from PIL import ImageColor

from _common import HEX, InputError, from_emu, numeric, srgb_to_linear


DRAW = "http://schemas.openxmlformats.org/drawingml/2006/"
NS = {
    "a": DRAW + "main",
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "c": DRAW + "chart",
    "dgm": DRAW + "diagram",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
    "mc": "http://schemas.openxmlformats.org/markup-compatibility/2006",
    "x": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
}
STRICT_TO_NORMAL = {
    "http://purl.oclc.org/ooxml/drawingml/" + strict: NS[ns]
    for strict, ns in (("main", "a"), ("chart", "c"), ("diagram", "dgm"))
}
STRICT_TO_NORMAL.update({
    "http://purl.oclc.org/ooxml/presentationml/main": NS["p"],
    "http://purl.oclc.org/ooxml/officeDocument/relationships": NS["r"],
    "http://purl.oclc.org/ooxml/spreadsheetml/main": NS["x"],
})
THEME_SLOTS = ("dk1", "lt1", "dk2", "lt2", *(f"accent{i}" for i in range(1, 7)), "hlink", "folHlink")
DEFAULT_MAP = {"tx1": "dk1", "bg1": "lt1", "tx2": "dk2", "bg2": "lt2"}
COLOR_TAGS = {"srgbClr", "schemeClr", "sysClr", "prstClr", "scrgbClr", "hslClr"}


def qn(prefix, name):
    return f"{{{NS[prefix]}}}{name}"


def tag(node):
    return node.tag.rsplit("}", 1)[-1] if node is not None and isinstance(node.tag, str) else ""


def child(node, path):
    return node.find(path, NS) if node is not None else None


def children(node, path):
    return node.findall(path, NS) if node is not None else []


def attr(node, key, default=None):
    return node.get(key, default) if node is not None else default


def integer(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def enabled(value):
    return value in ("1", "true", "on")


def first(*nodes):
    return next((node for node in nodes if node is not None), None)


class NoDoctype(etree.TreeBuilder):
    def doctype(self, name, public_id, system_id):
        raise InputError("发现不支持的 XML 文档类型声明")


def parse_xml(data):
    return etree.fromstring(data, parser=etree.XMLParser(target=NoDoctype()))


class Package:
    """Follow internal OPC relationships without unpacking or accessing outside the archive."""

    def __init__(self, source):
        self.source = source
        self.z = None
        self._xml = {}
        self._rels = {}

    def __enter__(self):
        try:
            self.z = ZipFile(self.source)
            entries = self.z.infolist()
            self.names = {entry.filename for entry in entries}
            if len(self.names) != len(entries):
                raise InputError("压缩包包含重名的内部路径")
            if any(".." in PurePosixPath(name).parts or name.startswith("/") for name in self.names):
                raise InputError("压缩包包含无效的内部路径")
        except BadZipFile as exc:
            raise InputError("文件不是有效的 Office Open XML 压缩包") from exc
        except Exception:
            if self.z is not None:
                self.z.close()
            raise
        return self

    def __exit__(self, *args):
        self.z.close()

    def read(self, part):
        return self.z.read(part)

    def xml(self, part):
        if part not in self.names:
            raise InputError(f"压缩包缺少内部文件 {part}")
        if part not in self._xml:
            try:
                root = parse_xml(self.read(part))
            except etree.ParseError as exc:
                raise InputError(f"无法读懂 {part} 中的 XML（第 {exc.position[0]} 行）") from exc
            if any(root.tag.startswith("{" + namespace + "}") for namespace in STRICT_TO_NORMAL):
                for node in root.iter():
                    node.tag = self._normalize_tag(node.tag)
                    for name, value in list(node.attrib.items()):
                        normal = self._normalize_tag(name)
                        if name != normal:
                            node.attrib.pop(name)
                            node.set(normal, value)
            self._xml[part] = root
        return self._xml[part]

    @staticmethod
    def _normalize_tag(name):
        if name.startswith("{"):
            namespace, local = name[1:].split("}", 1)
            return f"{{{STRICT_TO_NORMAL.get(namespace, namespace)}}}{local}"
        return name

    def rels(self, part):
        if part not in self._rels:
            folder, name = posixpath.split(part)
            rel_path = posixpath.join(folder, "_rels", name + ".rels")
            result = {}
            if rel_path in self.names:
                for node in children(self.xml(rel_path), "rel:Relationship"):
                    target = node.get("Target", "")
                    external = node.get("TargetMode") == "External"
                    if not external:
                        path = target.split("#", 1)[0]
                        target = posixpath.normpath(path.lstrip("/") if path.startswith("/") else posixpath.join(folder, path))
                        if target not in self.names:
                            target = unquote(target)
                    result[node.get("Id")] = {
                        "part": target, "external": external,
                        "type": node.get("Type", "").rsplit("/", 1)[-1],
                    }
            self._rels[part] = result
        return self._rels[part]

    def related(self, part, kind):
        return next((rel["part"] for rel in self.rels(part).values()
                     if rel["type"] == kind and not rel["external"]), None)

    def target(self, part, rid):
        relation = self.rels(part).get(rid)
        if relation and not relation["external"]:
            return relation["part"]
        return None


def clamp(value):
    return min(1.0, max(0.0, value))


def linear_to_srgb(value):
    value = clamp(value)
    return 12.92 * value if value <= 0.0031308 else 1.055 * value ** (1 / 2.4) - 0.055


def fraction(value):
    if value and value.endswith("%"):
        return numeric(value[:-1]) / 100
    return numeric(value) / 100000


def as_rgb(value):
    if not value or not HEX.fullmatch(value.upper()):
        return None
    return tuple(int(value[i:i + 2], 16) / 255 for i in (0, 2, 4))


def preset_color(name):
    if not name:
        return None
    for abbreviation, full in (("dk", "dark"), ("lt", "light"), ("med", "medium")):
        if name.startswith(abbreviation) and name[len(abbreviation):len(abbreviation) + 1].isupper():
            name = full + name[len(abbreviation):]
            break
    try:
        return tuple(x / 255 for x in ImageColor.getrgb(name))
    except ValueError:
        return None


def color_of(node, colors=None, color_map=None, placeholder=None):
    """Return resolved sRGB/alpha and the original color element with ordered operations."""
    if tag(node) not in COLOR_TAGS:
        node = next((value for value in node if tag(value) in COLOR_TAGS), None) if node is not None else None
    if node is None:
        return None
    kind, value = tag(node), node.get("val")
    operations = [{"kind": tag(op), **dict(op.attrib)} for op in node]
    color_map = DEFAULT_MAP if color_map is None else color_map
    slot = None
    alpha = 1.0
    if kind == "schemeClr":
        slot = color_map.get(value, value)
        if slot == "phClr" and placeholder:
            rgb = as_rgb(placeholder.get("hex"))
            alpha = placeholder.get("alpha", 1.0)
        else:
            rgb = as_rgb((colors or {}).get(slot))
    elif kind == "sysClr":
        rgb = as_rgb(node.get("lastClr"))
    elif kind == "prstClr":
        rgb = preset_color(value)
    elif kind == "scrgbClr":
        rgb = tuple(linear_to_srgb(fraction(node.get(channel))) for channel in ("r", "g", "b"))
    elif kind == "hslClr":
        rgb = colorsys.hls_to_rgb(numeric(node.get("hue")) / 21600000 % 1,
                                  clamp(fraction(node.get("lum"))), clamp(fraction(node.get("sat"))))
    else:
        rgb = as_rgb(value)

    unsupported = []
    for operation in operations:
        op, value = operation["kind"], operation.get("val")
        f = fraction(value)
        if op in ("alpha", "alphaMod", "alphaOff"):
            alpha = clamp({"alpha": f, "alphaMod": alpha * f, "alphaOff": alpha + f}[op])
        elif rgb is None:
            continue
        elif op in ("tint", "shade"):
            mix = clamp(f)
            white = 1 - mix if op == "tint" else 0
            rgb = tuple(linear_to_srgb(srgb_to_linear(channel) * mix + white) for channel in rgb)
        elif op.startswith(("lum", "sat", "hue")) or op == "comp":
            h, light, sat = colorsys.rgb_to_hls(*rgb)
            if op == "comp":
                h += 0.5
            elif op in ("hue", "hueOff", "hueMod"):
                h = {"hue": numeric(value) / 21600000,
                     "hueOff": h + numeric(value) / 21600000, "hueMod": h * f}[op]
            elif op in ("lum", "lumOff", "lumMod"):
                light = {"lum": f, "lumOff": light + f, "lumMod": light * f}[op]
            elif op in ("sat", "satOff", "satMod"):
                sat = {"sat": f, "satOff": sat + f, "satMod": sat * f}[op]
            else:
                unsupported.append(op)
            rgb = colorsys.hls_to_rgb(h % 1, clamp(light), clamp(sat))
        elif op in ("inv", "gray", "gamma", "invGamma"):
            if op == "gray":
                rgb = (sum(weight * channel for weight, channel in zip((0.22, 0.72, 0.06), rgb)),) * 3
            else:
                convert = {"inv": lambda x: 1 - x, "gamma": linear_to_srgb, "invGamma": srgb_to_linear}[op]
                rgb = tuple(convert(channel) for channel in rgb)
        elif re.fullmatch(r"(red|green|blue)(Mod|Off)?", op):
            component, verb = re.fullmatch(r"(red|green|blue)(Mod|Off)?", op).groups()
            channel = ("red", "green", "blue").index(component)
            vector = list(rgb)
            vector[channel] = clamp({"Mod": rgb[channel] * f, "Off": rgb[channel] + f, None: f}[verb])
            rgb = tuple(vector)
        else:
            unsupported.append(op)

    result = {
        "hex": "".join(f"{int(clamp(channel) * 255 + 0.5):02X}" for channel in rgb) if rgb is not None else None,
        "alpha": round(alpha, 4),
        "raw": {"kind": kind, "attributes": dict(node.attrib), "transforms": operations},
    }
    if slot:
        result["theme_slot"] = slot
    if unsupported:
        result["unapplied_transforms"] = unsupported
    return result


@dataclass
class Theme:
    part: str | None
    colors: dict
    color_details: dict
    fonts: dict
    format_scheme: object = None
    format_part: str | None = None
    color_scheme_name: str | None = None
    font_scheme_name: str | None = None

    def record(self):
        return {"part": self.part, "colors": self.colors, "color_details": self.color_details,
                "fonts": self.fonts, "color_scheme_name": self.color_scheme_name,
                "font_scheme_name": self.font_scheme_name}

    def color(self, node, color_map, placeholder=None):
        return color_of(node, self.colors, color_map, placeholder)


def read_theme(package, part, fallback=None):
    base = fallback or Theme(None, dict.fromkeys(THEME_SLOTS), {}, {})
    if not part:
        return base
    root = package.xml(part)
    elements = first(child(root, "a:themeElements"), root)
    clr, font, fmt = [child(elements, f"a:{name}Scheme") for name in ("clr", "font", "fmt")]
    colors, color_details, fonts = base.colors.copy(), base.color_details.copy(), base.fonts.copy()
    for node in clr if clr is not None else ():
        result = color_of(node)
        if result is not None:
            colors[tag(node)] = result["hex"]
            color_details[tag(node)] = result
    for name in ("majorFont", "minorFont"):
        family = child(font, "a:" + name)
        if family is not None:
            fonts[name] = {
                **{key: attr(child(family, f"a:{key}"), "typeface") or None for key in ("latin", "ea", "cs")},
                "scripts": {item.get("script"): item.get("typeface") for item in children(family, "a:font")},
                "part": part,
            }
    return Theme(part, colors, color_details, fonts, first(fmt, base.format_scheme),
                 part if fmt is not None else base.format_part,
                 attr(clr, "name", base.color_scheme_name), attr(font, "name", base.font_scheme_name))


def effective_map(root, inherited, master=None):
    current = child(root, "p:clrMap")
    override = child(root, "p:clrMapOvr")
    if child(override, "a:masterClrMapping") is not None and master is not None:
        return master
    current = first(child(override, "a:overrideClrMapping"), current)
    return {**inherited, **current.attrib} if current is not None else inherited


def image_links(node, rels):
    links = []
    for item in node.iter() if node is not None else ():
        if tag(item) not in ("blip", "svgBlip"):
            continue
        rid = item.get(qn("r", "embed")) or item.get(qn("r", "link"))
        if rid in rels:
            relation = rels[rid]
            links.append({**relation, "representation": "svg" if tag(item) == "svgBlip" else "blip"})
    return links


def read_fill(node, theme, color_map, rels, placeholder=None):
    known = {"noFill", "solidFill", "gradFill", "blipFill", "pattFill", "grpFill"}
    if tag(node) not in known:
        node = next((value for value in node if tag(value) in known), None) if node is not None else None
    kind = tag(node)
    if kind == "solidFill":
        return {"type": "solid", "color": theme.color(node, color_map, placeholder)}
    if kind == "gradFill":
        return {"type": "gradient", "stops": [
            {"position": round(fraction(stop.get("pos")), 4), "color": theme.color(stop, color_map, placeholder)}
            for stop in children(node, "a:gsLst/a:gs")
        ], "angle_deg": numeric(attr(child(node, "a:lin"), "ang"), 0) / 60000,
                "path": attr(child(node, "a:path"), "path")}
    if kind == "blipFill":
        return {"type": "image", "images": image_links(node, rels)}
    if kind == "pattFill":
        return {"type": "pattern", "preset": node.get("prst"),
                "foreground": theme.color(child(node, "a:fgClr"), color_map, placeholder),
                "background": theme.color(child(node, "a:bgClr"), color_map, placeholder)}
    if kind:
        return {"type": "none" if kind == "noFill" else "group"}
    return None


def style_format(theme, ref, is_line=False):
    index = integer(attr(ref, "idx"))
    if index <= 0 or index == 1000:
        return None
    name = "lnStyleLst" if is_line else "fillStyleLst"
    if not is_line and index > 1000:
        name, index = "bgFillStyleLst", index - 1000
    children_of_list = child(theme.format_scheme, "a:" + name)
    if children_of_list is not None and index <= len(children_of_list):
        return children_of_list[index - 1]
    return None


def referenced_fill(package, ref, theme, color_map):
    if ref is None:
        return None
    index = integer(ref.get("idx"))
    node = style_format(theme, ref)
    color = theme.color(ref, color_map)
    rels = package.rels(theme.format_part) if theme.format_part else {}
    fill = read_fill(node, theme, color_map, rels, color)
    return {**(fill or {"type": "none" if index in (0, 1000) else "style_reference"}),
            "reference": {"index": index, "color": color, "theme_part": theme.format_part}}


def read_shadows(effects, theme, color_map, placeholder=None):
    return [
        {"kind": tag(node), "color": theme.color(node, color_map, placeholder),
         "blur_in": from_emu(integer(node.get("blurRad"))),
         "distance_in": from_emu(integer(node.get("dist"))),
         "direction_deg": integer(node.get("dir")) / 60000,
         "attributes": dict(node.attrib)}
        for node in effects.iter()
        if tag(node) in ("outerShdw", "innerShdw", "prstShdw")
    ]


def read_line(node, theme, color_map, rels, reference=None):
    """Read explicit properties, filling omitted ones from the theme line style."""
    preset = style_format(theme, reference, is_line=True)
    if node is None and reference is None:
        return None
    color = theme.color(reference, color_map)
    own_fill = read_fill(node, theme, color_map, rels)
    effective_fill = own_fill or read_fill(preset, theme, color_map, {}, color)
    if effective_fill is None and color and integer(attr(reference, "idx")) > 0:
        effective_fill = {"type": "style_reference", "color": color}
    width = attr(node, "w", attr(preset, "w"))
    dash = first(child(node, "a:prstDash"), child(preset, "a:prstDash"))
    return {"fill": effective_fill, "width_in": from_emu(integer(width)) if width is not None else None,
            "width_pt": round(integer(width) / 12700, 3) if width is not None else None,
            "dash": attr(dash, "val"), "reference": integer(attr(reference, "idx"), None),
            "head": attr(child(node, "a:headEnd"), "type"), "tail": attr(child(node, "a:tailEnd"), "type")}
