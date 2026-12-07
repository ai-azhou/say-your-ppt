# E 咨询报告 · 组件

每个组件一节：干什么用、接 deck/2 的哪种块、HTML 片段、槽、怎么长、能放多少、固定字、转 PPT 要注意什么。
样式都在 `style/components.css`；页面只摆组件、定位置。字号写的是发给领导版（样张）的磅数，上台版由 `components.css` 开头 `body[data-variant="stage"]` 那一段抬到下限（正文 18 磅、标签 14 磅）。
槽的宽度是从栅格或组件内框推出来的，不是照示例字量的；每行字数按发给领导版的字号算。

## runhead（`.c-runhead`）

**干什么用**：书眉：报告名 · 组名（frame 层，页框字只来自 meta.report、meta.team）

**接 deck/2 的块**：meta.report、meta.team

**HTML 片段**（取自 `samples/p02.html`）：

```html
<div class="c-runhead t-chrome" data-el="frame-head" data-role="footnote"><span data-part="report" data-field="frame">2026 年度述职</span><span data-field="mark"> · </span><span data-part="team" data-field="frame">用户增长组</span></div>
```

**槽**：

| 槽 `data-part` | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `report` | meta.report | 936 px | 左边距到导航前，最多占通栏 45% | 44 |
| `team` | meta.team | 936 px | 同上，和 report 同一行 | 44 |

**怎么长**：每页一个（封面除外）；不折行；太长先缩短报告名。

**能放多少**：最多 1 行，舒服的是 1 行。

**固定字（白名单 fixed_text）**：无

**模板写的用法**：无

**转 PPT 要注意**：frame 层文本框；中间的「 · 」写成 data-field=mark

**来自原稿第几页**：2、3、4、5、6、7、8、9、10、11、12

## nav（`.c-nav`）

**干什么用**：右上章节导航：四个章名，当前章深蓝加粗 + 下划线；目录、待核页不亮

**接 deck/2 的块**：meta.chapters、页面的 chapter

**HTML 片段**（取自 `samples/p02.html`）：

```html
<nav class="c-nav t-chrome" data-el="frame-nav" data-role="footnote"><span class="c-nav__item" data-part="item" data-field="frame">结果</span><span class="c-nav__item" data-part="item" data-field="frame">过程</span><span class="c-nav__item" data-part="item" data-field="frame">数据</span><span class="c-nav__item" data-part="item" data-field="frame">明年</span></nav>
```

**槽**：

| 槽 `data-part` | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `item` | 一个章名（meta.chapters[].title） | 89.3 px | 每格 0.62 英寸 | 4 |
| `bar-nav` | 当前章下面那一小段深蓝下划线 | — | — | — |

**怎么长**：一章一格，从右边距往左排；章名长时格子变宽；放不下就报错（缩短章名）。

**能放多少**：最多 5 章，舒服的是 4 章。

**固定字（白名单 fixed_text）**：无

**模板写的用法**：无

**转 PPT 要注意**：每格一个文本框；下划线是矩形

**来自原稿第几页**：2、4、5、6、7、8、9、10、11、12

## footer（`.c-footer`）

**干什么用**：页脚：左下出处、右下页码

**接 deck/2 的块**：页面的 source；页码

**HTML 片段**（取自 `samples/p02.html`）：

```html
<div class="c-footer" data-area="footer"><div class="c-footer__source"></div><div class="c-footer__folio t-foot" data-el="frame-folio" data-field="frame" data-role="footnote" data-part="folio">2</div></div>
```

**槽**：

| 槽 `data-part` | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `source` | 出处一行，以「数据：」开头（页面的 source） | 1430.4 px | 通栏减页码格 144 和 172.8 留白 | 71 |
| `folio` | 页码 | 144 px | 页码格 1.0 英寸 | 7 |

**怎么长**：每页一个（封面、章节页除外）；出处不折行；长了改短。

**能放多少**：最多 1 行出处，舒服的是 1 行出处。

**固定字（白名单 fixed_text）**：无

**模板写的用法**：无

**转 PPT 要注意**：frame 层；data-area=footer；出处标 data-el=source

**来自原稿第几页**：2、4、5、6、7、8、9、10、11、12

## heading（`.c-heading`）

**干什么用**：标题区：标题写结论，框底对齐，站在 0.9 磅深蓝线上

**接 deck/2 的块**：页面的 title；目录页标题用白名单「目录」

**HTML 片段**（取自 `samples/p02.html`）：

```html
<header class="c-heading" data-area="title"><h1 class="c-heading__title" data-el="title" data-field="fixed" data-role="title" data-part="title">目录</h1><div class="c-heading__rule" data-part="rule"></div></header>
```

**槽**：

| 槽 `data-part` | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `title` | 这一页的结论（页面的 title） | 1747.2 px | 左右边距之间（通栏 12.133 英寸） | 31 |
| `rule` | 标题下那根深蓝线 | — | — | — |

**怎么长**：每页一个（封面、章节、结论大字、引语页除外）；最多两行，往上长，深蓝线不动。

