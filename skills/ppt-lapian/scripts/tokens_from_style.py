#!/usr/bin/env python3
"""style.json -> style/fonts.css, style/tokens.css, style/base.css (see HTML页面约定.md).

usage: python3 -I tokens_from_style.py <风格包目录> <输出 style 目录> [--fonts-dir DIR ...]

Canvas is 1920x1080 CSS px for a 13.333x7.5 in page: 1 in = 144 px, 1 pt = 2 px.
Western font files are copied into <out>/fonts/ and referenced relative to fonts.css.
Only Western system fonts listed in font.<role>.local get local() rules.
Font stacks are written as: Latin, Latin fallbacks, CJK, CJK fallbacks.
"""
import argparse
import json
import pathlib
import re
import shutil
import sys
from urllib.parse import quote

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from _font_files import CJK_FIX, COLLECTION_FIX, COLLECTION_SUFFIXES, FONT_FORMATS, inspect_font, name_key
from _local_fonts import local_font_problem


PX_PER_IN = 144
PX_PER_PT = 2
DEFAULT_FLOOR_PT = {"title": 28, "body": 14, "body_on_stage": 18, "footnote": 10, "label": 10.5}
STAGE_LABEL_PT = 14


def px(value):
    return f"{round(float(value), 2):g}px"


def css_name(key):
    return key.replace("_", "-")


def margins(page):
    value = page.get("safe_margin_in")
    if isinstance(value, dict):
        return [value["left"], value["top"], value["right"], value["bottom"]]
    if isinstance(value, list) and len(value) == 4:
        return value
    raise SystemExit("page.safe_margin_in 应是 [左, 上, 右, 下] 或带 left/top/right/bottom 的对象")


def find_file(rel, roots):
    for root in roots:
        for candidate in (root / rel, root / pathlib.Path(rel).name):
            if candidate.is_file():
                return candidate
    return None


def face_key(font, family):
    if not isinstance(family, str) or name_key(family) not in font.family_names | font.source_names:
        family = font.family
    return family, font.weight, font.style


def role_weight(value):
    if isinstance(value, (int, float)):
        return 700 if value >= 600 else 400
    return 700 if str(value).lower() in {"bold", "700", "semibold", "600"} else 400


def font_fallbacks(fallback, spec, family, script):
    for platform in ("mac", "win"):
        choices = fallback.get(family)
        alt = choices.get(platform) if isinstance(choices, dict) else None
        alt = alt or ((spec.get("fallback") or {}).get(platform) or {}).get(script)
        if alt:
            yield alt


def font_face_css(family, weight, style, source):
    family_css = json.dumps(family, ensure_ascii=False)
    return (f'@font-face {{ font-family: {family_css}; src: {source}; '
            f'font-weight: {weight}; font-style: {style}; font-display: block; }}')


