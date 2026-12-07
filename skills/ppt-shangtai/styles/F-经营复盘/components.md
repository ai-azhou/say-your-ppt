# F 经营复盘 · 组件

每个组件一节：干什么用、接 deck/2 的哪种块、HTML 片段、槽、怎么长、能放多少、固定字、转 PPT 要注意什么。
样式都在 `style/components.css`；页面只摆组件、定位置。字号写的是发给领导版（样张）的磅数，上台版由 `components.css` 开头 `body[data-variant="stage"]` 那一段抬到下限（正文 18 磅、标签 14 磅）。
槽的宽度是从栅格或组件内框推出来的，不是照示例字量的；每行字数按发给领导版的字号算。

## runhead（`.c-runhead`）

**干什么用**：书眉：报告名 · 组名（页眉细线上面左边）

**接 deck/2 的块**：meta.report、meta.team

**HTML 片段**（取自 `samples/p02.html`）：

```html
<div class="c-runhead t-chrome" data-el="frame-head" data-role="footnote"><span data-part="report" data-field="frame">2026 年度述职</span><span data-field="mark"> · </span><span data-part="team" data-field="frame">用户增长组</span></div>
```

**槽**：

| 槽 `data-part` | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `report` | meta.report | 1152 px | 书眉框 8.0 英寸 | 54 |
| `team` | meta.team | 1152 px | 同上 | 54 |

**怎么长**：每页一个（深色页除外）；不折行。

**能放多少**：最多 1 行，舒服的是 1 行。

**固定字（白名单 fixed_text）**：无

**模板写的用法**：无

**转 PPT 要注意**：frame 层文本框

**来自原稿第几页**：2、3、4、5、6、7、8、9、10、11、12

## chapter（`.c-chapter`）

**干什么用**：书眉右边：本页章名（粗）

**接 deck/2 的块**：页面的 chapter

**HTML 片段**（取自 `samples/p04.html`）：

```html
<div class="c-chapter t-chrome" data-el="frame-chapter" data-field="frame" data-role="footnote" data-part="chapter">结果</div>
```

**槽**：

| 槽 `data-part` | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `chapter` | 章名（meta.chapters[].title） | 432 px | 章名框 4.0 英寸 | 20 |

**怎么长**：每页一个（深色页、待核页除外）；不折行。

**能放多少**：最多 1 个，舒服的是 1 个。

**固定字（白名单 fixed_text）**：无

**模板写的用法**：无

**转 PPT 要注意**：frame 层文本框，右对齐

**来自原稿第几页**：4、5、6、7、8、9、10、11

## pagerule（`.c-pagerule`）

**干什么用**：页眉、页脚两条细线（0.75 磅 CBD5E1，边距到边距）

**接 deck/2 的块**：—

**HTML 片段**（取自 `samples/p02.html`）：

```html
<i class="c-pagerule is-head" data-part="rule"></i>
```

**槽**：

| 槽 `data-part` | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `rule` | 一根线 | — | — | — |

**怎么长**：每页两根（深色页除外）；不长。

**能放多少**：最多 2 根，舒服的是 2 根。

**固定字（白名单 fixed_text）**：无

**模板写的用法**：无

**转 PPT 要注意**：frame 层线

**来自原稿第几页**：2、3、4、5、6、7、8、9、10、11、12

## footer（`.c-footer`）

**干什么用**：页脚：左下出处、右下两位页码（等宽数字）

**接 deck/2 的块**：页面的 source；页码

**HTML 片段**（取自 `samples/p02.html`）：

```html
<div class="c-footer" data-area="footer"><div class="c-footer__source"></div><div class="c-footer__folio t-foot" data-el="frame-folio" data-field="frame" data-role="footnote" data-part="folio">02</div></div>
```

**槽**：

| 槽 `data-part` | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `source` | 出处（页面 source） | 1380 px | 通栏减页码格 1.25 英寸和 1.5 英寸留白 | 69 |
| `folio` | 两位页码 | 180 px | 页码格 1.25 英寸 | 9 |

**怎么长**：每页一个（深色页除外）；不折行。

**能放多少**：最多 1 行，舒服的是 1 行。

**固定字（白名单 fixed_text）**：无

**模板写的用法**：无

**转 PPT 要注意**：frame 层；data-area=footer

**来自原稿第几页**：2、3、4、5、6、7、8、9、10、11、12

## heading（`.c-heading`）

**干什么用**：标题：写结果和方向（28 粗，顶对齐）

