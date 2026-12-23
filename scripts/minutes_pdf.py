# -*- coding: utf-8 -*-
"""会议纪要 PDF 版式库（v2）

设计目标
--------
1. **不用手调间距**：所有内外边距来自 `TOKENS`，表格/框/卡片一律走包装函数，
   默认净距 ≥ 6pt（见 references/layout-tokens.md）。
2. **不踩 reportlab 坑**：避头尾补丁、KeepTogether 不嵌套、章节锚点进目录、
   BaseDocTemplate + PageTemplate、multiBuild 两遍排版，全部内置。
3. **可直接当骨架复制**：把 `demo()` 换成你的内容即可。

用法
----
    python minutes_pdf.py            # 生成示例 sample_minutes.pdf
    from minutes_pdf import *        # 或 import 后自己拼 story

story 拼装方式（顺序即阅读顺序）：:

    s = []
    s.append(cover_block("标题", "副标题", "2026年11月13日", "深圳"))
    s += info_block([("会议名称", "…"), ("主办方", "…")])
    s += agenda_block([("13:31–13:32", "开场", "郑总"), …])
    s.append(PageBreak())
    s.append(toc_placeholder())          # 目录（两遍排版自动填页码）
    s.append(PageBreak())
    s += section("一", "会议概览", "主办方：…")
    s.append(h2("核心结论")); s += bullets([...])
    s += tbl_block(rows, widths, center_cols=(1,))
    s.append(callout("关键时间节点", "…<br/>…"))
"""

from __future__ import annotations

import os
import glob

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (BaseDocTemplate, Flowable, Frame, Image, KeepTogether,
                                NextPageTemplate, PageBreak, PageTemplate, Paragraph,
                                Spacer, Table, TableStyle)
from reportlab.platypus.tableofcontents import TableOfContents

# ============================================================================
# 0. 版面令牌 —— 只改这里，不要在各处硬编码数字
# ============================================================================
TOKENS = {
    # 页面
    "page": A4,
    "margin_lr": 2.2 * cm,          # 版心宽 = 21cm - 4.4cm = 16.6cm
    "margin_top": 1.55 * cm,        # 上方要给品牌条留位
    "margin_bottom": 1.7 * cm,
    # 净距（文字 ↔ 边框），单位 pt；≥6 是硬线
    "cell_pad_h": 7.5,
    "cell_pad_v": 5.5,
    "head_pad_v": 6.0,
    "info_pad_h": 9.0,
    "info_pad_v": 6.0,
    "agenda_pad_h": 7.5,
    "agenda_pad_v": 5.5,
    "section_pad_h": 14.0,
    "section_pad_v": 8.0,
    "callout_pad_h": 12.0,
    "callout_pad_v": 10.0,
    "card_pad": 10.0,
    "banner_pad_h": 16.0,
    "banner_pad_v": 13.0,
    # 块间距
    "gap_table": 8.0,               # 表格上下
    "gap_between_tables": 14.0,
    "gap_caption": 6.0,
    "gap_section": 14.0,
}

PRIMARY = "#0071C5"
SECONDARY = "#00AEEF"
DARK = "#1A1A2E"
GRAY = "#3F3F4A"
MUTED = "#5B6270"
LIGHT_GRAY = "#F2F5F9"
ZEBRA = "#EEF2F6"
BORDER = "#B9C2CC"
CALLOUT_BG = "#E8F2FB"
QUOTE_BG = "#FFFDF5"
WHITE = "#FFFFFF"

W = 16.6 * cm                      # 版心宽