**能放多少**：最多 2 行，舒服的是 1 行。

**固定字（白名单 fixed_text）**：「目录」

**模板写的用法**：无

**转 PPT 要注意**：标题文本框底对齐；线是单独一根线

**来自原稿第几页**：2、5、6、7、8、9、11、12

## body（`.c-body`）

**干什么用**：内容区：从单位行（2.35 英寸）到页脚上方一个栏距；主栏 8.5 英寸 + 右栏 3.383 英寸，或通栏

**接 deck/2 的块**：—

**HTML 片段**（取自 `samples/p01.html`）：

```html
<section class="c-body is-cover" data-area="body">
      <div class="c-bigtitle cover">
        <div class="c-bigtitle__kicker" data-el="k1" data-field="text" data-role="label" data-part="kicker">2026 年度述职</div>
        <div class="c-bigtitle__bar" data-part="bar"></div>
        <h1 class="c-bigtitle__title" data-el="title" data-field="title" data-role="display" data-part="title">把新用户留下来</h1>
        <p class="c-bigtitle__sub" data-el="sub" data-field="text" data-role="subtitle" data-part="sub">次月留存从 31% 提到 42%</p>
        <p class="c-bigtitle__more" data-el="x1" data-field="text" data-role="body" data-show="handout" data-part="more">这里记录用户增长组 2026 年的工作，数据覆盖 1–11 月。</p>
      </div>
      <p class="c-byline" data-el="by" data-field="text" data-role="label" data-part="text" style="top: calc(955px - var(--m-top)); left: 0; right: 0;">用户增长组 · 林一 · 2026 年 12 月</p>
    </section>
```

**槽**：没有放字的槽（只管排版或整张表）。

**怎么长**：每页一个；不长。

**能放多少**：最多 1 个，舒服的是 1 个。

**固定字（白名单 fixed_text）**：无

**模板写的用法**：无

**转 PPT 要注意**：只定位置，不出形状；里面的元素坐标相对它算

**来自原稿第几页**：1、2、3、4、5、6、7、8、9、10、11、12

## panel（`.c-panel`）

**干什么用**：右栏「要记住的」：浅底 + 左边青绿竖条 + 青绿小标签 + 一两句；待核页换灰竖条、深蓝标签放「我替你假设了这些：」

**接 deck/2 的块**：要记住的 text；假设 items

**HTML 片段**（取自 `samples/p02.html`）：

```html
<aside class="c-panel" data-el="tk" style="left: var(--e-side-x); top: calc(374.4px - var(--row-unit-line)); width: var(--e-side-w); height: 495.4px;"><div class="c-panel__bar" data-part="bar"></div><div class="c-panel__tag" data-part="tag" data-field="fixed" data-role="label">要记住的</div><p class="c-panel__point" data-part="point" data-field="text" data-role="body" data-keep-lines><span class="c-panel__para">这一年最重要的一件事：<br>新手引导改版</span></p></aside>
```

**槽**：

| 槽 `data-part` | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `bar` | 左边 0.06 英寸竖条（青绿；待核页灰） | — | — | — |
| `tag` | 小标签，固定字「要记住的」或「我替你假设了这些：」 | 415.2 px | 面板 487.2 减左内边距 43.2、右内边距 28.8 | 17 |
| `point` | 一两句（要记住的 text，按句分段）或假设一条一段 | 415.2 px | 同上 | 13 |

**怎么长**：一页最多一个；一句折两三行；段间 10 磅。

**能放多少**：最多 5 句，舒服的是 2 句。

**固定字（白名单 fixed_text）**：「要记住的」、「我替你假设了这些：」

**模板写的用法**：无

**转 PPT 要注意**：底是矩形、竖条是矩形，整块打一组；标签和句子各一个文本框

**来自原稿第几页**：2、5、6、8、9、12

## bigtitle（`.c-bigtitle`）

**干什么用**：封面、章节页的大字块：小标（或章号）、青绿短线、50 磅大字、一句话

**接 deck/2 的块**：封面：小标、副标题、补充；章节页：章节 no / title / text

**HTML 片段**（取自 `samples/p01.html`）：

```html
<div class="c-bigtitle cover">
        <div class="c-bigtitle__kicker" data-el="k1" data-field="text" data-role="label" data-part="kicker">2026 年度述职</div>
        <div class="c-bigtitle__bar" data-part="bar"></div>
        <h1 class="c-bigtitle__title" data-el="title" data-field="title" data-role="display" data-part="title">把新用户留下来</h1>
        <p class="c-bigtitle__sub" data-el="sub" data-field="text" data-role="subtitle" data-part="sub">次月留存从 31% 提到 42%</p>
        <p class="c-bigtitle__more" data-el="x1" data-field="text" data-role="body" data-show="handout" data-part="more">这里记录用户增长组 2026 年的工作，数据覆盖 1–11 月。</p>
      </div>
```

**槽**：

