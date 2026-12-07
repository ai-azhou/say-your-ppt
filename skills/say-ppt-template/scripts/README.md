# PPT 拉片 v0.3 工具

在 `scripts/` 下运行，用 `--help` 看参数。v0.3 工具的正常结果以 JSON 写到标准输出，退出码 `0` 表示执行完成，`1` 表示结果中有 `errors`，`2` 表示命令或输入有问题。参数解析错误的 JSON 写到标准错误。`read_pptx.py` 直接在指定目录生成结构文件。下面各组示例先列 macOS / Linux shell，再列 Windows PowerShell。把 `PY` 换成已装好依赖的 Python，可填带空格的完整路径。

```sh
PY="python3"; "$PY" -IB "tests/test_tools.py"
```

```powershell
$PY = "python"; & "$PY" -IB "tests/test_tools.py"
```

环境使用 Python 3.12 或 3.14。所用的第三方依赖是 Pillow、numpy、pypdfium2、lxml 和 fonttools。读写 `.woff2` 还需要 brotli。截图还需要可用的本地无头浏览器。测试会说明因缺少浏览器、内置样例字体或 brotli 而跳过的项目。同级目录有出稿转换脚本时，测试也会把一份带原生图表的样张转成两版。单独安装拉片时，仍会校验这份样张。旧流程见 [README-v0.2脚本.md](README-v0.2脚本.md)，其中旧校验器用 `validate_style_pack_v02.py`。

## `pdf_textlayer.py`

输入原件 PDF。逐页统计可提取字符和图片对象，输出每页的 `conclusion`、`characters`、`image_objects` 和 `has_text_layer`。页码从 1 起。整份判为「混合」时，按 `text_pages` 取字，按 `no_text_pages` 交给量图工具。后者包含 `image_only_pages`（无可提取字符但有图片对象的页），也包含空白或只有矢量内容的页。

用 `--dump` 将逐页结果和 `segments` 写进 UTF-8 JSON。按取字顺序列出文字段，每段来自同一个文字对象，包含 `text`、`box_px`、`font`、`size_pt`、`size_px`，及取得到的六位 RGB `color`。框用左上原点的 `[x,y,w,h]`。坐标对应旋转和裁切后的页面，等比缩放到宽 1920 px，页高见 `page_height_px`。用归一化页图复核其他比例的页面时，按图中的 `image_region` 再缩放和平移。取不到字的页列出空 `segments`，本工具不跑 OCR。

```sh
"$PY" -IB -X utf8 "pdf_textlayer.py" "原件.pdf" --dump "工作/文字层.json"
```

```powershell
& "$PY" -IB -X utf8 "pdf_textlayer.py" "原件.pdf" --dump "工作/文字层.json"
```

## `render_pages.py`

输入 PDF、PPTX 或 POTX。PDF 可以直接出逐页图。给 PDF 同时传 `--structure`（或提前把结构文件放到输出目录）会另出 PPT 结构叠框。PPTX/POTX 由本机的 `soffice` 后台导为 PDF，默认读取原件结构。已有的产物目录和文件会保留，可另选输出目录重跑。

可用 `--soffice` 指定转换程序的完整路径，优先于 `PATH` 和系统常见安装目录。找不到程序时返回 `2`。请在能打开原模板的演示文稿软件里将模板另存为或导出为 PDF，再用该 PDF 重跑。如果不方便导出，可以先只跑 `read_pptx.py` 读结构，在报告中写明没有逐页图、没做并排比。

逐页图 `pages/NN.png` 固定为 1920×1080。`--width` 只设归一化前的光栅宽度，默认 1920。16:9 原件的光栅舍入误差会校正，其他比例等比居中留白。`render.json` 含每页的 `pdf_size_pt`、`raw_size_px` 和归一化后的 `image_region`。同时生成联系表和 PDF 字体记录，有 PPT 结构时生成 `overlay/`。

转换过程的 PID、配置目录和中间 PDF 路径写入 `render-processes.jsonl`。加 `--keep-temp` 后保留这个系统临时目录，并在结果 `temporary` 中给出路径。默认沿用临时工作区的清理行为。

