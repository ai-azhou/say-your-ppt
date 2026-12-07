"""Check a local style-pack/0.2 folder against the documented contract."""

from datetime import date, datetime
import json
import math
from pathlib import Path, PurePosixPath
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import HEX, InputError, arg_parser, contrast, json_file, read_structure, run_cli, stage_outputs, write_json
from _font_files import check_pack_fonts


REQUIRED = (
    "schema", "id", "name", "origin", "idea", "fit", "avoid", "page", "color", "font", "size_pt",
    "floor_pt", "line_height", "shape", "motif", "pages", "motion", "rules", "semantics", "fallback", "checks", "provenance",
)
COLOR_ROLES = ("bg", "bg_alt", "surface", "text_1", "text_2", "text_3", "rule", "hair",
               "accent", "accent_soft", "on_accent", "data", "good", "warn", "bad")
OPTIONAL_COLORS = ("title", "accent_2")
SOLID_ROLES = set(COLOR_ROLES + OPTIONAL_COLORS) - {"data"}
FONT_ROLES = ("title", "body", "number", "label")
SIZE_ROLES = ("display", "title", "subtitle", "body", "label", "caption", "footnote", "number_hero", "number")
PAGE_ROLES = ("cover", "agenda", "section", "statement", "kpi", "compare", "timeline",
              "chart", "table", "quote", "closing", "checklist")
# 规格 v0.2 第五节的两种可选页：要点列表、图片或截图。可以不写；写了要有配方、容量、安全框，
# 没有示范页时 sample_slide、layout_name 写 null，不要求 fidelity。
OPTIONAL_PAGE_ROLES = ("points", "picture")
PROVENANCE_FIELDS = ("page", "color", "font", "size_pt", "floor_pt", "line_height", "shape", "motif",
                     "pages", "motion", "rules", "semantics", "fallback", "checks")


def text(value):
    return isinstance(value, str) and bool(value.strip())


def number(value):
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        return False


def valid_hex(value):
    return isinstance(value, str) and HEX.fullmatch(value) is not None


def flatten_provenance(value, prefix=""):
    for key, item in value.items():
        path = f"{prefix}.{key}" if prefix else key
        if isinstance(item, dict):
            yield from flatten_provenance(item, path)
        else:
            yield path, item


def local_file(folder, reference):
    relative = PurePosixPath(reference)
    if relative.is_absolute() or ".." in relative.parts or "\\" in reference:
        return False
    path = folder.joinpath(*relative.parts).resolve()
    return path.is_relative_to(folder.resolve()) and path.is_file()


def valid_source(value, prefix):
    return text(value) and value.startswith(prefix + ":") and bool(value.split(":", 1)[1].strip())


def reference_layouts(structure):
    if not structure:
        return {}
    types = {layout["part"]: layout.get("layout_type") for layout in structure["layouts"]}
    return {
        slide["index"]: ("空白" if (slide.get("layout_type") or types.get(slide["layout_part"])) == "blank"
                         or (slide.get("layout_name") or "").casefold() == "blank"
                         else slide.get("layout_name") or "未命名")
        for slide in structure["slides"]
    }


