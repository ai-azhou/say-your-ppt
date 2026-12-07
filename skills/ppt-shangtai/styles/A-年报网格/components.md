# 年报网格 A · 组件

每个组件写清：干什么用、HTML 片段、槽、怎么长、能放多少、接 deck/2 的哪种块和哪些字段、用到的固定字、模板写的用法、转 PPT 要注意什么。样式在 `style/components.css`，组件类名 `.c-<名字>`，共用文字样式 `.t-<名字>` 放在 CSS 开头。

页面里只摆组件、定位置；组件的样子不在页面里重新定义。坐标相对内容区（`.l-body`），栏位用 `--step`（一栏加一个栏距）换算。

## page-frame（`.c-page-frame`）

**干什么用**：页框：顶上粗黑线、书眉（章号、章名、组名）、右下页码（frame 层）

**接 deck/2**：用途「（页框，不接块）」；字段 `meta.report`、`meta.team`、`meta.chapters[章号].no / title`、`页码`

**槽**

| 槽 | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `rule` | 粗黑线 4.3 磅，左边距通到右边距 | — | — | — |
| `chapter-no` | 章号（等宽两位，Inter 粗） | 119.2 | 第 1 栏 | 9 |
| `chapter` | 章名；没有章号的页（目录）写报告名、顶到左边、加粗 | 1007.2 | 第 2 栏左边到第 8 栏右边（7 栏） | 45 |
| `team` | 组名，右对齐 | 563.2 | 第 9–12 栏（4 栏） | 25 |
| `page-no` | 两位页码，右对齐 | 119.2 | 第 12 栏 | 9 |

**怎么长**：每页一份；封面只有粗黑线；不长。

**能放多少**：最多 1 份，舒服的是 1 份。

**固定字**（`data-field="fixed"`，在 style.json 的 `fixed_text` 里）：「附」待核页书眉的章号位置（附页不属于哪一章）；「待核清单」待核页书眉的章名位置

**模板写的用法**：无

**转 PPT 要注意**：粗黑线是矩形，书眉和页码是 frame 层的单行文本框。页码用 data-auto="page-no"，占位写 01。

**样张**：p01.html、p02.html、p03.html、p04.html、p05.html、p06.html、p07.html、p08.html、p09.html、p10.html、p11.html、p12.html、p13.html、p14.html、p15.html、p16.html、p17.html、p18.html

HTML 片段（取自 `samples/p01.html`）：

```html
<div class="c-page-frame">
  <div class="c-page-frame__rule" data-part="rule"></div>
</div>
```

## source（`.c-source`）

**干什么用**：出处：左下一行灰字（页脚区，frame 层）

**接 deck/2**：用途「（页面的 source）」；字段 `source`

**槽**

| 槽 | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `source` | 出处一行 | 563.2 | 第 1–4 栏（4 栏，右边留给发给领导版那句） | 25 |

**怎么长**：每页最多一条；长了往上长一行。

**能放多少**：最多 1 条，舒服的是 1 条。

**模板写的用法**：无

**转 PPT 要注意**：单行文本框；data-field=source

**样张**：p05.html、p06.html、p08.html、p09.html、p11.html、p15.html、p17.html、p18.html

HTML 片段（取自 `samples/p05.html`）：

```html
<div class="c-source" data-area="footer">
  <div class="c-source__text" data-part="source" data-el="source" data-field="source" data-role="footnote">数据：增长看板，2026 年 1–11 月</div>
</div>
```

## handout-note（`.c-handout-note`）

**干什么用**：发给领导版补的那句（data-show=handout），放在页脚那一行

**接 deck/2**：用途「补充」；字段 `text`

**槽**

| 槽 | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `text` | 一句话，灰 | 1007.2 | 有出处时第 5–11 栏（7 栏）；没有出处时第 1–11 栏 | 35 |

**怎么长**：每页最多一条；两行内。

**能放多少**：最多 1 条，舒服的是 1 条。

**模板写的用法**：无

**转 PPT 要注意**：只在发给领导版出现；上台版藏掉，正文排法两个版本一样

**样张**：p02.html、p04.html、p05.html、p06.html、p07.html、p08.html、p09.html、p12.html、p13.html

HTML 片段（取自 `samples/p02.html`）：

```html
<div class="c-handout-note c-handout-note--solo" data-part="text" data-el="x1" data-field="text" data-role="body" data-show="handout">先交代结果和过程，再用月度数据说明 6 月的变化，并列出明年的计划。</div>
```

## title（`.c-title`）

**干什么用**：页标题：通栏左对齐 36 磅粗，不上色；结尾页 48 磅，长标题退 32 磅

**接 deck/2**：用途「（页面的 title）」；字段 `title`

**槽**

| 槽 | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `title` | 这一页的结论，一句话，最多两行 | 1747.2 | 左右页边距之间（12 栏） | 24 |

