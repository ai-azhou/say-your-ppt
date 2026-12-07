"""从一份体检数据生成 Markdown、CSV、JSON 和人工复核清单。"""

from collections import Counter, defaultdict
import csv
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from _deck import AXIS_LABEL
from _exclusions import FINGERPRINTS_FIELD
from _match import COLORS, FACT_ISSUES, RESTRICTED_REASON


SCHEMA = "ppt-number-audit/1"
OUTPUTS = ("体检表.md", "体检表.csv", "体检.json", "需要你判断.md")
MARKS = {"红": "🔴 红", "黄": "🟡 黄", "绿": "🟢 绿", "已标待核": "⚪ 已标待核"}


def md(text):
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace(
        "|", r"\|").replace("\r\n", "\n").replace("\n", "<br>")


def source_label(item):
    return f"{item['file']} · {item['location']}"


def source_summary(row):
    return "；".join(source_label(item) + (f"「{item['number']}」" if item.get("number") else "")
                    for item in row["evidence"])


def summary(data):
    overall = {color: 0 for color in COLORS}
    axis_labels = {color: 0 for color in COLORS}
    by_page = defaultdict(Counter)
    for row in data["rows"]:
        if row["kind"] == AXIS_LABEL:
            axis_labels[row["color"]] += 1
            continue
        overall[row["color"]] += 1
        by_page[row["page"]][row["color"]] += 1
    pages = [{"page": item["page"], **{color: by_page[item["page"]][color] for color in COLORS}}
             for item in data["slides"]]
    risks = sorted((p for p in pages if p["红"] or p["黄"]),
                   key=lambda p: (-p["红"], -p["黄"], p["page"]))
    return {"totals": overall, "axis_labels": axis_labels, "pages": pages, "risks": risks,
            "needs_review": sum(bool(row["review_reasons"]) and not row.get("review") for row in data["rows"]),
            "reviewed": sum(bool(row.get("review")) for row in data["rows"])}


def headline(stats):
    counts = stats["totals"]
    text = f"红 {counts['红']} 个，黄 {counts['黄']} 个，绿 {counts['绿']} 个，已经标为待核 {counts['已标待核']} 个。"
    by_risk = stats["risks"]
    if by_risk:
        selected = "、".join(f"第 {p['page']} 页（红 {p['红']}，黄 {p['黄']}）" for p in by_risk[:3])
        text += f" 优先看{selected}。"
    else:
        text += " 各页的体检数字都没有红项或黄项。"
    axes = stats["axis_labels"]
    if any(axes.values()):
        text += f" 坐标轴标签另计，绿 {axes['绿']} 个，黄 {axes['黄']} 个，红 {axes['红']} 个。"
        if axes["已标待核"]:
            text += f" 其中已标待核 {axes['已标待核']} 个。"
    return text


def markdown_table(rows):
    yield "| 页码 | 位置 | 备注 | 原句 | 数字 | 颜色 | 出处或原值 | 说明 |"
    yield "|---:|---|:---:|---|---|---|---|---|"
    for row in rows:
        context = f"（{row['kind']}）{row['location']}"
        notes = "是" if row["kind"] == "备注" else ""
        review = row.get("review")
        detail = review["reason"] if review else row["explanation"]
        if row["review_reasons"] and not review:
            detail += f" 待判断 {row['id']}。"
        source = source_summary(row) or ("" if row["method"] == "restricted" else "—")
        parts = [row["page"], context, notes, row["text"], row["number"], MARKS[row["color"]], source, detail]
        yield "| " + " | ".join(map(md, parts)) + " |"


def main_markdown(data):
    stats = data["summary"]
    backup = f"原件备份 [查看备份]({data['backup_url']})。" if data["backup_url"] else "本次未生成原件备份。"
    lines = ["# 数字体检表", "", headline(stats), "",
             f"检查文件 **{md(data['pptx'])}**，共 {len(data['slides'])} 页。"
             f" 当前还有 {stats['needs_review']} 项需要判断，已复核 {stats['reviewed']} 项。", "",
             f"{backup}备注{'已检查' if data['include_notes'] else '已按参数跳过'}。"]
    if skipped := data.get("skipped_shapes"):
        lines.extend(["", f"页框、出处、水印上的字没有当数据查，共 {skipped['total']} 处。"])
    if data["warnings"]:
        lines.extend(["", "## 读取情况", "", *(f"- {md(item)}" for item in data["warnings"])])
    page_rows = defaultdict(list)
    for row in data["rows"]:
        page_rows[row["page"]].append(row)
    for item in data["slides"]:
        page = item["page"]
        detail = f" · {md(item['title'])}" if item["title"] else ""
        if item["pending"]:
            detail += " · 已经标为待核"
        lines.extend(["", f"## 第 {page} 页{detail}", ""])
        if not page_rows[page]:
            lines.append("这一页没有抽到需要体检的数字。")
            continue
        claims = [row for row in page_rows[page] if row["kind"] != AXIS_LABEL]
        axes = [row for row in page_rows[page] if row["kind"] == AXIS_LABEL]
        if claims:
            lines.extend(markdown_table(claims))
        if axes:
            if claims:
                lines.append("")
            lines.extend(["### 坐标轴标签", "", *markdown_table(axes)])
    return "\n".join(lines) + "\n"