**接 deck/2 的块**：页面 title；目录页用白名单「目录」

**HTML 片段**（取自 `samples/p02.html`）：

```html
<header class="c-heading" data-area="title"><h1 class="c-heading__title" data-el="title" data-field="fixed" data-role="title" data-part="title">目录</h1></header>
```

**槽**：

| 槽 `data-part` | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `title` | 页面 title | 1776 px | 左右边距之间 | 31 |

**怎么长**：每页一个（深色页、结论大字、引语页除外）；最多两行，口径行跟着往下。

**能放多少**：最多 2 行，舒服的是 1 行。

**固定字（白名单 fixed_text）**：「目录」

**模板写的用法**：无

**转 PPT 要注意**：文本框

**来自原稿第几页**：2、5、6、7、8、9、11、12

## body（`.c-body`）

**干什么用**：内容区：从口径行（1.58 英寸）到页脚细线上方 0.25 英寸；左边标签栏 1.45 英寸，正文栏从 2.0 英寸起

**接 deck/2 的块**：—

**HTML 片段**（取自 `samples/p01.html`）：

```html
<section class="c-body is-dark" data-area="body">
      <div class="c-cover cover">
        <i class="c-cover__bar" data-part="bar"></i>
        <p class="c-cover__kicker" data-el="k1" data-field="text" data-role="label" data-part="kicker">2026 年度述职</p>
        <h1 class="c-cover__title" data-el="title" data-field="title" data-role="display" data-part="title">把新用户留下来</h1>
        <p class="c-cover__sub" data-el="sub" data-field="text" data-role="subtitle" data-part="sub">次月留存从 31% 提到 42%</p>
        <p class="c-cover__more" data-el="x1" data-field="text" data-role="body" data-show="handout" data-part="more">这里记录用户增长组 2026 年的工作，数据覆盖 1–11 月。</p>
      </div>
      <p class="c-coverfoot foot-l" data-el="by" data-field="text" data-role="footnote" data-part="byline">用户增长组 · 林一 · 2026 年 12 月</p>
      <p class="c-coverfoot foot-r" data-el="bs" data-field="text" data-role="footnote" data-part="basis">数据期：2026 年 1–11 月</p>
    </section>
```

**槽**：没有放字的槽（只管排版或整张表）。

**怎么长**：每页一个；不长。

**能放多少**：最多 1 个，舒服的是 1 个。

**固定字（白名单 fixed_text）**：无

**模板写的用法**：无

**转 PPT 要注意**：只定位置

**来自原稿第几页**：1、2、3、4、5、6、7、8、9、10、11、12

## basis（`.c-basis`）

**干什么用**：口径行：和谁比、数据期；前半句 text_2，后半句 text_3；图表页写图名原句和参照线，表格页写状态图例

**接 deck/2 的块**：口径 text；图表 label / reference.label

**HTML 片段**（取自 `samples/p05.html`）：

```html
<p class="c-basis" data-el="bs" data-field="text" data-role="label" data-part="basis">对比口径：去年<span class="c-basis__rest">　·　数据期：2026 年 1–11 月</span></p>
```

**槽**：

| 槽 `data-part` | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `basis` | 口径 text，或图表 label + 参照线 | 1776 px | 左右边距之间 | 74 |

**怎么长**：有数的页一行；不折行。

**能放多少**：最多 1 行，舒服的是 1 行。

**固定字（白名单 fixed_text）**：「虚线：」

**模板写的用法**：无

**转 PPT 要注意**：一个文本框，两种字色

**来自原稿第几页**：5、6、8、9

## why（`.c-why`）

**干什么用**：原因行：一根细线；左边标签（原因 / 要点 / 说明）和依据，右边材料原句（第一段粗）

**接 deck/2 的块**：原因 text / evidence；要记住的 text；补充 text

**HTML 片段**（取自 `samples/p02.html`）：

```html
<div class="c-why" data-el="x1" data-show="handout"><div class="c-why__label" data-part="label"><span data-field="fixed" data-role="label">说明</span></div><p class="c-why__text is-dim" data-field="text" data-role="body" data-part="text">先交代结果和过程，再用月度数据说明 6 月的变化，并列出明年的计划。</p></div>
```

**槽**：

| 槽 `data-part` | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `label` | 标签（白名单「原因」「要点」「说明」）+ 依据（原因 evidence，前缀「依据：」） | 216 px | 标签栏 1.45 英寸 + 0.05 | 8 |
| `text` | 原因 text / 要记住的 text / 补充 text | 1560 px | 正文栏：2.0 英寸到右边距 | 48 |

