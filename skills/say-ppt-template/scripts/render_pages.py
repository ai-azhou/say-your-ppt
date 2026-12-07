"""Render local PDF pages with PDFium and correlate OOXML shape frames."""

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory, mkdtemp
import unicodedata
from xml.etree import ElementTree

from PIL import Image, ImageDraw
import pypdfium2 as pdfium
import pypdfium2.raw as pdf_api

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import (InputError, input_file, is_east_asian, painted_shapes, read_structure,
                     shape_texts, stage_outputs, text_runs, write_json)
from _lapian import Parser, run
from _lapian_images import CANVAS, normalize
from _ooxml import Package
from read_pptx import inspect


CONVERTER_DIR = "LibreOffice"
CONVERTER_APP = f"{CONVERTER_DIR}.app"
NO_CONVERTER = ("请在能打开原模板的演示文稿软件里将模板另存为或导出为 PDF，再用该 PDF 重跑。"
                "如果不方便导出，可以先只用 read_pptx.py 读取结构，并在报告中写明没有逐页图、没做并排比。")


def soffice_path(preferred):
    if preferred:
        preferred = preferred.expanduser()
        if not preferred.is_file() or not os.access(preferred, os.X_OK):
            raise InputError(f"--soffice 指定的后台转换程序不可执行 {preferred}。{NO_CONVERTER}")
        return str(preferred.resolve())
    names = ("soffice", "libreoffice")
    if sys.platform == "win32":
        names = ("soffice.com", *names)
    for name in names:
        if portable := shutil.which(name):
            return portable

    directories, binaries = [], ("soffice",)
    if sys.platform == "darwin":
        directories = [location / CONVERTER_APP / "Contents" / "MacOS"
                       for location in (Path("/Applications"), Path.home() / "Applications")]
    elif sys.platform == "win32":
        directories = [Path(root) / CONVERTER_DIR / "program"
                       for variable in ("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)")
                       if (root := os.environ.get(variable))]
        if root := os.environ.get("LOCALAPPDATA"):
            directories.append(Path(root) / "Programs" / CONVERTER_DIR / "program")
        binaries = ("soffice.com", "soffice.exe")
    for directory in directories:
        for binary in binaries:
            path = directory / binary
            if path.is_file() and os.access(path, os.X_OK):
                return str(path.resolve())
    raise InputError(f"本机找不到后台转换程序。{NO_CONVERTER}")


def fontconfig_path(work, fontconfig, fonts_dir):
    if not fonts_dir:
        return input_file(fontconfig, {".conf"}).resolve() if fontconfig else None
    if not fonts_dir.is_dir():
        raise InputError(f"找不到字体目录 {fonts_dir}")
    original = fontconfig or os.environ.get("FONTCONFIG_FILE")
    config = (ElementTree.parse(input_file(Path(original), {".conf"})).getroot() if original
              else ElementTree.Element("fontconfig"))
    for node in list(config):
        if node.tag in ("dir", "include", "cachedir", "reset-dirs"):
            config.remove(node)
    ElementTree.SubElement(config, "reset-dirs")
    ElementTree.SubElement(config, "dir").text = str(fonts_dir.resolve())
    ElementTree.SubElement(config, "cachedir").text = str((work / "fontcache").resolve())
    path = work / "fontconfig.conf"
    ElementTree.ElementTree(config).write(path, encoding="utf-8", xml_declaration=True)
    return path.resolve()


