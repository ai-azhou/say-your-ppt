#!/usr/bin/env python3
"""Screenshot samples in a headless browser and compare them with the source slides."""

from contextlib import ExitStack
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np
from lxml import html
from PIL import Image, ImageDraw

from _common import InputError, json_file
from _lapian import (Parser, atomic_json, chosen_pages, contained_file, image_pages, nonnegative_int,
                     output_lock, page_number, page_tag, positive_int, run)
from _lapian_images import CANVAS, load_rgb, normalize
from _style_html import check_resources, parse_document


BROWSER_ENV = "HTML2PPTX_BROWSER"
CSP = ("default-src 'none'; style-src 'unsafe-inline' file:; img-src file: data:; "
       "font-src file: data:; base-uri file:; form-action 'none'")


def browser_executable(value):
    path = Path(value).expanduser()
    if path.is_file() and os.access(path, os.X_OK):
        return path.resolve()
    if path.parent == Path(".") and (found := shutil.which(os.fspath(value))):
        return Path(found).resolve()


def find_browser(explicit):
    for value, origin in ((explicit, "--browser"), (os.environ.get(BROWSER_ENV), BROWSER_ENV)):
        if value:
            if path := browser_executable(value):
                return path
            raise InputError(f"{origin} 指定的浏览器不可执行，请检查路径 {value}")

    system = platform.system()
    arm = platform.machine().lower() in ("arm64", "aarch64")
    names = ("google-chrome", "google-chrome-stable", "microsoft-edge", "microsoft-edge-stable",
             "chromium", "chromium-browser")
    candidates = []
    if system == "Darwin":
        for location in (Path("/Applications"), Path.home() / "Applications"):
            for bundle in ("Google Chrome", "Microsoft Edge", "Chromium", "Google Chrome for Testing"):
                candidates.append(location / f"{bundle}.app" / "Contents" / "MacOS" / bundle)
    elif system == "Windows":
        names = ("chrome.exe", "msedge.exe", "chromium.exe")
        for variable in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
            if root := os.environ.get(variable):
                candidates.extend(Path(root) / relative for relative in (
                    "Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe",
                    "Chromium/Application/chrome.exe"))
    elif system == "Linux":
        candidates.extend(Path("/usr/bin") / name for name in names)
        candidates.extend(("/opt/google/chrome/chrome", "/opt/microsoft/msedge/msedge", "/snap/bin/chromium"))
    if system != "Windows":
        names += ("chrome", "msedge")
    candidates.extend(found for name in names if (found := shutil.which(name)))
    for candidate in candidates:
        if path := browser_executable(candidate):
            return path

    cache = Path.home() / ".cache" / "html2pptx" / "chrome-headless-shell"
    suffix = {"Darwin": "mac-arm64" if arm else "mac-x64", "Windows": "win64",
              "Linux": "linux-arm64" if arm else "linux64"}.get(system)
    if suffix and cache.is_dir():
        binary = "chrome-headless-shell.exe" if system == "Windows" else "chrome-headless-shell"
        versions = sorted((path for path in cache.iterdir() if path.is_dir() and
                           re.fullmatch(r"[0-9]+(?:\.[0-9]+){3}", path.name)),
                          key=lambda path: tuple(map(int, path.name.split("."))), reverse=True)
        for version in versions:
            for candidate in (version / f"chrome-headless-shell-{suffix}" / binary, version / binary):
                if path := browser_executable(candidate):
                    return path
    raise InputError(f"未找到可用浏览器，请用 --browser 或 {BROWSER_ENV} 指定可执行文件")


def sample_pages(pack, pages):
    selected = set(chosen_pages(pages))
    style_path = pack / "style.json"
    style = json_file(style_path) if style_path.is_file() else {}
    samples = style.get("samples")
    if samples is None:
        samples = [{"file": f"samples/{file.name}"} for file in sorted((pack / "samples").glob("p*.html"))]
    if not isinstance(samples, list):
        raise InputError("style.json 的 samples 应为列表")
    found = {}
    for sample in samples:
        file = sample.get("file") if isinstance(sample, dict) else None
        number = page_number(Path(file).stem) if isinstance(file, str) else None
        if selected and number not in selected:
            continue
        path = contained_file(pack, file)
        if path is None or not path.is_relative_to((pack / "samples").resolve()) or path.suffix.lower() != ".html":
            raise InputError(f"样张文件无效或不在 samples/ 中：{file!r}")
        pages = sample.get("from_pages")
        primary = pages[0] if isinstance(pages, list) and pages else sample.get("from_page")
        if number is None:
            raise InputError(f"不能从样张文件名取页码：{file}")
        if number in found:
            raise InputError(f"样张页码重复：{page_tag(number)}")
        original = primary if type(primary) is int and primary > 0 else number
        found[number] = path, original
    if not found and not selected:
        raise InputError("没有找到样张")
    return found


