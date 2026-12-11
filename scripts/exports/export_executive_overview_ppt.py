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
- Minimum Font Size: 14pt across ALL elements (executive readability standard)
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

# ── Strict Font System (Max 2 Families, Minimum 14pt) ────────────────────────
FONT_MAIN = "PingFang TC"
FONT_SERIF = "Georgia"
MIN_FONT_PT = 14

SLIDE_W = Inches(13.333)
SLIDE_H = Inches(7.5)
MARGIN_X = Inches(0.75)
CONTENT_W = Inches(11.833)  # 13.333 - 2 * 0.75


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
    size: float = 14,
    color: RGBColor = INK,
    bold: bool = False,
    italic: bool = False,
    align: PP_ALIGN = PP_ALIGN.LEFT,
    valign: MSO_ANCHOR = MSO_ANCHOR.TOP,
    line_spacing: float = 1.2,
):
    """Add a single-style text block enforcing >= 14pt font size."""
    enforced_size = max(size, MIN_FONT_PT)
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
    p.font.size = Pt(enforced_size)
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
    """Add multi-paragraph editorial text block enforcing >= 14pt font size."""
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
        p.line_spacing = item.get("line_spacing", 1.22)
        p.space_before = Pt(item.get("space_before", 0))
        p.space_after = Pt(item.get("space_after", 0))
        p.font.name = item.get("font_name", FONT_MAIN)
        p.font.size = Pt(max(item.get("size", 14), MIN_FONT_PT))
        p.font.bold = item.get("bold", False)
        p.font.italic = item.get("italic", False)
        p.font.color.rgb = item.get("color", INK)
    return tb


def add_folio(slide, section: str, page_num: str, dark: bool = False) -> None:
    """Add editorial top folio line with >= 14pt typography."""
    fg = MUTED if dark else SLATE
    rule_c = RULE_DARK if dark else RULE
    add_text(
        slide,
        MARGIN_X,
        Inches(0.30),
        Inches(9.5),
        Inches(0.32),
        f"SINOPAC RATES DESK  /  {section}",
        font_name=FONT_MAIN,
        size=14,
        color=fg,
        bold=True,
    )
    add_text(
        slide,
        Inches(10.8),
        Inches(0.30),
        Inches(1.783),
        Inches(0.32),
        page_num,
        font_name=FONT_SERIF,
        size=14,
        color=CRIMSON if not dark else WHITE,
        bold=True,
        align=PP_ALIGN.RIGHT,
    )
    add_hline(slide, MARGIN_X, Inches(0.70), CONTENT_W, color=rule_c, thickness_pt=0.75)


