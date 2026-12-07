"""Text paragraphs and font/property inheritance across a presentation."""

from _common import from_emu, numeric
from _ooxml import attr, child, children, enabled, first, fraction, integer, tag


TITLE_TYPES = {"title", "ctrTitle"}
BODY_TYPES = {"body", "subTitle", "obj"}
THEME_TOKENS = {"+mj": "majorFont", "+mn": "minorFont"}


def placeholder(shape):
    item = child(shape, "./*/p:nvPr/p:ph")
    if item is None:
        return None
    return {"type": item.get("type", "obj"), "index": integer(item.get("idx")),
            "type_explicit": item.get("type") is not None, "index_explicit": item.get("idx") is not None}


def matching_placeholder(ph, shapes, *, by_index):
    if not ph:
        return None
    candidates = [(shape, placeholder(shape)) for shape in shapes]
    candidates = [(shape, data) for shape, data in candidates if data]
    if by_index:
        exact = [shape for shape, data in candidates if data["index"] == ph["index"]]
        if exact:
            return exact[0]
    kind = ph["type"]
    same_type = next((shape for shape, data in candidates if data["type"] == kind), None)
    if same_type is not None:
        return same_type
    family = TITLE_TYPES if kind in TITLE_TYPES else BODY_TYPES if kind in BODY_TYPES else ()
    return next((shape for shape, data in candidates if data["type"] in family), None)


def paragraph_styles(node, level):
    if node is not None:
        for path in (f"a:lvl{level + 1}pPr", "a:defPPr"):
            item = child(node, path)
            if item is not None:
                yield item


def role_style(master, ph):
    kind = ph["type"] if ph else None
    role = "titleStyle" if kind in TITLE_TYPES else "bodyStyle" if ph else "otherStyle"
    return child(master, f"p:txStyles/p:{role}"), "master." + role


def paragraphs_inheritable(body, level):
    for paragraph in children(body, "a:p"):
        ppr = child(paragraph, "a:pPr")
        if integer(attr(ppr, "lvl")) == level:
            if ppr is not None:
                yield ppr
            break


def source(layer, part):
    return {"layer": layer, **({"part": part} if part else {})}


def script_for(language):
    language = (language or "").lower().replace("_", "-")
    if language.startswith("ja"):
        return "Jpan"
    if language.startswith("ko"):
        return "Hang"
    if any(code in language.split("-") for code in ("hant", "tw", "hk", "mo")):
        return "Hant"
    return "Hans"


def theme_font(theme, family, slot, language):
    record = theme.fonts.get(family, {})
    script = script_for(language)
    choice = record.get(slot)
    font_slot = slot
    if slot == "ea" and not choice:
        choice = record.get("scripts", {}).get(script)
        font_slot = script
    return choice, {"theme_part": record.get("part") or theme.part, "theme_slot": f"{family}.{font_slot}"}


def font_value(choice, origin, theme, slot, fallback_family, language):
    if not choice:
        return None, {**origin, "layer": "default", "reason": "typeface_not_declared"}
    if choice.startswith("+"):
        token, _, token_slot = choice.partition("-")
        canonical_slot = {"lt": "latin", "ea": "ea", "cs": "cs"}.get(token_slot, slot)
        family = THEME_TOKENS.get(token, fallback_family)
        name, info = theme_font(theme, family, canonical_slot, language)
        return name, {**origin, "declared": choice, **info,
                      **({"reason": "theme_typeface_missing"} if name is None else {})}
    return choice, {**origin, "declared": choice}


def read_font(candidates, ref, theme, slot, fallback, lang):
    for node, origin in candidates:
        declared = attr(child(node, f"a:{slot}"), "typeface")
        if declared:
            font, evidence = font_value(declared, origin, theme, slot, fallback, lang)
            if font:
                return font, evidence
            # An explicit theme token can point to an omitted EA family. The renderer
            # then chooses a substitute, so do not present an unrelated font as certain.
            return None, evidence
    if ref:
        family, _, origin = ref
        name, info = theme_font(theme, family, slot, lang)
        if name:
            return name, {**origin, **info}
    name, info = theme_font(theme, fallback, slot, lang)
    return name, {**source("theme" if name else "default", theme.part), **info,
                  **({"reason": "renderer_font_fallback"} if not name else {})}