def stage_html(pack, page, source, directory):
    def reject(_, path, message, *, line=None, selector="", attribute="", value=None):
        location = f"{page_tag(page)} {path.relative_to(pack).as_posix()}"
        if line is not None:
            location += f":{line}"
        reference = repr(value) if value is not None else ""
        raise InputError(" ".join(part for part in (location, selector, attribute, message, reference) if part))

    document = parse_document(source, reject)
    check_resources(pack, source, (node for node in document.iter() if isinstance(node.tag, str)), reject)
    head = document.find("head")
    if head is None:
        head = html.Element("head")
        document.insert(0, head)
    head.insert(0, html.Element("base", href=source.parent.as_uri() + "/"))
    head.insert(0, html.Element("meta", {"http-equiv": "Content-Security-Policy", "content": CSP}))
    head.insert(0, html.Element("meta", charset="utf-8"))
    target = directory / f"{page_tag(page)}.html"
    target.write_bytes(html.tostring(document, encoding="utf-8", doctype="<!doctype html>", method="html"))
    return target


def screenshot(browser, page, path, staged, timeout, log, stderr_path, profile):
    shot = Path(profile) / "screenshot.png"
    argv = [str(browser), "--headless=new", "--disable-gpu", "--use-mock-keychain",
            "--password-store=basic", f"--user-data-dir={profile}", "--no-first-run",
            "--hide-scrollbars", "--window-size=1920,1080", "--force-device-scale-factor=1",
            "--virtual-time-budget=3000", "--disable-background-networking", "--allow-file-access-from-files",
            f"--screenshot={shot}", staged.as_uri()]
    record = {"page": page, "sample": str(path), "profile": profile, "stderr": str(stderr_path)}

    def log_event(event, **fields):
        log.write(json.dumps({**record, "event": event, **fields}, ensure_ascii=False) + "\n")
        log.flush()

    with stderr_path.open("ab") as stderr:
        stdout = subprocess.DEVNULL
        try:
            process = subprocess.Popen(argv, stdout=stdout, stderr=stderr)
        except OSError as exc:
            log_event("start_error", message=str(exc))
            raise
        record["pid"] = process.pid
        log_event("start")
        try:
            returned = process.wait(timeout=timeout)
        except (subprocess.TimeoutExpired, KeyboardInterrupt) as exc:
            process.kill()
            process.wait()
            event = "timeout" if isinstance(exc, subprocess.TimeoutExpired) else "interrupt"
            log_event(event, returncode=process.returncode)
            if event == "interrupt":
                raise
            raise InputError(f"截图超过 {timeout} 秒，已停止 PID {process.pid}") from exc
        log_event("exit", returncode=returned)
    if returned or not shot.is_file():
        raise InputError(f"截图失败（退出码 {returned}），见 {stderr_path}")
    capture = load_rgb(shot)
    if capture.size != CANVAS:
        raise InputError(f"截图尺寸 {capture.size}，预期 {CANVAS}")
    return capture, {key: record[key] for key in ("profile", "pid", "stderr")}


def four_panel(page, original, rendered, threshold):
    delta = np.abs(np.asarray(original, dtype=np.int16) - np.asarray(rendered, dtype=np.int16))
    difference = delta.mean(axis=2)
    starker = int(np.count_nonzero(difference > threshold))
    metrics = {"mean_abs_rgb": round(float(difference.mean()), 6),
               "large_difference_fraction": round(starker / difference.size, 8),
               "large_difference_pixels": starker}
    diff_image = Image.fromarray(np.uint8(255 - np.clip(difference * 3, 0, 255))).convert("RGB")
    width, height, gap, label = 960, 540, 10, 24
    sheet = Image.new("RGB", (2 * width + 3 * gap, 2 * (height + label) + 3 * gap), "#E9EBEF")
    draw = ImageDraw.Draw(sheet)
    panels = {}
    for index, (kind, caption, image) in enumerate((
        ("original", f"{page_tag(page)}  Original", original),
        ("sample", "Sample", rendered),
        ("overlay", "Overlay (50 / 50)", Image.blend(original, rendered, 0.5)),
        ("difference", f'Difference  |  Mean {metrics["mean_abs_rgb"]:.2f}/255'
                       f'  |  > {threshold}/255: {metrics["large_difference_fraction"]:.2%}', diff_image),
    )):
        x = gap + index % 2 * (width + gap)
        y = gap + index // 2 * (height + label + gap)
        draw.text((x, y + 4), caption, fill="#333333")
        sheet.paste(image.resize((width, height), Image.Resampling.LANCZOS), (x, y + label))
        panels[kind] = (x, y + label, width, height)
    return sheet, panels, metrics


