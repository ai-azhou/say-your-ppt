# PPT 拉片脚本 v0.2

用 Python 3.12 或 3.14。依赖 `python-pptx`、`lxml`、`Pillow`、`pypdfium2`。脚本只读原件，每个步骤的产物写进 `--out`，同名产物已有时请换目录。

| 脚本 | 输入 | 产物 |
|---|---|---|
| `read_pptx.py` | PPTX / POTX | `structure.json` 和短版 `structure.txt` |
| `render_pages.py` | 同稿 PDF 或 PPTX / POTX，可传 `--structure` | `pages/`、`overlay/`、`contact.png`、`pdf_fonts.json` |
| `measure_style.py` | `structure.json`，可传 `--pages` | `style_candidates.json` |
| `extract_assets.py` | PPTX / POTX，可传 `--structure` | `assets/`、`assets.json` |
| `check_consistency.py` | `structure.json` | `issues.json` |
| `validate_style_pack_v02.py` | `style-pack/0.2` 的包，可传 `--structure` 和 `--stage` | 标准输出 JSON，可传 `--out` 指定写入 `validation.json` 的目录 |

从 `scripts` 目录运行。已有 PDF 时把原件 PDF 传给第二步。只有 PPT 时，第二步传原件，脚本调用本机后台转换。可加 `--soffice` 指定已有的转换程序，`--fontconfig` 指定配置，`--fonts-dir` 限制字体目录并沿用配置中的替代规则。各步可以共用 `out`。

```sh
python -IB read_pptx.py 原件.pptx --out out
python -IB render_pages.py 原件.pdf --out out
python -IB measure_style.py out/structure.json --pages out/pages --out out
python -IB extract_assets.py 原件.pptx --structure out/structure.json --out out
python -IB check_consistency.py out/structure.json --out out
python -IB -X utf8 "validate_style_pack_v02.py" "风格包" --structure "out/structure.json" --out "风格包校验"
python -IB -m unittest discover -s tests -v
```

上述校验命令只适用于 `style-pack/0.2`。v0.3 风格包的校验命令见 [当前脚本说明](README.md#validate_style_packpy)。

## 哪份文件先看

- **`structure.txt`** 每形状一行，给叠框号、类型、位置、填充、字号、字色和前 20 字。详细结构有组合子形状、旋转角点、形状的直接阴影与主题阴影引用、段落行距来源、自动缩字号与明写的缩放。每页有动画计数、效果、目标和切换信息，`auto_advance_ms` 单位为毫秒。直接效果和主题引用并存时用图确认显示结果。
- **`pdf_fonts.json`** 按页给原稿实际用字声明、PDF 文字对象的字体族名和嵌入状态。 `match` 是族名一致且字体已嵌入；`review` 有名单差异或未嵌入；`insufficient_evidence` 是一边没拿到有效名单。比较时会去掉子集前缀和常见字重后缀。图表内建标签、符号和转成轮廓的字要另看。隐藏页被 PDF 省略时保留原页码。叠框号优先放在框外，拥挤时会省去容易挡字的标号。
- **`style_candidates.json`** 给字数、颜色面积和归一化字号。不按字号大小直接断定角色。用 `role_candidates` 看正文页标题、正文段落的候选位置，再看同角色的字体、字号和行距统计。页边底色需第二步的逐页图。正文色先找对段落，再到 `issues.json` 核实实际底色。
- **`issues.json`** 的 `text_contrast` 按文字位置和前后堆叠找纯色填充，透明度叠成实色后算比值，给页、形状编号和底色来源。图片、渐变、未知轮廓和未解析字号颜色列在 `contrast_unresolved`，要结合图。文字碰到其他形状的候选见 `text_shape_overlap`，文字被前方形状遮住和跨到后方小色块上分别记。跑出来的比值是结构和估算字形的证据。文本框恰好贴着小圆点也可能需要看图。空版式占位符只在 `pages[].empty_placeholders` 记录，示例文字检查只扫页面上的文字。
- **`issues.json` 的其他候选** 按形状名、位置和问题合并，同一个纯色对比度问题按配色合并。`pages` 列页码，`occurrences` 保留每处定位。 `candidate_counts` 数合并后的条目。重复的页脚、通栏和有意裁边的装饰不必逐页写。 `edge_exceptions` 记下按出血装饰过滤的数量，形状越界是否有意仍可看图。
- **`assets.json`** 有原件路径、哈希、使用页和矢量形状。用 `candidate_role` 区分占位框、文字所在的框和可能充当装饰的形状。再按 `used_pages` 和图挑真正要留的素材。外链和缺失部件列在 `unavailable`。
- **风格包校验** 要 `schema: style-pack/0.2`。 `checks.contrast` 只核实际组合，所列底色可用角色或六位色值。低于下限的原稿值可在拉片包中用 `measured:…` 保留，配方和容量按下限。 `--stage` 将正文出稿下限提高到 18 磅。传原稿 `--structure` 可核版式名。失败返回退出码 1，并列字段和原因。