| 槽 `data-part` | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `kicker` | 封面小标（小标 text）或章号（章节 no） | 1656 px | 封面文字框 11.5 英寸 | 59 |
| `bar` | 青绿短线 0.9 × 0.06 英寸 | — | — | — |
| `title` | 封面主标题（页面 title）或章名（章节 title） | 1656 px | 同上 | 16 |
| `sub` | 封面副标题或章节的一句话 | 1656 px | 同上 | 41 |
| `more` | 发给领导版补的那句（补充 text，show=handout） | 1656 px | 同上 | 55 |

**怎么长**：封面、章节页各一个；大字最多两行，下面跟着往下推。

**能放多少**：最多 2 行大字，舒服的是 1 行大字。

**固定字（白名单 fixed_text）**：无

**模板写的用法**：无

**转 PPT 要注意**：每段一个文本框；短线是矩形

**来自原稿第几页**：1、3

## band（`.c-band`）

**干什么用**：封面、章节页底边通栏深蓝带（bg 层，出血）

**接 deck/2 的块**：—

**HTML 片段**（取自 `samples/p01.html`）：

```html
<div class="c-band" data-part="band"></div>
```

**槽**：

| 槽 `data-part` | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `band` | 深蓝带本身 | — | — | — |

**怎么长**：封面、章节页各一个；不长。

**能放多少**：最多 1 条，舒服的是 1 条。

**固定字（白名单 fixed_text）**：无

**模板写的用法**：无

**转 PPT 要注意**：bg 层矩形，压字不算压字

**来自原稿第几页**：1、3

## byline（`.c-byline`）

**干什么用**：封面深蓝带里的署名（白字）

**接 deck/2 的块**：署名 text

**HTML 片段**（取自 `samples/p01.html`）：

```html
<p class="c-byline" data-el="by" data-field="text" data-role="label" data-part="text" style="top: calc(955px - var(--m-top)); left: 0; right: 0;">用户增长组 · 林一 · 2026 年 12 月</p>
```

**槽**：

| 槽 `data-part` | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `text` | 署名 text | 1747.2 px | 深蓝带里左右边距之间 | 67 |

**怎么长**：封面一个；不折行。

**能放多少**：最多 1 行，舒服的是 1 行。

**固定字（白名单 fixed_text）**：无

**模板写的用法**：无

**转 PPT 要注意**：content 层文本框，压在 bg 层深蓝带上

**来自原稿第几页**：1

## bandnav（`.c-bandnav`）

**干什么用**：章节页深蓝带里的四章：当前章白字加粗加下划线，别的浅灰蓝；右边页码

**接 deck/2 的块**：meta.chapters、页面的 chapter

**HTML 片段**（取自 `samples/p03.html`）：

```html
<nav class="c-bandnav" data-el="frame-band" data-role="label"><span class="c-bandnav__item is-current" data-part="item"><span class="c-bandnav__label"><span class="c-bandnav__no" data-field="frame">01</span><span data-field="frame">结果</span><span class="c-bandnav__bar" data-part="bar-nav"></span></span></span><span class="c-bandnav__item" data-part="item"><span class="c-bandnav__label"><span class="c-bandnav__no" data-field="frame">02</span><span data-field="frame">过程</span></span></span><span class="c-bandnav__item" data-part="item"><span class="c-bandnav__label"><span class="c-bandnav__no" data-field="frame">03</span><span data-field="frame">数据</span></span></span><span class="c-bandnav__item" data-part="item"><span class="c-bandnav__label"><span class="c-bandnav__no" data-field="frame">04</span><span data-field="frame">明年</span></span></span><span class="c-bandnav__folio" data-part="folio" data-field="frame" data-role="footnote">3</span></nav>
```

**槽**：

| 槽 `data-part` | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `item` | 「01  结果」：章号 + 章名（meta.chapters） | 302.4 px | 每章 2.1 英寸 | 10 |
| `bar-nav` | 当前章下面的白色下划线 | — | — | — |
| `folio` | 页码 | 144 px | 页码格 1.0 英寸 | 7 |

**怎么长**：章节页一个；章名长时往后推；放不下就报错。

**能放多少**：最多 5 章，舒服的是 4 章。

**固定字（白名单 fixed_text）**：无

**模板写的用法**：无

**转 PPT 要注意**：frame 层

**来自原稿第几页**：3

## statement（`.c-statement`）

**干什么用**：结论大字、引语：青绿短线 + 大字站在通栏深蓝线上；引语的引号和正文一起排在框里（不悬挂，转成 PPT 后框外的字放不下）

**接 deck/2 的块**：结论 lead / text；引语 text / source

**HTML 片段**（取自 `samples/p04.html`）：

```html
<div class="c-statement st" data-el="st" data-fact="F05">
        <div class="c-statement__bar" data-part="bar"></div>
        <p class="c-statement__lead" data-field="lead" data-role="subtitle" data-part="lead">这一年最重要的一件事：</p>
        <p class="c-statement__text" data-field="text" data-role="display" data-part="text">新手引导改版</p>
        <div class="c-statement__rule" data-part="rule"></div>
      </div>
```

