# 周报 G · 组件

每个组件写清：干什么用、HTML 片段、槽、怎么长、能放多少、接 deck/2 的哪种块和哪些字段、用到的固定字、模板写的用法、转 PPT 要注意什么。样式在 `style/components.css`，组件类名 `.c-<名字>`，共用文字样式 `.t-<名字>` 放在 CSS 开头。

页面里只摆组件、定位置；组件的样子不在页面里重新定义。坐标相对内容区（`.l-body`），栏位用 `--step`（一栏加一个栏距）换算。

## page-frame（`.c-page-frame`）

**干什么用**：页框：小标（强调色，写章名）、右下等宽页码「n / 总页数」；封面左上「■ 组名」

页码、日期和编号用技能随附的 JetBrains Mono。中文用系统黑体（微软雅黑、苹方）。

**接 deck/2**：用途「（页框，不接块）」；字段 `meta.team`、`meta.report`、`meta.chapters[章号].title`、`页码`

**槽**

| 槽 | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `kicker` | 小标：章名（或「附 · 待核清单」），14 磅粗蓝，字距 +0.5 | 1747.2 | 左右页边距之间 | 62 |
| `mark` | 封面组名前的方块记号 ■ | 28.0 | 一个字宽 | 1 |
| `team` | 组名 | 600.0 | 封面左上，到日期签之前 | 21 |
| `page-no` | 页码「n / 总页数」，等宽 | 144.0 | 右下 1 英寸 | 12 |

**怎么长**：每页一份；不长。

**能放多少**：最多 1 份，舒服的是 1 份。

**固定字**（`data-field="fixed"`，在 style.json 的 `fixed_text` 里）：「附」待核页小标的前缀（附页不属于哪一章）；「待核清单」待核页小标

**模板写的用法**：无

**转 PPT 要注意**：小标使用 limits 里 kicker 声明的结构色。页码和总页数由转换器按版本填写，斜线用 mark。

**样张**：p01.html、p02.html、p03.html、p04.html、p05.html、p06.html、p07.html、p08.html、p09.html、p10.html、p11.html、p12.html、p13.html、p14.html、p15.html、p16.html、p17.html、p18.html

HTML 片段（取自 `samples/p01.html`）：

```html
<div class="c-page-frame">
 <div class="c-page-frame__team">
   <span class="c-page-frame__square" data-part="mark" data-el="hd-mark" data-field="mark" data-role="label">■</span>
   <span class="c-page-frame__teamname" data-part="team" data-el="hd-team" data-field="frame" data-role="label">用户增长组</span>
 </div>
 <div class="c-page-frame__pno" data-part="page-no" data-el="pno"><span data-field="frame" data-auto="page-no" data-role="footnote">1</span><span data-field="mark" data-role="footnote"> / </span><span data-field="frame" data-auto="page-total" data-role="footnote">01</span></div>
</div>
```

## source（`.c-source`）

**干什么用**：出处：页脚左边一行灰字（页脚区，frame 层）

**接 deck/2**：用途「（页面的 source）」；字段 `source`

**槽**

| 槽 | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `source` | 出处一行 | 1517.2 | 左边距到页码前 1.6 英寸 | 75 |

**怎么长**：每页最多一条；长了往上长一行。

**能放多少**：最多 1 条，舒服的是 1 条。

**模板写的用法**：无

**转 PPT 要注意**：单行文本框

**样张**：p05.html、p06.html、p08.html、p09.html、p11.html、p15.html、p17.html、p18.html

HTML 片段（取自 `samples/p05.html`）：

```html
<div class="c-source" data-area="footer">
  <div class="c-source__text" data-part="source" data-el="source" data-field="source" data-role="footnote">数据：增长看板，2026 年 1–11 月</div>
</div>
```

## handout-note（`.c-handout-note`）

**干什么用**：发给领导版补的那句：页脚上面一行，上面一根发丝线；清单类页面收在 10.5 英寸

**接 deck/2**：用途「补充」；字段 `text`

**槽**

