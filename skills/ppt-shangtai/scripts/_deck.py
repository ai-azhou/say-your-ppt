"""Read deck/0.2 and check invariants that span more than one JSON field."""

import json
import math
from pathlib import Path
import re


class InputError(ValueError):
    """An input problem suitable for displaying in the CLI."""


MARKER = re.compile(r"〔点击[ \t]+([^〕]*)〕")
KINDS = {
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "string": lambda v: isinstance(v, str),
    "number": lambda v: type(v) in (int, float),
    "integer": lambda v: type(v) is int,
    "boolean": lambda v: type(v) is bool,
}


def click_marks(notes):
    return MARKER.findall(notes)


def expected_marks(clicks):
    return [str(number) for number in range(1, clicks + 1)]


def planned_clicks(page):
    return len(page.get("clicks", []))


def _unique_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise InputError(f"JSON 字段重复：{key}")
        obj[key] = value
    return obj


def _finite_float(value):
    number = float(value)
    if not math.isfinite(number):
        raise InputError(f"JSON 数字超出范围：{value}")
    return number


def read_json(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=_unique_object,
                          parse_float=_finite_float, parse_constant=_finite_float)
    except (OSError, ValueError) as exc:
        raise InputError(f"无法读取 {path.name}（{exc}）") from exc
    return data


def _validate(value, spec, defs, path):
    """Validate the subset of Draft 2020-12 used by the bundled deck schema."""
    if "$ref" in spec:
        _validate(value, defs[spec["$ref"].split("/")[-1]], defs, path)
        return
    if "oneOf" in spec:
        if not isinstance(value, dict):
            raise InputError(f"{path} 应是页面对象")
        for option in spec["oneOf"]:
            page_spec = defs[option["$ref"].split("/")[-1]]
            if value.get("type") == page_spec["properties"]["type"]["const"]:
                _validate(value, page_spec, defs, path)
                return
        raise InputError(f"{path}.type 不是支持的页面类型：{value.get('type')!r}")

    if "const" in spec and value != spec["const"]:
        raise InputError(f"{path} 应填写 {spec['const']!r}")
    if "enum" in spec and value not in spec["enum"]:
        raise InputError(f"{path} 应填写 {'、'.join(spec['enum'])} 中的一项")
    if "type" in spec:
        types = spec["type"] if isinstance(spec["type"], list) else [spec["type"]]
        if not any(KINDS[kind](value) for kind in types):
            labels = {"object": "对象", "array": "数组", "string": "文本", "number": "数字",
                      "integer": "整数", "boolean": "布尔值"}
            raise InputError(f"{path} 应是{'或'.join(labels[kind] for kind in types)}")

    for key, message, valid in (
        ("minLength", "字数至少为", lambda limit: len(value.strip()) >= limit),
        ("minItems", "至少要有", lambda limit: len(value) >= limit),
        ("maxItems", "最多只能有", lambda limit: len(value) <= limit),
        ("minProperties", "至少要有", lambda limit: len(value) >= limit),
        ("minimum", "不能小于", lambda limit: value >= limit),
        ("exclusiveMinimum", "应大于", lambda limit: value > limit),
        ("pattern", "格式应匹配", lambda pattern: re.fullmatch(pattern, value) is not None),
    ):
        if key in spec and not valid(spec[key]):
            raise InputError(f"{path} {message} {spec[key]}")
    if spec.get("uniqueItems") and len(value) != len(set(value)):
        raise InputError(f"{path} 不能有重复项")

    if isinstance(value, dict):
        for key in spec.get("required", []):
            if key not in value:
                raise InputError(f"{path} 缺少字段 {key}")
        props = spec.get("properties", {})
        for key, item in value.items():
            sub = props.get(key, spec.get("additionalProperties"))
            if sub is False:
                hint = "，点击顺序从 v0.2 起请写在 clicks 中" if key == "steps" else ""
                raise InputError(f"{path} 出现未知字段 {key}{hint}")
            if isinstance(sub, dict):
                _validate(item, sub, defs, f"{path}.{key}")
    if "items" in spec:
        for index, item in enumerate(value):
            subpath = f"{path}[{index}]"
            if path == "deck.pages":
                subpath = f"第 {index + 1} 页"
            _validate(item, spec["items"], defs, subpath)


def _check_page(page, number):
    prefix = f"第 {number} 页（{page['type']}）"
    if "title_em" in page and page["title_em"] not in page.get("title", ""):
        raise InputError(f"{prefix}title_em 必须原样出现在本页 title 中")
    steps = page.get("clicks", [])
    notes = page.get("notes", "")
    expected = expected_marks(planned_clicks(page))
    if click_marks(notes) != expected or notes.count("〔点击") != len(expected):
        required = "、".join(f"〔点击 {n}〕" for n in expected) or "无"
        raise InputError(f"{prefix}备注与动画计划不一致，按顺序应有：{required}")

    flattened = [target for step in steps for target in step]
    if len(flattened) != len(set(flattened)):
        raise InputError(f"{prefix}同一元素只能在一组点击里出现")

    if page["type"] == "chart":
        chart = page["chart"]
        count = len(chart["categories"])
        for series in chart["series"]:
            if len(series["values"]) != count:
                raise InputError(f"{prefix}系列「{series['name']}」应有 {count} 个数值，与类目逐一对应")
        if any(index >= count for index in chart.get("highlight", [])):
            raise InputError(f"{prefix}highlight 应在 0 到 {count - 1} 之间")
    if page["type"] == "table":
        columns = len(page["header"])
        for index, row in enumerate(page["rows"], start=1):
            if len(row) != columns:
                raise InputError(f"{prefix}表格第 {index} 个数据行应有 {columns} 列")
        if "status" in page and page["status"]["col"] >= columns:
            raise InputError(f"{prefix}状态列 status.col 超出表格列数")
        if "columns" in page and len(page["columns"]) != columns:
            raise InputError(f"{prefix}columns 应有 {columns} 个列角色，与表头逐一对应")
        if "hero" in page and page["hero"] >= len(page["rows"]):
            raise InputError(f"{prefix}hero 超出数据行编号范围（从 0 起数，不计表头）")
    if page["type"] == "checklist" and not (page["unsourced"] or page["assumptions"]):
        raise InputError(f"{prefix}待核事项和假设至少填一项")


def load_deck(path):
    schema_path = Path(__file__).resolve().parents[1] / "deck.schema.json"
    schema = read_json(schema_path)
    deck = read_json(path)
    _validate(deck, schema, schema["$defs"], "deck")
    for index, page in enumerate(deck["pages"], start=1):
        _check_page(page, index)
    return deck
