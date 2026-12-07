# 出 PPT 的脚本

用无头浏览器排版，再把每页写成可编辑的 PPTX 文本框、形状、线、图片、表格和图表。页面按 HTML 约定 v0.1 书写，风格包用 v0.3，内容用 deck/2。同一份 HTML 为上台版和发给领导版各排一次。

## 文件

| 文件 | 做什么 |
|---|---|
| `html2pptx.py` | 入口：HTML 页面转两版原生 PPTX，同时检查排版、内容和中文字体 |
| `browser_driver.py`、`browser.mjs`、`measure.js` | 找浏览器、驱动无头浏览器排版、量出每个元素 |
| `deck_html.py`、`style_html.py`、`layout_contract.py`、`check_layout.py` | 读 deck/2 和风格包，按 `references/HTML页面约定.md` 做检查 |
| `chart_html.py`、`native.py`、`calibration.json` | 写原生文本框、形状、表格、图表和动画；字体基线的校准数据 |
| `check_deck.py` | 写出来以后，直接读 PPTX 再查一遍 |
| `_deck.py`、`_draw.py`、`_motion.py`、`_package.py`、`_charts.py`、`_style.py`、`_layouts.py`、`_inspect.py`、`_metrics.py` | 共用的写入层和检查层，上面几个脚本会调用 |

页面怎么写、要标哪些属性、哪些 CSS 能转，见 `references/HTML页面约定.md`。

## 命令

在主技能目录运行，使用已有的 Python 3.12 或 3.14 环境。运行环境需要 `python-pptx`、`lxml` 和 Pillow。Node 22 及以上可使用 CDP，Node 缺席时也能转换。

```sh
python -I scripts/html2pptx.py \
  --pages 输出/pages --style 风格包 --deck deck.json --out 输出 \
  [--variant both|stage|handout] [--fonts 字体目录] [--browser 浏览器路径] [--keep-temp]
```

方括号里是可选参数。默认 `--variant both`，一次出两份。

| 参数 | 输入 |
|---|---|
| `--pages` | 一页一个 HTML，文件名例如 `p03.html`。CSS、图片、字体从 HTML 的本地相对路径读取。画布 1920×1080，用固定长度或相对容器的百分比，别用 `vh`。共用文字类写成 `.t-<名字>`。 |
| `--style` | 含 `style.json` 的风格包目录。颜色、下限、固定字白名单、图表样式从这里读。HTML 仍需链接 CSS。 |
| `--deck` | 可选。deck/2 JSON，页的 `id` 对应 HTML 文件名，块的 `id` 对应 `data-el`。子项可以写成 `tl.items.2`。待核页在上台版置于最后并隐藏，发给领导版省去。 |
| `--out` | 两版 PPTX、检查 JSON、元素清单和截图的输出目录。 |
| `--fonts` | 可选。包里的 `@font-face` 优先读取它指向的西文字体文件。文件缺失时查同名文件，默认从技能根目录的 `fonts/` 查找。PPTX 按记录的字体名在打开端选字，换字体可能改变断行。 |
| `--browser` | 可选。指定本机浏览器可执行文件，优先级最高。 |
| `--keep-temp` | 可选。保留并打印本次转换的临时目录。默认在转换结束时清理本次临时目录，转换失败时也清理。 |

有 deck 时先校验 schema，再校验页号、块 ID、点击目标、讲稿点击标记和表格、图表数据的列数。校验器覆盖当前 schema 用到的类型、必填项、枚举、常量、正则、取值和数组长度边界、条件、组合与附加属性规则。转换将讲稿写入两版备注，按照 `clicks` 给上台版挂动画。上台版每页加单击淡入换页，发给领导版保持零动画、零换页效果。不给 deck 时，备注留空，跳过内容来源、内容覆盖和主角强调色核对，检查 JSON 中记「没给 deck，跳过」。固定字白名单、纯符号和其余布局检查照常运行。

在上台版，单独点击的子项是幻灯片顶层的原生组。可一组一组选择并移动，组内仍可编辑。要一起挪动整块，需要同时选择其各个子组和其余形状。发给领导版保留 HTML 的父子分组。

`data-show` 取 `stage` 或 `handout`，由版本 CSS 隐藏另一版的元素。出处放在 `frame` 层的 `data-area="footer"`。共用表头通过 `data-ref` 引用块字段。风格标签用 `data-field="fixed"`，检查对照 `style.json` 中 `fixed_text` 的 `text` 或 `original`，比较时略去空白。白名单的 `text` 至多八个汉字或十六个英文字母，`original` 至多二十四个字符。两者均可在末尾带一个冒号，数字和其他标点禁用。是否属于所有材料通用的风格用语由人审。