| 槽 | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `text` | 一句话，灰，三行内 | 1425.6 | 清单类页面收在 10.5 英寸；其余到右边距（1747 px） | 50 |

**怎么长**：每页最多一条；三行内。

**能放多少**：最多 1 条，舒服的是 1 条。

**模板写的用法**：无

**转 PPT 要注意**：data-show=handout；放在内容区底部，图表页在框下面的流里，出现时图表框往上让

**样张**：p02.html、p04.html、p05.html、p06.html、p07.html、p08.html、p09.html、p12.html、p13.html

HTML 片段（取自 `samples/p02.html`）：

```html
<div class="c-handout-note" data-part="text" data-el="x1" data-field="text" data-role="body" data-show="handout" style="left:0; width:var(--list-right); bottom:0;">先交代结果和过程，再用月度数据说明 6 月的变化，并列出明年的计划。</div>
```

## title（`.c-title`）

**干什么用**：大标题：写结论，30 磅粗，字距 -2%，最多两行；要记住的那个数可以上蓝（title_em）

**接 deck/2**：用途「（页面的 title、title_em）」；字段 `title`

**槽**

| 槽 | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `title` | 这一页的结论 | 1747.2 | 左右页边距之间 | 29 |

**怎么长**：每页一个；最多两行。

**能放多少**：最多 1 句，舒服的是 1 句。

**固定字**（`data-field="fixed"`，在 style.json 的 `fixed_text` 里）：「目录」目录页的大标题

**模板写的用法**：无

**转 PPT 要注意**：单行或两行文本框

**样张**：p02.html、p05.html、p06.html、p07.html、p08.html、p09.html、p11.html、p12.html、p13.html、p14.html、p15.html、p16.html、p17.html、p18.html

HTML 片段（取自 `samples/p02.html`）：

```html
<div class="c-title" data-part="title" data-el="toc-head" data-field="fixed" data-role="title">目录</div>
```

## chip（`.c-chip`）

**干什么用**：等宽签：直角细线框、白底（封面日期签）；--soft 浅底（图表右上的去年或目标签）

**接 deck/2**：用途「口径（封面）、图表的 reference.label」；字段 `text`、`reference.label`

**槽**

| 槽 | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `chip` | 日期、口径、去年或目标 ≤ 14 字 | 331.2 | 原样张签宽 2.3 英寸；跟着字长 | 19 |

**怎么长**：一页最多一个；不换行。

**能放多少**：最多 1 个，舒服的是 1 个。

**模板写的用法**：无

**转 PPT 要注意**：带细线框的矩形，字居中

**样张**：p01.html、p08.html

HTML 片段（取自 `samples/p01.html`）：

```html
<div class="c-chip" data-part="chip" data-el="per" data-field="text" data-role="label" style="right:0; top:203px;">2026 年 1–11 月</div>
```

## headline（`.c-headline`）

**干什么用**：封面、章节、结论大字、引语页的字块：小标 + 结论大标题（48 磅粗，结论大字页 60 磅）+ 一句摘要

**接 deck/2**：用途「小标、副标题、章节、结论；大标题是页面 title」；字段 `小标.text`、`title`、`副标题.text`、`章节.no / title / text`、`结论.lead / text`

**槽**

| 槽 | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `kicker` | 小标（报告名，或「章号 · 章名」） | 1747.2 | 左右页边距之间 | 62 |
| `title` | 结论大标题，每行 ≤ 12 字，两行内 | 1747.2 | 左右页边距之间 | 18 |
| `lede` | 一句摘要 ≤ 30 字 | 1747.2 | 左右页边距之间 | 48 |
| `lead` | 结论大字第一行 | 1747.2 | 左右页边距之间 | 14 |
| `text` | 结论大字第二行（要记住的词，上蓝） | 1747.2 | 左右页边距之间 | 14 |

**怎么长**：一页一块；大标题两行；更长降到 40 磅。

**能放多少**：最多 2 行大标题，舒服的是 2 行大标题。

**模板写的用法**：无

**转 PPT 要注意**：几个文本框竖排；大标题固定行距 58 磅（结论大字 72 磅）

**样张**：p01.html、p03.html、p04.html

