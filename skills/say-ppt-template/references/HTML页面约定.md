# HTML 页面约定

> 这份约定和「能上台的PPT」技能共用。里面提到的 `scripts/html2pptx.py`、`references/排版.md` 在那个技能里；拉片只用它来写风格包的样张。

出 PPT 时，每一页先写成一个 HTML 页面，再由 `scripts/html2pptx.py` 转成原生、能直接改的 pptx。这份约定说清楚三件事：页面怎么写、要标哪些属性、转换前查什么。风格包里的样张也照这份写。

## 一、文件和画布

- 每页一个文件：`<输出文件夹>/pages/p01.html`、`p02.html` ……编号至少两位，超过 99 页用三位。文件名里的编号就是 deck 里这一页的 `id`。
- 风格文件放在 `<输出文件夹>/style/`，由风格包复制过来，页面用相对路径引用：

```html
<link rel="stylesheet" href="../style/fonts.css">
<link rel="stylesheet" href="../style/tokens.css">
<link rel="stylesheet" href="../style/base.css">
<link rel="stylesheet" href="../style/components.css">
```

- 画布固定 1920×1080 CSS px，对应 13.333×7.5 英寸。换算：1 px = 0.5 磅 = 6350 EMU，1 英寸 = 144 px。
- 页面根元素写成 `<main class="slide" data-page="p05">`，宽高由 `base.css` 定死。
- 页面里不写脚本，排版要用的测量脚本由转换器自己注入。不引用网络上的任何东西；图片用相对路径，放在 `<输出文件夹>/assets/`。

## 二、风格变量（`style/tokens.css`）

由 `style.json` 生成，不手写（拉片技能的 `scripts/tokens_from_style.py`）。下面的变量名就是接口。

| 类 | 变量 | 来自 style.json |
|---|---|---|
| 页面 | `--page-w`、`--page-h`、`--m-left`、`--m-top`、`--m-right`、`--m-bottom` | `page`、`safe_margin_in` |
| 栅格 | `--grid-cols`、`--grid-gutter`、`--grid-col`，以及 `--row-<名字>` | `page.grid`、`page.rows_in` |
| 颜色 | `--c-bg`、`--c-bg-alt`、`--c-surface`、`--c-text-1`、`--c-text-2`、`--c-text-3`、`--c-title`、`--c-rule`、`--c-hair`、`--c-accent`、`--c-accent-soft`、`--c-on-accent`、`--c-accent-2`、`--c-good`、`--c-warn`、`--c-bad`、`--c-data-1` …… | `color`：角色名里的 `_` 换成 `-`，没填的角色不生成 |
| 字体 | `--f-title`、`--f-body`、`--f-number`、`--f-label`（风格包有的话还有 `--f-quote`、`--f-hand`）；字重 `--fw-title` 等 | `font`：先列西文字体和西文兜底，再列系统中文字体和中文兜底 |
| 字号 | `--s-display`、`--s-title`、`--s-subtitle`、`--s-body`、`--s-label`、`--s-caption`、`--s-footnote`、`--s-number-hero`、`--s-number` …… | `size_pt` × 2，单位 px |
| 字号下限 | `--s-body-min`（发给领导版）、`--s-body-min-stage`（上台版）、`--s-title-min`、`--s-footnote-min`、`--s-label-min` | `floor_pt` × 2 |
| 行距 | `--lh-title`、`--lh-body`、`--lh-number` …… | `line_height`：倍数照写，固定磅数写成 px |
| 形状 | `--r-card`、`--w-rule-thick`、`--w-rule`、`--w-hair` | `shape` |

风格包（模板）随包只带西文字体文件，拉片出来的包也一样。西文字体在 `fonts.css` 用 `@font-face` 指向文件，例如 Inter。转换器先用包里的文件，缺了才去技能共用的 `fonts/` 找同名文件。中文用系统字体，只列在 `font-family` 里。内置包的 PPT 中文字体写 `Microsoft YaHei`，浏览器也优先用微软雅黑。每个角色的西文和中文字体配对从 `--style` 指定的 `style.json` 取。字体栈里的西文兜底可以放在中文前面。

`base.css` 管三件事：画布、四层的默认叠放顺序、两个版本的显隐（见第三节「两个版本」）。

`components.css` 由风格包自己写：组件用 `.c-<名字>`；几个组件共用的文字样式（比如小标签、引导语）写成 `.t-<名字>`，放在文件开头。

