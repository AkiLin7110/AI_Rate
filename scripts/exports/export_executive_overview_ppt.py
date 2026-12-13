#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AI Rates Dashboard — Executive Overview & Detailed User Guide PPTX Generator
Target Audience: Management / Head of Desk
Focus: Step-by-Step Visual Pairing (Every Key Step Paired with Its Exact Dashboard Screenshot),
       Contiguous 5-Block Sidebar Order, and Interactive Click-to-Zoom Slides.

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

ZOOM_QUEUE: list[tuple] = []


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


def build_two_step_pair_slide(
    prs: Presentation,
    *,
    folio: str,
    page_num: str,
    kicker: str,
    title: str,
    left_step: tuple[str, str, str],
    right_step: tuple[str, str, str],
) -> None:
    """Pair two steps side-by-side, each directly above its own matching Dashboard screenshot."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, folio, page_num)

    add_text(slide, MARGIN_X, Inches(0.78), CONTENT_W, Inches(0.28), kicker, size=14, color=CRIMSON, bold=True)
    add_text(slide, MARGIN_X, Inches(1.08), CONTENT_W, Inches(0.45), title, size=23, color=INK, bold=True)
    add_hline(slide, MARGIN_X, Inches(1.60), CONTENT_W, color=INK, thickness_pt=1.0)

    col_w = Inches(5.65)
    for idx, (x, (st_title, st_desc, shot_file)) in enumerate([
        (MARGIN_X, left_step),
        (Inches(6.933), right_step),
    ]):
        add_text(slide, x, Inches(1.74), col_w, Inches(0.32), st_title, size=15, color=CRIMSON, bold=True)
        add_text(slide, x, Inches(2.10), col_w, Inches(1.10), st_desc, size=14, color=SLATE, line_spacing=1.22)
        add_screenshot(slide, shot_file, x, Inches(3.32), col_w, zoom_title=st_title, page_num=page_num)
        if idx == 0:
            add_vline(slide, Inches(6.66), Inches(1.74), Inches(5.35), color=RULE, thickness_pt=0.75)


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
    """Asymmetric editorial layout for focused single-screen modules."""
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
        "全功能操作詳解與實機畫面指南",
        size=36, color=WHITE, bold=True, line_spacing=1.1,
    )
    add_rect(slide, MARGIN_X, Inches(3.58), Inches(1.8), Pt(3), CRIMSON)

    add_text(
        slide, MARGIN_X, Inches(3.90), Inches(10.8), Inches(1.1),
        "依工作台左側五大區塊順序，每個操作步驟皆直接搭配對應 Dashboard 實機截圖，\n放映時點擊任一畫面即可全螢幕放大檢視。",
        size=16, color=MUTED, line_spacing=1.4,
    )

    add_hline(slide, MARGIN_X, Inches(5.65), CONTENT_W, color=RULE_DARK, thickness_pt=0.75)
    footer_cols = [
        ("01  總覽與 Market Info", "總覽快訊、地圖、商品、定價與回測"),
        ("02  Funding Market", "FX Swap（11 子頁）× Funding"),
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
        "依側欄順序展開\n五大功能區塊\n逐點配圖詳解",
        size=27, color=INK, bold=True, line_spacing=1.18,
    )
    add_text(
        slide, MARGIN_X, Inches(3.22), lw, Inches(1.3),
        "完全對應 Dashboard 左側選單順序，且每個步驟皆附實機畫面（點擊可放大）。",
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
        ("01", "總覽與每日市場快訊（p.3–6）", "總覽刷新/熱力圖下鑽，與全球新聞跨資產影響及中文重點。"),
        ("02", "Market Info（p.7–20）", "國際政治、國家地圖 9 子頁、研報、商品、\n定價、驚喜、籌碼、溢酬與回測。"),
        ("03", "Funding Market（p.21–23）", "FX Swap（CIP/Basis/監控/晨會摘要）與六幣別 Funding Dashboard。"),
        ("04", "Trader Daily（p.24–26）", "績效表現（Murex/Curve）、Trade Sheet（Carry 試算）與每日複盤。"),
        ("05", "資料管理（p.27）", "獨立資料治理底座：Bloomberg 連線控制、來源核對與 SQLite 稽核。"),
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
# BLOCK 1: 總覽與每日市場快訊 (p.3–p.6) — Each point paired with exact screenshot
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_03_overview_1(prs: Presentation) -> None:
    build_two_step_pair_slide(
        prs,
        folio="Block 1  ·  總覽 (1/2)",
        page_num="p.3",
        kicker="BLOCK 1  ·  總覽 (OVERVIEW)  ·  STEPS 1 & 2",
        title="總覽（一）：本日刷新內容與最新已核實經濟數據",
        left_step=(
            "1. 檢視「本日刷新內容」",
            "只列出刷新前後確實新增或變更的合格項目，\n未變動資料不誤標為新訊息，避免誤判。",
            "overview_today.png",
        ),
        right_step=(
            "2. 切換「最新已核實經濟數據」類別",
            "在通膨（含 PCE/RPI）、成長、就業與薪資間切換，\n每張卡片標明統計期間、官方版本與來源連結。",
            "overview_inflation.png",
        ),
    )


def build_slide_04_overview_2(prs: Presentation) -> None:
    build_two_step_pair_slide(
        prs,
        folio="Block 1  ·  總覽 (2/2)",
        page_num="p.4",
        kicker="BLOCK 1  ·  總覽 (OVERVIEW)  ·  STEPS 3 & 4",
        title="總覽（二）：12 個月宏觀熱力圖與格位下鑽明細",
        left_step=(
            "3. 切換「Heatmap」檢視 12 個月矩陣",
            "橫向為過去 12 個月、縱向為七大市場，\n快速比較各國通膨、成長與政策緊縮/寬鬆壓力。",
            "overview_heatmap.png",
        ),
        right_step=(
            "4. 點擊熱力圖格位下鑽明細",
            "點選任一格即展開該月數值、官方版本與依據，\n再按「顯示所有國家」即可還原全市場視圖。",
            "overview_heatmap_detail.png",
        ),
    )


def build_slide_05_brief_1(prs: Presentation) -> None:
    build_two_step_pair_slide(
        prs,
        folio="Block 1  ·  每日市場快訊 (1/2)",
        page_num="p.5",
        kicker="BLOCK 1  ·  每日市場快訊 (MARKET BRIEF)  ·  STEPS 1 & 2",
        title="每日市場快訊（一）：條件篩選與跨資產影響整理",
        left_step=(
            "1. 設定截至日期、期間與市場分類",
            "選近 1/3/7 日與 Global/UK/EUR/Asia 分類，\n並可依新聞來源與七大影響主題精準篩選。",
            "brief_top.png",
        ),
        right_step=(
            "2. 展開「跨資產影響整理」",
            "依目前篩選結果列出前三大影響主題，\n逐則展開利率、債券及匯率之傳導與成立條件。",
            "brief_impact.png",
        ),
    )


def build_slide_06_brief_2(prs: Presentation) -> None:
    build_two_step_pair_slide(
        prs,
        folio="Block 1  ·  每日市場快訊 (2/2)",
        page_num="p.6",
        kicker="BLOCK 1  ·  每日市場快訊 (MARKET BRIEF)  ·  STEPS 3 & 4",
        title="每日市場快訊（二）：繁體中文重點與同日市場表現",
        left_step=(
            "3. 閱讀「個別市場新聞總結 · 繁體中文重點」",
            "整合最新 20 則消息提煉共同主軸與分歧，\n每段皆附原始新聞來源連結供即時查證。",
            "market_brief.png",
        ),
        right_step=(
            "4. 對照「同日市場表現」並跳轉",
            "並列既有 Bloomberg 日線公債、股市與匯率表現，\n點擊右上「查看商品行情」直接導向商品反應。",
            "brief_perf.png",
        ),
    )


# ═══════════════════════════════════════════════════════════════════════════════
# BLOCK 2: Market Info (p.7–p.19)
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_07_international_market(prs: Presentation) -> None:
    build_two_step_pair_slide(
        prs,
        folio="Block 2  ·  Market Info：國際政治與國家地圖 (1. 總覽)",
        page_num="p.7",
        kicker="BLOCK 2  ·  MARKET INFO (1/14)  ·  國際政治 & 國家地圖：1. 總覽",
        title="國際政治與互動 & 國家市場地圖（一）：總覽",
        left_step=(
            "「國際政治與互動」分層追蹤",
            "追蹤 EU-US 貿易、國防融資與 NATO 支出，\n右側同步列出 G20/IMF/Jackson Hole 會議曆。",
            "international.png",
        ),
        right_step=(
            "1. 國家地圖「總覽」：七國摘要與決議",
            "切換 US/UK/EA/DE/FR/IT/ES 看四大摘要卡、\n已核對央行決議與本國最近刷新變更。",
            "market.png",
        ),
    )


def build_slide_08_market_macro_cb(prs: Presentation) -> None:
    build_two_step_pair_slide(
        prs,
        folio="Block 2  ·  Market Info：國家地圖 (2. Macro / 3. 央行)",
        page_num="p.8",
        kicker="BLOCK 2  ·  MARKET INFO (2/14)  ·  國家地圖：2. MACRO & 3. 央行",
        title="國家市場地圖（二）：Macro 調薪排程與央行立場",
        left_step=(
            "2.「Macro」指標序列與調薪協商排程",
            "檢視完整序列、12M 熱力圖與調薪協商制度，\n明確區分協約到期日、最低工資與統計發布日。",
            "market_wage.png",
        ),
        right_step=(
            "3.「央行」決議投票與通膨廣度",
            "查閱委員投票、官員鷹鴿立場（附證據日期），\n及 ECB 15 輪值票與 21/27 票通膨廣度比較。",
            "market_cb.png",
        ),
    )


def build_slide_09_market_forecast_fiscal(prs: Presentation) -> None:
    build_two_step_pair_slide(
        prs,
        folio="Block 2  ·  Market Info：國家地圖 (4. 央行預測 / 5. 財政)",
        page_num="p.9",
        kicker="BLOCK 2  ·  MARKET INFO (3/14)  ·  國家地圖：4. 央行預測路徑 & 5. 財政",
        title="國家市場地圖（三）：央行預測路徑與財政標售",
        left_step=(
            "4.「央行預測路徑」歷次版本比對",
            "並列 Fed/BoE/ECB 本次、上次與修正百分點，\n同期間同情境相減，不混作政策承諾。",
            "market_forecast.png",
        ),
        right_step=(
            "5.「財政」發債標售與跨境資金流",
            "切換「公債標售」看近 6/12/24 場倍數與供給，\n並查美國 TIC（含台灣）及 ECB 跨境資金流。",
            "market_fiscal.png",
        ),
    )


def build_slide_10_market_regional_politics(prs: Presentation) -> None:
    build_two_step_pair_slide(
        prs,
        folio="Block 2  ·  Market Info：國家地圖 (6. 區域 / 7. 政治)",
        page_num="p.10",
        kicker="BLOCK 2  ·  MARKET INFO (4/14)  ·  國家地圖：6. 區域與產業 & 7. 政治風險地圖",
        title="國家市場地圖（四）：區域經濟地圖與政治風險",
        left_step=(
            "6.「區域與產業」152 選區與 805 成分股",
            "依 GDP/GVA 或薪資分位著色，點選區域展開\n比較表，下方可搜尋七大指數成分股營收。",
            "market_regional.png",
        ),
        right_step=(
            "7.「政治風險地圖」149 筆首長名冊",
            "切換「各區執政黨」與「綜合監測」，地圖或清單\n點選即顯示執政組成、日期與官方來源。",
            "market_politics.png",
        ),
    )


def build_slide_11_market_energy_calendar(prs: Presentation) -> None:
    build_two_step_pair_slide(
        prs,
        folio="Block 2  ·  Market Info：國家地圖 (8. 能源 / 9. Calendar)",
        page_num="p.11",
        kicker="BLOCK 2  ·  MARKET INFO (5/14)  ·  國家地圖：8. 能源風險 & 9. CALENDAR",
        title="國家市場地圖（五）：能源風險與統一事件曆",
        left_step=(
            "8.「能源風險」價格與供應傳導",
            "追蹤天然氣、電力價格與能源供應結構指標，\n評估對各國通膨與工業成本之邊際影響。",
            "market_energy.png",
        ),
        right_step=(
            "9.「Calendar」123 筆統一核實事件曆",
            "整合數據、央行、標售、選舉與調薪事件，\n點選上方彩色類型標籤即可交叉篩選。",
            "market_calendar.png",
        ),
    )


def build_slide_12_reports(prs: Presentation) -> None:
    build_standard_module_slide(
        prs,
        folio="Block 2  ·  Market Info：報告與 Commentary",
        page_num="p.12",
        kicker="BLOCK 2  ·  MARKET INFO (6/14)  ·  報告與 COMMENTARY",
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
        shot_left=False,
    )


def build_slide_12_products_1(prs: Presentation) -> None:
    build_two_step_pair_slide(
        prs,
        folio="Block 2  ·  Market Info：商品反應 (1/2)",
        page_num="p.13",
        kicker="BLOCK 2  ·  MARKET INFO (7/14)  ·  商品反應 STEPS 1 & 2",
        title="商品反應（一）：利率公債 / Swap Spread 與 Credit",
        left_step=(
            "1.「利率」切換公債 / IRS·OIS / Swap Spread",
            "涵蓋 1Y–30Y 公債與 SOFR/SONIA/EUR IRS，\nSwap Spread 自動算同日同天期利差 (bp)。",
            "products.png",
        ),
        right_step=(
            "2.「Credit」檢視 OAS、CDX 與 iTraxx",
            "依美/歐/英切換公司債 OAS、CDX IG、\niTraxx Main/Crossover 5Y 與含息總報酬。",
            "products_credit.png",
        ),
    )


def build_slide_13_products_2(prs: Presentation) -> None:
    build_standard_module_slide(
        prs,
        folio="Block 2  ·  Market Info：商品反應 (2/2)",
        page_num="p.14",
        kicker="BLOCK 2  ·  MARKET INFO (8/14)  ·  商品反應 STEPS 3 & 4",
        title="商品反應（二）：FX Swap 市場 30 商品與來源核對",
        subtitle="列出 6 幣對（EUR/GBP/JPY/AUD/NZD/SGD）1W–1Y 原生遠期點，並支援一鍵跳轉深度研究。",
        steps=[
            ("3. 檢視「FX Swap 市場 · 遠期點」", "表格旁附「研究重點 · Desk 判讀」引用報告原句與頁碼，並提示 USD/SGD points 反向方向。"),
            ("4. 按「開啟 FX Swap 流動性」跳轉", "點擊按鈕自動帶入當前選定幣對並切換至 Funding Market 下的 FX Swap 工作台。"),
            ("5. 按「更新 Bloomberg 行情」補齊日線", "背景補齊近六個月日頻資料，離開頁面不中斷；超過七日缺口自動標示偏舊。"),
            ("6. 展開「Bloomberg 來源」", "每列皆可展開核對代碼、欄位、擷取時間與版本，與回測共用底層歷史庫。"),
        ],
        screenshot="products_fxswap.png",
        takeaway_label="涵蓋規模",
        takeaway_text="全模組共 145 項商品（48 公債、24 IRS/OIS、\n48 Swap Spread、7 股市、5 匯率、13 Credit）。",
        shot_left=True,
    )


def build_slide_14_pricing(prs: Presentation) -> None:
    build_standard_module_slide(
        prs,
        folio="Block 2  ·  Market Info：Central Bank Pricing",
        page_num="p.15",
        kicker="BLOCK 2  ·  MARKET INFO (9/14)  ·  CENTRAL BANK PRICING",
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
        shot_left=False,
    )


def build_slide_15_surprise(prs: Presentation) -> None:
    build_standard_module_slide(
        prs,
        folio="Block 2  ·  Market Info：Economic Surprise",
        page_num="p.16",
        kicker="BLOCK 2  ·  MARKET INFO (10/14)  ·  ECONOMIC SURPRISE",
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
        shot_left=True,
    )


def build_slide_16_positioning(prs: Presentation) -> None:
    build_standard_module_slide(
        prs,
        folio="Block 2  ·  Market Info：Market Positioning",
        page_num="p.17",
        kicker="BLOCK 2  ·  MARKET INFO (11/14)  ·  MARKET POSITIONING (CFTC TFF)",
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
        shot_left=False,
    )


def build_slide_17_term_premium(prs: Presentation) -> None:
    build_standard_module_slide(
        prs,
        folio="Block 2  ·  Market Info：Term Premium",
        page_num="p.18",
        kicker="BLOCK 2  ·  MARKET INFO (12/14)  ·  TERM PREMIUM (NY FED ACM)",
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
        shot_left=True,
    )


def build_slide_18_anomalies(prs: Presentation) -> None:
    build_standard_module_slide(
        prs,
        folio="Block 2  ·  Market Info：每日異常掃描",
        page_num="p.19",
        kicker="BLOCK 2  ·  MARKET INFO (13/14)  ·  每日跳動範圍異常掃描",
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
        shot_left=False,
    )


def build_slide_19_backtest(prs: Presentation) -> None:
    build_standard_module_slide(
        prs,
        folio="Block 2  ·  Market Info：回測與機會",
        page_num="p.20",
        kicker="BLOCK 2  ·  MARKET INFO (14/14)  ·  回測與機會（145 商品 + Curve / 利差）",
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
        shot_left=True,
    )


# ═══════════════════════════════════════════════════════════════════════════════
# BLOCK 3: Funding Market (p.20–p.22) — Paired Step + Screenshot
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_20_fx_1(prs: Presentation) -> None:
    build_two_step_pair_slide(
        prs,
        folio="Block 3  ·  Funding Market：FX Swap (1/2)",
        page_num="p.21",
        kicker="BLOCK 3  ·  FUNDING MARKET (1/3)  ·  FX SWAP 總覽與定價",
        title="FX Swap（一）：五幣對研究總覽與 CIP 定價試算",
        left_step=(
            "1. 五幣對總覽、XCCY 框架與 2027 季節性",
            "比較 EUR/GBP/AUD/NZD/SGD 資金機制，\n並切換 1y1y/3y2y/5y5y forward basis 季節方向。",
            "fx_liquidity.png",
        ),
        right_step=(
            "2. CIP 定價試算與 Local Funding Basis",
            "依 ACT/360 vs 365F 試算 90 天案例，並帶入\nBBG 遠期點與 OIS 反推本地融資基差。",
            "fx_cip.png",
        ),
    )


def build_slide_21_fx_2(prs: Presentation) -> None:
    build_two_step_pair_slide(
        prs,
        folio="Block 3  ·  Funding Market：FX Swap (2/2)",
        page_num="p.22",
        kicker="BLOCK 3  ·  FUNDING MARKET (2/3)  ·  FX SWAP 監控與晨會",
        title="FX Swap（二）：每日監控情境診斷與 90 秒晨會摘要",
        left_step=(
            "3. 每日監控 · 情境診斷與跨年進場日曆",
            "串接 Fed/ECB/BoE 指標、跨年歐/加進場日曆，\n並含 AUD 發債 Flow 與 Kangaroo 事件回測。",
            "fx_monitor.png",
        ),
        right_step=(
            "4. 90 秒晨會摘要模板與逐筆 RFQ 指引",
            "一鍵帶入結構化晨會模板於編輯區微調，\n完成後直接一鍵複製貼入晨會群組或報告。",
            "fx_brief.png",
        ),
    )


def build_slide_22_funding(prs: Presentation) -> None:
    build_two_step_pair_slide(
        prs,
        folio="Block 3  ·  Funding Market：Funding Dashboard",
        page_num="p.23",
        kicker="BLOCK 3  ·  FUNDING MARKET (3/3)  ·  XCCY GLOBAL FUNDING",
        title="Funding Dashboard：六幣別摘要訊號與資金指標明細",
        left_step=(
            "1. 檢視六幣別摘要卡與偏緊/偏鬆訊號",
            "比較 USD/EUR/JPY/CAD/GBP/CHF 鬆緊指標數，\n產出 JSON 後按「重新讀取 Funding 資料」更新。",
            "funding.png",
        ),
        right_step=(
            "2. 搜尋指標/Ticker 與判讀百分位",
            "輸入 SOFR、reserves 等關鍵字即時過濾，\n核對 1M/3M/1Y 變動、pct_rank 色階與 emp_pct。",
            "funding_detail.png",
        ),
    )


# ═══════════════════════════════════════════════════════════════════════════════
# BLOCK 4: Trader Daily (p.23–p.25) — Paired Step + Screenshot
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_23_positions(prs: Presentation) -> None:
    build_two_step_pair_slide(
        prs,
        folio="Block 4  ·  Trader Daily：績效表現",
        page_num="p.24",
        kicker="BLOCK 4  ·  TRADER DAILY (1/3)  ·  績效表現 (POSITIONS)",
        title="績效表現：三來源損益總覽與 Curve 組合逐批成交",
        left_step=(
            "1. 切換「人工帳本 / BBG 估算 / 手動登錄」",
            "統一呈現 Daily/Weekly/Monthly/Yearly 損益，\n含 Murex 日報持倉、本年累積圖與獲利排行。",
            "positions.png",
        ),
        right_step=(
            "2.「Curve 組合總覽」與利率 DV01 逐批成交",
            "支援開倉/加碼/減碼/平倉按台北時間逐批登錄，\n並可刪除或於「已刪除」清單復原部位。",
            "positions_curve.png",
        ),
    )


def build_slide_24_trades(prs: Presentation) -> None:
    build_two_step_pair_slide(
        prs,
        folio="Block 4  ·  Trader Daily：Trade Sheet",
        page_num="p.25",
        kicker="BLOCK 4  ·  TRADER DAILY (2/3)  ·  TRADE SHEET (TRADES)",
        title="Trade Sheet：預計交易計畫與開倉前 Carry & Roll-down 試算",
        left_step=(
            "1. 建立「預計交易腿」與「已保存交易計畫」",
            "接收研報主題或手動輸入假說與失效條件，\n成交後按「確認成交並轉入部位」建立持倉。",
            "trades.png",
        ),
        right_step=(
            "2. 展開「開倉前 Carry & Roll-down 試算」",
            "自動讀取 BBG 日線（或手填曲線），於開倉前\n即時試算 1W–6M 騎乘、Carry 與損平變動。",
            "trades_carry.png",
        ),
    )


def build_slide_25_review_workflow(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, PAPER)
    add_folio(slide, "Block 4  ·  Trader Daily：每日複盤 & 全日作業節奏", "p.26")

    add_text(slide, MARGIN_X, Inches(0.82), Inches(7.5), Inches(0.30), "BLOCK 4  ·  TRADER DAILY (3/3)  ·  每日複盤與全日動線", size=14, color=CRIMSON, bold=True)
    add_text(slide, MARGIN_X, Inches(1.14), Inches(7.8), Inches(0.45), "盤後複盤操作方式與交易室每日四階段節奏", size=22, color=INK, bold=True)

    add_hline(slide, MARGIN_X, Inches(1.70), Inches(8.1), color=INK, thickness_pt=1.0)
    add_text(slide, MARGIN_X, Inches(1.82), Inches(8.1), Inches(0.32), "「每日複盤」如何使用", size=15, color=CRIMSON, bold=True)
    add_text(
        slide, MARGIN_X, Inches(2.16), Inches(8.1), Inches(1.2),
        "收盤後於「每日複盤」填寫市場關鍵驅動因子、執行檢討與明日觀察重點，保存後自動歸檔至「已保存紀錄」形成長期交易日誌。",
        size=14, color=INK, line_spacing=1.28,
    )
    add_screenshot(slide, "review.png", Inches(9.18), Inches(0.84), Inches(3.40), zoom_title="每日複盤 (Review)", page_num="p.26")

    axis_y = Inches(4.75)
    add_hline(slide, MARGIN_X, axis_y, CONTENT_W, color=INK, thickness_pt=1.5)

    stages = [
        ("08:00", "盤前定調", "資料管理 · 總覽 · 快訊", "確認核對與連線；掃描 12M 熱力圖與中文新聞。", True),
        ("09:30", "研判掃描", "地圖 · Pricing · Surprise · 異常", "檢視央行定價、數據驚喜事件窗與異常跳動。", False),
        ("11:30", "調度建單", "FX Swap · Funding · 回測 · Trade", "資金組算 CIP/Basis；利率組模擬並算 Carry。", True),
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
# BLOCK 5: 資料管理 (p.26)
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_26_data_controls(prs: Presentation) -> None:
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
    add_screenshot(slide, "data.png", MARGIN_X, Inches(4.15), Inches(3.55), border_color=RULE_DARK, zoom_title="資料管理與全域控制列", page_num="p.27")

    rx = Inches(4.90)
    rw = Inches(7.683)
    add_text(slide, rx, Inches(0.28), Inches(6.0), Inches(0.32), "Block 5  ·  資料管理與全域控制列", size=14, color=SLATE, bold=True)
    add_text(slide, Inches(10.8), Inches(0.28), Inches(1.783), Inches(0.32), "p.27", font_name=FONT_SERIF, size=14, color=CRIMSON, bold=True, align=PP_ALIGN.RIGHT)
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
# p.27: Closing — Minimalist Executive Sign-off
# ═══════════════════════════════════════════════════════════════════════════════
def build_slide_27_closing(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, INK)
    add_folio(slide, "總結與核心價值", "p.28", dark=True)

    add_text(
        slide, MARGIN_X, Inches(1.40), Inches(11.2), Inches(1.4),
        "讓每一次利率與資金決策，\n都有據可查、有脈絡可循。",
        size=34, color=WHITE, bold=True, line_spacing=1.25,
    )
    add_rect(slide, MARGIN_X, Inches(3.15), Inches(1.8), Pt(3), CRIMSON)

    add_text(slide, MARGIN_X, Inches(3.52), Inches(9.5), Inches(0.42), "五大區塊導入成果總結", size=15, color=MUTED, bold=True)

    takeaways = [
        ("Market Info 閉環", "整合央行定價、數據驚喜、籌碼、期限溢酬、異常掃描與本金回測。"),
        ("Funding Market", "六幣別 Funding 與 11 個 FX Swap 模組管理換匯、基差與 Turn 成本。"),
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
            Inches(8.2),
            Inches(0.32),
            f"放大檢視  ·  {zoom_title}",
            size=14,
            color=MUTED,
            bold=True,
        )
        ret_tb = add_text(
            zslide,
            Inches(9.0),
            Inches(0.20),
            Inches(3.583),
            Inches(0.32),
            f"點擊畫面或此處返回 {page_num}",
            size=14,
            color=WHITE,
            bold=True,
            align=PP_ALIGN.RIGHT,
        )
        ret_tb.click_action.target_slide = source_slide
        add_hotspot(zslide, Inches(9.0), Inches(0.15), Inches(3.65), Inches(0.42), source_slide)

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
    """Generate the 27-main-slide + 35-zoom-slide Editorial Executive Guide PPTX."""
    ZOOM_QUEUE.clear()
    prs = Presentation()
    prs.slide_width = SLIDE_W
    prs.slide_height = SLIDE_H

    # Intro
    build_slide_01_cover(prs)
    build_slide_02_thesis(prs)

    # Block 1: 總覽與每日市場快訊 (p.3-p.6)
    build_slide_03_overview_1(prs)
    build_slide_04_overview_2(prs)
    build_slide_05_brief_1(prs)
    build_slide_06_brief_2(prs)

    # Block 2: Market Info (p.7-p.20)
    build_slide_07_international_market(prs)
    build_slide_08_market_macro_cb(prs)
    build_slide_09_market_forecast_fiscal(prs)
    build_slide_10_market_regional_politics(prs)
    build_slide_11_market_energy_calendar(prs)
    build_slide_12_reports(prs)
    build_slide_12_products_1(prs)
    build_slide_13_products_2(prs)
    build_slide_14_pricing(prs)
    build_slide_15_surprise(prs)
    build_slide_16_positioning(prs)
    build_slide_17_term_premium(prs)
    build_slide_18_anomalies(prs)
    build_slide_19_backtest(prs)

    # Block 3: Funding Market (p.20-p.22)
    build_slide_20_fx_1(prs)
    build_slide_21_fx_2(prs)
    build_slide_22_funding(prs)

    # Block 4: Trader Daily (p.23-p.25)
    build_slide_23_positions(prs)
    build_slide_24_trades(prs)
    build_slide_25_review_workflow(prs)

    # Block 5: 資料管理 (p.26)
    build_slide_26_data_controls(prs)

    # Closing (p.27)
    build_slide_27_closing(prs)

    # Interactive Click-to-Zoom Slides (p.28+)
    build_zoom_slides(prs)

    target = Path(output_path) if output_path else Path(DATA_DIR) / "AI_Rates_Dashboard_Executive_Overview.pptx"
    target.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(target))
    print(f"[SUCCESS] Executive Overview PPT generated: {target}")
    print(f"[INFO] Total slides: {len(prs.slides)} ({len(prs.slides) - len(ZOOM_QUEUE)} main + {len(ZOOM_QUEUE)} zoom)")
    print(f"[INFO] File size: {target.stat().st_size:,} bytes")
    return target


if __name__ == "__main__":
    create_executive_overview_ppt()
