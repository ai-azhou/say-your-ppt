"""Static sample markup and CSS checks for the HTML page contract."""

from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import re
import unicodedata
from urllib.parse import unquote, urlsplit

from lxml import etree, html

from _local_fonts import local_font_problem


LAYERS = {"bg", "decor", "frame", "content"}
AREAS = {"title", "body", "footer"}
TEXT_ROLES = {"display", "title", "subtitle", "body", "label", "caption", "footnote",
              "number", "number-hero", "quote"}
SKIP_TEXT = {"script", "style", "template", "noscript"}
BANNED_TAGS = {"svg", "canvas", "video", "iframe"}
COMMENT_OR_STRING = re.compile(r'''/\*.*?\*/|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*' ''', re.S | re.X)
CSS_ESCAPE = r"\\(?:([0-9a-fA-F]{1,6})(?:\r\n|[ \t\r\n\f])?|(\r\n|[\s\S]))"
CSS_NAME = rf"(?:[-\w]|{CSS_ESCAPE})+"
CSS_STRING = r"""(?:"(?:\\[\s\S]|[^"\\])*"|'(?:\\[\s\S]|[^'\\])*')"""
CSS_TOKEN = re.compile(rf"{CSS_STRING}|(?P<name>{CSS_NAME})")
CSS_ARGUMENT = re.compile(rf"\(\s*(?P<argument>{CSS_STRING}|(?:\\[\s\S]|[^)\\])*?)\s*\)")
CSS_AT_RULE = re.compile(rf"@(?P<name>{CSS_NAME})")
CSS_QUOTED = re.compile(CSS_STRING)
SIMPLE = re.compile(r"""([.#])([-\w]+)|\[\s*([-\w]+)\s*(?:=\s*(?:"([^"]*)"|'([^']*)'|([-\w]+)))?\s*\]""")
PSEUDO_ELEMENT = re.compile(r"::?(?:before|after)\b", re.I)
CHART = "data-native"


@dataclass(frozen=True)
class CSSDecl:
    path: Path
    line: int
    selector: str
    property: str
    value: str
    node: object = None
    block: int | None = None
    font_face: bool = False


def classes(node):
    return node.get("class", "").split()


def element_name(node):
    name = node.tag
    if node.get("id"):
        name += "#" + node.get("id")
    if classes(node):
        name += "." + ".".join(classes(node))
    return name


def masked_comments(css):
    return COMMENT_OR_STRING.sub(lambda m: "".join("\n" if c == "\n" else " " for c in m[0])
                                 if m[0].startswith("/*") else m[0], css)


def chunks(value, delimiters):
    start, depth, quote = 0, 0, ""
    escaped = False
    for index, char in enumerate(value):
        if escaped:
            escaped = False
        elif char == "\\":
            escaped = True
        elif quote:
            if char == quote:
                quote = ""
        elif char in "\"'":
            quote = char
        elif char in "([":
            depth += 1
        elif char in ")]" and depth:
            depth -= 1
        elif not depth and char in delimiters:
            yield start, value[start:index], char
            start = index + 1
    yield start, value[start:], ""


def css_entries(source, path, node=None, first_line=1):
    source = masked_comments(source)
    stack = []
    for offset, raw, end in chunks(source, "{};"):
        value = raw.strip()
        selector = " ".join(s for s, _, _ in stack if not s.startswith("@"))
        if node is not None:
            selector = element_name(node)
        line = first_line + source.count("\n", 0, offset + len(raw) - len(raw.lstrip()))
        at_rule = CSS_AT_RULE.match(value)
        at_name = css_unescape(at_rule["name"]).lower() if at_rule else ""
        if end == "{":
            if re.match(r"@(?:-\w+-)?keyframes\b", value, re.I):
                yield CSSDecl(path, line, value, "@keyframes", "", node)
            stack.append((value, offset, at_name == "font-face"))
            continue
        if at_name == "import":
            yield CSSDecl(path, line, selector, "@import", value[at_rule.end():].strip(), node)
        elif (stack or node is not None) and ":" in value:
            key, val = value.split(":", 1)
            key = key.strip()
            yield CSSDecl(path, line, selector, key if key.startswith("--") else css_unescape(key).lower(),
                          re.sub(r"\s*!\s*important\s*$", "", val.strip(), flags=re.I), node,
                          stack[-1][1] if stack else None, stack[-1][2] if stack else False)
        if end == "}" and stack:
            stack.pop()