```sh
"$PY" -IB -X utf8 "render_pages.py" "原件.pdf" --out "工作/页图"
"$PY" -IB -X utf8 "render_pages.py" "原件.pptx" --out "工作/页图与叠框" --keep-temp
"$PY" -IB -X utf8 "render_pages.py" "原件.pptx" --out "工作/指定转换程序" --soffice "/路径/后台 程序/soffice"
"$PY" -IB -X utf8 "read_pptx.py" "原件.pptx" --out "工作/原件结构"
```

```powershell
& "$PY" -IB -X utf8 "render_pages.py" "原件.pdf" --out "工作/页图"
& "$PY" -IB -X utf8 "render_pages.py" "原件.pptx" --out "工作/页图与叠框" --keep-temp
& "$PY" -IB -X utf8 "render_pages.py" "原件.pptx" --out "工作/指定转换程序" --soffice "C:/路径/后台 程序/soffice.com"
& "$PY" -IB -X utf8 "read_pptx.py" "原件.pptx" --out "工作/原件结构"
```

## `img_overview.py`

输入逐页图片目录（PNG、JPEG、WebP、TIFF 或 BMP）或 PDF。图片按文件顺序读，`p07`、`slide-07`、`page_07`、`07` 这类文件名对应原页码，其余文件自然排序后填尚未占用的页码。PDF 页码从 1 起，逐页用 PDFium 渲染。

输出目录中有 `pages/pNN.png`、每张 3×3 的 `contact/contact-NN.png` 和 `overview.json`。页面等比放进 1920×1080 的白底画布，`image_region` 记录图像占用的区域。颜色数的是归一化后画布的全量像素，包括白边。先选还未归组的高频色，再并入每通道差不超过 2 的相邻色。计数相同按色值排序，合并不传递，结果保留组的代表色、像素数和比例。

```sh
"$PY" -IB -X utf8 "img_overview.py" "原图" --out "工作/概览" --pages 7 14 17 --top 8
"$PY" -IB -X utf8 "img_overview.py" "原件.pdf" --out "工作/PDF概览"
```

```powershell
& "$PY" -IB -X utf8 "img_overview.py" "原图" --out "工作/概览" --pages 7 14 17 --top 8
& "$PY" -IB -X utf8 "img_overview.py" "原件.pdf" --out "工作/PDF概览"
```

## `img_measure.py`

输入单页图。坐标用图像实际像素，原点在左上。先用概览工具归一化，可直接得到风格包使用的 1920×1080 坐标。每个 `--region x,y,w,h` 生成一项结果，可重复提供。省略时量全页。每项 JSON 带 `page`、`region`、`method`、`parameters` 和可放入风格包的 `provenance` 文本。

| 子命令 | 怎么量 | 输出 |
|---|---|---|
| `sample` | 精确 RGB 计数，可先按目标色、深色或浅色筛选 | 色值、像素数、占命中像素的比例，原图像素未缩放 |
| `rows`、`cols` | 按颜色做行或列投影，`--min-pixels` 定最少命中像素，`--gap` 定容许跨过的空行或空列 | 每段的 `start`、`end`、框和命中像素数 |
| `boxes` | 按 4 或 8 邻接找相连区域，`--min-area` 去掉小点 | 每块的框和命中像素数 |
| `lines` | 找同色的连续长像素段，把相邻扫描线中的长段合起来 | 方向、框、长度、厚度和命中像素数 |

框是 `[x,y,w,h]`，投影 `end` 为开区间。十六进制色使用 `--tol`（RGB 每通道的绝对差）。`dark` / `light` 分别筛 `--lumcut` 以下或以上的亮度。文字框只表示墨迹范围，底沿可直接核像素，字体基线需要原字体的度量。

加 `--brief` 会输出一行紧凑 JSON。页码和方法只写一次，每个区域仍有坐标。简表里的颜色为 `[HEX,像素数,比例]`，行列段直接给框，相连区域为 `[框,命中像素数]`，线为 `[方向,框]`。需要保留取数参数和来源时用普通输出。

