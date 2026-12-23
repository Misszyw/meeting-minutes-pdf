# -*- coding: utf-8 -*-
"""会议纪要 PDF 交付体检 —— 交付前必跑

为什么需要它
------------
"文字贴边框"是肉眼抽查最容易漏、用户一眼就看出来的问题。
本脚本把 PDF 里每条文字的行框和每条框线/网格线做几何比对，
按净距判定，不需要人盯。

检查项
------
1. [致命] 文字贴线：文字与框线净距 < 4.5pt
2. [致命] 文字越界：超出左右版心
3. [致命] 文字压线：横线穿过文字行框
4. [严重] 孤行标题：页面最后一块文字是标题（≥11.5pt），正文翻到下一页
5. [严重] 半空页：正文页填充率 < 50%（封面/目录/尾页豁免）
6. [中等] 行首标点：行首为 ，。、；：！？）》」』
7. [中等] 单字成行：整行只有 1 个汉字（列宽不足）
8. [可选] 二维码回读（需要 zxing-cpp）
9. [致命] 禁用来源措辞：成品不得出现「录音 / 转写 / 音频 / 录制 / ASR / 实测时长」
   （v2.1：正文、脚注、引语署名和元数据只写实际钟点，不暴露录制来源或相对时点）

用法
----
    python check_pdf.py 纪要.pdf                # 常规
    python check_pdf.py 纪要.pdf --strict       # 警告也算失败
    python check_pdf.py 纪要.pdf --qr           # 顺带回读二维码
"""
from __future__ import annotations

import argparse
import sys

try:
    import fitz  # pymupdf
except ImportError:
    sys.exit("需要 pymupdf：pip install pymupdf")

CLEAR_HARD = 4.5          # pt
CLEAR_SOFT = 6.0          # pt
CJK_PUNCT = "，。、；：！？）》」』】·"
LEGIT_SINGLE = set("高中低是否无有弱强—-/✓")   # 表格里本来就是单字的值
MIN_FILL = 0.50

# v2.1 硬规则：会议纪要成品只写会议当天的实际钟点，不出现录制来源。
# 内部核对可以使用素材，但交付文本里这些词出现一次也算失败。
BANNED_SOURCE_TERMS = ("录音", "转写", "音频", "录制", "ASR", "实测时长")


# ---------------------------------------------------------------- 基础工具
def _lines_of(page):
    """[(bbox, text, font_size)]，按阅读顺序"""
    out = []
    for b in page.get_text("dict").get("blocks", []):
        if b.get("type") != 0:
            continue
        for ln in b.get("lines", []):
            txt = "".join(sp.get("text", "") for sp in ln.get("spans", []))
            if not txt.strip():
                continue
            size = max((sp.get("size", 0) for sp in ln.get("spans", [])), default=0)
            out.append((fitz.Rect(ln["bbox"]), txt.strip(), size))
    return out


HANG = set("，。、；：！？）》」』】·％%")   # 中文悬挂标点：允许溢出一格，不算贴边/越界


def _ink_rect(bbox, size, text=""):
    """行框含行距 → 收缩成近似墨迹框；行尾悬挂标点不计入右边界。"""
    r = fitz.Rect(bbox)
    over = max(0.0, (r.height - size * 0.95) / 2.0)   # 中文字形墨迹约占 0.95em
    x1 = r.x1 - 0.3
    if text and text[-1] in HANG:
        x1 -= size * 0.92                              # 扣掉悬挂标点的宽度
    return fitz.Rect(r.x0 + 0.3, r.y0 + over, max(r.x0 + 0.4, x1), r.y1 - over)


