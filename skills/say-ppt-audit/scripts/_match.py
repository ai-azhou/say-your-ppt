"""查字面出处、近似值、改口和可能的算式，留出需要读上下文的条目。"""

from bisect import bisect_left, bisect_right
from collections import defaultdict
from dataclasses import dataclass, replace
from decimal import Decimal, DivisionByZero, InvalidOperation
from functools import lru_cache
import re

from _deck import AXIS_LABEL, PENDING_RE
from _numbers import CLICK_MARK_RE, WIDTH, Number, extract_numbers, same_hinted_writing
from _sources import Material


COLORS = ("红", "黄", "绿", "已标待核")
FACT_ISSUES = ("没问题", "意思变了", "说过头", "编的", "改了数")
STOP_TERMS = {"数据", "数字", "说明", "计划", "大约", "这个", "材料", "结果", "number", "the", "and"}
PLAN_RE = re.compile(r"预计|预估|预期|计划|目标(?:是|为|[:：]|\s|达|增|值|(?=[0-9０-９一二三四五六七八九十]))|"
                     r"争取|有望|拟(?:于|将|达|提高|完成)|明年|希望|"
                     r"\b(?:expect(?:ed|s)?|forecast|plan(?:ned)?|target|aim|projected)\b", re.I)
ACTUAL_RE = re.compile(r"已(?:经|经实现|达成|实现|达到|完成|上线|落地|拿到|做到)|达成|做到|实际(?:为|达)|"
                       r"\b(?:achieved|reached|delivered|completed)\b", re.I)
CORRECTION_RE = re.compile(r"不对|说错了?|口误|更正(?:为|一下)?|纠正(?:为|一下)?|改口(?:为|说)?|准确地说|"
                           r"\b(?:rather|correction|I mean|I misspoke)\b", re.I)
NEGATION_RE = re.compile(r"不是.{0,40}?(?:而是|应为|应该是)")
PERIODS = (re.compile(r"去年|上年|上一年"), re.compile(r"当年|今年|本年"), re.compile(r"明年|下一年"))
TRANSITION = re.compile(r"\s*(?:个|步|件|项|次|处)?\s*(?:→|->|到|变成|改成|提到|提高到|升到|降到|下降到|减到)\s*")
CALENDAR_RANGES = {"month-range": "month", "quarter-range": "quarter"}
DATED_MONTHS = {"date", "date-month"}
YEAR_TEXT = re.compile(r"[1-9][0-9]{3}(?:[ \t]*年)?$")
YEAR_LABEL = re.compile(r"年份|报告年|财年|(?:^|[^A-Za-z])year(?:[^A-Za-z]|$)", re.I)
CLAUSE_BREAK = re.compile(r"[；;]")
MONTH_CLAUSE_BREAK = re.compile(r"[，,；;。！？!?｜|\n]")
NUMERIC_DIMS = {"scalar", "count", "cny", "usd", "eur", "gbp", "mass", "second",
                "percent", "point", "multiple", "years", "months"}
INFERABLE_DIMS = NUMERIC_DIMS - {"point", "multiple"}
RESTRICTED_REASON = "只在受限内容里出现（用户说别写，或者材料标着不外传）"


@lru_cache(maxsize=4096)
def terms(value):
    value = CLICK_MARK_RE.sub(" ", value.translate(WIDTH).lower())
    pieces, start = [], 0
    for num in extract_numbers(value):
        pieces.append(value[start:num.start])
        start = num.end
    pieces.append(value[start:])
    value = " ".join(pieces)
    result = set(re.findall(r"[a-z]{2,}", value))
    for word in re.findall(r"[\u4e00-\u9fff]{2,}", value):
        result.update(word[i:i + size] for size in (2, 3) for i in range(len(word) + 1 - size))
    return result - STOP_TERMS


def clean_context(text):
    return text.strip()[:900]


def periods(text):
    return {i for i, pattern in enumerate(PERIODS) if pattern.search(text)}


@dataclass(frozen=True)
class Hit:
    source: int
    index: int
    number: Number


@dataclass(frozen=True)
class Equation:
    first: Hit
    second: Hit
    op: str
    note: str = ""


def compatible(a, b):
    return a.dimension == b.dimension or {a.dimension, b.dimension} <= {"percent", "point"} or (
        "scalar" in {a.dimension, b.dimension} and len(a.values) == len(b.values) == 1
    )


