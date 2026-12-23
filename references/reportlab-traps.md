# reportlab 陷阱与实测修法

每条都是本项目实际踩过、改过、验证过的；括号内是当时的报错或症状。

## 1. 中文避头尾（行首出现 `，。、；：！？》」`）

reportlab 的 `wordWrap="CJK"` **不做禁则**。必须补：

```python
from reportlab.lib import textsplit as _ts
import reportlab.platypus.paragraph as _para

_EXTRA = "\uff0c\uff1b\uff1a\uff01\uff1f\u00b7\u300b\u3009"
for _m in (_ts, _para):                      # 两处都要打，少一处仍漏
    _old = getattr(_m, "ALL_CANNOT_START", "")
    _m.ALL_CANNOT_START = _old + "".join(c for c in _EXTRA if c not in _old)
```

实测：reportlab 默认 `ALL_CANNOT_START` **已含 `、` 和 `。`**，缺的是全角 `，；：！？`
与 `）》」』`。补完后仍会出现极个别行首标点，原因是**双挂**：

> 前一行行尾已经是可悬挂的标点（如 `）`），紧跟的 `、` 也想悬挂 → 一次挂两个不允许 →
> 只能让 `、` 落到下一行开头。

**双挂不是补丁能修的**，改写法才有效：把 `A（…）、B（…）、C` 改成
`A，含…；B，含…；C`（换成分号分组），断行位置就变了。实测这样改后行首标点消失。

## 2. `keepWithNext=1` 会拖走整张大表

症状：H2 下面接 14 行表格，加了 `keepWithNext=1` 后**整张表被推到下一页**，上一页留半页空白。

修法：
- 只在「标题 + 1～2 段短文字」上用 `KeepTogether([h, p])`
- 标题直接跟大表时：**不加任何约束**，让表格自然拆分（`repeatRows=1` 保证表头重复）
- 需要"标题不被孤立在页底"时用 `check_pdf.py` 事后检测，再决定是否加 `Spacer` 微调

## 3. `KeepTogether` 嵌套会让高度计算失控（症状：页面出现 200 字符的空页）

```python
# ✗ 错：mk_table(keep=True) 内部已经返回 KeepTogether
KeepTogether([h2("4.3 …"), mk_table(rows, widths, keep=True)])
```

嵌套后内层 wrap 高度异常，外层判断"放不下"就整块跳页，前一页塌成空白。

修法（二选一）：
- 外层绑定 → 内层传 `keep=False`，让 Table 可拆
- 或者把 `section()` 拆成 `section_parts()`（返回 list）再 `KeepTogether(section_parts(...) + [x])`，
  **不要** `KeepTogether([section(...), x])`

## 4. 章节标题包在 Table 里 → `afterFlowable` 收不到它（目录/书签全空）

症状：`doc.multiBuild()` 后目录空白；或 `addOutlineEntry` 报
`ValueError: can't jump from outline level -1 to level 1, need intermediates`。

原因：`section_header()` 是个 Table，内部的 Paragraph 不会进入 `afterFlowable`。

修法：加零尺寸锚点流对象：

```python
class Anchor(Flowable):
    def __init__(self, text, level=0, in_toc=True):
        Flowable.__init__(self); self.text=text; self.level=level; self.in_toc=in_toc
        self.width = self.height = 0
    def wrap(self, aw, ah): return (0, 0)
    def draw(self): pass

# doc.afterFlowable 里
if isinstance(f, Anchor):
    key = "bk%d" % next_counter
    self.canv.bookmarkPage(key)
    self.canv.addOutlineEntry(f.text, key, level=f.level, closed=(f.level > 0))
    if f.in_toc:
        self.notify("TOCEntry", (f.level, f.text, self.page))
```

标题的 `Paragraph` 用 `style.name` 判断（`SecH` / `SubH`）也能进 afterFlowable，
但**前提是它没有被包进 Table**。

## 5. `BaseDocTemplate` 没有 `onFirstPage`（`TypeError: build() got an unexpected keyword argument`）

```python
# ✗ doc.build(story, onFirstPage=…, onLaterPages=…)   # 只有 SimpleDocTemplate 支持
# ✓
frame = Frame(left, bottom, width, height, id="main",
              leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
doc.addPageTemplates([PageTemplate(id="main", frames=[frame], onPage=on_page)])
doc.multiBuild(story)      # 有目录时必须 multiBuild（两遍排版）
```

需要"封面页不要页眉"时，在 `on_page` 里判断 `doc.page > 1`。

## 6. `self.seq.nextf()` 不能用于造 key（`TypeError: %d format: a real number is required, not str`）

自己维护计数器：`self._n += 1; key = "bk%d" % self._n`。

## 7. `TA_JUSTIFY` + 中英混排 = 巨大字间距

症状：一行里夹着英文型号（如 `Model-A1` / `Model-B2-Pro`）时，
两端对齐把空格拉成"河"。中文公文习惯用两端对齐，但**含大量 ASCII 的段落必须 `TA_LEFT`**。

修法：BODY / BULLET / 注释类一律 `TA_LEFT`；只有纯中文长段可考虑 JUSTIFY。

## 8. `Platypus` 里塞裸字符串 / 裸 list

`AttributeError: 'list' object has no attribute 'isIndexing'` —— 原因是把 `[P1, P2]` 直接
`s.append(...)` 了。多段内容用 `s.extend(...)`。

## 9. 表格跨页与表头

`Table(..., repeatRows=1)` 才会在新页重复表头。否则第二页开头是没有表头的数据行，
读者不知道哪列是什么。

## 10. 图片：中文路径 + `cv2`/`PIL` 读写

`cv2.imread("C:\\…\\会议纪要\\a.jpg")` 在中文路径下返回 `None`：

```python
img = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
cv2.imencode(".png", out)[1].tofile(path)   # 写同理
```

PIL / reportlab `ImageReader` 无此问题。

## 11. 数字区间被拆行

「（2021–2025）」在窄列里会断成「（2021–20／25）」。除加大列宽外，
可对关键数字段包 `<nobr>…</nobr>`（reportlab 会整体下移而不拆）。

## 12. 页码与页眉的基线

页眉色条用 `rect(0, A4[1]-0.5cm, A4[0], 0.5cm)`，文字基线放在 `A4[1]-0.35cm`；
页脚页码基线 `0.95cm`，页脚分割线在 `1.45cm`。低于 0.8cm 会被打印机的不可打印区裁掉。

## 13. 中文字体子集与特殊符号

`TTFont("MSYH", "msyh.ttc", subfontIndex=0)` —— **`.ttc` 必须给 `subfontIndex`**，否则报错。
`π`、`µ`、`★`、`→`、`①` 在雅黑子集里都有，可以放心用；但要**实际渲染检查**（豆腐块很难从文本层发现）。
