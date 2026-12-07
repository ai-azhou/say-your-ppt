#!/usr/bin/env python3
"""记录人工复核结果并同步报告。"""

import argparse
import json
import os
from pathlib import Path
import sys
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _exclusions import Exclusions, FINGERPRINTS_FIELD, FragmentFingerprints
from _reports import SCHEMA, apply_decisions, headline, write_reports


def main(argv=None):
    parser = argparse.ArgumentParser(description="按体检编号记录人工复核结果，重新生成四份报告。")
    parser.add_argument("audit_json", type=Path, metavar="体检.json", help="脚本生成的体检 JSON。")
    parser.add_argument("decisions", type=Path, metavar="复核记录.json", help="含 id、color、fact_issue、reason 的 JSON 数组。")
    parser.add_argument("--out", type=Path, metavar="报告目录", help="默认更新体检 JSON 所在目录。")
    parser.add_argument("--exclude", type=Path, metavar="清单文件", help="UTF-8 文本，条目须在初检时已排除。")
    parser.add_argument("--no-auto-exclude", action="store_true", help="关闭对人工出处中不外传等标记的自动排除。")
    args = parser.parse_args(argv)
    try:
        data = json.loads(args.audit_json.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict) or data.get("schema") != SCHEMA:
            raise ValueError("输入不是可复核的体检.json。")
        saved = data.get(FINGERPRINTS_FIELD, {})
        previous = data.get("exclusions") or {}
        if not isinstance(previous, dict):
            raise ValueError("体检 JSON 的排除统计格式不正确。")
        manual, automatic = previous.get("manual", 0), previous.get("automatic", 0)
        missing_fields = not isinstance(saved, dict) or not {"short_sha256", "initial_sha256"} <= saved.keys()
        if (manual > 0 or automatic > 0) and (missing_fields or (manual > 0 and not saved["initial_sha256"])):
            print("这份报告是旧版程序做的，排除内容没法带到复核，请用新版重新初检，再复核", file=sys.stderr)
            return 3
        fingerprints = FragmentFingerprints.from_json(saved) if FINGERPRINTS_FIELD in data else FragmentFingerprints()
        exclusions = Exclusions(args.exclude, automatic=not args.no_auto_exclude)
        if not fingerprints.covers(exclusions.passages):
            print("排除范围比初检时大：请带着新清单重新初检，再复核", file=sys.stderr)
            return 3
        decisions = json.loads(args.decisions.read_text(encoding="utf-8-sig"))
        apply_decisions(data, decisions, exclusions, args.decisions.name)
        exclusions.save_fingerprints(fingerprints)
        data[FINGERPRINTS_FIELD] = fingerprints.to_json()
        stats = data.setdefault("exclusions", exclusions.stats())
        if args.exclude:
            stats.update(manual=exclusions.manual_count, manual_file=args.exclude.name)
        folder = args.audit_json.resolve().parent
        output = args.out.resolve() if args.out else folder
        if output != folder and data["backup"]:
            data["backup"] = Path(os.path.relpath(folder / data["backup"], output)).as_posix()
            data["backup_url"] = quote(data["backup"])
        write_reports(output, data, exclusions.redactor(), review_scan=exclusions.redactor(fingerprints))
    except (KeyError, OSError, ValueError, TypeError) as exc:
        print(f"错误：{' '.join(str(exc).splitlines())}", file=sys.stderr)
        return 1
    print(headline(data["summary"]))
    print(f"已记录 {len(decisions)} 项复核结果，还有 {data['summary']['needs_review']} 项需要判断。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