class SourceIndex:
    def __init__(self, materials: list[Material]):
        self.materials = materials
        self.by_number = defaultdict(list)
        self.calendar_ranges = defaultdict(list)
        self.dated_months = defaultdict(list)
        self.series_months = {}
        self.file_numbers = [defaultdict(lambda: defaultdict(list)) for _ in materials]
        self.hits = [[] for _ in materials]
        self.lists = []
        self.corrected = {}
        for source, material in enumerate(materials):
            per_unit = [
                [] if PENDING_RE.search(unit.context) or PENDING_RE.search(unit.text) else
                [Hit(source, i, n) for n in extract_numbers(unit.text, unit.hint)]
                for i, unit in enumerate(material.units)
            ]
            self.find_corrections(material, per_unit)
            groups = defaultdict(list)
            for i, (unit, hits) in enumerate(zip(material.units, per_unit)):
                if unit.list_id:
                    groups[unit.list_id].append(i)
                for point, hit in enumerate(hits):
                    self.hits[source].append(hit)
                    num = hit.number
                    self.by_number[num.dimension, num.values].append(hit)
                    if unit.series_start_month is not None:
                        self.series_months[hit] = unit.series_start_month + point
                    if num.dimension in CALENDAR_RANGES and not num.approx:
                        start, end = map(int, num.values)
                        for value in range(start, end + 1):
                            self.calendar_ranges[CALENDAR_RANGES[num.dimension], value].append(hit)
                    if num.dimension in DATED_MONTHS and not num.approx:
                        self.dated_months[num.values[1]].append(hit)
                    if (hit not in self.corrected and len(num.values) == 1
                            and num.dimension in INFERABLE_DIMS and not num.approx):
                        self.file_numbers[source][num.dimension][num.value].append(hit)
            self.lists.extend((source, tuple(items)) for items in groups.values() if len(items) >= 2)
        self.values = defaultdict(set)
        for dimension, values in self.by_number:
            if len(values) == 1:
                self.values[dimension].add(values[0])
        self.values = {dimension: sorted(values) for dimension, values in self.values.items()}

    def find_corrections(self, material, per_unit):
        def nearby(index, direction):
            j = index + direction
            if 0 <= j < len(per_unit) and material.units[j].group == material.units[index].group:
                return per_unit[j]
            return []

        for i, unit in enumerate(material.units):
            for marker in CORRECTION_RE.finditer(unit.text):
                previous = [h for h in per_unit[i] if h.number.end <= marker.start()] or nearby(i, -1)
                following = [h for h in per_unit[i] if h.number.start >= marker.end()] or nearby(i, 1)
                if previous and following:
                    self.add_correction(previous[-1], following[0])
            for marker in NEGATION_RE.finditer(unit.text):
                old = [h for h in per_unit[i] if marker.start() < h.number.start < marker.end()]
                new = next((h for h in per_unit[i] if h.number.start >= marker.end()), None)
                if len(old) == 1 and new:
                    self.add_correction(old[0], new)

    def add_correction(self, previous, following):
        if compatible(previous.number, following.number) and previous.number.values != following.number.values:
            self.corrected[previous] = following

    def unit(self, hit):
        return self.materials[hit.source].units[hit.index]

    def evidence(self, hit):
        return self.quote(hit.source, hit.index, hit.number.raw)

    def covering_labels(self, number):
        candidates = list(self.calendar_ranges.get((number.dimension, number.value), ()))
        if number.dimension == "month":
            candidates.extend(self.dated_months.get(number.value, ()))
        return candidates

    def quote(self, source, index, number=""):
        material = self.materials[source]
        unit = material.units[index]
        before = [item.text for item in material.units[max(0, index - 2):index] if item.group == unit.group]
        after = [item.text for item in material.units[index + 1:index + 3] if item.group == unit.group]
        return {
            "file": material.name, "location": unit.location, "number": number, "quote": unit.text,
            "context": unit.context, "before": before, "after": after, "transcript": material.transcript,
        }

    def similarity(self, hit, query, anchor=""):
        unit = self.unit(hit)
        body = terms(unit.text)
        background = terms(unit.context)
        score = 2 * len(query & body) + len(query & background)
        # 图表点的分类和表格的行名有时只有数字，汉字分词不足以区别它们。
        if anchor:
            labels = {item.strip() for item in unit.context.split("｜") if item.strip()}
            requested = {item.strip() for item in anchor.split("｜") if len(item.strip()) >= 2}
            score += 7 * len(labels & requested)
            score += 5 * sum(label in unit.text for label in requested)
        return score

    def ranked(self, hits, query, anchor=""):
        return sorted(hits, key=lambda hit: (-self.similarity(hit, query, anchor), hit.source, hit.index,
                                             hit.number.start))

    def equivalents(self, number, query, anchor):
        primary = self.by_number.get((number.dimension, number.values), [])
        extras = []
        if len(number.values) == 1:
            dimension = number.dimension
            other_dimensions = {"percent": {"point"}, "point": {"percent"}, "year": {"scalar"}}.get(dimension, set())
            if dimension == "scalar":
                other_dimensions |= {"count", "percent", "point", "multiple"}
            elif dimension in NUMERIC_DIMS and dimension not in {"scalar", "count"}:
                other_dimensions = other_dimensions | {"scalar", "count"}
            for other in sorted(other_dimensions):
                for hit in self.by_number.get((other, number.values), []):
                    source = self.unit(hit)
                    if dimension == "year":
                        if YEAR_LABEL.search(source.context) or YEAR_LABEL.search(source.text[:hit.number.start]):
                            extras.append(hit)
                    elif {dimension, other} <= {"percent", "point"}:
                        extras.append(hit)
                    elif self.similarity(hit, query, anchor) >= 2:
                        extras.append(hit)
        return self.ranked([*primary, *extras], query, anchor)

    def rounded(self, number, query, anchor):
        if number.quantum is None or len(number.values) != 1 or number.dimension not in NUMERIC_DIMS:
            return []
        value, quantum = number.value, number.quantum
        available = self.values.get(number.dimension, [])
        lower = bisect_left(available, value - quantum / 2)
        upper = bisect_right(available, value + quantum / 2)
        candidates = [
            hit for n in available[lower:upper] if n != value and not (n < 0 < value or value < 0 < n)
            for hit in self.by_number[number.dimension, (n,)]
            if hit not in self.corrected and (hit.number.quantum is None or hit.number.quantum < quantum)
        ]
        return sorted(candidates, key=lambda hit: (-self.similarity(hit, query, anchor),
                                                   abs(value - hit.number.value), hit.source, hit.index))

    def equations(self, number, query, anchor, text):
        if len(number.values) != 1 or number.dimension not in NUMERIC_DIMS:
            return None
        dimension, target = number.dimension, number.value
        options = []
        # 查反推出来的第二个操作数，避免两两枚举整个文件的数字。
        for groups in self.file_numbers:
            pairs = []
            same = groups.get(dimension, {})
            if same:
                pairs.extend(((same, same, "-", lambda a: a - target, ""),
                              (same, same, "+", lambda a: target - a, "")))
                scalars = groups.get("scalar", {})
                if scalars:
                    pairs.extend(((same, scalars, "×", lambda a: target / a, ""),
                                  (same, scalars, "÷", lambda a: a / target, "")))
            if dimension == "point" or dimension == "percent" and re.search(r"差|提高|提升|下降|增加|减少", text):
                percents = groups.get("percent", {})
                pairs.append((percents, percents, "-", lambda a: a - target,
                              "两个百分数相减得到百分点。" if dimension == "percent" else ""))
            if dimension in {"percent", "multiple"} and target:
                factor = target / 100 if dimension == "percent" else target
                for candidates in groups.values():
                    pairs.append((candidates, candidates, "÷", lambda a: a / factor,
                                  "商乘 100 后写成百分比。" if dimension == "percent" else ""))
                    if dimension == "percent" and re.search(r"增长|降幅|下降|增幅|提升", text) and factor != -1:
                        pairs.append((candidates, candidates, "变化率", lambda a: a / (1 + factor),
                                      "差值除以前值，再乘 100 写成百分比。"))
            for left, right, op, inverse, note in pairs:
                for a, first in left.items():
                    try:
                        b = inverse(a)
                    except (DivisionByZero, InvalidOperation, ZeroDivisionError):
                        continue
                    if b not in right or (op in {"÷", "变化率"} and not b):
                        continue
                    if op == "÷" and ((dimension == "percent" and note and a / b * 100 != target)
                                       or (not note and a / b != target)):
                        continue
                    if op == "变化率" and (a - b) / b * 100 != target:
                        continue
                    if op == "×" and a * b != target:
                        continue
                    one = self.ranked(first, query, anchor)[:3]
                    two = self.ranked(right[b], query, anchor)[:3]
                    for first_hit in one:
                        for second_hit in two:
                            if first_hit == second_hit:
                                continue
                            score = (self.similarity(first_hit, query, anchor)
                                     + self.similarity(second_hit, query, anchor))
                            distance = abs(first_hit.index - second_hit.index)
                            close = 3 if distance == 0 else 1 if distance == 1 else 0
                            matches_op = (op == "-" and bool(re.search(r"差|提高|减少|提升|下降", text))
                                          or op == "+" and bool(re.search(r"共|合计|合共|总计", text))
                                          or op in {"÷", "变化率"} and dimension in {"percent", "multiple"})
                            options.append(((score + close, matches_op, -distance, -first_hit.source,
                                             -first_hit.index, -second_hit.index), Equation(first_hit, second_hit, op, note)))
        return max(options, key=lambda option: option[0], default=(None, None))[1]

    def count_proof(self, number, query):
        if not number.count:
            return None
        best = None
        for source, items in self.lists:
            if len(items) != number.value:
                continue
            units = self.materials[source].units
            label = units[items[0]].item_label
            overlap = len(query & terms(label))
            if overlap and (best is None or overlap > best[0]):
                best = (overlap, source, items)
        return (best[1], best[2]) if best else None

    def related(self, query, anchor):
        if not query:
            return []
        related = [hit for hits in self.hits for hit in hits if self.similarity(hit, query, anchor) >= 3]
        ranked = self.ranked(related, query, anchor)
        picked = {}
        for hit in ranked:
            picked.setdefault((hit.source, hit.index), hit)
            if len(picked) == 2:
                break
        return list(picked.values())