def css_unescape(value):
    def decoded(match):
        if match[1]:
            codepoint = int(match[1], 16)
            return chr(codepoint) if 0 < codepoint <= 0x10FFFF and not 0xD800 <= codepoint <= 0xDFFF else "\uFFFD"
        return "" if match[2][0] in "\r\n\f" else match[2]

    return re.sub(CSS_ESCAPE, decoded, value)


def css_url(token):
    token = token.strip()
    if token[:1] in ('"', "'") and token[-1:] == token[:1]:
        token = token[1:-1]
    return css_unescape(token)


def css_functions(value):
    for match in CSS_TOKEN.finditer(value):
        if match["name"] is not None and value.startswith("(", match.end()):
            yield css_unescape(match["name"]).lower(), match.end()


def urls(value):
    for name, offset in css_functions(value):
        if name == "url" and (argument := CSS_ARGUMENT.match(value, offset)):
            yield css_url(argument["argument"])
        elif name in ("image-set", "-webkit-image-set"):
            for _, option, separator in chunks(value[offset + 1:], ",)"):
                if quoted := CSS_QUOTED.match(option.lstrip()):
                    yield css_url(quoted[0])
                if separator == ")":
                    break


def local_names(value):
    for name, offset in css_functions(value):
        if name == "local" and (argument := CSS_ARGUMENT.match(value, offset)):
            yield css_url(argument["argument"])


def link_target(value, base, folder, *, stylesheet=False):
    value = re.sub(r"[\t\r\n]", "", value).strip()
    try:
        parsed = urlsplit(value)
    except ValueError:
        return "引用地址无效", None
    if parsed.scheme.lower() == "data":
        if stylesheet:
            return "样式只能引用包内文件", None
        return ("SVG 不可用" if value.lower().startswith("data:image/svg+xml") else None), None
    if parsed.netloc or (parsed.scheme and parsed.scheme.lower() != "file"):
        return "页面和样式不能引用网络资源", None
    decoded_path = unquote(parsed.path)
    if parsed.scheme == "file" or decoded_path.startswith("/") or "\\" in decoded_path or Path(decoded_path).drive:
        return "请用包内相对路径", None
    if not parsed.path:
        return None, None
    try:
        # A stylesheet's relative URLs use its request URL, even if the file is a symlink.
        path = Path(os.path.abspath(base.parent / decoded_path))
        if not path.is_relative_to(folder) or not path.resolve().is_relative_to(folder):
            return "资源路径越出风格包", None
        if path.suffix.lower() in (".svg", ".svgz"):
            return "SVG 不可用", None
        return (None, path) if path.is_file() else ("资源文件不存在", None)
    except (OSError, RuntimeError, ValueError):
        return "引用路径无效", None


def in_native_preview(node):
    return any(parent.get(CHART) == "chart" for parent in node.iterancestors())


def text_runs(root, *, skip_tables=False):
    """Yield visible markup text in document order with the element that owns it."""
    if (not isinstance(root.tag, str) or root.tag in SKIP_TEXT or root.get(CHART) == "chart"
            or (skip_tables and root.tag == "table")):
        return
    if root.text and root.text.strip():
        yield root, root.text
    for child in root:
        yield from text_runs(child, skip_tables=skip_tables)
        if child.tail and child.tail.strip():
            yield root, child.tail