## 三、页面结构和属性

**四层。** `.slide` 下面的直接子元素都要标 `data-layer`，取下面四个值之一：

| 值 | 放什么 | 转换器怎么处理 |
|---|---|---|
| `bg` | 铺满的底色、底图、色带 | 放最底下；上面压字不算「压字」 |
| `decor` | 水印大字、装饰图形 | 可以出血、可以被页边裁掉；压字要标 `data-under-text`，否则报错 |
| `frame` | 书眉、页码、页脚、标志 | 这一版先在每页各画一遍；以后放进版式（layout） |
| `content` | 这一页的内容 | 检查都按这一层算 |

**区域。** 标题区写 `data-area="title"`，内容区写 `data-area="body"`，页脚区写 `data-area="footer"`。

- 内容区的大小是「能放内容的那块」，不是内容实际占到的大小：页边距以内、标题区以下，底边在页脚上方留一段间距：风格包定义了 `--footer-gap` 就用它，没定义就是一个栏距（`--grid-gutter`）。栏距很宽的模板，在风格包里写 `--footer-gap`，免得内容区被白白压掉一块。转换器把它的框记成这一页的 `content_box`，「一侧大块空」之类的检查都拿它当参照。
- 出处放在页脚区，写 `data-el="source"` 和 `data-field="source"`，算 `frame` 层，不算内容区。一页只设一个页脚区（`data-area="footer"`），区里可以放几块字（出处、署名、页码）。这样照「铺满内容区」排的时候，图不会贴到出处上。
- 内容区要定好位置和大小（`position: absolute` 加上下左右）。里面的元素按内容区排，用绝对定位时，坐标是相对内容区算的，不是相对整页。
- 没有单独标题区的页（封面、章节、引语，或者标题和正文左右并排的页）只写内容区，标题放在内容区里面。别让标题区和内容区重叠。

**属性。**

| 属性 | 写在哪 | 意思 |
|---|---|---|
| `data-el="m1"` | 每个内容块最外层的元素 | 名字就是 deck 里 block 的 `id`，页内唯一。`title`、`source` 是保留名。deck 的 `clicks` 写的就是这些名字。一个块里有几个形状（比如卡片的底加几段字），转换器把它们打成一个组，名字用这个 id，整组一起出现。名字可以带点：`tl.items.2`、`cmp.rows.1`、`c1.note` 这类，是块里要单独点出来的子项，标在子项元素上。第一个点之前那段是它属于的块；「字都来自内容」「内容漏放」都按这一段去 deck 里找块，`data-field` 的路径相对这个块来算 |
| `data-field="value"` | 块里的每段字 | 这段字来自 block 的哪个字段：`title`、`text`、`label`、`value`、`source`。页框里的固定字（页码、书眉）写 `data-field="frame"`。风格自己的标签、栏名、表头、前缀（比如「要记住的」「依据：」）写 `data-field="fixed"`，必须是风格包 `fixed_text` 白名单里的字。「字都来自 deck」的检查靠它 |
| `data-fact="F35 F36"` | 显示事实的元素 | 事实表编号，多个用空格隔开。转换器把它写进形状，给数字体检和换风格比字用 |
| `data-role="body"` | 每段字 | 字号角色：`display`、`title`、`subtitle`、`body`、`label`、`caption`、`footnote`、`number`、`number-hero`、`quote`。查字号下限按它，不写当 `body` |
| `data-show="handout"` | 只在一个版本出现的元素 | 取 `handout` 或 `stage` |
| `data-keep-lines` | 短的多行字 | 转换器按浏览器的断行写成硬换行，不让 PPT 重新折行。`title`、`display`、`number`、`number-hero`、`label` 默认就这样；正文默认不加，按宽度留余量 |
| `data-native="chart"` | 图表占位的盒子 | 盒子里放 `<script type="application/json">`，数据照 deck 里图表 block 的写法。转换器在这个框里画原生图表。盒子里还可以放浏览器预览用的元素（比如用形状画的柱子），方便截图和原图并排比；转换器会忽略盒子里的这些元素，检查也不算它们。盒子不只能放在图表块上，也可以放在别的带数的块或子项上（比如对比块的一行画成一张小柱图）：盒子标 `data-el`（块或子项），图表 JSON 用路径从这个块取数和类目名，不写死数字；转换器按路径去 deck 里取值来画，「字都来自内容」「内容漏放」把这些字段算作已上屏。路径的具体写法见 `scripts/README.md`「原生图表和对比小图」 |
| `data-under-text` | 装饰层元素 | 允许字压在它上面 |
| `data-split="period"` | 拆开写的几块大字 | 写这几块取的是 `meta` 里哪个字段；按 DOM 顺序拼起来必须正好等于这个字段的值 |
| `data-auto="page-no"`、`data-auto="page-total"` | 页框里的页码、总页数（同时标 `data-field="frame"`） | 写一个占位数（比如「01」「18」），转换器排好每一版的页序以后，照占位的位数补零填进真值。上台版把隐藏的待核页排在最后、算进总数；发给领导版不放待核页，总数少一页。所以页码别写死，两版的总数本来就不一样 |
| `data-ref="e1.items.0.label"` | 引用别的块里某个字段的字 | 写法是「块 id.字段路径」，比如几行共用的表头引用第一个块的 `label`。「字都来自内容」那项检查照这个路径去 deck 里找 |
| `data-part="value"` | 组件内部放内容的元素 | 组件里的槽名，比如 `value`、`label`、`note`。强调色检查会用到它：风格包在 `limits.accent_structural_parts` 里声明过的槽名，带这个 `data-part` 的元素不算强调（见第六节）。除此以外，它只给人和 Agent 看组件结构用 |