def compare(args):
    if args.threshold > 255:
        raise InputError("--threshold 应在 0 到 255 之间")
    folder = args.pack.resolve()
    output = (args.out or folder / "compare").resolve()
    samples = sample_pages(folder, args.pages)
    pages = chosen_pages(args.pages, samples)
    originals = image_pages(args.originals, selected={samples[page][1] for page in pages} if args.pages else None)
    records, errors, temporary = [], [], []
    with ExitStack() as work:
        directory = Path(work.enter_context(tempfile.TemporaryDirectory(prefix="lapian-samples-")))
        staged = {page: stage_html(folder, page, samples[page][0], directory) for page in pages}
        browser = find_browser(args.browser)
        work.enter_context(output_lock(output, "shoot"))
        if args.originals.resolve() in (output, output / "shots"):
            raise InputError("截图和对比图的目录应与原图目录分开")
        shots = output / "shots"
        shots.mkdir(exist_ok=True)
        log_path = output / "browser-processes.jsonl"
        with log_path.open("a", encoding="utf-8") as log:
            for page in pages:
                html, source_page = samples[page]
                if source_page not in originals:
                    errors.append({"page": page, "message": f"找不到原图 {page_tag(source_page)}"})
                    continue
                try:
                    tag = page_tag(page)
                    original, _ = normalize(load_rgb(originals[source_page]))
                    with tempfile.TemporaryDirectory(prefix="lapian-browser-", delete=not args.keep_temp) as profile:
                        if args.keep_temp:
                            temporary.append(profile)
                            print(f"保留浏览器配置目录 {profile}", file=sys.stderr)
                        rendered, process = screenshot(browser, page, html, staged[page], args.timeout, log,
                                                       output / f"{tag}.browser.log", profile)
                    panel, bounds, metrics = four_panel(page, original, rendered, args.threshold)
                    shot_path = shots / f"{tag}.png"
                    comparison_path = output / f"{tag}.png"
                    if originals[source_page].resolve() in (shot_path.resolve(), comparison_path.resolve()):
                        raise InputError("截图或对比图会覆盖原图")
                    rendered.save(shot_path)
                    panel.save(comparison_path)
                    records.append({"page": page, "source_page": source_page, "sample": str(html),
                                    "original": str(originals[source_page]), "shot": str(shot_path),
                                    "comparison": str(comparison_path), "panels": bounds,
                                    "process": process, **metrics})
                except (OSError, ValueError, RuntimeError) as exc:
                    errors.append({"page": page, "message": str(exc)})
        summary = {"canvas": CANVAS, "browser": str(browser), "threshold": args.threshold,
                   "metric": "每个像素的三个通道取绝对差后平均；大差像素严格大于阈值",
                   "manifest": str(output / "numbers.json"), "process_log": str(log_path),
                   "pages": records, "errors": errors}
        if args.keep_temp:
            summary["temporary"] = temporary
        atomic_json(output / "numbers.json", summary)
    return summary


if __name__ == "__main__":
    parser = Parser(description=__doc__)
    parser.add_argument("pack", type=Path, help="风格包目录")
    parser.add_argument("originals", type=Path, help="逐页原图目录")
    parser.add_argument("pages", nargs="*", help="样张页码，例如 p04 p07 p14，默认全部")
    parser.add_argument("--out", type=Path, help="输出目录，默认 <风格包>/compare")
    parser.add_argument("--browser", help="支持的本机浏览器可执行路径，默认自动查找")
    parser.add_argument("--timeout", type=positive_int, default=45, help="每页截图超时秒数（默认 45）")
    parser.add_argument("--keep-temp", action="store_true", help="保留本次创建的浏览器配置目录，并打印路径")
    parser.add_argument("--threshold", type=nonnegative_int, default=40, help="大差像素判定阈值 0–255（默认 40）")
    sys.exit(run(parser, compare, intermixed=True))