def field_owner(node, slide):
    while node is not None and node is not slide:
        if node.get("data-field") is not None:
            return node
        node = node.getparent()
    return None


def strip_whitespace(value):
    return "".join(value.split())


def parse_chart_payload(box):
    scripts = [node for node in box.iterdescendants("script") if node.get("type") == "application/json"
               and not node.get("src")
               and next((parent for parent in node.iterancestors() if parent.get(CHART) == "chart"), None) is box]
    if len(scripts) != 1:
        raise ValueError("图表盒应有一段内联 application/json 数据")

    def reject_constant(value):
        raise ValueError(f"{value} 不是 JSON 数值")

    return json.loads(scripts[0].text or "", parse_constant=reject_constant)


DECK_CHART_KINDS = ("column", "bar", "line")
CHART_NUMBER = re.compile(r"^(.*?)([+\-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)([^\d]*)$")


def chart_reference_number(value):
    """Match the converter's inline reference.value number grammar."""
    try:
        if isinstance(value, str):
            raw = unicodedata.normalize("NFKC", value).strip().replace("−", "-")
            match = CHART_NUMBER.fullmatch(raw)
            if not match:
                return False
            prefix, literal, _ = match.groups()
            if any(char.isdigit() for char in prefix) or prefix.endswith(("+", "-", ".")):
                return False
            clean = literal.replace(",", "")
            value = float(clean) if "." in clean else int(clean)
        return type(value) in (int, float) and math.isfinite(value)
    except (ValueError, OverflowError):
        return False


def chart_payload_problem(payload):
    """Why the converter would reject this chart box, or None. Mirrors the deck chart block."""
    if not isinstance(payload, dict):
        return "图表数据应为对象"
    if payload.get("kind") not in DECK_CHART_KINDS:
        return ("kind 应为 column（竖柱）、bar（横条）或 line（折线），照 deck 图表块的写法；"
                "样子分别取风格包的 chart.bar、chart.barh、chart.line")
    if "bind" in payload:
        if set(payload) - {"kind", "variant", "bind", "highlight"}:
            return "按路径取数时，外层只留 kind、variant、highlight，数据路径写进 bind"
        bind = payload["bind"]
        if not isinstance(bind, dict) or set(bind) != {"categories", "series"}:
            return "bind 需要 categories 和 series 两项路径"
        categories, series = bind["categories"], bind["series"]
        if not (isinstance(categories, list) and categories and all(isinstance(v, str) for v in categories)):
            return "bind.categories 应为非空的路径列表"
        if not (isinstance(series, list) and series and all(
                isinstance(item, dict) and set(item) == {"name", "values"} and isinstance(item["name"], str)
                and isinstance(item["values"], list) and len(item["values"]) == len(categories)
                and all(isinstance(v, str) for v in item["values"]) for item in series)):
            return "bind.series 每项要有 name 路径和与类目数量相同的 values 路径"
        return None
    categories, series = payload.get("categories"), payload.get("series")
    if not (isinstance(categories, list) and categories
            and all(isinstance(v, str) and v.strip() for v in categories)):
        return "categories 应为非空的类目名列表"
    if not (isinstance(series, list) and series):
        return "series 应为非空列表，每项写 {name, values}"
    for item in series:
        if not (isinstance(item, dict) and isinstance(item.get("name"), str) and isinstance(item.get("values"), list)
                and len(item["values"]) == len(categories)):
            return "series 每项要有 name 和与类目数量相同的 values"
        if any(v is not None and (type(v) not in (int, float) or not math.isfinite(v)) for v in item["values"]):
            return "values 只写数（缺的写 null），单位写进 unit，显示格式写进系列的 number_format"
        if "number_format" in item and not isinstance(item["number_format"], str):
            return "系列的 number_format 应为 Excel 数字格式文字"
    highlight = payload.get("highlight", [])
    if not (isinstance(highlight, list) and all(type(i) is int and 0 <= i < len(categories) for i in highlight)):
        return "highlight 应为类目序号列表，从 0 数"
    if "unit" in payload and not isinstance(payload["unit"], str):
        return "unit 应为文字"
    reference = payload.get("reference")
    if reference is not None and not (isinstance(reference, dict) and isinstance(reference.get("label"), str)
                                      and reference["label"].strip() and "value" in reference):
        return "reference 要有 label 和 value"
    if reference is not None and not chart_reference_number(reference["value"]):
        return f"reference.value 应为有限数字或带单位的单个数值，读到 {reference['value']!r}"
    return None