# ============================================================================
# 1. 字体
# ============================================================================
def register_fonts() -> tuple[str, str]:
    """返回 (正文, 粗体)；找不到中文字体时退回 Helvetica 并提示。"""
    win = r"C:\Windows\Fonts"
    cands = [
        (os.path.join(win, "msyh.ttc"), os.path.join(win, "msyhbd.ttc"), 0),
        ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
         "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", 0),
        ("/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf", "", None),
    ]
    for reg, bold, sub in cands:
        try:
            if not os.path.exists(reg):
                continue
            if sub is None:
                pdfmetrics.registerFont(TTFont("CJK", reg))
            else:
                pdfmetrics.registerFont(TTFont("CJK", reg, subfontIndex=sub))
            if bold and os.path.exists(bold):
                pdfmetrics.registerFont(TTFont("CJK-Bold", bold, subfontIndex=sub or 0))
            else:
                pdfmetrics.registerFont(TTFont("CJK-Bold", reg, subfontIndex=sub or 0))
            return "CJK", "CJK-Bold"
        except Exception:
            continue
    print("!! 未找到中文字体，回退 Helvetica（中文会变豆腐块）")
    return "Helvetica", "Helvetica"


BASE_FONT, FONT_BOLD = register_fonts()


# ============================================================================
# 2. 中文避头尾补丁（必须在建样式前执行）
# ============================================================================
def patch_kinsoku() -> None:
    from reportlab.lib import textsplit as _ts
    import reportlab.platypus.paragraph as _para

    extra = "\uff0c\uff1b\uff1a\uff01\uff1f\u00b7\u300b\u3009"
    for mod in (_ts, _para):
        old = getattr(mod, "ALL_CANNOT_START", "")
        if isinstance(old, str):
            mod.ALL_CANNOT_START = old + "".join(c for c in extra if c not in old)


patch_kinsoku()


# ============================================================================
# 3. 样式（字号/行距统一在此）
# ============================================================================
S = {
    "sec": ParagraphStyle("SecH", fontName=FONT_BOLD, fontSize=15, leading=22, textColor=DARK),
    "h2": ParagraphStyle("SubH", fontName=FONT_BOLD, fontSize=12.5, leading=19,
                         textColor=PRIMARY, spaceBefore=12, spaceAfter=6),
    "h3": ParagraphStyle("H3", fontName=FONT_BOLD, fontSize=10.8, leading=17,
                         textColor=DARK, spaceBefore=9, spaceAfter=4),
    "body": ParagraphStyle("body", fontName=BASE_FONT, fontSize=10, leading=17, textColor=GRAY,
                           firstLineIndent=20, alignment=TA_LEFT, spaceAfter=5, wordWrap="CJK"),
    "body_ni": ParagraphStyle("body_ni", fontName=BASE_FONT, fontSize=10, leading=17,
                              textColor=GRAY, alignment=TA_LEFT, spaceAfter=5, wordWrap="CJK"),
    "bullet": ParagraphStyle("bullet", fontName=BASE_FONT, fontSize=10, leading=17, textColor=GRAY,
                             leftIndent=16, bulletIndent=4, alignment=TA_LEFT, spaceAfter=3,
                             wordWrap="CJK"),
    "cell": ParagraphStyle("cell", fontName=BASE_FONT, fontSize=9, leading=13.5, textColor=GRAY,
                           wordWrap="CJK"),
    "cell_c": ParagraphStyle("cell_c", fontName=BASE_FONT, fontSize=9, leading=13.5,
                             textColor=GRAY, alignment=TA_CENTER, wordWrap="CJK"),
    "cell_b": ParagraphStyle("cell_b", fontName=FONT_BOLD, fontSize=9, leading=13.5,
                             textColor=DARK, wordWrap="CJK"),
    "th": ParagraphStyle("th", fontName=FONT_BOLD, fontSize=9.5, leading=13,
                         textColor=colors.HexColor(WHITE), alignment=TA_CENTER, wordWrap="CJK"),
    "note": ParagraphStyle("note", fontName=BASE_FONT, fontSize=8.5, leading=13, textColor=MUTED,
                           spaceBefore=TOKENS["gap_caption"], wordWrap="CJK"),
    "cap": ParagraphStyle("cap", fontName=BASE_FONT, fontSize=8, leading=11.5, textColor=GRAY,
                          spaceBefore=6, wordWrap="CJK"),
    "cap2": ParagraphStyle("cap2", fontName=BASE_FONT, fontSize=7.5, leading=10.5,
                           textColor=MUTED, wordWrap="CJK"),
    "toc0": ParagraphStyle("toc0", fontName=FONT_BOLD, fontSize=9.6, leading=13.4, textColor=DARK,
                           wordWrap="CJK", spaceBefore=2),
    "toc1": ParagraphStyle("toc1", fontName=BASE_FONT, fontSize=8.4, leading=10.6, textColor=GRAY,
                           wordWrap="CJK", leftIndent=12),
}