def csv_text(data):
    content = StringIO(newline="")
    writer = csv.writer(content)
    writer.writerow(("编号", "页码", "类型", "位置", "备注", "原句", "数字", "颜色", "出处或原值", "说明", "事实问题", "复核状态"))
    for row in data["rows"]:
        review = row.get("review")
        state = "已复核" if review else "需要判断" if row["review_reasons"] else ""
        writer.writerow((row["id"], row["page"], row["kind"], row["location"], "是" if row["kind"] == "备注" else "",
                         row["text"], row["number"], row["color"], source_summary(row),
                         review["reason"] if review else row["explanation"], row["fact_issue"], state))
    return content.getvalue()


def context_markdown(lines, values):
    for item in values:
        excerpt = [*item.get("before", []), item["quote"], *item.get("after", [])]
        lines.append(f"- **{md(source_label(item))}**，原文为「{md(item['quote'])}」。")
        if item.get("context") and item["context"] != item["quote"]:
            lines.append(f"  - 所在段或表头为「{md(item['context'])}」。")
        if len(excerpt) > 1:
            lines.append(f"  - 前后文为「{md(' ／ '.join(excerpt))}」。")


def review_markdown(data):
    lines = ["# 需要你判断", "",
             "颜色是脚本初判。逐项读 PPT 原句和原材料，核对是否同一个指标、对象和期间。"
             " 若把预计、计划、目标或争取写成已做到，复核为红，事实问题记「说过头」。", "",
             "记录编号、颜色、事实问题和理由。出处变了时补文件名、位置和引文。"
             " 用 apply_review.py 同步四份报告。", ""]
    todo = [row for row in data["rows"] if row["review_reasons"] and not row.get("review")]
    done = [row for row in data["rows"] if row.get("review")]
    if not todo:
        lines.extend(["当前没有待复核候选。", ""])
    for row in todo:
        lines.extend([f"## {row['id']} · 第 {row['page']} 页 · {MARKS[row['color']]} · {md(row['number'])}", "",
                      f"位置在{md(row['kind'])}的{md(row['location'])}。", "",
                      f"PPT 原句为「{md(row['text'])}」。"])
        if row["ppt_context"] != row["text"]:
            lines.append(f"PPT 上下文为「{md(row['ppt_context'])}」。")
        lines.extend(["", f"脚本判断为「{md(row['explanation'])}」", "",
                      *(f"- {md(reason)}" for reason in row["review_reasons"])])
        if row["evidence"]:
            lines.extend(["", "出处和上下文", ""])
            context_markdown(lines, row["evidence"])
        if row["alternatives"]:
            lines.extend(["", "其他可能相关的原文", ""])
            context_markdown(lines, row["alternatives"])
        lines.append("")
    if done:
        lines.extend(["## 已复核", ""])
        for row in done:
            review = row["review"]
            lines.append(f"- {row['id']} · 第 {row['page']} 页 · {MARKS[row['color']]} · "
                         f"{md(row['fact_issue'])}。{md(review['reason'])}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def redact_strings(value, redactor):
    count = 0

    def visit(item):
        nonlocal count
        if isinstance(item, str):
            cleaned, replacements = redactor.redact(item)
            count += replacements
            return cleaned
        if isinstance(item, list):
            return [visit(entry) for entry in item]
        if isinstance(item, dict):
            return {key: entry if item is value and key == FINGERPRINTS_FIELD else visit(entry)
                    for key, entry in item.items()}
        return item

    return visit(value), count


def json_text(data):
    first = {key: data[key] for key in ("schema", "exclusions") if key in data}
    return json.dumps({**first, **data}, ensure_ascii=False, indent=2) + "\n"


def redact_report(path, redactor):
    with path.open(encoding="utf-8", newline="") as stream:
        if path.suffix == ".json":
            data, count = redact_strings(json.load(stream), redactor)
            content = json_text(data) if count else ""
        elif path.suffix == ".csv":
            rows, count = redact_strings(list(csv.reader(stream)), redactor)
            buffer = StringIO(newline="")
            if count:
                csv.writer(buffer).writerows(rows)
            content = buffer.getvalue()
        else:
            content, count = redactor.redact(stream.read())
    if count:
        path.write_text(content, encoding="utf-8", newline="")
    return count


def write_reports(directory, data, redactor=None, *, review_scan=None):
    if redactor:
        data.update(redact_strings(data, redactor)[0])
    count = 0
    if review_scan:
        cleaned, count = redact_strings(data, review_scan)
        data.update(cleaned)
    fallback = review_scan or redactor
    if "exclusions" in data:
        data["exclusions"]["fallback_replacements"] = 0
    data["summary"] = summary(data)
    contents = [main_markdown(data), csv_text(data), json_text(data), review_markdown(data)]
    directory.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".数字体检-", dir=directory) as work:
        working = Path(work)
        for name, content in zip(OUTPUTS, contents):
            (working / name).write_text(content, encoding="utf-8", newline="")
        if fallback:
            count += sum(redact_report(working / name, fallback) for name in OUTPUTS)
        if count:
            json_path = working / "体检.json"
            data.update(json.loads(json_path.read_text(encoding="utf-8")))
            data["exclusions"]["fallback_replacements"] = count
            json_path.write_text(json_text(data), encoding="utf-8", newline="")
        for name in OUTPUTS:
            (working / name).replace(directory / name)