def slot_needs_width(node, slide):
    layer = node
    while layer.getparent() is not slide:
        layer = layer.getparent()
    if layer.get("data-layer") in ("frame", "decor"):
        return False
    for owner, value in text_runs(node, skip_tables=True):
        field = field_owner(owner, slide)
        name = field.get("data-field").strip() if field is not None else ""
        if name != "mark" and (name != "frame" or not re.fullmatch(r"[\d/]+", strip_whitespace(value))):
            return True
    return False


def parse_compound(token):
    tag = re.match(r"(?:[a-z][-\w]*|\*)", token, re.I)
    conditions = []
    tail = token[tag.end():] if tag else token
    while tail:
        if not (match := SIMPLE.match(tail)):
            return None
        marker, name, attr, double, single, bare = match.groups()
        conditions.append((marker, name, attr, next((x for x in (double, single, bare) if x is not None), None)))
        tail = tail[match.end():]
    return (tag[0].lower() if tag else "*"), conditions


def selector_chain(selector):
    chain = []
    previous = " "
    for _, part, separator in chunks(PSEUDO_ELEMENT.sub("", selector), " >\t\n\r"):
        if part:
            condition = parse_compound(part)
            if condition is None:
                return None
            chain.append((previous, condition))
            previous = " "
        if separator == ">":
            previous = ">"
    return chain or None


def accepts(node, condition):
    tag, attributes = condition
    if tag != "*" and node.tag != tag:
        return False
    for marker, name, attr, value in attributes:
        if marker == "." and name not in classes(node):
            return False
        if marker == "#" and name != node.get("id"):
            return False
        if attr and (node.get(attr) is None or (value is not None and node.get(attr) != value)):
            return False
    return True


def selector_matches(node, chain):
    combiner, condition = chain[-1]
    if not accepts(node, condition):
        return False
    if len(chain) == 1:
        return True
    if combiner == ">":
        parent = node.getparent()
        return parent is not None and selector_matches(parent, chain[:-1])
    return any(selector_matches(parent, chain[:-1]) for parent in node.iterancestors())


def matching_elements(selector, nodes):
    parts = [part.strip() for _, part, _ in chunks(selector, ",")]
    chains = [selector_chain(part) for part in parts]
    if any(chain is None for chain in chains):
        return None
    return [node for node in nodes if any(selector_matches(node, chain) for chain in chains)]


def substituted(value, variables):
    # Only expand declarations with a single known value. The browser owns the cascade.
    expression = re.compile(r"var\(", re.I)
    for _ in range(12):
        start = expression.search(value)
        if start is None:
            break
        inner = re.match(r"(--[-\w]+)(?=\s*[,)]|$)", value[start.end():].lstrip())
        if inner is None:
            break
        args = value[start.end():]
        close = next((offset + len(part) for offset, part, end in chunks(args, ")") if end == ")"), None)
        if close is None:
            break
        name = inner[1]
        options = variables.get(name, set())
        tail = args[:close].lstrip()[len(name):].lstrip()
        if len(options) == 1:
            replacement = next(iter(options))
        elif not options and tail.startswith(","):
            replacement = tail[1:].strip()
        else:
            break
        value = value[:start.start()] + replacement + value[start.end() + close + 1:]
    return value