def export_pdf(path, work, process_log, executable, fontconfig, fonts_dir=None):
    command = [executable, "--headless", "--norestore", "--nofirststartwizard"]
    sandbox = Path("/usr/bin/sandbox-exec")
    with Package(path) as package:
        if any("vbaproject" in name.lower() or "/activex/" in name.lower() for name in package.names):
            raise InputError("PPT 包含宏或活动组件，请提供已导出的 PDF")
        if not (sys.platform == "darwin" and sandbox.is_file()):
            for metadata in package.names:
                if "/_rels/" not in metadata or not metadata.endswith(".rels"):
                    continue
                if any(rel.get("TargetMode") == "External" and not rel.get("Type", "").endswith("/hyperlink")
                       for rel in package.xml(metadata)):
                    raise InputError("发现外部媒体或数据连接，请提供已离线导出的 PDF")
    if sys.platform == "darwin" and sandbox.is_file():
        policy = "(version 1) (allow default) (deny network-outbound (remote ip))"
        if fonts_dir:
            app_contents = {Path("/Applications") / CONVERTER_APP / "Contents",
                            *(parent for parent in Path(executable).resolve().parents if parent.name == "Contents")}
            bundled = [parent / name for parent in sorted(app_contents)
                       for name in ("Resources/fonts", "Resources/resource/common/fonts")]
            blocked = [*bundled,
                       Path("/System/Library/Fonts"), Path("/Library/Fonts"), Path.home() / "Library/Fonts"]
            permitted = fonts_dir.resolve()
            for folder in dict.fromkeys(blocked):
                if not permitted.is_relative_to(folder):
                    policy += f" (deny file-read-data (subpath {json.dumps(str(folder), ensure_ascii=False)}))"
        command[:0] = [str(sandbox), "-p", policy]
    profile = (work / "profile").resolve()
    user = profile / "user"
    user.mkdir(parents=True)
    (user / "registrymodifications.xcu").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<oor:items xmlns:oor="http://openoffice.org/2001/registry">'
        '<item oor:path="/org.openoffice.Office.Common/Security/Scripting">'
        '<prop oor:name="MacroSecurityLevel" oor:op="fuse"><value>3</value></prop>'
        '</item></oor:items>', encoding="utf-8",
    )
    environment = {**os.environ, "TMPDIR": str(work.resolve()), "XDG_CACHE_HOME": str(profile / "cache")}
    local_config = fontconfig_path(work, fontconfig, fonts_dir)
    if local_config:
        environment["FONTCONFIG_FILE"] = str(local_config)
    if fonts_dir and sys.platform == "darwin":
        environment["SAL_USE_VCLPLUGIN"] = "svp"
    command.extend([f"-env:UserInstallation={profile.as_uri()}", "--convert-to",
                    'pdf:impress_pdf_Export:{"ExportHiddenSlides":{"type":"boolean","value":"true"}}',
                    "--outdir", str(work.resolve()), str(path.resolve())])
    generated = work / path.with_suffix(".pdf").name
    with process_log.open("a", encoding="utf-8") as log:
        with subprocess.Popen(command, env=environment, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace") as process:
            record = {"pid": process.pid, "profile": str(profile), "pdf": str(generated), "temp_dir": str(work)}

            def log_event(event):
                log.write(json.dumps({**record, "event": event, "returncode": process.returncode}, ensure_ascii=False) + "\n")
                log.flush()

            log_event("start")
            try:
                _, stderr = process.communicate(timeout=180)
            except (subprocess.TimeoutExpired, KeyboardInterrupt) as exc:
                process.kill()
                process.communicate()
                log_event("timeout" if isinstance(exc, subprocess.TimeoutExpired) else "interrupt")
                if isinstance(exc, KeyboardInterrupt):
                    raise
                raise InputError(f"后台导出超时，已停止 PID {process.pid}，记录在 {process_log}") from exc
            log_event("exit")
    if process.returncode or not generated.is_file():
        detail = next((line.strip() for line in stderr.splitlines() if line.strip()), "")
        raise InputError(f"后台转换程序无法导出 {path.name}" + (f"（{detail}）" if detail else ""))
    return generated, record


def overlay(image, slide, slide_width, slide_height, region):
    layer = Image.new("RGBA", image.size)
    draw = ImageDraw.Draw(layer)
    width, height = image.size
    offset_x, offset_y, region_width, region_height = region
    sx, sy = region_width / slide_width, region_height / slide_height
    colors = {"group": "#A78BFA", "picture": "#0EA5E9", "chart": "#FB923C", "table": "#FB923C",
              "text": "#16A34A", "placeholder": "#16A34A", "smartart": "#FDE047"}
    labels = []
    occupied = []
    for shape in slide["shapes"]:
        corners = shape["corners_in"]
        if not corners or shape["hidden"]:
            continue
        points = [(offset_x + round(x * sx), offset_y + round(y * sy)) for x, y in corners]
        xs, ys = zip(*points)
        if max(xs) < 0 or min(xs) >= width or max(ys) < 0 or min(ys) >= height:
            continue
        color = colors.get(shape["kind"], "#F43F5E")
        if shape["kind"] == "line":
            route = [points[0], points[2]]
        else:
            route = [*points, points[0]]
        draw.line(route, fill=(15, 23, 42, 200), width=3, joint="curve")
        draw.line(route, fill=color, width=2, joint="curve")
        bounds = (min(xs), min(ys), max(xs), max(ys))
        labels.append((bounds, str(shape["overlay_id"]), color))
        if any(block["text"].strip() for block in shape_texts(shape)) or shape["kind"] in ("chart", "smartart"):
            occupied.append(bounds)
    for (left, top, right, bottom), label, color in labels:
        w = round(draw.textlength(label)) + 7
        h = 14
        safe_x = max(0, min(left, width - w - 1))
        safe_y = max(0, min(top, height - h - 1))
        spots = [(safe_x, top - h - 2), (right + 2, safe_y),
                 (left - w - 2, safe_y), (safe_x, bottom + 2),
                 (max(0, min(right - w, width - w - 1)), top - h - 2)]
        for x, y in spots:
            if not (0 <= x < width - w and 0 <= y < height - h):
                continue
            if any(x <= r and x + w >= l and y <= b and y + h >= t for l, t, r, b in occupied):
                continue
            occupied.append((x, y, x + w, y + h))
            draw.rectangle((x, y, x + w, y + h - 1), fill="#111827", outline=color)
            draw.text((x + 3, y), label, fill="#FFFFFF")
            break
    return Image.alpha_composite(image.convert("RGBA"), layer).convert("RGB")


def contact_sheet(items, target):
    cols = min(4 if len(items) > 6 else 3, len(items))
    cell_w, cell_h = 318, 235
    rows = (len(items) + cols - 1) // cols
    contact = Image.new("RGB", (cols * cell_w, rows * cell_h), "#E3E8EF")
    draw = ImageDraw.Draw(contact)
    for i, (page, path) in enumerate(items):
        with Image.open(path) as image:
            image.thumbnail((cell_w - 16, cell_h - 32), Image.Resampling.LANCZOS)
            x = i % cols * cell_w + (cell_w - image.width) // 2
            y = i // cols * cell_h + 22 + (cell_h - 32 - image.height) // 2
            contact.paste(image, (x, y))
        draw.text((i % cols * cell_w + 8, i // cols * cell_h + 5), f"{page:02d}", fill="#1E293B")
    contact.save(target)


SUBSET = re.compile(r"^[A-Z]{6}\+")
FACE_SUFFIX = re.compile(r"(?:[- ,]*(?:semibold|demibold|regular|bold|italic|oblique|medium|book|light|heavy|mt|psmt))+$", re.I)
FONT_ALIASES = {
    "微软雅黑": "microsoftyahei", "微软雅黑ui": "microsoftyaheiui",
    "宋体": "simsun", "新宋体": "nsimsun", "黑体": "simhei", "等线": "dengxian",
    "楷体": "kaiti", "苹方简": "pingfangsc", "华文楷体": "stkaiti",
    "思源黑体cn": "sourcehansanscn", "思源宋体cn": "sourcehanserifcn",
    "思源黑体sc": "sourcehansanssc", "思源宋体sc": "sourcehanserifsc",
}


def family_key(name):
    normalized = FACE_SUFFIX.sub("", unicodedata.normalize("NFKC", SUBSET.sub("", name)))
    key = "".join(char for char in normalized.casefold() if char.isalnum())
    return FONT_ALIASES.get(key, key)


def page_fonts(page, structure, slide, number):
    declared = set()
    if slide is not None:
        for _, shape in painted_shapes(structure, slide):
            for block in shape_texts(shape):
                for run in text_runs(block):
                    scripts = {is_east_asian(char) for char in run["text"] if char.isalnum()}
                    for script, slot in ((False, "latin"), (True, "ea")):
                        if script in scripts and run[slot]:
                            declared.add(run[slot])
    fonts = set()
    for obj in page.get_objects(filter=[pdf_api.FPDF_PAGEOBJ_TEXT]):
        try:
            font = obj.get_font()
            family = font.get_family_name()
            base = SUBSET.sub("", font.get_base_name())
            try:
                embedded = font.is_embedded
            except pdfium.PdfiumError:
                embedded = None
        except pdfium.PdfiumError:
            continue
        fonts.add((family, base, embedded))
    matches, missing = [], []
    for name in sorted(declared):
        key = family_key(name)
        related = sorted({base for family, base, _ in fonts if key and key in (family_key(family), family_key(base))})
        if related:
            matches.append({"pptx": name, "pdf": related})
        else:
            missing.append(name)
    matched_bases = {base for match in matches for base in match["pdf"]}
    other = sorted({base for _, base, _ in fonts} - matched_bases)
    records = [{"family": family, "base_name": base, "embedded": embedded}
               for family, base, embedded in sorted(fonts, key=lambda item: (item[0], item[1], str(item[2])))]
    if not fonts or not declared:
        status = "no_fonts" if not fonts and not declared else "insufficient_evidence"
    else:
        status = "review" if missing or other or any(info[2] is not True for info in fonts) else "match"
    return {"page": number, "status": status, "pptx_declared": sorted(declared),
            "pdf_fonts": records, "matched": matches, "pptx_only": missing, "pdf_only": other}


def pngs(pdf, structure, work, width_px, *, source="provided_pdf"):
    page_dir, overlay_dir = work / "pages", work / "overlay"
    page_dir.mkdir()
    if structure:
        overlay_dir.mkdir()
        slide_width, slide_height = (structure["size_in"][key] for key in ("width", "height"))
    try:
        document = pdfium.PdfDocument(pdf)
    except pdfium.PdfiumError as exc:
        raise InputError(f"无法打开 PDF {pdf.name}（{exc}）") from exc
    items, fonts, records = [], [], []
    try:
        slides = structure["slides"] if structure else [None] * len(document)
        if structure and len(document) != len(slides):
            visible = [slide for slide in slides if not slide["hidden"]]
            if len(document) != len(visible):
                raise InputError(f"PDF 有 {len(document)} 页，PPT 有 {len(slides)} 页（显示 {len(visible)} 页），无法对齐叠框")
            slides = visible
        if not slides:
            raise InputError("PDF 没有页面")
        for i, slide in enumerate(slides):
            page = document[i]
            number = slide["index"] if slide is not None else i + 1
            try:
                width, height = page.get_size()
                if slide is not None and abs(width / height / (slide_width / slide_height) - 1) > 0.03:
                    raise InputError(f"PDF 第 {i + 1} 页的比例与 PPT 不符，无法对齐叠框")
                fonts.append(page_fonts(page, structure, slide, number))
                bitmap = page.render(scale=width_px / width)
                try:
                    raw = bitmap.to_pil().convert("RGB")
                finally:
                    bitmap.close()
            finally:
                page.close()
            if abs(height * CANVAS[0] / width - CANVAS[1]) <= 1:
                image = raw.resize(CANVAS, Image.Resampling.LANCZOS) if raw.size != CANVAS else raw
                region = (0, 0, *CANVAS)
            else:
                image, region = normalize(raw)
            filename = f"{number:02d}.png"
            original = page_dir / filename
            image.save(original)
            if slide is not None:
                overlay(image, slide, slide_width, slide_height, region).save(overlay_dir / filename)
            items.append((number, original))
            records.append({"page": number, "pdf_size_pt": (width, height), "raw_size_px": raw.size,
                            "image_region": region, "image": f"pages/{filename}"})
    finally:
        document.close()
    contact_sheet(items, work / "contact.png")
    write_json(work / "pdf_fonts.json", {
        "source": source, "pptx": structure["file"] if structure else None, "pdf": pdf.name, "pages": fonts,
        "embedded_fonts": sorted({font["base_name"] for record in fonts for font in record["pdf_fonts"]
                                  if font["embedded"]}),
        "review_pages": [record["page"] for record in fonts if record["status"] in ("review", "insufficient_evidence")],
        "note": ("逐页核对原稿用字声明和 PDF 字体族名。名单不同可能是换了字体，也可能有字转成轮廓。"
                 if structure else "逐页记录 PDF 文字对象中的字体族名。"),
    })
    return records


def main(args):
    path = input_file(args.input, {".pdf", ".pptx", ".potx"})
    provided_pdf = path.suffix.lower() == ".pdf"
    executable = None if provided_pdf else soffice_path(args.soffice)
    suggested = args.out / "structure.json"
    structure = read_structure(args.structure or suggested) if args.structure or suggested.is_file() else None
    if not 320 <= args.width <= 4096:
        raise InputError("--width 应为 320 至 4096 像素")
    if not provided_pdf:
        if structure:
            with path.open("rb") as stream:
                if structure["sha256"] != hashlib.file_digest(stream, "sha256").hexdigest():
                    raise InputError("结构文件和输入 PPT 的哈希不同")
        else:
            structure = inspect(path)
    names = ["pages", "contact.png", "pdf_fonts.json", "render.json"]
    if structure:
        names.append("overlay")
    result = {"input": str(path), "out": str(args.out), "canvas": CANVAS, "raster_width_px": args.width,
              "source": "provided_pdf" if provided_pdf else "local_export",
              "manifest": str(args.out / "render.json")}
    with stage_outputs(args.out, names) as work:
        if provided_pdf:
            result["pages"] = pngs(path, structure, work, args.width)
        else:
            process_log = args.out / "render-processes.jsonl"
            def convert_and_render(temporary):
                pdf, process = export_pdf(path, Path(temporary), process_log, executable, args.fontconfig, args.fonts_dir)
                return pngs(pdf, structure, work, args.width, source="local_export"), process

            if args.keep_temp:
                temporary = mkdtemp(prefix="lapian-lo-")
                try:
                    result["pages"], result["temporary"] = convert_and_render(temporary)
                except (OSError, ValueError, RuntimeError) as exc:
                    raise InputError(f"{exc}。中间目录已保留在 {temporary}") from exc
            else:
                with TemporaryDirectory(prefix="lapian-lo-") as temporary:
                    result["pages"], _ = convert_and_render(temporary)
            result["process_log"] = str(process_log)
        write_json(work / "render.json", result)
    return result


if __name__ == "__main__":
    parser = Parser(description="把 PDF 或 PPTX/POTX 出为 1920×1080 逐页图。提供 PPT 结构时另出叠框。")
    parser.add_argument("input", type=Path, help="PDF 或 PPTX/POTX 原件")
    parser.add_argument("--out", type=Path, required=True, help="写入逐页图、联系表和 JSON 的目录")
    parser.add_argument("--structure", type=Path, help="同一文稿的 structure.json，默认为 --out 下的文件。")
    parser.add_argument("--width", type=int, default=1920, help="归一化之前的光栅宽度（默认 1920），逐页图固定为 1920×1080。")
    parser.add_argument("--soffice", type=Path, help="可选的本机后台转换程序可执行文件路径。")
    parser.add_argument("--fontconfig", type=Path, help="后台转 PDF 时可选的本地字体配置。")
    parser.add_argument("--fonts-dir", type=Path, help="只在这个目录查字体，沿用字体配置中的替代规则。")
    parser.add_argument("--keep-temp", action="store_true", help="保留后台导出的配置和中间 PDF，路径写入结果。")
    sys.exit(run(parser, main))