```sh
"$PY" -IB -X utf8 "img_measure.py" sample "工作/PDF概览/pages/p05.png" --region "1700,300,120,400" --region "200,130,800,60" --brief
"$PY" -IB -X utf8 "img_measure.py" rows "工作/PDF概览/pages/p05.png" --region "100,100,800,120" --color "1E5FBF" --tol 24
"$PY" -IB -X utf8 "img_measure.py" cols "工作/PDF概览/pages/p08.png" --region "200,400,700,180" --color "light" --lumcut 238
"$PY" -IB -X utf8 "img_measure.py" boxes "工作/PDF概览/pages/p08.png" --color "light" --lumcut 238 --min-area 50
"$PY" -IB -X utf8 "img_measure.py" lines "工作/PDF概览/pages/p09.png" --region "120,240,1600,700" --color "CCCCCC" --tol 5 --direction "horizontal" --min-length 300
```

```powershell
& "$PY" -IB -X utf8 "img_measure.py" sample "工作/PDF概览/pages/p05.png" --region "1700,300,120,400" --region "200,130,800,60" --brief
& "$PY" -IB -X utf8 "img_measure.py" rows "工作/PDF概览/pages/p05.png" --region "100,100,800,120" --color "1E5FBF" --tol 24
& "$PY" -IB -X utf8 "img_measure.py" cols "工作/PDF概览/pages/p08.png" --region "200,400,700,180" --color "light" --lumcut 238
& "$PY" -IB -X utf8 "img_measure.py" boxes "工作/PDF概览/pages/p08.png" --color "light" --lumcut 238 --min-area 50
& "$PY" -IB -X utf8 "img_measure.py" lines "工作/PDF概览/pages/p09.png" --region "120,240,1600,700" --color "CCCCCC" --tol 5 --direction "horizontal" --min-length 300
```

## `font_match.py`

`list` 输入一个或多个字体文件，逐字面输出文件、从 0 起的索引、族名、样式及字高比。加 `--glyphs` 会列出支持的 Unicode 字符码位，读取常见 SFNT cmap 格式 4、12、13。`match` 输入同一行文字、原图墨迹高度与宽度，以及候选文件。字体集合按 `路径::index` 指定字面，省略时用索引 0。中文候选只记名字。对比用到的中文字体文件留在本机。

`list` 的 `--size-px` 设度量字号（默认 1024），`--line-height` 设行盒高度（默认 ascent + descent），都用 px。结果有 `ascent_px`、`descent_px`、`cap_height_px` 与 `cap_top_from_line_top_px`，可用最后一项从大写墨迹顶沿反推行盒顶。这是单字体度量，实排时还要看浏览器的字体回退和行框。

字高比用大写 H 的墨迹高度除以字号。换算字号后按原行与候选行的墨迹宽度差排序，输出字高比、字号（px 和按 2 px/pt 换算的磅数）、候选墨迹宽度和有符号差值。必要时可用 `--measure asc` 改用小写 h 的升部高度。加 `--image`、`--region` 和 `--out` 可输出上下比对 PNG。深底浅字时把 `--fg`、`--bg` 一起传入。

```sh
"$PY" -IB -X utf8 "font_match.py" list "字体集合.ttc"
"$PY" -IB -X utf8 "font_match.py" list "字体集合.ttc::3" --size-px 112 --line-height 120
"$PY" -IB -X utf8 "font_match.py" match --text "2026 REVIEW" --ref-cap 96 --ref-width 410 --image "原图/slide-08.png" --region "200,400,700,180" --fg "FFFFFF" --bg "1E5FBF" --out "工作/字体对照.png" "字体集合.ttc::3" "窄体候选.ttf"
```

```powershell
& "$PY" -IB -X utf8 "font_match.py" list "字体集合.ttc"
& "$PY" -IB -X utf8 "font_match.py" list "字体集合.ttc::3" --size-px 112 --line-height 120
& "$PY" -IB -X utf8 "font_match.py" match --text "2026 REVIEW" --ref-cap 96 --ref-width 410 --image "原图/slide-08.png" --region "200,400,700,180" --fg "FFFFFF" --bg "1E5FBF" --out "工作/字体对照.png" "字体集合.ttc::3" "窄体候选.ttf"
```

## `shoot_compare.py`