**怎么长**：每页一个；最多两行。

**能放多少**：最多 1 句，舒服的是 1 句。

**模板写的用法**：无

**转 PPT 要注意**：单行或两行文本框；标题不上色（蓝只给数）

**样张**：p02.html、p05.html、p06.html、p07.html、p08.html、p09.html、p11.html、p12.html、p13.html、p14.html、p15.html、p16.html、p17.html、p18.html

HTML 片段（取自 `samples/p02.html`）：

```html
<div class="c-title" data-part="title" data-el="toc-head" data-field="fixed" data-role="title" style="left:0; top:57.6px; width:calc(3 * var(--step) - var(--grid-gutter));">目录</div>
```

## cover（`.c-cover`）

**干什么用**：封面左上三行：报告名、一句话主张（页面上最大的字）、署名

**接 deck/2**：用途「小标、署名、补充；主张是页面 title」；字段 `小标.text`、`title`、`署名.text`、`补充.text`

**槽**

| 槽 | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `kicker` | 报告名，28 磅粗 | 1451.2 | 第 1–10 栏 | 25 |
| `title` | 一句话主张，60 磅粗，一行 | 1451.2 | 第 1–10 栏 | 12 |
| `byline` | 署名，16 磅灰 | 1451.2 | 第 1–10 栏 | 45 |
| `handout` | 发给领导版补的那句，跟在署名后面 | 1451.2 | 第 1–10 栏 | 51 |

**怎么长**：只在封面；主张一行 ≤ 12 字。

**能放多少**：最多 1 行主张，舒服的是 1 行主张。

**模板写的用法**：无

**转 PPT 要注意**：三个文本框打成一组

**样张**：p01.html

HTML 片段（取自 `samples/p01.html`）：

```html
<div class="c-cover" style="left:0; top:0; width:calc(10 * var(--step) - var(--grid-gutter));">
  <div class="c-cover__kicker" data-part="kicker" data-el="k1" data-field="text" data-role="label">2026 年度述职</div>
  <div class="c-cover__title" data-part="title" data-el="title" data-field="title" data-role="display">把新用户留下来</div>
  <div class="c-cover__byline" data-part="byline" data-el="by" data-field="text" data-role="label">用户增长组 · 林一 · 2026 年 12 月</div>
  <div class="c-cover__handout" data-part="handout" data-el="x1" data-field="text" data-role="body" data-show="handout">这里记录用户增长组 2026 年的工作，数据覆盖 1–11 月。</div>
</div>
```

## bleed-number（`.c-bleed-number`）

**干什么用**：被页边裁掉的超大数字（decor 层）：封面年份（蓝）、章节号（黑）

**接 deck/2**：用途「章节（no）；封面年份取 meta.report 里的四位年份」；字段 `章节.no`、`meta.report 的年份`

**槽**

| 槽 | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `value` | 年份或章号，2–4 个数字 | 1878.0 | 左边光学对齐到边距，右边、下边出血 | 3 |

**怎么长**：一页最多一个；不长：年份按页宽定字号（「6」露六成），章号 600 磅。

**能放多少**：最多 1 个，舒服的是 1 个。

**模板写的用法**：无

**转 PPT 要注意**：单行文本框，不换行、被页面裁切；只能在 decor 层

**样张**：p01.html、p03.html

HTML 片段（取自 `samples/p01.html`）：

```html
<div class="c-bleed-number c-bleed-number--year" data-part="value" data-el="year" data-field="frame" data-role="display" style="left:41.5px; top:485.8px;">2026</div>
```

## index（`.c-index`）

**干什么用**：年报索引：每条一根横线（第一根细黑、其余发丝），左两栏 64 磅编号，右边「章名：一句话」；--points 变体给并列要点（左四栏结论、右八栏说明，没有编号）

**接 deck/2**：用途「条目（目录、并列）」；字段 `items.N.no`、`items.N.title`、`items.N.text`

**槽**

| 槽 | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `rule` | 第一根细黑线：单独一个元素，标块名（行都用 块id.items.N 时，块本身靠它出现在页上） | — | — | — |
| `no` | 两位编号，64 磅粗 | 296.0 | 两栏（含一个栏距） | 3 |
| `title` | 章名或这条的结论，粗黑；后面跟一个冒号记号 | 1007.2 | 索引右边：第 6–12 栏（目录页） | 20 |
| `text` | 一句话，常规 text_2；要讲的那一章里那个关键数可以上蓝 | 1007.2 | 同 title，跟在冒号后面 | 20 |

**怎么长**：一条一行，按条数重复；目录每条一行；并列的说明两行内。

**能放多少**：最多 6 条，舒服的是 4 条。

**模板写的用法**：无

**转 PPT 要注意**：每条：线 + 编号文本框 + 一段字（章名粗、说明常规、关键数蓝）；一条打成一组，名字用 块id.items.N

