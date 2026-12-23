# meeting-minutes-pdf

**把会议转写稿与现场照片，整理成可直接交付的中文会议纪要 PDF。**

`Python 3.10+` · `MIT License` · `v2.1`

这是一个面向 AI Agent 的可复用 Skill，也是一套可直接运行的 Python/ReportLab 工具：既有从事实核对到排版交付的工作流，也有可编程的版式库与自动体检脚本。

![示例 PDF 正文页](assets/sample-page-3.png)

> 示例输出：[`scripts/sample_minutes.pdf`](scripts/sample_minutes.pdf)（合成示例，不含真实会议信息）

---

## 为什么做这个 Skill

把会议素材做成 PDF 并不难，难的是交付后不用返工。这个项目把实际踩过的坑固化成了规则和代码：

- **内容不虚**：区分原始事实、引语与整理者判断；明确写出会上没有回答的问题；成品不出现「待补 / 待核 / 待确认」。
- **时间不虚**：内部可以根据素材时点折算议程，但成品只呈现会议当天的实际钟点，不暴露任何素材来源或相对计时提示。
- **版式不挤**：所有边距、块间距、表格内边距统一为布局令牌，而不是靠肉眼「看起来差不多」。
- **交付有门槛**：`check_pdf.py` 自动检查贴线、越界、压线、孤行标题、半空页、标点、单字成行、二维码与禁用来源措辞。
- **PDF 可导航**：自动生成目录页码、书签层级与章节锚点。
- **中文优先**：内置中文避头尾补丁、Windows 微软雅黑与 Linux Noto CJK 字体注册、表格列宽估算。

## 核心特性

| 能力 | 说明 |
|---|---|
| 会议工作流 | 时间基准 → 人名/术语核对 → 结构设计 → 生成 → 体检 → 目视复核 → 清理 |
| 版式组件 | 封面 banner、信息表、议程表、章节条、多级标题、列表、数据表、提示框、引语框、二维码卡片 |
| 自动目录与书签 | `MinutesPDF` + ReportLab `multiBuild` 两遍排版自动填页码 |
| 内容纪律 | 实际钟点、引语原文、数字以现场材料为准、未回答问题显式呈现、不留占位 |
| 交付体检 | `scripts/check_pdf.py` 几何检测 + 二维码回读 + 禁用来源措辞扫描 |
| 可复用脚本 | `scripts/minutes_pdf.py` 既是版式库，也是可直接生成的合成示例 |

## v2.1：成品时间呈现硬规则

从 v2.1 起，**交付给读者的 PDF 只写实际钟点**。内部用于核对事实的录制时刻、总时长、相对时间戳、ASR/转写过程不进入成品。

- 会议时段写实际范围，例如 `2026年06月18日 09:30–11:35（约2小时5分）`。
- 议程写实际时段，例如 `10:10–10:42`。
- 引语署名写实际钟点，例如 `演讲人 A｜10:42 左右`。
- 成品正文、议程、表格、引语署名、脚注、说明与 PDF 元数据不出现 `录音`、`转写`、`音频`、`录制`、`ASR`、`实测时长` 等来源词。

`scripts/check_pdf.py` 已内置这项硬检查：命中任意禁用词即判为致命错误并返回非零退出码。规则细节见 [`SKILL.md`](SKILL.md) 与 [`references/content-rules.md`](references/content-rules.md)。

## 仓库结构

```text
meeting-minutes-pdf/
├── SKILL.md                       # Agent 使用说明与工作流（主入口）
├── README.md                      # 本说明
├── LICENSE                        # MIT
├── requirements.txt               # 运行依赖
├── requirements-optional.txt      # ASR、二维码、图像处理等可选依赖
├── assets/
│   └── sample-page-3.png          # 示例 PDF 正文页预览
├── references/
│   ├── content-rules.md           # 时间、人名、引语、数字与交付纪律
│   ├── layout-tokens.md           # 内边距、间距、线宽、分页策略、列宽公式
│   └── reportlab-traps.md         # ReportLab 中文排版常见坑与修法
└── scripts/
    ├── minutes_pdf.py             # 版式库 + 可运行示例
    ├── check_pdf.py               # 交付前自动体检
    └── sample_minutes.pdf         # 合成示例输出
```