HTML 片段（取自 `samples/p01.html`）：

```html
<div class="c-headline" style="left:0; right:0; top:321.1px;">
  <div class="t-kicker" data-part="kicker" data-el="k1" data-field="text" data-role="label">2026 年度述职</div>
  <div class="c-display" data-part="title" data-el="title" data-field="title" data-role="display" style="margin-top:16.8px;">把新用户留下来</div>
  <div class="c-lede" data-part="lede" data-el="sub" data-field="text" data-role="subtitle" style="margin-top:28px;">这一年最重要的一件事：新手引导改版</div>
  <div class="c-lede" data-part="lede" data-el="x1" data-field="text" data-role="body" data-show="handout" style="margin-top:14px; font-size:var(--s-body-min);">这里记录用户增长组 2026 年的工作，数据覆盖 1–11 月。</div>
</div>
```

## cell（`.c-cell`）

**干什么用**：指标格子：直角细线框，左边状态条（绿有起色、蓝只报数、黄要注意、红变差），标签、大数字、浅底小签；--plain 没有状态条的文字格子（并列、因果的原因）

**接 deck/2**：用途「数（value、label、sub、status）；对比的每一行；条目、原因」；字段 `value`、`label`、`sub`、`status`、`rows.N.*`、`items.N.title / text`、`text`、`evidence`

**槽**

| 槽 | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `bar` | 状态条 0.045 英寸，颜色照 status | — | — | — |
| `label` | 标签 ≤ 8 字 | 486.4 | 格子内框：格宽 558.4 减左 43.2、右 28.8 | 17 |
| `value` | 大数字 66 磅（两排时 36 磅） | 486.4 | 格子内框 | 6 |
| `text` | 文字格子的一句话（24 磅粗） | 783.5 | 六栏格子内框 | 16 |
| `meta` | 右上角等宽元信息（对比格子写对比块的 labels.1） | 200.0 | 格子内框右上 | 11 |
| `evidence` | 依据一行（前缀「依据：」） | 783.5 | 六栏格子内框 | 27 |

**怎么长**：一排 3 个等宽，超过 3 个排两排；最多 6 个。

**能放多少**：最多 6 个格子，舒服的是 3 个格子。

**固定字**（`data-field="fixed"`，在 style.json 的 `fixed_text` 里）：「依据：」因果页原因格子里依据那行的前缀

**模板写的用法**：无

**转 PPT 要注意**：框是带细线的矩形，状态条是矩形；一个格子打成一组

**样张**：p05.html、p06.html、p12.html、p17.html、p18.html

HTML 片段（取自 `samples/p05.html`）：

```html
<div class="c-cell c-cell--good" data-el="n1" data-fact="F01" style="left:calc(0 * var(--step)); width:calc(4 * var(--step) - var(--grid-gutter)); top:36px; height:403.2px;">
  <div class="c-cell__bar" data-part="bar"></div>
  <div class="c-cell__body">
    <div class="c-cell__label" data-part="label" data-field="label" data-role="label">次月留存</div>
    <div class="c-cell__value" data-part="value" data-field="value" data-role="number">42%</div>
    <div class="c-cell__tag c-tag c-tag--good" data-part="tag"><span data-field="compare.label" data-role="label">去年</span> <span data-field="compare.value" data-role="label">31%</span></div>
  </div>
</div>
```

## tag（`.c-tag`）

**干什么用**：方角浅底签子：类型签（修复绿 / 功能蓝 / 实验黄 / 基础设施青）、状态签（有效绿、无效灰、变差红）

**接 deck/2**：用途「数.sub、对比的改版前、节点.tag、表的状态列」；字段 `sub`、`labels.0 + rows.N.values.0`、`items.N.tag`、`rows.N.<状态列>`

**槽**

| 槽 | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `tag` | 签子 ≤ 10 字 | 486.4 | 跟着字长：字宽 + 左右各 0.14 英寸 | 17 |

**怎么长**：每格、每行一个；不换行。

**能放多少**：最多 1 个，舒服的是 1 个。

**模板写的用法**：无