**样张**：p02.html、p12.html

HTML 片段（取自 `samples/p02.html`）：

```html
<div class="c-index" style="left:calc(3 * var(--step)); right:0; top:57.6px;">
  <div class="c-index__rule" data-part="rule" data-el="toc"></div>
  <div class="c-index__row" data-el="toc.items.0">
    <div class="c-index__no" data-part="no" data-field="items.0.no" data-role="number">01</div>
    <div class="c-index__body"><span class="c-index__title" data-part="title" data-field="items.0.title" data-role="subtitle">结果</span><span class="c-index__title t-mark" data-field="mark" data-role="subtitle">：</span><span class="c-index__text" data-part="text" data-field="items.0.text" data-role="subtitle">次月留存从 31% 到 <span class="t-key">42%</span></span></div>
  </div>
  <div class="c-index__row" data-el="toc.items.1">
    <div class="c-index__no" data-part="no" data-field="items.1.no" data-role="number">02</div>
    <div class="c-index__body"><span class="c-index__title" data-part="title" data-field="items.1.title" data-role="subtitle">过程</span><span class="c-index__title t-mark" data-field="mark" data-role="subtitle">：</span><span class="c-index__text" data-part="text" data-field="items.1.text" data-role="subtitle">一年分三步</span></div>
  </div>
  <div class="c-index__row" data-el="toc.items.2">
    <div class="c-index__no" data-part="no" data-field="items.2.no" data-role="number">03</div>
    <div class="c-index__body"><span class="c-index__title" data-part="title" data-field="items.2.title" data-role="subtitle">数据</span><span class="c-index__title t-mark" data-field="mark" data-role="subtitle">：</span><span class="c-index__text" data-part="text" data-field="items.2.text" data-role="subtitle">6 月是转折点</span></div>
  </div>
  <div class="c-index__row" data-el="toc.items.3">
    <div class="c-index__no" data-part="no" data-field="items.3.no" data-role="number">04</div>
    <div class="c-index__body"><span class="c-index__title" data-part="title" data-field="items.3.title" data-role="subtitle">明年</span><span class="c-index__title t-mark" data-field="mark" data-role="subtitle">：</span><span class="c-index__text" data-part="text" data-field="items.3.text" data-role="subtitle">把实验平台做成公共能力</span></div>
  </div>
</div>
```

## section-head（`.c-section-head`）

**干什么用**：章节页右边三栏：章名（72 磅粗）和一句话（22 磅灰，按意思断两行）

**接 deck/2**：用途「章节」；字段 `no`、`title`、`text`

**槽**

| 槽 | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `title` | 章名 ≤ 3 字 | 415.2 | 第 10–12 栏（3 栏） | 2 |
| `text` | 一句话 ≤ 14 字，手动断成两行 | 415.2 | 第 10–12 栏（3 栏） | 9 |

**怎么长**：只在章节页；一句话两行。

**能放多少**：最多 1 个章名，舒服的是 1 个章名。

**模板写的用法**：无

**转 PPT 要注意**：两个文本框；超大章号另用 bleed-number

**样张**：p03.html

HTML 片段（取自 `samples/p03.html`）：

```html
<div class="c-section-head" data-el="sec" style="left:calc(9 * var(--step)); right:0; top:209.6px;">
  <div class="c-section-head__title" data-part="title" data-field="title" data-role="title">结果</div>
  <div class="c-section-head__text" data-part="text" data-field="text" data-role="subtitle" data-keep-lines>先说结论，<br>再说怎么做到的</div>
</div>
```

## statement（`.c-statement`）

**干什么用**：结论大字：一行引子（28 磅灰）接一句结论（粗黑，字号按页宽算，一行和粗黑线一样长）

**接 deck/2**：用途「结论」；字段 `lead`、`text`

**槽**

| 槽 | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `lead` | 引子一行 | 1747.2 | 左右页边距之间 | 31 |
| `text` | 结论 4–8 字 | 1747.2 | 左右页边距之间；6 字 145.5 磅、8 字 109 磅，不小于 72 磅 | 6 |

**怎么长**：只在结论大字页；结论更长就拆成两句。

**能放多少**：最多 1 句结论，舒服的是 1 句结论。

**模板写的用法**：无

**转 PPT 要注意**：结论是单行文本框，字号在页面上按字数改 --statement-size

**样张**：p04.html

HTML 片段（取自 `samples/p04.html`）：

```html
<div class="c-statement" data-el="st" data-fact="F05" style="left:0; right:0; top:266.4px;">
  <div class="c-statement__lead" data-part="lead" data-field="lead" data-role="subtitle">这一年最重要的一件事：</div>
  <div class="c-statement__text" data-part="text" data-field="text" data-role="display" style="position:absolute; left:0; right:0; top:123.2px; --statement-size:286px;">新手引导改版</div>
</div>
```