## 快速开始

### 1. 安装依赖

```bash
git clone https://github.com/Misszyw/meeting-minutes-pdf.git
cd meeting-minutes-pdf
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS / Linux: source .venv/bin/activate
pip install -r requirements.txt
```

### 2. 生成示例 PDF

```bash
python scripts/minutes_pdf.py
# -> scripts/sample_minutes.pdf
```

### 3. 运行交付体检

```bash
python scripts/check_pdf.py scripts/sample_minutes.pdf
python scripts/check_pdf.py 你的纪要.pdf --strict
python scripts/check_pdf.py 你的纪要.pdf --qr   # 有二维码时加
```

检查通过时退出码为 0，并输出每页填充率。出现致命问题（含禁用来源措辞）时退出码为 1。

## 作为 Agent Skill 安装

把仓库放到 Agent 的 skills 目录即可。以 DeepSeek Harness / Codex 常见的用户级目录为例：

```powershell
# Windows PowerShell
git clone https://github.com/Misszyw/meeting-minutes-pdf.git "$HOME\.agents\skills\meeting-minutes-pdf"
```

```bash
# macOS / Linux
git clone https://github.com/Misszyw/meeting-minutes-pdf.git ~/.agents/skills/meeting-minutes-pdf
```

然后向 Agent 提问并显式调用 `/meeting-minutes-pdf`，提供转写稿（md/txt）和可用的现场照片，说明想要的文件名即可。例如：

```text
/meeting-minutes-pdf 使用 ./输入资料 中的内容，生成会议纪要 PDF。要求：成品只写实际钟点，不出现素材来源或相对计时提示。
```

## 工作流

```text
Step 0  钉事实：时间基准 / 人名用字 / 关键数字（从图片像素读）
Step 1  定结构：章节骨架 + 信息来源 + 取舍
Step 2  生成：用 scripts/minutes_pdf.py 的组件拼装内容
Step 3  体检：scripts/check_pdf.py 清零致命项
Step 4  通读：渲染封面、密集表格页、图片页、末页逐页校对
Step 5  交付：清理临时文件，只留 PDF + 生成脚本
```

### 内容纪律摘要

- 议程按内部核对后的真实时点编排，但只向读者呈现实际钟点。
- 人名与术语优先以现场投影、署名、Logo 为准，再做 ASR 复核。
- `「」` 内只放发言原话；跨时段句子拆开引用；整理者观点放引号外。
- 关键数字从图片像素读取，保留 `<`、`~` 等符号，不用 OCR 文字流顺序代替读图。
- 成品不留「待补 / 待核 / 待确认 / 编制说明 / 免责声明」。
- 会议未回答的问题要明确写出，避免制造「已经闭环」的错觉。

### 版式纪律摘要

- 默认版心宽 16.6 cm（A4，左右边距 2.2 cm），表格列宽之和必须等于版心宽。
- 文字与框线净距默认不小于 6pt；表格单元格内边距 7.5 / 5.5pt。
- 不给整张大表套 `KeepTogether`；用 `tbl_block()` 自动留上下 8pt，并允许跨页重复表头。
- 小标题与紧随内容用安全的 `KeepTogether`（只绑一小块），避免页底孤行，也不制造半空页。
- 中英混排使用左对齐，避免两端对齐在英文型号处拉出异常字距。
- 字体与避头尾补丁在库内注册，无需业务脚本重复处理。

## 用版式库写自己的纪要

`scripts/minutes_pdf.py` 可以直接 import。最小骨架：

```python
from reportlab.platypus import PageBreak
import scripts.minutes_pdf as mp

story = []
story.append(mp.cover_banner("示例会议", "副标题", "2026年06月18日", "示例城市"))
story += mp.info_block([("会议时间", "2026年06月18日 09:30–11:35")])
story += mp.agenda_block([("09:30–09:36", "开场说明", "主持人")])
story.append(PageBreak())
story += mp.section("一", "会议概览", "导语")
story.append(mp.h2("1.1 核心结论"))
story += mp.bullets(["结论一", "结论二"], numbered=True)
story += mp.tbl_block([["列 A", "列 B"], ["值 1", "值 2"]], [8.3*mp.cm, 8.3*mp.cm])

doc = mp.MinutesPDF("纪要.pdf", {"title": "示例纪要", "header_left": "示例会议", "header_right": "2026-06-18"})
doc.build_story(story)
```