**怎么长**：每页同一个位置（5.42 英寸），最多 4 行；发给领导版补的那句也放这里（标签「说明」）；多了往上让，内容区跟着变矮。

**能放多少**：最多 4 行，舒服的是 2 行。

**固定字（白名单 fixed_text）**：「原因」、「要点」、「说明」、「依据：」

**模板写的用法**：无

**转 PPT 要注意**：线 + 每格一个文本框，一行打一组

**来自原稿第几页**：5、7、8

## hero（`.c-hero`）

**干什么用**：主角「从多少到多少」：指标名，旧数（36 灰）→ 新数（80 粗蓝）同一基线，下面一行对比口径

**接 deck/2 的块**：数 value / label / compare；对比 rows[hero] / labels

**HTML 片段**（取自 `samples/p05.html`）：

```html
<div class="c-hero hero"><p class="c-hero__name" data-field="label" data-role="label" data-part="name">次月留存</p><p class="c-hero__line" data-part="line"><span class="c-hero__old" data-field="compare.value" data-role="number">31%</span><span class="c-hero__arrow" data-field="mark" data-role="number">→</span><span class="c-hero__new" data-field="value" data-role="number-hero">42%</span></p><p class="c-hero__caption" data-field="compare.label" data-role="label" data-part="caption">去年</p></div>
```

**槽**：

| 槽 `data-part` | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `name` | 指标名（数 label / 对比 rows.label） | 676.8 px | 主角块 4.7 英寸 | 22 |
| `line` | 旧数（compare.value / values.0）、箭头（mark）、新数（value / values.1） | 676.8 px | 同上 | 4 |
| `caption` | 对比口径（compare.label，或对比 labels） | 676.8 px | 同上 | 28 |

**怎么长**：一页一个；数长了字号按 36/80 → 32/66 → 28/54 往下退。

**能放多少**：最多 1 个主角，舒服的是 1 个主角。

**固定字（白名单 fixed_text）**：无

**模板写的用法**：无

**转 PPT 要注意**：三段字；新数蓝只给 key 那个块

**来自原稿第几页**：5、6

## score（`.c-score`）

**干什么用**：记分卡 / 对比表的一行：线 + 字拼（每一行能单独点出来）；表头上下、表尾 1 磅 Ink 线，行间细线，隔行浅灰；正在讲的那一行左边蓝条、新数蓝

**接 deck/2 的块**：数 label / value / compare / sub；对比 rows

**HTML 片段**（取自 `samples/p05.html`）：

```html
<div class="c-score c-score__row is-head score" data-el="n1.head" style="top: 0;"><span class="c-score__head" data-field="fixed" data-role="label">指标</span><span class="c-score__head is-num"></span><span class="c-score__head is-num" data-ref="n1.compare.label" data-role="label">去年</span><span class="c-score__head is-note" data-field="fixed" data-role="label">说明</span></div>
```

**槽**：

| 槽 `data-part` | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `bar` | 正在讲的那一行左边的蓝条（0.05 英寸） | — | — | — |

**怎么长**：一个指标一行；行多了换小一号或拆页。

**能放多少**：最多 6 行，舒服的是 4 行。

**固定字（白名单 fixed_text）**：「指标」、「说明」

**模板写的用法**：无

**转 PPT 要注意**：每行一组，底色用矩形，线单画，每格一个文本框。数字栏用微软雅黑右对齐，中文单位也用同一款字体。

**来自原稿第几页**：5、6

## toc（`.c-toc`）

**干什么用**：目录、并列：一条一行，编号（灰、等宽数字）、粗名称、冒号、一句话；上下 Ink 线，行间细线

**接 deck/2 的块**：条目 items（no / title / text）

**HTML 片段**（取自 `samples/p02.html`）：