## figure（`.c-figure`）

**干什么用**：一个数、下面一行粗说明、一行灰注；--hero 主角（316.5 磅蓝，占左八栏），--side 配角（84 磅黑，叠在右四栏，中间一根竖线）

**接 deck/2**：用途「数（主角用页面 key 指）」；字段 `value`、`label`、`sub`

**槽**

| 槽 | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `value` | 数和单位（单位是数字字号的 0.42–0.5 倍，同一基线） | 1155.2 | 主角：第 1–8 栏；配角：竖线右 0.25 英寸到右边距（527 px） | 3 |
| `label` | 说明 ≤ 8 字，18 磅粗 | 527.2 | 配角栏宽（竖线右 0.25 英寸到右边距） | 14 |
| `sub` | 灰注 ≤ 10 字（对照数、口径） | 527.2 | 同 label | 16 |

**怎么长**：1 个主角 + 最多 2 个配角；配角多于 2 个就拆页。

**能放多少**：最多 3 个数字，舒服的是 3 个数字。

**模板写的用法**：无

**转 PPT 要注意**：数和单位写在同一段字里（两种字号）；主角左边按字形光学对齐到边距，文字框会伸到边距外约 30 px

**样张**：p05.html、p17.html、p18.html

HTML 片段（取自 `samples/p05.html`）：

```html
<div class="c-figure c-figure--hero" data-el="n1" data-fact="F01" style="left:0; top:-45px; width:calc(8 * var(--step) - var(--grid-gutter));">
  <div class="c-figure__value t-key" data-part="value" data-field="value" data-role="number-hero">42<span class="t-unit">%</span></div>
  <div class="c-figure__label" data-part="label" data-field="label" data-role="label">次月留存</div>
  <div class="c-figure__sub" data-part="sub"><span data-field="compare.label" data-role="label">去年</span> <span data-field="compare.value" data-role="label">31%</span></div>
</div>
```

## hinge（`.c-hinge`）

**干什么用**：对比铰链：一根竖的粗黑线，左边改版前（灰、右对齐贴线），右边改版后（黑、左对齐贴线），左三栏放指标名，行间发丝线；也用来排问题 → 解法

**接 deck/2**：用途「对比（labels、rows）；问题 → 解法用 问题 / 做法 两种块」；字段 `labels.0`、`labels.1`、`rows.N.label`、`rows.N.values.0`、`rows.N.values.1`、`问题.text`、`做法.text`

**槽**

| 槽 | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `labels` | 两边的名字（改版前 / 改版后，或问题 / 做法） | 379.2 | 左：第 4 栏到铰链左 0.35 英寸；右：铰链右 0.35 英寸起 | 13 |
| `label` | 指标名 ≤ 6 字 | 415.2 | 第 1–3 栏 | 11 |
| `before` | 左边的数（灰）或问题（灰字） | 675.2 | 数：铰链左 0.35 英寸往左；问题字：第 2 栏到铰链左 0.35 英寸 | 12 |
| `after` | 右边的数（黑；主角那一行做大、上蓝）或做法（粗黑） | 823.2 | 铰链右 0.35 英寸到右边距 | 14 |
| `rule` | 铰链粗线、行间发丝线 | — | — | — |

**怎么长**：一行一个指标；第一行是主角；最多 4 行。

**能放多少**：最多 4 行指标，舒服的是 3 行指标。

**固定字**（`data-field="fixed"`，在 style.json 的 `fixed_text` 里）：「问题」问题 → 解法页铰链左边的栏名；「做法」问题 → 解法页铰链右边的栏名

**模板写的用法**：无

**转 PPT 要注意**：铰链是 4 磅线；每行打成一组（名字 块id.rows.N）

**样张**：p06.html、p16.html

HTML 片段（取自 `samples/p06.html`）：

```html
<div class="c-hinge" data-el="cmp" data-fact="F05 F09" style="left:0; right:0; top:0; bottom:0;">
  <div class="c-hinge__line" data-part="rule"></div>
  <div class="c-hinge__head c-hinge__head--before" data-part="labels" data-field="labels.0" data-role="label">改版前</div>
  <div class="c-hinge__head c-hinge__head--after" data-part="labels" data-field="labels.1" data-role="label">改版后</div>
</div>
```

## year-axis（`.c-year-axis`）

**干什么用**：12 栏 = 12 个月的年轴：粗年轴横穿全宽，季度号 48 磅粗站在轴上方，说明挂在轴下方；关键那个月在轴上压一段蓝；还没排的季度用虚线留着

**接 deck/2**：用途「节点（时间线）、计划（结尾）」；字段 `items.N.when`、`items.N.tag`、`items.N.text`

**槽**