**槽**：

| 槽 `data-part` | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `bar` | 青绿短线 | — | — | — |
| `lead` | 引子（结论 lead） | 1747.2 px | 左右边距之间 | 39 |
| `text` | 一句结论（结论 text，66 磅）或引语（引语 text，30 磅） | 1747.2 px | 左右边距之间 | 13 |
| `rule` | 大字下面的通栏深蓝线 | — | — | — |
| `source` | 引语出处（引语 source） | 1747.2 px | 左右边距之间 | 58 |

**怎么长**：一页一个；结论一行；引语两行；更长就拆页。

**能放多少**：最多 2 行，舒服的是 1 行。

**固定字（白名单 fixed_text）**：无

**模板写的用法**：无

**转 PPT 要注意**：每段一个文本框；短线、深蓝线是形状

**来自原稿第几页**：4、10

## rows（`.c-rows`）

**干什么用**：一条一行的列表：编号 / 名称 / 一句话，行间发丝线（目录、并列、做法）

**接 deck/2 的块**：条目 items（no / title / text）；做法 label + items

**HTML 片段**（取自 `samples/p02.html`）：

```html
<div class="c-rows is-fill">
          <div class="c-rows__row" data-el="toc.items.0"><span class="c-rows__no" data-field="items.0.no" data-role="number" data-part="no">01</span><span class="c-rows__name" data-field="items.0.title" data-role="label" data-part="name">结果</span><span class="c-rows__text" data-field="items.0.text" data-role="body" data-part="text">次月留存从 31% 到 42%</span></div>
          <div class="c-rows__row" data-el="toc.items.1"><span class="c-rows__no" data-field="items.1.no" data-role="number" data-part="no">02</span><span class="c-rows__name" data-field="items.1.title" data-role="label" data-part="name">过程</span><span class="c-rows__text" data-field="items.1.text" data-role="body" data-part="text">一年分三步</span></div>
          <div class="c-rows__row" data-el="toc.items.2"><span class="c-rows__no" data-field="items.2.no" data-role="number" data-part="no">03</span><span class="c-rows__name" data-field="items.2.title" data-role="label" data-part="name">数据</span><span class="c-rows__text" data-field="items.2.text" data-role="body" data-part="text">6 月是转折点</span></div>
          <div class="c-rows__row" data-el="toc.items.3"><span class="c-rows__no" data-field="items.3.no" data-role="number" data-part="no">04</span><span class="c-rows__name" data-field="items.3.title" data-role="label" data-part="name">明年</span><span class="c-rows__text" data-field="items.3.text"  …
```

**槽**：

| 槽 `data-part` | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `no` | 编号（条目 no） | 136.8 px | 编号栏 0.95 英寸 | 3 |
| `name` | 名称（条目 title） | 201.6 px | 名称栏 1.4 英寸 | 5 |
| `text` | 一句话（条目 text / 做法 items.text） | 885.6 px | 主栏 1224 减编号栏、名称栏 | 24 |

**怎么长**：一条一行；is-fill 时几行平分高度；一句话两行内；条多了行距压紧。

**能放多少**：最多 5 条，舒服的是 4 条。

**固定字（白名单 fixed_text）**：无

**模板写的用法**：无

**转 PPT 要注意**：每行一组，编号、名称、一句话各一个文本框，基线对齐；线是单独的线

**来自原稿第几页**：2

## kpi（`.c-kpi`）

**干什么用**：大数字：数、发丝线、粗说明、灰注；主角青绿 52 磅，其余深蓝 44 磅

**接 deck/2 的块**：数 value / label / sub；页面的 key 指主角

**HTML 片段**（取自 `samples/p05.html`）：

```html
<div class="c-kpi is-hero" data-el="n1" data-fact="F01"><div class="c-kpi__value" data-field="value" data-role="number-hero" data-part="value">42%</div><div class="c-kpi__rule" data-part="rule"></div><div class="c-kpi__label" data-field="label" data-role="label" data-part="label">次月留存</div><div class="c-kpi__sub" data-field="sub" data-role="label" data-part="sub">去年 31%</div></div>
```

**槽**：

| 槽 `data-part` | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `value` | 数（数 value） | 403.2 px | 一格 2.8 英寸（主栏三等分减 0.05 英寸间距） | 3 |
| `rule` | 数下面的发丝线 | — | — | — |
| `label` | 指标名（数 label） | 374.4 px | 格宽减右边 0.2 英寸 | 12 |
| `sub` | 限定小注（数 sub） | 374.4 px | 同上 | 14 |

**怎么长**：一排最多三格；说明、注各一行。

**能放多少**：最多 3 个数字，舒服的是 3 个数字。

**固定字（白名单 fixed_text）**：无

**模板写的用法**：无

**转 PPT 要注意**：数、说明、注各一个文本框，线是一根线，一格打一组

**来自原稿第几页**：5

## unitline（`.c-unitline`）