页框和水印的 `data-field="frame"` 必须取完整的 `meta.report`、`meta.team`、`meta.period`、章号、章名或页码。拆开画的水印每块都加同一个 `data-split="period"` 等字段路径。至少两块，按 DOM 顺序拼回完整值。例如 `meta.period` 为 `2026` 时，可以用两块 `20` 和 `26`。没有填写 `period` 的 deck 省略报告期水印。

在 `frame` 层写 `data-field="frame"`，同时用 `data-auto="page-no"` 填页码或 `data-auto="page-total"` 填总页数。每个元素只放一串数字占位。转换器按本版排好的页序填字，按占位位数补零，页 3 用 `01` 占位会填出 `03`。上台版把待核页移到末尾并计入总数，发给领导版省去待核页。不给 deck 时按 HTML 文件顺序计数。

```html
<div data-el="pno">
  <span data-field="frame" data-auto="page-no" data-role="footnote">01</span>
  <span data-field="mark" data-role="footnote"> / </span>
  <span data-field="frame" data-auto="page-total" data-role="footnote">01</span>
</div>
```

在画布上用 `--footer-gap`（例如 `48px`）指定内容区底边和页脚区之间的最小留白。没有定义时使用 `--grid-gutter`。

中西文字体配对取 `--style` 的 `style.json`。CSS 先放西文字体和西文兜底，再放系统中文字体。风格包（含拉片模板）随附的字体文件只收西文。四套内置包的 PPT 写微软雅黑，检查允许按 `ea` 和中文 `fallback` 声明的微软雅黑、苹方。

### 输出和退出码

| 输出 | 内容 |
|---|---|
| `上台版.pptx`、`发给领导版.pptx` | 可编辑的两版 PPTX，可单独指定要写哪一版。 |
| `检查-上台版.json`、`检查-发给领导版.json` | 检查的观测数，分开列出 `errors`、`warnings`、`skipped`。每项问题附页号、块名、数值和说明。 |
| `元素清单-上台版.json`、`元素清单-发给领导版.json` | 每页画布坐标和内容区相对坐标、字形和断点、层、字段和原生形状 ID，包含浏览器、检查与写入耗时。 |
| `截图/上台版/p03.png`、`截图/发给领导版/p03.png` | 浏览器实际排版截图。重跑后，转换器会删除并列出该版本本次未生成的 `pNN.png` 旧截图。 |

- **0**：选定版本都已写出，检查无错误。打开 JSON 确认警告，再看截图版面。
- **1**：PPTX 已写出。按 JSON 中的页号、块和原因修页面，再重跑出稿。
- **2**：本次转换无法完成。终端会提示检查浏览器、HTML、deck、风格包或路径。需要留存排错用的临时文件时，加 `--keep-temp` 重跑。

### Python 函数入口

```python
from html2pptx import convert

result = convert(
    pages="输出/pages",
    style="风格包",
    out="输出",
    deck="deck.json",
    variant="both",
    fonts=None,
    browser=None,
    keep_temp=False,
)
stage = result["variants"]["stage"]
print(result["exit_code"], stage["pptx"], stage["checks"])
```

调用端将主技能的 `scripts/` 加入导入路径。每个版本返回 `pptx`、`checks`、`layout`、`shots` 四个 `Path`，`errors`、`warnings` 两个数量和可空的 `font_notice`。输入或运行条件无效时，函数抛出 `_deck.InputError` 或 `OSError`。命令行把这些异常转成退出码 2。

## 找浏览器和下载后台浏览器

按下面顺序找浏览器。

1. `--browser` 指定的可执行文件。
2. 环境变量 `HTML2PPTX_BROWSER`。
3. 先查系统安装位置，再查 `PATH`。
4. 用户目录 `~/.cache/html2pptx/chrome-headless-shell/<版本>/` 里的后台浏览器。缓存有多版时，从版本号最新的开始找。

| 系统 | 自动查找的常见路径 |
|---|---|
| macOS | `/Applications` 或 `~/Applications` 下的 `Google Chrome.app/Contents/MacOS/Google Chrome`、`Microsoft Edge.app/Contents/MacOS/Microsoft Edge`、`Chromium.app/Contents/MacOS/Chromium`、`Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing`。 |
| Windows | 在 `%ProgramFiles(x86)%`、`%ProgramFiles%`、`%LOCALAPPDATA%` 下查 `Google\Chrome\Application\chrome.exe`、`Microsoft\Edge\Application\msedge.exe`、`Chromium\Application\chrome.exe`。这一轮未在 Windows 实机测命令。 |
| Linux | `/usr/bin/` 下的 `google-chrome`、`google-chrome-stable`、`microsoft-edge`、`microsoft-edge-stable`、`chromium`、`chromium-browser`，以及 `/opt/google/chrome/chrome`、`/opt/microsoft/msedge/msedge`、`/snap/bin/chromium`。 |