def choose(equivalent, index, number, query, anchor, text, chart_value=False):
    if not equivalent:
        return None
    ppt_period = periods(text)
    chart_labels = set(filter(None, anchor.split("｜"))) if chart_value else set()
    named_month = preceding_month(text, number) if any(hit in index.series_months for hit in equivalent) else None

    def period_score(hit):
        source = index.unit(hit)
        source_period = periods(source.text + "｜" + source.context)
        if ppt_period & source_period:
            return 8
        return -8 if ppt_period and source_period else 0

    def series_score(hit):
        source = index.unit(hit)
        if named_month is not None and named_month == index.series_months.get(hit) and index.similarity(hit, query, anchor):
            return 18
        if source.hint and chart_labels.intersection(source.context.split("｜")):
            return 12
        return 0

    return max(equivalent, key=lambda hit: (
        index.similarity(hit, query, anchor) + (3 if hit.number.raw == number.raw else 0)
        + (2 if hit.number.dimension == number.dimension else 0) + period_score(hit) + series_score(hit),
        hit not in index.corrected,
    ))


def transitions(text):
    numbers = extract_numbers(text)
    for first, second in zip(numbers, numbers[1:]):
        connector = text[first.end:second.start].translate(WIDTH)
        if TRANSITION.fullmatch(connector) and compatible(first, second) and first.values != second.values:
            yield first, second


