#!/usr/bin/env python3
"""数字体检命令行入口。"""

import argparse
from hashlib import file_digest
from itertools import count
import json
import os
from pathlib import Path
import re
import shutil
from stat import S_ISDIR, S_ISLNK, S_ISREG
import sys
from tempfile import TemporaryDirectory
from urllib.parse import quote
from zipfile import BadZipFile

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _deck import read_deck
from _exclusions import Exclusions, FINGERPRINTS_FIELD, FragmentFingerprints
from _match import check_deck
from _reports import OUTPUTS, SCHEMA, headline, write_reports
from _sources import load_materials, material_paths


BACKUP_DIGEST_LENGTH = 16
BACKUP_NAME = re.compile(rf".+\.[0-9a-f]{{{BACKUP_DIGEST_LENGTH}}}\.pptx", re.DOTALL)


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def recorded_backup(directory):
    report = directory / "体检.json"
    try:
        if not S_ISREG(report.lstat().st_mode):
            return "", ""
        previous = json.loads(report.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return "", ""
    if isinstance(previous, dict) and previous.get("schema") == SCHEMA:
        path, fingerprint = previous.get("backup"), previous.get("sha256")
        if isinstance(path, str) and isinstance(fingerprint, str) and re.fullmatch(r"[0-9a-f]{64}", fingerprint):
            return path, fingerprint
    return "", ""


def remove_old_backups(directory):
    backup_dir = directory / "备份"
    try:
        mode = backup_dir.lstat().st_mode
    except FileNotFoundError:
        return 0, 0
    if S_ISLNK(mode):
        raise ValueError("备份目录需要是报告目录下的普通目录。")
    if not S_ISDIR(mode):
        return 0, 0
    recorded_path, recorded_digest = recorded_backup(directory)
    removed = skipped = 0
    for path in backup_dir.iterdir():
        if not BACKUP_NAME.fullmatch(path.name):
            continue
        try:
            state = path.lstat()
        except FileNotFoundError:
            continue
        if not S_ISREG(state.st_mode):
            continue
        confirmed = False
        if path.relative_to(directory).as_posix() == recorded_path:
            try:
                if digest(path) == recorded_digest:
                    current = path.lstat()
                    confirmed = os.path.samestat(state, current) and state.st_ctime_ns == current.st_ctime_ns
            except OSError:
                pass
        if not confirmed:
            skipped += 1
            continue
        try:
            path.unlink()
            removed += 1
        except FileNotFoundError:
            continue
    return removed, skipped


def publish_backup(source, directory, copy, fingerprint):
    backup_dir = directory / "备份"
    backup_dir.mkdir(parents=True, exist_ok=True)
    for index in count(1):
        stem = source.stem if index == 1 else f"{source.stem}-{index}"
        target = backup_dir / f"{stem}.{fingerprint[:BACKUP_DIGEST_LENGTH]}.pptx"
        try:
            os.link(copy, target)
        except FileExistsError:
            continue
        return target.relative_to(directory).as_posix()


def backup_contains_exclusions(copy, source, deck, include_notes, redactor):
    if not redactor:
        return False
    if redactor.spans(source.name):
        return True
    if not include_notes:
        deck = read_deck(copy, include_notes=True)
    for slide in deck.slides:
        if redactor.spans(slide.title) or any(
            redactor.spans(text) for block in slide.blocks
            for text in (block.text, block.context, block.location, block.raw)
        ):
            return True
    return False


def audit(input_pptx, folders, transcript, out, include_notes=True, *, exclude=None, auto_exclude=True):
    source = input_pptx.resolve()
    directory = out.resolve()
    transcript = transcript.resolve() if transcript else None
    if not source.is_file() or source.suffix.lower() != ".pptx":
        raise ValueError(f"请指定一个现有的 .pptx 原件，收到「{input_pptx}」。")
    if not folders and not transcript:
        raise ValueError("请提供 --materials 原始材料或 --transcript 口述转写。")
    exclusions = Exclusions(exclude, automatic=auto_exclude)
    exclusion_path = exclude.resolve() if exclude else None
    files = material_paths(folders, source, directory, OUTPUTS, transcript, exclusion_path)
    directory.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".原件-", dir=directory) as work:
        copy = Path(work) / "原件.pptx"
        # 原件也可能就是用户选中的上次备份，先留一份本轮读取的副本。
        shutil.copyfile(source, copy)
        removed, skipped = remove_old_backups(directory)
        fingerprint = digest(copy)
        materials, warnings = load_materials(files, transcript, fingerprint, exclusions)
        deck = read_deck(copy, include_notes)
        redactor = exclusions.redactor()
        relative = ""
        if not backup_contains_exclusions(copy, input_pptx, deck, include_notes, redactor):
            relative = publish_backup(source, directory, copy, fingerprint)
    fingerprints = FragmentFingerprints()
    exclusions.save_fingerprints(fingerprints, initial=True)
    data = {
        "schema": SCHEMA, "exclusions": exclusions.stats(),
        "skipped_shapes": {"total": deck.skipped_shapes.total(), "by_reason": dict(sorted(deck.skipped_shapes.items()))},
        "old_backups_removed": removed, "old_backups_skipped": skipped, FINGERPRINTS_FIELD: fingerprints.to_json(),
        "pptx": input_pptx.name, "sha256": fingerprint, "backup": relative,
        "backup_url": quote(relative), "include_notes": include_notes,
        "materials": [{"file": item.name, "transcript": item.transcript, "segments": len(item.units)}
                      for item in materials],
        "warnings": [*deck.warnings, *warnings],
        "slides": [{"page": slide.page, "title": slide.title, "pending": slide.pending} for slide in deck.slides],
        "rows": check_deck(deck, materials, exclusions.numbers),
    }
    write_reports(directory, data, redactor)
    return data


def main(argv=None):
    parser = argparse.ArgumentParser(description="先复制 PPTX 原件，再逐页核对数字，输出四份体检报告。")
    parser.add_argument("pptx", type=Path, help="待检查的 .pptx")
    parser.add_argument("--materials", type=Path, action="append", default=[], metavar="目录或文件",
                        help="原始材料目录或文件，可多次指定，支持 DOCX、XLSX、PDF、MD、TXT、CSV、PPTX。")
    parser.add_argument("--transcript", type=Path, metavar="转写文件", help="可选的口述转写，同样参与查出处和识别改口。")
    parser.add_argument("--exclude", type=Path, metavar="清单文件", help="UTF-8 文本，一行一段受限原话。")
    parser.add_argument("--no-auto-exclude", action="store_true", help="关闭材料中不外传等标记的自动排除。")
    parser.add_argument("--out", type=Path, required=True, metavar="报告目录", help="保存备份、MD、CSV、JSON 和复核清单。")
    parser.add_argument("--no-notes", action="store_true", help="跳过待检 PPT 备注里的数字。")
    args = parser.parse_args(argv)
    try:
        data = audit(args.pptx, args.materials, args.transcript, args.out, not args.no_notes,
                     exclude=args.exclude, auto_exclude=not args.no_auto_exclude)
    except BadZipFile:
        print("错误：PPTX 无法解包，请确认文件能正常打开且未加密。", file=sys.stderr)
        return 1
    except (KeyError, OSError, ValueError, IndexError) as exc:
        print(f"错误：{' '.join(str(exc).splitlines())}", file=sys.stderr)
        return 1
    print(headline(data["summary"]))
    for warning in data["warnings"]:
        print(warning)
    print(f"报告已写到「{args.out}」，还有 {data['summary']['needs_review']} 项需要判断。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