```html
<div class="c-toc toc">
          <div class="c-toc__row" data-el="toc.items.0"><span class="c-toc__no" data-field="items.0.no" data-role="label" data-part="no">01</span><p class="c-toc__text" data-part="text"><span class="c-toc__name" data-field="items.0.title" data-role="body">结果</span><span class="c-toc__name" data-field="mark" data-role="body">：</span><span data-field="items.0.text" data-role="body">次月留存从 31% 到 42%</span></p></div>
          <div class="c-toc__row" data-el="toc.items.1"><span class="c-toc__no" data-field="items.1.no" data-role="label" data-part="no">02</span><p class="c-toc__text" data-part="text"><span class="c-toc__name" data-field="items.1.title" data-role="body">过程</span><span class="c-toc__name" data-field="mark" data-role="body">：</span><span data-field="items.1.text" data-role="body">一年分三步</span></p></div>
          <div class="c-toc__row" data-el="toc.items.2"><span class="c-toc__no" data-field="items.2.no" data-role="label" data-part="no">03</span><p class="c-toc__text" data-part="text"><span class="c-toc__name" data-field="items.2.title" data-role="body">数据</span><span class="c-toc__name" data-field="mark" data-role="body">：</span><span data-field="items.2.text" data-role="body">6 月是转折点</span></p></div>
          <div class="c-toc__row" data-el="toc.items.3"><span class="c-toc__no" data-field="items.3.no" data-role="label" data-part="no">04</span> …
```

**槽**：

| 槽 `data-part` | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `no` | 编号（条目 no） | 108 px | 编号栏 0.75 英寸 | 3 |
| `text` | 名称 + ：+ 一句话（条目 title / text） | 1668 px | 通栏减编号栏 | 41 |

**怎么长**：一条一行，几行平分高度；一句话一行；并列页说明两行内。

**能放多少**：最多 5 条，舒服的是 4 条。

**固定字（白名单 fixed_text）**：无

**模板写的用法**：无

**转 PPT 要注意**：每行一组；冒号写成 mark

**来自原稿第几页**：2

## dark（`.c-dark`）

**干什么用**：深色整版底（封面、章节页）

**接 deck/2 的块**：—

**HTML 片段**（取自 `samples/p01.html`）：

```html
<div class="c-dark" data-part="dark"></div>
```

**槽**：

| 槽 `data-part` | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `dark` | 满版深色矩形 | — | — | — |

**怎么长**：深色页一个；不长。

**能放多少**：最多 1 个，舒服的是 1 个。

**固定字（白名单 fixed_text）**：无

**模板写的用法**：无

**转 PPT 要注意**：bg 层矩形

**来自原稿第几页**：1、3

## cover（`.c-cover`）

**干什么用**：封面：浅灰短线、报告名、主张（50 粗白）、一行结果

**接 deck/2 的块**：小标、页面 title、副标题、补充

**HTML 片段**（取自 `samples/p01.html`）：

```html
<div class="c-cover cover">
        <i class="c-cover__bar" data-part="bar"></i>
        <p class="c-cover__kicker" data-el="k1" data-field="text" data-role="label" data-part="kicker">2026 年度述职</p>
        <h1 class="c-cover__title" data-el="title" data-field="title" data-role="display" data-part="title">把新用户留下来</h1>
        <p class="c-cover__sub" data-el="sub" data-field="text" data-role="subtitle" data-part="sub">次月留存从 31% 提到 42%</p>
        <p class="c-cover__more" data-el="x1" data-field="text" data-role="body" data-show="handout" data-part="more">这里记录用户增长组 2026 年的工作，数据覆盖 1–11 月。</p>
      </div>
```

**槽**：

| 槽 `data-part` | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `bar` | 浅灰短线 | — | — | — |
| `kicker` | 小标 text | 1656 px | 封面文字框 11.5 英寸 | 55 |
| `title` | 页面 title | 1656 px | 同上 | 16 |
| `sub` | 副标题 text | 1656 px | 同上 | 41 |
| `more` | 补充 text（show=handout） | 1656 px | 同上 | 51 |

**怎么长**：封面一个；主张最多两行。

**能放多少**：最多 2 行主张，舒服的是 1 行主张。

**固定字（白名单 fixed_text）**：无

**模板写的用法**：无

**转 PPT 要注意**：每段一个文本框

**来自原稿第几页**：1

## coverfoot（`.c-coverfoot`）

**干什么用**：封面左下署名、右下数据期

**接 deck/2 的块**：署名 text；口径 text

**HTML 片段**（取自 `samples/p01.html`）：

```html
<p class="c-coverfoot foot-l" data-el="by" data-field="text" data-role="footnote" data-part="byline">用户增长组 · 林一 · 2026 年 12 月</p>
```

**槽**：

| 槽 `data-part` | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `byline` | 署名 text | 1008 px | 左下框 7.0 英寸 | 42 |
| `basis` | 口径 text（数据期） | 720 px | 右下框 5.0 英寸 | 30 |

**怎么长**：封面一组；不折行。

**能放多少**：最多 2 段，舒服的是 2 段。

**固定字（白名单 fixed_text）**：无

**模板写的用法**：无

**转 PPT 要注意**：两个文本框