**干什么用**：单位行：图名粗 + 单位灰（图表页、对比页小图上方、图片页图注）

**接 deck/2 的块**：图表 label；对比 rows.label

**HTML 片段**（取自 `samples/p06.html`）：

```html
<div class="c-unitline t-unit" data-part="caption"><b data-field="rows.0.label" data-role="label">步骤数</b></div>
```

**槽**：

| 槽 `data-part` | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `caption` | 图名 + 单位（图表 label，或对比 rows.label） | 379.2 px | 对比页一张小图的宽 2.633 英寸 | 14 |

**怎么长**：每张图一个；不折行。

**能放多少**：最多 1 行，舒服的是 1 行。

**固定字（白名单 fixed_text）**：无

**模板写的用法**：无

**转 PPT 要注意**：一个文本框，两段字

**来自原稿第几页**：6、8

## minichart（`.c-minichart`）

**干什么用**：对比页的小图：一行图名、一张两根柱子的原生柱状图；图间发丝竖线

**接 deck/2 的块**：对比 labels / rows（每行一张图）

**HTML 片段**（取自 `samples/p06.html`）：

```html
<div class="c-minichart" data-el="cmp.rows.0"><div class="c-unitline t-unit" data-part="caption"><b data-field="rows.0.label" data-role="label">步骤数</b></div><div class="c-minichart__chart c-chartbox" data-native="chart" data-part="chart"><script type="application/json">{…图表 JSON…}</script></div></div>
```

**槽**：

| 槽 `data-part` | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `rule` | 图间发丝竖线 | — | — | — |

**怎么长**：一个指标一张，主栏最多三张；跟着主栏高度变高变矮。

**能放多少**：最多 3 个指标，舒服的是 3 个指标。

**固定字（白名单 fixed_text）**：无

**模板写的用法**：无

**转 PPT 要注意**：原生柱状图，参数照 style.json chart.bar.variants.对比小图

**来自原稿第几页**：6

## chartbox（`.c-chartbox`）

**干什么用**：原生图表占位盒子；盒子里用形状画一份浏览器预览，转换器忽略预览、照 chart 参数画原生图表

**接 deck/2 的块**：图表 kind / categories / series / highlight

**HTML 片段**（取自 `samples/p06.html`）：

```html
<div class="c-minichart__chart c-chartbox" data-native="chart" data-part="chart"><script type="application/json">{…图表 JSON…}</script></div>
```

**槽**：

| 槽 `data-part` | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `chart` | 图表 JSON（deck 图表块的写法） | — | — | — |

**怎么长**：每张图一个；跟着容器变高变矮。

**能放多少**：最多 12 根柱子，舒服的是 12 根柱子。

**固定字（白名单 fixed_text）**：无

**模板写的用法**：无

**转 PPT 要注意**：data-native=chart；预览元素不出 PPT

**来自原稿第几页**：6、8

## callout（`.c-callout`）

**干什么用**：图表标注：一条短线 + 一句粗字，指向强调的那根柱子；只标一处

**接 deck/2 的块**：图表 note

**HTML 片段**（取自 `samples/p08.html`）：

```html
<div class="c-callout c1-note" data-el="c1.note"><i class="c-callout__line" data-part="line"></i><span class="c-callout__text" data-field="note" data-role="label" data-part="text">6 月是改版上线的月份</span></div>
```

**槽**：

| 槽 `data-part` | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `line` | 短线 | — | — | — |
| `text` | 标注（图表 note） | 504 px | 标注框 3.5 英寸 | 21 |

**怎么长**：一张图一个；不折行。

**能放多少**：最多 1 处，舒服的是 1 处。

**固定字（白名单 fixed_text）**：无

**模板写的用法**：无

**转 PPT 要注意**：线 + 文本框

**来自原稿第几页**：8

## roadmap（`.c-roadmap`）

**干什么用**：路线图：左边行名（阶段、产出），右边一排阶段箭头和一行产出

**接 deck/2 的块**：节点 items

**HTML 片段**（取自 `samples/p07.html`）：

```html
<div class="c-roadmap tl">
        <div class="c-roadmap__heads" data-el="tl.heads"><span class="c-roadmap__head" data-field="fixed" data-role="label" data-part="head">阶段</span><span class="c-roadmap__head is-out" data-field="fixed" data-role="label" data-part="head">产出</span></div>
        <div class="c-roadmap__stages">
          <div class="c-stage is-first" data-el="tl.items.0" style="z-index:10"><div class="c-stage__head"><i class="c-stage__shape" data-part="shape"></i><i class="c-stage__tip" data-part="tip"></i><span class="c-stage__text" data-part="when"><span data-field="items.0.when" data-role="label">Q1</span><span class="c-stage__gap" data-field="items.0.tag" data-role="label">止血</span></span></div><p class="c-stage__out" data-field="items.0.text" data-role="body" data-part="text">修好注册流程里<br>7 处断点</p></div>
          <div class="c-stage is-hero" data-el="tl.items.1" style="z-index:9"><div class="c-stage__head"><i class="c-stage__shape" data-part="shape"></i><i class="c-stage__tip" data-part="tip"></i><i class="c-stage__notch" data-part="notch"></i><span class="c-stage__text" data-part="when"><span data-field="items.1.when" data-role="label">Q2</span><span class="c-stage__gap" data-field="items.1.tag" data-role="label">提效</span></span></div><p class="c-stage__out" data-field="items.1.text" data-role="body" data-part="text">新手引导改版，<br>6 月上线</p></div>
          <div cla …
```