**转 PPT 要注意**：填充矩形，字居中、加深色；不描边、不做胶囊

**样张**：p05.html、p06.html、p07.html、p09.html、p17.html、p18.html

HTML 片段（取自 `samples/p05.html`）：

```html
<div class="c-cell__tag c-tag c-tag--good" data-part="tag"><span data-field="compare.label" data-role="label">去年</span> <span data-field="compare.value" data-role="label">31%</span></div>
```

## list（`.c-list`）

**干什么用**：清单行（招牌）：左边方角浅底签子 · 事项加粗 · 一句说明 · 右边等宽时间；行间发丝线；收在 10.5 英寸，右边留白；--dense 表格用（带一行等宽表头），--plain 没有签子

**接 deck/2**：用途「节点（先后）、表（表格）、做法.items（结果配做法）」；字段 `items.N.tag`、`items.N.text`、`items.N.when`、`header.N`、`rows.N.M`

**槽**

| 槽 | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `title` | 事项 ≤ 20 字 | 1066.0 | 1.5 英寸到时间栏（10.5 英寸减 230 px） | 29 |
| `desc` | 说明一行 | 1066.0 | 同 title | 38 |
| `time` | 时间（季度、月份），等宽右对齐 | 230.0 | 10.5 英寸往左 230 px | 13 |
| `head` | 表头（等宽灰） | 1066.0 | 同各栏 | 38 |
| `item` | --plain 的一件事 | 1078.0 | 所在那一栏 | 29 |

**怎么长**：一条一行；≤ 6 行；表格 ≤ 5 行。

**能放多少**：最多 6 行，舒服的是 4 行。

**模板写的用法**：无

**转 PPT 要注意**：每行打成一组（块id.items.N 或 块id.rows.N）；行间线是单边 border 转成的线

**样张**：p07.html、p09.html、p18.html

HTML 片段（取自 `samples/p07.html`）：

```html
<div class="c-list" data-fact="F04 F05 F08" style="left:0; top:14.4px;">
  <div class="c-list-row" data-el="tl">
    <div class="c-list-row__tag"><span class="c-tag c-tag--sm c-tag--fix" data-part="tag" data-field="items.0.tag" data-role="label">止血</span></div>
    <div class="c-list-row__main"><div class="c-list-row__title" data-part="title" data-field="items.0.text" data-role="body">修好注册流程里 7 处断点</div></div>
    <div class="c-list-row__time t-meta" data-part="time" data-field="items.0.when" data-role="label">Q1</div>
  </div>
  <div class="c-list-row" data-el="tl.items.1">
    <div class="c-list-row__tag"><span class="c-tag c-tag--sm c-tag--feat" data-part="tag" data-field="items.1.tag" data-role="label">提效</span></div>
    <div class="c-list-row__main"><div class="c-list-row__title" data-part="title" data-field="items.1.text" data-role="body">新手引导改版，6 月上线</div></div>
    <div class="c-list-row__time t-meta" data-part="time" data-field="items.1.when" data-role="label">Q2</div>
  </div>
  <div class="c-list-row" data-el="tl.items.2">
    <div class="c-list-row__tag"><span class="c-tag c-tag--sm c-tag--exp" data-part="tag" data-field="items.2.tag" data-role="label">放量</span></div>
    <div class="c-list-row__main"><div class="c-list-row__title" data-part="title" data-field="items.2.text" data-role="body">老带新活动跑通</div></div>
    <div class="c-list-row__time t-meta" data-part="time" data-field="items.2.when" data-role="label">Q3</div>
  </div>
  <div class="c-list-row" data-el="tl.items.3">
    <div class="c-list-row__tag"><span class="c-tag c-tag--sm c-tag--infra" data-part="tag" data-field="items.3.tag" data-role="label">沉淀</span></div>
    <div class="c-list-row__main"><div class="c-list-row__title" data-part="title" data-field="items.3.text" data-role="body">实验平台交给 3 个兄弟组用</div></div>
    <div class="c-list-row__time t-meta" data-part="time" data-field="items.3.when" data-role="label">Q4</div>
  </div>
</div>
```