| 槽 | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `axis` | 年轴（3 磅黑实线；没排的段 1.25 磅灰虚线） | — | — | — |
| `tick` | 季度刻度长、月份刻度短 | — | — | — |
| `mark` | 关键那个月的一段蓝 | — | — | — |
| `when` | 季度号 | 415.2 | 一个季度 = 3 栏 | 7 |
| `tag` | 阶段名，后面跟冒号记号 | 415.2 | 3 栏 | 8 |
| `text` | 说明 ≤ 24 字、两行内 | 415.2 | 3 栏 | 11 |
| `plan` | 明年计划 ≤ 16 字 | 415.2 | 3 栏 | 10 |

**怎么长**：按季度排 4 段；从 12 个月里挑节点最多 6 个；说明两行。

**能放多少**：最多 6 个节点，舒服的是 4 个节点。

**模板写的用法**：无

**转 PPT 要注意**：轴、刻度、蓝段是线和矩形，打成一组（名字用块 id）；每个节点一组（块id.items.N）

**样张**：p07.html、p13.html

HTML 片段（取自 `samples/p07.html`）：

```html
<div class="l-body c-year-axis" data-area="body">
  <div data-el="tl" data-fact="F04 F05 F08" style="left:0; right:0; top:0; bottom:0;">
    <div class="c-year-axis__axis" data-part="axis" style="width:calc(var(--body-w));"></div>
    <div class="c-year-axis__tick" data-part="tick" style="left:1px;"></div>
    <div class="c-year-axis__tick c-year-axis__tick--month" data-part="tick" style="left:calc(1 * var(--step));"></div>
    <div class="c-year-axis__tick c-year-axis__tick--month" data-part="tick" style="left:calc(2 * var(--step));"></div>
    <div class="c-year-axis__tick" data-part="tick" style="left:calc(3 * var(--step));"></div>
    <div class="c-year-axis__tick c-year-axis__tick--month" data-part="tick" style="left:calc(4 * var(--step));"></div>
    <div class="c-year-axis__tick c-year-axis__tick--month" data-part="tick" style="left:calc(5 * var(--step));"></div>
    <div class="c-year-axis__tick" data-part="tick" style="left:calc(6 * var(--step));"></div>
    <div class="c-year-axis__tick c-year-axis__tick--month" data-part="tick" style="left:calc(7 * var(--step));"></div>
    <div class="c-year-axis__tick c-year-axis__tick--month" data-part="tick" style="left:calc(8 * var(--step));"></div>
    <div class="c-year-axis__tick" data-part="tick" style="left:calc(9 * var(--step));"></div>
    <div class="c-year-axis__tick c-year-axis__tick--month" data-part="tick" style="left:calc(10 * var(--step));"></div>
    <div class="c-year-axis__tick c-year-axis__tick--month" data-part="tick" style="left:calc(11 * var(--step));"></div>
    <div class="c-year-axis__tick" data-part="tick" style="left:calc(100% - 1px);"></div>
    <div class="c-year-axis__mark" data-part="mark" style="left:calc(5 * var(--step));"></div>
  </div>
  <div class="c-year-axis__item" data-el="tl.items.0" style="left:calc(0 * var(--step)); top:0; height:100%;">
    <div class="c-year-axis__when" data-part="when" data-field="items.0.when" data-role="number">Q1</div>
…（同上，按条数重复）
</div>
```

## chart（`.c-chart`）

**干什么用**：图表：图名一行（14 磅粗灰）、原生柱状图通栏（灰柱、关键那根蓝、柱顶标数）、标注写在关键柱子旁边

**接 deck/2**：用途「图表」；字段 `label`、`note`、`categories`、`series`、`highlight`

**槽**

| 槽 | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `label` | 图名 | 1155.2 | 第 1–8 栏 | 41 |
| `plot` | 原生图表占位（data-native=chart），盒子里的柱子只是预览 | — | — | — |
| `note` | 标注：类目名 36 磅粗蓝一行 + 16 磅说明 | 563.2 | 4 栏，右边贴着关键柱子左 0.2 英寸 | 17 |

**怎么长**：一页一个图；12 根柱子正好一栏一根。

**能放多少**：最多 12 根柱子，舒服的是 12 根柱子。

**模板写的用法**：无

**转 PPT 要注意**：原生图表照 style.json 的 chart.bar；标注是一段两种字号的字

**样张**：p08.html

HTML 片段（取自 `samples/p08.html`）：