# ============================================================================
# 4. 基础元件
# ============================================================================
def P(text: str, style: str = "body") -> Paragraph:
    return Paragraph(text, S[style])


def h2(text: str) -> Paragraph:
    return Paragraph(text, S["h2"])


def h3(text: str) -> Paragraph:
    return Paragraph(text, S["h3"])


def h3p(title: str, text: str) -> KeepTogether:
    """小标题 + 首段不拆页（安全用法：只绑一小段）"""
    return KeepTogether([Paragraph(title, S["h3"]), Paragraph(text, S["body"])])


BULLET_CHARS = "①②③④⑤⑥⑦⑧⑨⑩"


def bullets(items, numbered: bool = False) -> list:
    out = []
    for i, t in enumerate(items):
        mark = BULLET_CHARS[i] if numbered and i < len(BULLET_CHARS) else "•"
        out.append(Paragraph(t, S["bullet"], bulletText=mark))
    return out


def min_col_width(text: str, font_size: float = 9, pad: float = None) -> float:
    """估算某列不出现"单字换行"的最小宽度（pt）。"""
    pad = TOKENS["cell_pad_h"] if pad is None else pad
    w = sum(font_size if ord(c) > 0x2E80 else font_size * 0.55 for c in str(text))
    return w + 2 * pad + 2


def tbl_block(rows, widths, header: bool = True, center_cols=(), bold_col: bool = False,
              gap_above: float = None, gap_below: float = None) -> list:
    """数据表：自动加"上 8pt / 下 8pt"，返回 flowable 列表（用 s += 拼）。

    永远不要对整表套 KeepTogether —— 大表会整块跳页留下半页空白。
    """
    ga = TOKENS["gap_table"] if gap_above is None else gap_above
    gb = TOKENS["gap_table"] if gap_below is None else gap_below
    data = []
    for i, r in enumerate(rows):
        line = []
        for j, c in enumerate(r):
            if isinstance(c, Flowable):
                line.append(c)
            elif header and i == 0:
                line.append(Paragraph(str(c), S["th"]))
            else:
                st = S["cell_c"] if j in center_cols else (S["cell_b"] if (bold_col and j == 0) else S["cell"])
                line.append(Paragraph(str(c), st))
        data.append(line)

    style = [
        ("FONTNAME", (0, 0), (-1, -1), BASE_FONT),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor(BORDER)),
        ("LEFTPADDING", (0, 0), (-1, -1), TOKENS["cell_pad_h"]),
        ("RIGHTPADDING", (0, 0), (-1, -1), TOKENS["cell_pad_h"]),
        ("TOPPADDING", (0, 0), (-1, -1), TOKENS["cell_pad_v"]),
        ("BOTTOMPADDING", (0, 0), (-1, -1), TOKENS["cell_pad_v"]),
    ]
    if header:
        style += [
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(PRIMARY)),
            ("TOPPADDING", (0, 0), (-1, 0), TOKENS["head_pad_v"]),
            ("BOTTOMPADDING", (0, 0), (-1, 0), TOKENS["head_pad_v"]),
        ]
        for i in range(2, len(data), 2):
            style.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor(ZEBRA)))
    for c in center_cols:
        style.append(("ALIGN", (c, 1), (c, -1), "CENTER"))

    t = Table(data, colWidths=widths, repeatRows=1 if header else 0)
    t.setStyle(TableStyle(style))
    return [Spacer(1, ga), t, Spacer(1, gb)]