**槽**：

| 槽 `data-part` | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `head` | 行名，固定字「阶段」「产出」 | 136.8 px | 行名栏 0.95 英寸 | 5 |

**怎么长**：一页一个；阶段多了每段变窄。

**能放多少**：最多 5 段，舒服的是 4 段。

**固定字（白名单 fixed_text）**：「阶段」、「产出」

**模板写的用法**：无

**转 PPT 要注意**：行名两个文本框；上下发丝线单独画

**来自原稿第几页**：7

## stage（`.c-stage`）

**干什么用**：路线图的一段：深蓝箭头（第一段五边形、后面燕尾，关键那段青绿）里写「Q1 止血」，下面写这一段做了什么

**接 deck/2 的块**：节点 items（when / tag / text / hero）

**HTML 片段**（取自 `samples/p07.html`）：

```html
<div class="c-stage is-first" data-el="tl.items.0" style="z-index:10"><div class="c-stage__head"><i class="c-stage__shape" data-part="shape"></i><i class="c-stage__tip" data-part="tip"></i><span class="c-stage__text" data-part="when"><span data-field="items.0.when" data-role="label">Q1</span><span class="c-stage__gap" data-field="items.0.tag" data-role="label">止血</span></span></div><p class="c-stage__out" data-field="items.0.text" data-role="body" data-part="text">修好注册流程里<br>7 处断点</p></div>
```

**槽**：

| 槽 `data-part` | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `shape` | 箭头的矩形部分 | — | — | — |
| `tip` | 箭头尖（转 45° 的方块） | — | — | — |
| `notch` | 燕尾缺口（底色方块） | — | — | — |
| `when` | 时间 + 标签（节点 when / tag） | 317.9 px | 一段 2.756 英寸减文字左右留白 | 9 |
| `text` | 做了什么（节点 text） | 333.4 px | 一段宽减左 49、右 14.4 留白 | 9 |

**怎么长**：一个节点一段，等分；做了什么两行内。

**能放多少**：最多 5 段，舒服的是 4 段。

**固定字（白名单 fixed_text）**：无

**模板写的用法**：无

**转 PPT 要注意**：CSS 不许 clip-path，箭头用矩形 + 旋转方块拼，转出来是三个形状；原来是一个燕尾形，见 notes

**来自原稿第几页**：7

## table（`.c-table`）

**干什么用**：原生表格：深蓝底白字表头、只画横线；主角行浅青绿底；「有效」青绿加粗、「无效」整行灰（待核页同一种表）

**接 deck/2 的块**：表 header / rows / status / hero；待核 items

**HTML 片段**（取自 `samples/p09.html`）：

```html
<table class="c-table tb" data-el="tb" data-fact="F02">
        <colgroup><col class="c0"><col class="c1"><col class="c2"><col></colgroup>
        <tr><th data-field="header.0" data-role="label">实验</th><th data-field="header.1" data-role="label">上线月份</th><th data-field="header.2" data-role="label">结果</th><th data-field="header.3" data-role="label">看哪个指标</th></tr>
          <tr class="is-hero"><td data-field="rows.0.0" data-role="body">新手引导三步版</td><td data-field="rows.0.1" data-role="body">6 月</td><td class="is-good" data-field="rows.0.2" data-role="body">有效</td><td data-field="rows.0.3" data-role="body">次月留存</td></tr>
          <tr><td data-field="rows.1.0" data-role="body">注册页去掉手机验证</td><td data-field="rows.1.1" data-role="body">2 月</td><td class="is-good" data-field="rows.1.2" data-role="body">有效</td><td data-field="rows.1.3" data-role="body">注册完成率</td></tr>
          <tr><td data-field="rows.2.0" data-role="body">老带新双向奖励</td><td data-field="rows.2.1" data-role="body">8 月</td><td class="is-good" data-field="rows.2.2" data-role="body">有效</td><td data-field="rows.2.3" data-role="body">新增付费</td></tr>
          <tr class="is-dim"><td data-field="rows.3.0" data-role="body">首页推荐改版</td><td data-field="rows.3.1" data-role="body">4 月</td><td data-field="rows.3.2" data-role="body">无效</td><td data-field="rows.3.3" data-role="body">次日留存</td></tr>
          <tr class="is-dim"><td data-fie …
```

**槽**：没有放字的槽（只管排版或整张表）。

**怎么长**：一页一张；行多了行高压紧（发给领导版让出补充那句）。

**能放多少**：最多 6 行，舒服的是 5 行。