**来自原稿第几页**：1

## section（`.c-section`）

**干什么用**：章节页：章号（44 灰）、通栏细线、章名（44 粗白）、一句话

**接 deck/2 的块**：章节 no / title / text

**HTML 片段**（取自 `samples/p03.html`）：

```html
<div class="c-section sec" data-el="sec">
        <p class="c-section__no" data-field="no" data-role="number" data-part="no">01</p>
        <i class="c-section__rule" data-part="rule"></i>
        <h2 class="c-section__title" data-field="title" data-role="display" data-part="title">结果</h2>
        <p class="c-section__text" data-field="text" data-role="subtitle" data-part="text">先说结论，再说怎么做到的</p>
      </div>
```

**槽**：

| 槽 `data-part` | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `no` | 章节 no | 1656 px | 文字框 11.5 英寸 | 18 |
| `rule` | 通栏细线 | — | — | — |
| `title` | 章节 title | 1656 px | 同上 | 18 |
| `text` | 章节 text | 1656 px | 同上 | 41 |

**怎么长**：章节页一个；章名最多两行。

**能放多少**：最多 2 行，舒服的是 1 行。

**固定字（白名单 fixed_text）**：无

**模板写的用法**：无

**转 PPT 要注意**：每段一个文本框

**来自原稿第几页**：3

## statement（`.c-statement`）

**干什么用**：结论大字：引子（28 灰）+ 一句结论（96 粗）

**接 deck/2 的块**：结论 lead / text

**HTML 片段**（取自 `samples/p04.html`）：

```html
<div class="c-statement st" data-el="st" data-fact="F05">
        <p class="c-statement__lead" data-field="lead" data-role="subtitle" data-part="lead">这一年最重要的一件事：</p>
        <p class="c-statement__text" data-field="text" data-role="display" data-part="text">新手引导改版</p>
      </div>
```

**槽**：

| 槽 `data-part` | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `lead` | 结论 lead | 1776 px | 左右边距之间 | 31 |
| `text` | 结论 text | 1776 px | 同上 | 9 |

**怎么长**：一页一个；一行 ≤ 8 字；长了换 72 磅两行。

**能放多少**：最多 2 行，舒服的是 1 行。

**固定字（白名单 fixed_text）**：无

**模板写的用法**：无

**转 PPT 要注意**：两个文本框

**来自原稿第几页**：4

## timeline（`.c-timeline`）

**干什么用**：时间线：一根灰轴上几个节点

**接 deck/2 的块**：节点 items

**HTML 片段**（取自 `samples/p07.html`）：

```html
<div class="c-timeline tl" data-fact="F04 F05 F08">
            <div class="c-node" data-el="tl.items.0"><p class="c-node__when" data-field="items.0.when" data-role="label" data-part="when">Q1</p><i class="c-node__dot" data-part="dot"></i><p class="c-node__tag" data-field="items.0.tag" data-role="label" data-part="tag">止血</p><p class="c-node__text" data-field="items.0.text" data-role="body" data-part="text">修好注册流程里<br>7 处断点</p></div>
            <div class="c-node is-hero" data-el="tl.items.1"><p class="c-node__when" data-field="items.1.when" data-role="label" data-part="when">Q2</p><i class="c-node__dot" data-part="dot"></i><p class="c-node__tag" data-field="items.1.tag" data-role="label" data-part="tag">提效</p><p class="c-node__text" data-field="items.1.text" data-role="body" data-part="text">新手引导改版，<br>6 月上线</p></div>
            <div class="c-node" data-el="tl.items.2"><p class="c-node__when" data-field="items.2.when" data-role="label" data-part="when">Q3</p><i class="c-node__dot" data-part="dot"></i><p class="c-node__tag" data-field="items.2.tag" data-role="label" data-part="tag">放量</p><p class="c-node__text" data-field="items.2.text" data-role="body" data-part="text">老带新活动跑通</p></div>
            <div class="c-node" data-el="tl.items.3"><p class="c-node__when" data-field="items.3.when" data-role="label" data-part="when">Q4</p><i class="c-node__dot" data-part="dot"></i><p c …
```

**槽**：没有放字的槽（只管排版或整张表）。

**怎么长**：一页一个；节点多了变窄。

**能放多少**：最多 5 个节点，舒服的是 4 个节点。

**固定字（白名单 fixed_text）**：无

**模板写的用法**：无

**转 PPT 要注意**：轴是一根线

**来自原稿第几页**：7

## node（`.c-node`）

