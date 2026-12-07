"""Small PresentationML operations shared by the generator and checker."""

from hashlib import sha256

from lxml import etree
from pptx import Presentation
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.util import Inches

from _deck import InputError
from _style import FLOOR


A = "http://schemas.openxmlformats.org/drawingml/2006/main"
C = "http://schemas.openxmlformats.org/drawingml/2006/chart"
P = "http://schemas.openxmlformats.org/presentationml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PK = "urn:pptkit:deck:0.2"
NS = {"a": A, "c": C, "p": P, "r": R, "pptkit": PK}
EXT_URI = "{5467A82D-9466-4EF9-AECF-FA049D728846}"
VERSION_TITLE = {"stage": "上台版", "handout": "发给领导版"}
HTML_LAYOUT_CHECKS = {"bounds": "出界", "font-floor": "字号下限"}


def tag(ns, local):
    return f"{{{ns}}}{local}"


def node(parent, ns, local, **attrs):
    return etree.SubElement(parent, tag(ns, local), {key: str(value) for key, value in attrs.items()})


def xml(blob):
    return etree.fromstring(blob, parser=etree.XMLParser(resolve_entities=False, no_network=True))


def set_contract(parent, ns, **attrs):
    """Store validation facts in the format's built-in extension point."""
    extension_list = parent.find(tag(ns, "extLst"))
    if extension_list is None:
        extension_list = node(parent, ns, "extLst")
    extension = extension_list.find(f'./{{{ns}}}ext[@uri="{EXT_URI}"]')
    if extension is None:
        extension = node(extension_list, ns, "ext", uri=EXT_URI)
    extension[:] = []
    etree.SubElement(extension, tag(PK, "contract"), attrs, nsmap={"pptkit": PK})


def get_contract(parent, ns):
    name = f"./{{{ns}}}extLst/{{{ns}}}ext[@uri='{EXT_URI}']/{{{PK}}}contract"
    contract = parent.find(name)
    return contract.attrib if contract is not None else {}


def layout_digest(slide, presentation):
    """Bind the browser's layout observations to the written shapes and canvas size."""
    tree = slide._element.find("./p:cSld/p:spTree", NS)
    canvas = f"{presentation.slide_width},{presentation.slide_height}:".encode("ascii")
    return sha256(canvas + etree.tostring(tree, method="c14n", exclusive=True, with_comments=False)).hexdigest()


def text_runs(frame):
    """Yield native text and its inclusive character range in the shape text."""
    offset = 0
    for index, paragraph in enumerate(frame.paragraphs):
        if index:
            offset += 1  # Paragraph separator.
        for run in paragraph._p:
            if run.tag == tag(A, "br"):
                offset += 1
            value = run.findtext(tag(A, "t"))
            if value:
                end = offset + len(value.encode("utf-16-le")) // 2 - 1
                yield paragraph, run, value, (offset, end)
                offset = end + 1


def remove_slides(presentation, keep=()):
    ids = presentation.slides._sldIdLst
    for index, slide_id in enumerate(list(ids)):
        if index not in keep:
            ids.remove(slide_id)
            presentation.part.drop_rel(slide_id.rId)
    root = presentation.part._element
    shows = root.find(tag(P, "custShowLst"))
    if shows is not None:
        root.remove(shows)
    for section_list in root.xpath("./p:extLst/p:ext/*[local-name()='sectionLst']"):
        extension = section_list.getparent()
        extension.remove(section_list)
        if not len(extension):
            extension.getparent().remove(extension)


def _plain_theme_styles(theme):
    scheme = theme.find("./a:themeElements/a:fmtScheme", NS)
    # Keep slot indices stable for the layouts and shape references in the base file.
    for gradient in scheme.findall(".//a:gradFill", NS):
        gradient.tag = tag(A, "solidFill")
        gradient.attrib.clear()
        gradient[:] = []
        node(gradient, A, "schemeClr", val="phClr")
    for effect in scheme.findall("./a:effectStyleLst/a:effectStyle", NS):
        effect[:] = []
        node(effect, A, "effectLst")
    shape_default = theme.find("./a:objectDefaults/a:spDef/a:style", NS)
    for ref, index in (("lnRef", "0"), ("fillRef", "1"), ("effectRef", "0")):
        shape_default.find(tag(A, ref)).set("idx", index)


