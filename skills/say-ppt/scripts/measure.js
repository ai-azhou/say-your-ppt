(() => {
  const layers = ['bg', 'decor', 'frame', 'content'];
  const keep = new Set(['display', 'title', 'number', 'number-hero', 'label']);
  const roles = new Set([...keep, 'subtitle', 'body', 'caption', 'footnote', 'quote']);
  const sides = ['Top', 'Right', 'Bottom', 'Left'];
  const segmenter = new Intl.Segmenter(undefined, { granularity: 'grapheme' });
  const cc = document.createElement('canvas').getContext('2d');
  const px = value => parseFloat(value) || 0;
  const round = value => Math.round(value * 1000) / 1000;
  const axisBox = (x, y, w, h) => [x, y, w, h].map(round);
  const rect = r => axisBox(r.x, r.y, r.width, r.height);
  const list = input => (input || '').trim().split(/\s+/).filter(Boolean);
  const owner = el => el.closest('[data-el]')?.dataset.el ?? null;
  const chartParent = el => el.parentElement?.closest('[data-native="chart"]');
  const layerOf = el => el.closest('[data-layer]')?.dataset.layer ?? 'bg';
  const faceParts = value => value.split(',').map(piece => piece.trim().replace(/^['"]|['"]$/g, ''));
  const fontPairs = window.__fontPairs.map(pair => pair.map(face => face.toLowerCase()));
  const eastAsianFaces = new Set(window.__eaFonts.map(face => face.toLowerCase()));
  const hanFace = /\p{Script=Han}|\b(?:cjk|chinese|han|sc|tc|cn|tw|hk|gb)\b|pingfang|yahei|simsun|simhei|fangsong|songti|kaiti|heiti/iu;
  const fontPair = value => {
    const faces = faceParts(value);
    const latin = faces[0];
    const west = latin.toLowerCase();
    const paired = new Set(fontPairs.filter(([name]) => name === west).map(([, east]) => east));
    const east = faces.find(face => paired.has(face.toLowerCase()))
      ?? faces.find(face => eastAsianFaces.has(face.toLowerCase()) || hanFace.test(face));
    return [latin, east ?? latin];
  };
  const parts = input => {
    let start = 0, depth = 0;
    const pieces = [];
    for (let i = 0; i < input.length; i++) {
      if (input[i] === '(') depth++;
      if (input[i] === ')') depth--;
      if (input[i] === ',' && !depth) { pieces.push(input.slice(start, i).trim()); start = i + 1; }
    }
    return [...pieces, input.slice(start).trim()];
  };

  function rgba(value) {
    if (!value || value === 'transparent') return { color: '000000', alpha: 0 };
    cc.fillStyle = '#000000';
    cc.fillStyle = value;
    const css = cc.fillStyle;
    if (/^#[0-9a-f]{6}$/i.test(css)) return { color: css.slice(1).toUpperCase(), alpha: 1 };
    const [r, g, b, a = 1] = css.match(/[.\d]+/g)?.map(Number) ?? [0, 0, 0];
    return { color: [r, g, b].map(v => Math.round(v).toString(16).padStart(2, '0')).join('').toUpperCase(), alpha: a };
  }

  function outerShadow(value) {
    if (value === 'none') return null;
    const color = value.match(/rgba?\([^)]*\)|#[a-f0-9]+/i)?.[0];
    const dims = value.replace(color ?? '', '').match(/-?[.\d]+px/g)?.map(px) ?? [];
    return { ...rgba(color || '#000000'), x: dims[0] || 0, y: dims[1] || 0, blur: dims[2] || 0,
      spread: dims[3] || 0, inset: value.includes('inset') };
  }

  function edges(s, kind) {
    return sides.map(side => kind === 'border'
      ? { ...rgba(s[`border${side}Color`]), width: px(s[`border${side}Width`]), dash: s[`border${side}Style`], side: side.toLowerCase() }
      : px(s[`${kind}${side}`]));
  }

  function rotation(s) {
    const matrix = new DOMMatrix(s.transform === 'none' ? undefined : s.transform);
    const extra = s.rotate === 'none' ? 0 : px(s.rotate.split(' ').at(-1));
    return Math.atan2(matrix.b, matrix.a) * 180 / Math.PI + extra;
  }

  function unsupported(el, s, error) {
    for (const [key, label] of [['backdropFilter', 'backdrop-filter'], ['maskImage', 'mask'],
      ['clipPath', 'clip-path'], ['perspective', 'perspective'], ['translate', 'translate'], ['scale', 'scale']]) {
      if (s[key] && s[key] !== 'none') error(el, label, s[key]);
    }
    if (s.mixBlendMode !== 'normal') error(el, 'mix-blend-mode', s.mixBlendMode);
    if (s.transformStyle !== 'flat') error(el, 'transform-style', s.transformStyle);
    if (s.animationName !== 'none') error(el, 'animation', s.animationName);
    if (s.transitionDuration.split(',').some(v => px(v) !== 0) ||
        s.transitionDelay.split(',').some(v => px(v) !== 0)) error(el, 'transition', s.transition);
    if (s.filter !== 'none' && !(el.tagName === 'IMG' && ['grayscale(1)', 'grayscale(100%)'].includes(s.filter))) {
      error(el, 'filter', s.filter);
    }
    if (s.boxShadow !== 'none') {
      const sh = outerShadow(s.boxShadow);
      if (parts(s.boxShadow).length > 1 || sh.inset || sh.spread) error(el, 'box-shadow', s.boxShadow);
    }
    if (s.textShadow !== 'none') error(el, 'text-shadow', s.textShadow);
    if (s.backgroundImage !== 'none') {
      const g = s.backgroundImage.match(/^(linear|radial)-gradient\((.*)\)$/);
      if (g && parts(s.backgroundImage).length === 1) {
        const stops = parts(g[2]).filter(piece => /^(rgb|hsl)a?\(|^#[0-9a-f]|^transparent\b/i.test(piece));
        if (stops.length < 2 || stops.length > 4) error(el, 'background-image', s.backgroundImage);
      } else {
        error(el, 'background-image', s.backgroundImage);
      }
    }
    const transforms = el.computedStyleMap?.().get('transform');
    if (s.transform !== 'none' && (!transforms || ![...transforms].every(t => t instanceof CSSRotate && t.is2D))) {
      error(el, 'transform', transforms?.toString() || s.transform);
    }
    if (s.rotate !== 'none' && !/^(?:z )?-?[.\d]+deg$/.test(s.rotate)) error(el, 'rotate', s.rotate);
    for (const pseudo of ['::before', '::after']) {
      const { content } = getComputedStyle(el, pseudo);
      if (content !== 'normal' && content !== 'none') error(el, `${pseudo} content`, content);
    }
    const radius = ['TopLeft', 'TopRight', 'BottomRight', 'BottomLeft'].map(x => s[`border${x}Radius`]);
    if (new Set(radius).size !== 1 || !/^[-.\d]+(?:px|%)$/.test(radius[0])) error(el, 'border-radius', radius.join(' / '));
    if (s.visibility === 'hidden' || s.display === 'none') return;
    for (const b of edges(s, 'border')) {
      if (b.width && !['solid', 'dashed', 'dotted'].includes(b.dash)) error(el, `border-${b.side}`, b.dash);
    }
  }

  function measure() {
    const root = document.querySelector('main.slide');
    const page = root?.dataset.page || window.__pageId;
    const variant = document.body.dataset.variant;
    const problems = [];
    const error = (el, attribute, value) => problems.push({ page, el: owner(el) || el.id || el.tagName.toLowerCase(),
      attribute, value, severity: 'error', check: 'syntax' });
    if (!root) throw Error('找不到 main.slide');
    if (window.__pageId !== page) error(root, 'data-page', `应与文件名 ${window.__pageId} 相同`);
    for (const child of root.children) if (!layers.includes(child.dataset.layer)) error(child, 'data-layer', child.dataset.layer ?? '缺少');
    const all = [root, ...root.querySelectorAll('*:not(script)')].filter(el => !chartParent(el));
    const active = new Map();
    const rotated = new Map();
    const ids = new Set();
    for (const el of all) {
      const s = getComputedStyle(el);
      unsupported(el, s, error);
      if (el.dataset.el !== undefined) {
        const parent = el.parentElement?.closest('[data-el]')?.dataset.el;
        if (!el.dataset.el || ids.has(el.dataset.el) || (parent && !el.dataset.el.startsWith(parent + '.'))) {
          error(el, 'data-el', '为空、重复，或嵌套名不属于上层块');
        }
        ids.add(el.dataset.el);
      }
      if (el.dataset.show !== undefined && !['stage', 'handout'].includes(el.dataset.show)) error(el, 'data-show', el.dataset.show);
      if (el.dataset.underText !== undefined && layerOf(el) !== 'decor') error(el, 'data-under-text', '只用于 decor');
      if (el.dataset.native !== undefined && el.dataset.native !== 'chart') error(el, 'data-native', el.dataset.native);
      if (!el.getClientRects().length || s.visibility !== 'visible' || s.display === 'none') continue;
      active.set(el, { visual: rect(el.getBoundingClientRect()), order: active.size, z: Number(s.zIndex) || 0,
        position: s.position, stack: s.opacity !== '1' || s.transform !== 'none' || s.rotate !== 'none' ||
          s.isolation === 'isolate' || ['fixed', 'sticky'].includes(s.position) || s.zIndex !== 'auto' });
      const degrees = rotation(s);
      if (degrees) {
        rotated.set(el, { degrees, origin: s.transformOrigin.split(' ').map(px), restore: el.getAttribute('style') });
      }
    }
    for (const el of rotated.keys()) {
      el.style.setProperty('transform', 'none', 'important');
      el.style.setProperty('rotate', 'none', 'important');
    }
    for (const [el, data] of active) data.box = rect(el.getBoundingClientRect());
    const metricCache = new Map();
    const probe = document.createElement('div');
    probe.style.cssText = 'position:fixed;left:-99999px;top:0;white-space:pre;visibility:hidden;';
    document.body.append(probe);
    const elements = [];

    function depthOf(el) {
      let depth = 0;
      for (let p = el; p && p !== root; p = p.parentElement) depth++;
      return depth;
    }

    // Boxes are measured with rotation removed. `chain` lists each rotation that puts the element on the slide,
    // innermost first, as [origin x, origin y, degrees, depth of the rotated element], so checks can map any
    // measured box (ink, fit box) onto the slide.
    function transformation(el, bounds) {
      let [cx, cy] = [bounds[0] + bounds[2] / 2, bounds[1] + bounds[3] / 2];
      let rot = 0;
      const chain = [];
      for (let p = el; p && p !== root.parentElement; p = p.parentElement) {
        if (!rotated.has(p)) continue;
        const { degrees, origin } = rotated.get(p);
        const [ox, oy] = origin.map((v, i) => v + active.get(p).box[i]);
        const rad = degrees * Math.PI / 180;
        [cx, cy] = [ox + (cx - ox) * Math.cos(rad) - (cy - oy) * Math.sin(rad),
          oy + (cx - ox) * Math.sin(rad) + (cy - oy) * Math.cos(rad)];
        chain.push([round(ox), round(oy), round(degrees), depthOf(p)]);
        rot += degrees;
      }
      return { box: axisBox(cx - bounds[2] / 2, cy - bounds[3] / 2, bounds[2], bounds[3]), rot: round(rot), chain };
    }

    function cumulativeAlpha(el) {
      let alpha = 1;
      for (let p = el; p && p !== root.parentElement; p = p.parentElement) alpha *= Number(getComputedStyle(p).opacity);
      return round(alpha);
    }

    function stackKey(el, phase) {
      const path = [];
      for (let p = el; p && p !== root; p = p.parentElement) {
        const a = active.get(p);
        if (a && (a.stack || a.position !== 'static' || p === el)) {
          path.unshift(a.z < 0 ? 0 : a.z > 0 ? 3 : a.position !== 'static' || a.stack ? 2 : 1, a.z, a.order);
        }
        if (p.parentElement === root) break;
      }
      return [layers.indexOf(layerOf(el)), ...path, -1, phase];
    }

    const sourceNodes = new WeakMap();
    function base(el, kind, j, bounds = active.get(el).box) {
      const geometry = transformation(el, bounds);
      const output = { id: `e${active.get(el).order}-${j}`, kind, layer: layerOf(el), el: owner(el),
        field: el.dataset.field ?? null, ref: el.dataset.ref ?? null, part: el.closest('[data-part]')?.dataset.part ?? null,
        split: el.dataset.split ?? null, dom_order: active.get(el).order,
        area: el.closest('[data-area]')?.dataset.area ?? null, show: el.closest('[data-show]')?.dataset.show ?? null,
        role: el.dataset.role || 'body', fact: list(el.closest('[data-fact]')?.dataset.fact),
        box: geometry.box, visual_box: geometry.rot ? active.get(el).visual : geometry.box, z: 0,
        under_text: el.closest('[data-under-text]') !== null,
        style: { fill: null, alpha: cumulativeAlpha(el), line: null, radius: 0, shadow: null, rot: geometry.rot },
        stack: stackKey(el, j), rot_chain: geometry.chain.length ? geometry.chain : null,
      };
      sourceNodes.set(output, el);
      return output;
    }

    function paddingBox(bounds, padding) {
      const [x, y, w, h] = bounds, [t, r, b, l] = padding;
      return axisBox(x + l, y + t, Math.max(0, w - l - r), Math.max(0, h - t - b));
    }

    function paint(el, output, s, withLine = true) {
      const fill = rgba(s.backgroundColor);
      const borders = edges(s, 'border');
      const width = borders[0].width;
      const uniform = width > 0 && borders.every(b => b.width === width && b.color === borders[0].color &&
        b.alpha === borders[0].alpha && b.dash === borders[0].dash);
      const [x, y, w, h] = active.get(el).box;
      const radius = s.borderTopLeftRadius;
      const r = radius.endsWith('%') ? Math.min(w, h) * px(radius) / 100 : px(radius);
      if (radius.endsWith('%') && (radius !== '50%' || Math.abs(w - h) > 0.5)) error(el, 'border-radius', '百分数圆角只接受正方形的 50%');
      const gradient = s.backgroundImage === 'none' ? null : s.backgroundImage;
      Object.assign(output.style, { fill: fill.alpha ? fill.color : null, fill_alpha: fill.alpha,
        gradient, radius: round(Math.min(r, w / 2, h / 2)), ellipse: radius === '50%' && w === h,
        shadow: outerShadow(s.boxShadow), line: uniform && withLine ? borders[0] : null });
      if (withLine && !uniform && el.tagName !== 'TABLE') {
        const pts = [[x, y, x + w, y], [x + w, y, x + w, y + h], [x, y + h, x + w, y + h], [x, y, x, y + h]];
        borders.forEach((b, index) => {
          if (!b.width) return;
          const [x0, y0, x1, y1] = pts[index];
          const lineBox = axisBox(x0 - (index === 1 ? b.width : 0), y0 - (index === 2 ? b.width : 0),
            x1 - x0 || b.width, y1 - y0 || b.width);
          const line = base(el, 'line', 2 + index, lineBox);
          line.style.line = b;
          line.direction = index % 2 ? 'vertical' : 'horizontal';
          elements.push(line);
        });
      }
    }

    function runStyle(s, alpha) {
      const [latin, ea] = fontPair(s.fontFamily);
      const fill = rgba(s.webkitTextFillColor);
      const stroke = px(s.webkitTextStrokeWidth) ? { ...rgba(s.webkitTextStrokeColor), width: px(s.webkitTextStrokeWidth) } : null;
      return { latin, ea, size_px: px(s.fontSize), bold: ['bold', '700'].includes(s.fontWeight),
        italic: s.fontStyle === 'italic', color: fill.color, alpha: round(alpha * fill.alpha),
        cap: s.textTransform === 'uppercase', spc_px: px(s.letterSpacing), decoration: s.textDecorationLine, stroke };
    }

    function metrics(s, char) {
      const script = /[\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}\p{Script=Hangul}\u3000-\u303f\uff00-\uffef]/u.test(char) ? '汉' : 'H';
      const font = `${s.fontStyle} ${s.fontWeight} ${s.fontSize} ${s.fontFamily}`;
      const key = `${font}|${script}|${s.lineHeight}`;
      if (!metricCache.has(key)) {
        probe.style.font = font;
        probe.style.lineHeight = s.lineHeight;
        probe.replaceChildren(script);
        const marker = document.createElement('span');
        marker.style.cssText = 'display:inline-block;width:0;height:0;vertical-align:baseline;';
        probe.append(marker);
        const rng = document.createRange();
        rng.selectNodeContents(probe.firstChild);
        const span = rng.getBoundingClientRect(), markerY = marker.getBoundingClientRect().y;
        cc.font = font;
        const canvas = cc.measureText(script);
        metricCache.set(key, { range_ascent: markerY - span.y, line_ascent: markerY - probe.getBoundingClientRect().y,
          canvas_ascent: canvas.fontBoundingBoxAscent });
      }
      cc.font = font;
      return metricCache.get(key);
    }

    function text(el, output, bounds, marker = null) {
      const s = getComputedStyle(el);
      const fieldHost = el.closest('[data-field], [data-ref]');
      const field = fieldHost?.dataset.field;
      const ref = fieldHost?.dataset.ref;
      if (fieldHost?.dataset.auto !== undefined) output.auto = fieldHost.dataset.auto;
      const role = el.closest('[data-role]')?.dataset.role || 'body';
      const alpha = cumulativeAlpha(el);
      const vertical = s.writingMode === 'vertical-rl';
      const glyphs = [];
      const logical = [];
      const styles = new Map();
      const inheritedDecor = [];
      for (let p = el; p && p !== root; p = p.parentElement) inheritedDecor.push(getComputedStyle(p).textDecorationLine);
      const runFor = node => {
        const parent = node.parentElement;
        if (!styles.has(parent)) {
          const sp = getComputedStyle(parent);
          for (const [attr, value, allowed] of [['font-weight', sp.fontWeight, ['400', '700']],
            ['text-transform', sp.textTransform, ['none', 'uppercase']], ['font-style', sp.fontStyle, ['normal', 'italic']],
            ['writing-mode', sp.writingMode, ['horizontal-tb', 'vertical-rl']], ['direction', sp.direction, ['ltr']]]) {
            if (!allowed.includes(value)) error(parent, attr, value);
          }
          if (sp.lineHeight === 'normal') error(parent, 'line-height', 'normal');
          const value = runStyle(sp, cumulativeAlpha(parent));
          value.part = parent.closest('[data-part]')?.dataset.part ?? null;
          value.decoration = [...new Set([sp.textDecorationLine, ...inheritedDecor].flatMap(v => v.split(' ')))].filter(v => v !== 'none').join(' ');
          styles.set(parent, { sp, value, signature: JSON.stringify(value) });
        }
        return styles.get(parent);
      };
      let hardBreak = false;
      function walk(parent) {
        for (const node of parent.childNodes) {
          if (node.nodeType === Node.ELEMENT_NODE) {
            if (!active.has(node) || ['TABLE', 'LI', 'UL', 'OL'].includes(node.tagName) ||
                node.hasAttribute('data-field') || node.hasAttribute('data-ref') || node.hasAttribute('data-el')) continue;
            if (node.tagName === 'BR') { hardBreak = true; logical.push({ break: true }); }
            else walk(node);
            continue;
          }
          if (node.nodeType !== Node.TEXT_NODE) continue;
          const raw = node.nodeValue;
          if (!raw.length) continue;
          const range = document.createRange();
          for (const { index, segment } of segmenter.segment(raw)) {
            range.setStart(node, index);
            range.setEnd(node, index + segment.length);
            const b = range.getBoundingClientRect();
            const { sp, value, signature } = runFor(node);
            const preservesWhitespace = ['pre', 'pre-wrap', 'break-spaces'].includes(sp.whiteSpace);
            if (/^[\r\n]+$/.test(segment) && (preservesWhitespace || sp.whiteSpace === 'pre-line')) {
              hardBreak = true;
              logical.push({ break: true });
              continue;
            }
            if (!b.width || !b.height) {
              if (/^\s+$/.test(segment) && !preservesWhitespace && !logical.at(-1)?.break && logical.at(-1)?.char !== ' ') {
                logical.push({ char: ' ', value, signature });
              }
              continue;
            }
            const char = /^\s+$/u.test(segment) && segment !== '\u00a0' && !preservesWhitespace ? ' ' : segment;
            const metric = metrics(sp, char);
            const baseline = vertical ? b.right : b.y + metric.range_ascent;
            const ink = cc.measureText(value.cap ? char.toUpperCase() : char);
            const inkBox = vertical ? rect(b) : axisBox(b.x - ink.actualBoundingBoxLeft,
              baseline - ink.actualBoundingBoxAscent, ink.actualBoundingBoxLeft + ink.actualBoundingBoxRight,
              ink.actualBoundingBoxAscent + ink.actualBoundingBoxDescent);
            const item = { char, value, signature, box: rect(b), ink: inkBox,
              baseline: round(baseline), lineTop: round(baseline - metric.line_ascent),
              lineBottom: round(baseline - metric.line_ascent + px(sp.lineHeight)), hardBreak };
            glyphs.push(item);
            if (!(char === ' ' && !preservesWhitespace && (logical.at(-1)?.char === ' ' || logical.at(-1)?.break))) logical.push(item);
            hardBreak = false;
          }
        }
      }
      walk(el);
      if (!glyphs.some(g => g.char.trim())) return false;
      if (field === '' || ref === '') error(el, 'data-field/data-ref', '字段路径为空');
      if (!roles.has(role)) error(el, 'data-role', role);
      if (s.lineHeight === 'normal') error(el, 'line-height', 'normal');
      const groupRuns = chars => {
        const runs = [];
        for (const ch of chars) {
          if (ch.break) { runs.push({ break: true }); continue; }
          const last = runs.at(-1);
          if (last?._style === ch.signature) {
            last.text += ch.char;
            if (ch.box) last.box = union([last.box, ch.box].filter(Boolean));
            if (ch.ink?.[2] > 0 && ch.ink?.[3] > 0) last.ink = union([last.ink, ch.ink].filter(Boolean));
          } else {
            const run = { ...ch.value, text: ch.char, _style: ch.signature };
            if (ch.box) run.box = ch.box;
            if (ch.ink?.[2] > 0 && ch.ink?.[3] > 0) run.ink = ch.ink;
            runs.push(run);
          }
        }
        return runs.map(({ _style, ...run }) => run);
      };
      const byLine = [];
      for (const glyph of glyphs) {
        const previous = byLine.at(-1);
        if (!previous || glyph.hardBreak || Math.abs(previous[0].baseline - glyph.baseline) > 2) byLine.push([glyph]);
        else previous.push(glyph);
      }
      const trim = items => {
        let first = 0, last = items.length;
        while (first < last && items[first].char === ' ') first++;
        while (first < last && items[last - 1].char === ' ') last--;
        return items.slice(first, last);
      };
      const lines = byLine.map((values, i) => {
        const gs = trim(values);
        const lead = values.reduce((a, b) => a.value.size_px >= b.value.size_px ? a : b);
        const lineBox = union((gs.length ? gs : values).map(g => g.box));
        const strut = vertical ? null : metrics(s, lead.char);
        const top = Math.min(...values.map(g => g.lineTop), strut ? lead.baseline - strut.line_ascent : Infinity);
        const bottom = Math.max(...values.map(g => g.lineBottom), strut ? lead.baseline - strut.line_ascent + px(s.lineHeight) : -Infinity);
        return { y: round(top), bottom: round(bottom), baseline_px: lead.baseline, box: lineBox, hard_break: i > 0 && values[0].hardBreak,
          runs: groupRuns(gs) };
      });
      const inked = glyphs.filter(g => g.ink[2] > 0 && g.ink[3] > 0);
      const visibleInk = inked.map(g => g.ink);
      const beforeBaseline = inked.map(g => axisBox(g.ink[0], g.ink[1], g.ink[2], Math.max(0, g.baseline - g.ink[1])))
        .filter(box => box[3] > 0);
      const flow = union(lines.map(line => vertical ? line.box : axisBox(line.box[0], line.y, line.box[2], line.bottom - line.y)));
      let clipping = [];
      for (let p = el; active.has(p); p = p.parentElement) {
        const sp = getComputedStyle(p);
        if (!['visible', 'clip'].includes(sp.overflowX) || !['visible', 'clip'].includes(sp.overflowY) ||
            sp.overflowX === 'clip' || sp.overflowY === 'clip') {
          clipping.push({ box: active.get(p).box, x: sp.overflowX !== 'visible', y: sp.overflowY !== 'visible', root: p === root,
            depth: depthOf(p) });
        }
      }
      const align = { start: 'left', end: 'right', '-webkit-left': 'left', '-webkit-center': 'center', '-webkit-right': 'right' }[s.textAlign] || s.textAlign;
      if (layerOf(el) !== 'decor') el.setAttribute('data-h2p-hide-ink', '');
      Object.assign(output, { field: field ?? null, ref: ref ?? null, role,
        ink_box: visibleInk.length ? union(visibleInk) : flow,
        baseline_box: !vertical && beforeBaseline.length ? union(beforeBaseline) : null,
        flow_box: flow, fit_box: bounds, clipping,
        text: { align, keep_lines: el.closest('[data-keep-lines]') !== null || keep.has(role) ||
          ['nowrap', 'pre'].includes(s.whiteSpace) || (lines.length === 1 && layerOf(el) === 'frame'),
          line_px: px(s.lineHeight), vertical, lines, marker, runs: groupRuns(trim(logical)),
          source: trim(logical).map(v => v.break ? '\n' : v.char).join('') } });
      return true;
    }

    function union(boxes) {
      const left = Math.min(...boxes.map(b => b[0])), top = Math.min(...boxes.map(b => b[1]));
      return axisBox(left, top, Math.max(...boxes.map(b => b[0] + b[2])) - left,
        Math.max(...boxes.map(b => b[1] + b[3])) - top);
    }

    function table(el, output) {
      const rows = [...el.rows].filter(row => active.has(row));
      const first = rows[0];
      if (!first?.cells.length || rows.some(row => row.cells.length !== first.cells.length)) {
        error(el, 'table', '表格需要矩形行列'); return;
      }
      if (getComputedStyle(el).borderSpacing.split(' ').some(v => px(v)) && getComputedStyle(el).borderCollapse !== 'collapse') {
        error(el, 'border-spacing', '原生表格需要 0 或 border-collapse:collapse');
      }
      const cells = rows.map((row, i) => [...row.cells].map((cell, j) => {
        const s = getComputedStyle(cell);
        if (cell.rowSpan !== 1 || cell.colSpan !== 1 || !active.has(cell)) {
          error(cell, 'rowspan/colspan', 'v0 原生表格需要可见的单行单列格');
          return null;
        }
        const slot = base(cell, 'text', 1);
        const border = edges(s, 'border');
        const padding = edges(s, 'padding');
        const fit = paddingBox(active.get(cell).box, padding.map((v, k) => v + border[k].width / 2));
        slot.id = `${output.id}.r${i + 1}c${j + 1}`;
        text(cell, slot, fit);
        const backgrounds = [cell, row, row.parentElement, el].map(p => rgba(getComputedStyle(p).backgroundColor));
        const visible = backgrounds.find(fill => fill.alpha) || backgrounds[0];
        return { ...slot, fill: visible, border, padding, vertical_align: s.verticalAlign };
      }));
      const grid = union(rows.flatMap(row => [...row.cells].filter(cell => active.has(cell)).map(cell => active.get(cell).box)));
      output.table = { cells, grid_box: grid,
        col_widths: [...first.cells].map(cell => active.get(cell)?.box[2] || 0),
        row_heights: rows.map(row => active.get(row).box[3]) };
    }

    try {
      for (const [el, info] of active) {
        const tableOrChart = el.parentElement?.closest('table, [data-native="chart"]');
        if (tableOrChart) continue;
        const s = getComputedStyle(el);
        if (el.dataset.native === 'chart') {
          const output = base(el, 'chart', 0);
          output.chart_el = el.dataset.el ?? null;
          const payload = el.querySelector(':scope > script[type="application/json"]');
          try { output.chart = JSON.parse(payload?.textContent); }
          catch { error(el, 'data-native', '需要包含图表数据的 application/json'); }
          elements.push(output);
          continue;
        }
        if (el.tagName === 'TABLE') {
          const output = base(el, 'table', 0);
          table(el, output);
          elements.push(output);
          continue;
        }
        if (el.tagName === 'IMG') {
          const output = base(el, 'image', 0);
          paint(el, output, s);
          output.image = { src: el.currentSrc || el.src, natural: [el.naturalWidth, el.naturalHeight],
            fit: s.objectFit, position: s.objectPosition, grayscale: s.filter !== 'none' };
          if (!el.naturalWidth) error(el, 'src', `${output.image.src} 无法解码`);
          elements.push(output);
          continue;
        }
        const shape = base(el, 'shape', 0);
        paint(el, shape, s);
        if (shape.style.fill || shape.style.gradient || shape.style.shadow || shape.style.line) elements.push(shape);
        if (!['UL', 'OL'].includes(el.tagName) && (el.hasAttribute('data-field') || el.hasAttribute('data-ref') || el.tagName === 'LI' ||
            (!el.closest('[data-field], [data-ref]') && [...el.childNodes].some(n => n.nodeType === Node.TEXT_NODE && n.nodeValue.trim())))) {
          const inset = edges(s, 'padding').map((p, k) => p + edges(s, 'border')[k].width);
          const fit = paddingBox(info.box, inset);
          const output = base(el, 'text', 10, fit);
          let mark = null;
          if (el.tagName === 'LI' && s.listStyleType !== 'none') {
            const parent = el.parentElement;
            mark = parent.tagName === 'OL' ? { type: s.listStyleType, start: (+parent.start || 1) + [...parent.children].indexOf(el) }
              : { char: { circle: '◦', square: '▪' }[s.listStyleType] || '•' };
            mark.color = rgba(getComputedStyle(el, '::marker').color).color;
          }
          if (text(el, output, fit, mark)) elements.push(output);
        }
      }
    } finally {
      probe.remove();
      for (const [el, { restore }] of rotated) {
        if (restore === null) el.removeAttribute('style');
        else el.setAttribute('style', restore);
      }
    }

    const compare = (a, b) => {
      for (let i = 0; i < Math.min(a.length, b.length); i++) if (a[i] !== b[i]) return a[i] - b[i];
      return a.length - b.length;
    };
    const hasContent = new Set();
    for (const e of elements) {
      if (e.layer !== 'content' || !e.style.alpha) continue;
      if (e.kind === 'line' || (e.kind === 'shape' && !e.style.fill && !e.style.gradient)) continue;
      for (let node = sourceNodes.get(e).parentElement; node && node !== root; node = node.parentElement) {
        const parent = active.get(node)?.box;
        const [x, y, w, h] = e.visual_box;
        if (parent && w > 0 && h > 0 && x >= parent[0] - .5 && y >= parent[1] - .5 &&
            x + w <= parent[0] + parent[2] + .5 && y + h <= parent[1] + parent[3] + .5) hasContent.add(node);
      }
    }
    for (const e of elements) {
      if (e.layer === 'content' && e.kind === 'shape' && (e.style.fill || e.style.gradient) &&
          hasContent.has(sourceNodes.get(e))) e.panel = true;
    }
    elements.sort((a, b) => compare(a.stack, b.stack));
    const blocks = new Map();
    elements.forEach((e, i) => {
      e.z = i;
      delete e.stack;
      if (e.el) {
        if (!blocks.has(e.el)) blocks.set(e.el, []);
        blocks.get(e.el).push(e);
      }
    });
    const owners = [...active.keys()].filter(el => el.dataset.el !== undefined);
    for (const host of owners.reverse()) {
      const el = host.dataset.el;
      const members = (blocks.get(el) ?? []).sort((a, b) => a.z - b.z);
      if (!members.length) continue;
      const first = members[0], maxZ = Math.max(...members.map(m => m.end_z ?? m.z));
      const count = members.reduce((n, m) => n + (m.paint_count ?? 1), 0);
      if (maxZ - first.z + 1 !== count) {
        problems.push({ page, el, attribute: 'z-index', value: '一个组的画层被其他元素穿插', severity: 'error', check: 'syntax' });
      }
      const group = { id: 'g-' + el, kind: 'group', layer: first.layer, el, field: null, role: null,
        fact: [...new Set(members.flatMap(m => m.fact))], box: union(members.map(m => m.box)), z: first.z, end_z: maxZ,
        paint_count: count, area: host.closest('[data-area]')?.dataset.area ?? null,
        style: { fill: null, alpha: 1, line: null, radius: 0, shadow: null, rot: 0 }, children: members.map(e => e.id) };
      elements.push(group);
      const parent = host.parentElement?.closest('[data-el]')?.dataset.el;
      if (parent) {
        if (!blocks.has(parent)) blocks.set(parent, []);
        blocks.get(parent).push(group);
      }
    }
    const body = [...root.querySelectorAll('[data-area="body"]')].filter(el => active.has(el));
    if (body.length !== 1) error(root, 'data-area="body"', `需要且只能有一个可见正文区，找到 ${body.length} 个`);
    const title = [...root.querySelectorAll('[data-area="title"]')].filter(el => active.has(el));
    if (title.length > 1) error(root, 'data-area="title"', `找到 ${title.length} 个`);
    const footer = [...root.querySelectorAll('[data-area="footer"]')].filter(el => active.has(el));
    if (footer.length > 1) error(root, 'data-area="footer"', `找到 ${footer.length} 个`);
    if (footer[0] && layerOf(footer[0]) !== 'frame') error(footer[0], 'data-layer', '页脚区必须在 frame');
    const contentBox = body[0] ? active.get(body[0]).box : null;
    const blockBoxes = {};
    for (const [el, data] of active) {
      if (el.dataset.el === undefined) continue;
      const s = getComputedStyle(el);
      const b = edges(s, 'border');
      const inner = paddingBox(data.box, edges(s, 'padding').map((v, i) => v + b[i].width));
      blockBoxes[el.dataset.el] = { box: data.box, inner, show: el.closest('[data-show]')?.dataset.show ?? null };
    }
    for (const e of [...elements, ...elements.filter(e => e.kind === 'table').flatMap(e => e.table?.cells.flat().filter(Boolean) ?? [])]) {
      if (e.area === 'body' && contentBox) e.body_box = axisBox(e.box[0] - contentBox[0], e.box[1] - contentBox[1], e.box[2], e.box[3]);
    }
    const canvas = active.get(root)?.box;
    if (!canvas || canvas.some((v, i) => Math.abs(v - [0, 0, 1920, 1080][i]) > 0.1)) error(root, '画布', canvas);
    const rootStyle = getComputedStyle(root);
    const token = name => rootStyle.getPropertyValue(`--${name}`).trim();
    const tokens = {};
    for (const role of ['text-1', 'text-2', 'hair', 'accent', ...Array.from({ length: 10 }, (_, i) => `data-${i + 1}`)]) {
      const value = token(`c-${role}`);
      if (value) tokens[role] = rgba(value).color;
    }
    return { page, variant, content_box: contentBox, title_box: title[0] ? active.get(title[0]).box : null,
      footer_box: footer[0] ? active.get(footer[0]).box : null, blocks: blockBoxes, style_packs: window.__stylePacks || [],
      layout_tokens: { margins_px: ['left', 'top', 'right', 'bottom'].map(side => token(`m-${side}`) ? px(token(`m-${side}`)) : null),
        colors: tokens, body_faces: fontPair(token('f-body') || rootStyle.fontFamily),
        gutter_px: px(token('grid-gutter')), footer_gap_px: px(token('footer-gap') || token('grid-gutter')),
        chart_label_min_px: px(token('s-chart-label-min')),
        label_min_px: px(token(variant === 'stage' ? 's-label-min-stage' : 's-label-min')) },
      elements, problems, viewport: [innerWidth, innerHeight, devicePixelRatio],
      text_autospace: { explicit_supported: CSS.supports('text-autospace', 'ideograph-alpha ideograph-numeric'),
        normal_supported: CSS.supports('text-autospace', 'normal'), computed: rootStyle.getPropertyValue('text-autospace') },
      fonts: [...document.fonts].map(f => ({ family: f.family, weight: f.weight, style: f.style, status: f.status })),
      fonts_ready: document.fonts.status === 'loaded' };
  }

  window.__hideLayoutInk = () => {
    const style = document.createElement('style');
    style.textContent = '[data-h2p-hide-ink], [data-h2p-hide-ink] *, [data-h2p-hide-ink]::marker { -webkit-text-fill-color: transparent !important; -webkit-text-stroke-color: transparent !important; text-decoration-color: transparent !important; text-shadow: none !important; }';
    document.head.append(style);
    return true;
  };

  async function loadSystemYaHei() {
    if (window.__yaheiCSS == null) return null;
    if (!window.__yaheiCSS) return '未找到微软雅黑常规体和粗体';
    const authored = new Set(document.fonts);
    const style = document.createElement('style');
    style.textContent = window.__yaheiCSS;
    document.head.append(style);
    const faces = [...document.fonts].filter(face => !authored.has(face));
    const loaded = await Promise.allSettled(faces.map(face => face.load()));
    if (faces.length === 2 && loaded.every(result => result.status === 'fulfilled')) return null;
    style.remove();
    return '浏览器未能读取微软雅黑常规体和粗体';
  }

  async function publish() {
    let result;
    try {
      const yaheiFallback = await loadSystemYaHei();
      document.querySelector('main')?.getBoundingClientRect();
      await Promise.allSettled([...document.images].map(img => img.decode()));
      await document.fonts.ready;
      result = measure();
      if (yaheiFallback) result.yahei_fallback = yaheiFallback;
      if (window.__underlayOnly) window.__hideLayoutInk();
    } catch (e) { result = { fatal: String(e.stack || e), page: window.__pageId }; }
    const output = document.createElement('script');
    output.id = '__layout_json';
    output.type = 'application/x-layout+base64';
    const bytes = new TextEncoder().encode(JSON.stringify(result));
    let binary = '';
    for (let i = 0; i < bytes.length; i += 8192) binary += String.fromCharCode(...bytes.subarray(i, i + 8192));
    output.textContent = btoa(binary);
    document.head.append(output);
    window.__pageLayout = result;
  }
  if (document.readyState === 'complete') publish();
  else window.addEventListener('load', publish, { once: true });
})();