def build(pack, out, font_dirs):
    style = json.loads((pack / "style.json").read_text(encoding="utf-8"))
    page, color, fonts = style["page"], style["color"], style["font"]
    fallback = style.get("fallback") or {}
    # style.json may write a font file from the pack root (style/fonts/X) or from style/ (fonts/X);
    # both mean the file in style/fonts/. Other font sources come only from --fonts-dir.
    roots = list(font_dirs)
    out.mkdir(parents=True, exist_ok=True)

    # fonts.css
    checked = {}

    def western_face(path):
        key = (path.resolve(), path.suffix.lower() in COLLECTION_SUFFIXES)
        if key not in checked:
            result = inspect_font(path)
            if result.cjk_faces:
                print(f"font.cjk 已跳过 {path}。{CJK_FIX}", file=sys.stderr)
            elif result.collection:
                print(f"font.collection 已跳过 {path}。{COLLECTION_FIX}", file=sys.stderr)
            if result.failures:
                print(f"font.unreadable 已跳过 {path}，字体信息读不了（{'；'.join(result.failures)}）", file=sys.stderr)
            checked[key] = result.face
        return checked[key]

    for root in roots:
        for path in sorted(root.rglob("*")):
            if path.suffix.lower() in FONT_FORMATS and path.is_file():
                western_face(path)

    declared_files, missing = {}, []
    for spec in fonts.values():
        if not isinstance(spec, dict):
            continue
        references = spec.get("file") or []
        references = [references] if isinstance(references, str) else references
        for rel in references:
            canonical = pack / (rel if pathlib.PurePosixPath(rel).parts[:1] == ("style",) else f"style/{rel}")
            path = canonical if canonical.is_file() else find_file(rel, roots)
            if path is None:
                missing.append(rel)
                continue
            if font := western_face(path):
                declared_files[face_key(font, spec.get("latin"))] = path
    faces = {}
    bundled = {}
    font_dir = out / "fonts"
    if declared_files:
        if font_dir.is_symlink():
            raise SystemExit("输出 style/fonts/ 应为实际目录，请在此目录放字体文件")
        font_dir.mkdir(exist_ok=True)
    for face, path in sorted(declared_files.items()):
        target = font_dir / path.name
        if target.is_symlink() or (target.exists() and not target.is_file()):
            raise SystemExit(f"输出字体 {target} 应为 style/fonts/ 中的实际文件")
        if target.exists():
            font = western_face(target)
            if font is None:
                continue
        else:
            shutil.copy2(path, target)
            font = western_face(path)
        key = face_key(font, face[0])
        faces[key] = path
        bundled[key] = (target, font)

    bundled_by_name = {(face[0], name): face for face, (_, font) in bundled.items() for name in font.source_names}
    local_sources = {}
    skipped_local = {}
    for spec in fonts.values():
        if not isinstance(spec, dict):
            continue
        for item in spec.get("local") or []:
            # "PostScriptName" (for the Latin family) or {"family", "postscript", "weight", "style"}
            if isinstance(item, str):
                item = {"family": spec.get("latin"), "postscript": item}
            if not isinstance(item, dict):
                continue
            name = item.get("postscript")
            family = item.get("family") or spec.get("latin")
            if not all(isinstance(value, str) and value.strip() for value in (family, name)):
                continue
            weight = item.get("weight") or role_weight(spec.get("weight", "regular"))
            style_ = item.get("style") or ("italic" if "italic" in name.lower() else "normal")
            face = bundled_by_name.get((family, name_key(name)), (family, weight, style_))
            candidates = (bundled[face][1],) if face in bundled else ()
            if problem := local_font_problem(family, name, bundled=candidates):
                skipped_local[(family, name)] = problem
                continue
            source_css = json.dumps(name, ensure_ascii=False)
            local_sources.setdefault(face, set()).add(f"local({source_css})")
    for (family, name), problem in sorted(skipped_local.items()):
        print(f"已跳过 {family} 的 local({name})。{problem}", file=sys.stderr)

    lines = []
    for face, (target, font) in bundled.items():
        url = f"fonts/{quote(target.name)}"
        sources = sorted(local_sources.pop(face, ()), reverse=True)
        sources.append(f'url("{url}") format("{font.format}")')
        lines.append(font_face_css(*face, ", ".join(sources)))
    for face, sources in sorted(local_sources.items()):
        for source in sorted(sources):
            lines.append(font_face_css(*face, source))
    (out / "fonts.css").write_text("\n".join(lines) + "\n", encoding="utf-8")

    # tokens.css
    t = [":root {"]
    width, height = page.get("width_in", 13.333), page.get("height_in", 7.5)
    t += [f"  --page-w: {round(width * PX_PER_IN)}px;", f"  --page-h: {round(height * PX_PER_IN)}px;"]
    for name, value in zip(("left", "top", "right", "bottom"), margins(page)):
        t.append(f"  --m-{name}: {px(value * PX_PER_IN)};")
    grid = page.get("grid") or {}
    if "columns" in grid:
        t.append(f"  --grid-cols: {grid['columns']};")
    if "gutter_in" in grid:
        t.append(f"  --grid-gutter: {px(grid['gutter_in'] * PX_PER_IN)};")
    if "column_in" in grid:
        t.append(f"  --grid-col: {px(grid['column_in'] * PX_PER_IN)};")
    if isinstance(page.get("footer_gap_in"), (int, float)):
        # Space between the content area and the footer; the converter falls back to --grid-gutter.
        t.append(f"  --footer-gap: {px(page['footer_gap_in'] * PX_PER_IN)};")
    for name, value in (page.get("rows_in") or {}).items():
        if isinstance(value, (int, float)):
            t.append(f"  --row-{css_name(name)}: {px(value * PX_PER_IN)};")
    for role, value in color.items():
        if isinstance(value, str) and re.fullmatch(r"[0-9A-Fa-f]{6}", value):
            t.append(f"  --c-{css_name(role)}: #{value.upper()};")
    for index, value in enumerate(color.get("data") or [], start=1):
        t.append(f"  --c-data-{index}: #{value.upper()};")
    for role, spec in fonts.items():
        if not isinstance(spec, dict):
            continue
        stack = []
        # Latin first with its fallbacks, then CJK with its fallbacks: a CJK font carries Latin glyphs
        # and would otherwise shadow the Latin fallbacks.
        for family, script in ((spec.get("latin"), "latin"), (spec.get("ea"), "ea")):
            stack.append(family)
            stack.extend(font_fallbacks(fallback, spec, family, script))
        seen, names = set(), []
        for family in stack:
            if family and family not in seen:
                seen.add(family)
                names.append(f'"{family}"')
        t.append(f"  --f-{css_name(role)}: {', '.join(names)}, sans-serif;")
        t.append(f"  --fw-{css_name(role)}: {role_weight(spec.get('weight', 'regular'))};")
    for role, value in (style.get("size_pt") or {}).items():
        if isinstance(value, (int, float)) and role != "unit_ratio":
            t.append(f"  --s-{css_name(role)}: {px(value * PX_PER_PT)};")
    floors = {**DEFAULT_FLOOR_PT, **{k: v for k, v in (style.get("floor_pt") or {}).items() if isinstance(v, (int, float))}}
    for role, value in floors.items():
        name = "body-min-stage" if role == "body_on_stage" else f"{css_name(role)}-min"
        t.append(f"  --s-{name}: {px(value * PX_PER_PT)};")
    t.append(f"  --s-label-min-stage: {px(max(STAGE_LABEL_PT, floors['label']) * PX_PER_PT)};")
    for role, spec in (style.get("line_height") or {}).items():
        if not isinstance(spec, dict) or "value" not in spec:
            continue
        value = spec["value"]
        t.append(f"  --lh-{css_name(role)}: {px(value * PX_PER_PT) if spec.get('unit') == 'pt' else f'{value:g}'};")
    shape = style.get("shape") or {}
    if isinstance(shape.get("radius_in"), (int, float)):
        t.append(f"  --r-card: {px(shape['radius_in'] * PX_PER_IN)};")
    for key, name in (("rule_thick_pt", "rule-thick"), ("rule_pt", "rule"), ("hair_pt", "hair")):
        if isinstance(shape.get(key), (int, float)):
            t.append(f"  --w-{name}: {px(shape[key] * PX_PER_PT)};")
    t.append("}")
    (out / "tokens.css").write_text("\n".join(t) + "\n", encoding="utf-8")

    # base.css
    base = """*, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }
html, body { width: var(--page-w); height: var(--page-h); background: #FFFFFF; }
body { -webkit-font-smoothing: antialiased; font-kerning: normal; }
.slide { position: relative; width: var(--page-w); height: var(--page-h); overflow: hidden;
  background: var(--c-bg); color: var(--c-text-1);
  font-family: var(--f-body); font-weight: var(--fw-body, 400); font-size: var(--s-body); line-height: var(--lh-body, 1.3); }
.slide > [data-layer] { position: absolute; inset: 0; }
.slide > [data-layer="bg"] { z-index: 0; }
.slide > [data-layer="decor"] { z-index: 1; }
.slide > [data-layer="frame"] { z-index: 2; }
.slide > [data-layer="content"] { z-index: 3; }
body[data-variant="stage"] [data-show="handout"] { display: none !important; }
body[data-variant="handout"] [data-show="stage"] { display: none !important; }
"""
    (out / "base.css").write_text(base, encoding="utf-8")
    if not (out / "components.css").exists():
        (out / "components.css").write_text("/* 风格包的组件写在这里，见 HTML页面约定.md */\n", encoding="utf-8")
    return faces, missing


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("pack", type=pathlib.Path)
    parser.add_argument("out", type=pathlib.Path)
    parser.add_argument("--fonts-dir", type=pathlib.Path, action="append", default=[])
    args = parser.parse_args()
    faces, missing = build(args.pack, args.out, args.fonts_dir)
    print(f"写好 {args.out}/fonts.css（{len(faces)} 个字形）、tokens.css、base.css")
    if missing:
        print("没找到的字体文件：" + "、".join(sorted(set(missing))), file=sys.stderr)


if __name__ == "__main__":
    main()