def populate_theme(presentation, style):
    colors = style.colors
    others = [value.upper() for value in colors["data"][1:]] or [colors["text_2"]]
    palette = {"dk1": colors["text_1"], "lt1": colors["bg"], "dk2": colors["text_2"],
               "lt2": colors["bg_alt"], "accent1": colors["accent"], "hlink": colors["accent"],
               "folHlink": colors["text_2"]}
    palette.update({f"accent{i + 2}": others[i % len(others)] for i in range(5)})
    if "accent_2" in colors:
        color = colors["accent_2"]
        others = [value for value in others if value != color] or [colors["text_2"]]
        palette["accent2"] = color
        palette.update({f"accent{i + 3}": others[i % len(others)] for i in range(4)})
    part = presentation.slide_master.part.part_related_by(RT.THEME)
    theme = xml(part.blob)
    for slot in theme.find(".//a:clrScheme", NS):
        name = etree.QName(slot).localname
        if name in palette:
            slot[:] = []
            node(slot, A, "srgbClr", val=palette[name])
    for theme_role, font_role in (("majorFont", "title"), ("minorFont", "body")):
        group = theme.find(f".//a:fontScheme/a:{theme_role}", NS)
        font = style.fonts[font_role]
        for element, script in (("latin", "latin"), ("ea", "ea"), ("cs", "latin")):
            group.find(tag(A, element)).set("typeface", font[script])
        script_fonts = {element.get("script"): element for element in group.findall(tag(A, "font"))}
        for script in ("Hans", "Hant", "Jpan", "Hang"):
            if script in script_fonts:
                script_fonts[script].set("typeface", font["ea"])
            elif script in {"Hans", "Hant"}:
                node(group, A, "font", script=script, typeface=font["ea"])
    _plain_theme_styles(theme)
    part._blob = etree.tostring(theme, encoding="UTF-8", xml_declaration=True, standalone=True)


def base_presentation(style, variant):
    template = style.directory / "template.pptx"
    if template.is_file():
        presentation = Presentation(template)
        remove_slides(presentation)
        for master in presentation.slide_masters:
            for part in (master, *master.slide_layouts):
                for motion in part._element.xpath(".//p:timing | .//p:transition"):
                    parent = motion.getparent()
                    parent.remove(motion)
                    # Remove a transition-only AlternateContent branch.
                    if etree.QName(parent).localname in {"Choice", "Fallback"} and not len(parent):
                        wrapper = parent.getparent()
                        wrapper.remove(parent)
                        if not len(wrapper):
                            wrapper.getparent().remove(wrapper)
    else:
        presentation = Presentation()
        presentation.slide_width = Inches(style.width)
        presentation.slide_height = Inches(style.height)
        presentation.part._element.find(tag(P, "sldSz")).set("type", "custom")
        populate_theme(presentation, style)
    floors = {f"floor_{role}": str(style.floor(role, variant)) for role in FLOOR}
    set_contract(presentation.part._element, P, variant=variant, **floors)
    return presentation


def new_slide(presentation, layout_name):
    layouts = [layout for master in presentation.slide_masters for layout in master.slide_layouts]
    layout = next((candidate for candidate in layouts if candidate.name == layout_name), None)
    if layout is None:
        layout = next((candidate for candidate in layouts
                       if candidate._element.get("type") == "blank" or candidate.name in ("空白", "Blank")), None)
    if layout is None:
        if not layouts:
            raise InputError("PPTX 底版里没有可用的版式")
        layout = min(layouts, key=lambda candidate: len(candidate.placeholders))
    slide = presentation.slides.add_slide(layout)
    for shape in list(slide.placeholders):
        shape._element.getparent().remove(shape._element)
    return slide


def ensure_notes_master(presentation):
    root = presentation.part._element
    ids = root.find(tag(P, "notesMasterIdLst"))
    if ids is None:
        ids = etree.Element(tag(P, "notesMasterIdLst"))
        master_ids = root.find(tag(P, "sldMasterIdLst"))
        root.insert(root.index(master_ids) + 1 if master_ids is not None else 0, ids)
    notes_rid = presentation.part.relate_to(presentation.part.notes_master_part, RT.NOTES_MASTER)
    ids[:] = []
    node(ids, P, "notesMasterId", **{tag(R, "id"): notes_rid})


def clear_properties(presentation, title):
    package = presentation.part.package
    props = presentation.core_properties
    props._element[:] = []
    props.title = title
    for rid, relationship in list(package._rels.items()):
        if relationship.reltype in {RT.EXTENDED_PROPERTIES, RT.CUSTOM_PROPERTIES, RT.THUMBNAIL}:
            package.drop_rel(rid)