def info_block(rows) -> list:
    """会议信息表：左侧灰底标签列。"""
    data = [[Paragraph(f"<b>{k}</b>", ParagraphStyle("ik", fontName=FONT_BOLD, fontSize=9.5,
                                                    textColor=DARK, leading=14, wordWrap="CJK")),
             Paragraph(str(v), ParagraphStyle("iv", fontName=BASE_FONT, fontSize=9.5,
                                              textColor=GRAY, leading=14, wordWrap="CJK"))]
            for k, v in rows]
    t = Table(data, colWidths=[2.9 * cm, W - 2.9 * cm])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor(LIGHT_GRAY)),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor(BORDER)),
        ("LEFTPADDING", (0, 0), (-1, -1), TOKENS["info_pad_h"]),
        ("RIGHTPADDING", (0, 0), (-1, -1), TOKENS["info_pad_h"]),
        ("TOPPADDING", (0, 0), (-1, -1), TOKENS["info_pad_v"]),
        ("BOTTOMPADDING", (0, 0), (-1, -1), TOKENS["info_pad_v"]),
    ]))
    return [t]


def agenda_block(rows) -> list:
    """议程表：时间/内容/演讲人。"""
    th = S["th"]
    data = [[Paragraph("时间", th), Paragraph("议程内容", th), Paragraph("演讲人 / 负责方", th)]]
    for t_, a_, s_ in rows:
        data.append([
            Paragraph(t_, ParagraphStyle("at", fontName=FONT_BOLD, fontSize=8.6, textColor=DARK,
                                         alignment=TA_CENTER, leading=12.5, wordWrap="CJK")),
            Paragraph(a_, ParagraphStyle("aa", fontName=BASE_FONT, fontSize=9, textColor=GRAY,
                                         leading=13, wordWrap="CJK")),
            Paragraph(s_, ParagraphStyle("as", fontName=BASE_FONT, fontSize=8.6, textColor=GRAY,
                                         alignment=TA_CENTER, leading=12, wordWrap="CJK")),
        ])
    tbl = Table(data, colWidths=[2.7 * cm, 9.1 * cm, W - 2.7 * cm - 9.1 * cm], repeatRows=1)
    st = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(PRIMARY)),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor(BORDER)),
        ("LEFTPADDING", (0, 0), (-1, -1), TOKENS["agenda_pad_h"]),
        ("RIGHTPADDING", (0, 0), (-1, -1), TOKENS["agenda_pad_h"]),
        ("TOPPADDING", (0, 0), (-1, -1), TOKENS["agenda_pad_v"]),
        ("BOTTOMPADDING", (0, 0), (-1, -1), TOKENS["agenda_pad_v"]),
    ]
    for i in range(2, len(data), 2):
        st.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor(ZEBRA)))
    tbl.setStyle(TableStyle(st))
    return [tbl]


def callout(title: str, text: str, bg: str = CALLOUT_BG, bar: str = SECONDARY) -> Table:
    """提示框：左竖条 + 底色，内边距 12/10pt。"""
    t = Table([[Paragraph(f"<b>{title}</b><br/>{text}",
                          ParagraphStyle("co", fontName=BASE_FONT, fontSize=9.5, leading=16,
                                         textColor=DARK, wordWrap="CJK"))]], colWidths=[W])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(bg)),
        ("LEFTPADDING", (0, 0), (-1, -1), TOKENS["callout_pad_h"]),
        ("RIGHTPADDING", (0, 0), (-1, -1), TOKENS["callout_pad_h"]),
        ("TOPPADDING", (0, 0), (-1, -1), TOKENS["callout_pad_v"]),
        ("BOTTOMPADDING", (0, 0), (-1, -1), TOKENS["callout_pad_v"]),
        ("LINEBEFORE", (0, 0), (0, -1), 3, colors.HexColor(bar)),
        ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor(BORDER)),
    ]))
    return t