输入风格包、逐页原图目录和可选的**样张**页码。给页码时只核对并截图指定样张，清单中的其他样张可以稍后再写。省略页码会截全部样张。原图按样张 `from_pages` 第一个页码取，旧包兼读 `from_page`，再缺则用样张文件名页码。

启动浏览器前检查全部选定样张、行内样式和引用的样式表，沿 `@import` 继续检查。发现外链、越出风格包或缺少引用文件时退出 `2`，报告样张页码、文件、能取得的行号和引用位置。浏览器打开带本地资源内容安全策略的临时 HTML 副本，运行结束后清理这些副本。

每页使用本次新建的浏览器配置目录，截图结束后默认清理。排错时加 `--keep-temp` 可保留这些目录，路径打印到标准错误，并列在结果的 `temporary` 中。浏览器的 PID 和配置路径始终写进 `browser-processes.jsonl`。超时只停止该次启动的 PID，单页浏览器错误另有日志。

拉片和出稿的浏览器查找顺序相同。

1. 命令行的 `--browser`。
2. 环境变量 `HTML2PPTX_BROWSER`。前两项只要设置了，指向不可执行就报错。
3. 本机常见安装位置，再查 `PATH`。
4. 用户目录下的共用缓存 `~/.cache/html2pptx/chrome-headless-shell/<版本>/`。版本号按数字从新到旧，先找对应平台子目录，再找该版本目录中的可执行文件。

默认输出 `<风格包>/compare/`，处理只读包时传 `--out`。产物包含 `shots/pNN.png`、原图 / 样张 / 各占 50% 叠图 / 差异四宫格，以及本次所跑页面的 `numbers.json`。在 1920×1080 原尺寸上算 RGB 通道绝对差，每像素先取三通道平均。大差像素默认严格大于 `40/255`，可用 `--threshold` 改。

```sh
"$PY" -IB -X utf8 "shoot_compare.py" "风格包" "原图" "p07" "p14" "p17" --out "工作/compare" --timeout 45
```

```powershell
& "$PY" -IB -X utf8 "shoot_compare.py" "风格包" "原图" "p07" "p14" "p17" --out "工作/compare" --timeout 45
```

## `validate_style_pack.py`

输入 v0.3 风格包目录。可选 `--pages` 检查逐页记录，`--vocab` 直接从 HTML 约定第六节之一读表，`--out` 另存相同的 JSON。输出 `errors` 和 `warnings`，HTML 项附文件、可取得的行号、元素或选择器、属性，及相关样张。

`color_adjusted` 按颜色角色写，每项有 `original`、`adjusted`、`why`，其中 `adjusted` 与 `color` 对应角色相同。西文字体的 `font.<角色>.local` 可混写 PostScript 名和字面对象。对象写 `postscript`，可加 `family`、数字 `weight`（400 或 700）和 `style`（`normal` 或 `italic`）。`checks.roles_confirmed_by_user` 可写 `yes`、`no`、`skipped`，另写 `checks.roles_note`，旧布尔值兼容。

随包只带许可允许再分发的西文字体，文件和许可都放在 `style/fonts/`。每个字体文件只放一个字面，工具按内部字面信息识别，文件名可自定。`font.<角色>.file` 填 `style/fonts/Inter-Regular.ttf` 或 `fonts/Inter-Regular.ttf`。`tokens_from_style.py` 可用 `--fonts-dir` 指定字体来源。生成时从 `file` 复制西文字体，CSS 用包内相对引用，如 `url("fonts/Inter-Regular.ttf")`。生成器会提示并跳过中文字体、字体集合和读不了的文件。`local()` 只用于能确认的西文字面。工具用全名或 PostScript 名匹配本机字面或同一条 `src` 里的随包字面，再查 `cmap`。中文系统字体及无法确认的本地字体只写进 `font-family`。遇到缺 `fonttools` 的提示，先补依赖再跑。中文 `ea` 需要兜底时写 `Microsoft YaHei`，`fallback` 写 Windows 微软雅黑、Mac 苹方。旧的 `--link-fonts` 已移除。