Windows 在 `PATH` 里依次找 `chrome.exe`、`msedge.exe` 和 `chromium.exe`。macOS 和 Linux 依次找 `google-chrome`、`google-chrome-stable`、`microsoft-edge`、`microsoft-edge-stable`、`chromium`、`chromium-browser`、`chrome` 和 `msedge`。

[Edge 官方路径和调试参数](https://learn.microsoft.com/en-us/microsoft-edge/web-ai/devtools-mcp-server)

没有本机浏览器时，选择 Chrome for Testing 的 headless shell。下表是 `158.0.8127.107` 的压缩包字节数，两个下载源均通过 HTTP HEAD 核到同样的数。Windows 64 位的平台名为 `win64`。

| 平台 | 字节数 | 官方地址 | 国内镜像 |
|---|---:|---|---|
| macOS Apple 芯片 | 105,065,585（100.2 MiB） | [mac-arm64](https://storage.googleapis.com/chrome-for-testing-public/158.0.8127.107/mac-arm64/chrome-headless-shell-mac-arm64.zip) | [mac-arm64](https://cdn.npmmirror.com/binaries/chrome-for-testing/158.0.8127.107/mac-arm64/chrome-headless-shell-mac-arm64.zip) |
| macOS Intel | 111,826,542（106.6 MiB） | [mac-x64](https://storage.googleapis.com/chrome-for-testing-public/158.0.8127.107/mac-x64/chrome-headless-shell-mac-x64.zip) | [mac-x64](https://cdn.npmmirror.com/binaries/chrome-for-testing/158.0.8127.107/mac-x64/chrome-headless-shell-mac-x64.zip) |
| Windows x64 | 129,064,493（123.1 MiB） | [win64](https://storage.googleapis.com/chrome-for-testing-public/158.0.8127.107/win64/chrome-headless-shell-win64.zip) | [win64](https://cdn.npmmirror.com/binaries/chrome-for-testing/158.0.8127.107/win64/chrome-headless-shell-win64.zip) |

官方地址格式为 `https://storage.googleapis.com/chrome-for-testing-public/<版本>/<平台>/chrome-headless-shell-<平台>.zip`。镜像格式把前缀替换为 `https://cdn.npmmirror.com/binaries/chrome-for-testing`。选好平台后，把压缩包解压到 `~/.cache/html2pptx/chrome-headless-shell/158.0.8127.107/`，保留解压后的 `chrome-headless-shell-<平台>/` 目录和里面的文件。转换器会自动查找其中的 `chrome-headless-shell`，Windows 查找 `chrome-headless-shell.exe`。解压在别处时，把 `HTML2PPTX_BROWSER` 设置为可执行文件的完整路径。此次只查了下载地址和大小。 [官方版本清单](https://googlechromelabs.github.io/chrome-for-testing/) · [镜像配置](https://github.com/cnpm/binary-mirror-config/blob/master/package.json)

Node 22 及以上且有内置 `WebSocket` 和 `fetch` 时，转换器用 CDP，固定视口并等待字体、图片加载后测量和截图。没有可用的 Node 时用浏览器命令行 `--dump-dom`、`--virtual-time-budget`、`--screenshot`。本机通过 `--window-size=1920,1080` 得到 1920×1080 的 PNG，页面中 `innerHeight` 实测 993 px。用 `vh` 会跟着 993 px 算，页面请始终固定 1920×1080 的画布。 [官方无头参数](https://developer.chrome.com/docs/automation-and-testing/headless-cli)

技能的四个西文字体文件（Inter 和 JetBrains Mono 的常规、粗体）合计约 0.91 MB，随技能带。中文用系统字体。Windows 浏览器用系统的微软雅黑。Mac 上转换器先在 PowerPoint、WPS 的程序包和本机字体目录找微软雅黑常规体、粗体，量字和截图时原地读取。两款读不全时，浏览器按页面的字体栈回退，内置包优先用苹方。读得到浏览器所用字面时，检查 JSON 会记录实际字体。终端也会提示断行可能有出入。PPT 仍写微软雅黑。

## 装好以后先跑一遍

从技能目录运行以下任一组命令。两组都在系统临时目录建立一个新文件夹。也可以把 `out` 设成技能目录外你指定的输出路径。

macOS 或 Linux

```sh
out=$(mktemp -d "${TMPDIR:-/tmp}/出稿验收.XXXXXXXX")
python -B scripts/html2pptx.py --pages "styles/A-年报网格/samples" --style "styles/A-年报网格" --deck "styles/A-年报网格/samples/deck.json" --variant stage --out "$out"
python -B scripts/html2pptx.py --pages "styles/A-年报网格/samples" --style "styles/A-年报网格" --deck "styles/A-年报网格/samples/deck.json" --variant handout --out "$out"
python -B scripts/check_deck.py "$out/上台版.pptx" --out "$out/检查文件-上台版.json"
python -B scripts/check_deck.py "$out/发给领导版.pptx" --out "$out/检查文件-发给领导版.json"
```

Windows PowerShell

```powershell
$out = Join-Path ([IO.Path]::GetTempPath()) ("出稿验收-" + [guid]::NewGuid().ToString("N"))
[IO.Directory]::CreateDirectory("$out") | Out-Null
python -B "scripts\html2pptx.py" --pages "styles\A-年报网格\samples" --style "styles\A-年报网格" --deck "styles\A-年报网格\samples\deck.json" --variant stage --out "$out"
python -B "scripts\html2pptx.py" --pages "styles\A-年报网格\samples" --style "styles\A-年报网格" --deck "styles\A-年报网格\samples\deck.json" --variant handout --out "$out"
python -B "scripts\check_deck.py" "$out\上台版.pptx" --out "$out\检查文件-上台版.json"
python -B "scripts\check_deck.py" "$out\发给领导版.pptx" --out "$out\检查文件-发给领导版.json"
```

四步都应退出 0。年报上台版 18 页，发给领导版 17 页，两次转换和两次文件检查都应报 0 个错误。留白提醒可以逐页核对。Mac 用苹方量字时会另外看到字体提醒。打开 `$out` 内两版的检查报告和截图核对。退出 1 时按对应的 JSON 定位问题，退出 2 时按终端提示检查环境和路径。

## 写入以后再检查

```sh
python -I scripts/check_deck.py 输出/上台版.pptx --out 输出/检查文件-上台版.json
```

此命令直接读 PPTX，复查备注、点击数、图表工作簿、出处、字体和文件属性。HTML 版的点击上限优先使用风格包的 `limits.clicks_per_page`，否则用 deck schema 的限制。可用 `--click-limit` 显式覆盖。装饰层 `decor` 的水印免做对比度检查，其他前景文字照常检查。

旧稿的大字墨迹先从 `--fonts` 或随技能的 `fonts/` 量。缺字库时按 PPT 里写的字体名查本机，字体集合按名字选字面。还是找不到就按原文字框边界检查，报告会记下跳过墨迹的处数和字体名。HTML 稿的墨迹在浏览器排版时已经量过。

HTML 版的边距和字号下限沿用转换时对该页的检查结果。文件缺少对应记录或页面形状经过修改时，结论会提示「版面以转换器的 检查-*.json 为准」。

## 原生图表和对比小图

常规图表框用 `data-native="chart"`，里面的 `script[type="application/json"]` 提供 deck 图表块的类目、系列和数据。对比、数字等块也可以生成小图。给盒子本身标 `data-el`，在图表 JSON 的 `bind` 中填路径。下面的盒子属于 `cmp` 块的第一行，绑定路径都相对 `cmp`，也可以指向同一个块的其他字段。

```html
<div data-el="cmp.rows.0" data-native="chart">
  <script type="application/json">
    {
      "kind": "column",
      "variant": "mini",
      "bind": {
        "categories": ["labels.0", "labels.1"],
        "series": [
          {"name": "rows.0.label", "values": ["rows.0.values.0", "rows.0.values.1"]}
        ]
      },
      "highlight": [1]
    }
  </script>
</div>
```

`bind` 模式需要传 deck。类目和系列名从字符串字段取，数据值可用数字或带同一前缀、单位的数字字符串。像 `46%` 和 `71%` 这样的值写入工作簿时保留数值 46 和 71，图表的数据标签用格式显示百分号。绑定到的字段算作已上屏。两版只读取该版本可见块的数据。盒子里的浏览器预览只参与截图。

在风格包里用 `chart.bar` 设竖柱，`chart.barh` 设横条，`chart.line` 设折线。可在种类里加 `variants`，比如 `chart.bar.variants.mini`，由图表 JSON 的 `variant` 选中。变体覆盖同名选项，省略的选项沿用种类配置。`series_colors` 是各系列的颜色角色，`point_colors` 是第一系列各类目的颜色角色。`highlight.color` 高亮选中的主角数据点。默认图表使用 accent、hair、浅网格线和柱顶数值，隐藏纵轴数字。柱间距超过 500% 时采用 500%，检查 JSON 会报 `chart-gap`。

图表轴标签省略字体或字号角色时，按 `label`、`footnote`、`body` 的顺序使用包里第一个可用角色。显示的标签如果显式引用了未知角色，转换会报错。隐藏的轴无需设置字体。

折线的 `reference` 生成原生虚线，名称放在最后一个点的下方。可在风格包的 `chart.line.reference` 配置颜色、线宽、虚线和标签。数值轴按主系列和参照值计算区间，保留余量，可用 `value_axis.from_zero` 指定从零起，或显式给 `min`、`max`、`major_unit`。