def quote(speaker: str, text: str) -> Table:
    """引语框。⚠ 引号内必须是原话（可去口语重复，不可加句）。"""
    t = Table([[Paragraph(
        f'<font color="{PRIMARY}"><b>「{text}」</b></font>'
        f'<br/><font size="8.5" color="{MUTED}">—— {speaker}</font>',
        ParagraphStyle("q", fontName=BASE_FONT, fontSize=10, leading=17, textColor=DARK,
                       wordWrap="CJK"))]], colWidths=[W])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(QUOTE_BG)),
        ("LEFTPADDING", (0, 0), (-1, -1), TOKENS["callout_pad_h"]),
        ("RIGHTPADDING", (0, 0), (-1, -1), TOKENS["callout_pad_h"]),
        ("TOPPADDING", (0, 0), (-1, -1), TOKENS["callout_pad_v"]),
        ("BOTTOMPADDING", (0, 0), (-1, -1), TOKENS["callout_pad_v"]),
        ("LINEBEFORE", (0, 0), (0, -1), 3, "#E0A800"),
        ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor(BORDER)),
    ]))
    return t


def qr_card(img_path: str, num: str, label: str, url: str, img_w=5.6 * cm,
            card_w=7.95 * cm) -> Table:
    """二维码/图片卡片：白底细边框，图 + 编号名称 + 链接。"""
    iw, ih = ImageReader(img_path).getSize()
    inner = Table([
        [Image(img_path, width=img_w, height=img_w * ih / iw)],
        [Paragraph(f"<b>{num}　{label}</b>",
                   ParagraphStyle("qt", fontName=FONT_BOLD, fontSize=9.4, leading=14,
                                  textColor=DARK, alignment=TA_CENTER, wordWrap="CJK"))],
        [Paragraph(f'<font color="{PRIMARY}">{url}</font>',
                   ParagraphStyle("qu", fontName=BASE_FONT, fontSize=6.9, leading=9.6,
                                  textColor=MUTED, alignment=TA_CENTER, wordWrap="CJK"))],
    ], colWidths=[card_w - 2 * TOKENS["card_pad"] - 2])
    inner.setStyle(TableStyle([
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ("LEFTPADDING", (0, 0), (-1, -1), 1),
        ("RIGHTPADDING", (0, 0), (-1, -1), 1),
    ]))
    card = Table([[inner]], colWidths=[card_w])
    card.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.7, colors.HexColor(BORDER)),
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(WHITE)),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), TOKENS["card_pad"]),
        ("BOTTOMPADDING", (0, 0), (-1, -1), TOKENS["card_pad"]),
        ("LEFTPADDING", (0, 0), (-1, -1), TOKENS["card_pad"]),
        ("RIGHTPADDING", (0, 0), (-1, -1), TOKENS["card_pad"]),
    ]))
    return card


def cover_banner(title: str, sub: str, date: str, place: str) -> Table:
    t = Table([[
        Paragraph(f'<font color="white"><b>{title}</b></font>',
                  ParagraphStyle("cv", fontName=FONT_BOLD, fontSize=21, leading=27)),
        Paragraph(f'<font color="#D6E5F2">会议纪要 · MEETING MINUTES</font>'
                  f'<br/><font color="#D6E5F2" size="8.5">{date}</font>'
                  f'<br/><font color="#D6E5F2" size="8.5">{place}</font>',
                  ParagraphStyle("cv2", fontName=BASE_FONT, fontSize=9, leading=14,
                                 alignment=TA_RIGHT, wordWrap="CJK")),
    ]], colWidths=[9.8 * cm, W - 9.8 * cm])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(PRIMARY)),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), TOKENS["banner_pad_h"]),
        ("RIGHTPADDING", (0, 0), (-1, -1), TOKENS["banner_pad_h"] - 2),
        ("TOPPADDING", (0, 0), (-1, -1), TOKENS["banner_pad_v"]),
        ("BOTTOMPADDING", (0, 0), (-1, -1), TOKENS["banner_pad_v"]),
    ]))
    return t