def property_value(candidates, key, fallback):
    for node, origin in candidates:
        value = node.get(key)
        if value is not None:
            return value, origin
    return fallback, source("default", None)


def resolve_run(run, part, candidates, ref, theme, color_map, fallback_font, scale):
    rpr = child(run, "a:rPr")
    run_origin = source("run", part)
    if rpr is not None:
        candidates = [(rpr, run_origin), *candidates]
    text = child(run, "a:t")
    content = "\n" if tag(run) == "br" else text.text or "" if text is not None else ""
    language, _ = property_value(candidates, "lang", None)
    alt, _ = property_value(candidates, "altLang", None)
    ea_language = next((label for label in (language, alt) if (label or "").lower().startswith(("zh", "ja", "ko"))),
                       language or alt)
    latin, latin_source = read_font(candidates, ref, theme, "latin", fallback_font, language)
    ea, ea_source = read_font(candidates, ref, theme, "ea", fallback_font, ea_language)
    size, size_source = property_value(candidates, "sz", None)
    size_pt = numeric(size) / 100 if size is not None else None
    bold, bold_source = property_value(candidates, "b", "0")
    italic, _ = property_value(candidates, "i", "0")
    color = None
    for node, origin in candidates:
        fill = child(node, "a:solidFill")
        if fill is not None:
            value = theme.color(fill, color_map)
            if value is not None:
                color = {**value, "source": origin}
                break
        if any(child(node, f"a:{kind}") is not None for kind in ("noFill", "gradFill", "pattFill", "blipFill")):
            color = {"hex": None, "source": origin, "reason": "text_fill_not_solid"}
            break
    if color is None and ref and ref[1]:
        color = ref[1]
    return {
        "text": content, "latin": latin, "ea": ea, "font_sources": {"latin": latin_source, "ea": ea_source},
        "language": language, "alt_language": alt,
        "size_pt": size_pt, "effective_size_pt": round(size_pt * scale, 3) if size_pt is not None else None,
        "size_source": size_source, "bold": enabled(bold), "bold_source": bold_source,
        "italic": enabled(italic), "color": color,
        **({"field": run.get("type")} if tag(run) == "fld" else {}),
    }


def inherited_body_properties(body, inherited):
    stack = [child(body, "a:bodyPr"), *(child(child(node, "p:txBody"), "a:bodyPr")
                                        for _, node, _ in inherited)]
    props = {}
    autofit = None
    for item in [node for node in stack if node is not None]:
        for key, value in item.attrib.items():
            props.setdefault(key, value)
        if autofit is None:
            autofit = next((part for part in item if tag(part) in ("noAutofit", "spAutoFit", "normAutofit")), None)
    scale = fraction(autofit.get("fontScale")) if attr(autofit, "fontScale") else 1.0
    return {
        "margins_in": {name: from_emu(integer(props.get(key), default))
                       for name, key, default in (("left", "lIns", 91440), ("top", "tIns", 45720),
                                                  ("right", "rIns", 91440), ("bottom", "bIns", 45720))},
        "anchor": props.get("anchor", "t"), "wrap": props.get("wrap", "square"),
        "direction": props.get("vert", "horz"), "columns": integer(props.get("numCol"), 1),
        "autofit": tag(autofit) or None, "font_scale": scale,
        "font_scale_declared": attr(autofit, "fontScale") is not None,
        "line_spacing_reduction": fraction(attr(autofit, "lnSpcReduction")) if attr(autofit, "lnSpcReduction") else None,
    }


