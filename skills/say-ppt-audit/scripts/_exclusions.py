"""识别受限原话，并从可交付文字中去除命中的片段。"""

from collections import Counter, defaultdict
from hashlib import sha256
import re
from secrets import token_bytes


MARKERS = (
    "勿外传", "不外传", "请勿外传", "禁止外传", "保密", "机密", "不对外", "不对外公开",
    "仅限内部", "仅供内部", "内部资料", "内部使用", "仅限本组", "仅限本部门", "仅限本公司", "请勿转发",
)
INTERNAL = "内部"
INTERNAL_LABEL = re.compile(r"(?<=【)内部(?=】)|(?<=（)内部(?=）)|(?<=\[)内部(?=\])|(?<=\()内部(?=\))|^内部(?=[:：]|$)")
REDACTED = "〔已排除〕"
MIN_FRAGMENT = 8
FINGERPRINTS_FIELD = "exclusion_fingerprints"
SALT_BYTES = 16


def compact(text):
    return "".join(text.split())


class FragmentFingerprints:
    """供同一次体检的后续复核使用，报告里只保存盐和摘要。"""

    def __init__(self, salt=None, by_length=None, initial=()):
        self.salt = token_bytes(SALT_BYTES) if salt is None else salt
        self.by_length = {length: set(hashes) for length, hashes in (by_length or {}).items() if hashes}
        self.initial = set(initial)

    def digest(self, fragment):
        return sha256(self.salt + fragment.encode("utf-8")).hexdigest()

    def add_passages(self, passages, *, initial=False):
        for passage in passages:
            length = min(MIN_FRAGMENT, len(passage))
            self.by_length.setdefault(length, set()).update(
                self.digest(passage[i:i + length]) for i in range(len(passage) - length + 1)
            )
            if initial:
                self.initial.add(self.digest(passage))

    def covers(self, passages):
        return all(self.digest(passage) in self.initial for passage in passages)

    def internal_label_digest(self):
        # 自动识别的独立标签与用户明确禁写的同字词是两个范围。
        return sha256(self.salt + b"\0label\0" + INTERNAL.encode("utf-8")).hexdigest()

    def add_internal_label(self):
        self.by_length.setdefault(len(INTERNAL), set()).add(self.internal_label_digest())

    def has_internal_label(self):
        return self.internal_label_digest() in self.by_length.get(len(INTERNAL), ())

    def matches(self, fragment):
        hashes = self.by_length.get(len(fragment))
        return bool(hashes) and self.digest(fragment) in hashes

    def to_json(self):
        return {
            "salt": self.salt.hex(),
            "sha256": sorted(self.by_length.get(MIN_FRAGMENT, ())),
            "short_sha256": {str(length): sorted(hashes) for length, hashes in sorted(self.by_length.items())
                             if length < MIN_FRAGMENT},
            "initial_sha256": sorted(self.initial),
        }

    @classmethod
    def from_json(cls, data):
        error = "体检 JSON 的排除指纹格式不正确。"
        if not isinstance(data, dict):
            raise ValueError(error)
        salt, hashes = data.get("salt"), data.get("sha256")
        short, initial = data.get("short_sha256", {}), data.get("initial_sha256", [])

        def valid_hashes(values):
            return isinstance(values, list) and all(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value)
                                                    for value in values)

        lengths = {str(length) for length in range(1, MIN_FRAGMENT)}
        if (not isinstance(salt, str) or not re.fullmatch(rf"[0-9a-f]{{{2 * SALT_BYTES}}}", salt)
                or not valid_hashes(hashes) or not valid_hashes(initial) or not isinstance(short, dict)
                or any(length not in lengths or not valid_hashes(values) for length, values in short.items())):
            raise ValueError(error)
        by_length = {int(length): values for length, values in short.items()}
        by_length[MIN_FRAGMENT] = hashes
        return cls(bytes.fromhex(salt), by_length, initial)