```html
<div class="l-body c-chart" data-area="body">
  <div class="c-chart__label" data-el="c1.label" data-part="label" data-field="label" data-role="label" style="left:0; top:0; width:calc(8 * var(--step) - var(--grid-gutter));">1–11 月次月留存（%）</div>
  <div class="c-chart__plot" data-el="c1" data-part="plot" data-fact="F01" data-native="chart" style="left:0; right:0; top:64.8px; bottom:0;">
    <script type="application/json">{"kind": "column", "label": "1–11 月次月留存（%）", "unit": "%", "categories": ["1 月", "2 月", "3 月", "4 月", "5 月", "6 月", "7 月", "8 月", "9 月", "10 月", "11 月"], "series": [{"name": "次月留存", "values": [31, 30, 32, 33, 33, 38, 40, 41, 41, 42, 42]}], "highlight": [5], "note": "6 月是改版上线的月份"}</script>
    <div class="c-chart__bars">
      <div class="c-chart__slot"><div class="c-chart__val">31</div><div class="c-chart__bar" style="height:55.36%;"></div></div>
      <div class="c-chart__slot"><div class="c-chart__val">30</div><div class="c-chart__bar" style="height:53.57%;"></div></div>
      <div class="c-chart__slot"><div class="c-chart__val">32</div><div class="c-chart__bar" style="height:57.14%;"></div></div>
      <div class="c-chart__slot"><div class="c-chart__val">33</div><div class="c-chart__bar" style="height:58.93%;"></div></div>
      <div class="c-chart__slot"><div class="c-chart__val">33</div><div class="c-chart__bar" style="height:58.93%;"></div></div>
      <div class="c-chart__slot"><div class="c-chart__val is-key">38</div><div class="c-chart__bar is-key" style="height:67.86%;"></div></div>
      <div class="c-chart__slot"><div class="c-chart__val">40</div><div class="c-chart__bar" style="height:71.43%;"></div></div>
      <div class="c-chart__slot"><div class="c-chart__val">41</div><div class="c-chart__bar" style="height:73.21%;"></div></div>
      <div class="c-chart__slot"><div class="c-chart__val">41</div><div class="c-chart__bar" style="height:73.21%;"></div></div>
      <div class="c-chart__slot"><div class="c-chart__val">42</div><div class="c-chart__bar" style="height:75.00%;"></div></div>
      <div class="c-chart__slot"><div class="c-chart__val">42</div><div class="c-chart__bar" style="height:75.00%;"></div></div>
    </div>
    <div class="c-chart__axis"></div>
    <div class="c-chart__cats">
      <div class="c-chart__cat">1 月</div>
…（同上，按条数重复）
</div>
```

## rule-table（`.c-rule-table`）

**干什么用**：只有横线的原生表格：表头上粗线、表头下细黑线、行间发丝线、表尾粗线；栏边对齐 12 栏；不重要的行整行退灰；蓝只给一格

**接 deck/2**：用途「表；待核页的 待核」；字段 `header.N`、`rows.N.M`、`待核.items.N.text`、`待核.items.N.why`

**槽**

| 槽 | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `head` | 表头，14 磅粗 text_2，底对齐 | 274.4 | 列宽按栅格分（每列至少 2 栏），减右内边距 21.6 | 9 |
| `cell` | 格子，18 磅；数字列右对齐 | 274.4 | 同 head | 7 |

**怎么长**：一行一条记录；最多 4 列；按 18 磅最多 6 行。

**能放多少**：最多 6 行，舒服的是 5 行。

**固定字**（`data-field="fixed"`，在 style.json 的 `fixed_text` 里）：「数字」待核页左表的表头（第一列）；「说明」待核页左表的表头（第二列）

**模板写的用法**：无

**转 PPT 要注意**：原生表格；每格的线照 CSS 的 border 转；退灰的行用 tr.is-past

**样张**：p09.html、p14.html

HTML 片段（取自 `samples/p09.html`）：

```html
<table class="c-rule-table" data-el="tb" data-fact="F02" style="left:0; top:21.6px; width:100%;">
  <colgroup><col style="width:calc(5 * var(--step));"><col style="width:calc(2 * var(--step));"><col style="width:calc(2 * var(--step));"><col></colgroup>
  <thead><tr><th data-part="head" data-field="header.0" data-role="label">实验</th><th data-part="head" data-field="header.1" data-role="label">上线月份</th><th data-part="head" data-field="header.2" data-role="label">结果</th><th data-part="head" data-field="header.3" data-role="label">看哪个指标</th></tr></thead>
  <tbody>
    <tr><td data-part="cell" data-field="rows.0.0" data-role="body">新手引导三步版</td><td class="t-key" data-part="cell" data-field="rows.0.1" data-role="body">6 月</td><td class="is-strong" data-part="cell" data-field="rows.0.2" data-role="body">有效</td><td data-part="cell" data-field="rows.0.3" data-role="body">次月留存</td></tr>
    <tr><td data-part="cell" data-field="rows.1.0" data-role="body">注册页去掉手机验证</td><td data-part="cell" data-field="rows.1.1" data-role="body">2 月</td><td class="is-strong" data-part="cell" data-field="rows.1.2" data-role="body">有效</td><td data-part="cell" data-field="rows.1.3" data-role="body">注册完成率</td></tr>
    <tr><td data-part="cell" data-field="rows.2.0" data-role="body">老带新双向奖励</td><td data-part="cell" data-field="rows.2.1" data-role="body">8 月</td><td class="is-strong" data-part="cell" data-field="rows.2.2" data-role="body">有效</td><td data-part="cell" data-field="rows.2.3" data-role="body">新增付费</td></tr>
    <tr class="is-past"><td data-part="cell" data-field="rows.3.0" data-role="body">首页推荐改版</td><td data-part="cell" data-field="rows.3.1" data-role="body">4 月</td><td data-part="cell" data-field="rows.3.2" data-role="body">无效</td><td data-part="cell" data-field="rows.3.3" data-role="body">次日留存</td></tr>
    <tr class="is-past"><td data-part="cell" data-field="rows.4.0" data-role="body">推送时间调整</td><td data-part="cell" data-field="rows.4.1" data-role="body">9 月</td><td data-part="cell" data-field="rows.4.2" data-role="body">无效</td><td data-part="cell" data-field="rows.4.3" data-role="body">次日留存</td></tr>
  </tbody>
</table>
```