def validate(folder, *, stage=False, structure=None):
    if not folder.is_dir():
        raise InputError(f"找不到风格包目录 {folder}")
    folder = folder.resolve()
    style = json_file(folder / "style.json")
    problems, contrasts, warnings = [], [], []

    def add(key, message):
        problems.append({"field": key, "message": message})

    def report_font(code, path, message, *, warning=False, **details):
        if isinstance(path, Path):
            path = str(path.relative_to(folder))
        (warnings if warning else problems).append({"code": code, "field": path, "message": message, **details})

    def expect(condition, key, message):
        if not condition:
            add(key, message)

    def object_field(key):
        value = style.get(key)
        if isinstance(value, dict):
            return value
        if key in style:
            add(key, "应为 JSON 对象")
        return {}

    for name in REQUIRED:
        if name not in style:
            add(name, "缺少必填字段")
    expect(style.get("schema") == "style-pack/0.2", "schema", "应为 style-pack/0.2")
    for name in ("id", "name", "idea"):
        expect(text(style.get(name)), name, "应为非空文字")
    for name in ("fit", "avoid", "rules"):
        entries = style.get(name)
        expect(isinstance(entries, list) and bool(entries) and all(text(item) for item in entries),
               name, "应为非空文字列表")
    for key in ("shape", "line_height", "fallback"):
        expect(bool(object_field(key)), key, "请填写该字段的具体参数")
    if "semantics" in style:
        expect(isinstance(style["semantics"], dict) and bool(style["semantics"]), "semantics",
               "应为非空对象，写清颜色和记号的用法")
    checks = object_field("checks")
    for name in ("motion", "motif"):
        expect(isinstance(style.get(name), (dict, list)) and bool(style[name]), name, "请填写该字段的具体参数")

    origin = object_field("origin")
    expect(origin.get("kind") in ("builtin", "pulled"), "origin.kind", "应为 builtin 或 pulled")
    expect(text(origin.get("from")), "origin.from", "应填写原文件名或来源名")
    total = origin.get("pages")
    expect(type(total) is int and total > 0, "origin.pages", "应为正整数")
    try:
        made_at = origin.get("made_at")
        if not text(made_at):
            raise ValueError
        if "T" in made_at:
            datetime.fromisoformat(made_at)
        else:
            date.fromisoformat(made_at)
    except ValueError:
        add("origin.made_at", "应使用 ISO 日期或时间")
    layouts = reference_layouts(structure)
    if layouts:
        expect(total == len(layouts), "origin.pages", "应和结构文件的页数一致")

    page = object_field("page")
    width = page.get("width_in", page.get("w_in", page.get("width")))
    height = page.get("height_in", page.get("h_in", page.get("height")))
    expect(number(width) and abs(width - 13.333) <= 0.01, "page.width_in", "应按 13.333 英寸参考宽度写")
    expect(number(height) and height > 0, "page.height_in", "应为等比换算后的正数")
    margins = next((page[name] for name in ("safe_margin_in", "margins_in", "safe_in", "margin_in", "margin")
                    if name in page), None)
    values = ([margins.get(side) for side in ("left", "top", "right", "bottom")] if isinstance(margins, dict)
              else margins)
    valid_margins = isinstance(values, list) and len(values) == 4 and all(number(value) and value >= 0 for value in values)
    expect(valid_margins, "page.safe_margin_in", "应填写左、上、右、下四个非负英寸值")
    if valid_margins and number(width) and number(height):
        expect(values[0] + values[2] < width and values[1] + values[3] < height,
               "page.safe_margin_in", "四边边距应留出有效正文区域")

    palette = object_field("color")
    for role in (*COLOR_ROLES, *(role for role in OPTIONAL_COLORS if role in palette)):
        if role == "data":
            entries = palette.get(role)
            expect(isinstance(entries, list) and bool(entries) and all(valid_hex(item) for item in entries),
                   "color.data", "应为一个或多个 6 位大写十六进制颜色")
        else:
            expect(valid_hex(palette.get(role)), "color." + role, "应为 6 位大写十六进制颜色")
    if valid_hex(palette.get("title", "")):
        expect(palette["title"] != palette.get("text_1"), "color.title", "标题色和正文色相同时省略 title")
    if valid_hex(palette.get("accent_2", "")):
        expect(palette["accent_2"] != palette.get("accent"), "color.accent_2", "第二强调色应与主强调色不同")
    for role, record in object_field("color_adjusted").items():
        path = "color_adjusted." + role
        if role not in SOLID_ROLES or not valid_hex(palette.get(role)):
            add(path, "应对应 color 中已填写的单色角色")
            continue
        if not isinstance(record, dict):
            add(path, "应为含 original、adjusted 和 why 的对象")
            continue
        for key in ("original", "adjusted"):
            expect(valid_hex(record.get(key)), f"{path}.{key}", "应为 6 位大写十六进制颜色")
        if valid_hex(record.get("adjusted")):
            expect(record["adjusted"] == palette[role], path + ".adjusted", "应和 color 中这个角色的颜色一致")
            expect(record["adjusted"] != record.get("original"), path + ".original", "原色和调整后应不同")
        expect(text(record.get("why")), path + ".why", "请写换色原因")
    faces = object_field("font")
    check_pack_fonts(folder, faces, report_font, enforce_paths=False)
    for role in FONT_ROLES:
        item = faces.get(role, {})
        if not isinstance(item, dict):
            add("font." + role, "应为字体对象")
            continue
        for key in ("latin", "ea", "weight"):
            value = item.get(key)
            expect(text(value) or (key == "weight" and number(value) and 100 <= value <= 900),
                   f"font.{role}.{key}", "缺少字体名或字重")
    provenance = dict(flatten_provenance(object_field("provenance")))
    sizes, floors = object_field("size_pt"), object_field("floor_pt")
    for role in SIZE_ROLES:
        expect(number(sizes.get(role)) and sizes[role] > 0, "size_pt." + role, "应为正数字号")
    for role, minimum in (("title", 28), ("body", 18 if stage else 14), ("footnote", 10)):
        floor = floors.get(role)
        expect(number(floor) and floor >= minimum, "floor_pt." + role, f"应至少为 {minimum} pt")
        actual_floor = max(minimum, floor) if number(floor) else minimum
        if number(sizes.get(role)) and sizes[role] < actual_floor:
            source = provenance.get("size_pt." + role, provenance.get("size_pt"))
            expect(origin.get("kind") == "pulled" and valid_source(source, "measured"),
                   "size_pt." + role, f"低于 {actual_floor} pt 仅可保留原稿实测值，来源应写 measured:…")

    pairs = checks.get("contrast")
    if not isinstance(pairs, list) or not pairs:
        add("checks.contrast", "应填写实际用法的非空列表，每条给 foreground、background、ratio")
        pairs = []
    for index, pair in enumerate(pairs):
        path = f"checks.contrast.{index}"
        if not isinstance(pair, dict):
            add(path, "应为对比度对象")
            continue
        foreground, background = pair.get("foreground"), pair.get("background")
        if foreground == "title" and "title" not in palette:
            fg_hex = palette.get("text_1")
        else:
            fg_hex = palette.get(foreground) if text(foreground) and foreground in SOLID_ROLES else None
        bg_hex = (palette.get(background) if text(background) and background in SOLID_ROLES
                  else background)
        expect(valid_hex(fg_hex), path + ".foreground", "应为已填写的单色前景角色，未单列的 title 沿用 text_1")
        expect(valid_hex(bg_hex), path + ".background", "应为实际底色的单色角色或 6 位大写色值")
        reported = pair.get("ratio")
        expect(number(reported) and 1 <= reported <= 21, path + ".ratio", "应为 1 至 21 的数字比值")
        if not valid_hex(fg_hex) or not valid_hex(bg_hex):
            continue
        default_size = {"title": "title", "text_3": "footnote", "on_accent": "label"}.get(foreground, "body")
        role = pair.get("size_role", default_size)
        if role not in SIZE_ROLES:
            add(path + ".size_role", "应为 size_pt 里的字号角色")
            continue
        ratio = contrast(fg_hex, bg_hex)
        if number(reported) and 1 <= reported <= 21:
            expect(abs(reported - ratio) <= 0.0051, path + ".ratio", f"依前景和实际底色重算为 {ratio:.4f}:1")
        pt = max((val for val in (sizes.get(role), floors.get(role)) if number(val)), default=0)
        threshold = 3.0 if pt >= 24 else 4.5
        contrasts.append({"foreground": foreground, "background": background, "size_role": role,
                          "ratio": round(ratio, 4), "minimum": threshold})
        expect(ratio >= threshold, path + ".ratio", f"{foreground} / {background} 为 {ratio:.4f}:1，需至少 {threshold}:1")

    pages = object_field("pages")
    pulled = origin.get("kind") == "pulled"

    def is_page(value):
        return type(value) is int and value > 0 and (type(total) is not int or value <= total)

    def page_record(record, path, *, extra=False, closing=False, optional=False):
        if not isinstance(record, dict):
            add(path, "应提供该页型的记录")
            return
        for name in ("recipe", *(("name", "what_for") if extra else ())):
            expect(text(record.get(name)), path + "." + name, "应为非空文字")
        capacity = record.get("capacity")
        max_count = capacity.get("max") if isinstance(capacity, dict) else None
        comfortable = capacity.get("comfortable") if isinstance(capacity, dict) else None
        expect(type(max_count) is int and type(comfortable) is int and 0 < comfortable <= max_count,
               path + ".capacity", "应提供正整数 max（最多）和 comfortable（舒服），且 comfortable 不超过 max")
        if isinstance(capacity, dict) and "unit" in capacity:
            expect(text(capacity["unit"]), path + ".capacity.unit", "应为非空文字，如条、张、行")
        sample = record.get("sample_slide")
        borrow = record.get("borrowed_from")
        fidelity = record.get("fidelity")
        allow_missing_sample = (optional and sample is None) or (
            not extra and sample is None and "sample_slide" in record and
            (fidelity == "降级" or (fidelity == "近似" and is_page(borrow))))
        expect(is_page(sample) or allow_missing_sample, path + ".sample_slide",
               "应填原稿示范页页码；无示范时填 null，并按档位记录借用页")
        if "borrowed_from" in record:
            expect(is_page(borrow) and sample is None and fidelity == "近似" and not extra, path + ".borrowed_from",
                   "只在近似且无示范页时填借用页的原稿页码")
        if pulled and closing and sample is None:
            expect(fidelity == "近似" and is_page(borrow), path + ".borrowed_from",
                   "原稿缺结尾时，标近似并填借用的正文页")
        reference = sample if is_page(sample) else borrow if is_page(borrow) else None
        layout = record.get("layout_name")
        if reference is None:
            expect(layout is None and ("layout_name" in record or optional), path + ".layout_name", "无示范或借用页时应填 null")
        else:
            expect(text(layout) and layout.casefold() != "blank", path + ".layout_name",
                   "应填写原稿的 slideLayout 名称；空白写「空白」")
            if reference in layouts:
                expect(layout == layouts[reference], path + ".layout_name",
                       f"第 {reference} 页的 slideLayout 应写「{layouts[reference]}」")
        box = record.get("safe_box_in")
        valid_box = isinstance(box, list) and len(box) == 4 and all(number(value) for value in box)
        if not extra or "safe_box_in" in record:
            expect(valid_box, path + ".safe_box_in", "应为 [x, y, 宽, 高] 英寸")
        if valid_box and number(width) and number(height):
            x, y, w, h = box
            expect(x >= 0 and y >= 0 and w > 0 and h > 0 and x + w <= width + 0.003 and y + h <= height + 0.003,
                   path + ".safe_box_in", "安全框应位于页面内")
        if (pulled and not optional) or extra or "fidelity" in record:
            expect(fidelity in ("照用", "近似", "降级"), path + ".fidelity", "应为照用、近似或降级")

    for role in PAGE_ROLES:
        page_record(pages.get(role), "pages." + role, closing=role == "closing")
    for role in OPTIONAL_PAGE_ROLES:
        if role in pages:
            page_record(pages[role], "pages." + role, optional=True)
    for stray in sorted(pages.keys() - {*PAGE_ROLES, *OPTIONAL_PAGE_ROLES, "extra"}):
        add("pages." + stray, "额外版式请移入 pages.extra；致谢页不收录")
    extras = pages.get("extra", [])
    if not isinstance(extras, list):
        add("pages.extra", "应为额外版式列表")
        extras = []
    seen = {*PAGE_ROLES, *OPTIONAL_PAGE_ROLES, "extra", "thanks", "thank_you"}
    for index, record in enumerate(extras):
        path = f"pages.extra.{index}"
        page_record(record, path, extra=True)
        if isinstance(record, dict):
            key = record.get("key")
            if not text(key) or not re.fullmatch(r"[a-z][a-z0-9_]*", key) or key in seen:
                add(path + ".key", "应为唯一的小写英文键，可加数字、下划线；不能占用已存在的键或致谢页")
            else:
                seen.add(key)

    decor = style.get("decor", [])
    if isinstance(decor, dict):
        decor = [{"file": file, **entry} if isinstance(entry, dict) else entry for file, entry in decor.items()]
    if isinstance(decor, list):
        for index, entry in enumerate(decor):
            path = f"decor.{index}"
            if not isinstance(entry, dict):
                add(path, "应为素材登记对象")
                continue
            file = entry.get("file", entry.get("path"))
            expect(text(file) and local_file(folder, file), path + ".file", f"风格包内找不到登记的素材 {file!r}")
            expect(text(entry.get("use", entry.get("purpose", entry.get("role")))), path + ".use", "缺少素材用途")
            expect("pages" in entry, path + ".pages", "缺少素材出现页")
            expect(text(entry.get("source", entry.get("origin"))), path + ".source", "缺少素材来源")
            expect(text(entry.get("license")), path + ".license", "缺少素材许可")
    else:
        add("decor", "素材登记应为列表或以相对文件名为键的对象")

    for key, value in provenance.items():
        expect(value in ("designed", "theme", "default") or valid_source(value, "measured") or valid_source(value, "judged"),
               "provenance." + key, "无效的来源标记")
    for field in (*PROVENANCE_FIELDS, *(("decor",) if decor else ()), *(("color_adjusted",) if style.get("color_adjusted") else ())):
        expect(any(key == field or key.startswith(field + ".") for key in provenance),
               "provenance." + field, "缺少字段来源")
    return {"schema": "ppt-lapian/style-validation/0.2", "ok": not problems,
            "errors": problems, "warnings": warnings, "contrast": contrasts, "stage_floor": stage}


def main(args):
    result = validate(args.input, stage=args.stage,
                      structure=read_structure(args.structure) if args.structure else None)
    if args.out:
        if args.out.resolve().is_relative_to(args.input.resolve()):
            raise InputError("--out 应位于原风格包之外")
        with stage_outputs(args.out, ("validation.json",)) as folder:
            write_json(folder / "validation.json", result)
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    parser = arg_parser("核对风格包字段、颜色、字号、对比度和装饰文件。", "含 style.json 的风格包目录", out_required=False)
    parser.add_argument("--stage", action="store_true", help="采用上台讲解版的正文下限 18 pt。")
    parser.add_argument("--structure", type=Path, help="原稿结构文件，用于核对示范页、借用页的真实版式名。")
    sys.exit(run_cli(parser, main))