**固定字（白名单 fixed_text）**：「数字」、「说明」

**模板写的用法**：无

**转 PPT 要注意**：原生表格，每格底色、线、内边距照转

**来自原稿第几页**：9、12

## plan（`.c-plan`）

**干什么用**：计划：什么时候 / 做什么 / 负责人三栏对齐，表头灰字无底色，上下深蓝线、行间发丝线；计划不用青绿

**接 deck/2 的块**：计划 items（when / text / owner）

**HTML 片段**（取自 `samples/p13.html`）：

```html
<div class="c-plan plan" data-fact="F08">
        <div class="c-plan__head" data-el="plan.head"><span data-field="fixed" data-role="label" data-part="head">什么时候</span><span data-field="fixed" data-role="label" data-part="head">做什么</span></div>
        <div class="c-plan__row" data-el="plan.items.0"><span class="c-plan__when" data-field="items.0.when" data-role="label" data-part="when">Q1</span><span class="c-plan__text" data-field="items.0.text" data-role="body" data-part="text">开放给 5 个业务组</span></div>
        <div class="c-plan__row" data-el="plan.items.1"><span class="c-plan__when" data-field="items.1.when" data-role="label" data-part="when">Q2</span><span class="c-plan__text" data-field="items.1.text" data-role="body" data-part="text">实验结果自动进周报</span></div>
        <div class="c-plan__row" data-el="plan.items.2"><span class="c-plan__when" data-field="items.2.when" data-role="label" data-part="when">Q3</span><span class="c-plan__text" data-field="items.2.text" data-role="body" data-part="text">新人一周内能独立上线一个实验</span></div>
      </div>
```

**槽**：

| 槽 `data-part` | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `head` | 栏名，固定字「什么时候」「做什么」「负责人」 | 259.2 px | 时间栏 1.8 英寸 | 10 |
| `when` | 时间（计划 when） | 236.2 px | 时间栏减内边距 | 5 |
| `text` | 做什么（计划 text） | 1465 px | 通栏减时间栏和内边距 | 36 |

**怎么长**：一件事一行；负责人整栏都空就去掉这一栏。

**能放多少**：最多 5 条，舒服的是 4 条。

**固定字（白名单 fixed_text）**：「什么时候」、「做什么」、「负责人」

**模板写的用法**：无

**转 PPT 要注意**：线 + 文本框拼（每行能单独点出来），长相照原来的原生表

**来自原稿第几页**：11

## figure（`.c-figure`）

**干什么用**：图片当证据：图名在上，方角、不加框，按证据主体放

**接 deck/2 的块**：图 image / caption

**HTML 片段**（取自 `samples/p11.html`）：

```html
<figure class="c-figure fig" data-el="img"><figcaption class="c-figure__cap t-unit" data-field="caption" data-role="caption" data-part="caption">占位图，仅演示图片页排法。</figcaption><img class="c-figure__img" data-part="image" src="../assets/%E6%96%B0%E6%89%8B%E5%BC%95%E5%AF%BC%E5%8D%A0%E4%BD%8D.png" alt="新手引导占位图"></figure>
```

**槽**：

| 槽 `data-part` | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `caption` | 图注（图 caption） | 1224 px | 主栏宽 | 47 |
| `image` | 图片 | — | — | — |

**怎么长**：一页一张（两张并排各占主栏一半）；图按比例放进主栏。

**能放多少**：最多 2 张图，舒服的是 1 张图。

**固定字（白名单 fixed_text）**：无

**模板写的用法**：无

**转 PPT 要注意**：图片 + 文本框

**来自原稿第几页**：8

## lede（`.c-lede`）

**干什么用**：概述：标题下一段话放主栏，字比正文大一号

**接 deck/2 的块**：说明 text

**HTML 片段**（取自 `samples/p15.html`）：

```html
<p class="c-lede ov" data-el="d1" data-field="text" data-role="body" data-fact="F01 F02 F05" data-part="text">这一年上线 18 个实验，其中 11 个有效。6 月新手引导从 7 步改成 3 步，次月留存从去年的 31% 提到 42%。</p>
```

**槽**：

| 槽 `data-part` | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `text` | 一段话（说明 text） | 1224 px | 主栏宽 | 34 |

**怎么长**：一页一段；三行内。

**能放多少**：最多 3 行，舒服的是 2 行。

**固定字（白名单 fixed_text）**：无

**模板写的用法**：无

**转 PPT 要注意**：一个文本框

**来自原稿第几页**：5

## pairs（`.c-pairs`）

**干什么用**：两栏对照：左边问题、中间箭头、右边做法（深蓝粗），行间发丝线

**接 deck/2 的块**：问题 text、做法 text（一对一行）

**HTML 片段**（取自 `samples/p16.html`）：