校验检查包内的字体文件、`font.<角色>.file`，以及 `style/fonts.css` 和样张用到的所有样式里的 `@font-face`。随包可用单字面的 `.ttf`、`.otf`、`.woff`、`.woff2`。`style/fonts/` 也按文件头识别。任一字面的 `cmap` 有超过 32 个 CJK 统一汉字（U+4E00–U+9FFF），就报 `font.cjk`，带大量汉字的日文、韩文字体也一样。32 个给西文字体偶尔收录的几个汉字留余量。全是西文字面的字体集合报 `font.collection`，因为浏览器从集合的 URL 加载第一个字面。读不了时给 `font.unreadable` 警告并列原因。中文或无法确认的 `local()` 报 `font.local`，内嵌字体报 `font.embedded`，字体路径错报 `font.file`，散落字体给 `font.stray` 提醒。旧的 v0.2 校验入口也会查字体文件。

固定标签会同时比对 `fixed_text` 的 `text` 和 `original`，比对时去掉空白。`text` 最多八个中文字或十六个英文字母，`original` 最多二十四字符，两边都不能带数字，末尾可带一个冒号。槽里的记号、页框、装饰、页码、整张表格无需补文字宽度。逐页记录校验 `borrowed_for`、`no_sample_reason`、不收页的类型和备注。旧记录把未写样张的理由放在 `notes` 时会提醒迁移。

HTML 查四层、内容区和继承到每段文字的标注。CSS 查行内样式、`<style>` 和本地样式表。原生图表盒检查内联 `application/json` 和参照线数值。参照线可写有限数字或带单位的单个数值。图表样式里的参照线检查颜色角色和 0 至 30 磅的线宽，可见标签还检查位置、颜色、字体及字号。预览元素只检查资源路径。可静态识别的、值仍不明的相关 CSS 变量及可能裁字声明会提醒。实际几何、层叠和转换效果要用浏览器或转换器核对。

```sh
"$PY" -IB -X utf8 "validate_style_pack.py" "风格包" --pages "pages.json" --vocab "../references/HTML页面约定.md" --out "工作/校验.json"
```

```powershell
& "$PY" -IB -X utf8 "validate_style_pack.py" "风格包" --pages "pages.json" --vocab "../references/HTML页面约定.md" --out "工作/校验.json"
```

## `make_report.py`

输入风格包，默认读取它旁边的 `pages.json` 和包内 `compare/`。可指定 `--pages`、`--compare` 和 `--originals`。默认输出包旁的 `拉片报告.html`（权限 644）和 `拉片报告-图片/`。重跑会覆盖同名配图，移去已用不到的报告配图。HTML 和配图目录一起移动，可以离线打开、点开页图详情、打印。

毛病清单读 `checks.issues`，相同项合并页码。判断节读 `checks.judgments`，配色节单列完整的 `semantics`。用户选择、开源替代、对比度备注和字号使用页分别读 `conflicts[].user_choice`、`font.<角色>.original.open_source`、`checks.contrast[].note` 和逐页 `size_roles`。报告以「未填」标注缺项，CLI 的 JSON 中有对应的 `warnings`。字号字体按样式表同一规则内的字号和字体变量取值，也支持同名的声明字体角色。

打码文件如 `{"p09":[[130,270,380,450]]}`。矩形是原图归一化到 1920×1080 后的 `[x,y,w,h]`。工具以实色覆盖缩略图和详情图。样张四格需 `shoot_compare.py` 输出的格子坐标，并应给足能同时覆盖各格敏感内容的区域。字体对比用 `--font-comparison 页码=PNG`，工具读取新字体对比图内的裁图坐标。旧字体对比图可用 `--font-comparison '页码@x,y,w,h=PNG'` 指定原图裁框。字体图只有原图裁块与遮罩相交处会被覆盖。需要打码的图如果坐标无从核对，报告会略去该图。包内原图和内部比较图始终只读。

```sh
"$PY" -IB -X utf8 "make_report.py" "风格包" --pages "pages.json" --originals "原图" --compare "工作/compare" --mask "工作/mask.json" --font-comparison "p14=工作/字体对照.png" --out "工作/拉片报告.html"
```

```powershell
& "$PY" -IB -X utf8 "make_report.py" "风格包" --pages "pages.json" --originals "原图" --compare "工作/compare" --mask "工作/mask.json" --font-comparison "p14=工作/字体对照.png" --out "工作/拉片报告.html"
```