## quote（`.c-quote`）

**干什么用**：引语：48 磅常规体，从第 3 栏起，开头的「悬挂在栏外；下面一小段粗黑线 + 出处（16 磅灰）

**接 deck/2**：用途「引语」；字段 `text`、`source`

**槽**

| 槽 | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `text` | 引语 ≤ 32 字，按意思手动断行 | 1451.2 | 第 3 栏到右边距 | 15 |
| `rule` | 一栏长的粗黑线 | — | — | — |
| `source` | 出处一行 | 1451.2 | 第 3 栏到右边距 | 45 |

**怎么长**：一页一段；三行内。

**能放多少**：最多 3 行引语，舒服的是 2 行引语。

**模板写的用法**：无

**转 PPT 要注意**：引语用负首行缩进让「悬挂；转换器要保留首行缩进

**样张**：p10.html

HTML 片段（取自 `samples/p10.html`）：

```html
<div class="c-quote" data-el="q1" style="left:calc(2 * var(--step) - 96px); right:0; top:165.6px;">
  <div class="c-quote__text" data-part="text" data-field="text" data-role="quote" data-keep-lines>「注册流程顺了以后，<br>客服关于注册的投诉少了很多。」</div>
  <div class="c-quote__rule" data-part="rule" style="position:absolute; left:96px; top:388.8px;"></div>
  <div class="c-quote__source" data-part="source" data-ref="q1.source" data-role="label" style="position:absolute; left:96px; right:0; top:417.6px;">——客服组周报，2026 年 5 月</div>
</div>
```

## assume-list（`.c-assume-list`）

**干什么用**：待核页右栏「我替你假设了这些：」，每条一根线，上下粗线收口

**接 deck/2**：用途「假设」；字段 `items.N`

**槽**

| 槽 | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `head` | 固定标题 | 563.2 | 第 9–12 栏（4 栏） | 15 |
| `item` | 一条假设 ≤ 14 字 | 563.2 | 同上 | 15 |

**怎么长**：一条一行；≤ 5 条。

**能放多少**：最多 5 条，舒服的是 3 条。

**固定字**（`data-field="fixed"`，在 style.json 的 `fixed_text` 里）：「我替你假设了这些：」待核页右栏的标题

**模板写的用法**：无

**转 PPT 要注意**：线 + 文本框

**样张**：p14.html

HTML 片段（取自 `samples/p14.html`）：

```html
<div class="c-assume-list" data-el="asm" style="left:calc(8 * var(--step)); right:0; top:21.6px;">
  <div class="c-assume-list__head" data-part="head" data-field="fixed" data-role="label">我替你假设了这些：</div>
  <div class="c-assume-list__item" data-part="item" data-field="items.0" data-role="body">听众是部门负责人和 HR</div>
  <div class="c-assume-list__item" data-part="item" data-field="items.1" data-role="body">时长 15 分钟</div>
  <div class="c-assume-list__item" data-part="item" data-field="items.2" data-role="body">和去年比只做了有数的两项</div>
</div>
```

## lede（`.c-lede`）

**干什么用**：概述那一段话：年报导语，上面一根细黑线，36 磅常规，左九栏；要记住的那个数上蓝

**接 deck/2**：用途「说明」；字段 `text`

**槽**

| 槽 | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `text` | 一段话 ≤ 80 字 | 1303.2 | 第 1–9 栏 | 18 |

**怎么长**：一页一段；五行内。

**能放多少**：最多 1 段，舒服的是 1 段。

**模板写的用法**：无

**转 PPT 要注意**：一个文本框

**样张**：p15.html

HTML 片段（取自 `samples/p15.html`）：