def reversed_transition(text, evidence, number):
    for first, second in transitions(text):
        if number.values not in {first.values, second.values}:
            continue
        pairs = [(old.values, new.values) for old, new in transitions(evidence)]
        if (first.values, second.values) not in pairs and (second.values, first.values) in pairs:
            return True
    return False


def claim_bounds(text, number, breaks):
    start, stop = 0, len(text)
    for boundary in breaks.finditer(text):
        if boundary.end() <= number.start:
            start = boundary.end()
        elif boundary.start() >= number.end:
            stop = boundary.start()
            break
    return start, stop


def claim_text(text, number, breaks=CLAUSE_BREAK):
    start, stop = claim_bounds(text, number, breaks)
    return text[start:stop].strip()


def preceding_month(text, number):
    start, _ = claim_bounds(text, number, MONTH_CLAUSE_BREAK)
    for candidate in reversed(extract_numbers(text[start:number.start])):
        if candidate.dimension == "month":
            return candidate.value
        if candidate.dimension in DATED_MONTHS:
            return candidate.values[1]
    return None


@lru_cache(maxsize=4096)
def calendar_years(text):
    return frozenset(num.value for num in extract_numbers(text) if num.dimension == "year" or num.dimension in DATED_MONTHS)


def source_years(hit, index):
    number = hit.number
    if number.dimension in DATED_MONTHS:
        return {number.value}
    unit = index.unit(hit)
    local_years = calendar_years(claim_text(unit.text, number, MONTH_CLAUSE_BREAK))
    return local_years or calendar_years(claim_text(unit.text, number)) or calendar_years(unit.context)