## next（`.c-next`）

**干什么用**：「下周重点」行：左边等宽编号或季度（蓝、粗），右边事项加粗，可跟一句灰说明；按基线对齐，行间虚线

**接 deck/2**：用途「条目（目录）、计划（结尾）」；字段 `items.N.no`、`items.N.title`、`items.N.text`、`items.N.when`

**槽**

| 槽 | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `no` | 编号 01、02…（结构色） | 165.6 | 左边距到 1.75 英寸 | 6 |
| `when` | 季度（结构色） | 165.6 | 同 no | 6 |
| `title` | 章名（24 磅粗） | 400.0 | 跟着字长 | 8 |
| `text` | 一句说明 ≤ 16 字（灰） | 900.0 | 章名后面到 10.5 英寸 | 25 |
| `plan` | 计划事项 ≤ 18 字（22 磅粗） | 1260.0 | 1.75 英寸到 10.5 英寸 | 28 |

**怎么长**：一条一行；≤ 6 行。

**能放多少**：最多 6 条，舒服的是 4 条。

**模板写的用法**：无

**转 PPT 要注意**：每行打成一组；虚线是单边 dashed border

**样张**：p02.html、p13.html

HTML 片段（取自 `samples/p02.html`）：

```html
<div class="c-next" style="left:0; top:8.4px;">
  <div class="c-next-row" data-el="toc">
    <span class="c-next-row__no" data-part="no" data-field="items.0.no" data-role="label">01</span>
    <span class="c-next-row__title" data-part="title" data-field="items.0.title" data-role="subtitle">结果</span>
    <span class="c-next-row__desc" data-part="text" data-field="items.0.text" data-role="body">次月留存从 31% 到 42%</span>
  </div>
  <div class="c-next-row" data-el="toc.items.1">
    <span class="c-next-row__no" data-part="no" data-field="items.1.no" data-role="label">02</span>
    <span class="c-next-row__title" data-part="title" data-field="items.1.title" data-role="subtitle">过程</span>
    <span class="c-next-row__desc" data-part="text" data-field="items.1.text" data-role="body">一年分三步</span>
  </div>
  <div class="c-next-row" data-el="toc.items.2">
    <span class="c-next-row__no" data-part="no" data-field="items.2.no" data-role="label">03</span>
    <span class="c-next-row__title" data-part="title" data-field="items.2.title" data-role="subtitle">数据</span>
    <span class="c-next-row__desc" data-part="text" data-field="items.2.text" data-role="body">6 月是转折点</span>
  </div>
  <div class="c-next-row" data-el="toc.items.3">
    <span class="c-next-row__no" data-part="no" data-field="items.3.no" data-role="label">04</span>
    <span class="c-next-row__title" data-part="title" data-field="items.3.title" data-role="subtitle">明年</span>
    <span class="c-next-row__desc" data-part="text" data-field="items.3.text" data-role="body">把实验平台做成公共能力</span>
  </div>
</div>
```

## chart-card（`.c-chart-card`）

**干什么用**：图表卡片：细线框里左上图名（15 磅粗）、右上等宽签、原生柱状图、图下一句注释

**接 deck/2**：用途「图表」；字段 `label`、`note`、`reference.label`、`categories`、`series`、`highlight`

**槽**

| 槽 | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `name` | 图名 | 1300.0 | 框内左右 0.35 英寸，减右上签 | 43 |
| `plot` | 原生图表占位（data-native=chart），盒子里的柱子只是预览 | — | — | — |
| `note` | 注释一句 ≤ 30 字 | 1646.4 | 框内左右 0.35 英寸 | 58 |

**怎么长**：一页一个；12 根柱子。

**能放多少**：最多 12 根柱子，舒服的是 12 根柱子。

**模板写的用法**：无

**转 PPT 要注意**：框是细线矩形；原生图表照 style.json 的 chart.bar

**样张**：p08.html

HTML 片段（取自 `samples/p08.html`）：