**干什么用**：时间线的一个节点：季度字、圆点（正在讲的实心蓝）、阶段名、说明

**接 deck/2 的块**：节点 items（when / tag / text / hero）

**HTML 片段**（取自 `samples/p07.html`）：

```html
<div class="c-node" data-el="tl.items.0"><p class="c-node__when" data-field="items.0.when" data-role="label" data-part="when">Q1</p><i class="c-node__dot" data-part="dot"></i><p class="c-node__tag" data-field="items.0.tag" data-role="label" data-part="tag">止血</p><p class="c-node__text" data-field="items.0.text" data-role="body" data-part="text">修好注册流程里<br>7 处断点</p></div>
```

**槽**：

| 槽 `data-part` | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `when` | 节点 when | 400.8 px | 一格 2.78 英寸（四等分减 0.3 英寸间距） | 11 |
| `dot` | 圆点 | — | — | — |
| `tag` | 节点 tag | 400.8 px | 同上 | 9 |
| `text` | 节点 text | 400.8 px | 同上 | 12 |

**怎么长**：一个节点一格；说明两行内。

**能放多少**：最多 5 个，舒服的是 4 个。

**固定字（白名单 fixed_text）**：无

**模板写的用法**：无

**转 PPT 要注意**：圆是椭圆形状；每格一组

**来自原稿第几页**：7

## quote（`.c-quote`）

**干什么用**：引语：左边标签「原话」，右边引语（36，固定 54 磅行距，引号和正文一起排在正文栏里，不悬挂），下面出处

**接 deck/2 的块**：引语 text / source

**HTML 片段**（取自 `samples/p10.html`）：

```html
<div class="c-quote q1" data-el="q1">
        <p class="c-quote__label t-tag" data-field="fixed" data-role="label" data-part="label">原话</p>
        <p class="c-quote__text" data-field="text" data-role="quote" data-part="text">「注册流程顺了以后，<br>客服关于注册的投诉少了很多。」</p>
        <p class="c-quote__src" data-ref="q1.source" data-role="footnote" data-part="source">——客服组周报，2026 年 5 月</p>
      </div>
```

**槽**：

| 槽 `data-part` | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `label` | 白名单「原话」 | 216 px | 标签栏 | 8 |
| `text` | 引语 text | 1560 px | 正文栏 | 21 |
| `source` | 引语 source | 1560 px | 正文栏 | 48 |

**怎么长**：一页一个；两行内。

**能放多少**：最多 2 行，舒服的是 2 行。

**固定字（白名单 fixed_text）**：「原话」

**模板写的用法**：无

**转 PPT 要注意**：三个文本框

**来自原稿第几页**：10

## table（`.c-table`）

**干什么用**：原生表格：表头 12 粗灰字，表头上下、表尾 Ink 线，行间细线，隔行浅灰；状态栏放最前，记号和字一起出现

**接 deck/2 的块**：表 header / rows / status；待核 items；假设 items

**HTML 片段**（取自 `samples/p09.html`）：

```html
<table class="c-table tb" data-el="tb" data-fact="F02">
            <colgroup><col class="c0"><col class="c1"><col class="c2"><col></colgroup>
            <tr><th data-field="header.2" data-role="label">结果</th><th data-field="header.0" data-role="label">实验</th><th data-field="header.1" data-role="label">上线月份</th><th data-field="header.3" data-role="label">看哪个指标</th></tr>
          <tr><td class="t-good" data-role="body"><span data-field="mark">● </span><span data-field="rows.0.2">有效</span></td><td data-field="rows.0.0" data-role="body">新手引导三步版</td><td data-field="rows.0.1" data-role="body">6 月</td><td data-field="rows.0.3" data-role="body">次月留存</td></tr>
          <tr><td class="t-good" data-role="body"><span data-field="mark">● </span><span data-field="rows.1.2">有效</span></td><td data-field="rows.1.0" data-role="body">注册页去掉手机验证</td><td data-field="rows.1.1" data-role="body">2 月</td><td data-field="rows.1.3" data-role="body">注册完成率</td></tr>
          <tr><td class="t-good" data-role="body"><span data-field="mark">● </span><span data-field="rows.2.2">有效</span></td><td data-field="rows.2.0" data-role="body">老带新双向奖励</td><td data-field="rows.2.1" data-role="body">8 月</td><td data-field="rows.2.3" data-role="body">新增付费</td></tr>
          <tr><td class="t-bad" data-role="body"><span data-field="mark">■ </span><span data-field="rows.3.2">无效</span></td><td data-field="rows.3.0" data-r …
```