def spacing(node):
    if node is not None:
        amount = child(node, "a:spcPts")
        if amount is not None:
            return {"pt": numeric(amount.get("val")) / 100}
        amount = child(node, "a:spcPct")
        if amount is not None:
            return {"factor": fraction(amount.get("val"))}
    return None


def text_body(body, *, part, inherited, master, master_part, ph, default_style, theme,
              color_map, font_ref=None, table_rpr=None):
    """Read paragraphs with individual font, size and paint origins for each run."""
    if body is None:
        return None
    style, style_origin = role_style(master, ph)
    text_shape = inherited_body_properties(body, inherited)
    fallback_font = "majorFont" if ph and ph["type"] in TITLE_TYPES else "minorFont"
    all_paragraphs = []
    for paragraph in children(body, "a:p"):
        ppr = child(paragraph, "a:pPr")
        level = min(8, max(0, integer(attr(ppr, "lvl"))))
        stack = [(ppr, source("paragraph", part))]
        stack.extend((node, source("shape.list_style", part))
                     for node in paragraph_styles(child(body, "a:lstStyle"), level))
        if table_rpr is not None:
            stack.append((table_rpr, source("table.cell_style", part)))
        for layer, ancestor, ancestor_part in inherited:
            ancestor_body = child(ancestor, "p:txBody")
            stack.extend((node, source(f"{layer}.placeholder.paragraph", ancestor_part))
                         for node in paragraphs_inheritable(ancestor_body, level))
            stack.extend((node, source(f"{layer}.placeholder.list_style", ancestor_part))
                         for node in paragraph_styles(child(ancestor_body, "a:lstStyle"), level))
        stack.extend((node, source(style_origin, master_part)) for node in paragraph_styles(style, level))
        stack.extend((node, source("presentation.default_text_style", "ppt/presentation.xml"))
                     for node in paragraph_styles(default_style, level))
        candidates = [(node, origin) for prop, origin in stack
                      if (node := child(prop, "a:defRPr")) is not None]
        if not candidates:
            candidates = [(paragraph, source("paragraph", part))]
        runs = [resolve_run(run, part, candidates, font_ref, theme, color_map, fallback_font, text_shape["font_scale"])
                for run in paragraph if tag(run) in ("r", "fld", "br")]

        def preferred(element):
            return first(*(child(node, "a:" + element) for node, _ in stack))

        line_spacing, line_source = next(((spacing(setting), origin) for node, origin in stack
                                          if (setting := child(node, "a:lnSpc")) is not None), (None, None))
        align = next((node.get("algn") for node, _ in stack if attr(node, "algn") is not None), None)
        left = next((node.get("marL") for node, _ in stack if attr(node, "marL") is not None), None)
        right = next((node.get("marR") for node, _ in stack if attr(node, "marR") is not None), None)
        all_paragraphs.append({
            "text": "".join(run["text"] for run in runs), "level": level, "alignment": align,
            "margin_left_in": from_emu(integer(left)), "margin_right_in": from_emu(integer(right)),
            "line_spacing": line_spacing, "line_spacing_source": line_source, "space_before": spacing(preferred("spcBef")),
            "space_after": spacing(preferred("spcAft")), "runs": runs,
        })
    return {"text": "\n".join(p["text"] for p in all_paragraphs),
            "paragraphs": all_paragraphs, "frame": text_shape}


def speaker_notes(package, part):
    if not part:
        return None
    root = package.xml(part)
    tree = child(root, "p:cSld/p:spTree")
    items = []
    for shape in tree.iter() if tree is not None else ():
        if tag(shape) != "sp":
            continue
        ph = placeholder(shape)
        if ph and ph["type"] not in BODY_TYPES:
            continue
        text = child(shape, "p:txBody")
        for paragraph in children(text, "a:p"):
            items.append("".join("\n" if tag(run) == "br" else (attr_text.text or "") if
                                 (attr_text := child(run, "a:t")) is not None else "" for run in paragraph))
    return {"part": part, "paragraphs": items, "text": "\n".join(items)}