def subtitle_bar(text: str) -> Table:
    t = Table([[Paragraph(text, ParagraphStyle("sb", fontName=BASE_FONT, fontSize=9.6,
                                               leading=15, textColor=DARK, wordWrap="CJK"))]],
              colWidths=[W])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(LIGHT_GRAY)),
        ("LEFTPADDING", (0, 0), (-1, -1), TOKENS["section_pad_h"]),
        ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ("LINEBEFORE", (0, 0), (0, 0), 3, colors.HexColor(SECONDARY)),
    ]))
    return t


# ============================================================================
# 5. 章节（锚点 + 标题条 + 导语，可进目录/书签）
# ============================================================================
class Anchor(Flowable):
    """零尺寸锚点：解决"标题包在 Table 里 afterFlowable 收不到"的问题。"""

    def __init__(self, text: str, level: int = 0, in_toc: bool = True):
        Flowable.__init__(self)
        self.text, self.level, self.in_toc = text, level, in_toc
        self.width = self.height = 0

    def wrap(self, aw, ah):
        return (0, 0)

    def draw(self):
        pass


def section_header(num: str, title: str) -> Table:
    t = Table([[Paragraph(f'<font color="{PRIMARY}"><b>{num}</b></font>'
                          f'<font color="{DARK}"><b>　{title}</b></font>', S["sec"])]],
              colWidths=[W])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(LIGHT_GRAY)),
        ("LEFTPADDING", (0, 0), (-1, -1), TOKENS["section_pad_h"]),
        ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ("TOPPADDING", (0, 0), (-1, -1), TOKENS["section_pad_v"]),
        ("BOTTOMPADDING", (0, 0), (-1, -1), TOKENS["section_pad_v"]),
        ("LINEBEFORE", (0, 0), (0, 0), 3, colors.HexColor(PRIMARY)),
    ]))
    return t


def section_parts(num: str, title: str, intro: str = None, toc: bool = True) -> list:
    parts = [Anchor(f"{num}　{title}", 0, in_toc=toc), section_header(num, title)]
    if intro:
        parts.append(Paragraph(intro, ParagraphStyle(
            "sp", fontName=BASE_FONT, fontSize=9.5, leading=15, textColor=MUTED,
            leftIndent=12, spaceBefore=6, spaceAfter=2, wordWrap="CJK")))
    parts.append(Spacer(1, 4))
    return parts


def section(num: str, title: str, intro: str = None, toc: bool = True) -> list:
    """返回列表；要绑定后续内容请用 section_parts() + KeepTogether(...)，不要嵌套。"""
    return section_parts(num, title, intro, toc)


def toc_block() -> list:
    toc = TableOfContents()
    toc.levelStyles = [S["toc0"], S["toc1"]]
    return [toc]


# ============================================================================
# 6. 页面装饰
# ============================================================================
def make_on_page(header_left: str, header_right: str):
    def on_page(canvas, doc_obj):
        canvas.saveState()
        if doc_obj.page > 1:
            canvas.setFillColor(colors.HexColor(PRIMARY))
            canvas.rect(0, A4[1] - 0.5 * cm, A4[0], 0.5 * cm, fill=1, stroke=0)
            canvas.setFillColor(colors.HexColor(WHITE))
            canvas.setFont(BASE_FONT, 8.2)
            canvas.drawString(2.2 * cm, A4[1] - 0.35 * cm, header_left)
            canvas.drawRightString(A4[0] - 2.2 * cm, A4[1] - 0.35 * cm, header_right)
            canvas.setStrokeColor(colors.HexColor(BORDER))
            canvas.setLineWidth(0.5)
            canvas.line(2.2 * cm, 1.45 * cm, A4[0] - 2.2 * cm, 1.45 * cm)
        canvas.setFillColor(colors.HexColor(MUTED))
        canvas.setFont(BASE_FONT, 8)
        canvas.drawCentredString(A4[0] / 2, 0.95 * cm, f"— 第 {doc_obj.page} 页 —")
        canvas.restoreState()

    return on_page


