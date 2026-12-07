"""保留数字的原写法，同时生成可比较的数值、量纲和精度。"""

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import re


CN_DIGITS = dict(zip("零〇○一二两兩三四五六七八九", (0, 0, 0, 1, 2, 2, 2, 3, 4, 5, 6, 7, 8, 9)))
CN = "零〇○一二两兩三四五六七八九十百千万萬亿億"
SMALL_UNITS = {"十": 10, "百": 100, "千": 1000}
WIDTH = {i + 0xFEE0: chr(i) for i in range(33, 127)}
WIDTH.update({ord("　"): " ", ord("\N{NO-BREAK SPACE}"): " ", ord("\N{NARROW NO-BREAK SPACE}"): " ",
              ord("−"): "-", ord("萬"): "万", ord("億"): "亿", ord("兩"): "两"})
SPACE = r"[ \t\n]*"
ARABIC = r"(?:[0-9]{1,3}(?:[, ][0-9]{3})+(?![0-9])|[0-9]+)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]{1,3}(?![0-9]))?"
CHINESE = rf"[{CN}]+(?:[点點][{CN}]+)?"
DIGITS = rf"(?:{ARABIC}|{CHINESE})"
APPROX_PREFIX = r"大约|大概|差不多|将近|接近|超过|高于|低于|不足|不到|至少|至多|最多|约|近|逾|超"
APPROX_SUFFIX = r"左右|上下|以上|以下|以内|以外|余|多"
CURRENCIES = r"¥|￥|人民币|RMB\b|CNY\b|US\$|\$|USD\b|€|EUR\b|£|GBP\b"
SCALE = {"": 1, "k": 1000, "m": 10**6, "b": 10**9, "千": 1000, "万": 10**4, "亿": 10**8}
UNIT = {
    "%": ("percent", 1), "percent": ("percent", 1), "per cent": ("percent", 1),
    "个百分点": ("point", 1), "百分点": ("point", 1), "pp": ("point", 1),
    "p.p.": ("point", 1), "percentage point": ("point", 1), "percentage points": ("point", 1),
    "人民币": ("cny", 1), "元人民币": ("cny", 1), "元": ("cny", 1),
    "美元": ("usd", 1), "欧元": ("eur", 1), "英镑": ("gbp", 1),
    "倍": ("multiple", 1), "秒钟": ("second", 1), "秒": ("second", 1),
    "分钟": ("second", 60), "分鈡": ("second", 60), "分鐘": ("second", 60),
    "小时": ("second", 3600), "小時": ("second", 3600), "天": ("second", 86400),
    "日": ("day", 1), "周": ("second", 604800), "週": ("second", 604800),
    "个月": ("months", 1), "個月": ("months", 1), "月": ("month", 1),
    "年": ("year", 1), "岁": ("age", 1), "歲": ("age", 1),
    "毫克": ("mass", Decimal("0.001")), "克": ("mass", 1),
    "公斤": ("mass", 1000), "千克": ("mass", 1000), "吨": ("mass", 10**6), "噸": ("mass", 10**6),
}
CURRENCY_KIND = {
    "¥": "cny", "￥": "cny", "rmb": "cny", "cny": "cny", "人民币": "cny",
    "$": "usd", "us$": "usd", "usd": "usd", "€": "eur", "eur": "eur", "£": "gbp", "gbp": "gbp",
}
CLASSIFIER = r"个人|個人|个|個|件|处|處|项|項|步|人|组|組|条|條|种|種|次|套|份|班|家|名|列|行|点|支|辆|位|台|部|本|张|層|层|年级|樓|楼"
UNIT_PATTERN = "|".join(re.escape(key) + (r"(?![A-Za-z])" if key[-1:].isascii() and key[-1:].isalpha()
                                           else "") for key in sorted(UNIT, key=len, reverse=True))
MEASURE = rf"(?:{UNIT_PATTERN})"
CALENDAR_YEAR = r"(?:[0-9]{4}|[零〇○一二三四五六七八九]{4})"
CALENDAR_PART = rf"(?:[0-9]{{1,2}}|[{CN}]{{1,3}})"
JOINER = r"[-–—~〜～至到]"