def gradient_arguments(value):
    for match in re.finditer(r"(?:repeating-)?(?:linear|radial)-gradient\(", value):
        source = value[match.end():]
        stop = next((offset + len(part) for offset, part, end in chunks(source, ")") if end == ")"), None)
        if stop is None:
            continue
        entries = [part.strip() for _, part, _ in chunks(source[:stop], ",")]
        if re.match(r"^(?:to\b|[+-]?[\d.]+(?:deg|rad|grad|turn)\b|(?:circle|ellipse|at|closest-|farthest-)\b)", entries[0]):
            entries.pop(0)
        yield entries


def forbidden(decl, value, elements):
    prop = re.sub(r"^-(?:webkit|moz|ms|o)-", "", decl.property)
    if (prop == "@keyframes" or ((prop.startswith(("animation", "transition")) or
                                prop in ("backdrop-filter", "mix-blend-mode", "clip-path", "mask", "perspective",
                                         "perspective-origin", "backface-visibility", "translate", "scale") or
                                prop.startswith("mask-")) and value not in ("none", "normal", "initial", "unset"))):
        return "约定第四节禁用该写法"
    if prop == "transform-style" and value == "preserve-3d":
        return "禁用 3D 变换"
    if prop == "rotate" and len(value.split()) > 1:
        return "禁用 3D 变换"
    if prop == "filter" and value != "none" and not re.fullmatch(r"grayscale\(\s*(?:1(?:\.0+)?|100%)\s*\)", value):
        return "只支持灰度滤镜 grayscale(1)"
    if prop == "transform" and value != "none":
        remainder = re.sub(r"rotate\((?:[^()]|\([^()]*\))*\)", "", value)
        if remainder.strip():
            return "只支持二维 rotate()"
    if prop in ("box-shadow", "text-shadow") and value != "none":
        if len(list(chunks(value, ","))) > 1:
            return "禁用多重阴影"
        if re.search(r"\binset\b", value):
            return "禁用内阴影"
        items = [item for _, item, _ in chunks(value, " \t\r\n") if item]
        if prop == "box-shadow" and sum(bool(re.match(r"^(?:[.+-]?\d|calc\(|min\(|max\(|clamp\()", item)) for item in items) > 3:
            return "禁用带 spread 的阴影"
    if prop == "content" and PSEUDO_ELEMENT.search(decl.selector) and value not in ("none", "normal"):
        return "禁用带 content 的 ::before 或 ::after"
    if re.search(r"(?:repeating-)?conic-gradient\(", value):
        return "禁用锥形渐变"
    if prop in ("background", "background-image"):
        if any(not 2 <= len(entries) <= 4 for entries in gradient_arguments(value)):
            return "渐变只支持 2–4 个色标"
        if any(urls(value)):
            if elements and all(node.tag == "img" for node in elements):
                return None
            if not elements and all(re.search(r"(?:^|[\s>+~])img(?=[.#\[:\s>+~]|$)", part.strip(), re.I)
                                    and re.search(r"(?:^|[\s>+~])img[^\s>+~]*$", part.strip(), re.I)
                                    for part in decl.selector.split(",")):
                return None
            return "非 img 元素不能用背景图片，请另写 img"
    if prop == "line-height" and value == "normal":
        return "行距要写倍率或固定值"
    if prop == "font-weight" and value not in ("400", "700", "normal", "bold", "inherit", "initial", "unset", "revert"):
        return "字重只支持 400 或 700"
    return None