def month_candidates(number, hits, index, text):
    if not number.approx:
        hits = [*hits, *index.covering_labels(number)]
    ppt_years = calendar_years(claim_text(text, number, MONTH_CLAUSE_BREAK)) or calendar_years(text)
    if not ppt_years:
        return hits
    return [hit for hit in hits if not (years := source_years(hit, index)) or ppt_years & years]


def semantic_review(hit, index, text, query, anchor, number):
    source = index.unit(hit)
    evidence_text = "｜".join(filter(None, (claim_text(source.text, hit.number), source.context)))
    review = []
    scope = claim_text(text, number, MONTH_CLAUSE_BREAK) if number.dimension == "month" else text
    if PLAN_RE.search(evidence_text) and (not PLAN_RE.search(scope) or ACTUAL_RE.search(scope)):
        review.append("说过头候选：原文有预计、目标或计划说法，核对 PPT 是否写成实绩。")
    if not index.similarity(hit, query, anchor) and terms(text) and terms(evidence_text):
        review.append("意思变了候选：字面数字能对上，指标、对象或期间需要核对。")
    source_period, ppt_period = periods(evidence_text), periods(scope)
    if source_period and ppt_period and source_period.isdisjoint(ppt_period):
        review.append("意思变了候选：PPT 和原文使用了不同的时间说法。")
    elif ppt_period and not source_period:
        review.append("意思变了候选：PPT 限定了相对年份，原句没有明写同一期间。")
    if reversed_transition(text, source.text, hit.number):
        review.append("意思变了候选：PPT 和原句把前后数字放在相反的顺序。")
    if not PLAN_RE.search(evidence_text) and ACTUAL_RE.search(scope) and hit.index > 0:
        prior = index.materials[hit.source].units[hit.index - 1]
        if prior.group == source.group and PLAN_RE.search(prior.text) and query & terms(prior.text):
            review.append("说过头候选：上一句有计划或目标，核对它是否限定了这个数。")
    return review


def result(color, issue, mode, explanation, evidence=None, review=None, alternatives=None):
    return {"color": color, "fact_issue": issue, "method": mode, "explanation": explanation,
            "evidence": evidence or [], "review_reasons": review or [], "alternatives": alternatives or []}


def audit_axis_label(number, index, query_text, anchor):
    query = terms(query_text)
    direct = index.by_number.get((number.dimension, number.values), [])
    ranged = index.covering_labels(number)
    hit = choose([*direct, *ranged], index, number, query, anchor, query_text)
    if hit is None:
        return result("红", "编的", "missing", "原材料没有这个坐标轴标签，也没有覆盖它的范围。",
                      review=["核对分类轴的起止范围和标签顺序。"],
                      alternatives=[index.evidence(item) for item in index.related(query, anchor)])
    if hit.number.dimension in DATED_MONTHS and hit in ranged:
        return result("绿", "没问题", "month_date", f"坐标轴标签与原文「{hit.number.raw}」的月份一致。",
                      [index.evidence(hit)])
    if hit in ranged:
        return result("绿", "没问题", "axis_range", f"坐标轴标签落在原文范围「{hit.number.raw}」内。",
                      [index.evidence(hit)])
    return result("绿", "没问题", "exact", "原材料给出了这个坐标轴标签。", [index.evidence(hit)])