def review_evidence(entries, exclusions, review_file):
    for entry in entries:
        if exclusions.omit(review_file, entry["quote"]):
            continue
        entry = entry.copy()
        if isinstance(entry.get("context"), str) and exclusions.omit(review_file, entry["context"]):
            del entry["context"]
        for key in ("before", "after"):
            if isinstance(entry.get(key), list):
                entry[key] = [text for text in entry[key]
                              if not isinstance(text, str) or not exclusions.omit(review_file, text)]
        yield entry


def apply_decisions(data, decisions, exclusions=None, review_file=""):
    if not isinstance(data, dict) or data.get("schema") != SCHEMA or not isinstance(data.get("rows"), list):
        raise ValueError("输入不是可复核的体检.json。")
    if not isinstance(decisions, list):
        raise ValueError("复核记录需要是 JSON 数组。")
    records = {row["id"]: row for row in data["rows"]}
    updates = {}
    for item in decisions:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            raise ValueError("每条复核记录都要写体检编号 id。")
        key = item["id"]
        if key not in records or key in updates:
            raise ValueError(f"复核编号「{key}」不存在或重复。")
        row = records[key]
        color, issue, reason = item.get("color"), item.get("fact_issue"), item.get("reason")
        if color not in COLORS or issue not in FACT_ISSUES or not isinstance(reason, str) or not reason.strip():
            raise ValueError(f"「{key}」需要有效的颜色、事实问题和理由。")
        if (color == "已标待核") != (row["method"] == "pending"):
            raise ValueError(f"「{key}」的已标待核状态来自 PPT 页标题。")
        evidence = item.get("evidence", row["evidence"])
        if not isinstance(evidence, list) or any(
            not isinstance(entry, dict) or any(not isinstance(entry.get(label), str) or not entry[label].strip()
                                               for label in ("file", "location", "quote"))
            for entry in evidence
        ):
            raise ValueError(f"「{key}」的人工出处要写文件名、位置及引文。")
        if exclusions is not None:
            if "evidence" in item:
                evidence = list(review_evidence(evidence, exclusions, review_file))
            for line in reason.splitlines():
                if line.strip() != RESTRICTED_REASON:
                    exclusions.omit(review_file, line, manual=False)
        if color in {"绿", "黄"} and not evidence:
            raise ValueError(f"「{key}」改为绿或黄时需要提供出处。")
        if (issue == "没问题" and color not in {"绿", "已标待核"}
                or issue in {"意思变了", "说过头", "编的"} and color != "红"
                or issue == "改了数" and color != "黄"):
            raise ValueError(f"「{key}」的颜色与事实问题不一致。")
        updates[key] = {"color": color, "fact_issue": issue, "evidence": evidence,
                        "review": {"reason": reason.strip(), "initial_color": row.get("review", {}).get(
                            "initial_color", row["color"]), "initial_issue": row.get("review", {}).get(
                            "initial_issue", row["fact_issue"])}}
    for key, update in updates.items():
        records[key].update(update)
    return data