表格直接写 `<table>`，转换器把它转成原生表格，每格的底色、各边的线、内边距、对齐都照着转。

**两个版本。** 一页只写一份 HTML。转换器按 `--variant` 在 `<body>` 上标 `data-variant="stage"` 或 `"handout"`；`base.css` 里写好规则，把不属于这个版本的 `data-show` 元素藏掉（`display:none`，后面的内容会重新排）。所以两个版本各排一次、各查一次。

**deck 的格式。** 用出稿技能的内容格式 `deck/2`：页面字段只有 `id`、`title`、`hint`、`key`、`title_em`、`chapter`、`blocks`、`source`、`notes`、`clicks`、`emphasis`、`hidden`。原来的 `handout` 字段没有了，改成 `role` 为「补充」、写了 `show: "handout"` 的块。块里每个字符串字段都要上屏，没用上的按「内容漏放」报。页框和装饰上的字只能取 `meta` 里的 `report`、`team`、`period`、章号章名，以及页码（可以带总页数）；拆开写的大字见第六节「字都来自内容」。待核页的 `hint` 是「待核」、`hidden` 为 true：上台版挪到最后并设成隐藏，发给领导版不放。

**动画和讲稿。** 不写在 HTML 里，都从 deck 来。上台版每页加淡入换页；发给领导版没有页内动画，也没有换页效果。deck 的 `clicks` 写 block id；`notes` 是讲稿。转换器交出一份「名字对应哪些形状」的对照，动画沿用现有的 `_motion.py`。上台版里单独点出现的子项，会写成幻灯片顶层的原生组，这样 PowerPoint 读得到动画目标；组内照样能编辑。原来的 `items.0`、`rows.1` 这类名字照样能用，因为转换器只认「页内唯一的名字」。

## 四、只写转得成原生 PPT 的 CSS

转换器碰到下表「不许写」那一档，直接报错，写明哪一页、哪个元素、哪个属性，不会悄悄丢掉。

| 档 | 写法 → 转成什么 |
|---|---|
| 能直接转 | `background-color`（含半透明）→ 形状填充；四边相同的 `border`（实线、虚线、点线）→ 形状轮廓；`border-radius` 只写一个值 → 圆角矩形，正方形写 50% → 圆；一个外阴影 `box-shadow`（不带 spread、不是 inset）→ 外阴影；`linear-gradient`、`radial-gradient`（2–4 个色标）→ 渐变填充；`transform: rotate()` → 旋转；`opacity` → 填充、线、字的透明度；`<img>` 加 `object-fit` 和 `object-position` → 图片裁切；`<img>` 加 `border-radius` → 套圆角的图片；`filter: grayscale(1)` → 图片灰度 |
| 字 | `font-family`（先列西文字体，再列系统中文字体）；`font-size`（px）；`font-weight` 只能 400 或 700；`font-style: italic`（要有斜体字形）；`color`；`text-transform: uppercase` → 全大写；`letter-spacing` → 字间距；`text-decoration`；`text-align`；`line-height`（不能写 `normal`，转换器一律换成固定磅数）；`-webkit-text-stroke` 加透明填充 → 空心描边字；`writing-mode: vertical-rl` → 竖排 |
| 自动换写法 | 单边的 `border-top` 这类 → 单独画一根线；整组 `opacity` → 拆到每个子元素上；列表 `<ul>`、`<ol>` → 段落项目符号。想要自定义记号（比如「+」「−」）就直接写成字 |
| 排版 | flex、grid、绝对定位都可以随便用，转换器只读浏览器排好的结果。不要用 `vh` 单位：只用命令行驱动浏览器时，视口高度会不准 |
| 不许写 | `filter`（灰度以外的）、`backdrop-filter`、`mix-blend-mode`、`mask`、`clip-path`、多重阴影、内阴影、spread、`conic-gradient`、旋转以外的 `transform`、3D、CSS 动画和过渡、带 `content` 的 `::before` 和 `::after`、非 `<img>` 元素上的 `background-image: url(…)`（上面允许的 2–4 色标线性、放射渐变不算）、SVG（这一版先用 PNG 和 JPG）、`canvas`、`video`、`iframe`、网络字体；还有靠 `overflow:hidden` 裁掉字，字必须本来就放得下 |