def displayed_year(block, slide, number):
    if block.kind != "正文" or block.text.strip() != number.raw:
        return False
    plain = number.raw.translate(WIDTH)
    if number.dimension != "scalar" or not YEAR_TEXT.fullmatch(plain):
        return False
    return bool(YEAR_LABEL.search(block.location)) or (
        slide.page == 1 and bool(re.search(rf"(?<!\d){plain}\s*年", slide.title.translate(WIDTH)))
    )


def same_year_writing(number, original):
    return (number.dimension == "year" and number.values == original.values
            and all(YEAR_TEXT.fullmatch(item.raw.translate(WIDTH)) for item in (number, original)))


def assess(number, index, query_text, anchor, chart_value=False):
    query = terms(query_text)
    equivalent = index.equivalents(number, query, anchor)
    match_query = query
    if number.dimension == "month":
        equivalent = month_candidates(number, equivalent, index, query_text)
        local_terms = terms(claim_text(query_text, number, MONTH_CLAUSE_BREAK))
        if local_terms and any(index.similarity(hit, local_terms) for hit in equivalent):
            match_query = local_terms
    match = choose(equivalent, index, number, match_query, anchor, query_text, chart_value)
    count = index.count_proof(number, query)
    if count and (match is None or not index.similarity(match, query, anchor)):
        source, items = count
        references = [index.quote(source, item) for item in items]
        alternatives = [index.evidence(match)] if match else []
        return result("黄", "改了数", "count", f"原文逐条列了 {len(items)} 项，PPT 可能另外数了条目个数。",
                      references, ["核对清单是否就是 PPT 所说的这些条目。"], alternatives)
    near = []
    if match is None or not index.similarity(match, query, anchor):
        near = index.rounded(number, query, anchor)
        if near and match is not None and index.similarity(near[0], query, anchor) >= 4:
            match = None
    if match is not None:
        evidence = [index.evidence(match)]
        original = match.number
        review = semantic_review(match, index, query_text, query, anchor, number)
        different = [hit for hit in equivalent if (hit.source, hit.index) != (match.source, match.index)]
        alternative = [index.evidence(hit) for hit in different[:2]]
        if match in index.corrected:
            replacement = index.corrected[match]
            while replacement in index.corrected:
                replacement = index.corrected[replacement]
            return result("黄", "改了数", "correction", f"用了改口前的「{original.raw}」，更正为「{replacement.number.raw}」。",
                          [*evidence, index.evidence(replacement)],
                          [*review, "核对原文是否确实撤回了这个数。"], alternative)
        if number.raw == original.raw and number.dimension == original.dimension:
            return result("绿", "没问题", "exact", "数字、单位、精度及约数说法与引文一致。", evidence,
                          review, alternative if review else [])
        if same_year_writing(number, original):
            return result("绿", "没问题", "year", "确认是同一个年份，末尾的「年」可省写。", evidence,
                          review, alternative if review else [])
        if number.dimension == "month" and original.dimension in DATED_MONTHS | {"month-range"}:
            if original.dimension == "month-range":
                return result("绿", "没问题", "month_range", f"月份落在原文写明的「{original.raw}」内。",
                              evidence, review, alternative if review else [])
            return result("绿", "没问题", "month_date", f"原文日期「{original.raw}」对应这个月份。",
                          evidence, review, alternative if review else [])
        from_series = index.unit(match).from_series
        if (chart_value or from_series) and same_hinted_writing(number, original):
            unit = number.hinted_unit or original.hinted_unit
            if not chart_value:
                matched_month = index.series_months.get(match)
                named_month = preceding_month(query_text, number)
                if named_month is not None and matched_month is not None and named_month != matched_month:
                    review.append(f"意思变了候选：材料的这个点是 {matched_month} 月，PPT 写的是 {named_month} 月。")
                return result("绿", "没问题", "series_unit", f"原文数列标明单位「{unit}」，这个值的数值和精度一致。",
                              evidence, review, alternative if review else [])
            return result("绿", "没问题", "chart_unit", f"按图表或原文图名的单位「{unit}」核对，数值和精度一致。",
                          evidence, review, alternative if review else [])
        if {number.dimension, original.dimension} == {"point", "percent"}:
            explanation = "百分号与百分点混用。"
        elif number.approx != original.approx:
            explanation = "约数或上下限的说法变了。"
        elif number.notation == "分数" or original.notation == "分数":
            explanation = "分数或约数被换成另一种写法。"
        elif number.dimension != original.dimension:
            explanation = "数字相同，单位或用法不同。"
        else:
            explanation = "数值能对上，写法、单位或显示精度有变化。"
        if number.count:
            review.append("计数候选：核对引文和 PPT 数的是不是同一组条目。")
        return result("黄", "改了数", "equivalent", explanation + f"原值「{original.raw}」。", evidence,
                      review, alternative if review else [])

    if near:
        hit = near[0]
        original = hit.number
        explanation = ("约数换算后落在当前显示精度内。" if original.notation == "分数"
                       else "差值在 PPT 显示精度的半个单位以内，可能做过四舍五入。")
        return result("黄", "改了数", "rounding", explanation + f"原值「{original.raw}」。",
                      [index.evidence(hit)], semantic_review(hit, index, query_text, query, anchor, number),
                      [index.evidence(h) for h in near[1:3]])

    equation = index.equations(number, query, anchor, query_text)
    if equation:
        a, b = equation.first.number.raw, equation.second.number.raw
        expression = f"({a} − {b}) ÷ {b}" if equation.op == "变化率" else f"{a} {equation.op} {b}"
        if equation.note.startswith(("商乘", "差值")):
            expression += " × 100"
        explanation = f"可能是算出来的：{expression} → {number.raw}。{equation.note}"
        return result("黄", "改了数", "arithmetic", explanation,
                      [index.evidence(equation.first), index.evidence(equation.second)],
                      ["算式只能说明有这种可能，请核对口径以及两个原数是否真的一起使用。"])

    evidence = [index.evidence(hit) for hit in index.related(query, anchor)]
    reason = "确认指标、对象和时间范围，核对材料遗漏、单位上下文或数字抄错的可能。"
    if number.count:
        reason += " 也请核对原文是否逐项列出这些条目。"
    return result("红", "编的", "missing", "已读材料里未找到可用的出处。", review=[reason], alternatives=evidence)


