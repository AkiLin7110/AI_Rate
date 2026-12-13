#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AI Rates Dashboard — Executive Overview & Detailed User Guide PPTX Generator
Target Audience: Management / Head of Desk
Focus: Up-to-date 18-Module Dashboard Guide, Dual-Track Architecture (Rates vs Funding/FX Swap),
       Live Dashboard Screenshots, and Key Spotlights.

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

SHOTS_DIR = Path(DATA_DIR) / "ppt_screenshots"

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


def add_screenshot(slide, filename: str, left, top, width, *, border_color: RGBColor = RULE) -> None:
    """Embed a live dashboard screenshot with a sharp 0.5pt editorial hairline frame."""
    img_path = SHOTS_DIR / filename
    if not img_path.exists():
        return
    pic = slide.shapes.add_picture(str(img_path), left, top, width=width)
    pic.line.color.rgb = border_color
    pic.line.width = Pt(0.75)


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
    """Add editorial top folio line with >= 14pt typography and p.X format."""
    fg = MUTED if dark else SLATE
    rule_c = RULE_DARK if dark else RULE
    add_text(
        slide,
        MARGIN_X,
        Inches(0.28),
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
        Inches(0.28),
        Inches(1.783),
        Inches(0.32),
        page_num,
        font_name=FONT_SERIF,
        size=14,
        color=CRIMSON if not dark else WHITE,
        bold=True,
        align=PP_ALIGN.RIGHT,
    )
    add_hline(slide, MARGIN_X, Inches(0.66), CONTENT_W, color=rule_c, thickness_pt=0.75)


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
            "line_spacing": 1.2,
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
        slide, MARGIN_X, Inches(3.90), Inches(10.8), Inches(1.1),
        "完整涵蓋工作台五大分區、18 個實戰分頁之畫面截圖、操作步驟與決策輸出，\n區分「利率方向性交易」與「FX Swap 資金調度」雙軌架構。",
        size=16, color=MUTED, line_spacing=1.4,
    )

    add_hline(slide, MARGIN_X, Inches(5.65), CONTENT_W, color=RULE_DARK, thickness_pt=0.75)
    footer_cols = [
        ("01  平台與治理", "全域控制、連線診斷與資料核實"),
        ("02  雙軌市場", "資金調度專章 × Market Info 10 分頁"),
        ("03  交易日常", "Carry 試算、Murex 帳本與複盤"),
    ]
    for i, (head, desc) in enumerate(footer_cols):
        x = MARGIN_X + i * Inches(4.05)
        add_text(slide, x, Inches(5.88), Inches(3.8), Inches(0.35), head, size=15, color=WHITE, bold=True)
        add_text(slide, x, Inches(6.28), Inches(3.8), Inches(0.45), desc, size=14, color=MUTED)


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 2: Executive Thesis & 5-Section Architecture — 40/60 Asymmetric Split
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_02_thesis(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "核心定位與五大導覽架構", "p.2")

    lw = Inches(4.4)
    add_text(slide, MARGIN_X, Inches(0.95), lw, Inches(0.32), "平台核心架構", size=14, color=CRIMSON, bold=True)
    add_text(
        slide, MARGIN_X, Inches(1.35), lw, Inches(1.7),
        "五大導覽分區\n串聯研究、調度\n與交易執行閉環",
        size=28, color=INK, bold=True, line_spacing=1.18,
    )
    add_text(
        slide, MARGIN_X, Inches(3.28), lw, Inches(1.3),
        "側欄依業務屬性切分為「總覽、資金調度、Market Info、Trader Daily 與資料管理」，讓各組各司其職。",
        size=14, color=SLATE, line_spacing=1.35,
    )

    add_hline(slide, MARGIN_X, Inches(4.82), lw, color=INK, thickness_pt=1.0)
    stats = [("18", "實戰分頁"), ("145", "追蹤商品"), ("7 / 6", "國家 / 幣別")]
    for i, (num, label) in enumerate(stats):
        sx = MARGIN_X + i * Inches(1.50)
        add_text(slide, sx, Inches(5.02), Inches(1.45), Inches(0.65), num, font_name=FONT_SERIF, size=30, color=CRIMSON, bold=True)
        add_text(slide, sx, Inches(5.75), Inches(1.45), Inches(0.4), label, size=14, color=SLATE, bold=True)

    add_vline(slide, Inches(5.45), Inches(0.95), Inches(5.95), color=RULE, thickness_pt=0.75)

    rx = Inches(5.80)
    rw = Inches(6.783)
    bands = [
        (
            "01",
            "軌道 A｜Market Info 與宏觀情資（p.4–6, p.9–13）",
            "涵蓋總覽、快訊、七國地圖、商品反應、Central Bank Pricing、Economic Surprise、Market Positioning、Term Premium、異常掃描、回測與研報。",
        ),
        (
            "02",
            "軌道 B｜資金調度與 FX Swap 市場（p.7–8 專章）",
            "獨立服務跨幣別資金調度：結合六幣別 Funding 成本與五幣對 FX Swap 定價、基差反推、Turn 溢價與發債衝擊。",
        ),
        (
            "03",
            "Trader Daily 與資料管理底座（p.3, p.14–15）",
            "整合 Trade Sheet（含 Carry 試算）、績效表現（BBG 與 Murex 人工帳本）、每日複盤及來源核對稽核。",
        ),
    ]
    for i, (idx_str, title, body) in enumerate(bands):
        by = Inches(1.00) + i * Inches(2.02)
        add_text(slide, rx, by, Inches(0.65), Inches(0.5), idx_str, font_name=FONT_SERIF, size=24, color=CRIMSON, bold=True)
        add_text(slide, rx + Inches(0.75), by + Inches(0.02), rw - Inches(0.75), Inches(0.38), title, size=16, color=INK, bold=True)
        add_text(slide, rx + Inches(0.75), by + Inches(0.46), rw - Inches(0.75), Inches(1.25), body, size=14, color=SLATE, line_spacing=1.32)
        if i < 2:
            add_hline(slide, rx, by + Inches(1.78), rw, color=RULE, thickness_pt=0.75)


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 3: Spotlight 01 & Data Management (`data` + Global Controls)
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_03_data_controls(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "Spotlight 01  ·  全域控制與資料管理", "p.3")

    panel_w = Inches(4.55)
    add_rect(slide, Inches(0), Inches(0), panel_w, SLIDE_H, INK)
    add_text(slide, MARGIN_X, Inches(0.32), Inches(3.2), Inches(0.32), "SPOTLIGHT 01", size=14, color=MUTED, bold=True)
    add_text(
        slide, MARGIN_X, Inches(0.82), Inches(3.4), Inches(1.15),
        "全域控制列\n與資料管理",
        size=28, color=WHITE, bold=True, line_spacing=1.15,
    )
    add_rect(slide, MARGIN_X, Inches(2.12), Inches(1.2), Pt(2.5), CRIMSON)
    add_text(
        slide, MARGIN_X, Inches(2.38), Inches(3.4), Inches(1.4),
        "連線異常時系統即刻清除舊畫面，杜絕誤用過期報價。",
        size=14, color=MUTED, line_spacing=1.35,
    )
    add_screenshot(slide, "data.png", MARGIN_X, Inches(4.15), Inches(3.55), border_color=RULE_DARK)
    add_text(slide, MARGIN_X, Inches(6.65), Inches(3.2), Inches(0.35), "p.3", font_name=FONT_SERIF, size=14, color=WHITE, bold=True)

    rx = Inches(4.90)
    rw = Inches(7.683)
    add_text(slide, rx, Inches(0.88), rw, Inches(0.35), "如何使用全域控制與「資料管理」分頁", size=15, color=CRIMSON, bold=True)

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
    cy = Inches(1.38)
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
    add_folio(slide, "操作指南  ·  總覽與每日市場快訊", "p.4")

    add_text(slide, MARGIN_X, Inches(0.82), CONTENT_W, Inches(0.48), "盤前第一站：「總覽」與「每日市場快訊」", size=24, color=INK, bold=True)
    add_hline(slide, MARGIN_X, Inches(1.38), CONTENT_W, color=INK, thickness_pt=1.0)

    col_w = Inches(5.60)
    lx = MARGIN_X
    rx = Inches(6.983)

    add_text(slide, lx, Inches(1.52), col_w, Inches(0.30), "總覽 (OVERVIEW) — 今日更新與 12M 熱力圖", size=14, color=CRIMSON, bold=True)
    add_step_list(slide, lx, Inches(1.88), col_w, Inches(2.2), [
        ("1. 檢視「今日更新」與 12 個月熱力圖", "確認當日官方數據摘要，切換 Heatmap 比較七國鷹鴿壓力。"),
        ("2. 點擊熱力圖格位下鑽明細", "點擊任一格可看官方版本、初估與歷史序列；點「顯示所有國家」還原。"),
    ], title_size=14, body_size=14, gap=6)
    add_screenshot(slide, "overview.png", lx, Inches(4.25), Inches(4.45))

    add_vline(slide, Inches(6.66), Inches(1.52), Inches(5.55), color=RULE, thickness_pt=0.75)

    add_text(slide, rx, Inches(1.52), col_w, Inches(0.30), "每日市場快訊 (MARKET BRIEF) — 跨資產傳導", size=14, color=CRIMSON, bold=True)
    add_step_list(slide, rx, Inches(1.88), col_w, Inches(2.2), [
        ("1. 選擇截至日期、期間與市場分類", "切換 Global/UK/EUR/Asia，查看 Reuters/BBG/BBC 與央行快訊。"),
        ("2. 檢視「跨資產影響」與「同日市場表現」", "展開利率/債券/匯率傳導條件，並一鍵導向「商品反應」。"),
    ], title_size=14, body_size=14, gap=6)
    add_screenshot(slide, "market_brief.png", rx, Inches(4.25), Inches(4.45))


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 5: `market` (國家市場地圖) & `international` (國際政治與互動)
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_05_market_politics(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "操作指南  ·  國家市場地圖與國際政治", "p.5")

    lw = Inches(4.15)
    add_text(slide, MARGIN_X, Inches(0.86), lw, Inches(0.30), "國家地圖 & 國際政治", size=14, color=CRIMSON, bold=True)
    add_text(slide, MARGIN_X, Inches(1.20), lw, Inches(0.85), "七國深潛地圖與\n跨國政治互動", size=22, color=INK, bold=True, line_spacing=1.15)

    add_step_list(slide, MARGIN_X, Inches(2.15), lw, Inches(2.2), [
        ("1. 選國家與 9 大子分頁", "切換 US/UK/EA/DE/FR/IT/ES 檢視右列模組。"),
        ("2. 搭配「國際政治與互動」", "追蹤歐美貿易、國防融資與 G20/IMF 會議。"),
    ], title_size=14, body_size=14, gap=6)
    add_screenshot(slide, "market.png", MARGIN_X, Inches(4.50), Inches(4.15))

    add_vline(slide, Inches(5.15), Inches(0.86), Inches(6.20), color=RULE, thickness_pt=0.75)

    rx = Inches(5.42)
    rw = Inches(7.163)
    add_text(slide, rx, Inches(0.86), rw, Inches(0.32), "「國家市場地圖」九大子分頁用法", size=15, color=CRIMSON, bold=True)
    add_hline(slide, rx, Inches(1.25), rw, color=INK, thickness_pt=1.0)

    subtabs = [
        ("總覽", "四張通膨/成長/就業/薪資卡與最新決議"),
        ("Macro", "完整序列、12M 熱力圖與調薪協商排程"),
        ("央行", "官員立場、投票與 HICP 通膨廣度（EA21）"),
        ("央行預測路徑", "並列本次/上次官方預測與修正百分點"),
        ("Rates 與財政", "切換「公債標售」與「跨境資金流」(TIC/ECB)"),
        ("區域與產業", "152 選區 GDP/薪資地圖與 805 筆成分股營收"),
        ("政治風險地圖", "149 筆首長名冊與各區執政黨來源查核"),
        ("能源風險", "追蹤天然氣、電力對通膨之傳導"),
        ("Calendar", "統一整合 123 筆事件，點彩色標籤交叉篩選"),
    ]
    sy = Inches(1.40)
    for idx, (tab_name, tab_desc) in enumerate(subtabs):
        add_text(slide, rx, sy, Inches(1.85), Inches(0.35), tab_name, size=14, color=INK, bold=True)
        add_text(slide, rx + Inches(1.92), sy, rw - Inches(1.92), Inches(0.35), tab_desc, size=14, color=SLATE)
        sy += Inches(0.63)
        if idx < len(subtabs) - 1:
            add_hline(slide, rx, sy - Inches(0.14), rw, color=RULE, thickness_pt=0.5)


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 6: `products` (商品反應) — 145 Instruments & Credit / Swap Spread
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_06_products(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "操作指南  ·  商品反應 (145 項商品)", "p.6")

    add_text(slide, MARGIN_X, Inches(0.84), CONTENT_W, Inches(0.30), "商品反應 (PRODUCT REACTIONS)", size=14, color=CRIMSON, bold=True)
    add_text(slide, MARGIN_X, Inches(1.18), CONTENT_W, Inches(0.50), "覆蓋 145 項利率、股匯、Credit 與 FX Swap 遠期點", size=24, color=INK, bold=True)
    add_hline(slide, MARGIN_X, Inches(1.78), CONTENT_W, color=INK, thickness_pt=1.0)

    stages = [
        ("01  利率與 Swap Spread", "涵蓋 1Y–30Y 公債、SOFR/SONIA OIS 與 EUR IRS；自動計算 Swap Spread (bp)。"),
        ("02  股市、匯市與 Credit", "切換美/歐/英查看公司債 OAS、CDX IG、iTraxx 5Y 與含息總報酬。"),
        ("03  FX Swap 市場聯動", "列出 6 幣對 30 個遠期點商品；點擊直接跳轉「FX Swap 流動性」研究頁。"),
    ]
    for i, (title, desc) in enumerate(stages):
        sx = MARGIN_X + i * Inches(4.05)
        sw = Inches(3.72)
        add_text(slide, sx, Inches(1.94), sw, Inches(0.34), title, size=15, color=CRIMSON, bold=True)
        add_text(slide, sx, Inches(2.32), sw, Inches(1.15), desc, size=14, color=SLATE, line_spacing=1.28)

    add_hline(slide, MARGIN_X, Inches(3.65), CONTENT_W, color=RULE, thickness_pt=0.75)

    # Bottom Asymmetric: Left explanation + Right crisp screenshot
    add_text(slide, MARGIN_X, Inches(3.92), Inches(5.8), Inches(0.34), "操作要領與畫面實景", size=16, color=INK, bold=True)
    add_step_list(slide, MARGIN_X, Inches(4.38), Inches(5.8), Inches(2.5), [
        ("• 更新 Bloomberg 行情", "點擊頁面按鈕補齊近六個月日線，自動重算 Daily/Weekly/Monthly/3M 變動。"),
        ("• 展開「Bloomberg 來源」", "每列皆可展開核對代碼、欄位與擷取版本，與回測共用歷史庫。"),
    ], title_size=14, body_size=14, gap=12)

    add_screenshot(slide, "products.png", Inches(7.10), Inches(3.85), Inches(5.35))


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 7: 資金調度市場專章 (1/2) — `funding` (Funding Dashboard)
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_07_funding(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "資金調度市場專章  ·  Funding Dashboard", "p.7")

    lw = Inches(7.15)
    add_text(slide, MARGIN_X, Inches(0.86), lw, Inches(0.30), "資金調度市場專章 (1/2)  ·  XCCY GLOBAL FUNDING", size=14, color=CRIMSON, bold=True)
    add_text(slide, MARGIN_X, Inches(1.20), lw, Inches(0.50), "六幣別資金成本、歷史百分位與鬆緊訊號", size=24, color=INK, bold=True)

    table_top = Inches(1.92)
    add_hline(slide, MARGIN_X, table_top, lw, color=INK, thickness_pt=1.0)
    add_text(slide, MARGIN_X, table_top + Inches(0.10), Inches(0.95), Inches(0.32), "幣別", size=14, color=SLATE, bold=True)
    add_text(slide, MARGIN_X + Inches(1.05), table_top + Inches(0.10), Inches(2.65), Inches(0.32), "核心指標範例", size=14, color=SLATE, bold=True)
    add_text(slide, MARGIN_X + Inches(3.80), table_top + Inches(0.10), Inches(3.35), Inches(0.32), "資金調度判讀重點", size=14, color=SLATE, bold=True)
    add_hline(slide, MARGIN_X, table_top + Inches(0.46), lw, color=RULE, thickness_pt=0.75)

    ccy_rows = [
        ("USD", "SOFR、Reserves、RRP", "美元準備金水位與回購利率"),
        ("EUR", "ESTR、ECB 流動性", "歐元過剩流動性回收節奏"),
        ("JPY", "TONAR、日銀供給", "日圓拆借成本與政策正常化"),
        ("CAD", "CORRA、加幣拆借", "北美跨幣別融資利差變化"),
        ("GBP", "SONIA、BOE 工具", "英鎊短期資金市場鬆緊度"),
        ("CHF", "SARON、瑞郎水位", "避險資金流入對拆借影響"),
    ]
    ry = table_top + Inches(0.60)
    for idx, (ccy, metric, note) in enumerate(ccy_rows):
        add_text(slide, MARGIN_X, ry, Inches(0.95), Inches(0.35), ccy, font_name=FONT_SERIF, size=15, color=CRIMSON, bold=True)
        add_text(slide, MARGIN_X + Inches(1.05), ry, Inches(2.65), Inches(0.35), metric, size=14, color=INK, bold=True)
        add_text(slide, MARGIN_X + Inches(3.80), ry, Inches(3.35), Inches(0.35), note, size=14, color=SLATE)
        ry += Inches(0.68)
        if idx < len(ccy_rows) - 1:
            add_hline(slide, MARGIN_X, ry - Inches(0.16), lw, color=RULE, thickness_pt=0.5)

    add_vline(slide, Inches(8.12), Inches(0.86), Inches(6.20), color=RULE, thickness_pt=0.75)
    rx = Inches(8.38)
    rw = Inches(4.203)
    add_text(slide, rx, Inches(0.86), rw, Inches(0.32), "操作步驟與畫面實景", size=15, color=INK, bold=True)
    add_step_list(slide, rx, Inches(1.26), rw, Inches(2.9), [
        ("1. 點摘要卡或「重新讀取」", "比較偏緊/偏鬆指標數，按按鈕重載 JSON。"),
        ("2. 搜尋指標與判讀百分位", "輸入 Ticker 篩選，檢視 pct_rank 與 emp_pct。"),
    ], title_size=14, body_size=14, gap=8)
    add_screenshot(slide, "funding.png", rx, Inches(4.32), Inches(4.20))


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 8: 資金調度市場專章 (2/2) — `fx-liquidity` (FX Swap 流動性 · 11 Sub-tabs)
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_08_fx_liquidity(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "資金調度市場專章  ·  FX Swap 流動性 (11 子分頁)", "p.8")

    add_text(slide, MARGIN_X, Inches(0.84), CONTENT_W, Inches(0.30), "資金調度市場專章 (2/2)  ·  FX SWAP 流動性 · 換匯與基差管理", size=14, color=CRIMSON, bold=True)
    add_text(slide, MARGIN_X, Inches(1.18), CONTENT_W, Inches(0.50), "專為資金調度設計的 11 個子分頁：定價、基差、Turn 與歷史進場日曆", size=23, color=INK, bold=True)
    add_hline(slide, MARGIN_X, Inches(1.78), CONTENT_W, color=INK, thickness_pt=1.0)

    # Left: Live Screenshot + Key Purpose
    add_screenshot(slide, "fx_liquidity.png", MARGIN_X, Inches(1.98), Inches(4.85))
    add_text(
        slide, MARGIN_X, Inches(5.20), Inches(4.85), Inches(1.8),
        "核心定位：獨立於利率方向性交易之外，專門服務跨幣別換匯調度、季底/跨年 Turn 溢價拆解與發債 Flow 衝擊監控。",
        size=14, color=SLATE, line_spacing=1.35,
    )

    add_vline(slide, Inches(5.88), Inches(1.98), Inches(5.05), color=RULE, thickness_pt=0.75)

    # Right: 4 Compact Groups covering all 11 sub-tabs
    rx = Inches(6.15)
    rw = Inches(6.433)
    groups = [
        ("01  框架與 2027 季節性（Tabs 1–3）", "五幣對總覽、XCCY 三支柱框架與 1y1y/3y2y/5y5y forward basis 方向。"),
        ("02  定價、Local Basis 與 Turn（Tabs 5–7）", "CIP 單利試算、帶入 BBG 遠期點反推本幣基差，及跨年溢價 pips 換算。"),
        ("03  監控、AUD Flow 與 Kangaroo（Tabs 4, 8, 10–11）", "串接 Fed/ECB/BoE 與跨年歐/加進場日曆，含 1W/1M 價差本金模擬。"),
        ("04  90 秒晨會摘要與 RFQ 紀錄（Tab 9）", "一鍵帶入晨會模板並複製輸出，標準化紀錄逐筆 RFQ 報價。"),
    ]
    gy = Inches(1.98)
    for idx, (head, desc) in enumerate(groups):
        add_text(slide, rx, gy, rw, Inches(0.32), head, size=15, color=CRIMSON, bold=True)
        add_text(slide, rx, gy + Inches(0.36), rw, Inches(0.68), desc, size=14, color=INK if idx == 0 else SLATE, line_spacing=1.25)
        gy += Inches(1.30)
        if idx < len(groups) - 1:
            add_hline(slide, rx, gy - Inches(0.14), rw, color=RULE, thickness_pt=0.5)


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 9: NEW! `pricing` (Central Bank Pricing) & `surprise` (Economic Surprise)
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_09_pricing_surprise(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "Market Info 新增功能  ·  央行定價與經濟驚喜", "p.9")

    add_text(slide, MARGIN_X, Inches(0.82), CONTENT_W, Inches(0.48), "市場定價雙引擎：「Central Bank Pricing」與「Economic Surprise」", size=23, color=INK, bold=True)
    add_hline(slide, MARGIN_X, Inches(1.38), CONTENT_W, color=INK, thickness_pt=1.0)

    col_w = Inches(5.60)
    lx = MARGIN_X
    rx = Inches(6.983)

    add_text(slide, lx, Inches(1.52), col_w, Inches(0.30), "CENTRAL BANK PRICING — 會議隱含利率", size=14, color=CRIMSON, bold=True)
    add_step_list(slide, lx, Inches(1.88), col_w, Inches(2.2), [
        ("1. 切換「公開歷史快照」或「交易台登錄」", "單筆登錄或 CSV 匯入（最多 1,000 筆）Fed/BoE/ECB 隱含利率。"),
        ("2. 檢視 1D/1W 變動與「短端試算」", "自動計算交易台/券商預測差額，並以 1W/1M OIS 試算短端。"),
    ], title_size=14, body_size=14, gap=6)
    add_screenshot(slide, "pricing.png", lx, Inches(4.25), Inches(4.45))

    add_vline(slide, Inches(6.66), Inches(1.52), Inches(5.55), color=RULE, thickness_pt=0.75)

    add_text(slide, rx, Inches(1.52), col_w, Inches(0.30), "ECONOMIC SURPRISE — 公布預期差與事件窗", size=14, color=CRIMSON, bold=True)
    add_step_list(slide, rx, Inches(1.88), col_w, Inches(2.2), [
        ("1. 依市場與「已公布 / 待公布」篩選", "覆蓋七國 950 天歷史與 45 天公布日曆，顯示調查與歷史 Z-score。"),
        ("2. 查看「事件窗變動」與「相似公布」", "自動追蹤公布後 5/30/120 分鐘 2Y、10Y 與 2s10s 盤中 bp 反應。"),
    ], title_size=14, body_size=14, gap=6)
    add_screenshot(slide, "surprise.png", rx, Inches(4.25), Inches(4.45))


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 10: NEW! `positioning` (Market Positioning) & `term-premium` (Term Premium)
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_10_positioning_term_premium(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "Market Info 新增功能  ·  美國公債部位與期限溢酬", "p.10")

    add_text(slide, MARGIN_X, Inches(0.82), CONTENT_W, Inches(0.48), "美債結構分析：「Market Positioning」與「Term Premium」", size=24, color=INK, bold=True)
    add_hline(slide, MARGIN_X, Inches(1.38), CONTENT_W, color=INK, thickness_pt=1.0)

    col_w = Inches(5.60)
    lx = MARGIN_X
    rx = Inches(6.983)

    add_text(slide, lx, Inches(1.52), col_w, Inches(0.30), "MARKET POSITIONING (CFTC TFF 美債期貨)", size=14, color=CRIMSON, bold=True)
    add_step_list(slide, lx, Inches(1.88), col_w, Inches(2.2), [
        ("1. 選擇投資人類別比較 6 大美債期貨", "涵蓋 2Y 至 Ultra Bond 淨口數、週變動、OI 與前四大集中度。"),
        ("2. 辨識 52/156 期多空擁擠燈號", "達第 90 分位標為多方擁擠、第 10 分位以下標為空方擁擠。"),
    ], title_size=14, body_size=14, gap=6)
    add_screenshot(slide, "positioning.png", lx, Inches(4.25), Inches(4.45))

    add_vline(slide, Inches(6.66), Inches(1.52), Inches(5.55), color=RULE, thickness_pt=0.75)

    add_text(slide, rx, Inches(1.52), col_w, Inches(0.30), "TERM PREMIUM (NY FED ACM 1Y–10Y)", size=14, color=CRIMSON, bold=True)
    add_step_list(slide, rx, Inches(1.88), col_w, Inches(2.2), [
        ("1. 選取 1Y–10Y 天期拆解殖利率", "分開呈現模型殖利率、預期平均短率與期限溢酬三項變動。"),
        ("2. 切換 3M/1Y/3Y/5Y 檢視歷史分位", "判讀長端利率波動究竟來自升息預期或風險補償變化。"),
    ], title_size=14, body_size=14, gap=6)
    add_screenshot(slide, "term_premium.png", rx, Inches(4.25), Inches(4.45))


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 11: Spotlight 03 — `daily-anomalies` (每日異常掃描)
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_11_anomalies(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "Spotlight 03  ·  每日異常掃描", "p.11")

    add_text(slide, MARGIN_X, Inches(0.80), Inches(1.3), Inches(1.05), "03", font_name=FONT_SERIF, size=56, color=CRIMSON, bold=True, line_spacing=0.95)
    add_text(slide, Inches(2.15), Inches(0.88), Inches(10.0), Inches(0.30), "每日跳動範圍異常掃描 (DAILY ANOMALIES)", size=14, color=SLATE, bold=True)
    add_text(slide, Inches(2.15), Inches(1.22), Inches(10.0), Inches(0.50), "四步驟系統化捕捉跨市場統計異常跳動", size=24, color=INK, bold=True)

    add_hline(slide, MARGIN_X, Inches(1.92), CONTENT_W, color=INK, thickness_pt=1.0)

    steps = [
        ("01 設定掃描參數", "設掃描日期、Lookback 筆數與日跳動倍數門檻。"),
        ("02 多維度篩選", "依 BBG 代碼、國家、商品類別與異常結果過濾。"),
        ("03 檢視異常清單", "比較當日跳動幅度與正常均值，鎖定高倍數標的。"),
        ("04 展開走勢對比", "點擊商品展開正常變動 vs. 掃描日比較圖。"),
    ]
    for i, (title, desc) in enumerate(steps):
        sx = MARGIN_X + i * Inches(3.02)
        sw = Inches(2.74)
        if i > 0:
            add_vline(slide, sx - Inches(0.14), Inches(2.08), Inches(1.65), color=RULE, thickness_pt=0.75)
        add_text(slide, sx, Inches(2.10), sw, Inches(0.35), title, size=15, color=CRIMSON, bold=True)
        add_text(slide, sx, Inches(2.50), sw, Inches(1.25), desc, size=14, color=SLATE, line_spacing=1.25)

    add_hline(slide, MARGIN_X, Inches(3.90), CONTENT_W, color=RULE, thickness_pt=0.75)
    add_text(slide, MARGIN_X, Inches(4.15), Inches(5.6), Inches(0.34), "畫面實景與盤中判讀", size=16, color=INK, bold=True)
    add_text(
        slide, MARGIN_X, Inches(4.58), Inches(5.6), Inches(2.2),
        "交易員可於每日開盤後直接掃描全市場異常波動，點擊列表任一商品即可在右側展開歷史正常分布對比圖，區分單日雜訊與結構性跳動。",
        size=14, color=SLATE, line_spacing=1.4,
    )
    add_screenshot(slide, "daily_anomalies.png", Inches(6.95), Inches(4.05), Inches(5.20))


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 12: Spotlight 03 — `backtest` (回測與機會：偏離掃描、機會觀察與本金模擬)
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_12_backtest(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "Spotlight 03  ·  回測與機會 (Backtest)", "p.12")

    lw = Inches(4.45)
    add_text(slide, MARGIN_X, Inches(0.86), lw, Inches(0.30), "回測與機會（145 商品 + Curve/利差）", size=14, color=CRIMSON, bold=True)
    add_text(
        slide, MARGIN_X, Inches(1.20), lw, Inches(1.05),
        "偏離掃描、研究線索\n與本金加減碼模擬",
        size=22, color=INK, bold=True, line_spacing=1.18,
    )
    add_text(
        slide, MARGIN_X, Inches(2.38), lw, Inches(1.6),
        "開啟即自動掃描全市場偏離並配對近 30 天研報；支援動能/均值回歸、Curve (2s10s 等) 及跨國利差，並提供三大頁籤（偏離掃描/機會觀察/績效排行）。",
        size=14, color=SLATE, line_spacing=1.32,
    )
    add_screenshot(slide, "backtest.png", MARGIN_X, Inches(4.25), Inches(4.45))

    add_vline(slide, Inches(5.45), Inches(0.86), Inches(6.20), color=RULE, thickness_pt=0.75)

    rx = Inches(5.78)
    rw = Inches(6.803)
    add_text(slide, rx, Inches(0.86), rw, Inches(0.34), "四步驟執行回測與「本金加減碼模擬」", size=15, color=CRIMSON, bold=True)

    bt_steps = [
        ("01  設定「掃描範圍」與「策略與期間」", "選商品類別、國家、動能或均值回歸策略，於進階設定調整 Normal 筆數與成本。"),
        ("02  一鍵篩選「研究 × 異常行情」與「偏離 ≥ 2σ」", "點選商品在旁側看數值腿貢獻分解與 Normal Level 正常區間圖。"),
        ("03  按「查找原因與持續性證據」核對 PDF 原文", "自動比對前 90 天研報原文頁碼與消退條件，確認非盲目進場。"),
        ("04  展開「本金模擬（含加碼 vs. 無加碼基準）」", "設定 DV01 與 20 日標準差停損/加碼門檻，比較加權損益與最大回撤曲線。"),
    ]
    by = Inches(1.36)
    for idx, (head, desc) in enumerate(bt_steps):
        add_hline(slide, rx, by, rw, color=INK if idx == 0 else RULE, thickness_pt=1.0 if idx == 0 else 0.75)
        add_text(slide, rx, by + Inches(0.14), rw, Inches(0.35), head, size=15, color=INK, bold=True)
        add_text(slide, rx, by + Inches(0.54), rw, Inches(0.68), desc, size=14, color=SLATE, line_spacing=1.28)
        by += Inches(1.42)


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 13: `reports` (報告與 Commentary) — Asymmetric Screenshot + 3-Step Flow
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_13_reports(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "操作指南  ·  報告與 Commentary", "p.13")

    add_text(slide, MARGIN_X, Inches(0.84), CONTENT_W, Inches(0.30), "RESEARCH LIBRARY & COMMENTARY", size=14, color=CRIMSON, bold=True)
    add_text(slide, MARGIN_X, Inches(1.18), CONTENT_W, Inches(0.50), "將券商研報轉化為可追蹤、可下單的交易主題", size=24, color=INK, bold=True)
    add_hline(slide, MARGIN_X, Inches(1.78), CONTENT_W, color=INK, thickness_pt=1.0)

    # Left: Screenshot + caption
    add_screenshot(slide, "reports.png", MARGIN_X, Inches(2.02), Inches(5.35))
    add_text(
        slide, MARGIN_X, Inches(5.52), Inches(5.35), Inches(1.3),
        "支援 Barclays、Citi、JPM 等報告離線調閱與三段式結構化筆記，確保每個交易想法皆可回溯原始研究。",
        size=14, color=SLATE, line_spacing=1.35,
    )

    add_vline(slide, Inches(6.40), Inches(2.02), Inches(5.00), color=RULE, thickness_pt=0.75)

    # Right: 3-Step Flow
    rx = Inches(6.72)
    rw = Inches(5.863)
    steps = [
        ("01  更新與檢索券報資料庫", "點擊「更新券報」自動同步日報/週報，依地區與資產標籤快速過濾。"),
        ("02  撰寫三段式 Commentary", "依序記錄「核心事實預測」、「政策與跨市場含意」及「後續可驗證條件」。"),
        ("03  勾選主題匯入 Trade Sheet", "勾選「選取交易主題」核取方塊，一鍵帶入 Trade Sheet 成為待審核交易計畫。"),
    ]
    sy = Inches(2.02)
    for idx, (head, desc) in enumerate(steps):
        add_text(slide, rx, sy, rw, Inches(0.35), head, size=16, color=CRIMSON, bold=True)
        add_text(slide, rx, sy + Inches(0.42), rw, Inches(0.85), desc, size=14, color=INK if idx == 0 else SLATE, line_spacing=1.32)
        sy += Inches(1.65)
        if idx < len(steps) - 1:
            add_hline(slide, rx, sy - Inches(0.22), rw, color=RULE, thickness_pt=0.75)


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 14: Trader Daily — `trades` (Trade Sheet) & `positions` (績效表現)
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_14_trades_positions(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "Trader Daily  ·  Trade Sheet & 績效表現", "p.14")

    add_text(slide, MARGIN_X, Inches(0.82), CONTENT_W, Inches(0.48), "交易執行與績效管理：「Trade Sheet」與「績效表現」", size=24, color=INK, bold=True)
    add_hline(slide, MARGIN_X, Inches(1.38), CONTENT_W, color=INK, thickness_pt=1.0)

    col_w = Inches(5.60)
    lx = MARGIN_X
    rx = Inches(6.983)

    add_text(slide, lx, Inches(1.52), col_w, Inches(0.30), "TRADE SHEET — CARRY 試算與成交轉部位", size=14, color=CRIMSON, bold=True)
    add_step_list(slide, lx, Inches(1.88), col_w, Inches(2.2), [
        ("1. 預計交易腿 +「開倉前 Carry & Roll-down」", "新增公債、期貨或 IRS，即時試算 1W–6M 騎乘與損平變動。"),
        ("2. 按「確認成交並轉入部位」", "核對實際成交價與本金後建立部位，多腿自動建立 Curve 組合。"),
    ], title_size=14, body_size=14, gap=6)
    add_screenshot(slide, "trades.png", lx, Inches(4.25), Inches(4.45))

    add_vline(slide, Inches(6.66), Inches(1.52), Inches(5.55), color=RULE, thickness_pt=0.75)

    add_text(slide, rx, Inches(1.52), col_w, Inches(0.30), "績效表現 — 三來源損益與 CURVE 逐批成交", size=14, color=CRIMSON, bold=True)
    add_step_list(slide, rx, Inches(1.88), col_w, Inches(2.2), [
        ("1. 切換「人工帳本 (Murex) / BBG 估算 / 手動」", "統一呈現日/週/月/年損益摘要、本年累積圖與獲利排行。"),
        ("2.「Curve 組合總覽」與逐批成交", "支援利率 DV01 開倉/加碼/減碼/平倉，並可刪除或復原部位。"),
    ], title_size=14, body_size=14, gap=6)
    add_screenshot(slide, "positions.png", rx, Inches(4.25), Inches(4.45))


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 15: `review` (每日複盤) & Full-Day Dual-Track Workflow Timeline
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_15_review_workflow(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "Trader Daily  ·  每日複盤 & 全日作業節奏", "p.15")

    add_text(slide, MARGIN_X, Inches(0.82), Inches(7.5), Inches(0.30), "每日複盤 (REVIEW) 與全日標準動線", size=14, color=CRIMSON, bold=True)
    add_text(slide, MARGIN_X, Inches(1.14), Inches(7.8), Inches(0.45), "盤後複盤操作方式與交易室每日四階段節奏", size=22, color=INK, bold=True)

    add_hline(slide, MARGIN_X, Inches(1.70), Inches(8.1), color=INK, thickness_pt=1.0)
    add_text(slide, MARGIN_X, Inches(1.82), Inches(8.1), Inches(0.32), "「每日複盤」如何使用", size=15, color=CRIMSON, bold=True)
    add_text(
        slide, MARGIN_X, Inches(2.16), Inches(8.1), Inches(1.2),
        "收盤後於「每日複盤」填寫市場關鍵驅動因子、執行檢討與明日觀察重點，保存後自動歸檔至「已保存紀錄」形成長期交易日誌。",
        size=14, color=INK, line_spacing=1.28,
    )
    add_screenshot(slide, "review.png", Inches(9.18), Inches(0.84), Inches(3.40))

    axis_y = Inches(4.75)
    add_hline(slide, MARGIN_X, axis_y, CONTENT_W, color=INK, thickness_pt=1.5)

    stages = [
        ("08:00", "盤前定調", "資料管理 · 總覽 · 快訊 · Funding", "確認核對與連線；掃描 12M 熱力圖與六幣別水位。", True),
        ("09:30", "研判掃描", "地圖 · Pricing · Surprise · 異常", "檢視央行定價、數據驚喜事件窗與異常跳動。", False),
        ("11:30", "調度建單", "FX Swap · 回測 · 報告 · Trade", "資金組算 CIP/Basis；利率組本金模擬並算 Carry。", True),
        ("17:30", "檢討沉澱", "績效表現 · 每日複盤", "核對 Murex 人工帳本與 BBG 損益，保存複盤紀錄。", False),
    ]

    for i, (time_str, title, tabs, desc, above) in enumerate(stages):
        x = MARGIN_X + i * Inches(3.02)
        w = Inches(2.78)
        add_rect(slide, x, axis_y - Inches(0.08), Pt(2.5), Inches(0.16), CRIMSON)

        if above:
            add_text(slide, x, Inches(3.15), w, Inches(0.38), time_str, font_name=FONT_SERIF, size=20, color=CRIMSON, bold=True)
            add_text(slide, x, Inches(3.54), w, Inches(0.28), title, size=15, color=INK, bold=True)
            add_text(slide, x, Inches(3.84), w, Inches(0.26), tabs, size=14, color=SLATE, bold=True)
            add_text(slide, x, Inches(4.12), w, Inches(0.58), desc, size=14, color=SLATE, line_spacing=1.18)
        else:
            add_text(slide, x, Inches(4.92), w, Inches(0.38), time_str, font_name=FONT_SERIF, size=20, color=CRIMSON, bold=True)
            add_text(slide, x, Inches(5.32), w, Inches(0.28), title, size=15, color=INK, bold=True)
            add_text(slide, x, Inches(5.62), w, Inches(0.26), tabs, size=14, color=SLATE, bold=True)
            add_text(slide, x, Inches(5.92), w, Inches(1.10), desc, size=14, color=SLATE, line_spacing=1.18)


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 16: Closing — Minimalist Executive Sign-off
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_16_closing(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, INK)
    add_folio(slide, "總結與核心價值", "p.16", dark=True)

    add_text(
        slide, MARGIN_X, Inches(1.40), Inches(11.2), Inches(1.4),
        "讓每一次利率與資金決策，\n都有據可查、有脈絡可循。",
        size=34, color=WHITE, bold=True, line_spacing=1.25,
    )
    add_rect(slide, MARGIN_X, Inches(3.15), Inches(1.8), Pt(3), CRIMSON)

    add_text(slide, MARGIN_X, Inches(3.52), Inches(9.5), Inches(0.42), "管理層與交易台導入成果總結", size=15, color=MUTED, bold=True)

    takeaways = [
        ("利率決策閉環", "結合央行定價、數據驚喜、籌碼、期限溢酬、回測至 Carry 試算與複盤。"),
        ("資金調度專章", "六幣別 Funding 與 11 個 FX Swap 模組管理換匯、基差與 Turn 成本。"),
        ("高透明治理", "18 個分頁共用來源核對、Murex 帳本對帳與斷線清除保護，杜絕過期風險。"),
    ]
    add_hline(slide, MARGIN_X, Inches(4.25), CONTENT_W, color=RULE_DARK, thickness_pt=0.75)
    for i, (k, v) in enumerate(takeaways):
        tx = MARGIN_X + i * Inches(4.05)
        add_text(slide, tx, Inches(4.52), Inches(3.75), Inches(0.38), k, size=16, color=WHITE, bold=True)
        add_text(slide, tx, Inches(4.98), Inches(3.75), Inches(1.25), v, size=14, color=MUTED, line_spacing=1.35)

    add_hline(slide, MARGIN_X, Inches(6.42), CONTENT_W, color=RULE_DARK, thickness_pt=0.75)
    add_text(
        slide, MARGIN_X, Inches(6.60), Inches(9.0), Inches(0.35),
        "SINOPAC RATES DESK  ·  AI RATES DASHBOARD EXECUTIVE GUIDE",
        size=14, color=MUTED,
    )


def create_executive_overview_ppt(output_path: str | Path | None = None) -> Path:
    """Generate the 16-slide Editorial-Design Executive Overview & User Guide PPTX."""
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
    build_slide_09_pricing_surprise(prs)
    build_slide_10_positioning_term_premium(prs)
    build_slide_11_anomalies(prs)
    build_slide_12_backtest(prs)
    build_slide_13_reports(prs)
    build_slide_14_trades_positions(prs)
    build_slide_15_review_workflow(prs)
    build_slide_16_closing(prs)

    target = Path(output_path) if output_path else Path(DATA_DIR) / "AI_Rates_Dashboard_Executive_Overview.pptx"
    target.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(target))
    print(f"[SUCCESS] Executive Overview PPT generated: {target}")
    print(f"[INFO] Total slides: {len(prs.slides)}")
    print(f"[INFO] File size: {target.stat().st_size:,} bytes")
    return target


if __name__ == "__main__":
    create_executive_overview_ppt()