常用 API：`cover_banner`、`subtitle_bar`、`info_block`、`agenda_block`、`section` / `section_parts`、`h2`、`h3p`、`bullets`、`tbl_block`、`callout`、`quote`、`qr_card`、`toc_block`、`MinutesPDF`。

## 自动体检检查什么

`scripts/check_pdf.py` 同时做几何检查与措辞检查：

1. 文字贴线：文字与框线净距小于 4.5pt 判致命，小于 6pt 提示。
2. 文字越界：超出左右版心。
3. 文字压线：横线穿过文字行框。
4. 孤行标题：标题落在页底而正文翻页。
5. 半空页：正文页填充率低于 50%（封面 / 目录 / 尾页豁免为原有规则，实际仍建议目视检查）。
6. 行首标点与单字成行。
7. 禁用来源措辞：正文、脚注、署名或元数据命中 `录音 / 转写 / 音频 / 录制 / ASR / 实测时长` 即失败。
8. 可选 `--qr`：渲染页面并回读二维码（需 `zxing-cpp`）。

> 自动体检不能替代目视复核。交付前仍至少查看：封面、一页密集表格、一页插图/二维码、末页。

## 依赖与环境

- Python 3.10+
- 必需：`reportlab>=4.0`、`PyMuPDF>=1.24`、`Pillow>=10`
- 可选：`faster-whisper`（ASR 复核）、`qrcode`（生成二维码卡片）、`zxing-cpp`（回读校验）、`opencv-python`（图像处理）
- 本项目在 Windows + Python 3.12 + ReportLab 4.4.x + PyMuPDF 1.27.x 上验证。

### 中文字体

- Windows：优先使用 `C:\Windows\Fonts\msyh.ttc` / `msyhbd.ttc`，`.ttc` 以 `subfontIndex=0` 注册。
- Linux：库会自动尝试 Noto Sans CJK；如发行版路径不同，请修改 `register_fonts()` 中的候选路径。
- 若系统没有中文字体，库会退回 Helvetica 并打印提示；此时中文无法正常显示，应先安装字体。

## 隐私与发布注意

- 本仓库不包含任何真实会议的音频、转写稿、参会人信息或现场照片；`sample_minutes.pdf` 完全由合成示例生成。
- 作为使用者的你，在处理真实会议素材时应在本地完成脱敏与权限管理，不要把敏感内容提交到 Issue 或示例文件。
- 欢迎提交合成的边界案例、排版修复与新组件；请勿在 PR 中附带真实姓名、公司内部数字或素材原文。

## 更新日志

### v2.1

- 新增「成品只写实际钟点」硬规则，移除交付文本中的录制来源、相对计时与内部核对时长。
- `check_pdf.py` 新增禁用来源措辞扫描，覆盖页面文字与 PDF 元数据；命中即失败。
- 更新示例与规则说明，加入引语实际钟点署名示例。

### v2.0

- 版式令牌化：表格、框、卡片与段落间距统一配置。
- 新增自动体检：贴线、越界、压线、孤行标题、半空页、标点与单字行。
- 引入内容纪律：真实时间基准、ASR 二次校验、引语纪律、不留待办占位。
- 提供可运行 PDF 版式库与自动目录/书签。

## 参与贡献

Issue 与 Pull Request 都欢迎。提交前建议：

1. 运行 `python scripts/minutes_pdf.py` 与 `python scripts/check_pdf.py scripts/sample_minutes.pdf --strict`。
2. 若改动版式，至少渲染并目视检查封面、密集表格页、图片页与末页。
3. 更新 `README.md` / `SKILL.md` 中受影响的说明，并只使用合成示例。

## License

[MIT](LICENSE) © 2026 Misszyw