```html
<div class="c-chart-card" style="flex:1 1 auto; min-height:0;">
  <div class="c-chart-card__head">
    <div class="c-chart-card__name" data-part="name" data-el="c1.label" data-field="label" data-role="label">1–11 月次月留存（%）</div>
    <div class="c-chip c-chip--soft" data-part="chip" data-el="c1.reference" data-field="reference.label" data-role="label" style="margin-top:-2.9px;">去年 31%</div>
  </div>
  <div class="c-chart-card__plot" data-part="plot" data-el="c1" data-fact="F01" data-native="chart">
    <script type="application/json">{"kind": "column", "label": "1–11 月次月留存（%）", "unit": "%", "categories": ["1 月", "2 月", "3 月", "4 月", "5 月", "6 月", "7 月", "8 月", "9 月", "10 月", "11 月"], "series": [{"name": "次月留存", "values": [31, 30, 32, 33, 33, 38, 40, 41, 41, 42, 42]}], "highlight": [5], "note": "6 月是改版上线的月份", "reference": {"label": "去年 31%", "value": 31}}</script>
    <div class="c-chart-card__bars has-key">
      <div class="c-chart-card__slot"><div class="c-chart-card__val">31%</div><div class="c-chart-card__bar" style="height:65.90%;"></div></div>
      <div class="c-chart-card__slot"><div class="c-chart-card__val">30%</div><div class="c-chart-card__bar" style="height:63.78%;"></div></div>
      <div class="c-chart-card__slot"><div class="c-chart-card__val">32%</div><div class="c-chart-card__bar" style="height:68.03%;"></div></div>
      <div class="c-chart-card__slot"><div class="c-chart-card__val">33%</div><div class="c-chart-card__bar" style="height:70.15%;"></div></div>
      <div class="c-chart-card__slot"><div class="c-chart-card__val">33%</div><div class="c-chart-card__bar" style="height:70.15%;"></div></div>
      <div class="c-chart-card__slot"><div class="c-chart-card__val">38%</div><div class="c-chart-card__bar is-key" style="height:80.78%;"></div></div>
      <div class="c-chart-card__slot"><div class="c-chart-card__val">40%</div><div class="c-chart-card__bar" style="height:85.03%;"></div></div>
      <div class="c-chart-card__slot"><div class="c-chart-card__val">41%</div><div class="c-chart-card__bar" style="height:87.16%;"></div></div>
      <div class="c-chart-card__slot"><div class="c-chart-card__val">41%</div><div class="c-chart-card__bar" style="height:87.16%;"></div></div>
      <div class="c-chart-card__slot"><div class="c-chart-card__val">42%</div><div class="c-chart-card__bar" style="height:89.29%;"></div></div>
      <div class="c-chart-card__slot"><div class="c-chart-card__val">42%</div><div class="c-chart-card__bar" style="height:89.29%;"></div></div>
    </div>
…（同上，按条数重复）
</div>
```

## quote（`.c-quote`）

**干什么用**：引语：左边一条蓝色细竖线，右边引语（34 磅常规，开头的「悬挂），下面出处

**接 deck/2**：用途「引语」；字段 `text`、`source`

**槽**

| 槽 | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `bar` | 竖线（结构色） | — | — | — |
| `text` | 引语 ≤ 32 字，按意思断两行 | 1657.0 | 竖线右 0.15 英寸到右边距 | 24 |
| `source` | 出处一行 | 1590.0 | 和引语第二行左边对齐 | 56 |

**怎么长**：一页一段；两行。

**能放多少**：最多 2 行引语，舒服的是 2 行引语。

**模板写的用法**：无

**转 PPT 要注意**：引语固定行距 48 磅；首行负缩进

**样张**：p10.html

HTML 片段（取自 `samples/p10.html`）：

```html
<div class="c-quote" data-el="q1" style="left:0; right:0; top:375.8px;">
  <div class="c-quote__bar" data-part="bar"></div>
  <div class="c-quote__text" data-part="text" data-field="text" data-role="quote" data-keep-lines>「注册流程顺了以后，<br>客服关于注册的投诉少了很多。」</div>
  <div class="c-quote__source" data-part="source" data-ref="q1.source" data-role="label">——客服组周报，2026 年 5 月</div>
</div>
```

