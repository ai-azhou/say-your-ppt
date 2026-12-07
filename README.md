# say-your-ppt

说一段「我今年干了啥」，再给一个资料文件夹，出两份原生、能直接改的 PPT：一份上台讲，一份发给领导看。数字只从你的材料和你说的话里来，一个都不编。

## 三个技能

| 目录 | 技能 | 做什么 |
|---|---|---|
| `skills/say-ppt` | 能上台的PPT | 口述、讲稿或大纲加资料文件夹，出上台版（克制的动画，讲稿在备注里）和发给领导版（不靠讲也看得懂）两份 pptx，附事实表、待核清单、数字体检表和「我替你假设了这些」 |
| `skills/say-ppt-template` | PPT拉片 | 逐页拆一份公司模板，读出颜色、字体、字号和版式，交出风格包，「能上台的PPT」照它的样子出稿 |
| `skills/say-ppt-audit` | 数字体检 | 给 pptx 里的每个数字到原始材料找出处，标红黄绿 |

三个技能会互相调用，建议一起装。

## 安装

### 用 npx skills（Claude Code、Codex、Cursor 等）

```bash
npx skills add ai-azhou/say-your-ppt --skill '*' -g
```

`--skill '*'` 会装上 `say-ppt`、`say-ppt-template` 和 `say-ppt-audit`，`-g` 是装到用户目录、哪个文件夹里都能用。它会问你装给哪个 Agent，也可以用 `-a claude-code` 这样直接指定。只想先看看有哪些技能，用 `--list`。

### 豆包电脑版

1. 在豆包电脑版切到「工作模式」，选「本地电脑」，把下面这句话发给豆包。

   > 从 GitHub 开发者平台拉取 ai-azhou/say-your-ppt 并安装 Skills，若无法拉取则切换为从 Gitee 开发者平台拉取 gevoll/say-your-ppt 并安装

2. 拉取后，Agent 把仓库 `skills/` 下的 `say-ppt`、`say-ppt-template` 和 `say-ppt-audit` 三个文件夹复制到本机 `~/.agents/skills/`。Windows 用当前用户目录下的 `.agents\skills\`。已有同名文件夹时，先改名移到 `skills` 目录外备份，再复制。
3. 按下一节的 `安装提示词.md` 装环境。装好后，在输入框输入「/」，可以在「来自本机」里看到 Say Ppt、Say Ppt Template 和 Say Ppt Audit。

### 装好以后，装环境

三个技能装好后，把 [安装提示词.md](安装提示词.md) 代码框里的内容整段发给你的 Agent。它会照三个技能 SKILL.md 里的「环境」一节检查这台电脑，装 Python 库，找一个能在后台跑的浏览器，装西文字体，最后跑一遍样张，确认能出 PPT。下载浏览器、装字体之前会先问你。

## 怎么用

直接跟 Agent 说：

- 「帮我做述职 PPT」，再给它口述文字（语音转的就行）和资料文件夹（周报、表格、PDF）。
- 「拉片，照这份模板的样子做」，给它公司模板（pptx、potx 或 PDF）。
- 「给这份 PPT 做数字体检」，给它 pptx 和原始材料。

做 PPT 的过程中会停三次等你：事实表和关系、内容树和大纲、有问题的页。数字找不到出处的不上 PPT，进待核清单。你说「这个别写」的话，和材料里标着「勿外传」「保密」的内容，不进 PPT，也不进备注。资料文件夹只读，你的原文件不改。

不想装技能，也可以把 [一段话版提示词](skills/say-ppt/一段话版提示词.md) 整段复制给能读本地文件的 AI。

## 需要什么

- Python 3.12 或 3.14。
- Chrome 或 Edge。都没有时，安装提示词会帮你从国内镜像下载一个后台浏览器（Mac 约 100 MB，Windows 约 123 MB）。
- 打开成品用 PowerPoint 或 WPS。
- PPT拉片要把 pptx 模板逐页出图时用 LibreOffice；没有的话，把模板另存成 PDF 给它就行。

## 字体

随技能只带西文开源字体 Inter 和 JetBrains Mono（SIL OFL 1.1，许可文件在 `skills/say-ppt/fonts/`）。中文不随包带字体，用系统字体：PPT 里写微软雅黑，Windows 自带，Mac 上的 PowerPoint 也自带。拉片出来的风格包同样只带西文字体。

## 作者

你的AI阿舟