def check_resources(pack, page, nodes, report, *, font_sheet=None, on_font_file=None):
    visited, declarations = set(), []

    def check(value, path, *, line, attribute, selector, stylesheet=False, font_source=False):
        if font_source and re.sub(r"[\t\r\n]", "", value).strip().lower().startswith("data:"):
            report("font.embedded", path, "字体不能内嵌。西文字体放 style/fonts/，用相对路径引用。中文字体只写进 font-family 栈。",
                   line=line, attribute=attribute, selector=selector)
            return
        reason, resource = link_target(value, path, pack, stylesheet=stylesheet)
        folder = None
        face = None
        if font_source:
            if resource is not None:
                face = on_font_file(resource)
            folder = pack / "style/fonts"
        elif font_sheet is not None and stylesheet:
            folder = font_sheet.parent
        if folder is not None:
            if (reason or resource is None or not resource.is_relative_to(folder)
                    or not resource.resolve().is_relative_to(folder)):
                message = ("字体样式表应放在 style/，字体文件应挪进 style/fonts/"
                           if stylesheet else "随包的西文字体应放在 style/fonts/，并用相对路径引用")
                report("font.file", path, message, line=line, attribute=attribute, selector=selector, value=value)
                return
        if reason:
            report("html.resource", path, reason, line=line, attribute=attribute, selector=selector, value=value)
            return
        elif stylesheet and resource:
            walk_css(resource)
        return face if font_source else resource

    def walk_css(path):
        if path in visited:
            return
        visited.add(path)
        try:
            read_css(path.read_text(encoding="utf-8-sig"), path)
        except (OSError, UnicodeError) as exc:
            report("html.resource", path, f"样式文件读不了：{exc}")

    def read_css(source, path, node=None, first_line=1, *, preview=False):
        entries = list(css_entries(source, path, node, first_line))
        families = {entry.block: css_url(entry.value) for entry in entries
                    if entry.font_face and entry.property == "font-family"}
        for entry in entries:
            where = {"line": entry.line, "attribute": entry.property, "selector": entry.selector}
            if entry.property == "@import":
                quoted = CSS_QUOTED.match(entry.value)
                links = [css_url(quoted[0])] if quoted else list(urls(entry.value))
                if not links:
                    report("html.resource", path, "读不出 @import 的样式路径", **where)
                for link in links:
                    check(link, path, stylesheet=True, **where)
            else:
                font_source = on_font_file is not None and entry.font_face and entry.property == "src"
                if font_source:
                    where["selector"] = "@font-face"
                bundled = []
                for url in urls(entry.value):
                    resource = check(url, path, font_source=font_source, **where)
                    if font_source and resource is not None:
                        bundled.append(resource)
                if font_source:
                    family = families.get(entry.block, "")
                    for name in local_names(entry.value):
                        if problem := local_font_problem(family, name, bundled=bundled):
                            report("font.local", path, problem, value=name, family=family, **where)
                if not preview:
                    declarations.append(entry)

    if font_sheet is not None:
        walk_css(font_sheet)

    for node in nodes:
        preview = in_native_preview(node)
        first_line = node.sourceline or 1
        if node.tag == "style":
            read_css(node.text or "", page, first_line=first_line, preview=preview)
        if node.get("style"):
            read_css(node.get("style"), page, node=node, first_line=first_line, preview=preview)
        where = {"line": first_line, "selector": element_name(node)}
        # A different base or a refresh can change where the copied page loads from.
        if node.tag == "base" or (node.tag == "meta" and node.get("http-equiv") is not None):
            report("html.resource", page, "样张禁用 <base> 和带 http-equiv 的 <meta>", **where)
        rel = node.get("rel", "").lower().split()
        for attr, value in node.items():
            if not value.strip():
                continue
            if attr in ("src", "href", "xlink:href", "poster", "background") or (node.tag, attr) == ("object", "data"):
                check(value, page, attribute=attr, stylesheet=node.tag == "link" and attr == "href" and
                      "stylesheet" in rel, **where)
            elif attr in ("srcset", "imagesrcset"):
                report("html.resource", page, "图片请使用单个包内相对路径 src", attribute=attr, value=value, **where)
    return declarations