## blocker（`.c-blocker`）

**干什么用**：卡点（待核）：左边一根警黄色线，数字和名字（18 磅粗），一句为什么还没核

**接 deck/2**：用途「待核」；字段 `items.N.text`、`items.N.why`

**槽**

| 槽 | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `bar` | 警黄色线 | — | — | — |
| `text` | 待核的数和名字 | 812.0 | 左半页（6 栏）减左 0.3 英寸 | 22 |
| `why` | 为什么还没核 | 812.0 | 同上 | 29 |

**怎么长**：一条一块；≤ 3 条。

**能放多少**：最多 3 条待核，舒服的是 2 条待核。

**模板写的用法**：无

**转 PPT 要注意**：色线是矩形；每条打成一组

**样张**：p14.html

HTML 片段（取自 `samples/p14.html`）：

```html
<div class="c-blocker" data-el="todo">
  <div class="c-blocker__bar" data-part="bar"></div>
  <div class="c-blocker__title" data-part="text" data-field="items.0.text" data-role="body">客户满意度 95%</div>
  <div class="c-blocker__why" data-part="why" data-field="items.0.why" data-role="label">口述，周报里没找到</div>
</div>
```

## assume-list（`.c-assume-list`）

**干什么用**：「我替你假设了这些：」加一条条假设，标题下一根线，行间发丝线

**接 deck/2**：用途「假设」；字段 `items.N`

**槽**

| 槽 | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `head` | 固定标题 | 760.8 | 右半页（7.45 英寸起到右边距） | 21 |
| `item` | 一条假设 ≤ 14 字 | 760.8 | 同上 | 21 |

**怎么长**：一条一行；≤ 5 条。

**能放多少**：最多 5 条，舒服的是 3 条。

**固定字**（`data-field="fixed"`，在 style.json 的 `fixed_text` 里）：「我替你假设了这些：」待核页右栏的标题

**模板写的用法**：无

**转 PPT 要注意**：线 + 文本框

**样张**：p14.html

HTML 片段（取自 `samples/p14.html`）：

```html
<div class="c-assume-list" data-el="asm" style="left:986.4px; right:0; top:14.4px;">
  <div class="c-assume-list__head" data-part="head" data-field="fixed" data-role="label">我替你假设了这些：</div>
  <div class="c-assume-list__item" data-part="item" data-field="items.0" data-role="body">听众是部门负责人和 HR</div>
  <div class="c-assume-list__item" data-part="item" data-field="items.1" data-role="body">时长 15 分钟</div>
  <div class="c-assume-list__item" data-part="item" data-field="items.2" data-role="body">和去年比只做了有数的两项</div>
</div>
```

## picture-card（`.c-picture-card`）

**干什么用**：截图卡片：和图表一样的细线框，图片方角、按要说的那块裁，图下一句注释

**接 deck/2**：用途「图」；字段 `image`、`caption`

**槽**

| 槽 | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `image` | 图片 | — | — | — |
| `caption` | 注释一句 ≤ 30 字 | 1646.4 | 框内左右 0.35 英寸 | 58 |

**怎么长**：一页一张；两张并排时两个框等宽；注释一行。

**能放多少**：最多 2 张图，舒服的是 1 张图。

**模板写的用法**：无

**转 PPT 要注意**：框是细线矩形，图片 object-fit contain

**样张**：p11.html

HTML 片段（取自 `samples/p11.html`）：

```html
<div class="c-picture-card" data-el="img" style="left:0; right:0; top:0; bottom:7.2px;">
  <div class="c-picture-card__img" data-part="image" style="margin-top:0;"><img src="../assets/%E6%96%B0%E6%89%8B%E5%BC%95%E5%AF%BC%E5%8D%A0%E4%BD%8D.png" alt=""></div>
  <div class="c-chart-card__note" data-part="caption" data-field="caption" data-role="caption">占位图，仅演示图片页排法。</div>
</div>
```

## fix-row（`.c-fix-row`）