```html
<div class="c-lede" data-part="text" data-el="s1" data-field="text" data-role="body" data-fact="F01 F04 F05" style="left:0; width:calc(9 * var(--step) - var(--grid-gutter)); top:43.2px;">今年先修好注册流程里的 7 处断点，再把新手引导从 7 步改成 3 步。6 月改版上线后，次月留存从 5 月的 33% 升到 38%，11 月到 <span class="t-key">42%</span>。</div>
```

## picture（`.c-picture`）

**干什么用**：图片方角、宽度对齐栏、按栏宽裁切，图上不压字；说明放右四栏，顶和图顶对齐

**接 deck/2**：用途「图」；字段 `image`、`caption`

**槽**

| 槽 | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `image` | 图片（横图占左八栏） | — | — | — |
| `caption` | 说明一句 ≤ 30 字 | 563.2 | 第 9–12 栏 | 20 |

**怎么长**：一页一张（两张并排时各六栏）；说明三行内。

**能放多少**：最多 2 张图，舒服的是 1 张图。

**模板写的用法**：无

**转 PPT 要注意**：图片按 object-fit 裁切

**样张**：p11.html

HTML 片段（取自 `samples/p11.html`）：

```html
<div class="c-picture" data-el="img" style="left:0; right:0; top:0; height:577.6px;">
  <img class="c-picture__img" data-part="image" src="../assets/%E6%96%B0%E6%89%8B%E5%BC%95%E5%AF%BC%E5%8D%A0%E4%BD%8D.png" alt="" style="position:absolute; left:0; top:0; width:calc(8 * var(--step) - var(--grid-gutter)); height:577.6px;">
  <div class="c-picture__caption" data-part="caption" data-field="caption" data-role="caption" style="position:absolute; left:calc(8 * var(--step)); right:0; top:0;">占位图，仅演示图片页排法。</div>
</div>
```

## cause（`.c-cause`）

**干什么用**：因果的原因那一侧：原因一句（36 磅粗，按意思断两行）+ 依据一行；右边接一个 figure 写结果，中间一个灰色大箭头记号

**接 deck/2**：用途「原因」；字段 `text`、`evidence`

**槽**

| 槽 | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `text` | 原因一句 | 859.2 | 第 1–6 栏 | 11 |
| `label` | 固定前缀「依据：」 | 859.2 | 第 1–6 栏 | 17 |
| `evidence` | 依据一行 | 859.2 | 第 1–6 栏 | 17 |

**怎么长**：一页一个原因；原因两行内。

**能放多少**：最多 2 个原因，舒服的是 1 个原因。

**固定字**（`data-field="fixed"`，在 style.json 的 `fixed_text` 里）：「依据：」因果页原因下面那行的前缀

**模板写的用法**：无

**转 PPT 要注意**：两个文本框；箭头是记号（data-field=mark）

**样张**：p17.html

HTML 片段（取自 `samples/p17.html`）：

```html
<div class="c-cause" data-el="c1" data-fact="F05 F09" style="left:0; width:calc(6 * var(--step) - var(--grid-gutter)); top:139px;">
  <div class="c-cause__text" data-part="text" data-field="text" data-role="subtitle" data-keep-lines>新手引导从 7 步<br>改成 3 步</div>
  <div class="c-cause__evidence"><span class="t-fixed" data-part="label" data-field="fixed" data-role="body">依据：</span><span data-part="evidence" data-field="evidence" data-role="body">首日完成率从 46% 到 71%</span></div>
</div>
```

## method-list（`.c-method-list`）

**干什么用**：结果配做法的做法那一侧：上面一根细黑线 + 「主要靠」，一件一行，行间发丝线

**接 deck/2**：用途「做法（label + items）」；字段 `label`、`items.N.text`

**槽**

| 槽 | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `label` | 做法块的 label（如「主要靠」） | 710.4 | 第 8 栏到右边距 | 25 |
| `item` | 一件做法 ≤ 14 字 | 710.4 | 第 8 栏到右边距 | 14 |

**怎么长**：一件一行；≤ 4 件。

**能放多少**：最多 4 件，舒服的是 3 件。

**模板写的用法**：无

**转 PPT 要注意**：线 + 文本框；整块打成一组

**样张**：p18.html

HTML 片段（取自 `samples/p18.html`）：

```html
<div class="c-method-list" data-el="m1" data-fact="F04 F05 F08" style="left:calc(7 * var(--step)); right:0; top:93px;">
  <div class="c-method-list__head" data-part="label" data-field="label" data-role="label">主要靠</div>
  <div class="c-method-list__item" data-part="item" data-field="items.0.text" data-role="body">修好注册流程里 7 处断点</div>
  <div class="c-method-list__item" data-part="item" data-field="items.1.text" data-role="body">新手引导从 7 步改成 3 步</div>
  <div class="c-method-list__item" data-part="item" data-field="items.2.text" data-role="body">老带新活动跑通</div>
</div>
```