**槽**：没有放字的槽（只管排版或整张表）。

**怎么长**：一页一张（待核页左右两张，不铺隔行灰）；行多了拆页。

**能放多少**：最多 6 行，舒服的是 5 行。

**固定字（白名单 fixed_text）**：「数字」、「说明」、「我替你假设了这些：」

**模板写的用法**：无

**转 PPT 要注意**：原生表格；● ■ 记号是单独一段 mark

**来自原稿第几页**：9、12

## plan（`.c-plan`）

**干什么用**：计划：时间 / 做什么 / 负责，线 + 字拼（每一行能单独点出来），隔行浅灰

**接 deck/2 的块**：计划 items

**HTML 片段**（取自 `samples/p13.html`）：

```html
<div class="c-plan" data-fact="F08">
          <div class="c-plan__head" data-el="plan.head"><span class="t-head" data-field="fixed" data-role="label">时间</span><span class="t-head" data-field="fixed" data-role="label">做什么</span></div>
          <div class="c-plan__row" data-el="plan.items.0"><span class="c-plan__when" data-field="items.0.when" data-role="body" data-part="when">Q1</span><span data-field="items.0.text" data-role="body" data-part="text">开放给 5 个业务组</span></div>
          <div class="c-plan__row" data-el="plan.items.1"><span class="c-plan__when" data-field="items.1.when" data-role="body" data-part="when">Q2</span><span data-field="items.1.text" data-role="body" data-part="text">实验结果自动进周报</span></div>
          <div class="c-plan__row" data-el="plan.items.2"><span class="c-plan__when" data-field="items.2.when" data-role="body" data-part="when">Q3</span><span data-field="items.2.text" data-role="body" data-part="text">新人一周内能独立上线一个实验</span></div>
        </div>
```

**槽**：

| 槽 `data-part` | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `when` | 计划 when | 221.8 px | 时间栏 1.7 英寸减内边距 | 6 |
| `text` | 计划 text | 1531 px | 通栏减时间栏 | 47 |

**怎么长**：一件事一行；负责人整栏都空就去掉这一栏。

**能放多少**：最多 5 条，舒服的是 4 条。

**固定字（白名单 fixed_text）**：「时间」、「做什么」、「负责」

**模板写的用法**：无

**转 PPT 要注意**：每行一组

**来自原稿第几页**：11

## chartbox（`.c-chartbox`）

**干什么用**：原生图表占位盒子（预览用形状画，转换器照 chart 参数画原生图表）

**接 deck/2 的块**：图表块

**HTML 片段**（取自 `samples/p08.html`）：

```html
<div class="c-chartbox c1" data-el="c1" data-fact="F01" data-native="chart" data-part="chart"><script type="application/json">{…图表 JSON…}</script><i class="c-chartbox__axis" style="left:68px;right:36px;top:429.0px"></i><span class="c-chartbox__tick" style="left:0;width:58px;top:418.0px">0</span><i class="c-chartbox__grid" style="left:68px;right:36px;top:347.8px"></i><span class="c-chartbox__tick" style="left:0;width:58px;top:336.8px">10</span><i class="c-chartbox__grid" style="left:68px;right:36px;top:266.6px"></i><span class="c-chartbox__tick" style="left:0;width:58px;top:255.6px">20</span><i class="c-chartbox__grid" style="left:68px;right:36px;top:185.4px"></i><span class="c-chartbox__tick" style="left:0;width:58px;top:174.4px">30</span><i class="c-chartbox__grid" style="left:68px;right:36px;top:104.2px"></i><span class="c-chartbox__tick" style="left:0;width:58px;top:93.2px">40</span><i class="c-chartbox__grid" style="left:68px;right:36px;top:23.0px"></i><span class="c-chartbox__tick" style="left:0;width:58px;top:12.0px">50</span><i class="c-chartbox__ref" style="left:68px;right:36px;top:176.1px"></i><span class="c-chartbox__reflabel" style="left:1624px;top:187.3px">去年 31%</span><i class="c-chartbox__seg" style="left:144.0px;top:175.0px;width:152.2px;transform:rotate(3.06deg)"></i><i class="c-chartbox__seg" style="left:296.0px;top:183.2px;width:152.9px;transform:rotate(-6.10d …
```

**槽**：

| 槽 `data-part` | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `chart` | 图表 JSON | — | — | — |

**怎么长**：一页一张；跟着内容区变高变矮。

**能放多少**：最多 12 个类目，舒服的是 12 个类目。