def _rules(page):
    """返回 (vlines, hlines, filled)：线用 (定值, 起, 止) 表示"""
    v, h, filled = [], [], []
    for dr in page.get_drawings():
        for it in dr.get("items", []):
            if it[0] == "l":
                p1, p2 = it[1], it[2]
                if abs(p1.x - p2.x) < 0.6:
                    v.append((p1.x, min(p1.y, p2.y), max(p1.y, p2.y)))
                elif abs(p1.y - p2.y) < 0.6:
                    h.append((p1.y, min(p1.x, p2.x), max(p1.x, p2.x)))
            elif it[0] == "re":
                r = fitz.Rect(it[1])
                v += [(r.x0, r.y0, r.y1), (r.x1, r.y0, r.y1)]
                h += [(r.y0, r.x0, r.x1), (r.y1, r.x0, r.x1)]
                if dr.get("fill") is not None:
                    filled.append(r)
    return v, h, filled


# ---------------------------------------------------------------- 各项检查
def check_page(page):
    """返回 (fatal, warn) 两个列表"""
    fatal, warn = [], []
    v, h, filled = _rules(page)
    lines = _lines_of(page)

    for bbox, txt, size in lines:
        if size <= 0:
            continue
        ink = _ink_rect(bbox, size, txt)

        # 文字整体在填充色块里（品牌条/表头/斑马纹）→ 色块边界不算边框
        if any(fr.contains(ink) for fr in filled):
            continue

        # 压线：横线穿过文字行框
        for y, x0, x1 in h:
            if x0 <= ink.x0 and x1 >= ink.x1 and ink.y0 + 1.5 < y < ink.y1 - 1.5:
                fatal.append(f"文字压线 y={y:.0f}：「{txt[:32]}」")
                break

        # 贴线：取四邻最近距离
        dist = []
        for x, y0, y1 in v:
            if y0 - 1 <= ink.y1 and y1 + 1 >= ink.y0:
                if x <= ink.x0:
                    dist.append(ink.x0 - x)
                elif x >= ink.x1:
                    dist.append(x - ink.x1)
        for y, x0, x1 in h:
            if x0 - 1 <= ink.x1 and x1 + 1 >= ink.x0:
                if y <= ink.y0:
                    dist.append(ink.y0 - y)
                elif y >= ink.y1:
                    dist.append(y - ink.y1)
        dist = [d for d in dist if -0.9 <= d < 40]
        if dist:
            m = min(dist)
            if m < CLEAR_HARD:
                fatal.append(f"文字贴线 {m:.1f}pt：「{txt[:32]}」")
            elif m < CLEAR_SOFT:
                warn.append(f"贴线偏紧 {m:.1f}pt：「{txt[:32]}」")

    return fatal, warn


def page_fill(page, top=1.55 * 28.3465, bottom=1.7 * 28.3465):
    """版心内内容的填充率（排除页眉页脚等页面装饰）"""
    usable_top = top
    usable_bottom = page.rect.height - bottom
    body = [(b, t, sz) for b, t, sz in _lines_of(page)
            if b.y0 >= usable_top - 6 and b.y1 <= usable_bottom + 6]
    if not body or usable_bottom <= usable_top:
        return 0.0
    bottom_y = max(b.y1 for b, _, _ in body)
    return max(0.0, min(1.0, (bottom_y - usable_top) / (usable_bottom - usable_top)))


