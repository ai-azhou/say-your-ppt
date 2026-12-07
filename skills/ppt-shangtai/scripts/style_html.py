"""Consume the HTML style-pack contract using the shared presentation defaults."""

import re

from _deck import InputError, read_json
from _style import Style, _positive


COLOR = re.compile(r'^[A-Fa-f0-9]{6}$')


def colors_in(value):
    if isinstance(value, dict):
        for item in value.values():
            yield from colors_in(item)
    elif isinstance(value, list):
        for item in value:
            yield from colors_in(item)
    elif isinstance(value, str) and COLOR.fullmatch(value.lstrip('#')):
        yield value.lstrip('#').upper()


class HtmlStyle(Style):
    def __init__(self, directory):
        self.directory = directory
        self.data = read_json(directory / 'style.json')
        try:
            if self.data['schema'] not in {'style-pack/0.1', 'style-pack/0.2', 'style-pack/0.3'}:
                raise InputError('style.json 的 schema 应为 style-pack/0.1、0.2 或 0.3')
            raw = self.data['color']
            for role in ('bg', 'text_1', 'accent'):
                if not isinstance(raw[role], str) or not COLOR.fullmatch(raw[role]):
                    raise InputError(f'color.{role} 应为六位十六进制颜色')
            if not isinstance(raw['data'], list) or not raw['data'] or len(list(colors_in(raw['data']))) != len(raw['data']):
                raise InputError('color.data 应为非空的颜色数组')
            self.accepted_colors = set(colors_in(raw)) | set(colors_in(self.data.get('color_adjusted', {})))
            bg, text, accent = (raw[key].upper() for key in ('bg', 'text_1', 'accent'))
            fallbacks = {'bg_alt': bg, 'surface': bg, 'text_2': text, 'text_3': text, 'title': text,
                         'rule': text, 'hair': 'D3D3D3', 'accent_soft': bg, 'on_accent': 'FFFFFF'}
            self.colors = {**fallbacks, **{key: value.upper() for key, value in raw.items() if isinstance(value, str)},
                           'data': [value.upper() for value in raw['data']]}
            self.colors.update({f'data_{i}': ink for i, ink in enumerate(self.colors['data'], 1)})
            self.fonts = self.data['font']
            for role in ('title', 'body', 'number', 'label'):
                for script in ('latin', 'ea'):
                    value = self.fonts[role][script]
                    if not isinstance(value, str) or not value.strip():
                        raise InputError(f'font.{role}.{script} 应填写字体名')
            self.font_pairs = sorted({(font['latin'], font['ea']) for font in self.fonts.values()
                                      if isinstance(font, dict) and all(isinstance(font.get(key), str)
                                                                       and font[key].strip() for key in ('latin', 'ea'))})
            ea_fonts = {ea for _, ea in self.font_pairs}
            for font in self.fonts.values():
                if not isinstance(font, dict) or not isinstance(font.get('fallback'), dict):
                    continue
                ea_fonts.update(face['ea'] for face in font['fallback'].values()
                                if isinstance(face, dict) and isinstance(face.get('ea'), str) and face['ea'].strip())
            self.ea_fonts = sorted(ea_fonts)
            self.sizes = {role: _positive(value, f'size_pt.{role}') for role, value in self.data['size_pt'].items()
                          if isinstance(value, (int, float))}
            self.floors = {role: _positive(value, f'floor_pt.{role}') for role, value in self.data.get('floor_pt', {}).items()}
            page = self.data['page']
            self.width, self.height = (_positive(page[key], f'page.{key}') for key in ('width_in', 'height_in'))
            margins = page['safe_margin_in']
            if isinstance(margins, dict):
                margins = [margins[name] for name in ('left', 'top', 'right', 'bottom')]
            if len(margins) != 4:
                raise InputError('page.safe_margin_in 应为左、上、右、下四项')
            self.margins = tuple(_positive(m, 'page.safe_margin_in', allow_zero=True) for m in margins)
            motion = self.data.get('motion', {})
            allowed = ['appear' if name == '出现' else 'color' if name == '字变色' else name
                       for name in motion.get('allowed', ['appear', 'fade', 'color'])]
            self.effects = self._effect_names(allowed) - self._effect_names(motion.get('not_allowed', []))
            self.limits = self.data.get('limits') or {}
            self.chart = self.data.get('chart') or {}
            if not isinstance(self.chart, dict):
                raise InputError('style.json 的 chart 应为对象')
        except (KeyError, TypeError, AttributeError) as exc:
            raise InputError(f'style.json 缺少有效的字段 {exc}') from exc
