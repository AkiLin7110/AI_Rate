#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AI Rates Dashboard — Executive Overview PPTX Generator (Editorial Design)
Target Audience: Management / Head of Desk
Focus: Dashboard Features, Usage Workflow, and Key Spotlights

Design System:
- Palette: Primary Ink (#0F172A), Accent Crimson (#C8102E),
           Paper (#FAF9F6), White (#FFFFFF), Slate (#475569), Muted (#94A3B8), Rule (#CBD5E1)
- Typography: PingFang TC (CJK & UI) + Georgia (Editorial Display Numerals & EN Accents)
- Layout: Open Editorial Grid, Asymmetric Composition, Hairline Rules, Zero Cards/Shadows/Slop
"""

import os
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
    h = Pt(thickness_pt)
    add_rect(slide, left, top, width, h, color)


def add_vline(slide, left, top, height, color: RGBColor = RULE, thickness_pt: float = 0.75) -> None:
    """Add a crisp vertical hairline rule."""
    w = Pt(thickness_pt)
    add_rect(slide, left, top, w, height, color)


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
        p.font.size = Pt(item.get("size", 11.5))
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
        Inches(0.42),
        Inches(7.0),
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
        Inches(0.40),
        Inches(1.983),
        Inches(0.28),
        page_num,
        font_name=FONT_SERIF,
        size=10,
        color=CRIMSON if not dark else WHITE,
        bold=True,
        align=PP_ALIGN.RIGHT,
    )
    add_hline(slide, MARGIN_X, Inches(0.76), CONTENT_W, color=rule_c, thickness_pt=0.75)


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 1: Cover — Asymmetric Dark Editorial Poster
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_01_cover(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, INK)

    # Top metadata strip
    add_text(
        slide,
        MARGIN_X,
        Inches(0.65),
        Inches(8.0),
        Inches(0.3),
        "SINOPAC COMMERCIAL BANK  ·  RATES & FX SWAP DESK",
        size=9.5,
        color=MUTED,
        bold=True,
    )
    add_text(
        slide,
        Inches(10.2),
        Inches(0.65),
        Inches(2.283),
        Inches(0.3),
        "EXECUTIVE BRIEFING",
        font_name=FONT_SERIF,
        size=9.5,
        color=MUTED,
        align=PP_ALIGN.RIGHT,
    )
    add_hline(slide, MARGIN_X, Inches(1.05), CONTENT_W, color=RULE_DARK, thickness_pt=0.75)

    # Monumental Asymmetric Title
    add_text(
        slide,
        MARGIN_X,
        Inches(1.85),
        Inches(10.5),
        Inches(0.9),
        "AI Rates Dashboard",
        font_name=FONT_SERIF,
        size=46,
        color=WHITE,
        bold=True,
        line_spacing=1.05,
    )
    add_text(
        slide,
        MARGIN_X,
        Inches(2.82),
        Inches(10.5),
        Inches(0.85),
        "利率與外匯資金決策工作台",
        size=34,
        color=WHITE,
        bold=True,
        line_spacing=1.1,
    )

    # Single Crimson Accent Rule
    add_rect(slide, MARGIN_X, Inches(3.85), Inches(1.8), Pt(3), CRIMSON)

    add_text(
        slide,
        MARGIN_X,
        Inches(4.15),
        Inches(8.2),
        Inches(0.9),
        "整合官方宏觀核實數據、跨投行研報情資、六幣別 Funding 與 FX Swap 流動性監控，\n將日常研究、異常掃描與交易執行收斂至單一可稽核平台。",
        size=13.5,
        color=MUTED,
        line_spacing=1.45,
    )

    # Bottom baseline index (no cards, pure typographic alignment)
    add_hline(slide, MARGIN_X, Inches(5.95), CONTENT_W, color=RULE_DARK, thickness_pt=0.75)
    footer_cols = [
        ("01  平台價值", "為什麼建置與核心解決的問題"),
        ("02  四大亮點", "核實數據、資金流動性、研報與回測"),
        ("03  日常操作", "從盤前掃描到盤後複盤的標準動線"),
    ]
    col_w = Inches(3.6)
    for i, (head, desc) in enumerate(footer_cols):
        x = MARGIN_X + i * Inches(4.0)
        add_text(slide, x, Inches(6.18), col_w, Inches(0.3), head, size=10.5, color=WHITE, bold=True)
        add_text(slide, x, Inches(6.50), col_w, Inches(0.35), desc, size=9.5, color=MUTED)


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 2: Executive Thesis — 40/60 Asymmetric Split
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_02_thesis(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "Executive Thesis", "02")

    # Left Column (40%): Big Editorial Statement + Key Scale Numbers
    left_w = Inches(4.3)
    add_text(
        slide,
        MARGIN_X,
        Inches(1.15),
        left_w,
        Inches(0.3),
        "核心定位",
        size=10,
        color=CRIMSON,
        bold=True,
    )
    add_text(
        slide,
        MARGIN_X,
        Inches(1.50),
        left_w,
        Inches(1.8),
        "從碎片化資訊\n到可稽核的\n交易決策閉環",
        size=28,
        color=INK,
        bold=True,
        line_spacing=1.2,
    )
    add_text(
        slide,
        MARGIN_X,
        Inches(3.45),
        left_w,
        Inches(1.1),
        "過去交易員需在 Bloomberg、券商 PDF、Excel 模型與各自筆記之間頻繁切換；本平台將「數據核實、研究萃取、資金監控與交易複盤」整合為單一工作台。",
        size=11,
        color=SLATE,
        line_spacing=1.45,
    )

    # Bottom-left monumental scale stats separated by hairline
    add_hline(slide, MARGIN_X, Inches(4.95), left_w, color=INK, thickness_pt=1.0)
    stats = [("14", "整合功能模組"), ("7", "核心追蹤市場"), ("6", "主要融資幣別")]
    for i, (num, label) in enumerate(stats):
        sx = MARGIN_X + i * Inches(1.45)
        add_text(slide, sx, Inches(5.15), Inches(1.3), Inches(0.65), num, font_name=FONT_SERIF, size=34, color=CRIMSON, bold=True)
        add_text(slide, sx, Inches(5.85), Inches(1.35), Inches(0.35), label, size=9.5, color=SLATE, bold=True)

    # Vertical divider
    add_vline(slide, Inches(5.55), Inches(1.15), Inches(5.75), color=RULE, thickness_pt=0.75)

    # Right Column (60%): 3 Stacked Horizontal Bands
    rx = Inches(5.95)
    rw = Inches(6.533)
    bands = [
        (
            "01",
            "單一可信事實來源（Single Source of Truth）",
            "串接官方央行與統計局數據（美、英、歐元區及德法義西），每筆數據皆附帶來源核對狀態；本機 API 或 Bloomberg 連線中斷時即刻清除舊畫面，杜絕誤用過期報價。",
        ),
        (
            "02",
            "研究與市場定價即時聯動",
            "自動收錄並結構化投行研報，與每日市場快訊、產品反應、FX Swap 流動性及異常掃描相互對照，讓研究觀點直接轉化為可追蹤的交易主題。",
        ),
        (
            "03",
            "交易執行至盤後歸因的完整閉環",
            "研究主題可一鍵送入 Trade Sheet 成為交易草稿，搭配績效表現監控與每日複盤機制，將交易邏輯、風險敞口與損益結果長期沉澱於內部資料庫。",
        ),
    ]
    for i, (idx_str, title, body) in enumerate(bands):
        by = Inches(1.20) + i * Inches(1.95)
        add_text(slide, rx, by, Inches(0.6), Inches(0.5), idx_str, font_name=FONT_SERIF, size=22, color=CRIMSON, bold=True)
        add_text(slide, rx + Inches(0.7), by + Inches(0.04), rw - Inches(0.7), Inches(0.38), title, size=14, color=INK, bold=True)
        add_text(slide, rx + Inches(0.7), by + Inches(0.48), rw - Inches(0.7), Inches(1.05), body, size=11, color=SLATE, line_spacing=1.45)
        if i < 2:
            add_hline(slide, rx, by + Inches(1.72), rw, color=RULE, thickness_pt=0.75)


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 3: Platform Architecture — 4-Tier Typographic Matrix
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_03_architecture(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "Platform Architecture  ·  14 Modules", "03")

    add_text(
        slide,
        MARGIN_X,
        Inches(1.02),
        Inches(11.6),
        Inches(0.55),
        "全平台功能架構一覽：四大領域、十四個實戰分頁",
        size=24,
        color=INK,
        bold=True,
    )
    add_text(
        slide,
        MARGIN_X,
        Inches(1.56),
        Inches(9.5),
        Inches(0.35),
        "左側導航欄依交易決策鏈由上而下排列，涵蓋宏觀情資、資金流動性、量化研究至交易複盤。",
        size=11,
        color=SLATE,
    )

    tiers = [
        (
            "TIER 01",
            "宏觀與市場情資",
            [
                ("總覽", "今日市場更新、已核實經濟數據與 Macro Policy Heatmap"),
                ("每日市場快訊", "當日重點新聞摘要、市場反應與來源連結彙整"),
                ("國家市場地圖", "美、英、歐、德、法、義、西七國央行與利率財政全貌"),
                ("國際政治與互動", "政治風險事件地圖與跨國政經互動追蹤"),
                ("商品反應", "主要利率與匯率產品對事件之即時價格反應"),
            ],
        ),
        (
            "TIER 02",
            "資金與流動性監控",
            [
                ("FX Swap 流動性", "EUR/USD、GBP/USD 等貨幣對換匯點數與流動性指標"),
                ("Funding Dashboard", "USD / EUR / JPY / CAD / GBP / CHF 六幣別融資成本與缺口"),
            ],
        ),
        (
            "TIER 03",
            "量化掃描與研報",
            [
                ("每日異常掃描", "自動偵測每日跳動幅度異常之資產與歷史分佈位置"),
                ("回測與機會", "策略歷史回測績效驗證與潛在交易機會篩選"),
                ("報告與 Commentary", "券商研報資料庫、三段式摘要萃取與觀點一鍵匯出"),
            ],
        ),
        (
            "TIER 04",
            "執行、複盤與治理",
            [
                ("績效表現 / Trade Sheet", "部位風險監控與研報主題轉入交易單之執行清單"),
                ("每日複盤 / 資料管理", "盤後交易檢討紀錄、Bloomberg 連線與來源核對稽核"),
            ],
        ),
    ]

    y = Inches(2.08)
    for tier_idx, (code, name, rows) in enumerate(tiers):
        add_hline(slide, MARGIN_X, y, CONTENT_W, color=INK if tier_idx == 0 else RULE, thickness_pt=1.0 if tier_idx == 0 else 0.75)
        y_inner = y + Inches(0.12)

        # Left Tier Label (24%)
        add_text(slide, MARGIN_X, y_inner, Inches(2.5), Inches(0.24), code, font_name=FONT_SERIF, size=9, color=CRIMSON, bold=True)
        add_text(slide, MARGIN_X, y_inner + Inches(0.24), Inches(2.5), Inches(0.35), name, size=13, color=INK, bold=True)

        # Right Module Rows (76%)
        rx = Inches(3.55)
        for mod_name, mod_desc in rows:
            add_text(slide, rx, y_inner, Inches(2.4), Inches(0.26), mod_name, size=10.5, color=INK, bold=True)
            add_text(slide, rx + Inches(2.45), y_inner, Inches(6.48), Inches(0.26), mod_desc, size=10.5, color=SLATE)
            y_inner += Inches(0.27)

        y = max(y + Inches(0.78), y_inner + Inches(0.12))


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 4: Spotlight 01 — Verified Data & Live Bridge
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_04_spotlight_data(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "Spotlight 01  ·  Data Integrity", "04")

    # Top Asymmetric Hero: Giant "01" + Title
    add_text(slide, MARGIN_X, Inches(0.95), Inches(1.8), Inches(1.4), "01", font_name=FONT_SERIF, size=72, color=CRIMSON, bold=True, line_spacing=0.95)
    add_text(slide, Inches(2.45), Inches(1.12), Inches(9.5), Inches(0.32), "DASHBOARD SPOTLIGHT", size=9.5, color=SLATE, bold=True)
    add_text(slide, Inches(2.45), Inches(1.45), Inches(9.5), Inches(0.65), "已核實官方數據與雙重安全連線架構", size=26, color=INK, bold=True)
    add_text(
        slide,
        Inches(2.45),
        Inches(2.12),
        Inches(9.5),
        Inches(0.5),
        "解決金融儀表板最致命的風險：過期快取誤導決策，與未經查核的數據來源。",
        size=12,
        color=SLATE,
    )

    add_hline(slide, MARGIN_X, Inches(2.85), CONTENT_W, color=INK, thickness_pt=1.0)

    # Two-Column Editorial Comparison (Left 48% / Right 48%)
    col_w = Inches(5.4)
    lx = MARGIN_X
    rx = Inches(7.083)

    add_text(slide, lx, Inches(3.15), col_w, Inches(0.35), "官方來源核對機制（Verification Audit）", size=14, color=INK, bold=True)
    add_paragraphs(
        slide,
        lx,
        Inches(3.60),
        col_w,
        Inches(3.1),
        [
            {"text": "• 覆蓋 7 大核心市場：美國、英國、歐元區、德國、法國、義大利、西班牙。", "space_after": 10},
            {"text": "• 頁首即時顯示「來源核對完成 / 來源核對中 / 來源核對異常」狀態標籤，滑鼠懸停即可檢視尚待核對的觀測值、央行發言或官員檔案數量。", "space_after": 10},
            {"text": "• 嚴格區分「已核實的發布資料」與「即時行情」，每筆歷史序列與決議投票皆可追溯至官方原始文件。", "space_after": 10},
        ],
    )

    add_vline(slide, Inches(6.66), Inches(3.15), Inches(3.55), color=RULE, thickness_pt=0.75)

    add_text(slide, rx, Inches(3.15), col_w, Inches(0.35), "Bloomberg 橋接與失效安全保護（Fail-Safe）", size=14, color=INK, bold=True)
    add_paragraphs(
        slide,
        rx,
        Inches(3.60),
        col_w,
        Inches(3.1),
        [
            {"text": "• 支援 Windows Bloomberg Desktop 與 Mac Parallels 跨環境連線，側邊欄底部永久顯示連線通道與狀態。", "space_after": 10},
            {"text": "• 提供一鍵「重新連線本機服務」與「重新連線 Bloomberg」控制項，無須重開瀏覽器即可恢復數據流。", "space_after": 10},
            {"text": "• 安全防護設計：一旦本機 API 異常或逾時，系統主動清除畫面數據並顯示警示，絕不殘留舊報價誤導交易判斷。", "color": CRIMSON, "bold": True},
        ],
    )


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 5: Spotlight 02 — Funding & FX Swap Liquidity
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_05_spotlight_funding(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "Spotlight 02  ·  Funding & Liquidity", "05")

    # Left 65%: Clean Typographic Coverage Matrix
    lw = Inches(7.4)
    add_text(slide, MARGIN_X, Inches(1.02), lw, Inches(0.3), "SPOTLIGHT 02  ·  跨幣別資金與換匯流動性", size=9.5, color=CRIMSON, bold=True)
    add_text(slide, MARGIN_X, Inches(1.36), lw, Inches(0.65), "Funding Dashboard 與 FX Swap 流動性監控", size=24, color=INK, bold=True)

    # Clean borderless-side typographic table
    table_top = Inches(2.22)
    add_hline(slide, MARGIN_X, table_top, lw, color=INK, thickness_pt=1.0)
    add_text(slide, MARGIN_X, table_top + Inches(0.1), Inches(1.9), Inches(0.3), "模組 / 幣別", size=9.5, color=SLATE, bold=True)
    add_text(slide, MARGIN_X + Inches(2.0), table_top + Inches(0.1), Inches(2.2), Inches(0.3), "監控範圍", size=9.5, color=SLATE, bold=True)
    add_text(slide, MARGIN_X + Inches(4.3), table_top + Inches(0.1), Inches(3.1), Inches(0.3), "交易台決策用途", size=9.5, color=SLATE, bold=True)
    add_hline(slide, MARGIN_X, table_top + Inches(0.42), lw, color=RULE, thickness_pt=0.75)

    funding_rows = [
        ("Funding · USD", "美國貨幣市場與回購利率", "追蹤美元拆借基準與資金緊縮訊號"),
        ("Funding · EUR", "歐元區隔夜與短期資金指標", "掌握 ECB 流動性回收對歐元融資影響"),
        ("Funding · JPY", "日圓資金拆借與負利率正常化", "監測日資跨幣別換匯供給變化"),
        ("Funding · GBP", "英鎊資金曲線與 BOE 工具", "評估英國財政與央行縮表下之流動性"),
        ("Funding · CAD / CHF", "加幣與瑞郎融資水位", "補足 G10 主要套息與避險幣別成本比較"),
        ("FX Swap 流動性", "EUR/USD、GBP/USD 等換匯點數", "偵測換匯基差（Basis）偏離與跨季流動性壓力"),
    ]
    ry = table_top + Inches(0.55)
    for idx, (col1, col2, col3) in enumerate(funding_rows):
        add_text(slide, MARGIN_X, ry, Inches(1.9), Inches(0.32), col1, size=10.5, color=INK, bold=True)
        add_text(slide, MARGIN_X + Inches(2.0), ry, Inches(2.2), Inches(0.32), col2, size=10, color=SLATE)
        add_text(slide, MARGIN_X + Inches(4.3), ry, Inches(3.1), Inches(0.32), col3, size=10, color=INK)
        ry += Inches(0.52)
        if idx < len(funding_rows) - 1:
            add_hline(slide, MARGIN_X, ry - Inches(0.12), lw, color=RULE, thickness_pt=0.5)

    # Right 35%: Vertical divider + Editorial Insight Panel
    add_vline(slide, Inches(8.62), Inches(1.10), Inches(5.75), color=RULE, thickness_pt=0.75)
    rx = Inches(8.98)
    rw = Inches(3.50)

    add_text(slide, rx, Inches(1.15), rw, Inches(0.3), "為什麼這對管理層重要？", size=11, color=CRIMSON, bold=True)
    add_text(
        slide,
        rx,
        Inches(1.55),
        rw,
        Inches(1.5),
        "過去資金調度與換匯定價分散於多份試算表，難以即時比較跨幣別成本。",
        size=15,
        color=INK,
        bold=True,
        line_spacing=1.35,
    )
    add_hline(slide, rx, Inches(3.25), rw, color=RULE, thickness_pt=0.75)
    add_paragraphs(
        slide,
        rx,
        Inches(3.48),
        rw,
        Inches(3.2),
        [
            {"text": "1. 單頁切換六大幣別", "bold": True, "color": INK, "space_after": 3},
            {"text": "支援 ALL 總覽與單一幣別篩選，晨會可直接檢視各幣別資金鬆緊。", "color": SLATE, "size": 10.5, "space_after": 14},
            {"text": "2. 聯動商品與研究脈絡", "bold": True, "color": INK, "space_after": 3},
            {"text": "商品反應與研究頁面可直接跳轉至對應貨幣對之 FX Swap 流動性視圖，縮短查證路徑。", "color": SLATE, "size": 10.5},
        ],
    )


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 6: Spotlight 03 — Research, Anomaly & Backtest Pipeline
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_06_spotlight_alpha(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "Spotlight 03  ·  Research to Alpha", "06")

    add_text(slide, MARGIN_X, Inches(1.02), Inches(11.6), Inches(0.3), "SPOTLIGHT 03  ·  從情資萃取到量化驗證", size=9.5, color=CRIMSON, bold=True)
    add_text(slide, MARGIN_X, Inches(1.36), Inches(11.6), Inches(0.65), "三段式機會發掘引擎：研報、異常掃描與回測", size=24, color=INK, bold=True)

    # Staggered Editorial Progression (descending stepped layout — no grid cards)
    steps = [
        (
            "01",
            "報告與 Commentary",
            Inches(1.10),
            Inches(2.35),
            "自動化券報資料庫與結構化萃取",
            [
                "支援一鍵「更新券報」，自動歸檔日報、週報與專題研報。",
                "將長篇券商報告提煉為可對比的核心觀點與 Commentary。",
                "勾選重點交易主題後，可直接匯入 Trade Sheet 建立擬執行清單。",
            ],
        ),
        (
            "02",
            "每日異常掃描",
            Inches(4.95),
            Inches(3.25),
            "系統化捕捉市場定價錯位",
            [
                "每日自動掃描利率與跨資產跳動範圍（Move / Range），標記統計異常項目。",
                "點擊單一異常標的即可展開走勢圖與歷史分佈細節，區分雜訊與趨勢。",
            ],
        ),
        (
            "03",
            "回測與機會",
            Inches(8.80),
            Inches(4.15),
            "在進場前先以歷史數據驗證勝率",
            [
                "針對特定因子與策略條件執行歷史回測，產出客觀績效摘要與交易明細。",
                "讓交易員在提出部位建議時，同時具備宏觀邏輯與量化回測支撐。",
            ],
        ),
    ]

    for idx, (num, title, x, y, sub, bullets) in enumerate(steps):
        w = Inches(3.65)
        add_text(slide, x, y, Inches(0.9), Inches(0.6), num, font_name=FONT_SERIF, size=32, color=CRIMSON, bold=True)
        add_text(slide, x + Inches(0.75), y + Inches(0.08), w - Inches(0.75), Inches(0.38), title, size=14, color=INK, bold=True)
        add_hline(slide, x, y + Inches(0.58), w, color=INK, thickness_pt=1.0)
        add_text(slide, x, y + Inches(0.70), w, Inches(0.32), sub, size=10.5, color=INK, bold=True)
        add_paragraphs(
            slide,
            x,
            y + Inches(1.06),
            w,
            Inches(1.8),
            [{"text": f"— {b}", "size": 10.2, "color": SLATE, "space_after": 6} for b in bullets],
        )


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 7: How to Use — Daily Operating Rhythm (Horizontal Baseline Timeline)
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_07_workflow(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "How to Use  ·  Daily Workflow", "07")

    add_text(slide, MARGIN_X, Inches(1.02), Inches(11.6), Inches(0.3), "HOW TO USE  ·  交易室標準作業動線", size=9.5, color=CRIMSON, bold=True)
    add_text(slide, MARGIN_X, Inches(1.36), Inches(11.6), Inches(0.65), "交易員的一天：四個時段如何操作此 Dashboard", size=24, color=INK, bold=True)

    # Central horizontal timeline axis
    axis_y = Inches(4.15)
    add_hline(slide, MARGIN_X, axis_y, CONTENT_W, color=INK, thickness_pt=1.5)

    stages = [
        (
            "08:00",
            "盤前掃描與定調",
            "總覽 · 每日市場快訊 · Funding",
            "確認頁首「來源核對完成」與 Bloomberg 連線；掃描隔夜快訊、六幣別 Funding 鬆緊與總覽熱力圖，形成當日交易假說。",
            True,
        ),
        (
            "09:30",
            "深度研判與異常追蹤",
            "國家市場地圖 · 報告 · 異常掃描",
            "檢視七國央行路徑與政治風險；閱讀最新券報 Commentary，並透過每日異常掃描確認市場是否出現定價過度反應。",
            False,
        ),
        (
            "11:30",
            "機會驗證與下單準備",
            "回測與機會 · FX Swap · Trade Sheet",
            "對潛在策略執行回測驗證，核對 FX Swap 換匯流動性與商品反應後，將研報主題一鍵匯入 Trade Sheet 列管。",
            True,
        ),
        (
            "17:30",
            "盤後檢討與沉澱",
            "績效表現 · 每日複盤",
            "檢視部位損益與風險敞口，於「每日複盤」記錄當日市場觀察與執行檢討，完成單日決策閉環。",
            False,
        ),
    ]

    for i, (time_str, title, tabs, desc, above) in enumerate(stages):
        x = MARGIN_X + i * Inches(2.98)
        w = Inches(2.75)

        # Tick mark on baseline
        add_rect(slide, x, axis_y - Inches(0.08), Pt(2.5), Inches(0.16), CRIMSON)

        if above:
            add_text(slide, x, Inches(2.20), w, Inches(0.45), time_str, font_name=FONT_SERIF, size=24, color=CRIMSON, bold=True)
            add_text(slide, x, Inches(2.65), w, Inches(0.32), title, size=13, color=INK, bold=True)
            add_text(slide, x, Inches(2.96), w, Inches(0.26), tabs, size=9.2, color=SLATE, bold=True)
            add_text(slide, x, Inches(3.25), w, Inches(0.82), desc, size=9.8, color=SLATE, line_spacing=1.35)
        else:
            add_text(slide, x, Inches(4.32), w, Inches(0.45), time_str, font_name=FONT_SERIF, size=24, color=CRIMSON, bold=True)
            add_text(slide, x, Inches(4.77), w, Inches(0.32), title, size=13, color=INK, bold=True)
            add_text(slide, x, Inches(5.08), w, Inches(0.26), tabs, size=9.2, color=SLATE, bold=True)
            add_text(slide, x, Inches(5.37), w, Inches(0.95), desc, size=9.8, color=SLATE, line_spacing=1.35)


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 8: Controls & Governance — Dark Left Rail + Open Checklist
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_08_controls(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)

    # Left 34% Full-Height Dark Ink Panel
    panel_w = Inches(4.5)
    add_rect(slide, Inches(0), Inches(0), panel_w, SLIDE_H, INK)

    add_text(
        slide,
        MARGIN_X,
        Inches(0.65),
        Inches(3.2),
        Inches(0.3),
        "SINOPAC RATES DESK  /  CONTROLS",
        size=8.5,
        color=MUTED,
        bold=True,
    )
    add_text(
        slide,
        MARGIN_X,
        Inches(1.55),
        Inches(3.3),
        Inches(1.5),
        "低門檻操作\n與高標準稽核",
        size=28,
        color=WHITE,
        bold=True,
        line_spacing=1.2,
    )
    add_rect(slide, MARGIN_X, Inches(3.25), Inches(1.2), Pt(2.5), CRIMSON)
    add_text(
        slide,
        MARGIN_X,
        Inches(3.60),
        Inches(3.2),
        Inches(2.2),
        "交易員無須懂程式或資料庫語法，所有日常更新、連線診斷與資料查核皆透過標準介面一鍵完成；管理層亦可隨時檢視來源核對狀態。",
        size=11.5,
        color=MUTED,
        line_spacing=1.5,
    )
    add_text(
        slide,
        MARGIN_X,
        Inches(6.65),
        Inches(3.2),
        Inches(0.3),
        "PAGE  08",
        font_name=FONT_SERIF,
        size=10,
        color=WHITE,
        bold=True,
    )

    # Right 66%: Open Editorial Checklist
    rx = Inches(5.15)
    rw = Inches(7.333)
    add_text(slide, rx, Inches(0.85), rw, Inches(0.35), "四大日常控制項（Operational Controls）", size=12, color=CRIMSON, bold=True)

    controls = [
        (
            "一鍵增量更新：更新數據 / 更新券報",
            "工作台頂部提供「更新數據」與「更新券報」按鈕，執行增量刷新並即時顯示進度，完成後自動重載已核實資料。",
        ),
        (
            "連線即時診斷：本機服務與 Bloomberg 重連",
            "側邊欄與頂部控制列即時回報 Windows / Parallels 連線狀態；斷線時可一鍵重連並輪詢檢查至就緒。",
        ),
        (
            "來源核對徽章：公開透明的可信度標記",
            "Header 右側固定顯示核對狀態（完成 / 進行中 / 異常），確保晨會簡報與交易決策皆立基於已核對數字。",
        ),
        (
            "資料管理分頁：完整稽核清單與品質報告",
            "「資料管理」集中呈現各資料表更新時間、待核對項目與系統健康度，方便主管與風控定期檢視。",
        ),
    ]
    cy = Inches(1.45)
    for idx, (head, desc) in enumerate(controls):
        add_hline(slide, rx, cy, rw, color=INK if idx == 0 else RULE, thickness_pt=1.0 if idx == 0 else 0.75)
        add_text(slide, rx, cy + Inches(0.22), rw, Inches(0.35), head, size=13.5, color=INK, bold=True)
        add_text(slide, rx, cy + Inches(0.62), rw, Inches(0.65), desc, size=10.8, color=SLATE, line_spacing=1.4)
        cy += Inches(1.38)


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE 9: Closing — Minimalist Executive Takeaways
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_09_closing(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, INK)
    add_folio(slide, "Executive Summary", "09", dark=True)

    add_text(
        slide,
        MARGIN_X,
        Inches(1.55),
        Inches(10.8),
        Inches(1.4),
        "讓每一次利率與資金決策，\n都有據可查、有脈絡可循。",
        size=34,
        color=WHITE,
        bold=True,
        line_spacing=1.25,
    )
    add_rect(slide, MARGIN_X, Inches(3.35), Inches(1.8), Pt(3), CRIMSON)

    add_text(
        slide,
        MARGIN_X,
        Inches(3.70),
        Inches(9.5),
        Inches(0.5),
        "AI Rates Dashboard 核心成果總結",
        size=13,
        color=MUTED,
        bold=True,
    )

    takeaways = [
        ("透明度", "官方數據核實機制與斷線清除保護，確保決策品質"),
        ("全面性", "涵蓋 7 國宏觀、6 幣別 Funding 與 FX Swap 流動性"),
        ("執行力", "研報、異常掃描、回測與 Trade Sheet 貫穿單一工作台"),
    ]
    add_hline(slide, MARGIN_X, Inches(4.45), CONTENT_W, color=RULE_DARK, thickness_pt=0.75)
    for i, (k, v) in enumerate(takeaways):
        tx = MARGIN_X + i * Inches(4.0)
        add_text(slide, tx, Inches(4.70), Inches(3.6), Inches(0.35), k, size=14, color=WHITE, bold=True)
        add_text(slide, tx, Inches(5.12), Inches(3.6), Inches(0.85), v, size=11, color=MUTED, line_spacing=1.4)

    add_hline(slide, MARGIN_X, Inches(6.45), CONTENT_W, color=RULE_DARK, thickness_pt=0.75)
    add_text(
        slide,
        MARGIN_X,
        Inches(6.62),
        Inches(8.0),
        Inches(0.3),
        "SINOPAC RATES DESK  ·  INTERNAL EXECUTIVE OVERVIEW",
        size=9,
        color=MUTED,
    )


def create_executive_overview_ppt(output_path: str | Path | None = None) -> Path:
    """Generate the Editorial-Design Executive Overview PPTX."""
    prs = Presentation()
    prs.slide_width = SLIDE_W
    prs.slide_height = SLIDE_H

    build_slide_01_cover(prs)
    build_slide_02_thesis(prs)
    build_slide_03_architecture(prs)
    build_slide_04_spotlight_data(prs)
    build_slide_05_spotlight_funding(prs)
    build_slide_06_spotlight_alpha(prs)
    build_slide_07_workflow(prs)
    build_slide_08_controls(prs)
    build_slide_09_closing(prs)

    target = Path(output_path) if output_path else Path(DATA_DIR) / "AI_Rates_Dashboard_Executive_Overview.pptx"
    target.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(target))
    print(f"[SUCCESS] Executive Overview PPT generated: {target}")
    print(f"[INFO] Total slides: {len(prs.slides)}")
    print(f"[INFO] File size: {target.stat().st_size:,} bytes")
    return target


if __name__ == "__main__":
    create_executive_overview_ppt()
