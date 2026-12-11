#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AI Rates Dashboard — Executive Overview & Detailed User Guide PPTX Generator
Target Audience: Management / Head of Desk
Focus: Detailed "How-To" for Every Module (14 Views), Daily Workflow, and Key Spotlights

Design System (Editorial Design):
- Palette: Primary Ink (#0F172A), Accent Crimson (#C8102E),
           Paper (#FAF9F6), White (#FFFFFF), Slate (#475569), Muted (#94A3B8), Rule (#CBD5E1)
- Typography: PingFang TC (CJK & UI) + Georgia (Editorial Display Numerals & EN Accents)
- Layout: Open Editorial Grid, Asymmetric Composition, Hairline Rules, Zero Cards/Shadows/Slop
"""

from pathlib import Path
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

try:
    from backend.settings import DATA_DIR
except ImportError:
    DATA_DIR = Path(__file__).resolve().parents[2] / "data"

# ── Strict Color System (1 Primary + 1 Accent + Neutrals) ────────────────────
INK = RGBColor(15, 23, 42)        # #0F172A  Primary dark ink / dark canvas
CRIMSON = RGBColor(200, 16, 46)   # #C8102E  Single accent color
PAPER = RGBColor(250, 249, 246)   # #FAF9F6  Warm editorial paper background
WHITE = RGBColor(255, 255, 255)   # #FFFFFF
SLATE = RGBColor(71, 85, 105)     # #475569  Secondary body copy
MUTED = RGBColor(148, 163, 184)   # #94A3B8  Folio / captions
RULE = RGBColor(203, 213, 225)    # #CBD5E1  Hairline dividers
RULE_DARK = RGBColor(51, 65, 85)  # #334155  Hairline dividers on dark canvas

# ── Strict Font System (Max 2 Families) ──────────────────────────────────────
FONT_MAIN = "PingFang TC"
FONT_SERIF = "Georgia"

SLIDE_W = Inches(13.333)
SLIDE_H = Inches(7.5)
MARGIN_X = Inches(0.85)
CONTENT_W = Inches(11.633)  # 13.333 - 2 * 0.85


def set_bg(slide, color: RGBColor) -> None:
    """Set solid slide background using a full-bleed borderless rectangle."""
    bg = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), SLIDE_W, SLIDE_H)
    bg.fill.solid()
    bg.fill.fore_color.rgb = color
    bg.line.fill.background()


def add_rect(slide, left, top, width, height, color: RGBColor):
    """Add a sharp-edged solid rectangle (no border, no shadow)."""
    rect = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, left, top, width, height)
    rect.fill.solid()
    rect.fill.fore_color.rgb = color
    rect.line.fill.background()
    return rect


def add_hline(slide, left, top, width, color: RGBColor = RULE, thickness_pt: float = 0.75) -> None:
    """Add a crisp horizontal hairline rule."""
    add_rect(slide, left, top, width, Pt(thickness_pt), color)


def add_vline(slide, left, top, height, color: RGBColor = RULE, thickness_pt: float = 0.75) -> None:
    """Add a crisp vertical hairline rule."""
    add_rect(slide, left, top, Pt(thickness_pt), height, color)


def add_text(
    slide,
    left,
    top,
    width,
    height,
    text: str,
    *,
    font_name: str = FONT_MAIN,
    size: float = 12,
    color: RGBColor = INK,
    bold: bool = False,
    italic: bool = False,
    align: PP_ALIGN = PP_ALIGN.LEFT,
    valign: MSO_ANCHOR = MSO_ANCHOR.TOP,
    line_spacing: float = 1.25,
):
    """Add a single-style text block with clean margins."""
    tb = slide.shapes.add_textbox(left, top, width, height)
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = valign
    tf.margin_left = Inches(0)
    tf.margin_right = Inches(0)
    tf.margin_top = Inches(0)
    tf.margin_bottom = Inches(0)
    p = tf.paragraphs[0]
    p.alignment = align
    p.line_spacing = line_spacing
    p.text = text
    p.font.name = font_name
    p.font.size = Pt(size)
    p.font.bold = bold
    p.font.italic = italic
    p.font.color.rgb = color
    return tb


def add_paragraphs(
    slide,
    left,
    top,
    width,
    height,
    items: list[dict],
    *,
    valign: MSO_ANCHOR = MSO_ANCHOR.TOP,
):
    """Add multi-paragraph editorial text block."""
    tb = slide.shapes.add_textbox(left, top, width, height)
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = valign
    tf.margin_left = Inches(0)
    tf.margin_right = Inches(0)
    tf.margin_top = Inches(0)
    tf.margin_bottom = Inches(0)

    for idx, item in enumerate(items):
        p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        p.text = item["text"]
        p.alignment = item.get("align", PP_ALIGN.LEFT)
        p.line_spacing = item.get("line_spacing", 1.25)
        p.space_before = Pt(item.get("space_before", 0))
        p.space_after = Pt(item.get("space_after", 0))
        p.font.name = item.get("font_name", FONT_MAIN)
        p.font.size = Pt(item.get("size", 11))
        p.font.bold = item.get("bold", False)
        p.font.italic = item.get("italic", False)
        p.font.color.rgb = item.get("color", INK)
    return tb


def add_folio(slide, section: str, page_num: str, dark: bool = False) -> None:
    """Add editorial top folio line with section label and page number."""
    fg = MUTED if dark else SLATE
    rule_c = RULE_DARK if dark else RULE
    add_text(
        slide,
        MARGIN_X,
        Inches(0.40),
        Inches(8.0),
        Inches(0.28),
        f"SINOPAC RATES DESK  /  {section.upper()}",
        font_name=FONT_MAIN,
        size=8.5,
        color=fg,
        bold=True,
    )
    add_text(
        slide,
        Inches(10.5),
        Inches(0.38),
        Inches(1.983),
        Inches(0.28),
        page_num,
        font_name=FONT_SERIF,
        size=10,
        color=CRIMSON if not dark else WHITE,
        bold=True,
        align=PP_ALIGN.RIGHT,
    )
    add_hline(slide, MARGIN_X, Inches(0.74), CONTENT_W, color=rule_c, thickness_pt=0.75)


def add_step_list(slide, left, top, width, height, steps: list[tuple[str, str]], *, size: float = 10.5, gap: float = 10):
    """Render numbered or labeled how-to steps cleanly without boxes."""
    items = []
    for idx, (label, detail) in enumerate(steps):
        items.append({"text": label, "size": size, "bold": True, "color": INK, "space_after": 2})
        items.append({
            "text": detail,
            "size": size - 0.5,
            "color": SLATE,
            "space_after": gap if idx < len(steps) - 1 else 0,
            "line_spacing": 1.35,
        })
    return add_paragraphs(slide, left, top, width, height, items)


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 1: Cover — Asymmetric Dark Editorial Poster
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_01_cover(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, INK)

    add_text(
        slide, MARGIN_X, Inches(0.65), Inches(8.0), Inches(0.3),
        "SINOPAC COMMERCIAL BANK  ·  RATES & FX SWAP DESK",
        size=9.5, color=MUTED, bold=True,
    )
    add_text(
        slide, Inches(10.0), Inches(0.65), Inches(2.483), Inches(0.3),
        "SYSTEM GUIDE & SPOTLIGHTS",
        font_name=FONT_SERIF, size=9.5, color=MUTED, align=PP_ALIGN.RIGHT,
    )
    add_hline(slide, MARGIN_X, Inches(1.05), CONTENT_W, color=RULE_DARK, thickness_pt=0.75)

    add_text(
        slide, MARGIN_X, Inches(1.78), Inches(10.5), Inches(0.9),
        "AI Rates Dashboard",
        font_name=FONT_SERIF, size=46, color=WHITE, bold=True, line_spacing=1.05,
    )
    add_text(
        slide, MARGIN_X, Inches(2.74), Inches(10.5), Inches(0.85),
        "全功能操作詳解與核心亮點",
        size=34, color=WHITE, bold=True, line_spacing=1.1,
    )
    add_rect(slide, MARGIN_X, Inches(3.78), Inches(1.8), Pt(3), CRIMSON)

    add_text(
        slide, MARGIN_X, Inches(4.08), Inches(8.6), Inches(0.9),
        "本簡報逐一拆解工作台 14 個實戰分頁的具體操作步驟、判讀指標與決策輸出，\n協助管理層與交易團隊快速掌握平台能力與核心亮點（Spotlights）。",
        size=13.5, color=MUTED, line_spacing=1.45,
    )

    add_hline(slide, MARGIN_X, Inches(5.92), CONTENT_W, color=RULE_DARK, thickness_pt=0.75)
    footer_cols = [
        ("01  平台與治理", "全域控制列、連線診斷與資料核實機制"),
        ("02  四大核心亮點", "核實數據、Funding、FX Swap 與異常回測"),
        ("03  逐頁操作手冊", "14 個功能分頁的操作步驟與日常動線"),
    ]
    for i, (head, desc) in enumerate(footer_cols):
        x = MARGIN_X + i * Inches(4.0)
        add_text(slide, x, Inches(6.15), Inches(3.6), Inches(0.3), head, size=10.5, color=WHITE, bold=True)
        add_text(slide, x, Inches(6.48), Inches(3.6), Inches(0.35), desc, size=9.5, color=MUTED)


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 2: Executive Thesis & Platform Scale — 40/60 Asymmetric Split
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_02_thesis(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "Executive Thesis & Scope", "02")

    lw = Inches(4.3)
    add_text(slide, MARGIN_X, Inches(1.12), lw, Inches(0.3), "平台核心價值", size=10, color=CRIMSON, bold=True)
    add_text(
        slide, MARGIN_X, Inches(1.48), lw, Inches(1.8),
        "從碎片化資訊\n到可稽核的\n交易決策閉環",
        size=28, color=INK, bold=True, line_spacing=1.2,
    )
    add_text(
        slide, MARGIN_X, Inches(3.45), lw, Inches(1.15),
        "將原本分散於 Bloomberg、券商 PDF、Excel 試算表與交易員筆記的工作流，收斂為單一可追蹤的互動工作台。",
        size=11, color=SLATE, line_spacing=1.45,
    )

    add_hline(slide, MARGIN_X, Inches(4.92), lw, color=INK, thickness_pt=1.0)
    stats = [("14", "實戰功能分頁"), ("11", "FX Swap 子模組"), ("7 / 6", "國家 / 融資幣別")]
    for i, (num, label) in enumerate(stats):
        sx = MARGIN_X + i * Inches(1.48)
        add_text(slide, sx, Inches(5.12), Inches(1.4), Inches(0.62), num, font_name=FONT_SERIF, size=30, color=CRIMSON, bold=True)
        add_text(slide, sx, Inches(5.82), Inches(1.4), Inches(0.35), label, size=9.5, color=SLATE, bold=True)

    add_vline(slide, Inches(5.55), Inches(1.12), Inches(5.75), color=RULE, thickness_pt=0.75)

    rx = Inches(5.95)
    rw = Inches(6.533)
    bands = [
        (
            "01",
            "宏觀與市場情資（頁 04–06）",
            "涵蓋「總覽」、「每日市場快訊」、「國家市場地圖」、「國際政治與互動」與「商品反應」，從宏觀熱力圖一路下鑽至單一商品定價反應。",
        ),
        (
            "02",
            "資金、流動性與量化掃描（頁 07–10）",
            "包含「Funding Dashboard」、「FX Swap 流動性」、「每日異常掃描」與「回測與機會」，即時監測六幣別融資成本、Basis 偏離與統計異常。",
        ),
        (
            "03",
            "研報、交易執行與複盤治理（頁 03, 11–13）",
            "串聯「報告與 Commentary」、「Trade Sheet」、「績效表現」、「每日複盤」及「資料管理」，確保每筆交易皆有研究依據與風控紀錄。",
        ),
    ]
    for i, (idx_str, title, body) in enumerate(bands):
        by = Inches(1.18) + i * Inches(1.95)
        add_text(slide, rx, by, Inches(0.6), Inches(0.5), idx_str, font_name=FONT_SERIF, size=22, color=CRIMSON, bold=True)
        add_text(slide, rx + Inches(0.7), by + Inches(0.04), rw - Inches(0.7), Inches(0.38), title, size=14, color=INK, bold=True)
        add_text(slide, rx + Inches(0.7), by + Inches(0.48), rw - Inches(0.7), Inches(1.05), body, size=11, color=SLATE, line_spacing=1.45)
        if i < 2:
            add_hline(slide, rx, by + Inches(1.72), rw, color=RULE, thickness_pt=0.75)


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 3: Spotlight 01 & Data Management (`data` + Global Controls)
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_03_data_controls(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "Spotlight 01  ·  Global Controls & 資料管理", "03")

    # Left 34% Dark Ink Panel
    panel_w = Inches(4.5)
    add_rect(slide, Inches(0), Inches(0), panel_w, SLIDE_H, INK)
    add_text(slide, MARGIN_X, Inches(0.50), Inches(3.2), Inches(0.28), "SPOTLIGHT 01  ·  DATA INTEGRITY", size=8.5, color=MUTED, bold=True)
    add_text(
        slide, MARGIN_X, Inches(1.25), Inches(3.3), Inches(1.3),
        "全域控制列\n與資料管理",
        size=28, color=WHITE, bold=True, line_spacing=1.2,
    )
    add_rect(slide, MARGIN_X, Inches(2.75), Inches(1.2), Pt(2.5), CRIMSON)
    add_text(
        slide, MARGIN_X, Inches(3.10), Inches(3.25), Inches(2.5),
        "所有頁面共用頂部狀態列與左側 Bloomberg 連線監控；一旦本機 API 或連線異常，系統即刻清除畫面，杜絕誤用過期數據。\n\n右側為每日開盤前必檢的 4 項基礎操作。",
        size=11, color=MUTED, line_spacing=1.45,
    )
    add_text(slide, MARGIN_X, Inches(6.65), Inches(3.2), Inches(0.3), "PAGE  03", font_name=FONT_SERIF, size=10, color=WHITE, bold=True)

    # Right 66%: Detailed How-To Controls
    rx = Inches(5.15)
    rw = Inches(7.333)
    add_text(slide, rx, Inches(0.95), rw, Inches(0.32), "如何使用全域控制與「資料管理」分頁", size=12, color=CRIMSON, bold=True)

    controls = [
        (
            "1. 確認連線狀態：左側欄底部 + 頂部連線控制列",
            "查看左下角燈號（Bloomberg Desktop 或 Parallels）。若顯示未連線或逾時，點擊「重新連線本機服務」或「重新連線 Bloomberg」，系統將自動輪詢至恢復。",
        ),
        (
            "2. 判讀來源核對徽章：Header 右側狀態標籤",
            "確認顯示「來源核對完成」。若為「來源核對中」或「來源核對異常」，將滑鼠移至標籤上即可檢視尚待核對的觀測值、央行發言或官員檔案數量。",
        ),
        (
            "3. 一鍵增量刷新：工具列「更新數據」與「更新券報」",
            "在工作台頂部點擊「更新數據」或「更新券報」，系統於背景執行增量更新並即時回報進度文字，完成後自動重載最新已核實資料。",
        ),
        (
            "4. 深度稽核：「資料管理」分頁（WorkspaceDataStatus + 查核清單）",
            "切換至「資料管理」分頁，即可逐表檢視各資料庫更新時間、待核對項目清單與系統健康度，供主管與風控抽查。",
        ),
    ]
    cy = Inches(1.42)
    for idx, (head, desc) in enumerate(controls):
        add_hline(slide, rx, cy, rw, color=INK if idx == 0 else RULE, thickness_pt=1.0 if idx == 0 else 0.75)
        add_text(slide, rx, cy + Inches(0.18), rw, Inches(0.32), head, size=13, color=INK, bold=True)
        add_text(slide, rx, cy + Inches(0.54), rw, Inches(0.75), desc, size=10.5, color=SLATE, line_spacing=1.38)
        cy += Inches(1.38)


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 4: `overview` (總覽) & `market-brief` (每日市場快訊)
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_04_overview_brief(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "How to Use  ·  總覽 & 每日市場快訊", "04")

    add_text(slide, MARGIN_X, Inches(0.98), Inches(11.6), Inches(0.55), "盤前第一站：「總覽」與「每日市場快訊」操作指南", size=24, color=INK, bold=True)
    add_hline(slide, MARGIN_X, Inches(1.65), CONTENT_W, color=INK, thickness_pt=1.0)

    col_w = Inches(5.45)
    lx = MARGIN_X
    rx = Inches(7.033)

    # Left: 總覽
    add_text(slide, lx, Inches(1.88), col_w, Inches(0.28), "MODULE 01  ·  總覽 (OVERVIEW)", size=9.5, color=CRIMSON, bold=True)
    add_text(slide, lx, Inches(2.18), col_w, Inches(0.38), "三分鐘掌握今日更新與宏觀熱力圖", size=15, color=INK, bold=True)
    add_step_list(slide, lx, Inches(2.70), col_w, Inches(4.1), [
        ("步驟 1｜檢視「今日更新 (Today)」", "查看當日最新發布的官方經濟數據與央行更新摘要，確認有無重大修正或新公告。"),
        ("步驟 2｜切換經濟數據類別與 Macro Policy Heatmap", "在「最新已核實經濟數據」區塊切換分類標籤，或切至 Heatmap 檢視各國（US/UK/EA/DE/FR/IT/ES）政策與數據冷暖。"),
        ("步驟 3｜點擊熱力圖格位下鑽明細", "直接點擊 Heatmap 中的任一國家或類別，系統自動篩選並展開該國對應類別的歷史序列卡片；點擊「顯示所有國家」即可還原。"),
    ], size=10.8, gap=14)

    add_vline(slide, Inches(6.66), Inches(1.88), Inches(5.0), color=RULE, thickness_pt=0.75)

    # Right: 每日市場快訊
    add_text(slide, rx, Inches(1.88), col_w, Inches(0.28), "MODULE 02  ·  每日市場快訊 (MARKET BRIEF)", size=9.5, color=CRIMSON, bold=True)
    add_text(slide, rx, Inches(2.18), col_w, Inches(0.38), "跨市場新聞篩選與事件反應追蹤", size=15, color=INK, bold=True)
    add_step_list(slide, rx, Inches(2.70), col_w, Inches(4.1), [
        ("步驟 1｜設定「快訊截至日期」與「查詢期間」", "於頁面頂部選擇欲回看的截止日與天數區間，並確認各情報來源的更新狀態。"),
        ("步驟 2｜切換「快訊市場分類」檢視總結", "點擊市場分類按鈕，先閱讀跨市場摘要與個別市場新聞總結，快速掌握主軸敘事。"),
        ("步驟 3｜以「新聞來源」與「影響主題」精準過濾", "利用下拉篩選器鎖定特定來源或政策/通膨主題，逐頁瀏覽新聞卡片、延伸閱讀，並可點擊導向「商品反應」檢視價格影響。"),
    ], size=10.8, gap=14)


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 5: `market` (國家市場地圖) & `international` (國際政治與互動)
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_05_market_politics(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "How to Use  ·  國家市場地圖 & 國際政治", "05")

    # Left 32% Narrative + Country Selector Guide
    lw = Inches(3.85)
    add_text(slide, MARGIN_X, Inches(1.02), lw, Inches(0.28), "MODULES 03 & 04", size=9.5, color=CRIMSON, bold=True)
    add_text(slide, MARGIN_X, Inches(1.36), lw, Inches(0.85), "國家市場地圖與\n國際政治互動", size=24, color=INK, bold=True, line_spacing=1.2)
    add_text(
        slide, MARGIN_X, Inches(2.35), lw, Inches(1.3),
        "「國家市場地圖」將單一國家的宏觀、央行、財政與政治風險集中於 9 個子分頁；「國際政治與互動」則提供跨國地緣事件與互動矩陣。",
        size=10.8, color=SLATE, line_spacing=1.45,
    )

    add_hline(slide, MARGIN_X, Inches(3.88), lw, color=INK, thickness_pt=1.0)
    add_text(slide, MARGIN_X, Inches(4.08), lw, Inches(0.3), "標準操作流程", size=11, color=INK, bold=True)
    add_step_list(slide, MARGIN_X, Inches(4.45), lw, Inches(2.5), [
        ("1. 選定目標國家", "切換 美國 (US)、英國 (UK)、歐元區 (EA)、德國 (DE)、法國 (FR)、義大利 (IT) 或 西班牙 (ES)。"),
        ("2. 切換 9 大分析子分頁", "依右側矩陣依序檢視宏觀基本面、央行路徑、財政供債與政治事件風險。"),
        ("3. 搭配「國際政治與互動」", "若遇跨國關稅、選舉或外交事件，切至該分頁檢視跨國傳導與風險評級。"),
    ], size=10.2, gap=10)

    add_vline(slide, Inches(5.05), Inches(1.02), Inches(5.85), color=RULE, thickness_pt=0.75)

    # Right 68%: 9-Subtab Clean Matrix
    rx = Inches(5.45)
    rw = Inches(7.033)
    add_text(slide, rx, Inches(1.02), rw, Inches(0.3), "「國家市場地圖」九大子分頁功能與使用方式", size=11.5, color=CRIMSON, bold=True)
    add_hline(slide, rx, Inches(1.42), rw, color=INK, thickness_pt=1.0)

    subtabs = [
        ("總覽", "檢視該國最新經濟數據與專屬 Macro Policy Heatmap。"),
        ("Macro", "追蹤通膨、就業、PMI 與成長動能等已核實序列。"),
        ("央行", "查閱央行官員立場、投票紀錄與最新政策決議摘要。"),
        ("央行預測路徑", "比對市場定價與官方/機構對未來利率路徑之預測。"),
        ("Rates 與財政", "檢視公債殖利率曲線、赤字與發債供需壓力。"),
        ("區域與產業", "下鑽該國核心產業景氣與區域經濟差異。"),
        ("政治風險地圖", "檢視內閣穩定度、政策法案與選舉時間軸風險。"),
        ("能源風險", "追蹤天然氣、電力價格與能源供應對通膨之傳導。"),
        ("Calendar", "掌握未來數週該國關鍵數據發布與央行會議時程。"),
    ]
    sy = Inches(1.58)
    for idx, (tab_name, tab_desc) in enumerate(subtabs):
        add_text(slide, rx, sy, Inches(1.85), Inches(0.32), tab_name, size=10.8, color=INK, bold=True)
        add_text(slide, rx + Inches(1.95), sy, rw - Inches(1.95), Inches(0.32), tab_desc, size=10.3, color=SLATE)
        sy += Inches(0.58)
        if idx < len(subtabs) - 1:
            add_hline(slide, rx, sy - Inches(0.14), rw, color=RULE, thickness_pt=0.5)


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 6: `products` (商品反應) — 3-Stage Horizontal Flow on Baseline
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_06_products(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "How to Use  ·  商品反應 (Products)", "06")

    add_text(slide, MARGIN_X, Inches(1.02), Inches(11.6), Inches(0.3), "MODULE 05  ·  商品反應 (PRODUCT REACTIONS)", size=9.5, color=CRIMSON, bold=True)
    add_text(slide, MARGIN_X, Inches(1.36), Inches(11.6), Inches(0.6), "從事件行情反應一鍵聯動 FX Swap 深度研究", size=24, color=INK, bold=True)
    add_text(
        slide, MARGIN_X, Inches(2.02), Inches(10.0), Inches(0.4),
        "「商品反應」頁將公債利率、外匯即期與 FX Swap 遠期點數並陳，讓交易員在事件發生當下快速定位定價異動。",
        size=11.5, color=SLATE,
    )

    add_hline(slide, MARGIN_X, Inches(2.68), CONTENT_W, color=INK, thickness_pt=1.0)

    stages = [
        (
            "STEP 01",
            "檢視「商品行情與反應」",
            "觀察各主要利率期貨、公債殖利率與匯率商品在最新事件窗口下的價格變動幅度與方向，快速篩出反應最劇烈的標的。",
        ),
        (
            "STEP 02",
            "核對「FX Swap 市場 · 遠期點」",
            "於同一頁面檢視主要貨幣對之換匯遠期點數（Forward Points）變化，判斷資金面是否同步出現跨幣別擠壓或基差擴大。",
        ),
        (
            "STEP 03",
            "一鍵跳轉「FX Swap 流動性」",
            "點擊貨幣對旁之聯動按鈕，系統自動帶入該貨幣對（如 EUR/USD、GBP/USD）並切換至「FX Swap 流動性」工作台進行深度定價試算。",
        ),
    ]

    for i, (step_code, title, desc) in enumerate(stages):
        sx = MARGIN_X + i * Inches(4.02)
        sw = Inches(3.58)
        add_text(slide, sx, Inches(3.02), sw, Inches(0.32), step_code, font_name=FONT_SERIF, size=14, color=CRIMSON, bold=True)
        add_text(slide, sx, Inches(3.40), sw, Inches(0.42), title, size=14, color=INK, bold=True)
        add_hline(slide, sx, Inches(3.92), sw, color=RULE, thickness_pt=0.75)
        add_text(slide, sx, Inches(4.12), sw, Inches(2.1), desc, size=11, color=SLATE, line_spacing=1.48)

    add_hline(slide, MARGIN_X, Inches(6.38), CONTENT_W, color=RULE, thickness_pt=0.75)
    add_text(
        slide, MARGIN_X, Inches(6.55), CONTENT_W, Inches(0.35),
        "使用提示：此頁常與「每日市場快訊」搭配使用——先在快訊看到事件，再進「商品反應」驗證價格是否已充分定價。",
        size=10.5, color=INK, bold=True,
    )


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 7: Spotlight 02 — `funding` (Funding Dashboard)
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_07_funding(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "Spotlight 02  ·  Funding Dashboard", "07")

    # Left 58%: Clean Currency Coverage Table
    lw = Inches(6.75)
    add_text(slide, MARGIN_X, Inches(1.02), lw, Inches(0.28), "MODULE 07  ·  XCCY GLOBAL FUNDING DASHBOARD", size=9.5, color=CRIMSON, bold=True)
    add_text(slide, MARGIN_X, Inches(1.36), lw, Inches(0.6), "六幣別資金與流動性監控面板", size=24, color=INK, bold=True)

    table_top = Inches(2.22)
    add_hline(slide, MARGIN_X, table_top, lw, color=INK, thickness_pt=1.0)
    add_text(slide, MARGIN_X, table_top + Inches(0.1), Inches(1.1), Inches(0.28), "幣別", size=9.5, color=SLATE, bold=True)
    add_text(slide, MARGIN_X + Inches(1.2), table_top + Inches(0.1), Inches(2.3), Inches(0.28), "核心監控指標範例", size=9.5, color=SLATE, bold=True)
    add_text(slide, MARGIN_X + Inches(3.6), table_top + Inches(0.1), Inches(3.15), Inches(0.28), "盤中判讀重點", size=9.5, color=SLATE, bold=True)
    add_hline(slide, MARGIN_X, table_top + Inches(0.42), lw, color=RULE, thickness_pt=0.75)

    ccy_rows = [
        ("USD", "SOFR、Reserves、ON RRP", "觀察美元準備金水位與回購利率是否跳升"),
        ("EUR", "ESTR、ECB 流動性指標", "掌握歐元過剩流動性回收節奏"),
        ("JPY", "TONAR、日銀資金供給", "追蹤日圓拆借成本與負利率正常化影響"),
        ("CAD", "CORRA、加幣資金拆借", "評估北美跨幣別融資利差變化"),
        ("GBP", "SONIA、BOE 資金工具", "監控英鎊短期資金市場鬆緊度"),
        ("CHF", "SARON、瑞士央行水位", "檢視避險資金流入對瑞郎拆借之影響"),
    ]
    ry = table_top + Inches(0.55)
    for idx, (ccy, metric, note) in enumerate(ccy_rows):
        add_text(slide, MARGIN_X, ry, Inches(1.1), Inches(0.32), ccy, font_name=FONT_SERIF, size=13, color=CRIMSON, bold=True)
        add_text(slide, MARGIN_X + Inches(1.2), ry, Inches(2.3), Inches(0.32), metric, size=10, color=INK, bold=True)
        add_text(slide, MARGIN_X + Inches(3.6), ry, Inches(3.15), Inches(0.32), note, size=10, color=SLATE)
        ry += Inches(0.56)
        if idx < len(ccy_rows) - 1:
            add_hline(slide, MARGIN_X, ry - Inches(0.14), lw, color=RULE, thickness_pt=0.5)

    # Right 42%: Detailed How-To Steps
    add_vline(slide, Inches(7.98), Inches(1.05), Inches(5.8), color=RULE, thickness_pt=0.75)
    rx = Inches(8.35)
    rw = Inches(4.133)
    add_text(slide, rx, Inches(1.08), rw, Inches(0.32), "「Funding Dashboard」三步驟操作", size=13, color=INK, bold=True)
    add_step_list(slide, rx, Inches(1.60), rw, Inches(5.1), [
        ("步驟 1｜點擊上方六幣別摘要磚或 ALL 切換", "預設可一次瀏覽 USD / EUR / JPY / CAD / GBP / CHF 摘要；點擊任一幣別卡片或使用「Funding 幣別」選單，即可聚焦單一幣別明細表。"),
        ("步驟 2｜關鍵字即時搜尋特定指標", "在「資金指標明細」搜尋框輸入關鍵字（例如 SOFR、reserves、STRBTAA），系統即時過濾出該指標之最新數值與變動。"),
        ("步驟 3｜晨會對照跨幣別資金鬆緊", "將各幣別數值與過去均值比較，提早辨識季底、年底或央行縮表引發的資金緊張訊號。"),
    ], size=10.5, gap=14)


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 8: Spotlight 02 — `fx-liquidity` (FX Swap 流動性 · 11 Sub-tabs)
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_08_fx_liquidity(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "Spotlight 02  ·  FX Swap 流動性 (11 Sub-tabs)", "08")

    add_text(slide, MARGIN_X, Inches(0.98), Inches(11.6), Inches(0.28), "MODULE 06  ·  FX SWAP 流動性 · 五幣對研究工作台", size=9.5, color=CRIMSON, bold=True)
    add_text(slide, MARGIN_X, Inches(1.30), Inches(11.6), Inches(0.55), "11 個實戰子分頁完整涵蓋：框架、定價、監控、回測與晨會輸出", size=22, color=INK, bold=True)

    # 2x2 Asymmetric Open Editorial Quadrants separated by hairlines (NO boxes)
    add_hline(slide, MARGIN_X, Inches(2.02), CONTENT_W, color=INK, thickness_pt=1.0)
    add_hline(slide, MARGIN_X, Inches(4.48), CONTENT_W, color=RULE, thickness_pt=0.75)
    add_vline(slide, Inches(6.66), Inches(2.02), Inches(4.88), color=RULE, thickness_pt=0.75)

    quads = [
        (
            MARGIN_X, Inches(2.18), Inches(5.45),
            "01  結構框架與季節性（Tabs 1–3）",
            [
                ("• 五幣對總覽", "點擊切換比較各貨幣對核心差異，啟動統一研究流程。"),
                ("• XCCY 資金框架", "檢視跨幣別換匯背後的結構性供需與央行資產負債表影響。"),
                ("• 2027 季節性", "提前掌握跨年、季底 Turn 的歷史季節性規律。"),
            ],
        ),
        (
            Inches(7.033), Inches(2.18), Inches(5.45),
            "02  定價公式與基差反推（Tabs 5–7）",
            [
                ("• CIP 定價試算", "檢視統一定價公式與 90 天期標準化定價案例。"),
                ("• Local Funding Basis", "選擇「Basis 天期」，反推本地融資基差偏離幅度。"),
                ("• Turn Premium", "拆解跨年/跨季溢價，避免僅以年化 bp 誤判真實成本。"),
            ],
        ),
        (
            MARGIN_X, Inches(4.64), Inches(5.45),
            "03  每日監控與專屬回測（Tabs 4, 8, 10–11）",
            [
                ("• 每日監控 · 情境診斷", "核對每日共通監控指標，並點擊情境按鈕執行診斷。"),
                ("• 策略回測 / AUD 發債 Flow", "檢視貨幣政策與澳洲發債 Flow 對 Swap 之回測績效。"),
                ("• Kangaroo 事件 Calendar", "追蹤 Kangaroo 債券發行時程對澳幣流動性之衝擊。"),
            ],
        ),
        (
            Inches(7.033), Inches(4.64), Inches(5.45),
            "04  晨會輸出與 RFQ 紀錄（Tab 9）",
            [
                ("• 90 秒交易晨會摘要模板", "點擊模板按鈕自動帶入當日重點結構，於編輯區微調。"),
                ("• 逐筆 RFQ 欄位指引", "依據頁面建議欄位標準化紀錄市場報價，累積內部流動性資料庫。"),
                ("• 一鍵複製 / 清除", "完成編輯後一鍵複製文字，直接貼入晨會群組或報告。"),
            ],
        ),
    ]

    for qx, qy, qw, qtitle, qitems in quads:
        add_text(slide, qx, qy, qw, Inches(0.32), qtitle, size=13, color=CRIMSON, bold=True)
        items_fmt = []
        for idx, (k, v) in enumerate(qitems):
            items_fmt.append({"text": f"{k}：{v}", "size": 10.2, "color": INK if idx == 0 else SLATE, "space_after": 6, "line_spacing": 1.32})
        add_paragraphs(slide, qx, qy + Inches(0.40), qw, Inches(1.8), items_fmt)


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 9: Spotlight 03 — `daily-anomalies` (每日異常掃描)
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_09_anomalies(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "Spotlight 03  ·  每日異常掃描 (Daily Anomalies)", "09")

    # Top Hero: Giant "03" + Title
    add_text(slide, MARGIN_X, Inches(0.95), Inches(1.6), Inches(1.3), "03", font_name=FONT_SERIF, size=68, color=CRIMSON, bold=True, line_spacing=0.95)
    add_text(slide, Inches(2.45), Inches(1.10), Inches(9.5), Inches(0.30), "MODULE 08  ·  每日跳動範圍異常掃描", size=9.5, color=SLATE, bold=True)
    add_text(slide, Inches(2.45), Inches(1.42), Inches(9.5), Inches(0.55), "四步驟系統化捕捉跨市場統計異常跳動", size=25, color=INK, bold=True)
    add_text(
        slide, Inches(2.45), Inches(2.02), Inches(9.5), Inches(0.45),
        "自動比對「掃描日變動」與「過去正常日變動均值」，避免人工盯盤遺漏尾端異動。",
        size=11.5, color=SLATE,
    )

    add_hline(slide, MARGIN_X, Inches(2.72), CONTENT_W, color=INK, thickness_pt=1.0)

    # 4-Column Open Typographic Flow (no cards, separated by thin vertical hairlines)
    steps = [
        ("01", "設定掃描參數", "於頂部設定「掃描日期」、基準日變動筆數（Lookback）與「平均日跳動倍數」門檻（例如 2.0x），決定異常敏感度。"),
        ("02", "多維度篩選標的", "輸入商品名稱或 BBG 代碼搜尋，並可依「國家」、「商品類別」與「異常結果篩選」縮小檢視範圍。"),
        ("03", "檢視異常清單", "於「每日異常商品清單」中查看各標的當日跳動幅度、歷史正常均值與倍數比，優先聚焦高倍數異動項目。"),
        ("04", "展開走勢對比圖", "點擊任一異常商品，右側或下方即展開「前 N 筆正常變動 vs. 掃描日變動」比較圖與明細，輔助判斷是否為趨勢反轉。"),
    ]
    for i, (num, title, desc) in enumerate(steps):
        sx = MARGIN_X + i * Inches(2.98)
        sw = Inches(2.68)
        if i > 0:
            add_vline(slide, sx - Inches(0.15), Inches(2.95), Inches(3.8), color=RULE, thickness_pt=0.75)
        add_text(slide, sx, Inches(3.00), sw, Inches(0.45), num, font_name=FONT_SERIF, size=24, color=CRIMSON, bold=True)
        add_text(slide, sx, Inches(3.52), sw, Inches(0.35), title, size=13, color=INK, bold=True)
        add_hline(slide, sx, Inches(3.94), Inches(0.8), color=INK, thickness_pt=1.0)
        add_text(slide, sx, Inches(4.12), sw, Inches(2.5), desc, size=10.5, color=SLATE, line_spacing=1.45)


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 10: Spotlight 03 — `backtest` (回測與機會)
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_10_backtest(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "Spotlight 03  ·  回測與機會 (Backtest)", "10")

    # Left 38% Editorial Thesis
    lw = Inches(4.4)
    add_text(slide, MARGIN_X, Inches(1.08), lw, Inches(0.28), "MODULE 09  ·  BACKTEST & OPPORTUNITIES", size=9.5, color=CRIMSON, bold=True)
    add_text(
        slide, MARGIN_X, Inches(1.42), lw, Inches(1.3),
        "在進場承擔風險前，\n先以歷史數據驗證\n策略勝率與損益結構",
        size=24, color=INK, bold=True, line_spacing=1.25,
    )
    add_text(
        slide, MARGIN_X, Inches(3.12), lw, Inches(1.8),
        "「回測與機會」讓交易員不再僅憑主觀經驗下單。透過標準化的策略參數選單與雙重損益口徑檢視，管理層在審核交易提案時，能直接看到歷史回測數據與下方本金表現。",
        size=11, color=SLATE, line_spacing=1.5,
    )
    add_hline(slide, MARGIN_X, Inches(5.30), lw, color=INK, thickness_pt=1.0)
    add_text(
        slide, MARGIN_X, Inches(5.52), lw, Inches(1.0),
        "適用場景：\n• 晨會提出新策略前的勝率佐證\n• 比較同一策略在不同國家/商品之表現差異",
        size=10.5, color=INK, line_spacing=1.45,
    )

    add_vline(slide, Inches(5.65), Inches(1.08), Inches(5.8), color=RULE, thickness_pt=0.75)

    # Right 62%: 4-Step Operational Sequence
    rx = Inches(6.05)
    rw = Inches(6.433)
    add_text(slide, rx, Inches(1.08), rw, Inches(0.32), "四步驟執行策略回測與結果判讀", size=13, color=CRIMSON, bold=True)

    bt_steps = [
        ("01  依序鎖定標的：商品類別 → 國家 → 商品", "於左側控制列依序選擇欲測試的資產類別、目標國家與具體交易商品。"),
        ("02  選定策略模型：策略下拉選單", "選擇欲驗證的量化或事件驅動策略，系統自動載入對應歷史區間進行回測運算。"),
        ("03  切換「回測損益口徑」", "於結果區上方切換不同損益計算口徑（如基點 bps 或金額口徑），檢視累積報酬、勝率與最大回撤。"),
        ("04  下鑽「下方本金回測內容」", "展開明細檢視逐筆模擬進出場紀錄與本金佔用表現，確認策略於極端市況下是否具備足夠安全邊際。"),
    ]
    by = Inches(1.62)
    for idx, (head, desc) in enumerate(bt_steps):
        add_hline(slide, rx, by, rw, color=INK if idx == 0 else RULE, thickness_pt=1.0 if idx == 0 else 0.75)
        add_text(slide, rx, by + Inches(0.18), rw, Inches(0.32), head, size=12.5, color=INK, bold=True)
        add_text(slide, rx, by + Inches(0.55), rw, Inches(0.65), desc, size=10.5, color=SLATE, line_spacing=1.4)
        by += Inches(1.32)


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 11: `reports` (報告與 Commentary) — Staggered 3-Tier Editorial Flow
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_11_reports(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "How to Use  ·  報告與 Commentary", "11")

    add_text(slide, MARGIN_X, Inches(1.00), Inches(11.6), Inches(0.28), "MODULE 12  ·  RESEARCH LIBRARY & COMMENTARY", size=9.5, color=CRIMSON, bold=True)
    add_text(slide, MARGIN_X, Inches(1.34), Inches(11.6), Inches(0.55), "將券商研報轉化為可追蹤、可下單的交易主題", size=24, color=INK, bold=True)

    tiers = [
        (
            "01",
            "更新與檢索券報資料庫",
            Inches(1.05),
            Inches(2.30),
            "一鍵歸檔與分類瀏覽",
            [
                "點擊頂部「更新券報」同步最新投行報告（如 Barclays、J.P. Morgan 等）。",
                "依日報、週報或專題報告頻率檢索，並可搭配地區與資產標籤過濾。",
            ],
        ),
        (
            "02",
            "三段式結構化 Commentary",
            Inches(4.90),
            Inches(3.15),
            "強制提煉可驗證的研究邏輯",
            [
                "事實預測：記錄作者的核心事實、預測與主張。",
                "市場含意：標記對央行路徑、曲線斜率與跨市場之影響。",
                "驗證條件：寫明後續結果、觸發條件與需更新之處。",
            ],
        ),
        (
            "03",
            "勾選主題一鍵匯入 Trade Sheet",
            Inches(8.75),
            Inches(4.00),
            "研究觀點無縫銜接交易執行",
            [
                "於研報內勾選「選取交易主題」核取方塊。",
                "點擊匯入按鈕，系統自動將主題帶入「Trade Sheet」分頁，直接成為待審核/執行交易計畫。",
            ],
        ),
    ]

    for num, title, x, y, sub, bullets in tiers:
        w = Inches(3.68)
        add_text(slide, x, y, Inches(0.85), Inches(0.55), num, font_name=FONT_SERIF, size=30, color=CRIMSON, bold=True)
        add_text(slide, x + Inches(0.70), y + Inches(0.08), w - Inches(0.70), Inches(0.36), title, size=13.5, color=INK, bold=True)
        add_hline(slide, x, y + Inches(0.55), w, color=INK, thickness_pt=1.0)
        add_text(slide, x, y + Inches(0.68), w, Inches(0.30), sub, size=10.5, color=INK, bold=True)
        add_paragraphs(
            slide, x, y + Inches(1.02), w, Inches(1.9),
            [{"text": f"— {b}", "size": 10.2, "color": SLATE, "space_after": 6, "line_spacing": 1.35} for b in bullets],
        )


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 12: `trades` (Trade Sheet) & `positions` (績效表現)
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_12_trades_positions(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "How to Use  ·  Trade Sheet & 績效表現", "12")

    add_text(slide, MARGIN_X, Inches(0.98), Inches(11.6), Inches(0.55), "交易計畫執行與部位風險管理：「Trade Sheet」與「績效表現」", size=23, color=INK, bold=True)
    add_hline(slide, MARGIN_X, Inches(1.65), CONTENT_W, color=INK, thickness_pt=1.0)

    col_w = Inches(5.45)
    lx = MARGIN_X
    rx = Inches(7.033)

    # Left: Trade Sheet
    add_text(slide, lx, Inches(1.88), col_w, Inches(0.28), "MODULE 11  ·  TRADE SHEET (TRADES)", size=9.5, color=CRIMSON, bold=True)
    add_text(slide, lx, Inches(2.18), col_w, Inches(0.38), "從研究主題到正式交易計畫單", size=15, color=INK, bold=True)
    add_step_list(slide, lx, Inches(2.70), col_w, Inches(4.1), [
        ("1. 接收研報匯入主題或手動建單", "從「報告與 Commentary」匯入的交易主題會自動出現於待處理區，亦可手動填寫商品、方向與目標條件。"),
        ("2. 檢視「已保存交易計畫」", "於下方清單統一管理所有擬執行策略，隨時編輯修正或標記優先順序。"),
        ("3. 執行確認與「批次匯入部位」", "交易成交後透過「執行確認」表單落實紀錄，或使用「批次匯入部位」一次同步多筆持倉至系統。"),
    ], size=10.8, gap=14)

    add_vline(slide, Inches(6.66), Inches(1.88), Inches(5.0), color=RULE, thickness_pt=0.75)

    # Right: 績效表現
    add_text(slide, rx, Inches(1.88), col_w, Inches(0.28), "MODULE 10  ·  績效表現 (POSITIONS)", size=9.5, color=CRIMSON, bold=True)
    add_text(slide, rx, Inches(2.18), col_w, Inches(0.38), "全方位損益歸因與部位分群監控", size=15, color=INK, bold=True)
    add_step_list(slide, rx, Inches(2.70), col_w, Inches(4.1), [
        ("1. 檢視「Bloomberg 部位損益」與總覽", "即時彙整當前帳上部位之市值與未實現/已實現損益表現，掌握整體風險敞口。"),
        ("2. 切換「Folder 持股與損益」", "依投資組合資料夾（Folder）分類檢視各子帳或策略群組之獨立績效。"),
        ("3. 部位分群管理與風險說明", "使用部位分群工具整理關聯部位（如曲線交易雙腳），並可點擊單一部位展開「部位說明」檢視進場初衷與風控邊界。"),
    ], size=10.8, gap=14)


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 13: `review` (每日複盤) & Full-Day Workflow Timeline
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_13_review_workflow(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "How to Use  ·  每日複盤 & 全日操作節奏", "13")

    add_text(slide, MARGIN_X, Inches(0.98), Inches(11.6), Inches(0.28), "MODULE 13  ·  每日複盤 (REVIEW) 與全日標準動線", size=9.5, color=CRIMSON, bold=True)
    add_text(slide, MARGIN_X, Inches(1.30), Inches(11.6), Inches(0.55), "盤後複盤操作方式與交易室每日四階段節奏", size=24, color=INK, bold=True)

    # Top concise instruction for 每日複盤
    add_hline(slide, MARGIN_X, Inches(1.98), CONTENT_W, color=INK, thickness_pt=1.0)
    add_text(slide, MARGIN_X, Inches(2.12), Inches(2.6), Inches(0.35), "「每日複盤」如何使用", size=12.5, color=CRIMSON, bold=True)
    add_text(
        slide, MARGIN_X + Inches(2.7), Inches(2.12), Inches(8.9), Inches(0.65),
        "於每日收盤後切換至「每日複盤」分頁，填寫當日市場關鍵驅動因子、執行檢討與明日觀察重點，點擊保存後自動歸檔至「已保存紀錄」清單，形成團隊長期可回溯的交易日誌。",
        size=10.5, color=INK, line_spacing=1.38,
    )

    # Horizontal Timeline Axis
    axis_y = Inches(4.55)
    add_hline(slide, MARGIN_X, axis_y, CONTENT_W, color=INK, thickness_pt=1.5)

    stages = [
        ("08:00", "盤前定調", "資料管理 · 總覽 · 快訊 · Funding", "確認來源核對完成與連線；掃描 Heatmap、隔夜快訊與六幣別資金鬆緊。", True),
        ("09:30", "研判與掃描", "國家地圖 · 國際政治 · 異常掃描", "下鑽七國央行路徑與政治風險；檢查每日異常跳動標的與商品反應。", False),
        ("11:30", "驗證與建單", "FX Swap · 回測 · 報告 · Trade Sheet", "試算 CIP/Basis、執行策略回測，並將研報主題一鍵匯入 Trade Sheet。", True),
        ("17:30", "檢討與沉澱", "績效表現 · 每日複盤", "核對 Bloomberg/Folder 損益歸因，於每日複盤保存當日交易檢討。", False),
    ]

    for i, (time_str, title, tabs, desc, above) in enumerate(stages):
        x = MARGIN_X + i * Inches(2.98)
        w = Inches(2.75)
        add_rect(slide, x, axis_y - Inches(0.08), Pt(2.5), Inches(0.16), CRIMSON)

        if above:
            add_text(slide, x, Inches(2.95), w, Inches(0.42), time_str, font_name=FONT_SERIF, size=22, color=CRIMSON, bold=True)
            add_text(slide, x, Inches(3.38), w, Inches(0.28), title, size=12.5, color=INK, bold=True)
            add_text(slide, x, Inches(3.66), w, Inches(0.24), tabs, size=8.8, color=SLATE, bold=True)
            add_text(slide, x, Inches(3.92), w, Inches(0.58), desc, size=9.5, color=SLATE, line_spacing=1.3)
        else:
            add_text(slide, x, Inches(4.72), w, Inches(0.42), time_str, font_name=FONT_SERIF, size=22, color=CRIMSON, bold=True)
            add_text(slide, x, Inches(5.15), w, Inches(0.28), title, size=12.5, color=INK, bold=True)
            add_text(slide, x, Inches(5.43), w, Inches(0.24), tabs, size=8.8, color=SLATE, bold=True)
            add_text(slide, x, Inches(5.69), w, Inches(0.85), desc, size=9.5, color=SLATE, line_spacing=1.3)


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 14: Closing — Minimalist Executive Sign-off
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_14_closing(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, INK)
    add_folio(slide, "Executive Summary", "14", dark=True)

    add_text(
        slide, MARGIN_X, Inches(1.55), Inches(10.8), Inches(1.4),
        "讓每一次利率與資金決策，\n都有據可查、有脈絡可循。",
        size=34, color=WHITE, bold=True, line_spacing=1.25,
    )
    add_rect(slide, MARGIN_X, Inches(3.35), Inches(1.8), Pt(3), CRIMSON)

    add_text(slide, MARGIN_X, Inches(3.72), Inches(9.5), Inches(0.45), "管理層與交易台導入成果總結", size=13, color=MUTED, bold=True)

    takeaways = [
        ("高透明度", "14 個分頁共用來源核對機制與斷線清除保護，杜絕過期資訊風險。"),
        ("高深度", "六幣別 Funding 與 11 個 FX Swap 子模組，將隱性資金成本顯性化。"),
        ("高執行力", "異常掃描、歷史回測、研報匯入至 Trade Sheet 與複盤，形成完整閉環。"),
    ]
    add_hline(slide, MARGIN_X, Inches(4.45), CONTENT_W, color=RULE_DARK, thickness_pt=0.75)
    for i, (k, v) in enumerate(takeaways):
        tx = MARGIN_X + i * Inches(4.0)
        add_text(slide, tx, Inches(4.70), Inches(3.6), Inches(0.35), k, size=14, color=WHITE, bold=True)
        add_text(slide, tx, Inches(5.12), Inches(3.6), Inches(0.95), v, size=10.8, color=MUTED, line_spacing=1.42)

    add_hline(slide, MARGIN_X, Inches(6.45), CONTENT_W, color=RULE_DARK, thickness_pt=0.75)
    add_text(
        slide, MARGIN_X, Inches(6.62), Inches(8.0), Inches(0.3),
        "SINOPAC RATES DESK  ·  AI RATES DASHBOARD EXECUTIVE GUIDE",
        size=9, color=MUTED,
    )


def create_executive_overview_ppt(output_path: str | Path | None = None) -> Path:
    """Generate the 14-slide Editorial-Design Executive Overview & User Guide PPTX."""
    prs = Presentation()
    prs.slide_width = SLIDE_W
    prs.slide_height = SLIDE_H

    build_slide_01_cover(prs)
    build_slide_02_thesis(prs)
    build_slide_03_data_controls(prs)
    build_slide_04_overview_brief(prs)
    build_slide_05_market_politics(prs)
    build_slide_06_products(prs)
    build_slide_07_funding(prs)
    build_slide_08_fx_liquidity(prs)
    build_slide_09_anomalies(prs)
    build_slide_10_backtest(prs)
    build_slide_11_reports(prs)
    build_slide_12_trades_positions(prs)
    build_slide_13_review_workflow(prs)
    build_slide_14_closing(prs)

    target = Path(output_path) if output_path else Path(DATA_DIR) / "AI_Rates_Dashboard_Executive_Overview.pptx"
    target.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(target))
    print(f"[SUCCESS] Executive Overview PPT generated: {target}")
    print(f"[INFO] Total slides: {len(prs.slides)}")
    print(f"[INFO] File size: {target.stat().st_size:,} bytes")
    return target


if __name__ == "__main__":
    create_executive_overview_ppt()