class Phrases:
    """把去掉空白的命中位置映射回原文，合并相互重叠的片段。"""

    def __init__(self, phrases, *, fragments=False, fingerprints=None, internal_label=False):
        self.by_length = defaultdict(set)
        for phrase in phrases:
            if fragments and len(phrase) > MIN_FRAGMENT:
                self.by_length[MIN_FRAGMENT].update(
                    phrase[i:i + MIN_FRAGMENT] for i in range(len(phrase) - MIN_FRAGMENT + 1)
                )
            else:
                self.by_length[len(phrase)].add(phrase)
        self.fingerprints = fingerprints
        self.internal_label = internal_label or (fingerprints is not None and fingerprints.has_internal_label())
        lengths = set(self.by_length)
        if fingerprints is not None:
            lengths.update(fingerprints.by_length)
        if self.internal_label:
            lengths.add(len(INTERNAL))
        self.lengths = sorted(lengths, reverse=True)

    def __bool__(self):
        return bool(self.lengths)

    def spans(self, text):
        if not self.lengths:
            return []
        normalized = compact(text)
        labels = {match.start() for match in INTERNAL_LABEL.finditer(normalized)} if self.internal_label else set()
        found = []
        for start in range(len(normalized)):
            for length in self.lengths:
                end = start + length
                if length == 0 or end > len(normalized):
                    continue
                fragment = normalized[start:end]
                if (fragment not in self.by_length.get(length, ()) and not (length == len(INTERNAL) and start in labels)
                        and not (self.fingerprints is not None and self.fingerprints.matches(fragment))):
                    continue
                if found and start < found[-1][1]:
                    found[-1] = (found[-1][0], max(found[-1][1], end))
                else:
                    found.append((start, end))
                break
        if not found:
            return []
        positions = [i for i, char in enumerate(text) if not char.isspace()]
        return [(positions[start], positions[end - 1] + 1) for start, end in found]

    def redact(self, text):
        if REDACTED in text:
            parts = [self.redact(part) for part in text.split(REDACTED)]
            return REDACTED.join(part for part, _ in parts), sum(count for _, count in parts)
        spans = self.spans(text)
        if not spans:
            return text, 0
        parts, cursor = [], 0
        for start, end in spans:
            parts.extend((text[cursor:start], REDACTED))
            cursor = end
        parts.append(text[cursor:])
        return "".join(parts), len(spans)


class Exclusions:
    def __init__(self, file=None, *, automatic=True):
        self.file = file
        self.automatic = automatic
        lines = file.read_text(encoding="utf-8-sig").splitlines() if file else ()
        manual = {compact(line) for line in lines if line.strip() and not line.lstrip().startswith("#")}
        self.manual_count = len(manual)
        self.manual = Phrases(manual)
        self.passages = manual.copy()
        self.internal_label = False
        self.marked_by_file = Counter()
        self.numbers = set()

    def marked(self, text, *, cell=False):
        if not self.automatic:
            return False
        normalized = compact(text)
        return any(marker in normalized for marker in MARKERS) or (
            (cell or normalized != INTERNAL) and bool(INTERNAL_LABEL.search(normalized))
        )

    def omit(self, file, text, manual=None, *, cell=False, cells=()):
        if self.marked(text, cell=cell) or any(self.marked(value, cell=True) for value in cells):
            self.marked_by_file[file] += 1
            normalized = compact(text)
            if normalized == INTERNAL:
                self.internal_label = True
            else:
                self.passages.add(normalized)
            return True
        return bool(self.manual.spans(text)) if manual is None else manual

    def redactor(self, fingerprints=None):
        return Phrases(self.passages, fragments=True, fingerprints=fingerprints, internal_label=self.internal_label)

    def save_fingerprints(self, fingerprints, *, initial=False):
        fingerprints.add_passages(self.passages, initial=initial)
        if self.internal_label:
            fingerprints.add_internal_label()

    def stats(self):
        return {
            "manual": self.manual_count,
            "manual_file": self.file.name if self.file else None,
            "automatic": self.marked_by_file.total(),
            "automatic_by_file": [{"file": name, "count": count} for name, count in sorted(self.marked_by_file.items())],
            "fallback_replacements": 0,
        }