def check_css(pack, page, nodes, report, *, on_font_file=None):
    declarations = check_resources(pack, page, nodes, report, on_font_file=on_font_file)
    variables = {}
    for decl in declarations:
        if decl.property.startswith("--"):
            variables.setdefault(decl.property, set()).add(decl.value)
    for decl in declarations:
        if decl.property.startswith("--"):
            continue
        value = substituted(decl.value, variables)
        matches = ([decl.node] if decl.node is not None else
                   matching_elements(decl.selector, nodes) if decl.selector and not decl.selector.startswith("@") else None)
        if matches and all(in_native_preview(node) for node in matches):
            continue
        where = {"line": decl.line, "selector": decl.selector, "attribute": decl.property, "value": decl.value}
        value = value.lower()
        if "var(" in value:
            if decl.property in ("filter", "transform", "box-shadow", "background", "background-image", "font-weight", "line-height"):
                report("html.css_variable", decl.path, "变量的实际值要经层叠才能确定", warning=True, **where)
            # A literal filter, transform, or weight with a variable needs the browser's value first.
            if decl.property in ("filter", "transform", "font-weight", "rotate"):
                continue
        if reason := forbidden(decl, value, matches):
            report("html.css_forbidden", decl.path, reason, **where)
        if (decl.property in ("overflow", "overflow-x", "overflow-y", "text-overflow", "-webkit-line-clamp")
                and (re.search(r"\b(hidden|clip|ellipsis)\b", value) or (decl.property == "-webkit-line-clamp" and value.isdecimal()))
                and matches and any("slide" not in classes(node) and node.tag not in ("html", "body")
                                    and not in_native_preview(node) and "".join(node.itertext()).strip()
                                    for node in matches)):
            report("html.possible_text_clip", decl.path, "有文字的容器可能裁字，需浏览器判断", warning=True, **where)


def parse_document(path, report):
    parser = html.HTMLParser(no_network=True, encoding="utf-8")
    try:
        return html.document_fromstring(path.read_bytes(), parser=parser)
    except (OSError, etree.ParserError, UnicodeError) as exc:
        report("html.parse", path, f"HTML 读不了：{exc}")