DECIMAL_RE = re.compile(
    rf"(?:(?P<sign1>(?<![0-9{CN}])[+-]){SPACE})?(?:(?P<currency>{CURRENCIES}){SPACE})?"
    rf"(?:(?P<sign2>(?<![0-9{CN}])[+-]){SPACE})?(?P<number>{DIGITS})"
    rf"(?:{SPACE}(?P<scale>[kmb](?![A-Za-z])|万|亿|千(?!克)))?"
    rf"(?:{SPACE}(?P<unit>{MEASURE}))?", re.I,
)
FRACTION_RE = re.compile(
    rf"(?:百分之{SPACE}(?P<pct>{DIGITS})|(?P<den>{DIGITS}){SPACE}分之{SPACE}(?P<num>{DIGITS})|"
    rf"(?P<half>一半)|(?P<tenth>{DIGITS}){SPACE}成(?P<extra>[一二两三四五六七八九半])?)"
)
DATE_ISO_RE = re.compile(r"(?<![0-9])([0-9]{4})([-/\.])([0-9]{1,2})\2([0-9]{1,2})(?![0-9])")
DATE_ISO_MONTH_RE = re.compile(r"(?<![0-9])([0-9]{4})[-/]([0-9]{1,2})(?![0-9]|[-/][0-9])")
DATE_CN_RE = re.compile(
    rf"(?<![0-9{CN}])({CALENDAR_YEAR}){SPACE}年{SPACE}({CALENDAR_PART}){SPACE}月"
    rf"(?:{SPACE}({CALENDAR_PART}){SPACE}[日号號])?"
)
MONTH_DAY_RE = re.compile(rf"(?<![0-9{CN}])({CALENDAR_PART}){SPACE}月{SPACE}({CALENDAR_PART}){SPACE}[日号號]")
MONTH_RANGE_RE = re.compile(rf"(?<![0-9{CN}])({CALENDAR_PART}){SPACE}(?:月{SPACE})?{JOINER}{SPACE}({CALENDAR_PART}){SPACE}月")
QUARTER_RE = re.compile(r"(?<![A-Za-z0-9])Q\s*([1-4])(?![A-Za-z0-9])|第?([一二三四1234])\s*季度", re.I)
QUARTER_RANGE_RE = re.compile(rf"(?<![A-Za-z0-9])Q([1-4]){SPACE}{JOINER}{SPACE}Q([1-4])(?![A-Za-z0-9])", re.I)
DATE_SHORT_RE = re.compile(r"(?<![0-9/])([0-9]{1,2})/([0-9]{1,2})/([0-9]{2,4})(?![0-9/])")
LIST_PREFIX_RE = re.compile(rf"(?m)^\s*(?:[-*+]\s+)?(?:(?:[0-9]+[.)]\s+|[{CN}]+、)|[（(][{CN}0-9]+[）)](?=\s|[\u4e00-\u9fff]))")
PAGE_REF_RE = re.compile(rf"第{SPACE}{DIGITS}{SPACE}页|(?<![A-Za-z])(?:page|p\.)[ \t]*[0-9]+\b", re.I)
CLICK_MARK_RE = re.compile(r"〔[ \t]*点击[ \t]*[0-9]+[ \t]*〕")
COUNT_WORD_RE = re.compile(rf"{SPACE}(?:{CLASSIFIER})")

