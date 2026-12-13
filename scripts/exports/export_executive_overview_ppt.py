#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AI Rates Dashboard — Executive Overview & Detailed User Guide PPTX Generator
Target Audience: Management / Head of Desk
Focus: Contiguous 5-Block Sidebar Order (總覽/快訊 -> 資金調度 -> Market Info -> Trader Daily -> 資料管理),
       1-Module-Per-Slide Detailed "How-To", and Live Dashboard Screenshots.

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


ZOOM_QUEUE: list[tuple] = []


def add_screenshot(
    slide,
    filename: str,
    left,
    top,
    width,
    *,
    border_color: RGBColor = RULE,
    zoom_title: str = "",
    page_num: str = "",
) -> None:
    """Embed a live dashboard screenshot with a sharp 0.75pt hairline frame and register click-to-zoom."""
    img_path = SHOTS_DIR / filename
    if not img_path.exists():
        return
    pic = slide.shapes.add_picture(str(img_path), left, top, width=width)
    pic.line.color.rgb = border_color
    pic.line.width = Pt(0.75)
    if zoom_title and page_num:
        ZOOM_QUEUE.append((slide, pic, filename, zoom_title, page_num))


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
    """Add a single-style text block enforcing >= 14pt font size and East Asian line breaking."""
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
    pPr = p._p.get_or_add_pPr()
    pPr.set("eaLnBrk", "1")
    pPr.set("hangingPunct", "1")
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
    """Add multi-paragraph editorial text block enforcing >= 14pt font size and East Asian line breaking."""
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
        pPr = p._p.get_or_add_pPr()
        pPr.set("eaLnBrk", "1")
        pPr.set("hangingPunct", "1")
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


def add_step_list(slide, left, top, width, height, steps: list[tuple[str, str]], *, title_size: float = 15, body_size: float = 14, gap: float = 10):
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