def has_restricted_value(number, restricted_numbers):
    dimension, values = number.dimension, number.values
    if (dimension, values) in restricted_numbers:
        return True
    if dimension in {"percent", "point"} and any((kind, values) in restricted_numbers for kind in {"percent", "point"}):
        return True
    if dimension == "scalar":
        return any((kind, values) in restricted_numbers for kind in NUMERIC_DIMS)
    return dimension in NUMERIC_DIMS and ("scalar", values) in restricted_numbers


def check_deck(deck, materials, restricted_numbers=frozenset()):
    index = SourceIndex(materials)
    rows = []
    for slide in deck.slides:
        for block in slide.blocks:
            if not block.audit or block.skip_reason:
                continue
            for num in extract_numbers(block.text, block.hint):
                parts = (block.text, block.context, slide.title)
                context = "｜".join(dict.fromkeys(filter(None, parts)))
                axis_label = block.kind == AXIS_LABEL
                chart_value = block.kind.startswith("图表")
                query = context
                if (chart_value or axis_label) and block.context:
                    query = "｜".join(dict.fromkeys(parts[:2]))
                if displayed_year(block, slide, num):
                    num = replace(num, dimension="year")
                if slide.pending:
                    finding = result("已标待核", "", "pending", "本页标题已经说明这些数待核。")
                elif axis_label:
                    finding = audit_axis_label(num, index, query, block.context)
                else:
                    finding = assess(num, index, query, block.context, chart_value=chart_value)
                if finding["method"] in {"missing", "rounding", "arithmetic", "count"} and has_restricted_value(
                    num, restricted_numbers
                ):
                    finding = result("红", "编的", "restricted", RESTRICTED_REASON,
                                     review=["核对是否有可以引用的出处。"])
                rows.append({
                    "id": f"N{len(rows) + 1:04}", "page": slide.page, "kind": block.kind, "location": block.location,
                    "text": block.text, "ppt_context": clean_context(context),
                    "number": num.raw, "span": [num.start, num.end], "values": [str(v) for v in num.values],
                    "dimension": num.dimension, "approx": num.approx, "unit": num.unit, "hinted_unit": num.hinted_unit,
                    "precision": str(num.quantum) if num.quantum is not None else None,
                    "count_candidate": num.count, "stored_chart_value": block.raw if chart_value or axis_label else "",
                    **finding,
                })
    return rows