想要照片蓝色调这类效果：灰度图片上盖一层半透明色块，两样都能转成原生。

## 五、转换器

**命令。**

```text
python -I scripts/html2pptx.py --pages <输出文件夹>/pages --style <风格包> --deck <输出文件夹>/deck.json --out <输出文件夹>
             [--variant both|stage|handout] [--fonts <字体目录>] [--browser <浏览器路径>]
```

**五步。**

1. **浏览器排版。** 用系统里的 Chrome 或 Edge 无头打开每一页，视口 1920×1080，等字体加载完。读出每个元素的框、计算后的样式、文字段、浏览器断行的位置、叠放顺序，写进元素清单 `layout.json`，同时截一张图。
2. **查写法。** 第四节「不许写」的那一档，碰到就报错。
3. **在元素清单上检查**，见第六节。
4. **写 pptx。** 用现有的写入层：
   - 文本框：关掉自动缩字，内边距为 0，行距写死磅数，英文和中文字体分开写。
   - 形状：预设几何，带填充、透明度、轮廓、阴影。
   - 线、图片、原生表格、原生图表。
   - 形状的名字用 `data-el`。
   - 契约写进 `extLst`：每页写点击数、出处、字号下限、事实编号，以及这一版转换时查出的出界、字号下限问题和形状摘要；每个形状写它的 `el`、`layer`、`field`、`area`、`role`、`fact`。`check_deck.py` 查成品文件时，出界和字号下限照这份记录判；形状被手动改过、记录对不上，就跳过这两项，提示「版面以转换器的 检查-*.json 为准」。形状上的 `layer` 也给数字体检认哪些是页框、装饰层的字。
   - 讲稿和点击从 deck 来，动画用 `_motion.py`。
5. **交出结果。** 两份 pptx（`上台版.pptx`、`发给领导版.pptx`）、每版的检查 JSON（`检查-上台版.json`）、元素清单（`元素清单-上台版.json`）和浏览器截图（`截图/上台版/pNN.png`）。退出码：0 是都写出了、检查没有错误；1 是写出了但检查有错误，按 JSON 修页面再重跑；2 是跑不了，照终端提示处理。

**deck 里转换器要原样带进 `layout.json` 的字段**：页面级的 `key`（这一页要上强调色的块 id），图块的 `min_text_px`（原图里要看清的最小一行字有多高）。这两个都给检查用。

**元素清单。** 大致结构如下，字段可以由转换器补充，但不能删：

```json
{"canvas": {"w": 1920, "h": 1080, "pt_per_px": 0.5},
 "pages": [{"page": "p05", "variant": "stage",
   "content_box": [140, 300, 1640, 640],
   "elements": [
     {"id": "e12", "kind": "text", "layer": "content", "el": "m1", "field": "text",
      "role": "body", "fact": ["F36"], "box": [140, 420, 760, 56], "z": 12,
      "style": {"fill": null, "alpha": 1, "line": null, "radius": 0, "shadow": null, "rot": 0},
      "text": {"align": "left", "keep_lines": false, "line_px": 56,
        "lines": [{"y": 420, "runs": [{"text": "出餐提醒", "latin": "Inter", "ea": "Microsoft YaHei",
          "size_px": 36, "bold": false, "italic": false, "color": "111111", "cap": false, "spc_px": 0}]}]}},
     {"id": "g3", "kind": "group", "el": "m1", "children": ["e11", "e12"]}
   ]}]}
```