def inspect_markup(path, report, fixed_text=()):
    document = parse_document(path, report)
    if document is None:
        return None, []

    nodes = [node for node in document.iter() if isinstance(node.tag, str)]
    slides = [node for node in nodes if "slide" in classes(node)]
    if len(slides) != 1 or slides[0].tag != "main":
        report("html.root", path, "应有且只有一个 main.slide")
        return None, nodes

    slide = slides[0]

    def issue(code, node, message, **details):
        report(code, path, message, line=node.sourceline, selector=element_name(node), **details)

    if slide.get("data-page") != path.stem:
        issue("html.page_id", slide, f"data-page 应和文件名一致，为 {path.stem}", attribute="data-page")

    assigned_layers = {}
    areas = {area: [] for area in AREAS}
    identifiers = set()
    for node in nodes:
        if node.tag == "script" and (not in_native_preview(node) or node.get("type") != "application/json"
                                     or node.get("src") is not None):
            issue("html.script", node, "样张只允许图表盒子里的 JSON 数据脚本")
        if in_native_preview(node):
            continue
        if node.tag in BANNED_TAGS:
            issue("html.forbidden_element", node, f"约定第四节禁止 <{node.tag}>")
        if node.get(CHART) == "chart":
            try:
                payload = parse_chart_payload(node)
            except ValueError as exc:
                issue("html.chart_json", node, f"图表数据 JSON 无法解析：{exc}", attribute=CHART)
            else:
                if problem := chart_payload_problem(payload):
                    issue("html.chart_json", node, f"图表数据转换器不认：{problem}", attribute=CHART)
        if node.getparent() is slide:
            layer = node.get("data-layer")
            if layer not in LAYERS:
                issue("html.layer", node, "画布直接子元素要标 bg、decor、frame 或 content", attribute="data-layer")
            assigned_layers[node] = layer

    for node in slide.iterdescendants():
        if not isinstance(node.tag, str) or in_native_preview(node):
            continue
        ancestry = [node]
        for parent in node.iterancestors():
            if parent is slide:
                break
            ancestry.append(parent)
        layer = next((assigned_layers[parent] for parent in ancestry if parent in assigned_layers), None)
        area = node.get("data-area")
        if area is not None:
            if area not in AREAS:
                issue("html.area", node, "data-area 只能是 title、body 或 footer", attribute="data-area")
            else:
                areas[area].append(node)
                expected = "frame" if area == "footer" else "content"
                if layer != expected:
                    issue("html.area_layer", node, f"{area} 区应在 {expected} 层", attribute="data-area")
        identifier = node.get("data-el")
        if identifier is not None:
            if not identifier.strip() or identifier in identifiers:
                issue("html.element_id", node, "data-el 应非空且页内唯一", attribute="data-el", value=identifier)
            identifiers.add(identifier)
        if node.get("data-field") == "source" and (layer != "frame" or not any(p.get("data-area") == "footer" for p in ancestry)
                                                    or not any(p.get("data-el") == "source" for p in ancestry)):
            issue("html.source", node, "出处应在 frame 层的 footer 区并标 data-el=source", attribute="data-field")
        if node.get("data-show") not in (None, "stage", "handout"):
            issue("html.variant", node, "data-show 应为 stage 或 handout", attribute="data-show")

        if node.get(CHART) == "chart" or any(part.tag in SKIP_TEXT for part in ancestry):
            continue
        texts = [node.text or "", *(child.tail or "" for child in node)]
        if not any(text.strip() for text in texts):
            continue

        def inherited(attr):
            return next((p.get(attr).strip() for p in ancestry if p.get(attr) is not None), "")

        field = inherited("data-field")
        ref = inherited("data-ref")
        role = inherited("data-role")
        if not inherited("data-el"):
            issue("html.text_el", node, "文字要有所属的 data-el", attribute="data-el")
        if not field and not ref:
            issue("html.text_field", node, "文字要标 data-field 或 data-ref", attribute="data-field")
        if field and not re.fullmatch(r"[^.\s]+(?:\.[^.\s]+)*", field):
            issue("html.text_field_path", node, "data-field 应为字段名或点分路径", attribute="data-field", value=field)
        if ref and not re.fullmatch(r"[^.\s]+(?:\.[^.\s]+)+", ref):
            issue("html.text_ref", node, "data-ref 应是 块ID.字段路径", attribute="data-ref", value=ref)
        if role not in TEXT_ROLES:
            issue("html.text_role", node, "文字要标约定中的 data-role", attribute="data-role", value=role)
        if field == "mark" and any(char.isalnum() for text in texts for char in text):
            issue("html.text_mark", node, "mark 只能放不含字或数字的符号", attribute="data-field")

    fixed_runs = {}
    for element, value in text_runs(slide):
        owner = field_owner(element, slide)
        if owner is not None and owner.get("data-field").strip() == "fixed":
            fixed_runs.setdefault(owner, []).append(value)
    for node, values in fixed_runs.items():
        value = "".join(values).strip()
        if strip_whitespace(value) not in fixed_text:
            issue("html.text_fixed", node, "固定字须匹配 fixed_text 中的 text 或 original",
                  attribute="data-field", value=value)

    if len(areas["body"]) != 1:
        issue("html.body", slide, "content 层应有一个 data-area=body", attribute="data-area")
    for area in ("title", "footer"):
        if len(areas[area]) > 1:
            issue("html.area", areas[area][-1], f"一页最多一个 {area} 区", attribute="data-area")
    for node in areas["title"]:
        if any(parent in areas["body"] for parent in node.iterancestors()):
            issue("html.area", node, "单独声明的 title 区不能放在 body 区内", attribute="data-area")
    if (slide.text or "").strip() or any((node.tail or "").strip() for node in slide):
        issue("html.layer", slide, "画布中有脱离四层的直接文字", attribute="data-layer")
    return slide, nodes