def check_pdf(path: str, margin_cm: float = 2.2, strict: bool = False,
              check_qr: bool = False) -> int:
    doc = fitz.open(path)
    pw = doc[0].rect.width
    mm = 28.3465
    left, right = margin_cm * mm, pw - margin_cm * mm

    fatal, warn, filled_pages, qr_hits, wording_hits = [], [], [], [], []
    print(f"文件：{path}\n页数：{doc.page_count}")

    for i, page in enumerate(doc, 1):
        page_text = page.get_text("text")
        page_text_fold = page_text.casefold()
        for term in BANNED_SOURCE_TERMS:
            if term.casefold() in page_text_fold:
                wording_hits.append(f"p{i} 禁用来源措辞「{term}」")

        lines = _lines_of(page)
        nchar = sum(len(t) for _, t, _ in lines)

        f, w = check_page(page)
        fatal += [f"p{i} {x}" for x in f]
        warn += [f"p{i} {x}" for x in w]

        # 越界（悬挂标点已从墨迹框扣除；>4pt 才算真越界）
        for bbox, txt, size in lines:
            inkb = _ink_rect(bbox, size, txt)
            worst = max(inkb.x1 - right, left - inkb.x0)
            if worst > 4.0:
                fatal.append(f"p{i} 文字越界 {worst:.1f}pt "
                             f"x=[{inkb.x0:.0f},{inkb.x1:.0f}]：「{txt[:30]}」")
            elif worst > 2.0:
                warn.append(f"p{i} 轻微越界 {worst:.1f}pt：「{txt[:30]}」")

        # 孤行标题
        if lines:
            bbox, txt, size = lines[-1]
            if size >= 11.5 and len(txt) < 40:
                warn.append(f"p{i} 孤行标题：「{txt[:28]}」（{size:.1f}pt 落在页底）")

        # 行首标点 / 单字成行
        for bbox, txt, _ in lines:
            if txt[0] in CJK_PUNCT:
                warn.append(f"p{i} 行首标点：「{txt[:24]}」")
            elif len(txt) == 1 and "\u4e00" <= txt <= "\u9fff" and txt not in LEGIT_SINGLE:
                warn.append(f"p{i} 单字成行：「{txt}」（疑列宽不足）")

        # 半空页（封面 / 目录 / 尾页豁免）
        is_cover = i == 1
        is_toc = any(t.strip().startswith("目录") for _, t, _ in lines)
        is_last = i == doc.page_count
        ratio = page_fill(page)
        filled_pages.append((i, ratio))
        if not (is_cover or is_toc or is_last) and min(ratio, 1.0) < MIN_FILL:
            warn.append(f"p{i} 半空页：填充率 {ratio * 100:.0f}%（{nchar} 字符）")

    for k, v in (doc.metadata or {}).items():
        if isinstance(v, str):
            vf = v.casefold()
            for term in BANNED_SOURCE_TERMS:
                if term.casefold() in vf:
                    wording_hits.append(f"元数据 {k} 禁用来源措辞「{term}」")

    if check_qr:
        try:
            import numpy as np
            import zxingcpp
            for i, page in enumerate(doc, 1):
                if not page.get_images():
                    continue
                pix = page.get_pixmap(dpi=160)
                arr = np.frombuffer(pix.samples, np.uint8).reshape(
                    pix.height, pix.width, pix.n)[:, :, :3]
                n = len(zxingcpp.read_barcodes(arr))
                if n:
                    qr_hits.append(f"p{i} 二维码 {n} 个可扫 ✓")
        except ImportError:
            print("（跳过二维码回读：pip install zxing-cpp）")

    def dump(title, items, cap=40):
        if not items:
            return
        print(f"\n{title}（{len(items)}）")
        for x in items[:cap]:
            print("  ·", x)
        if len(items) > cap:
            print(f"  … 共 {len(items)} 条")

    dump("❌ 致命（版面）", fatal)
    dump("❌ 致命（禁用来源措辞，v2.1）", wording_hits)
    dump("⚠ 待改", warn)
    for q in qr_hits:
        print("\n✓", q)
    if not fatal and not wording_hits and not warn:
        print("\n✅ 通过：无贴线 / 无越界 / 无压线 / 无孤行 / 无标点行首 / 无禁用来源措辞")
    print("\n每页填充率：" + "  ".join(f"p{i}:{r * 100:.0f}%" for i, r in filled_pages))
    return 1 if (fatal or wording_hits or (strict and warn)) else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("--margin", type=float, default=2.2, help="左右页边距(cm)")
    ap.add_argument("--strict", action="store_true", help="警告也算失败")
    ap.add_argument("--qr", action="store_true", help="回读页面二维码")
    a = ap.parse_args()
    sys.exit(check_pdf(a.pdf, a.margin, a.strict, a.qr))


if __name__ == "__main__":
    main()