def add_step_list(slide, left, top, width, height, steps: list[tuple[str, str]], *, title_size: float = 15, body_size: float = 14, gap: float = 8):
    """Render numbered or labeled how-to steps cleanly without boxes."""
    items = []
    for idx, (label, detail) in enumerate(steps):
        items.append({"text": label, "size": title_size, "bold": True, "color": INK, "space_after": 2})
        items.append({
            "text": detail,
            "size": body_size,
            "color": SLATE,
            "space_after": gap if idx < len(steps) - 1 else 0,
            "line_spacing": 1.22,
        })
    return add_paragraphs(slide, left, top, width, height, items)


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 1: Cover — Asymmetric Dark Editorial Poster
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_01_cover(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, INK)

    add_text(
        slide, MARGIN_X, Inches(0.55), Inches(8.5), Inches(0.35),
        "SINOPAC COMMERCIAL BANK  ·  RATES & FX SWAP DESK",
        size=14, color=MUTED, bold=True,
    )
    add_text(
        slide, Inches(9.5), Inches(0.55), Inches(3.083), Inches(0.35),
        "EXECUTIVE GUIDE",
        font_name=FONT_SERIF, size=14, color=MUTED, align=PP_ALIGN.RIGHT,
    )
    add_hline(slide, MARGIN_X, Inches(1.02), CONTENT_W, color=RULE_DARK, thickness_pt=0.75)

    add_text(
        slide, MARGIN_X, Inches(1.55), Inches(11.0), Inches(0.95),
        "AI Rates Dashboard",
        font_name=FONT_SERIF, size=48, color=WHITE, bold=True, line_spacing=1.05,
    )
    add_text(
        slide, MARGIN_X, Inches(2.55), Inches(11.0), Inches(0.85),
        "全功能操作詳解與核心亮點",
        size=36, color=WHITE, bold=True, line_spacing=1.1,
    )
    add_rect(slide, MARGIN_X, Inches(3.58), Inches(1.8), Pt(3), CRIMSON)

    add_text(
        slide, MARGIN_X, Inches(3.90), Inches(10.5), Inches(1.1),
        "逐一拆解工作台 14 個實戰分頁的操作步驟、判讀指標與決策輸出，\n協助管理層與交易團隊快速掌握平台能力與核心亮點。",
        size=16, color=MUTED, line_spacing=1.4,
    )

    add_hline(slide, MARGIN_X, Inches(5.65), CONTENT_W, color=RULE_DARK, thickness_pt=0.75)
    footer_cols = [
        ("01  平台與治理", "全域控制與資料核實機制"),
        ("02  核心亮點", "Funding、FX Swap 與異常回測"),
        ("03  逐頁指南", "14 個功能分頁實戰操作"),
    ]
    for i, (head, desc) in enumerate(footer_cols):
        x = MARGIN_X + i * Inches(4.05)
        add_text(slide, x, Inches(5.88), Inches(3.8), Inches(0.35), head, size=15, color=WHITE, bold=True)
        add_text(slide, x, Inches(6.28), Inches(3.8), Inches(0.45), desc, size=14, color=MUTED)


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 2: Executive Thesis & Platform Scale — 40/60 Asymmetric Split
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_02_thesis(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "核心定位與平台規模", "02")

    lw = Inches(4.4)
    add_text(slide, MARGIN_X, Inches(1.00), lw, Inches(0.32), "平台核心價值", size=14, color=CRIMSON, bold=True)
    add_text(
        slide, MARGIN_X, Inches(1.40), lw, Inches(1.7),
        "從碎片化資訊\n到可稽核的\n交易決策閉環",
        size=28, color=INK, bold=True, line_spacing=1.18,
    )
    add_text(
        slide, MARGIN_X, Inches(3.30), lw, Inches(1.3),
        "將分散於 Bloomberg、券商報告、Excel 與筆記的流程，收斂為單一可追蹤的互動工作台。",
        size=14, color=SLATE, line_spacing=1.35,
    )

    add_hline(slide, MARGIN_X, Inches(4.85), lw, color=INK, thickness_pt=1.0)
    stats = [("14", "功能分頁"), ("11", "FX 子模組"), ("7 / 6", "國家 / 幣別")]
    for i, (num, label) in enumerate(stats):
        sx = MARGIN_X + i * Inches(1.50)
        add_text(slide, sx, Inches(5.05), Inches(1.45), Inches(0.65), num, font_name=FONT_SERIF, size=30, color=CRIMSON, bold=True)
        add_text(slide, sx, Inches(5.78), Inches(1.45), Inches(0.4), label, size=14, color=SLATE, bold=True)

    add_vline(slide, Inches(5.45), Inches(1.00), Inches(5.9), color=RULE, thickness_pt=0.75)

    rx = Inches(5.80)
    rw = Inches(6.783)
    bands = [
        (
            "01",
            "軌道 A｜利率交易與宏觀研究（頁 04–06, 09–11）",
            "涵蓋總覽、快訊、七國市場地圖、商品反應、異常掃描、回測與研報，支援利率方向性與曲線交易決策。",
        ),
        (
            "02",
            "軌道 B｜資金調度與 FX Swap 市場（頁 07–08 專章）",
            "獨立服務跨幣別資金調度需求：結合六幣別 Funding 成本與五幣對 FX Swap 定價、基差與 Turn 溢價管理。",
        ),
        (
            "03",
            "共通執行、複盤與資料治理（頁 03, 12–13）",
            "兩大市場共用 Trade Sheet、績效表現、每日複盤與資料管理核實底座，確保交易與調度皆有據可查。",
        ),
    ]
    for i, (idx_str, title, body) in enumerate(bands):
        by = Inches(1.05) + i * Inches(2.02)
        add_text(slide, rx, by, Inches(0.65), Inches(0.5), idx_str, font_name=FONT_SERIF, size=24, color=CRIMSON, bold=True)
        add_text(slide, rx + Inches(0.75), by + Inches(0.02), rw - Inches(0.75), Inches(0.38), title, size=16, color=INK, bold=True)
        add_text(slide, rx + Inches(0.75), by + Inches(0.48), rw - Inches(0.75), Inches(1.2), body, size=14, color=SLATE, line_spacing=1.35)
        if i < 2:
            add_hline(slide, rx, by + Inches(1.78), rw, color=RULE, thickness_pt=0.75)


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 3: Spotlight 01 & Data Management (`data` + Global Controls)
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_03_data_controls(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "Spotlight 01  ·  全域控制與資料管理", "03")

    panel_w = Inches(4.35)
    add_rect(slide, Inches(0), Inches(0), panel_w, SLIDE_H, INK)
    add_text(slide, MARGIN_X, Inches(0.38), Inches(3.2), Inches(0.32), "SPOTLIGHT 01", size=14, color=MUTED, bold=True)
    add_text(
        slide, MARGIN_X, Inches(1.15), Inches(3.25), Inches(1.25),
        "全域控制列\n與資料管理",
        size=30, color=WHITE, bold=True, line_spacing=1.18,
    )
    add_rect(slide, MARGIN_X, Inches(2.65), Inches(1.2), Pt(2.5), CRIMSON)
    add_text(
        slide, MARGIN_X, Inches(3.05), Inches(3.25), Inches(3.0),
        "所有頁面共用頂部狀態列與左側連線監控；連線異常時系統即刻清除舊畫面，杜絕誤用過期報價。",
        size=15, color=MUTED, line_spacing=1.42,
    )
    add_text(slide, MARGIN_X, Inches(6.60), Inches(3.2), Inches(0.35), "PAGE  03", font_name=FONT_SERIF, size=14, color=WHITE, bold=True)

    rx = Inches(4.80)
    rw = Inches(7.783)
    add_text(slide, rx, Inches(0.92), rw, Inches(0.35), "如何使用全域控制與「資料管理」分頁", size=15, color=CRIMSON, bold=True)

    controls = [
        (
            "1. 確認連線：左下角燈號與頂部控制列",
            "查看 Windows / Parallels 連線狀態；斷線時點擊「重新連線本機服務」或「重新連線 Bloomberg」。",
        ),
        (
            "2. 來源核對徽章：Header 右側狀態標籤",
            "確認顯示「來源核對完成」；懸停標籤可檢視待核對觀測值與央行發言數量。",
        ),
        (
            "3. 一鍵增量刷新：「更新數據」與「更新券報」",
            "點擊頂部按鈕執行增量更新並顯示即時進度，完成後自動重載已核實資料。",
        ),
        (
            "4. 深度稽核：「資料管理」分頁",
            "切換至此分頁可檢視來源連線狀態、完整查核清單與各資料表品質報告。",
        ),
    ]
    cy = Inches(1.42)
    for idx, (head, desc) in enumerate(controls):
        add_hline(slide, rx, cy, rw, color=INK if idx == 0 else RULE, thickness_pt=1.0 if idx == 0 else 0.75)
        add_text(slide, rx, cy + Inches(0.14), rw, Inches(0.35), head, size=15, color=INK, bold=True)
        add_text(slide, rx, cy + Inches(0.54), rw, Inches(0.75), desc, size=14, color=SLATE, line_spacing=1.28)
        cy += Inches(1.42)


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 4: `overview` (總覽) & `market-brief` (每日市場快訊)
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_04_overview_brief(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "操作指南  ·  總覽與每日市場快訊", "04")

    add_text(slide, MARGIN_X, Inches(0.92), CONTENT_W, Inches(0.55), "盤前第一站：「總覽」與「每日市場快訊」", size=26, color=INK, bold=True)
    add_hline(slide, MARGIN_X, Inches(1.58), CONTENT_W, color=INK, thickness_pt=1.0)

    col_w = Inches(5.55)
    lx = MARGIN_X
    rx = Inches(7.033)

    add_text(slide, lx, Inches(1.78), col_w, Inches(0.32), "總覽 (OVERVIEW)", size=14, color=CRIMSON, bold=True)
    add_text(slide, lx, Inches(2.12), col_w, Inches(0.38), "掌握今日更新與宏觀熱力圖", size=17, color=INK, bold=True)
    add_step_list(slide, lx, Inches(2.65), col_w, Inches(4.3), [
        ("1. 檢視「今日更新」", "確認當日最新官方經濟數據與央行公告摘要。"),
        ("2. 切換類別與 Policy Heatmap", "切換經濟數據分類或切至熱力圖，比較七國政策冷暖。"),
        ("3. 點擊熱力圖格位下鑽", "點擊任一國家或類別展開歷史序列；點「顯示所有國家」還原。"),
    ], title_size=15, body_size=14, gap=14)

    add_vline(slide, Inches(6.66), Inches(1.78), Inches(5.15), color=RULE, thickness_pt=0.75)

    add_text(slide, rx, Inches(1.78), col_w, Inches(0.32), "每日市場快訊 (MARKET BRIEF)", size=14, color=CRIMSON, bold=True)
    add_text(slide, rx, Inches(2.12), col_w, Inches(0.38), "跨市場新聞篩選與反應追蹤", size=17, color=INK, bold=True)
    add_step_list(slide, rx, Inches(2.65), col_w, Inches(4.3), [
        ("1. 設定截至日期與查詢期間", "選擇欲回看之截止日與天數，確認來源更新狀態。"),
        ("2. 切換「快訊市場分類」", "先閱讀跨市場與個別市場新聞總結，掌握主軸敘事。"),
        ("3. 來源與主題雙重篩選", "篩選特定來源或影響主題，並可一鍵導向「商品反應」。"),
    ], title_size=15, body_size=14, gap=14)


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 5: `market` (國家市場地圖) & `international` (國際政治與互動)
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_05_market_politics(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "操作指南  ·  國家市場地圖與國際政治", "05")

    lw = Inches(4.05)
    add_text(slide, MARGIN_X, Inches(0.95), lw, Inches(0.32), "國家地圖 & 國際政治", size=14, color=CRIMSON, bold=True)
    add_text(slide, MARGIN_X, Inches(1.32), lw, Inches(0.95), "七國深潛地圖與\n跨國政治互動", size=24, color=INK, bold=True, line_spacing=1.18)

    add_hline(slide, MARGIN_X, Inches(2.48), lw, color=INK, thickness_pt=1.0)
    add_step_list(slide, MARGIN_X, Inches(2.70), lw, Inches(4.2), [
        ("1. 選定目標國家", "切換 美國(US)、英國(UK)、歐元區(EA)、德、法、義、西。"),
        ("2. 切換 9 大子分頁", "依右側清單檢視宏觀、央行、財政與政治風險。"),
        ("3. 搭配「國際政治與互動」", "遇關稅、選舉或外交事件時，切換檢視跨國風險傳導。"),
    ], title_size=15, body_size=14, gap=12)

    add_vline(slide, Inches(5.10), Inches(0.95), Inches(6.05), color=RULE, thickness_pt=0.75)

    rx = Inches(5.40)
    rw = Inches(7.183)
    add_text(slide, rx, Inches(0.95), rw, Inches(0.32), "「國家市場地圖」九大子分頁用法", size=15, color=CRIMSON, bold=True)
    add_hline(slide, rx, Inches(1.35), rw, color=INK, thickness_pt=1.0)

    subtabs = [
        ("總覽", "檢視該國最新數據與專屬熱力圖"),
        ("Macro", "追蹤通膨、就業、PMI 等核心序列"),
        ("央行", "查閱官員立場、投票與決議摘要"),
        ("央行預測路徑", "比對市場定價與官方利率路徑預測"),
        ("Rates 與財政", "檢視殖利率曲線、赤字與發債供給"),
        ("區域與產業", "下鑽核心產業景氣與區域差異"),
        ("政治風險地圖", "檢視內閣穩定度與選舉時間軸"),
        ("能源風險", "追蹤天然氣、電力對通膨之傳導"),
        ("Calendar", "掌握關鍵數據發布與央行會議時程"),
    ]
    sy = Inches(1.48)
    for idx, (tab_name, tab_desc) in enumerate(subtabs):
        add_text(slide, rx, sy, Inches(1.85), Inches(0.35), tab_name, size=14, color=INK, bold=True)
        add_text(slide, rx + Inches(1.92), sy, rw - Inches(1.92), Inches(0.35), tab_desc, size=14, color=SLATE)
        sy += Inches(0.62)
        if idx < len(subtabs) - 1:
            add_hline(slide, rx, sy - Inches(0.14), rw, color=RULE, thickness_pt=0.5)


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 6: `products` (商品反應) — 3-Stage Horizontal Flow on Baseline
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_06_products(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "操作指南  ·  商品反應 (Products)", "06")

    add_text(slide, MARGIN_X, Inches(0.95), CONTENT_W, Inches(0.32), "商品反應 (PRODUCT REACTIONS)", size=14, color=CRIMSON, bold=True)
    add_text(slide, MARGIN_X, Inches(1.32), CONTENT_W, Inches(0.55), "從事件行情反應一鍵聯動 FX Swap 深度研究", size=26, color=INK, bold=True)
    add_text(
        slide, MARGIN_X, Inches(1.98), CONTENT_W, Inches(0.45),
        "將公債利率、外匯即期與 FX Swap 遠期點並陳，事件發生當下即可快速定位定價異動。",
        size=14, color=SLATE,
    )

    add_hline(slide, MARGIN_X, Inches(2.58), CONTENT_W, color=INK, thickness_pt=1.0)

    stages = [
        (
            "STEP 01",
            "檢視「商品行情與反應」",
            "觀察主要利率期貨、公債殖利率與匯率在最新事件窗口的漲跌幅，快速篩出反應最劇烈的標的。",
        ),
        (
            "STEP 02",
            "核對「FX Swap 遠期點」",
            "於同頁檢視主要貨幣對之換匯遠期點數變化，判斷資金面是否同步出現跨幣別擠壓。",
        ),
        (
            "STEP 03",
            "一鍵跳轉 FX Swap 流動性",
            "點擊貨幣對旁之聯動按鈕，自動帶入 EUR/USD 或 GBP/USD 至「FX Swap 流動性」進行定價試算。",
        ),
    ]

    for i, (step_code, title, desc) in enumerate(stages):
        sx = MARGIN_X + i * Inches(4.05)
        sw = Inches(3.72)
        add_text(slide, sx, Inches(2.88), sw, Inches(0.35), step_code, font_name=FONT_SERIF, size=15, color=CRIMSON, bold=True)
        add_text(slide, sx, Inches(3.28), sw, Inches(0.42), title, size=16, color=INK, bold=True)
        add_hline(slide, sx, Inches(3.82), sw, color=RULE, thickness_pt=0.75)
        add_text(slide, sx, Inches(4.02), sw, Inches(2.1), desc, size=14, color=SLATE, line_spacing=1.38)

    add_hline(slide, MARGIN_X, Inches(6.25), CONTENT_W, color=RULE, thickness_pt=0.75)
    add_text(
        slide, MARGIN_X, Inches(6.45), CONTENT_W, Inches(0.45),
        "使用提示：先於「每日市場快訊」掌握事件，再進「商品反應」驗證價格是否已充分定價。",
        size=14, color=INK, bold=True,
    )


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 7: Spotlight 02 — `funding` (Funding Dashboard)
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_07_funding(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "資金調度市場專章  ·  Funding Dashboard", "07")

    lw = Inches(7.15)
    add_text(slide, MARGIN_X, Inches(0.95), lw, Inches(0.32), "資金調度市場專章 (1/2)  ·  XCCY GLOBAL FUNDING", size=14, color=CRIMSON, bold=True)
    add_text(slide, MARGIN_X, Inches(1.32), lw, Inches(0.55), "六幣別資金成本與流動性監控面板", size=26, color=INK, bold=True)

    table_top = Inches(2.10)
    add_hline(slide, MARGIN_X, table_top, lw, color=INK, thickness_pt=1.0)
    add_text(slide, MARGIN_X, table_top + Inches(0.10), Inches(0.95), Inches(0.32), "幣別", size=14, color=SLATE, bold=True)
    add_text(slide, MARGIN_X + Inches(1.05), table_top + Inches(0.10), Inches(2.65), Inches(0.32), "核心指標範例", size=14, color=SLATE, bold=True)
    add_text(slide, MARGIN_X + Inches(3.80), table_top + Inches(0.10), Inches(3.35), Inches(0.32), "資金調度判讀重點", size=14, color=SLATE, bold=True)
    add_hline(slide, MARGIN_X, table_top + Inches(0.48), lw, color=RULE, thickness_pt=0.75)

    ccy_rows = [
        ("USD", "SOFR、Reserves、RRP", "美元準備金水位與回購利率"),
        ("EUR", "ESTR、ECB 流動性", "歐元過剩流動性回收節奏"),
        ("JPY", "TONAR、日銀供給", "日圓拆借成本與政策正常化"),
        ("CAD", "CORRA、加幣拆借", "北美跨幣別融資利差變化"),
        ("GBP", "SONIA、BOE 工具", "英鎊短期資金市場鬆緊度"),
        ("CHF", "SARON、瑞郎水位", "避險資金流入對拆借影響"),
    ]
    ry = table_top + Inches(0.62)
    for idx, (ccy, metric, note) in enumerate(ccy_rows):
        add_text(slide, MARGIN_X, ry, Inches(0.95), Inches(0.35), ccy, font_name=FONT_SERIF, size=15, color=CRIMSON, bold=True)
        add_text(slide, MARGIN_X + Inches(1.05), ry, Inches(2.65), Inches(0.35), metric, size=14, color=INK, bold=True)
        add_text(slide, MARGIN_X + Inches(3.80), ry, Inches(3.35), Inches(0.35), note, size=14, color=SLATE)
        ry += Inches(0.68)
        if idx < len(ccy_rows) - 1:
            add_hline(slide, MARGIN_X, ry - Inches(0.16), lw, color=RULE, thickness_pt=0.5)

    add_vline(slide, Inches(8.18), Inches(0.95), Inches(6.05), color=RULE, thickness_pt=0.75)
    rx = Inches(8.48)
    rw = Inches(4.103)
    add_text(slide, rx, Inches(1.00), rw, Inches(0.35), "資金調度操作步驟", size=16, color=INK, bold=True)
    add_step_list(slide, rx, Inches(1.52), rw, Inches(5.3), [
        ("1. 點擊六幣別摘要磚或 ALL", "預設瀏覽六幣別資金水位；點擊任一幣別或選單，聚焦單一幣別明細。"),
        ("2. 關鍵字即時搜尋指標", "輸入 SOFR、reserves 或 STRBTAA，快速定位特定貨幣市場基準。"),
        ("3. 評估跨幣別融資成本", "比對各幣別拆借鬆緊，作為 FX Swap 換匯調度與季底備資依據。"),
    ], title_size=15, body_size=14, gap=14)


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 8: 資金調度市場專章 (2/2) — `fx-liquidity` (FX Swap 流動性 · 11 Sub-tabs)
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_08_fx_liquidity(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "資金調度市場專章  ·  FX Swap 流動性 (11 子分頁)", "08")

    add_text(slide, MARGIN_X, Inches(0.90), CONTENT_W, Inches(0.30), "資金調度市場專章 (2/2)  ·  FX SWAP 流動性 · 換匯與基差管理", size=14, color=CRIMSON, bold=True)
    add_text(slide, MARGIN_X, Inches(1.24), CONTENT_W, Inches(0.50), "專為資金調度設計的 11 個子分頁：定價、基差、Turn 與晨會輸出", size=24, color=INK, bold=True)

    add_hline(slide, MARGIN_X, Inches(1.88), CONTENT_W, color=INK, thickness_pt=1.0)
    add_hline(slide, MARGIN_X, Inches(4.45), CONTENT_W, color=RULE, thickness_pt=0.75)
    add_vline(slide, Inches(6.66), Inches(1.88), Inches(5.15), color=RULE, thickness_pt=0.75)

    quads = [
        (
            MARGIN_X, Inches(2.02), Inches(5.65),
            "01  結構框架與季節性（Tabs 1–3）",
            [
                "• 五幣對總覽：切換比較各貨幣對核心差異。",
                "• XCCY 資金框架：檢視結構性供需與央行影響。",
                "• 2027 季節性：提前掌握跨年與季底 Turn 規律。",
            ],
        ),
        (
            Inches(6.95), Inches(2.02), Inches(5.63),
            "02  定價公式與基差反推（Tabs 5–7）",
            [
                "• CIP 定價試算：統一定價公式與 90 天期案例。",
                "• Local Funding Basis：選 Basis 天期反推基差。",
                "• Turn Premium：拆解跨年溢價，避免年化誤判。",
            ],
        ),
        (
            MARGIN_X, Inches(4.60), Inches(5.65),
            "03  每日監控與回測（Tabs 4, 8, 10–11）",
            [
                "• 每日監控 · 情境診斷：核對指標並執行情境按鈕。",
                "• 策略 / AUD Flow 回測：驗證政策與發債衝擊。",
                "• Kangaroo Calendar：追蹤澳幣債券發行時程。",
            ],
        ),
        (
            Inches(6.95), Inches(4.60), Inches(5.63),
            "04  晨會輸出與 RFQ 紀錄（Tab 9）",
            [
                "• 90 秒晨會摘要模板：一鍵帶入結構並於編輯區微調。",
                "• 逐筆 RFQ 欄位指引：標準化紀錄市場報價。",
                "• 一鍵複製 / 清除：直接貼入晨會群組或報告。",
            ],
        ),
    ]

    for qx, qy, qw, qtitle, qitems in quads:
        add_text(slide, qx, qy, qw, Inches(0.36), qtitle, size=16, color=CRIMSON, bold=True)
        items_fmt = [
            {"text": line, "size": 14, "color": INK if idx == 0 else SLATE, "space_after": 6, "line_spacing": 1.25}
            for idx, line in enumerate(qitems)
        ]
        add_paragraphs(slide, qx, qy + Inches(0.45), qw, Inches(1.9), items_fmt)


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 9: Spotlight 03 — `daily-anomalies` (每日異常掃描)
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_09_anomalies(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "Spotlight 03  ·  每日異常掃描", "09")

    add_text(slide, MARGIN_X, Inches(0.90), Inches(1.6), Inches(1.25), "03", font_name=FONT_SERIF, size=66, color=CRIMSON, bold=True, line_spacing=0.95)
    add_text(slide, Inches(2.40), Inches(1.02), Inches(10.0), Inches(0.32), "每日跳動範圍異常掃描 (DAILY ANOMALIES)", size=14, color=SLATE, bold=True)
    add_text(slide, Inches(2.40), Inches(1.36), Inches(10.0), Inches(0.55), "四步驟系統化捕捉跨市場統計異常跳動", size=26, color=INK, bold=True)
    add_text(
        slide, Inches(2.40), Inches(1.98), Inches(10.0), Inches(0.45),
        "自動比對「掃描日變動」與「過去正常日變動均值」，避免人工盯盤遺漏尾端異動。",
        size=14, color=SLATE,
    )

    add_hline(slide, MARGIN_X, Inches(2.60), CONTENT_W, color=INK, thickness_pt=1.0)

    steps = [
        ("01", "設定掃描參數", "設定「掃描日期」、基準日變動筆數與「平均日跳動倍數」門檻（如 2.0x）。"),
        ("02", "多維度篩選", "輸入商品或 BBG 代碼搜尋，並依國家、商品類別與異常結果篩選。"),
        ("03", "檢視異常清單", "查看當日跳動幅度、正常均值與倍數比，優先聚焦高倍數異動。"),
        ("04", "展開走勢圖", "點擊異常商品展開「正常變動 vs. 掃描日」比較圖與明細。"),
    ]
    for i, (num, title, desc) in enumerate(steps):
        sx = MARGIN_X + i * Inches(3.02)
        sw = Inches(2.74)
        if i > 0:
            add_vline(slide, sx - Inches(0.14), Inches(2.85), Inches(4.0), color=RULE, thickness_pt=0.75)
        add_text(slide, sx, Inches(2.90), sw, Inches(0.45), num, font_name=FONT_SERIF, size=24, color=CRIMSON, bold=True)
        add_text(slide, sx, Inches(3.42), sw, Inches(0.38), title, size=16, color=INK, bold=True)
        add_hline(slide, sx, Inches(3.88), Inches(0.9), color=INK, thickness_pt=1.0)
        add_text(slide, sx, Inches(4.08), sw, Inches(2.7), desc, size=14, color=SLATE, line_spacing=1.38)


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 10: Spotlight 03 — `backtest` (回測與機會)
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_10_backtest(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "Spotlight 03  ·  回測與機會 (Backtest)", "10")

    lw = Inches(4.35)
    add_text(slide, MARGIN_X, Inches(1.00), lw, Inches(0.32), "回測與機會", size=14, color=CRIMSON, bold=True)
    add_text(
        slide, MARGIN_X, Inches(1.38), lw, Inches(1.4),
        "先以歷史數據驗證\n策略勝率與損益結構",
        size=25, color=INK, bold=True, line_spacing=1.2,
    )
    add_text(
        slide, MARGIN_X, Inches(2.90), lw, Inches(2.0),
        "透過標準化策略選單與雙重損益口徑檢視，主管審核交易提案時能直接看見歷史回測數據與本金表現。",
        size=14, color=SLATE, line_spacing=1.42,
    )
    add_hline(slide, MARGIN_X, Inches(5.15), lw, color=INK, thickness_pt=1.0)
    add_text(
        slide, MARGIN_X, Inches(5.35), lw, Inches(1.3),
        "適用場景：\n• 晨會提出新策略前的勝率佐證\n• 比較同策略在不同國家之差異",
        size=14, color=INK, line_spacing=1.38,
    )

    add_vline(slide, Inches(5.45), Inches(1.00), Inches(5.95), color=RULE, thickness_pt=0.75)

    rx = Inches(5.80)
    rw = Inches(6.783)
    add_text(slide, rx, Inches(1.00), rw, Inches(0.35), "四步驟執行策略回測與判讀", size=15, color=CRIMSON, bold=True)

    bt_steps = [
        ("01  鎖定標的：商品類別 → 國家 → 商品", "於控制列依序選擇資產類別、目標國家與具體交易商品。"),
        ("02  選定策略模型：策略下拉選單", "選擇欲驗證的策略模型，系統自動載入歷史區間執行回測。"),
        ("03  切換「回測損益口徑」", "切換基點或金額等損益口徑，檢視累積報酬、勝率與最大回撤。"),
        ("04  檢視「下方本金回測內容」", "展開逐筆模擬進出場紀錄與本金佔用表現，確認安全邊際。"),
    ]
    by = Inches(1.52)
    for idx, (head, desc) in enumerate(bt_steps):
        add_hline(slide, rx, by, rw, color=INK if idx == 0 else RULE, thickness_pt=1.0 if idx == 0 else 0.75)
        add_text(slide, rx, by + Inches(0.14), rw, Inches(0.35), head, size=15, color=INK, bold=True)
        add_text(slide, rx, by + Inches(0.54), rw, Inches(0.68), desc, size=14, color=SLATE, line_spacing=1.28)
        by += Inches(1.38)


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 11: `reports` (報告與 Commentary) — Staggered 3-Tier Editorial Flow
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_11_reports(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "操作指南  ·  報告與 Commentary", "11")

    add_text(slide, MARGIN_X, Inches(0.92), CONTENT_W, Inches(0.32), "RESEARCH LIBRARY & COMMENTARY", size=14, color=CRIMSON, bold=True)
    add_text(slide, MARGIN_X, Inches(1.28), CONTENT_W, Inches(0.55), "將券商研報轉化為可追蹤、可下單的交易主題", size=25, color=INK, bold=True)

    tiers = [
        (
            "01",
            "更新與檢索券報",
            MARGIN_X,
            Inches(2.15),
            "一鍵歸檔與分類瀏覽",
            [
                "點「更新券報」同步 Barclays、JPM 等報告。",
                "依日報/週報頻率與地區、資產標籤過濾。",
            ],
        ),
        (
            "02",
            "三段式 Commentary",
            Inches(4.82),
            Inches(2.90),
            "提煉可驗證的研究邏輯",
            [
                "事實預測：記錄核心事實與主張。",
                "市場含意：標記政策與曲線影響。",
                "驗證條件：寫明觸發與更新條件。",
            ],
        ),
        (
            "03",
            "匯入 Trade Sheet",
            Inches(8.88),
            Inches(3.65),
            "觀點無縫銜接交易執行",
            [
                "勾選「選取交易主題」核取方塊。",
                "一鍵匯入 Trade Sheet 成為待審核交易計畫。",
            ],
        ),
    ]

    for num, title, x, y, sub, bullets in tiers:
        w = Inches(3.70)
        add_text(slide, x, y, Inches(0.80), Inches(0.55), num, font_name=FONT_SERIF, size=28, color=CRIMSON, bold=True)
        add_text(slide, x + Inches(0.70), y + Inches(0.08), w - Inches(0.70), Inches(0.38), title, size=16, color=INK, bold=True)
        add_hline(slide, x, y + Inches(0.56), w, color=INK, thickness_pt=1.0)
        add_text(slide, x, y + Inches(0.70), w, Inches(0.32), sub, size=14, color=INK, bold=True)
        add_paragraphs(
            slide, x, y + Inches(1.08), w, Inches(2.3),
            [{"text": f"— {b}", "size": 14, "color": SLATE, "space_after": 6, "line_spacing": 1.25} for b in bullets],
        )


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 12: `trades` (Trade Sheet) & `positions` (績效表現)
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_12_trades_positions(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "操作指南  ·  Trade Sheet & 績效表現", "12")

    add_text(slide, MARGIN_X, Inches(0.92), CONTENT_W, Inches(0.55), "交易執行與風險監控：「Trade Sheet」與「績效表現」", size=24, color=INK, bold=True)
    add_hline(slide, MARGIN_X, Inches(1.58), CONTENT_W, color=INK, thickness_pt=1.0)

    col_w = Inches(5.55)
    lx = MARGIN_X
    rx = Inches(7.033)

    add_text(slide, lx, Inches(1.78), col_w, Inches(0.32), "TRADE SHEET (TRADES)", size=14, color=CRIMSON, bold=True)
    add_text(slide, lx, Inches(2.12), col_w, Inches(0.38), "從研究主題到正式交易計畫單", size=17, color=INK, bold=True)
    add_step_list(slide, lx, Inches(2.65), col_w, Inches(4.3), [
        ("1. 接收研報主題或手動建單", "匯入的研報主題自動進入待處理區，亦可手動填寫標的與條件。"),
        ("2. 管理「已保存交易計畫」", "於下方清單統一追蹤擬執行策略，隨時編輯修正或調整順序。"),
        ("3. 執行確認與「批次匯入部位」", "成交後填寫執行確認表單，或使用批次匯入一次同步多筆持倉。"),
    ], title_size=15, body_size=14, gap=14)

    add_vline(slide, Inches(6.66), Inches(1.78), Inches(5.15), color=RULE, thickness_pt=0.75)

    add_text(slide, rx, Inches(1.78), col_w, Inches(0.32), "績效表現 (POSITIONS)", size=14, color=CRIMSON, bold=True)
    add_text(slide, rx, Inches(2.12), col_w, Inches(0.38), "損益歸因與部位分群監控", size=17, color=INK, bold=True)
    add_step_list(slide, rx, Inches(2.65), col_w, Inches(4.3), [
        ("1. 檢視「Bloomberg 部位損益」", "即時彙整帳上部位市值與未實現/已實現損益，掌握風險敞口。"),
        ("2. 切換「Folder 持股與損益」", "依投資組合資料夾分類檢視各策略群組之獨立績效表現。"),
        ("3. 部位分群與「部位說明」", "整理關聯部位（如曲線雙腳），點擊即可展開進場初衷與風控邊界。"),
    ], title_size=15, body_size=14, gap=14)


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 13: `review` (每日複盤) & Full-Day Workflow Timeline
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_13_review_workflow(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "操作指南  ·  每日複盤 & 全日作業節奏", "13")

    add_text(slide, MARGIN_X, Inches(0.90), CONTENT_W, Inches(0.30), "每日複盤 (REVIEW) 與全日標準動線", size=14, color=CRIMSON, bold=True)
    add_text(slide, MARGIN_X, Inches(1.22), CONTENT_W, Inches(0.50), "盤後複盤操作方式與交易室每日四階段節奏", size=24, color=INK, bold=True)

    add_hline(slide, MARGIN_X, Inches(1.85), CONTENT_W, color=INK, thickness_pt=1.0)
    add_text(slide, MARGIN_X, Inches(1.98), Inches(2.5), Inches(0.35), "「每日複盤」用法", size=15, color=CRIMSON, bold=True)
    add_text(
        slide, MARGIN_X + Inches(2.55), Inches(1.98), Inches(9.28), Inches(0.65),
        "收盤後於「每日複盤」填寫市場關鍵驅動因子、執行檢討與明日觀察重點，保存後自動歸檔至「已保存紀錄」形成長期交易日誌。",
        size=14, color=INK, line_spacing=1.28,
    )

    axis_y = Inches(4.65)
    add_hline(slide, MARGIN_X, axis_y, CONTENT_W, color=INK, thickness_pt=1.5)

    stages = [
        ("08:00", "盤前定調", "資料管理 · 總覽 · 快訊 · Funding", "確認核對與連線；分別掃描利率熱力圖與六幣別資金水位。", True),
        ("09:30", "研判掃描", "國家地圖 · 國際政治 · 異常掃描", "利率組下鑽七國央行與異常跳動，掌握市場定價錯位。", False),
        ("11:30", "調度與建單", "FX Swap · 回測 · 報告 · Trade", "資金組試算 CIP/Basis 與 Turn；利率組回測並匯入 Trade Sheet。", True),
        ("17:30", "檢討沉澱", "績效表現 · 每日複盤", "核對部位損益歸因，於每日複盤保存當日檢討紀錄。", False),
    ]

    for i, (time_str, title, tabs, desc, above) in enumerate(stages):
        x = MARGIN_X + i * Inches(3.02)
        w = Inches(2.78)
        add_rect(slide, x, axis_y - Inches(0.08), Pt(2.5), Inches(0.16), CRIMSON)

        if above:
            add_text(slide, x, Inches(2.80), w, Inches(0.42), time_str, font_name=FONT_SERIF, size=22, color=CRIMSON, bold=True)
            add_text(slide, x, Inches(3.22), w, Inches(0.30), title, size=15, color=INK, bold=True)
            add_text(slide, x, Inches(3.52), w, Inches(0.28), tabs, size=14, color=SLATE, bold=True)
            add_text(slide, x, Inches(3.84), w, Inches(0.75), desc, size=14, color=SLATE, line_spacing=1.2)
        else:
            add_text(slide, x, Inches(4.82), w, Inches(0.42), time_str, font_name=FONT_SERIF, size=22, color=CRIMSON, bold=True)
            add_text(slide, x, Inches(5.24), w, Inches(0.30), title, size=15, color=INK, bold=True)
            add_text(slide, x, Inches(5.54), w, Inches(0.28), tabs, size=14, color=SLATE, bold=True)
            add_text(slide, x, Inches(5.86), w, Inches(1.10), desc, size=14, color=SLATE, line_spacing=1.2)


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 14: Closing — Minimalist Executive Sign-off
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_14_closing(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, INK)
    add_folio(slide, "總結與核心價值", "14", dark=True)

    add_text(
        slide, MARGIN_X, Inches(1.40), Inches(11.2), Inches(1.4),
        "讓每一次利率與資金決策，\n都有據可查、有脈絡可循。",
        size=34, color=WHITE, bold=True, line_spacing=1.25,
    )
    add_rect(slide, MARGIN_X, Inches(3.15), Inches(1.8), Pt(3), CRIMSON)

    add_text(slide, MARGIN_X, Inches(3.52), Inches(9.5), Inches(0.42), "管理層與交易台導入成果總結", size=15, color=MUTED, bold=True)

    takeaways = [
        ("利率決策閉環", "宏觀、異常掃描、回測、研報匯入至 Trade Sheet 與複盤。"),
        ("資金調度專章", "六幣別 Funding 與 11 個 FX Swap 模組管理換匯與基差成本。"),
        ("高透明治理", "14 個分頁共用來源核對與斷線清除保護，杜絕過期風險。"),
    ]
    add_hline(slide, MARGIN_X, Inches(4.25), CONTENT_W, color=RULE_DARK, thickness_pt=0.75)
    for i, (k, v) in enumerate(takeaways):
        tx = MARGIN_X + i * Inches(4.05)
        add_text(slide, tx, Inches(4.52), Inches(3.75), Inches(0.38), k, size=16, color=WHITE, bold=True)
        add_text(slide, tx, Inches(4.98), Inches(3.75), Inches(1.15), v, size=14, color=MUTED, line_spacing=1.35)

    add_hline(slide, MARGIN_X, Inches(6.42), CONTENT_W, color=RULE_DARK, thickness_pt=0.75)
    add_text(
        slide, MARGIN_X, Inches(6.60), Inches(9.0), Inches(0.35),
        "SINOPAC RATES DESK  ·  AI RATES DASHBOARD EXECUTIVE GUIDE",
        size=14, color=MUTED,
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
