"""The three native PowerPoint effects used by the stage variant."""

from dataclasses import dataclass
from itertools import count

from lxml import etree
from pptx.shapes.base import BaseShape

from _deck import InputError
from _inspect import Colors
from _package import A, NS, P, node, tag, text_runs


APPEAR_MS = 1
FADE_MS = 320
COLOR_MS = 260


@dataclass(frozen=True)
class Effect:
    shape: BaseShape
    kind: str
    delay: int = 0
    color: str | None = None
    span: tuple[int, int] | None = None


def _resolve(elements, name, slide):
    if name not in elements:
        names = "、".join(sorted(key for key in elements if isinstance(key, str))) or "无"
        raise InputError(f"动画目标「{name}」不存在，本页可用元素：{names}")
    shapes = elements[name]
    if isinstance(shapes, BaseShape):
        shapes = (shapes,)
    if (not isinstance(shapes, (tuple, list)) or not shapes
            or any(not isinstance(shape, BaseShape) or shape.part is not slide.part for shape in shapes)):
        raise InputError(f"动画目标「{name}」应指向这一页的一个或多个原生形状")
    return shapes


def _ink_spans(shape, ctx, colors):
    runs = []
    for paragraph, run, _, span in text_runs(shape.text_frame):
        fill = run.find("a:rPr/a:solidFill/*", NS)
        if fill is None:
            fill = paragraph._p.find("a:pPr/a:defRPr/a:solidFill/*", NS)
        ink = colors.color(fill, ctx.background)
        ink = ink if isinstance(ink, str) else ctx.palette["text_1"]
        if runs and runs[-1][1] == ink and runs[-1][0][1] + 1 == span[0]:
            start = runs[-1][0][0]
            runs[-1] = ((start, span[1]), ink)
        else:
            runs.append((span, ink))
    paints = {color for _, color in runs}
    return [(None, next(iter(paints)))] if len(paints) == 1 else runs


def animation_plan(ctx, page, elements):
    """Resolve the click groups and add same-click highlight and restore effects."""
    steps = page.get("clicks", [])
    allowed = ctx.style.effects
    if ctx.variant == "stage" and steps and not allowed & {"appear", "fade"}:
        raise InputError("风格包未允许出现或淡入，请改 clicks 或选择支持入场的风格包")
    accent = ctx.palette["accent"]
    emphasize = ctx.allow_emphasis and page.get("emphasis", False) and "color" in allowed and ctx.variant == "stage"
    colors = Colors(ctx.slide) if emphasize and steps else None
    groups = []
    seen = set()
    previous = []
    for step in steps:
        effects = []
        for name in step:
            for shape in _resolve(elements, name, ctx.slide):
                if shape.shape_id in seen:
                    raise InputError(f"动画目标「{name}」包含已安排出现的形状「{shape.name}」")
                seen.add(shape.shape_id)
                prefer = "fade" if shape.has_text_frame else "appear"
                entrance = prefer if prefer in allowed else "appear" if "appear" in allowed else "fade"
                effects.append(Effect(shape, entrance))
        if emphasize:
            current, restores = [], []
            for effect in effects:
                shape = effect.shape
                if shape.has_text_frame and shape.text_frame.text.strip():
                    for span, original in _ink_spans(shape, ctx, colors):
                        if original != accent:
                            delay = FADE_MS if effect.kind == "fade" else 0
                            current.append(Effect(shape, "color", delay, accent, span))
                            restores.append(Effect(shape, "color", color=original, span=span))
            effects.extend(previous)
            effects.extend(current)
            previous = restores
        groups.append(effects)
    return groups


def add_fade(slide):
    transition = etree.Element(tag(P, "transition"), spd="fast", advClick="1")
    node(transition, P, "fade")
    slide._element.insert_element_before(transition, "p:timing", "p:extLst")


def _target(parent, shape_id, span):
    shape = node(node(parent, P, "tgtEl"), P, "spTgt", spid=shape_id)
    if span is not None:
        node(node(shape, P, "txEl"), P, "charRg", st=span[0], end=span[1])


def _start(parent, delay):
    node(node(parent, P, "stCondLst"), P, "cond", delay=delay)


def _time(parent, ids, **attributes):
    return node(parent, P, "cTn", id=next(ids), **attributes)


def _group(parent, ids, delay):
    timing = _time(node(parent, P, "par"), ids, fill="hold")
    _start(timing, delay)
    return node(timing, P, "childTnLst")


def _behavior(effect, timing, ids, name, duration):
    shape_id = effect.shape.shape_id
    attributes = {}
    if name == "animEffect":
        attributes = {"transition": "in", "filter": "fade"}
    elif name == "animClr":
        attributes = {"clrSpc": "rgb"}
    animation = node(timing, P, name, **attributes)
    behavior = node(animation, P, "cBhvr", **({"override": "childStyle"} if name == "animClr" else {}))
    clock = _time(behavior, ids, dur=duration, fill="hold")
    if name == "set":
        _start(clock, 0)
    _target(behavior, shape_id, effect.span)
    if name != "animEffect":
        attribute = node(node(behavior, P, "attrNameLst"), P, "attrName")
        attribute.text = "style.color" if name == "animClr" else "style.visibility"
        target = node(animation, P, "to")
        if name == "animClr":
            node(target, A, "srgbClr", val=effect.color)
        else:
            node(target, P, "strVal", val="visible")


def add_timing(slide, groups):
    if not groups:
        return
    ids = count(1)
    timing = etree.Element(tag(P, "timing"))
    tree = node(timing, P, "tnLst")
    root = _time(node(tree, P, "par"), ids, dur="indefinite", restart="never", nodeType="tmRoot")
    sequence = node(node(root, P, "childTnLst"), P, "seq", concurrent=1, nextAc="seek")
    main = _time(sequence, ids, dur="indefinite", nodeType="mainSeq")
    children = node(main, P, "childTnLst")

    build = []
    next_group = {}
    for group in groups:
        step = _group(_group(children, ids, "indefinite"), ids, 0)
        for index, effect in enumerate(group):
            shape = effect.shape
            preset_id = {"appear": 1, "fade": 10, "color": 3}[effect.kind]
            preset_class = "emph" if effect.kind == "color" else "entr"
            group_id = next_group.get(shape.shape_id, 0)
            next_group[shape.shape_id] = group_id + 1
            time = _time(node(step, P, "par"), ids, presetClass=preset_class, presetID=preset_id,
                         presetSubtype=0, fill="hold", grpId=group_id,
                         nodeType="clickEffect" if index == 0 else "withEffect")
            _start(time, effect.delay)
            fx = node(time, P, "childTnLst")
            if effect.kind == "color":
                _behavior(effect, fx, ids, "animClr", COLOR_MS)
            else:
                _behavior(effect, fx, ids, "set", APPEAR_MS)
                if effect.kind == "fade":
                    _behavior(effect, fx, ids, "animEffect", FADE_MS)
            if shape.has_text_frame:
                build.append((shape.shape_id, group_id))
    for element, event in (("prevCondLst", "onPrev"), ("nextCondLst", "onNext")):
        condition = node(node(sequence, P, element), P, "cond", evt=event, delay=0)
        node(node(condition, P, "tgtEl"), P, "sldTgt")
    if build:
        build_list = node(timing, P, "bldLst")
        for spid, group in build:
            node(build_list, P, "bldP", spid=spid, grpId=group, animBg=1)
    slide._element.insert_element_before(timing, "p:extLst")