`kind` 有这几种：`text`、`shape`、`line`、`image`、`table`、`chart`、`group`。每个元素都要带 `layer`；每段字都要带它所属块的 `el` 和 `field`。

## 六、转换前的检查（在元素清单上做）

每一项都输出页码、`el`、量到的数、结论（错误或警告）。

**转换器自己定的八项：**

| 查什么 | 怎么算 | 结论 |
|---|---|---|
| 出界 | `content` 层的元素超出页面，或者超出安全边距。`frame` 层（书眉、页码、侧栏）和 `bg` 层（满版底、页边色带）只查不超出画布，因为很多模板的页框本来就放在页边距里；`decor` 层可以出血 | 超出就报错。`number`、`number-hero`、`display` 三种角色按字实际画出来的范围算，文本框为了视觉对齐伸出边距不算 |
| 字放不下 | 浏览器里这段字的实际高度超过它的盒子，或者被裁掉了 | 报错 |
| 压字 | 两个字框相交，或者字跨在 `content`、`frame` 层形状的边上。`number`、`number-hero`、`display` 这三种角色的字框按字形算，从字顶到基线；其余角色按文字框算。原因：行高 1 的 400 px 大数字，基线下面还空着约 55 px，按文字框算的话，下面的说明得离到 60 px 开外 | 报错 |
| 颜色对比 | 字的颜色，和它下面按叠放顺序叠出来的实际底色比：24 磅以下要 4.5:1，24 磅起要 3:1 | 报错 |
| 字框比容器窄 | 一段字折成了两行以上，但它的框比所在位置能用的宽度窄 15% 以上，右边又空着。能用的宽度是这样算的：它所属的块（`data-el` 那一层）的内框宽，减去同一行里其他元素占的位置。设计上本来就要窄的，请在栅格上把那一栏定窄，字占满那一栏，就不会报 | 警告 |
| 颜色不在风格包里 | `content` 层元素的字色、填充、线色（不看透明度），不在风格包的颜色表里（`color` 的各个角色、`data` 系列色、`color_adjusted` 调整后的色值）。图片和原生图表盒子里的不算。原因：页面上的颜色一律用风格包的变量，不写色值；差一点的色值（比如 `#1E40C9`）也要报出来 | 警告 |
| 字号下限 | 按 `data-role` 和版本算：上台版正文至少 18 磅（36 px），发给领导版正文至少 14 磅（28 px），标题至少 28 磅（56 px），`footnote` 至少 10 磅（20 px）。`caption` 和 `label` 用同一个下限，按风格包算（A 年报网格上台版是 28 px）。只有块里的 `note` 和图注可以标 `caption`，免得改个角色就绕开正文的下限 | 报错 |
| 中文字体 | 含中文的那段字，PPT 里的中文字体要在 `style.json` 的 `font.<角色>.ea` 或 `fallback` 的中文候选里。四套内置包的候选是微软雅黑、苹方。 `check_deck.py` 读回成品时再查一遍 | 报错 |

**排版规矩定的五项**（为什么这么定，见 `references/排版.md` 第五节）：