```html
<div class="c-pairs pairs">
        <div class="c-pairs__head" data-el="pairs.head"><span class="t-tag t-dim" data-field="fixed" data-role="label" data-part="head">问题</span><span></span><span class="t-tag t-dim" data-field="fixed" data-role="label" data-part="head">做法</span></div>
        <div class="c-pairs__row"><p class="c-pairs__from" data-el="p1" data-field="text" data-role="body" data-part="from">注册流程里有 7 处断点</p><p class="c-pairs__arrow" data-el="s1.arrow" data-field="mark" data-role="label" data-part="arrow">→</p><p class="c-pairs__to" data-el="s1" data-field="text" data-role="body" data-part="to">Q1 修好注册流程里 7 处断点</p></div>
        <div class="c-pairs__row"><p class="c-pairs__from" data-el="p2" data-field="text" data-role="body" data-part="from">新手引导 7 步，首日完成率 46%</p><p class="c-pairs__arrow" data-el="s2.arrow" data-field="mark" data-role="label" data-part="arrow">→</p><p class="c-pairs__to is-hero" data-el="s2" data-field="text" data-role="body" data-part="to">改成 3 步，6 月上线</p></div>
        <div class="c-pairs__row"><p class="c-pairs__from" data-el="p3" data-field="text" data-role="body" data-part="from">实验平台只有本组在用</p><p class="c-pairs__arrow" data-el="s3.arrow" data-field="mark" data-role="label" data-part="arrow">→</p><p class="c-pairs__to" data-el="s3" data-field="text" data-role="body" data-part="to">交给 3 个兄弟组用</p></div>
      </div>
```

**槽**：

| 槽 `data-part` | 放什么 | 能用多宽 | 宽度从哪来 | 每行字数 |
|---|---|---|---|---|
| `head` | 栏名，固定字「问题」「做法」 | 576 px | 主栏减箭头栏后对半 | 24 |
| `from` | 问题（问题 text） | 561.6 px | 半栏减右留白 | 15 |
| `arrow` | 箭头（mark） | 72 px | 箭头栏 0.5 英寸 | 1 |
| `to` | 做法（做法 text） | 576 px | 半栏 | 16 |

**怎么长**：一对一行；每格两行内。

**能放多少**：最多 5 对，舒服的是 3 对。

**固定字（白名单 fixed_text）**：「问题」、「做法」

**模板写的用法**：无

**转 PPT 要注意**：每格一个文本框，箭头单独一段 mark

**来自原稿第几页**：2、11

## handout（`.c-handout`）

**干什么用**：发给领导版补的那句：主栏底，上面一条发丝线；只在发给领导版出现（data-show=handout）

**接 deck/2 的块**：补充 text（show=handout）

**HTML 片段**（取自 `samples/p02.html`）：

```html
<p class="c-handout" data-el="x1" data-field="text" data-role="body" data-show="handout">先交代结果和过程，再用月度数据说明 6 月的变化，并列出明年的计划。</p>
```

**槽**：没有放字的槽（只管排版或整张表）。

**怎么长**：一页一句；两行内；出现时上面的证据让位变矮。

**能放多少**：最多 2 行，舒服的是 1 行。

**固定字（白名单 fixed_text）**：无

**模板写的用法**：无

**转 PPT 要注意**：文本框 + 单边线

**来自原稿第几页**：5

## mainstack（`.c-mainstack`）

**干什么用**：主栏的竖排：证据在上、补充那句在下；那句出现时证据变矮

**接 deck/2 的块**：—

**HTML 片段**（取自 `samples/p06.html`）：

```html
<div class="c-mainstack main">
        <div class="cmps c-mainstack__fill">
        <div class="c-minichart" data-el="cmp.rows.0"><div class="c-unitline t-unit" data-part="caption"><b data-field="rows.0.label" data-role="label">步骤数</b></div><div class="c-minichart__chart c-chartbox" data-native="chart" data-part="chart"><script type="application/json">{…图表 JSON…}</script></div></div>
        <div class="c-minichart" data-el="cmp.rows.1"><i class="c-minichart__rule" data-part="rule"></i><div class="c-unitline t-unit" data-part="caption"><b data-field="rows.1.label" data-role="label">首日完成率</b></div><div class="c-minichart__chart c-chartbox" data-native="chart" data-part="chart"><script type="application/json">{…图表 JSON…}</script></div></div>
        <div class="c-minichart" data-el="cmp.rows.2"><i class="c-minichart__rule" data-part="rule"></i><div class="c-unitline t-unit" data-part="caption"><b data-field="rows.2.label" data-role="label">平均用时</b></div><div class="c-minichart__chart c-chartbox" data-native="chart" data-part="chart"><script type="application/json">{…图表 JSON…}</script></div></div>
        </div>
        <p class="c-handout" data-el="x1" data-field="text" data-role="body" data-show="handout">比较窗口为改版前后各 4 周。</p>
      </div>
```

**槽**：没有放字的槽（只管排版或整张表）。

**怎么长**：需要时一页一个；—。

**能放多少**：最多 1 个，舒服的是 1 个。

**固定字（白名单 fixed_text）**：无

**模板写的用法**：无

**转 PPT 要注意**：只排版，不出形状

**来自原稿第几页**：6、8、9