**固定字（白名单 fixed_text）**：无

**模板写的用法**：无

**转 PPT 要注意**：data-native=chart

**来自原稿第几页**：8

## chartnote（`.c-chartnote`）

**干什么用**：图表注释：只注释一处，粗蓝，放在那个点正上方

**接 deck/2 的块**：图表 note

**HTML 片段**（取自 `samples/p08.html`）：

```html
<p class="c-chartnote note" data-el="c1.note" data-field="note" data-role="label" data-part="note">6 月是改版上线的月份</p>
```

**槽**：

| 槽 `data-part` | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `note` | 图表 note | 504 px | 注释框 3.5 英寸 | 21 |

**怎么长**：一张图一个；不折行。

**能放多少**：最多 1 处，舒服的是 1 处。

**固定字（白名单 fixed_text）**：无

**模板写的用法**：无

**转 PPT 要注意**：文本框；蓝只给 key 那个块

**来自原稿第几页**：8

## figure（`.c-figure`）

**干什么用**：图片当证据：裁到证据本身，方角、不加框

**接 deck/2 的块**：图 image（图注写在口径行）

**HTML 片段**（取自 `samples/p11.html`）：

```html
<figure class="c-figure fig" data-el="img"><img class="c-figure__img" data-part="image" src="../assets/%E6%96%B0%E6%89%8B%E5%BC%95%E5%AF%BC%E5%8D%A0%E4%BD%8D.png" alt="新手引导占位图"></figure>
```

**槽**：

| 槽 `data-part` | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `image` | 图片 | — | — | — |

**怎么长**：一页一张（两张并排各占一半）；按比例放进内容区。

**能放多少**：最多 2 张，舒服的是 1 张。

**固定字（白名单 fixed_text）**：无

**模板写的用法**：无

**转 PPT 要注意**：图片

**来自原稿第几页**：8

## pairs（`.c-pairs`）

**干什么用**：两栏对照：问题 → 做法，线 + 字拼，隔行浅灰；正在讲的那件做法蓝

**接 deck/2 的块**：问题 text、做法 text

**HTML 片段**（取自 `samples/p16.html`）：

```html
<div class="c-pairs main">
          <div class="c-pairs__row is-head" data-el="pairs.head"><span class="t-head" data-field="fixed" data-role="label" data-part="head">问题</span><span></span><span class="t-head" data-field="fixed" data-role="label" data-part="head">做法</span></div>
          <div class="c-pairs__row"><p class="c-pairs__from" data-el="p1" data-field="text" data-role="body" data-part="from">注册流程里有 7 处断点</p><p class="c-pairs__arrow" data-el="s1.arrow" data-field="mark" data-role="body" data-part="arrow">→</p><p class="c-pairs__to" data-el="s1" data-field="text" data-role="body" data-part="to">Q1 修好注册流程里 7 处断点</p></div>
          <div class="c-pairs__row is-band"><p class="c-pairs__from" data-el="p2" data-field="text" data-role="body" data-part="from">新手引导 7 步，首日完成率 46%</p><p class="c-pairs__arrow" data-el="s2.arrow" data-field="mark" data-role="body" data-part="arrow">→</p><p class="c-pairs__to is-hero" data-el="s2" data-field="text" data-role="body" data-part="to">改成 3 步，6 月上线</p></div>
          <div class="c-pairs__row is-last"><p class="c-pairs__from" data-el="p3" data-field="text" data-role="body" data-part="from">实验平台只有本组在用</p><p class="c-pairs__arrow" data-el="s3.arrow" data-field="mark" data-role="body" data-part="arrow">→</p><p class="c-pairs__to" data-el="s3" data-field="text" data-role="body" data-part="to">交给 3 个兄弟组用</p></div>
        </div>
```

**槽**：

| 槽 `data-part` | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `head` | 白名单「问题」「做法」 | 832.6 px | （通栏 − 箭头栏）÷ 2 − 内边距 | 34 |
| `from` | 问题 text | 832.6 px | 同上 | 26 |
| `arrow` | 箭头 mark | 64.8 px | 箭头栏 0.45 英寸 | 2 |
| `to` | 做法 text | 832.6 px | 同上 | 26 |

**怎么长**：一对一行；每格两行内。

**能放多少**：最多 5 对，舒服的是 3 对。

**固定字（白名单 fixed_text）**：「问题」、「做法」

**模板写的用法**：无

**转 PPT 要注意**：每行一组

**来自原稿第几页**：9、11