# ============================================================================
# 7. 文档类（目录 + 书签）
# ============================================================================
class MinutesPDF(BaseDocTemplate):
    def __init__(self, filename, meta: dict, **kw):
        BaseDocTemplate.__init__(
            self, filename, pagesize=A4,
            topMargin=TOKENS["margin_top"], bottomMargin=TOKENS["margin_bottom"],
            leftMargin=TOKENS["margin_lr"], rightMargin=TOKENS["margin_lr"],
            title=meta.get("title", "会议纪要"), author=meta.get("author", ""),
            subject=meta.get("subject", ""), keywords=meta.get("keywords", ""),
            creator="minutes_pdf v2 (reportlab)")
        self._meta = meta
        self._n = 0
        self._nsec = 0          # 已出现的 0 级书签数（决定 1 级能否挂上）
        w = A4[0] - 2 * TOKENS["margin_lr"]
        h = A4[1] - TOKENS["margin_top"] - TOKENS["margin_bottom"]
        frame = Frame(TOKENS["margin_lr"], TOKENS["margin_bottom"], w, h, id="main",
                      leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
        self.addPageTemplates([PageTemplate(
            id="main", frames=[frame],
            onPage=make_on_page(meta.get("header_left", ""), meta.get("header_right", "")))])

    def beforeDocument(self):
        # multiBuild 会跑两遍：每遍开头重置计数，否则第二遍的 1 级书签找不到父级
        self._n = 0
        self._nsec = 0

    def afterFlowable(self, flowable):
        if isinstance(flowable, Anchor):
            if flowable.level == 0:
                self._nsec += 1
            self._n += 1
            key = "bk%d" % self._n
            self.canv.bookmarkPage(key)
            self.canv.addOutlineEntry(flowable.text, key, level=flowable.level,
                                      closed=flowable.level > 0)
            if flowable.in_toc:
                self.notify("TOCEntry", (flowable.level, flowable.text, self.page))
        elif isinstance(flowable, Paragraph) and flowable.style.name in ("SubH", "H3"):
            # 首个标题若还没出现 0 级锚点，就自己当 0 级，避免
            # "can't jump from outline level -1 to level 1" 报错
            level = 1 if self._nsec else 0
            txt = flowable.getPlainText()
            self._n += 1
            key = "h%d" % self._n
            self.canv.bookmarkPage(key)
            self.canv.addOutlineEntry(txt, key, level=level, closed=level > 0)
            if flowable.style.name == "SubH":
                self.notify("TOCEntry", (level, txt, self.page))

    def build_story(self, story, out_note: bool = True):
        self.multiBuild(story)          # 目录需要两遍
        if out_note:
            print("OK ->", self.filename, os.path.getsize(self.filename) // 1024, "KB")


# ============================================================================
# 8. 示例（把这里换成你的内容）
# ============================================================================
def demo(out_path: str = None):
    out_path = out_path or os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                        "sample_minutes.pdf")
    meta = {
        "title": "示例会议纪要",
        "author": "与会者整理",
        "subject": "示例",
        "header_left": "示例会议 · 会议纪要",
        "header_right": "2026-11-13 · 深圳",
    }
    s = []

    # —— 第 1 页：封面 banner + 副标题条 + 信息表 + 议程表 ——
    s.append(cover_banner("示例会议名称", "副标题", "2026年11月13日", "深圳"))
    s.append(Spacer(1, 8))
    s.append(subtitle_bar("<b>一句话主题</b>　—— 三个关键词 · 用分号隔开"))
    s.append(Spacer(1, 8))
    s += info_block([
        ("会议名称", "示例会议（现场材料标注）"),
        ("主办方", "示例主办方"),
        ("会议时间", "2026年11月13日 13:00 签到入场；13:31 正式开始"),
        ("会议地点", "示例地点"),
        ("与会构成", "示例构成"),
    ])
    s.append(Spacer(1, 10))
    s.append(h2("会议议程（会议当天实际钟点）"))
    s += agenda_block([
        ("13:31–13:32", "开场与会议说明", "主持人"),
        ("13:32–13:50", "开幕致辞", "演讲人 A"),
        ("13:56–14:14", "主题演讲", "演讲人 B"),
    ])

    # —— 第 2 页：目录 ——
    s.append(PageBreak())
    s += section("目录", "本纪要结构与检索入口", toc=False)
    s += toc_block()

    # —— 第 3 页起：正文 ——
    s.append(PageBreak())
    s += section("一", "会议概览", "主办方：示例｜2026年11月13日｜深圳")
    s.append(h2("核心结论"))
    s += bullets([
        "结论一：<b>关键判断</b>放在句首，后面跟支撑数据。",
        "结论二：数据必须带出处（章节号或图号）。",
        "结论三：会议没有回答的问题，也要明确写「未回答」。",
    ], numbered=True)
    s.append(Spacer(1, 6))

    s.append(h3p("数据表 = 上 8pt / 下 8pt 自动留白，不用手写 Spacer",
                 "单元格内边距 7.5/5.5pt，长中文换行后也不会贴到框线上。列宽用 min_col_width() 反算，避免「单字换行」。"))
    s += tbl_block([
        ["指标", "数值", "出处"],
        ["示例指标一", "37.5%", "3.6"],
        ["示例指标二", "<b>&lt;20 µs</b>", "4.5"],
        ["示例指标三", "约 12 万美元 / 台年", "3.11"],
    ], [4.4 * cm, 8.2 * cm, 4.0 * cm], center_cols=(1,), bold_col=True)

    s.append(Spacer(1, 6))
    s.append(callout("关键时间节点",
                     "<b>2026 年 11 月底：</b>事项一。<br/><b>2026 年 12 月中旬：</b>事项二。<br/>"
                     "<b>2027 年上半年：</b>事项三。"))

    s.append(Spacer(1, 8))
    s.append(h2("现场表述"))
    s.append(quote("演讲人 A，13:32 开幕致辞",
                   "这里只能放发言人说过的原话，可以做书面化整理，但不能加句子。"))

    # —— 末页：二维码卡片（可选）——
    s.append(PageBreak())
    s += section("附", "开发资源入口")
    cards = []
    for i, (num, label, url, fn) in enumerate([
        ("①", "示例资源一", "https://example.com/a", "qrA.png"),
        ("②", "示例资源二", "https://example.com/b", "qrB.png"),
    ]):
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "qr", fn)
        if os.path.exists(p):
            cards.append(qr_card(p, num, label, url))
    if cards:
        grid = Table([cards], colWidths=[W / len(cards)] * len(cards))
        grid.setStyle(TableStyle([("ALIGN", (0, 0), (-1, -1), "CENTER"),
                                 ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                                 ("TOPPADDING", (0, 0), (-1, -1), 6),
                                 ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
        s.append(Spacer(1, 10))
        s.append(grid)
    else:
        s.append(Spacer(1, 10))
        s.append(P("（放 qr/qrA.png 等文件后此处显示二维码卡片）", "body_ni"))

    doc = MinutesPDF(out_path, meta)
    doc.build_story(s)
    return out_path


if __name__ == "__main__":
    demo()