**干什么用**：问题 → 解法：一行一对，左边问题（灰），中间等宽箭头，右边做法（粗黑）；上面一行等宽栏名

**接 deck/2**：用途「问题、做法」；字段 `问题.text`、`做法.text`

**槽**

| 槽 | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `problem` | 问题一句 | 837.6 | 内容区宽减箭头栏 72 px，对半分 | 23 |
| `arrow` | 箭头记号 → | 72.0 | 中间箭头栏 | 2 |
| `fix` | 做法一句 | 837.6 | 同上 | 23 |

**怎么长**：一对一行；≤ 5 对。

**能放多少**：最多 5 对，舒服的是 3 对。

**固定字**（`data-field="fixed"`，在 style.json 的 `fixed_text` 里）：「问题」问题 → 解法页左栏的栏名（等宽灰）；「做法」问题 → 解法页右栏的栏名（等宽灰）

**模板写的用法**：无

**转 PPT 要注意**：每段字单独一个块（问题、做法各一个块）

**样张**：p16.html

HTML 片段（取自 `samples/p16.html`）：

```html
<div class="c-fix-row">
  <div class="c-fix-row__problem" data-part="problem" data-el="p1" data-field="text" data-role="body" data-fact="F04">注册流程里有 7 处断点</div>
  <div class="c-fix-row__arrow" data-part="arrow" data-el="pf-arrow-0" data-field="mark" data-role="body">→</div>
  <div class="c-fix-row__fix" data-part="fix" data-el="m1" data-field="text" data-role="body" data-fact="F04">逐个修好，Q1 完成</div>
</div>
```

## summary（`.c-summary`）

**干什么用**：概述那一段话：30 磅常规，收在 10.5 英寸，在内容区竖直居中

**接 deck/2**：用途「说明」；字段 `text`

**槽**

| 槽 | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `text` | 一段话 ≤ 80 字 | 1425.6 | 左边距到 10.5 英寸 | 23 |

**怎么长**：一页一段；四行内。

**能放多少**：最多 1 段，舒服的是 1 段。

**模板写的用法**：无

**转 PPT 要注意**：一个文本框

**样张**：p15.html

HTML 片段（取自 `samples/p15.html`）：

```html
<div class="c-summary" data-part="text" data-el="s1" data-field="text" data-role="body" data-fact="F01 F04 F05" style="left:0; width:var(--list-right); top:180px;">今年先修好注册流程里的 7 处断点，再把新手引导从 7 步改成 3 步。6 月改版上线后，次月留存从 5 月的 33% 升到 38%，11 月到 42%。</div>
```

## method（`.c-method`）

**干什么用**：结果配做法的做法那一侧：等宽灰「主要靠」+ 细线，下面一件一行（list --plain）

**接 deck/2**：用途「做法（label + items）」；字段 `label`、`items.N.text`

**槽**

| 槽 | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `label` | 做法块的 label | 1078.0 | 格子右边半栏起到右边距 | 38 |

**怎么长**：一块；≤ 4 件。

**能放多少**：最多 4 件，舒服的是 3 件。

**模板写的用法**：无

**转 PPT 要注意**：标题行 + 清单

**样张**：p18.html

HTML 片段（取自 `samples/p18.html`）：

```html
<div class="c-method" data-el="m1" data-fact="F04 F05 F08" style="left:calc(4 * var(--step) + var(--step) / 2); right:0; top:36px;">
  <div class="c-method-head"><span class="t-meta" data-part="label" data-field="label" data-role="label">主要靠</span></div>
  <div class="c-list c-list--plain" style="width:auto;">
    <div class="c-list-row"><div class="c-list-row__title" data-part="item" data-field="items.0.text" data-role="body">修好注册流程里 7 处断点</div></div>
    <div class="c-list-row"><div class="c-list-row__title" data-part="item" data-field="items.1.text" data-role="body">新手引导从 7 步改成 3 步</div></div>
    <div class="c-list-row"><div class="c-list-row__title" data-part="item" data-field="items.2.text" data-role="body">老带新活动跑通</div></div>
  </div>
</div>
```