def build_standard_module_slide(
    prs: Presentation,
    *,
    folio: str,
    page_num: str,
    kicker: str,
    title: str,
    subtitle: str,
    steps: list[tuple[str, str]],
    screenshot: str,
    takeaway_label: str,
    takeaway_text: str,
    shot_left: bool = False,
) -> None:
    """Reusable asymmetric editorial layout for single-module deep-dives."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, folio, page_num)

    add_text(slide, MARGIN_X, Inches(0.82), CONTENT_W, Inches(0.30), kicker, size=14, color=CRIMSON, bold=True)
    add_text(slide, MARGIN_X, Inches(1.16), CONTENT_W, Inches(0.48), title, size=24, color=INK, bold=True)
    add_text(slide, MARGIN_X, Inches(1.66), CONTENT_W, Inches(0.36), subtitle, size=14, color=SLATE)
    add_hline(slide, MARGIN_X, Inches(2.08), CONTENT_W, color=INK, thickness_pt=1.0)

    if shot_left:
        add_screenshot(slide, screenshot, MARGIN_X, Inches(2.26), Inches(5.55), zoom_title=title, page_num=page_num)
        add_hline(slide, MARGIN_X, Inches(5.88), Inches(5.55), color=RULE, thickness_pt=0.75)
        add_text(slide, MARGIN_X, Inches(6.00), Inches(5.55), Inches(0.30), takeaway_label, size=14, color=CRIMSON, bold=True)
        add_text(slide, MARGIN_X, Inches(6.32), Inches(5.55), Inches(0.85), takeaway_text, size=14, color=INK, line_spacing=1.25)

        add_vline(slide, Inches(6.55), Inches(2.26), Inches(4.85), color=RULE, thickness_pt=0.75)
        add_step_list(slide, Inches(6.80), Inches(2.26), Inches(5.783), Inches(4.90), steps, title_size=15, body_size=14, gap=10)
    else:
        add_step_list(slide, MARGIN_X, Inches(2.26), Inches(5.80), Inches(4.90), steps, title_size=15, body_size=14, gap=10)
        add_vline(slide, Inches(6.78), Inches(2.26), Inches(4.85), color=RULE, thickness_pt=0.75)

        rx = Inches(7.03)
        add_screenshot(slide, screenshot, rx, Inches(2.26), Inches(5.55), zoom_title=title, page_num=page_num)
        add_hline(slide, rx, Inches(5.88), Inches(5.55), color=RULE, thickness_pt=0.75)
        add_text(slide, rx, Inches(6.00), Inches(5.55), Inches(0.30), takeaway_label, size=14, color=CRIMSON, bold=True)
        add_text(slide, rx, Inches(6.32), Inches(5.55), Inches(0.85), takeaway_text, size=14, color=INK, line_spacing=1.25)


# ═══════════════════════════════════════════════════════════════════════════════
# p.1: Cover — Asymmetric Dark Editorial Poster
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
        "依工作台左側五大區塊順序，一頁一模組完整拆解 18 個實戰分頁之操作步驟與畫面實景，\n清楚區分「Market Info」、「Funding Market」、「Trader Daily」與「資料管理」。",
        size=16, color=MUTED, line_spacing=1.4,
    )

    add_hline(slide, MARGIN_X, Inches(5.65), CONTENT_W, color=RULE_DARK, thickness_pt=0.75)
    footer_cols = [
        ("01  總覽與 Market Info", "總覽快訊、地圖、商品、定價與回測"),
        ("02  Funding Market", "FX Swap 流動性 × Funding Dashboard"),
        ("03  Trader Daily & 資料", "績效、Trade Sheet、複盤與稽核"),
    ]
    for i, (head, desc) in enumerate(footer_cols):
        x = MARGIN_X + i * Inches(4.05)
        add_text(slide, x, Inches(5.88), Inches(3.8), Inches(0.35), head, size=15, color=WHITE, bold=True)
        add_text(slide, x, Inches(6.28), Inches(3.8), Inches(0.45), desc, size=14, color=MUTED)


# ═══════════════════════════════════════════════════════════════════════════════
# p.2: Executive Thesis & 5 Independent Sidebar Blocks (Contiguous Order)
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_02_thesis(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "核心定位與五大獨立功能區塊", "p.2")

    lw = Inches(4.35)
    add_text(slide, MARGIN_X, Inches(0.92), lw, Inches(0.32), "五大獨立導覽區塊", size=14, color=CRIMSON, bold=True)
    add_text(
        slide, MARGIN_X, Inches(1.30), lw, Inches(1.7),
        "依側欄順序展開\n五大功能區塊\n同區功能集中說明",
        size=27, color=INK, bold=True, line_spacing=1.18,
    )
    add_text(
        slide, MARGIN_X, Inches(3.22), lw, Inches(1.3),
        "簡報編排完全對應 Dashboard 左側選單由上而下的五大區塊，\n不跳頁穿插。",
        size=14, color=SLATE, line_spacing=1.35,
    )

    add_hline(slide, MARGIN_X, Inches(4.80), lw, color=INK, thickness_pt=1.0)
    stats = [("18", "實戰分頁"), ("145", "追蹤商品"), ("7 / 6", "國家 / 幣別")]
    for i, (num, label) in enumerate(stats):
        sx = MARGIN_X + i * Inches(1.48)
        add_text(slide, sx, Inches(5.00), Inches(1.42), Inches(0.65), num, font_name=FONT_SERIF, size=30, color=CRIMSON, bold=True)
        add_text(slide, sx, Inches(5.72), Inches(1.42), Inches(0.4), label, size=14, color=SLATE, bold=True)

    add_vline(slide, Inches(5.35), Inches(0.92), Inches(6.05), color=RULE, thickness_pt=0.75)

    rx = Inches(5.68)
    rw = Inches(6.903)
    blocks = [
        ("01", "總覽與每日市場快訊（p.3–4）", "盤前總覽、12M 宏觀熱力圖與全球新聞跨資產影響。"),
        ("02", "Market Info（p.5–14）", "國際政治、國家地圖、研報、商品反應、定價、驚喜、籌碼、溢酬與回測。"),
        ("03", "Funding Market（p.15–16）", "FX Swap 流動性（11 子分頁）與六幣別 Funding Dashboard。"),
        ("04", "Trader Daily（p.17–19）", "績效表現（Murex/BBG）、Trade Sheet（Carry 試算）與每日複盤。"),
        ("05", "資料管理（p.20）", "獨立資料治理底座：Bloomberg 連線控制、來源核對與 SQLite 稽核。"),
    ]
    by = Inches(0.92)
    for idx, (num, title, desc) in enumerate(blocks):
        add_text(slide, rx, by, Inches(0.55), Inches(0.40), num, font_name=FONT_SERIF, size=20, color=CRIMSON, bold=True)
        add_text(slide, rx + Inches(0.62), by + Inches(0.02), rw - Inches(0.62), Inches(0.32), title, size=15, color=INK, bold=True)
        add_text(slide, rx + Inches(0.62), by + Inches(0.38), rw - Inches(0.62), Inches(0.62), desc, size=14, color=SLATE, line_spacing=1.22)
        by += Inches(1.22)
        if idx < len(blocks) - 1:
            add_hline(slide, rx, by - Inches(0.14), rw, color=RULE, thickness_pt=0.75)


# ═══════════════════════════════════════════════════════════════════════════════
# BLOCK 1: 總覽與每日市場快訊 (p.3–p.4)
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_03_overview(prs: Presentation) -> None:
    build_standard_module_slide(
        prs,
        folio="Block 1  ·  總覽 (Overview)",
        page_num="p.3",
        kicker="BLOCK 1  ·  總覽 (OVERVIEW)",
        title="盤前第一站：今日更新與 12 個月宏觀熱力圖",
        subtitle="集中檢視七國已核實官方數據、本日刷新異動與政策環境鷹鴿冷暖。",
        steps=[
            ("1. 檢視「本日刷新內容」", "只列出刷新前後確實新增或變更的合格項目，未變動資料不誤標為新訊息。"),
            ("2. 切換「最新已核實經濟數據」類別", "在通膨（含 PCE/RPI）、成長、就業、薪資、調查間切換，並註明統計期間與來源。"),
            ("3. 切換「Heatmap」檢視 12 個月矩陣", "橫向為過去 12 個月、縱向為七大市場；資料不足格直接列明缺值或過舊原因。"),
            ("4. 點擊熱力圖格位下鑽明細", "點選任一格查看數值、官方版本與初估標記，\n再按「顯示所有國家」還原全市場。"),
        ],
        screenshot="overview_heatmap.png",
        takeaway_label="資料口徑與邊界",
        takeaway_text="嚴格區分「已核實發布資料」與「即時行情」，核心指標缺值時絕不混接或補零。",
        shot_left=False,
    )


def build_slide_04_market_brief(prs: Presentation) -> None:
    build_standard_module_slide(
        prs,
        folio="Block 1  ·  每日市場快訊 (Market Brief)",
        page_num="p.4",
        kicker="BLOCK 1  ·  每日市場快訊 (MARKET BRIEF)",
        title="全球新聞彙整、跨資產影響與同日市場表現",
        subtitle="整合 Reuters、Bloomberg、BBC 與 Fed/BoE/ECB 來源，每頁 12 則並保留 15 分鐘快取。",
        steps=[
            ("1. 設定截至日期、期間與市場分類", "選擇近 1/3/7 日與 Global/UK/EUR/Asia 分類，按「更新快訊」手動重抓來源。"),
            ("2. 以「新聞來源」與「影響主題」篩選", "可依央行政策、通膨/能源、公債供給、地緣風險、匯率干預等七大主題過濾。"),
            ("3. 展開「跨資產影響整理」", "自動統計則數最多的前三項主題，\n逐則查看利率、債券及匯率傳導條件。"),
            ("4. 對照「同日市場表現」並跳轉", "並列既有 Bloomberg 日線公債、股市與匯率表現，可一鍵導向「商品反應」。"),
        ],
        screenshot="market_brief.png",
        takeaway_label="使用邊界說明",
        takeaway_text="規則式影響分析僅供線索整理，無共識數據與事件窗時不直接判定政策驚喜或因果。",
        shot_left=True,
    )


# ═══════════════════════════════════════════════════════════════════════════════
# BLOCK 3: Funding Market (p.15–p.16) — FX Swap 流動性 & Funding Dashboard
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_05_fx_liquidity(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "Block 3  ·  Funding Market：FX Swap 流動性", "p.15")

    add_text(slide, MARGIN_X, Inches(0.84), CONTENT_W, Inches(0.30), "BLOCK 3  ·  FUNDING MARKET (1/2)  ·  FX SWAP 流動性（11 子分頁）", size=14, color=CRIMSON, bold=True)
    add_text(slide, MARGIN_X, Inches(1.18), CONTENT_W, Inches(0.50), "專為資金調度設計的 11 個子分頁：定價、基差、Turn 與歷史進場日曆", size=23, color=INK, bold=True)
    add_hline(slide, MARGIN_X, Inches(1.78), CONTENT_W, color=INK, thickness_pt=1.0)

    add_screenshot(slide, "fx_liquidity.png", MARGIN_X, Inches(1.98), Inches(4.85), zoom_title="FX Swap 流動性（11 子分頁）", page_num="p.15")
    add_text(
        slide, MARGIN_X, Inches(5.20), Inches(4.85), Inches(1.8),
        "核心定位：獨立於利率方向性交易之外，專門服務跨幣別換匯調度、季底/跨年 Turn 溢價拆解與發債 Flow 衝擊監控。",
        size=14, color=SLATE, line_spacing=1.35,
    )

    add_vline(slide, Inches(5.88), Inches(1.98), Inches(5.05), color=RULE, thickness_pt=0.75)

    rx = Inches(6.15)
    rw = Inches(6.433)
    groups = [
        ("01  框架與 2027 季節性（Tabs 1–3）", "五幣對總覽、XCCY 框架與 1y1y/3y2y/5y5y basis 方向。"),
        ("02  定價、Local Basis 與 Turn（Tabs 5–7）", "CIP 單利試算、BBG 遠期點反推基差與跨年 pips 換算。"),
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


def build_slide_06_funding(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "Block 3  ·  Funding Market：Funding Dashboard", "p.16")

    lw = Inches(7.15)
    add_text(slide, MARGIN_X, Inches(0.86), lw, Inches(0.30), "BLOCK 3  ·  FUNDING MARKET (2/2)  ·  XCCY GLOBAL FUNDING", size=14, color=CRIMSON, bold=True)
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
    add_step_list(slide, rx, Inches(1.24), rw, Inches(3.0), [
        ("1. 點摘要卡或「重新讀取 Funding 資料」", "比較各幣別偏緊/偏鬆指標數；更新來源 JSON 後一鍵重載。"),
        ("2. 搜尋指標/Ticker 與判讀百分位", "檢視 1M/3M/1Y 變動、pct_rank 色階與 emp_pct 歷史百分位。"),
    ], title_size=14, body_size=14, gap=8)
    add_screenshot(slide, "funding.png", rx, Inches(4.32), Inches(4.20), zoom_title="Funding Dashboard（六幣別）", page_num="p.16")


# ═══════════════════════════════════════════════════════════════════════════════
# BLOCK 3: Market Info (p.7–p.16) — Contiguous Sidebar Order
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_07_market_overview(prs: Presentation) -> None:
    build_standard_module_slide(
        prs,
        folio="Block 2  ·  Market Info：國際政治與國家市場地圖",
        page_num="p.5",
        kicker="BLOCK 2  ·  MARKET INFO (1/10)  ·  國際政治與互動 & 國家市場地圖",
        title="七國深度市場地圖與跨國政經催化劑追蹤",
        subtitle="涵蓋 US、UK、EA（含 DE/FR/IT/ES 獨立主權頁），並於上方獨立設置國際政治工作區。",
        steps=[
            ("1.「國際政治與互動」分層檢視", "追蹤 EU-US 貿易、歐洲國防融資、UK-EU、NATO 支出與 G20/IMF/Jackson Hole 日程。"),
            ("2. 進入「國家市場地圖」選國家與「總覽」", "看四張通膨/成長/就業/薪資摘要卡、已核對央行決議與本國最近刷新變更。"),
            ("3. 切換「央行」與「央行預測路徑」", "查閱委員投票、官員鷹鴿證據日、EA21 HICP 廣度，以及歷次官方預測修正百分點。"),
            ("4. 檢視「政治風險地圖」與「能源風險」", "地圖或清單搜尋 149 筆首長名冊與執政黨來源，並追蹤天然氣/電力對通膨傳導。"),
        ],
        screenshot="market.png",
        takeaway_label="研究嚴謹度",
        takeaway_text="官員鷹鴿標記皆附 evidence date；ECB 區分 15 輪值票與 21/27 研究觀察口徑，不混用。",
        shot_left=False,
    )


def build_slide_08_market_deep_dive(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "Block 2  ·  Market Info：國家市場地圖進階子模組", "p.6")

    add_text(slide, MARGIN_X, Inches(0.84), CONTENT_W, Inches(0.30), "BLOCK 2  ·  MARKET INFO (2/10)  ·  國家市場地圖進階功能", size=14, color=CRIMSON, bold=True)
    add_text(slide, MARGIN_X, Inches(1.18), CONTENT_W, Inches(0.50), "發債標售、跨境資金流、區域經濟帳與統一事件曆操作", size=24, color=INK, bold=True)
    add_hline(slide, MARGIN_X, Inches(1.78), CONTENT_W, color=INK, thickness_pt=1.0)

    add_hline(slide, MARGIN_X, Inches(4.42), CONTENT_W, color=RULE, thickness_pt=0.75)
    add_vline(slide, Inches(6.66), Inches(1.78), Inches(5.25), color=RULE, thickness_pt=0.75)

    blocks = [
        (
            MARGIN_X, Inches(1.94), Inches(5.65),
            "01  財政 → 發債與標售（公債標售 / 跨境資金流）",
            [
                "• 公債標售：按券別與天期篩選近 6/12/24 場，看投標倍數、得標分配與近 30 日供給（美 TreasuryDirect、英 DMO、德法義西官方）。",
                "• 跨境資金流：切換看美國 TIC 月報（含台灣）或 ECB 國際收支統計近 12–36 月淨買賣。",
            ],
        ),
        (
            Inches(6.95), Inches(1.94), Inches(5.63),
            "02  區域與產業（152 選區地圖 + 805 成分股）",
            [
                "• 區域地圖：依 GDP/GVA 或薪資分位數著色，點選區域可展開比較表並直接跳轉同區政治執政資料與首長名冊。",
                "• 成分股營收：搜尋 S&P 500、FTSE 100、DAX 40 等七大指數 805 筆發行人營收與分項資料。",
            ],
        ),
        (
            MARGIN_X, Inches(4.58), Inches(5.65),
            "03  Macro → 調薪協商排程與慣例",
            [
                "• 切換七市場速覽，檢視各國協商制度、週期與來源（含德國 WSI 2027 到期日曆、英國 NHS 程序與最低工資節點）。",
                "• 明確區分「協約到期 / 法定底線 / 統計發布」，不將統計日誤作談判日。",
            ],
        ),
        (
            Inches(6.95), Inches(4.58), Inches(5.63),
            "04  統一 Calendar（123 筆核實事件曆）",
            [
                "• 整合經濟數據、央行會議、財政標售、選舉與調薪事件（115 確切日 + 8 僅月份）。",
                "• 點選上方彩色類型標籤即可交叉篩選，再點一次取消；月曆、單日明細與索引同步更新。",
            ],
        ),
    ]
    for bx, by, bw, btitle, bitems in blocks:
        add_text(slide, bx, by, bw, Inches(0.36), btitle, size=15, color=CRIMSON, bold=True)
        add_paragraphs(
            slide, bx, by + Inches(0.42), bw, Inches(1.9),
            [{"text": line, "size": 14, "color": INK if idx == 0 else SLATE, "space_after": 6, "line_spacing": 1.24} for idx, line in enumerate(bitems)],
        )


def build_slide_09_reports(prs: Presentation) -> None:
    build_standard_module_slide(
        prs,
        folio="Block 2  ·  Market Info：報告與 Commentary",
        page_num="p.7",
        kicker="BLOCK 2  ·  MARKET INFO (3/10)  ·  報告與 COMMENTARY",
        title="將券商研報轉化為可追蹤、可下單的交易主題",
        subtitle="收錄 Barclays、Citi、JPM 等研究報告，支援原版 PDF 離線調閱與三段式結構化萃取。",
        steps=[
            ("1. 一鍵「更新券報」與分類檢索", "自動同步最新日報、週報與專題報告；可依地區、資產標籤或報告頻率快速篩選。"),
            ("2. 閱讀原版 PDF 與多格式匯出", "每份報告皆可離線調閱本機原版 PDF，\n並支援摘要內容與交易主題匯出。"),
            ("3. 撰寫三段式結構化 Commentary", "依序記錄「核心事實與預測」、「政策與跨市場含意」及「後續可驗證條件」。"),
            ("4. 勾選主題一鍵匯入 Trade Sheet", "勾選「選取交易主題」核取方塊並匯入，直接於 Trade Sheet 形成待審核交易計畫。"),
        ],
        screenshot="reports.png",
        takeaway_label="團隊知識沉澱",
        takeaway_text="強迫研究觀點附帶「可驗證條件」，事後可與市場實際走勢比對，累積投行觀點準確率。",
        shot_left=True,
    )


def build_slide_10_products(prs: Presentation) -> None:
    build_standard_module_slide(
        prs,
        folio="Block 2  ·  Market Info：商品反應",
        page_num="p.8",
        kicker="BLOCK 2  ·  MARKET INFO (4/10)  ·  商品反應 (PRODUCT REACTIONS)",
        title="利率、Swap Spread、Credit 與 FX Swap 遠期點反應",
        subtitle="覆蓋 145 項商品之 Daily / Weekly / Monthly / 3M 變動與趨勢小圖，支援背景更新近六個月日線。",
        steps=[
            ("1. 按「更新 Bloomberg 行情」補齊日線", "背景同步近六個月資料，離開頁面不中斷，\n超過七日缺口自動標示偏舊。"),
            ("2.「利率」切換公債 / IRS·OIS / Swap Spread", "涵蓋 1Y–30Y 公債與 SOFR/SONIA/EUR IRS；Swap Spread 自動算同日同天期利差 (bp)。"),
            ("3.「Credit」檢視 OAS、CDX 與 iTraxx", "依美/歐/英切換公司債 OAS、CDX IG、iTraxx Main/Crossover 5Y 與含息總報酬。"),
            ("4.「FX Swap 市場」一鍵跳轉流動性頁", "列出 6 幣對 30 個遠期點商品與研究重點，\n按「開啟 FX Swap 流動性」直接帶入研究。"),
        ],
        screenshot="products.png",
        takeaway_label="資料可追溯性",
        takeaway_text="展開每列「Bloomberg 來源」即可核對代碼、欄位與擷取版本；所有商品與回測共用底層歷史庫。",
        shot_left=False,
    )


def build_slide_11_pricing(prs: Presentation) -> None:
    build_standard_module_slide(
        prs,
        folio="Block 2  ·  Market Info：Central Bank Pricing",
        page_num="p.9",
        kicker="BLOCK 2  ·  MARKET INFO (5/10)  ·  CENTRAL BANK PRICING",
        title="逐場央行會議隱含利率登錄、預測對照與短端 OIS 試算",
        subtitle="支援 Fed、BoE 與 ECB 逐場會議定價追蹤，嚴格區分「公開歷史快照」與「交易台登錄」。",
        steps=[
            ("1. 切換「分析資料來源」", "首次開啟顯示公開快照（Fed/ECB 期貨推估）；切至「交易台登錄」獨立分析內部紀錄。"),
            ("2. 單筆登錄或 CSV 批次匯入（上限 1,000 筆）", "選定銀行與報價日，點決議日「輸入」填入會後隱含利率、交易台與券商預測（可下載範本）。"),
            ("3. 檢視當次 / 累計與 1D / 1W 變動", "自動計算相鄰會議變動、交易台/券商減市場隱含差額；缺上一場時不誤跨場計算。"),
            ("4. 下方「短端試算」", "引用同日 FX 資金監控之 1W、1M OIS 進行短端試算，與正式逐場報價分開呈現。"),
        ],
        screenshot="pricing.png",
        takeaway_label="資料隔離設計",
        takeaway_text="交易台登錄保存於獨立資料表，不與官方統計或實際成交混算；CSV 整批檢查通過才寫入。",
        shot_left=True,
    )


def build_slide_12_surprise(prs: Presentation) -> None:
    build_standard_module_slide(
        prs,
        folio="Block 2  ·  Market Info：Economic Surprise",
        page_num="p.10",
        kicker="BLOCK 2  ·  MARKET INFO (6/10)  ·  ECONOMIC SURPRISE",
        title="經濟數據預期差 Z-score 與公布後盤中事件窗反應",
        subtitle="背景依 Bloomberg 日曆自動擷取近 950 天歷史與未來 45 天公布，於公布後 5/30/120 分鐘補齊盤中行情。",
        steps=[
            ("1. 選擇市場並切換「已公布 / 待公布 / 缺公布值」", "涵蓋七大市場，支援依指標、Bloomberg 代碼、統計期或公布日搜尋（初估與終值分開）。"),
            ("2. 判讀預期差、調查 Z 與歷史 Z", "以實際值減調查中位數，並彙整近 90 日方向調整後等權平均市場驚喜指數。"),
            ("3. 檢視「事件窗變動」", "以公布前 5 分鐘為基準，自動列出公布後 5、30、120 分鐘之 2Y、10Y 與 2s10s 變動 (bp)。"),
            ("4. 對照「相似公布」歷史反應", "僅採用完整分鐘收盤報價，缺任一端顯示「—」，絕不以鄰近分鐘或日線代替。"),
        ],
        screenshot="surprise.png",
        takeaway_label="自動化與資料邊界",
        takeaway_text="工作台執行期間自動補齊盤中事件窗；同時公布的指標會明示共用行情，不強行歸因。",
        shot_left=False,
    )


def build_slide_13_positioning(prs: Presentation) -> None:
    build_standard_module_slide(
        prs,
        folio="Block 2  ·  Market Info：Market Positioning",
        page_num="p.11",
        kicker="BLOCK 2  ·  MARKET INFO (7/10)  ·  MARKET POSITIONING (CFTC TFF)",
        title="美國公債期貨籌碼分佈、多空擁擠度與集中度監控",
        subtitle="串接 CFTC TFF 期貨週報（快取 8 小時，可按「更新資料」重查），涵蓋 2Y 至 Ultra Bond 六大合約。",
        steps=[
            ("1. 選擇投資人類別", "依 Dealer、Asset Manager、Leveraged Funds 等類別，比較六類美債期貨淨口數與週變動。"),
            ("2. 判讀 52 / 156 期擁擠度分位", "以淨口數除以未平倉量 (OI) 計算歷史分位：\n≥90 分位標為多方擁擠、≤10 分位標為空方擁擠。"),
            ("3. 點選單一合約展開走勢與明細", "查看五類投資人淨部位走勢與「前四大交易人集中度」，評估籌碼踩踏風險。"),
            ("4. 搭配期貨面額與時差註記", "各合約面額與 DV01 敏感度不同，畫面提醒不宜直接加總口數，並標示週報發布時差。"),
        ],
        screenshot="positioning.png",
        takeaway_label="風控應用價值",
        takeaway_text="在進場前先確認市場是否已過度擁擠，避免在槓桿基金極端淨多/淨空時逆勢或追價承接。",
        shot_left=True,
    )


def build_slide_14_term_premium(prs: Presentation) -> None:
    build_standard_module_slide(
        prs,
        folio="Block 2  ·  Market Info：Term Premium",
        page_num="p.12",
        kicker="BLOCK 2  ·  MARKET INFO (8/10)  ·  TERM PREMIUM (NY FED ACM)",
        title="紐約聯準銀行 ACM 1Y–10Y 模型殖利率與期限溢酬拆解",
        subtitle="讀取 NY Fed ACM 日資料（快取 6 小時，可按「更新資料」重查），拆解長端利率驅動本質。",
        steps=[
            ("1. 選取目標天期（1Y 至 10Y）", "檢視該天期之模型殖利率、\n預期平均短率與期限溢酬（Term Premium）水準。"),
            ("2. 切換回看期間（3M / 1Y / 3Y / 5Y）", "連動主走勢圖與各天期歷史分位，觀察當前期限溢酬處於近年高檔或低檔。"),
            ("3. 核對分解變動表", "並列三者於所選期間之變動幅度及實際比較日期（遇非交易日最多回看七天）。"),
            ("4. 區分模型估計與盤中成交", "明確標示為 ACM 模型估計值（可能隨新資料修訂），用於結構判斷而非即時報價。"),
        ],
        screenshot="term_premium.png",
        takeaway_label="決策判讀價值",
        takeaway_text="清楚分辨長端殖利率上行究竟反映「升息預期升溫」還是「財政/供給風險補償擴大」。",
        shot_left=False,
    )


def build_slide_15_anomalies(prs: Presentation) -> None:
    build_standard_module_slide(
        prs,
        folio="Block 2  ·  Market Info：每日異常掃描",
        page_num="p.13",
        kicker="BLOCK 2  ·  MARKET INFO (9/10)  ·  每日跳動範圍異常掃描",
        title="四步驟系統化捕捉跨市場統計異常跳動",
        subtitle="自動比對「掃描日變動」與「過去正常日變動均值」，避免人工盯盤遺漏尾端異動。",
        steps=[
            ("1. 設定掃描參數", "於頂部設定「掃描日期」、基準日變動筆數（Lookback）與「平均日跳動倍數」門檻（如 2.0x）。"),
            ("2. 多維度篩選標的", "輸入商品名稱或 BBG 代碼搜尋，並依國家、商品類別與異常結果篩選縮小範圍。"),
            ("3. 檢視「每日異常商品清單」", "比較各標的當日跳動幅度、歷史正常均值與倍數比，優先聚焦高倍數異動項目。"),
            ("4. 點擊展開走勢對比圖", "點選任一異常商品，立即展開「前 N 筆正常變動 vs. 掃描日變動」比較圖與明細。"),
        ],
        screenshot="daily_anomalies.png",
        takeaway_label="盤中應用場景",
        takeaway_text="早盤快速定位前一日或當日出現極端波動的利率與匯率標的，區分單日雜訊與結構性反轉。",
        shot_left=True,
    )


def build_slide_16_backtest(prs: Presentation) -> None:
    build_standard_module_slide(
        prs,
        folio="Block 2  ·  Market Info：回測與機會",
        page_num="p.14",
        kicker="BLOCK 2  ·  MARKET INFO (10/10)  ·  回測與機會（145 商品 + Curve / 利差）",
        title="偏離掃描、研報原文核對與本金加減碼模擬",
        subtitle="開啟即自動掃描並配對近 30 天研報線索；支援動能/均值回歸、Curve (2s10s 等) 及跨國利差。",
        steps=[
            ("1. 設定「掃描範圍」與「策略與期間」", "選類別/國家、動能或均值回歸策略，於進階設定調整 Normal 筆數與來回成本後執行掃描。"),
            ("2. 切換「偏離掃描 / 機會觀察 / 績效排行」", "一鍵篩選「研究 × 異常行情」或「偏離 ≥ 2σ」，旁側看腿貢獻分解與正常區間圖。"),
            ("3. 按「查找原因與持續性證據」核對 PDF", "自動比對前 90 天研報原文頁碼與消退條件，確認原因存在才設定確認日與有效日。"),
            ("4. 展開「本金模擬（含加碼 vs. 無加碼基準）」", "設定 DV01 與 20 日標準差停損/加碼門檻，比較加權損益與最大回撤曲線（實線 vs 虛線）。"),
        ],
        screenshot="backtest.png",
        takeaway_label="風控嚴謹設計",
        takeaway_text="強制檢查不可藉新增本金稀釋已觸及之停損，且只在原因確認日之後產生模擬交易，杜絕未來視角。",
        shot_left=False,
    )


# ═══════════════════════════════════════════════════════════════════════════════
# BLOCK 4: Trader Daily — 績效表現 -> Trade Sheet -> 每日複盤 (p.17–p.19)
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_17_positions(prs: Presentation) -> None:
    build_standard_module_slide(
        prs,
        folio="Block 4  ·  Trader Daily：績效表現",
        page_num="p.17",
        kicker="BLOCK 4  ·  TRADER DAILY (1/3)  ·  績效表現 (POSITIONS)",
        title="三來源損益總覽：Murex 人工帳本、BBG 估算與 Curve 逐批",
        subtitle="上方「績效總覽」統一呈現 Daily / Weekly / Monthly / Yearly 損益、本年累積圖與獲利排行。",
        steps=[
            ("1. 切換「人工帳本」（Murex / 債券損益日報）", "自動讀取每日 Excel 損益與 LIVE 持倉快照；缺日報時明示最近報表日，絕不跨日重複相加。"),
            ("2. 切換「BBG 估算」與「手動登錄」", "按「更新 BBG 行情」估算債券/利率/期貨損益；手動登錄支援逐日五項損益組成與 CSV 匯入。"),
            ("3.「Curve 組合總覽」與逐批成交", "支援利率 DV01 按台北時間依序登錄開倉/加碼/減碼/平倉，並以加權成本計算已平倉價差。"),
            ("4. 刪除 / 復原與「Carry 試算」", "誤輸部位可刪除並隨時於「已刪除」復原；下方亦可展開 Carry & Roll-down 試算。"),
        ],
        screenshot="positions.png",
        takeaway_label="稽核與防呆機制",
        takeaway_text="不同損益來源與幣別嚴格分開統計不混加；無法超額平倉或先加碼後開倉，原紀錄皆保留核對。",
        shot_left=True,
    )


def build_slide_18_trades(prs: Presentation) -> None:
    build_standard_module_slide(
        prs,
        folio="Block 4  ·  Trader Daily：Trade Sheet",
        page_num="p.18",
        kicker="BLOCK 4  ·  TRADER DAILY (2/3)  ·  TRADE SHEET (TRADES)",
        title="開倉前 Carry & Roll-down 試算與成交轉部位",
        subtitle="保存策略假說、催化事件、失效條件與退出計畫，於開倉前即量化評估持有收益。",
        steps=[
            ("1. 接收研報主題或手動新增「預計交易腿」", "可填入公債、期貨（按同國同天期現券試算）或 IRS/OIS 方向、本金與整腿 DV01。"),
            ("2. 檢視「開倉前 Carry & Roll-down」", "自動讀取 Bloomberg 日線（或手填曲線），試算 1W、1M、3M、6M 之 Carry、Roll-down 與損平。"),
            ("3. 保存計畫並追蹤「已保存交易計畫」", "將交易假說、失效條件與預計出場基準存檔，供審核追蹤。"),
            ("4. 成交後按「確認成交並轉入部位」", "核對實際成交價格與本金後建立部位\n（多腿自動建立 Curve 組合），\n不會自動對外送單。"),
        ],
        screenshot="trades.png",
        takeaway_label="作業安全邊界",
        takeaway_text="已有來源部位的計畫改顯示「查看已建立部位」，避免重複轉入覆寫成交或重開已關閉部位。",
        shot_left=False,
    )


def build_slide_19_review_workflow(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "Block 4  ·  Trader Daily：每日複盤 & 全日作業節奏", "p.19")

    add_text(slide, MARGIN_X, Inches(0.82), Inches(7.5), Inches(0.30), "BLOCK 4  ·  TRADER DAILY (3/3)  ·  每日複盤與全日動線", size=14, color=CRIMSON, bold=True)
    add_text(slide, MARGIN_X, Inches(1.14), Inches(7.8), Inches(0.45), "盤後複盤操作方式與交易室每日四階段節奏", size=22, color=INK, bold=True)

    add_hline(slide, MARGIN_X, Inches(1.70), Inches(8.1), color=INK, thickness_pt=1.0)
    add_text(slide, MARGIN_X, Inches(1.82), Inches(8.1), Inches(0.32), "「每日複盤」如何使用", size=15, color=CRIMSON, bold=True)
    add_text(
        slide, MARGIN_X, Inches(2.16), Inches(8.1), Inches(1.2),
        "收盤後於「每日複盤」填寫市場關鍵驅動因子、執行檢討與明日觀察重點，保存後自動歸檔至「已保存紀錄」形成長期交易日誌。",
        size=14, color=INK, line_spacing=1.28,
    )
    add_screenshot(slide, "review.png", Inches(9.18), Inches(0.84), Inches(3.40), zoom_title="每日複盤 (Review)", page_num="p.19")

    axis_y = Inches(4.75)
    add_hline(slide, MARGIN_X, axis_y, CONTENT_W, color=INK, thickness_pt=1.5)

    stages = [
        ("08:00", "盤前定調", "資料管理 · 總覽 · 快訊 · Funding", "確認核對與連線；掃描 12M 熱力圖與六幣別水位。", True),
        ("09:30", "研判掃描", "地圖 · Pricing · Surprise · 異常", "檢視央行定價、數據驚喜事件窗與異常跳動。", False),
        ("11:30", "調度建單", "FX Swap · 回測 · 報告 · Trade", "資金組算 CIP/Basis；利率組本金模擬並算 Carry。", True),
        ("17:30", "檢討沉澱", "績效表現 · 每日複盤", "核對 Murex 帳本與 BBG 損益，\n保存複盤紀錄。", False),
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
# BLOCK 5: 資料管理 (p.20) — Independent Data Governance & Controls
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_20_data_controls(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)

    panel_w = Inches(4.55)
    add_rect(slide, Inches(0), Inches(0), panel_w, SLIDE_H, INK)

    add_text(slide, MARGIN_X, Inches(0.28), Inches(3.55), Inches(0.32), "SINOPAC RATES DESK", size=14, color=MUTED, bold=True)
    add_hline(slide, MARGIN_X, Inches(0.66), Inches(3.55), color=RULE_DARK, thickness_pt=0.75)

    add_text(slide, MARGIN_X, Inches(0.88), Inches(3.4), Inches(0.32), "BLOCK 5  ·  獨立資料治理底座", size=14, color=WHITE, bold=True)
    add_text(
        slide, MARGIN_X, Inches(1.25), Inches(3.4), Inches(1.15),
        "資料管理與\n全域控制列",
        size=28, color=WHITE, bold=True, line_spacing=1.15,
    )
    add_rect(slide, MARGIN_X, Inches(2.55), Inches(1.2), Pt(2.5), CRIMSON)
    add_text(
        slide, MARGIN_X, Inches(2.82), Inches(3.4), Inches(1.15),
        "獨立於交易執行之外，負責連線診斷與資料核實；異常時即刻清除舊畫面。",
        size=14, color=MUTED, line_spacing=1.35,
    )
    add_screenshot(slide, "data.png", MARGIN_X, Inches(4.15), Inches(3.55), border_color=RULE_DARK, zoom_title="資料管理與全域控制列", page_num="p.20")

    rx = Inches(4.90)
    rw = Inches(7.683)
    add_text(slide, rx, Inches(0.28), Inches(6.0), Inches(0.32), "Block 5  ·  資料管理與全域控制列", size=14, color=SLATE, bold=True)
    add_text(slide, Inches(10.8), Inches(0.28), Inches(1.783), Inches(0.32), "p.20", font_name=FONT_SERIF, size=14, color=CRIMSON, bold=True, align=PP_ALIGN.RIGHT)
    add_hline(slide, rx, Inches(0.66), rw, color=RULE, thickness_pt=0.75)

    add_text(slide, rx, Inches(0.88), rw, Inches(0.35), "如何使用全域控制與「資料管理」分頁", size=15, color=CRIMSON, bold=True)

    controls = [
        (
            "1. 確認連線：左下角燈號與頂部控制列",
            "查看 Windows / Parallels / 內網 SSH 連線狀態；斷線時點擊「重新連線本機服務」或「重新連線 Bloomberg」，背景輪詢至恢復。",
        ),
        (
            "2. 來源核對徽章：Header 右側狀態標籤",
            "確認顯示「來源核對完成」；懸停標籤可檢視待核對觀測值與央行發言數量，避免引用未查核數據。",
        ),
        (
            "3. 一鍵增量刷新：「更新數據」與「更新券報」",
            "執行增量更新並顯示即時進度，部分失敗時保留已完成項目。",
        ),
        (
            "4. 深度稽核：「資料管理」分頁",
            "檢視 SQLite 資料庫狀態、完整查核清單與更新紀錄供風控抽查。",
        ),
    ]
    cy = Inches(1.38)
    for idx, (head, desc) in enumerate(controls):
        add_hline(slide, rx, cy, rw, color=INK if idx == 0 else RULE, thickness_pt=1.0 if idx == 0 else 0.75)
        add_text(slide, rx, cy + Inches(0.14), rw, Inches(0.35), head, size=15, color=INK, bold=True)
        add_text(slide, rx, cy + Inches(0.54), rw, Inches(0.75), desc, size=14, color=SLATE, line_spacing=1.28)
        cy += Inches(1.42)


# ═══════════════════════════════════════════════════════════════════════════════
# p.21: Closing — Minimalist Executive Sign-off
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_21_closing(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, INK)
    add_folio(slide, "總結與核心價值", "p.21", dark=True)

    add_text(
        slide, MARGIN_X, Inches(1.40), Inches(11.2), Inches(1.4),
        "讓每一次利率與資金決策，\n都有據可查、有脈絡可循。",
        size=34, color=WHITE, bold=True, line_spacing=1.25,
    )
    add_rect(slide, MARGIN_X, Inches(3.15), Inches(1.8), Pt(3), CRIMSON)

    add_text(slide, MARGIN_X, Inches(3.52), Inches(9.5), Inches(0.42), "五大區塊導入成果總結", size=15, color=MUTED, bold=True)

    takeaways = [
        ("Funding Market", "六幣別 Funding 與 11 個 FX Swap 模組管理換匯、基差與 Turn 成本。"),
        ("Market Info 閉環", "整合央行定價、數據驚喜、籌碼、期限溢酬、異常掃描與本金回測。"),
        ("Trader Daily & 治理", "Murex 帳本、Carry 試算、複盤與獨立資料核實保護，杜絕過期風險。"),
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


def add_hotspot(slide, left, top, width, height, target_slide) -> None:
    """Add a transparent clickable rectangle hotspot for universal PowerPoint/Keynote slide-jump support."""
    spot = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, left, top, width, height)
    spot.fill.background()
    spot.line.fill.background()
    spot.click_action.target_slide = target_slide


def build_zoom_slides(prs: Presentation) -> None:
    """Create full-screen interactive zoom slides for every screenshot and wire bidirectional click links."""
    for source_slide, src_pic, filename, zoom_title, page_num in ZOOM_QUEUE:
        img_path = SHOTS_DIR / filename
        if not img_path.exists():
            continue
        zslide = prs.slides.add_slide(prs.slide_layouts[6])
        set_bg(zslide, INK)

        add_text(
            zslide,
            MARGIN_X,
            Inches(0.20),
            Inches(7.8),
            Inches(0.32),
            f"放大檢視  ·  {zoom_title}",
            size=14,
            color=MUTED,
            bold=True,
        )
        ret_tb = add_text(
            zslide,
            Inches(8.8),
            Inches(0.20),
            Inches(3.783),
            Inches(0.32),
            f"點擊畫面或此處返回 {page_num}",
            size=14,
            color=WHITE,
            bold=True,
            align=PP_ALIGN.RIGHT,
        )
        ret_tb.click_action.target_slide = source_slide
        add_hotspot(zslide, Inches(8.8), Inches(0.15), Inches(3.85), Inches(0.42), source_slide)

        zpic = zslide.shapes.add_picture(str(img_path), Inches(0), Inches(0.66), height=Inches(6.60))
        if zpic.width > Inches(12.2):
            ratio = Inches(12.2) / zpic.width
            zpic.width = Inches(12.2)
            zpic.height = int(zpic.height * ratio)
            zpic.top = int(Inches(0.66) + (Inches(6.60) - zpic.height) // 2)
        zpic.left = int((SLIDE_W - zpic.width) // 2)
        zpic.line.color.rgb = RULE_DARK
        zpic.line.width = Pt(0.75)
        zpic.click_action.target_slide = source_slide
        add_hotspot(zslide, zpic.left, zpic.top, zpic.width, zpic.height, source_slide)

        src_pic.click_action.target_slide = zslide
        add_hotspot(source_slide, src_pic.left, src_pic.top, src_pic.width, src_pic.height, zslide)


def create_executive_overview_ppt(output_path: str | Path | None = None) -> Path:
    """Generate the 21-slide Contiguous 5-Block Executive Overview & User Guide PPTX."""
    ZOOM_QUEUE.clear()
    prs = Presentation()
    prs.slide_width = SLIDE_W
    prs.slide_height = SLIDE_H

    # Intro
    build_slide_01_cover(prs)
    build_slide_02_thesis(prs)

    # Block 1: 總覽與每日市場快訊
    build_slide_03_overview(prs)
    build_slide_04_market_brief(prs)

    # Block 2: Market Info
    build_slide_07_market_overview(prs)
    build_slide_08_market_deep_dive(prs)
    build_slide_09_reports(prs)
    build_slide_10_products(prs)
    build_slide_11_pricing(prs)
    build_slide_12_surprise(prs)
    build_slide_13_positioning(prs)
    build_slide_14_term_premium(prs)
    build_slide_15_anomalies(prs)
    build_slide_16_backtest(prs)

    # Block 3: Funding Market
    build_slide_05_fx_liquidity(prs)
    build_slide_06_funding(prs)

    # Block 4: Trader Daily
    build_slide_17_positions(prs)
    build_slide_18_trades(prs)
    build_slide_19_review_workflow(prs)

    # Block 5: 資料管理
    build_slide_20_data_controls(prs)

    # Closing
    build_slide_21_closing(prs)

    # Interactive click-to-zoom slides (hidden from linear advance, linked bidirectionally)
    build_zoom_slides(prs)

    target = Path(output_path) if output_path else Path(DATA_DIR) / "AI_Rates_Dashboard_Executive_Overview.pptx"
    target.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(target))
    print(f"[SUCCESS] Executive Overview PPT generated: {target}")
    print(f"[INFO] Total slides: {len(prs.slides)} (21 main + {len(ZOOM_QUEUE)} zoom)")
    print(f"[INFO] File size: {target.stat().st_size:,} bytes")
    return target


if __name__ == "__main__":
    create_executive_overview_ppt()