| 查什么 | 怎么算 | 结论 |
|---|---|---|
| 一侧大块空 | 按元素框算覆盖：字按字形框，图和有填充的形状按整个框，细于 8 px 的线不算；`decor` 层里面积占 `content_box` 10% 以上的大元素（水印、出血的大数字）也算「占着」，按整框计入。有填充、里面还放着别的内容的面板（比如「要记住的」那块）：算左右、上下比例时，按面板里面的内容算，不按整块填充算；算最大空白时，整块面板算占着。在 `content_box` 里，左右各分一半比、上下各分一半比。覆盖少的那一半，不到多的那一半的 30%，并且最大的一块空白（轴对齐的矩形）超过 `content_box` 面积的 25%，就报。deck 里 hint 是「标题页」「章节」「结论大字」「举例」的页不查，它们的构图照风格包的样张来 | 警告 |
| 图里的字看不清 | 图在页上的缩放比 × 图块的 `min_text_px`，小于 24 px 就报。deck 里没给 `min_text_px` 的，图占 `content_box` 的面积不到 25% 就报 | 报错 |
| 内容漏放 | 这个版本该出现的每个块（没写 `show`，或者 `show` 等于这个版本）都要有 `data-el`；块里每个字符串字段（`label`、`value`、`text`、`note`、`items.*`）都要在页上，靠 `data-field` 路径或 `data-ref` 对上。少一个就报。块本身没有单独的元素、但它的子项（`块id.…`）在页上，就算放了这个块；原生图表用上的字段（比如 `unit` 画进了数值标签）算已上屏 | 报错 |
| 字都来自内容 | 照 `data-el` 加 `data-field`（或 `data-ref`）去 deck 里找，去掉空白以后必须一样。`frame` 字必须等于 deck `meta` 里的 `report`、`team`、`period`（报告期）、章号或章名，或者页码（可以写成「5 / 18」，带总页数）；`decor` 层拆开写的大字（比如把「2026」拆成「20」「26」两块水印）：几块都标同一个 `data-split`，写它取的是 `meta` 里哪个字段（比如 `data-split="period"`），按 DOM 顺序拼起来必须正好等于这个字段的值；只放一块、或者拼出来不等于原值，就报错。不拆开的字照旧，整段要等于某个值。`mark` 里出现字或数就报。`fixed` 的字，去掉空白后必须和风格包 `fixed_text` 里某一项的 `text` 或 `original` 一模一样。没标 `data-field` 的字一律报 | 报错 |
| 强调色 | 只看 `content` 层，按块（不同的 `data-el`）数，一个块里几段字都是强调色只算一处，比如「1.1」和「%」是两段字，只算一处。判断「用了强调色」：元素的字色、填充或线色等于风格包的 `accent`。下面三种不算：`decor` 和 `frame` 层；带风格包 `limits.accent_structural_parts` 里声明过的 `data-part` 的元素（比如周报的小标、编号、状态条，咨询报告「要记住的」那根竖条）；`data-native="chart"` 盒子里的颜色（原生图表的配色照风格走）。用了强调色的块，数量不能超过风格包的 `limits.accent_per_page`（没写就当 1），而且只能是这一页 `key` 指的那个块。这一页没有 `key`，就一个都不能有。标题里照 deck 的 `title_em` 上的强调色不算。标题区（`data-area="title"`）里颜色等于风格包 `title` 色的字不算（标题本来就是强调色的风格）；标题色不是强调色的风格，标题里自己上了强调色又没写 `title_em`，照样算。一页里 `title_em` 和 `key` 一般只用一个 | 报错 |


## 六之一、排法提示词表（deck 和样张共用）

deck 里每页的 `hint`，和风格包里样张的 `hint`，都只用这张表里的词，可以多选。hint 只是提示，不是页型：Agent 照内容排，可以不照提示。

| 类 | 词 |
|---|---|
| 页面功能 | 标题页、目录、章节、概述（标题加一段话）、结论大字、结尾、待核 |
| 内容关系 | 数字（一个主角数，可以带对照）、对比、并列、先后、问题 → 解法、因果、结果配做法、举例（引语、案例）、看图、表格（几项各有几个属性要并排看）、图表（一串随时间或类别变化的数） |

## 七、转完以后已知的差别

- 转出来是绝对定位：在 PPT 里改字，旁边的东西不会跟着挪。文本框留了余量，一个块打成一组，方便整体挪。
- 断行：标题、数字、标签这类短的多行字，按浏览器的断点写成硬换行；正文在宽度上留 1% 余量（实测够用）。要固定某个断点，就标 `data-keep-lines`。中英文之间的自动空隙，浏览器和 PowerPoint 算法不一样，混排很多的段落宽度要多留一点，最后以 PPT 里的样子为准。
- 截图是浏览器的排版预览，不等于 PPT 里打开的样子：中英文之间的空隙、原生图表的轴线和柱宽这类细节会不一样。交付前要看外观，以 PowerPoint 或 WPS 里打开的原生文件为准。
- 行距一律写成固定磅数。
- 字体：装技能时只需装 `fonts/` 里的西文字体。PowerPoint 找不到这些西文字体时会替换，英文和数字的宽度可能变。内置包的 PPT 用微软雅黑，Windows 用系统的那款，Mac 用 PowerPoint 自带的那款。Mac 上浏览器能读到本机的微软雅黑常规、粗体时就用它做排版预览，缺一款就用苹方，检查报告和终端会提醒断行可能有出入。
- 页框目前每页各画一遍，标题用普通文本框。
- 颜色写的是色值，不是主题色；在 PowerPoint 里换主题色，这些颜色不会跟着变。