EN_SMALL = dict(zip("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(), range(20)))
EN_TENS = dict(zip("twenty thirty forty fifty sixty seventy eighty ninety".split(), range(20, 100, 10)))
EN_SCALE = {"hundred": 100, "thousand": 1000, "million": 10**6, "billion": 10**9, "dozen": 12}
EN_NUMBER = rf"(?:(?:{'|'.join(EN_TENS)})(?:[- ](?:{'|'.join(list(EN_SMALL)[1:10])}))?|{'|'.join(EN_SMALL)})"
EN_FACTOR = "|".join(EN_SCALE)
EN_WORD_RE = re.compile(
    rf"\b(?:(?P<fraction>(?:a|one|two|three)\s+(?:thirds?|quarters?)|(?:a\s+)?half)"
    rf"|(?P<words>{EN_NUMBER}|a|an)(?:[ \t]+(?P<factor>{EN_FACTOR}))?)\b"
    rf"(?:[ \t]*(?P<unit>percentage points?\b|per cent\b|percent\b|%))?", re.I,
)


@dataclass(frozen=True)
class Number:
    raw: str
    values: tuple[Decimal, ...]
    dimension: str
    quantum: Decimal | None
    start: int
    end: int
    approx: str = ""
    notation: str = ""
    unit: str = ""
    count: bool = False
    hinted_unit: str = ""

    @property
    def value(self):
        return self.values[0]


@dataclass(frozen=True)
class UnitHint:
    dimension: str
    scale: Decimal = Decimal(1)
    unit: str = ""


def decimal(text):
    text = text.translate(WIDTH)
    if text and text[0].isascii() and text[0].isdigit():
        result = Decimal(text.replace(",", "").replace(" ", ""))
        if not result.is_finite() or abs(result.adjusted()) > 100:
            raise InvalidOperation
        return result
    if all(c in CN_DIGITS for c in text):
        return Decimal("".join(str(CN_DIGITS[c]) for c in text))
    if "点" in text or "點" in text:
        whole, tail = re.split("[点點]", text, maxsplit=1)
        return decimal(whole) + Decimal("0." + "".join(str(CN_DIGITS[c]) for c in tail))
    for key in ("亿", "万"):
        if key in text:
            left, right = text.split(key, 1)
            return decimal(left or "一") * SCALE[key] + (decimal(right) if right else 0)
    total = current = 0
    for c in text:
        if c in CN_DIGITS:
            current = current * 10 + CN_DIGITS[c]
        else:
            total += (current or 1) * SMALL_UNITS[c]
            current = 0
    return Decimal(total + current)


UNIT_DECLARATION = rf"(?:[千万亿](?:{SPACE}{MEASURE})?|{MEASURE}|{CURRENCIES}|[kmb](?![A-Za-z]))"
UNIT_LABEL_RE = re.compile(
    rf"[(\[【]\s*(?P<bracket>{UNIT_DECLARATION})\s*[)\]】]|"
    rf"(?:单位|單位)\s*:\s*(?P<declared>{UNIT_DECLARATION})(?![A-Za-z0-9])", re.I,
)
UNIT_TAIL_RE = re.compile(r"(个百分点|百分点|%|万(?:元|人|户|个)?|亿(?:元|人|户|个)?|"
                          r"分钟|分鐘|小时|小時|秒钟|秒|千元|元|¥|￥|公斤|千克|吨|噸)$")
UNIT_VALUE_BEFORE_RE = re.compile(rf"[0-9{CN}]\s*$")


def parse_unit(text):
    unit_text = re.sub(r"\s+", "", text.lower()) if text.lower() not in UNIT else text.lower()
    if unit_text in UNIT:
        dimension, factor = UNIT[unit_text]
        return UnitHint(dimension, Decimal(factor), unit_text)
    if unit_text in CURRENCY_KIND:
        return UnitHint(CURRENCY_KIND[unit_text], unit=unit_text)
    if unit_text in SCALE and unit_text:
        return UnitHint("scalar", Decimal(SCALE[unit_text]), unit_text)
    if unit_text[0] in {"千", "万", "亿"}:
        scale, remainder = unit_text[0], unit_text[1:]
        if remainder in UNIT:
            dimension, factor = UNIT[remainder]
            return UnitHint(dimension, Decimal(factor) * SCALE[scale], unit_text)
        if remainder in {"人", "户", "个"}:
            return UnitHint("scalar", Decimal(SCALE[scale]), scale)
    return None


def unit_hint(text):
    normalized = text.translate(WIDTH).strip()
    hints = [hint for match in UNIT_LABEL_RE.finditer(normalized)
             if (hint := parse_unit(match.group("bracket") or match.group("declared"))) is not None]
    if hints:
        return hints[0] if len({(hint.dimension, hint.scale) for hint in hints}) == 1 else None
    match = UNIT_TAIL_RE.search(normalized)
    if match and not UNIT_VALUE_BEFORE_RE.search(normalized[:match.start()]):
        return parse_unit(match.group())
    return None


def same_hinted_writing(first, second):
    """核对分别写数字和单位的值，保留有效数字的原写法。"""
    if not (first.hinted_unit or second.hinted_unit):
        return False
    if (first.dimension, first.values, first.quantum, first.approx) != (
        second.dimension, second.values, second.quantum, second.approx
    ):
        return False

    def tokens(number):
        match = DECIMAL_RE.search(number.raw.translate(WIDTH))
        if match is None or number.notation:
            return None
        left, right = match.span("number")
        sign = match.group("sign1") or match.group("sign2") or ""
        unit = number.hinted_unit or "".join(match.group(key) or "" for key in ("currency", "scale", "unit"))
        return sign + number.raw[left:right], unit.lower()

    a, b = tokens(first), tokens(second)
    return a is not None and a == b


def read_date(match, kind):
    groups = match.groups()
    if kind == "date":
        if len(groups) == 4:
            period = (groups[0], groups[2], groups[3])
        else:
            period = tuple(group for group in groups if group is not None)
        if len(period) == 3 and DATE_SHORT_RE.fullmatch(match.group()):
            month, day, year = map(decimal, groups)
            year += (2000 if year < 70 else 1900) if year < 100 else 0
            result = (year, month, day)
        else:
            result = tuple(decimal(n) for n in period)
        if not 1 <= result[1] <= 12 or len(result) == 3 and not 1 <= result[2] <= 31:
            return None
        return result, kind if len(result) == 3 else "date-month"
    if kind == "quarter":
        return (decimal(next(group for group in groups if group is not None)),), kind
    result = tuple(decimal(n) for n in groups)
    if kind == "month-day" and (not 1 <= result[0] <= 12 or not 1 <= result[1] <= 31):
        return None
    if kind == "month-range" and any(not 1 <= n <= 12 for n in result):
        return None
    return result, kind


def read_fraction(match, text):
    if match.group("pct"):
        n = decimal(match.group("pct"))
        return n, Decimal(1).scaleb(n.as_tuple().exponent), "百分之", "%"
    if match.group("den"):
        denominator = decimal(match.group("den"))
        if denominator == 0:
            return None
        return 100 * decimal(match.group("num")) / denominator, None, "分数", "%"
    if match.group("half"):
        return Decimal(50), None, "分数", "%"
    # 「30 成交」中的「成」是动词的一部分。
    if text[match.end():].startswith(("交", "功", "为", "本", "员", "绩", "果", "长", "立")):
        return None
    n = 10 * decimal(match.group("tenth"))
    extra = match.group("extra")
    if extra:
        n += 5 if extra == "半" else decimal(extra)
    return n, Decimal(1 if extra else 10), "成", "%"


def is_chinese_quantity(text, match, notation, has_unit):
    start, end = match.span()
    token = match.group("number")
    before, after = text[:start], text[end:]
    if not notation and not match.group("unit") and not match.group("scale"):
        if len(token) == 1:
            if re.match(r"(?:样|起|直|致|切|定|次性|旦|律|套话|般|共|半天)", after):
                return False
            if before.endswith(("周", "星期", "礼拜")):
                return False
            if not COUNT_WORD_RE.match(after):
                standalone = re.search(r"(?:^|[（(、，,：:=→–—\s])\s*$", before) and not re.match(
                    r"\s*[\u4e00-\u9fff]", after
                )
                connective = before.endswith(("从", "到", "至", "等于", "为")) or after.startswith(
                    ("左右", "以上", "以下", " →", "→")
                )
                if not standalone and not connective:
                    return False
    if token in {"万一", "千万", "百十", "一一"} and not has_unit and not COUNT_WORD_RE.match(after):
        return False
    if token == "一" and before.endswith(("这", "那", "每", "同", "唯", "统", "进而")):
        return False
    return True


def read_simple(match, text, hint, has_approx):
    unit_text = (match.group("unit") or "").lower()
    scale_text = (match.group("scale") or "").lower()
    if match.group("number")[0] in CN and not is_chinese_quantity(
        text, match, "约数" if has_approx else "", bool(unit_text or scale_text or match.group("currency"))
    ):
        return None
    n = decimal(match.group("number"))
    minus = next((match.start(key) for key in ("sign1", "sign2") if match.group(key) == "-"), None)
    if minus is not None and not re.search(rf"[0-9{CN}%月天年]\s+$", text[max(0, minus - 8):minus]):
        n = -n
    dimension, factor = UNIT.get(unit_text, ("scalar", 1))
    if unit_text == "年":
        next_char = text[match.end():match.end() + 1]
        if next_char == "级":
            dimension, unit_text = "scalar", ""
        elif abs(n) < 100:
            dimension = "years"
    if unit_text == "月" and abs(n) > 12:
        dimension = "months"
    if match.group("currency"):
        dimension = CURRENCY_KIND[match.group("currency").lower()]
    elif not unit_text and not scale_text and hint:
        dimension, factor = hint.dimension, hint.scale
    multiplier = Decimal(factor) * SCALE[scale_text]
    # 只写了「万」或「k」也保留原样和显示精度。
    return n * multiplier, Decimal(1).scaleb(n.as_tuple().exponent) * multiplier, dimension, unit_text


def read_english(match, hint):
    fraction = match.group("fraction")
    unit_text = (match.group("unit") or "").lower()
    if fraction:
        words = fraction.lower().split()
        numerator = EN_SMALL.get(words[0], 1)
        denominator = 2 if words[-1] == "half" else 3 if words[-1].startswith("third") else 4
        return Decimal(100 * numerator) / denominator, None, "percent", "%", "分数"
    words = match.group("words").lower()
    factor = match.group("factor")
    if not factor and words in {"a", "an"}:
        return None
    n = sum(EN_SMALL.get(word, EN_TENS.get(word, 1)) for word in re.split("[- ]", words))
    scale = EN_SCALE[factor.lower()] if factor else 1
    dimension, multiplier = UNIT.get(unit_text, ("scalar", 1))
    if not unit_text and hint:
        dimension, multiplier = hint.dimension, hint.scale
    return Decimal(n * scale * multiplier), Decimal(scale * multiplier), dimension, unit_text, "英文"


APPROX_BEFORE_RE = re.compile(rf"({APPROX_PREFIX}){SPACE}$")
APPROX_AFTER_RE = re.compile(rf"{SPACE}({APPROX_SUFFIX})(?!少|数|数点|余下|多年|多项年度|多云|多方|多次核对)")
STRUCTURED = ((DATE_ISO_RE, "date"), (DATE_CN_RE, "date"), (DATE_SHORT_RE, "date"), (DATE_ISO_MONTH_RE, "date"),
              (MONTH_DAY_RE, "month-day"), (MONTH_RANGE_RE, "month-range"),
              (QUARTER_RANGE_RE, "quarter-range"), (QUARTER_RE, "quarter"))


def span(text, start, end):
    prefix = APPROX_BEFORE_RE.search(text, max(0, start - 12), start)
    suffix = APPROX_AFTER_RE.match(text, end)
    left = prefix.start() if prefix else start
    right = suffix.end() if suffix else end
    qualifier = " ".join(item.group(1) for item in (prefix, suffix) if item)
    return left, right, qualifier


def extract_numbers(text, hint=None):
    normalized = text.translate(WIDTH)
    ignore = [m.span() for pattern in (LIST_PREFIX_RE, PAGE_REF_RE, CLICK_MARK_RE)
              for m in pattern.finditer(normalized)]
    found = []
    blocked = bytearray(len(text))
    for start, end in ignore:
        blocked[start:end] = b"\1" * (end - start)

    patterns = STRUCTURED + ((FRACTION_RE, "fraction"), (DECIMAL_RE, "decimal"), (EN_WORD_RE, "english"))
    for pattern, kind in patterns:
        for match in pattern.finditer(normalized):
            start, end = match.span()
            if any(blocked[start:end]):
                continue
            if kind == "decimal" and match.group("sign1") == "-" and re.search(
                rf"[0-9{CN}%月天年]\s+$", normalized[max(0, start - 8):start]
            ):
                start = match.start("number")
            left, right, approx = span(normalized, start, end)
            quantum = unit_text = None
            notation = ""
            hinted_unit = ""
            try:
                if kind == "decimal":
                    result = read_simple(match, normalized, hint, bool(approx))
                    if not result:
                        continue
                    n, quantum, dimension, unit_text = result
                    if hint and not any(match.group(key) for key in ("currency", "scale", "unit")):
                        hinted_unit = hint.unit
                    values = (n,)
                elif kind == "fraction":
                    result = read_fraction(match, normalized)
                    if not result:
                        continue
                    n, quantum, notation, unit_text = result
                    values, dimension = (n,), "percent"
                elif kind == "english":
                    result = read_english(match, hint)
                    if not result:
                        continue
                    n, quantum, dimension, unit_text, notation = result
                    values = (n,)
                else:
                    result = read_date(match, kind)
                    if not result:
                        continue
                    values, dimension = result
            except (InvalidOperation, KeyError, ValueError):
                continue
            # PDF 软换行可以拆开一个数字表达，报告仍保留原句。
            if any(blocked[left:start]):
                left = start
            if any(blocked[end:right]):
                right = end
            count_word = COUNT_WORD_RE.match(normalized, right)
            count = (dimension in {"scalar", "count"} and len(values) == 1
                     and values[0] >= 0 and values[0] == values[0].to_integral_value()
                     and (count_word is not None or dimension == "count"))
            found.append(Number(text[left:right], values, dimension, quantum, left, right, approx,
                                notation, unit_text or hinted_unit, count, hinted_unit))
            blocked[left:right] = b"\1" * (right - left)
    return sorted(found, key=lambda item: item.start)
