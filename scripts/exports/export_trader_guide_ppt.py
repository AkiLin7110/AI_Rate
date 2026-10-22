from backend.settings import DATA_DIR

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Rates Desk Trader Workflow Guide PPT Generator
Topic: 以交易員如何使用此 Dashboard 為核心的實戰作戰手冊 (Trader Operating Guide)
Generates an institutional-grade 16:9 widescreen presentation:
1. Title & Executive Purpose
2. Trader's Day at a Glance (08:00 to 17:30 Timeline)
3. Stage 1: 08:00 Morning Check-in & Market Snapshot
4. Stage 2: 08:45 Sovereign Context, FX Reserves & Intervention Defenses
5. Stage 3: 09:30 Research Intelligence & 3-Tier Argument Framework
6. Stage 4: 10:30 Themes Heatmap (Macro Drivers, Strategies & Country Radar)
7. Stage 5: 11:00 Cross-Broker Consensus & Divergence Matrix
8. Stage 6: 11:30 Trade Idea Generation to Trade Sheet Blotter
9. Stage 7: 14:00 Portfolio Positions, Tenor Buckets & DV01 Risk Management
10. Stage 8: 17:30 Post-Market Review, P&L Attribution & Evening Check-out
11. End-to-End Case Study: US 2s10s Steepener from Research to Exit
12. Best Practices, Golden Rules & One-Click Presentation Export
"""

import os

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches, Pt

# Colors
NAVY_DARK = RGBColor(15, 23, 42)  # #0F172A
NAVY_CARD = RGBColor(30, 41, 59)  # #1E293B
CRIMSON = RGBColor(219, 0, 17)  # #DB0011 (SinoPac Red)
GOLD = RGBColor(217, 119, 6)  # #D97706
EMERALD = RGBColor(16, 185, 129)  # #10B981
SKY_BLUE = RGBColor(2, 132, 199)  # #0284C7
PURPLE = RGBColor(124, 58, 237)  # #7C3AED
SLATE_BORDER = RGBColor(226, 232, 240)  # #E2E8F0
TEXT_DARK = RGBColor(15, 23, 42)  # #0F172A
WHITE = RGBColor(255, 255, 255)

FONT_HEADING = "Microsoft JhengHei"
FONT_BODY = "Microsoft JhengHei"
FONT_MONO = "Consolas"


def create_trader_guide():
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank_layout = prs.slide_layouts[6]

    def add_header(slide, title_text, category_text, slide_num_text):
        top_bar = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(13.333), Inches(1.15)
        )
        top_bar.fill.solid()
        top_bar.fill.fore_color.rgb = NAVY_DARK
        top_bar.line.fill.background()

        stripe = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE, Inches(0), Inches(1.15), Inches(13.333), Inches(0.05)
        )
        stripe.fill.solid()
        stripe.fill.fore_color.rgb = CRIMSON
        stripe.line.fill.background()

        cat_box = slide.shapes.add_textbox(
            Inches(0.8), Inches(0.12), Inches(6.0), Inches(0.3)
        )
        tf_c = cat_box.text_frame
        p_c = tf_c.paragraphs[0]
        p_c.text = f"永豐商業銀行 RATES DESK  |  {category_text.upper()}"
        p_c.font.size = Pt(9.5)
        p_c.font.bold = True
        p_c.font.name = FONT_BODY
        p_c.font.color.rgb = RGBColor(203, 213, 225)

        title_box = slide.shapes.add_textbox(
            Inches(0.8), Inches(0.38), Inches(9.5), Inches(0.65)
        )
        tf_t = title_box.text_frame
        p_t = tf_t.paragraphs[0]
        p_t.text = title_text
        p_t.font.size = Pt(17.5)
        p_t.font.bold = True
        p_t.font.name = FONT_HEADING
        p_t.font.color.rgb = WHITE

        meta_box = slide.shapes.add_textbox(
            Inches(10.5), Inches(0.38), Inches(2.0), Inches(0.5)
        )
        tf_m = meta_box.text_frame
        p_m = tf_m.paragraphs[0]
        p_m.alignment = PP_ALIGN.RIGHT
        p_m.text = f"{slide_num_text} | 作戰指引"
        p_m.font.size = Pt(11)
        p_m.font.bold = True
        p_m.font.name = FONT_MONO
        p_m.font.color.rgb = RGBColor(148, 163, 184)

    def add_card(
        slide, left, top, width, height, bg_color=WHITE, border_color=SLATE_BORDER
    ):
        shape = slide.shapes.add_shape(
            MSO_SHAPE.ROUNDED_RECTANGLE, left, top, width, height
        )
        shape.fill.solid()
        shape.fill.fore_color.rgb = bg_color
        if border_color:
            shape.line.color.rgb = border_color
            shape.line.width = Pt(1)
        else:
            shape.line.fill.background()
        return shape

    def add_action_banner(slide, text, icon="🎯 交易員核心操作要領"):
        add_card(
            slide,
            Inches(0.8),
            Inches(6.65),
            Inches(11.733),
            Inches(0.62),
            RGBColor(236, 253, 245),
            RGBColor(167, 243, 208),
        )
        tb = slide.shapes.add_textbox(
            Inches(0.9), Inches(6.68), Inches(11.533), Inches(0.55)
        )
        tf = tb.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.text = f"{icon}：{text}"
        p.font.size = Pt(10.5)
        p.font.bold = True
        p.font.name = FONT_BODY
        p.font.color.rgb = RGBColor(6, 95, 70)

    # ═══════════════════════════════════════════════════════════════════════
    # SLIDE 1: 封面 (Title)
    # ═══════════════════════════════════════════════════════════════════════
    s1 = prs.slides.add_slide(blank_layout)
    bg1 = s1.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(13.333), Inches(7.5)
    )
    bg1.fill.solid()
    bg1.fill.fore_color.rgb = NAVY_DARK
    bg1.line.fill.background()

    line1 = s1.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, Inches(1.2), Inches(1.6), Inches(2.2), Inches(0.08)
    )
    line1.fill.solid()
    line1.fill.fore_color.rgb = CRIMSON
    line1.line.fill.background()

    tb1 = s1.shapes.add_textbox(Inches(1.2), Inches(1.9), Inches(11.0), Inches(3.2))
    tf1 = tb1.text_frame
    tf1.word_wrap = True

    p0 = tf1.paragraphs[0]
    p0.text = "SinoPac Rates Desk | 交易室標準作業程序 (Standard Operating Procedure)"
    p0.font.size = Pt(14)
    p0.font.bold = True
    p0.font.color.rgb = RGBColor(148, 163, 184)

    p1 = tf1.add_paragraph()
    p1.text = "利率交易員如何使用此 Dashboard 作戰手冊"
    p1.font.size = Pt(28)
    p1.font.bold = True
    p1.font.color.rgb = WHITE
    p1.font.name = FONT_HEADING
    p1.space_before = Pt(8)

    p2 = tf1.add_paragraph()
    p2.text = "Trader's Operational Workflow: Pre-Market Check-in, Research Extraction, Blotter Execution & Daily Review"
    p2.font.size = Pt(15)
    p2.font.color.rgb = RGBColor(203, 213, 225)
    p2.space_before = Pt(6)

    trader_flows = [
        (
            "🌅 08:00 盤前打卡與快照",
            "三分鐘掃描美歐日公債殖利率、2s10s 曲線斜率，建立今日三大交易假說",
        ),
        (
            "📑 09:30 研報萃取與橫向對比",
            "以三段式架構提煉 Barclays / HSBC P38 核心觀點，比對投行共識與分歧",
        ),
        (
            "⚡ 11:30 主題入單與 DV01 風控",
            "熱力圖一鍵勾選送至 Trade Sheet，監控天期結構與極端情境壓力測試",
        ),
        (
            "🌇 17:30 盤後複盤與勝率沉澱",
            "完成 P&L 四因子歸因（Carry, Curve, Spread, FX），記錄每日學習與明日計畫",
        ),
    ]
    for i, (title_f, desc_f) in enumerate(trader_flows):
        x = Inches(1.2 + (i % 2) * 5.6)
        y = Inches(4.3 + (i // 2) * 1.3)
        add_card(s1, x, y, Inches(5.3), Inches(1.15), NAVY_CARD, RGBColor(51, 65, 85))
        tb_f = s1.shapes.add_textbox(
            x + Inches(0.2), y + Inches(0.12), Inches(4.9), Inches(0.9)
        )
        tf_f = tb_f.text_frame
        tf_f.word_wrap = True
        pf_1 = tf_f.paragraphs[0]
        pf_1.text = title_f
        pf_1.font.size = Pt(12)
        pf_1.font.bold = True
        pf_1.font.color.rgb = RGBColor(254, 240, 138)
        pf_2 = tf_f.add_paragraph()
        pf_2.text = desc_f
        pf_2.font.size = Pt(9.5)
        pf_2.font.color.rgb = RGBColor(203, 213, 225)
        pf_2.space_before = Pt(3)

    tb_foot = s1.shapes.add_textbox(Inches(1.2), Inches(6.8), Inches(11.0), Inches(0.4))
    p_foot = tb_foot.text_frame.paragraphs[0]
    p_foot.text = "永豐商業銀行 利率交易處 (Rates Trading Desk)  |  交易員培訓與作戰指引  |  2026 年 9 月"
    p_foot.font.size = Pt(10)
    p_foot.font.color.rgb = RGBColor(100, 116, 139)

    # ═══════════════════════════════════════════════════════════════════════
    # SLIDE 2: 交易員一日作戰時間軸全貌
    # ═══════════════════════════════════════════════════════════════════════
    s2 = prs.slides.add_slide(blank_layout)
    add_header(
        s2,
        "交易員一日作戰時間軸：從晨間開盤到收盤複盤的 5 大黃金節點",
        "Trader's Daily Cycle",
        "02/12",
    )

    timeline_cards = [
        (
            "08:00 - 08:30\n盤前打卡與總覽",
            "建立當日作戰基準",
            "• 查閱 Overview 總覽，確認 Bloomberg 連線與即時殖利率。\n• 點擊「每日複盤」分頁進行【盤前打卡】。\n• 確立當日 3 個核心交易假說與風控防線。",
            RGBColor(239, 246, 255),
            RGBColor(191, 219, 254),
            RGBColor(30, 64, 175),
        ),
        (
            "08:45 - 09:30\n宏觀存底與干預掃描",
            "定位市場安全邊際",
            "• 查閱 International View 各國外匯存底與黃金比重。\n• 檢查各國股匯債干預門檻（如 USD/JPY 142-145）。\n• 評估即將公布的重大經濟指標（Macro Timeline）。",
            RGBColor(254, 242, 242),
            RGBColor(254, 202, 202),
            RGBColor(153, 27, 27),
        ),
        (
            "09:30 - 11:30\n研報萃取與熱力圖",
            "尋找非對稱交易機會",
            "• 進入「報告與 Commentary」，用三段式快速吸收 HSBC/Barclays 研報。\n• 切換熱力圖三維度（驅動/策略/券商）。\n• 查閱三大投行橫向對比矩陣，抓出市場共識偏差。",
            RGBColor(255, 251, 235),
            RGBColor(253, 230, 138),
            RGBColor(146, 64, 14),
        ),
        (
            "11:30 - 15:30\n主題下單與部位風控",
            "精準執行與動態對沖",
            "• 勾選推薦交易主題，一鍵「送至 Trade Sheet」。\n• 設定進場價位、停利目標與停損條件。\n• 監控 Tenor Buckets、Net DV01 與極端情境壓力測試。",
            RGBColor(240, 253, 244),
            RGBColor(187, 247, 208),
            RGBColor(22, 101, 52),
        ),
        (
            "16:30 - 17:30\n盤後複盤與打卡閉環",
            "沉澱交易員長期勝率",
            "• 進入複盤分頁完成【盤後打卡】。\n• 落實 P&L 四因子歸因（Carry、Curve、Spread、FX）。\n• 記錄「判斷正誤」與明日計畫，保存風險快照。",
            RGBColor(245, 243, 255),
            RGBColor(221, 214, 254),
            RGBColor(109, 40, 217),
        ),
    ]

    for idx, (head, subhead, body, bg_c, bd_c, text_c) in enumerate(timeline_cards):
        x = Inches(0.8 + idx * 2.4)
        y = Inches(1.45)
        add_card(s2, x, y, Inches(2.25), Inches(4.95), bg_c, bd_c)

        tb = s2.shapes.add_textbox(
            x + Inches(0.12), y + Inches(0.15), Inches(2.01), Inches(4.65)
        )
        tf = tb.text_frame
        tf.word_wrap = True

        p1 = tf.paragraphs[0]
        p1.text = head
        p1.font.size = Pt(11)
        p1.font.bold = True
        p1.font.color.rgb = text_c

        p2 = tf.add_paragraph()
        p2.text = subhead
        p2.font.size = Pt(9)
        p2.font.bold = True
        p2.font.color.rgb = NAVY_DARK
        p2.space_before = Pt(3)

        p3 = tf.add_paragraph()
        p3.text = body
        p3.font.size = Pt(8.5)
        p3.font.color.rgb = TEXT_DARK
        p3.space_before = Pt(6)

    add_action_banner(
        s2,
        "儀表板將過去分散在 Email、彭博聊天室、Excel 的雜亂資訊，重構為「假說 ➔ 驗證 ➔ 下單 ➔ 風控 ➔ 複盤」的標準數位作戰流程。",
    )

    # ═══════════════════════════════════════════════════════════════════════
    # SLIDE 3: 盤前打卡與總覽掃描
    # ═══════════════════════════════════════════════════════════════════════
    s3 = prs.slides.add_slide(blank_layout)
    add_header(
        s3,
        "Stage 1：08:00 盤前總覽掃描、連線驗證與核心假說打卡",
        "08:00 Morning Check-in",
        "03/12",
    )

    # Left: Overview Checklist
    x_l = Inches(0.8)
    y_l = Inches(1.5)
    w_l = Inches(5.7)
    h_l = Inches(4.9)
    add_card(s3, x_l, y_l, w_l, h_l, WHITE, SLATE_BORDER)

    tb_l = s3.shapes.add_textbox(
        x_l + Inches(0.25), y_l + Inches(0.2), w_l - Inches(0.5), h_l - Inches(0.4)
    )
    tf_l = tb_l.text_frame
    tf_l.word_wrap = True

    p = tf_l.paragraphs[0]
    p.text = "🖥️ 開盤前 3 分鐘總覽看板必檢項目 (Overview Scan)"
    p.font.size = Pt(13)
    p.font.bold = True
    p.font.color.rgb = NAVY_DARK

    checks = [
        (
            "1. 數據源狀態驗證 (Data Health Check)",
            "檢視頂部連線燈號：確認 Bloomberg API（127.0.0.1:8194）已連線，或處於離線快取（Cache Mode），確保行情報價具備定價依據。",
        ),
        (
            "2. 全球公債曲線倒掛/陡峭快照 (Yield Curves)",
            "觀察美債 2s10s、5s30s 利差走勢；比對德法歐債與英債收益率變化，掌握隔夜海外市場情緒。",
        ),
        (
            "3. 重大總經事件衝擊時間軸 (Macro Impact Timeline)",
            "確認今日核心數據發布時間（如 20:30 美國非農/CPI，或各國央行官員談話），預設事件前 15 分鐘的部位避險動作。",
        ),
        (
            "4. 風險警示與未平倉水位 (Risk Alerts & DV01)",
            "若頂部標註「Alerts > 0」，立即點入檢視超額曝險天期，在早盤流動性湧現時優先平抑。",
        ),
    ]
    for h, b in checks:
        ph = tf_l.add_paragraph()
        ph.text = h
        ph.font.size = Pt(10)
        ph.font.bold = True
        ph.font.color.rgb = CRIMSON
        ph.space_before = Pt(6)
        pb = tf_l.add_paragraph()
        pb.text = b
        pb.font.size = Pt(8.8)
        pb.font.color.rgb = TEXT_DARK
        pb.space_before = Pt(2)

    # Right: Morning Check-in Form
    x_r = Inches(6.8)
    y_r = Inches(1.5)
    w_r = Inches(5.733)
    h_r = Inches(4.9)
    add_card(s3, x_r, y_r, w_r, h_r, RGBColor(240, 249, 255), RGBColor(186, 230, 253))

    tb_r = s3.shapes.add_textbox(
        x_r + Inches(0.25), y_r + Inches(0.2), w_r - Inches(0.5), h_r - Inches(0.4)
    )
    tf_r = tb_r.text_frame
    tf_r.word_wrap = True

    pr = tf_r.paragraphs[0]
    pr.text = "✍️ 盤前打卡建立今日核心交易假說 (Morning Hypotheses)"
    pr.font.size = Pt(13)
    pr.font.bold = True
    pr.font.color.rgb = RGBColor(3, 105, 161)

    steps_r = [
        (
            "• 點擊「每日複盤」分頁 ➔ 點擊【盤前打卡】按鈕",
            "打卡時間自動記錄於 SQLite 本機庫，完成早盤風控合規要求。",
        ),
        (
            "• 確立今日 3 個假說 (Trade Hypotheses)：",
            "  1. 宏觀假說：如「預期 Fed 降息前夕 2Y 利率持續受壓，2s10s 維持偏陡」。\n  2. 利差假說：如「法德 OAT-Bund 利差在 75bp 有強烈阻力，預期收斂」。\n  3. 事件假說：如「今日美債 10Y 標售尾部預期擴大，提前 Short 10Y」。",
        ),
        (
            "• 定義策略「失效條件」：",
            "明列若市場發生什麼反向事件（如日圓急升破 140、非農遠超預期），該假說立即判定失效並果斷止損。",
        ),
        (
            "• 交易室早會發言準備：",
            "直接引用看板中的數字，於 08:40 交易室晨會以清晰假說與數據向主管報告。",
        ),
    ]
    for h, b in steps_r:
        ph = tf_r.add_paragraph()
        ph.text = h
        ph.font.size = Pt(9.8)
        ph.font.bold = True
        ph.font.color.rgb = NAVY_DARK
        ph.space_before = Pt(6)
        pb = tf_r.add_paragraph()
        pb.text = b
        pb.font.size = Pt(8.8)
        pb.font.color.rgb = TEXT_DARK
        pb.space_before = Pt(2)

    add_action_banner(
        s3,
        "無打卡不下單：交易員不可憑盤感進場；盤前打卡強迫交易員確立「交易邏輯與失效條件」，杜絕無意識過度交易。",
    )

    # ═══════════════════════════════════════════════════════════════════════
    # SLIDE 4: 宏觀地緣與主權存底/干預防線
    # ═══════════════════════════════════════════════════════════════════════
    s4 = prs.slides.add_slide(blank_layout)
    add_header(
        s4,
        "Stage 2：08:45 宏觀地緣掃描、各國外匯存底結構與主權干預防線定位",
        "08:45 Sovereign & FX Reserves",
        "04/12",
    )

    boxes4 = [
        (
            "1. 官方外匯存底結構與安全邊際",
            "點擊各國市場地圖 ➔ 查閱官方儲備卡片",
            "• 檢視 7 國儲備規模：掌握美、英、歐、德、法、義、西官方存底折合美元數與占 GDP 比重。\n• 進口覆蓋月數 (Import Coverage)：\n  - 歐元區 5.2 個月、義大利 4.1 個月（高度安全防護）\n  - 西班牙 2.3 個月（需提防外部流動性衝擊）\n• 黃金儲備比重：德法義三大國黃金儲備皆近 70%，為全球央行主權去美元化之核心防禦底牌。",
            SKY_BLUE,
        ),
        (
            "2. 各國股匯債市干預手段工具庫",
            "查閱歷史干預法規、啟動條件與經典戰役",
            "• 股市干預：掌握美股 7%/13%/20% 熔斷機制與南歐四國金融股放空禁令（Short-Selling Ban）歷史慣例。\n• 匯市干預：日本財務省於 USD/JPY 142-145 構築拋美債買日圓防線；央行常備換匯線（Swap Lines）對沖離岸美元流動性枯竭。\n• 債市干預：英國 LDI 緊急購債、ECB TPI/PEPP 反碎片化購買、美財政部 Buyback 回購機制。",
            PURPLE,
        ),
        (
            "3. 交易員實戰應用：防線套利法",
            "如何利用干預防線進行非對稱風險報酬佈局",
            "• 逆向保護：當 USD/JPY 逼近 142-145 官方干預臨界點時，做多日圓或買入 Put Option 具有極佳保護（賠率不對稱）。\n• 利差天花板：當法國 OAT-Bund 利差逼近 80-85bp 時，評估 ECB TPI 口頭干預機率大幅提升，可佈局利差均值回歸。\n• 避免接飛刀：在央行明確宣布干預或開展操作前，絕不盲目逆勢抄底。",
            EMERALD,
        ),
    ]

    for idx, (head, subhead, body, color_theme) in enumerate(boxes4):
        x = Inches(0.8 + idx * 4.0)
        y = Inches(1.5)
        add_card(s4, x, y, Inches(3.733), Inches(4.9), WHITE, SLATE_BORDER)

        hbar = s4.shapes.add_shape(
            MSO_SHAPE.RECTANGLE, x, y, Inches(3.733), Inches(0.12)
        )
        hbar.fill.solid()
        hbar.fill.fore_color.rgb = color_theme
        hbar.line.fill.background()

        tb = s4.shapes.add_textbox(
            x + Inches(0.2), y + Inches(0.25), Inches(3.333), Inches(4.45)
        )
        tf = tb.text_frame
        tf.word_wrap = True

        p1 = tf.paragraphs[0]
        p1.text = head
        p1.font.size = Pt(12)
        p1.font.bold = True
        p1.font.color.rgb = NAVY_DARK

        p2 = tf.add_paragraph()
        p2.text = subhead
        p2.font.size = Pt(9.5)
        p2.font.bold = True
        p2.font.color.rgb = color_theme
        p2.space_before = Pt(3)

        p3 = tf.add_paragraph()
        p3.text = body
        p3.font.size = Pt(9)
        p3.font.color.rgb = TEXT_DARK
        p3.space_before = Pt(8)

    add_action_banner(
        s4,
        "主權存底與干預機制是債市的「終極看跌期權」：掌握官方儲備量與干預門檻，能精準鎖定市場最大回撤邊界。",
    )

    # ═══════════════════════════════════════════════════════════════════════
    # SLIDE 5: 研報三段式論點極速萃取
    # ═══════════════════════════════════════════════════════════════════════
    s5 = prs.slides.add_slide(blank_layout)
    add_header(
        s5,
        "Stage 3：09:30 研報智能庫與三段式論點（Facts ➔ Inference ➔ Outcome）極速萃取",
        "09:30 Research Intelligence",
        "05/12",
    )

    # 3-tier horizontal cards
    tier_boxes = [
        (
            "Step 1: 掃描【核心事實】(Facts)",
            "過濾分析師主觀情感，只看硬數據",
            "• 交易員動作：開啟研報詳情頁，先掃視「Key Points / 核心事實」。\n• 抓取項目：\n  - 央行決策或點陣圖實質變化\n  - 非農就業、失業率、CPI 關鍵偏差\n  - 國庫券拍賣規模（Quarterly Refunding）\n  - 官方外匯存底調配與干預行動數據",
            RGBColor(239, 246, 255),
            RGBColor(191, 219, 254),
            RGBColor(30, 64, 175),
        ),
        (
            "Step 2: 檢驗【策略推論】(Inference)",
            "評估邏輯鏈條是否具備超額阿爾法 (Alpha)",
            "• 交易員動作：閱讀「Inference / 策略推論」段落。\n• 評估重點：\n  - 該推論目前市場已定價（Priced-in）多少？\n  - 利率曲線目前倒掛或陡峭是否與推論矛盾？\n  - 若推論錯誤，市場最大反向衝擊會到哪裡？\n  - 形成自己對該推論的信心指數（1-5 分）。",
            RGBColor(254, 242, 242),
            RGBColor(254, 202, 202),
            RGBColor(153, 27, 27),
        ),
        (
            "Step 3: 提取【量化驗證】(Outcomes)",
            "直接化為可執行的合約組合與停損目標",
            "• 交易員動作：查看「Outcome / 交易表達式」。\n• 執行細節：\n  - 具體合約：如 Long 2Y UST vs Short 10Y\n  - 目標點位：如 2s10s 利差擴大 +35bp\n  - 停損閥值：利差跌破 0bp 立即平倉\n  - 催化劑日曆：設定關注 FOMC 會議發布。",
            RGBColor(240, 253, 244),
            RGBColor(187, 247, 208),
            RGBColor(22, 101, 52),
        ),
    ]

    for idx, (head, subhead, body, bg_c, bd_c, text_c) in enumerate(tier_boxes):
        x = Inches(0.8 + idx * 4.0)
        y = Inches(1.5)
        add_card(s5, x, y, Inches(3.733), Inches(3.7), bg_c, bd_c)

        tb = s5.shapes.add_textbox(
            x + Inches(0.2), y + Inches(0.15), Inches(3.333), Inches(3.35)
        )
        tf = tb.text_frame
        tf.word_wrap = True

        p1 = tf.paragraphs[0]
        p1.text = head
        p1.font.size = Pt(12)
        p1.font.bold = True
        p1.font.color.rgb = text_c

        p2 = tf.add_paragraph()
        p2.text = subhead
        p2.font.size = Pt(9.5)
        p2.font.bold = True
        p2.font.color.rgb = NAVY_DARK
        p2.space_before = Pt(3)

        p3 = tf.add_paragraph()
        p3.text = body
        p3.font.size = Pt(8.8)
        p3.font.color.rgb = TEXT_DARK
        p3.space_before = Pt(6)

    # Bottom helper box: HSBC & Local PDF
    add_card(
        s5, Inches(0.8), Inches(5.35), Inches(11.733), Inches(1.15), WHITE, SLATE_BORDER
    )
    tb_bot = s5.shapes.add_textbox(
        Inches(1.0), Inches(5.45), Inches(11.333), Inches(0.95)
    )
    tf_bot = tb_bot.text_frame
    tf_bot.word_wrap = True

    pb1 = tf_bot.paragraphs[0]
    pb1.text = (
        "⚡ 交易員原版調閱雙軌捷徑：HSBC Reach P38 與 Barclays Live 本地原版 PDF 秒開"
    )
    pb1.font.size = Pt(11)
    pb1.font.bold = True
    pb1.font.color.rgb = CRIMSON

    pb2 = tf_bot.add_paragraph()
    pb2.text = "• 遇到重要客戶詢問或策略深究時：點擊「📄 下載本地原版 PDF」立即開啟 100% 離線高畫質原檔；點擊「🔗 直達線上研報」免搜尋直跳投行官方線上閱讀器。\n• 徹底解決過去投行報告 Access Restricted、登入逾時與附件過大打不開等致命操作痛點。"
    pb2.font.size = Pt(8.8)
    pb2.font.color.rgb = TEXT_DARK
    pb2.space_before = Pt(2)

    add_action_banner(
        s5,
        "拒絕低效閱讀：交易員絕不逐字通讀 40 頁研報；利用三段式結構 60 秒萃取「事實 ➔ 推論 ➔ 交易式」，瞬間完成策略決策。",
    )

    # ═══════════════════════════════════════════════════════════════════════
    # SLIDE 6: 熱力圖多維度篩選
    # ═══════════════════════════════════════════════════════════════════════
    s6 = prs.slides.add_slide(blank_layout)
    add_header(
        s6,
        "Stage 4：10:30 熱力圖多維度切換（經濟驅動 / 建議策略 / 各國雷達）",
        "10:30 Themes Heatmap Navigation",
        "06/12",
    )

    heatmap_guides = [
        (
            "維度 A：經濟驅動維度 (Macro)",
            "宏觀自上而下 (Top-down) 驅動",
            "• 何時使用：當市場發生重大總經催化劑（如 Fed 議息會議、CPI 公布）時。\n• 操作方法：點擊「a.) 經濟驅動維度」，檢視 Fed 寬鬆步調、財政發債期限溢價等 6 大核心議題。\n• 下方連動：點擊任一驅動標籤（如「聯邦財政赤字溢價」），下方主題列表立即過濾出直接受惠之美債 10Y/30Y 策略。",
            SKY_BLUE,
        ),
        (
            "維度 B：建議策略維度 (Strategy)",
            "交易結構相對價值 (Relative Value)",
            "• 何時使用：當交易員想尋找特定交易表達式或曲線操作時。\n• 操作方法：點擊「b.) 建議策略維度」，檢視 6 大交易類型（曲線陡化、跨國利差、實質通膨、高息 Carry 等）。\n• 下方連動：點擊「曲線陡峭化 (Curve Steepener)」，系統即刻列出涵蓋美債 2s10s、歐債 5s30s 的所有陡化交易組合。",
            PURPLE,
        ),
        (
            "維度 D：各國熱點雷達 (Radar)",
            "主權國別橫向對照 (Cross-Country)",
            "• 何時使用：評估跨市場配置權重或特定主權國別風險時。\n• 操作方法：點擊「各國熱點雷達」，一覽 7 大主權國之「關注熱度評分 (Heat Score)」、「核心焦點」與「最推薦表達式」。\n• 下方連動：點擊「切換該國主題」，一鍵過濾出該國全部投行研報提煉出的交易策略單。",
            EMERALD,
        ),
    ]

    for idx, (head, subhead, body, color_theme) in enumerate(heatmap_guides):
        x = Inches(0.8 + idx * 4.0)
        y = Inches(1.5)
        add_card(s6, x, y, Inches(3.733), Inches(4.9), WHITE, SLATE_BORDER)

        hbar = s6.shapes.add_shape(
            MSO_SHAPE.RECTANGLE, x, y, Inches(3.733), Inches(0.12)
        )
        hbar.fill.solid()
        hbar.fill.fore_color.rgb = color_theme
        hbar.line.fill.background()

        tb = s6.shapes.add_textbox(
            x + Inches(0.2), y + Inches(0.25), Inches(3.333), Inches(4.45)
        )
        tf = tb.text_frame
        tf.word_wrap = True

        p1 = tf.paragraphs[0]
        p1.text = head
        p1.font.size = Pt(12)
        p1.font.bold = True
        p1.font.color.rgb = NAVY_DARK

        p2 = tf.add_paragraph()
        p2.text = subhead
        p2.font.size = Pt(9.5)
        p2.font.bold = True
        p2.font.color.rgb = color_theme
        p2.space_before = Pt(3)

        p3 = tf.add_paragraph()
        p3.text = body
        p3.font.size = Pt(9)
        p3.font.color.rgb = TEXT_DARK
        p3.space_before = Pt(8)

    add_action_banner(
        s6,
        "多維度切換的核心目的在於「交叉驗證」：宏觀驅動（為什麼做）與策略表達式（怎麼做）吻合時，才具備高勝率進場條件。",
    )

    # ═══════════════════════════════════════════════════════════════════════
    # SLIDE 7: 三大投行觀點橫向對比矩陣應用
    # ═══════════════════════════════════════════════════════════════════════
    s7 = prs.slides.add_slide(blank_layout)
    add_header(
        s7,
        "Stage 5：11:00 三大投行觀點橫向對比矩陣（Cross-Broker Matrix）實戰解讀",
        "11:00 Cross-Broker Consensus",
        "07/12",
    )

    # Step guide for using broker matrix
    x_l = Inches(0.8)
    y_l = Inches(1.5)
    w_l = Inches(5.6)
    h_l = Inches(4.9)
    add_card(s7, x_l, y_l, w_l, h_l, WHITE, SLATE_BORDER)

    tb_l = s7.shapes.add_textbox(
        x_l + Inches(0.25), y_l + Inches(0.2), w_l - Inches(0.5), h_l - Inches(0.4)
    )
    tf_l = tb_l.text_frame
    tf_l.word_wrap = True

    p = tf_l.paragraphs[0]
    p.text = "🔍 交易員如何利用「券商機構觀點」抓取市場分歧"
    p.font.size = Pt(13)
    p.font.bold = True
    p.font.color.rgb = NAVY_DARK

    matrix_steps = [
        (
            "1. 點擊「c.) 券商機構觀點 (3)」分頁",
            "一眼瀏覽 Barclays Live、HSBC Global Research、J.P. Morgan & Commentaries 三大行卡片，掌握各家研究團隊之核心宏觀立場與曲線久期偏向。",
        ),
        (
            "2. 比對「四大核心議題橫向對照表」",
            "  • 議題 1 (Fed 降息)：Barclays 預期每次 25bp 漸進降息；JPM 警惕 50bp 衰退防禦風險。\n  • 議題 2 (期限溢價)：HSBC 堅定做多 2s10s 陡峭化 (+35bp)；Barclays 預警 10Y 殖利率已觸底。\n  • 議題 3 (歐債利差)：HSBC 推薦 Long BTP vs Short OAT；Barclays 偏好 Bund 核心避險。\n  • 議題 4 (日圓防線)：各行皆認定 142-145 官方干預防線具備強烈反彈支撐。",
        ),
        (
            "3. 辨識「市場共識 (Consensus)」與「非共識 Alpha」",
            "當三家投行觀點高度一致時 ➔ 獲利空間壓縮，需防踩踏；當各行產生激烈分歧時 ➔ 往往孕育高賠率套利良機！",
        ),
    ]
    for h, b in matrix_steps:
        ph = tf_l.add_paragraph()
        ph.text = h
        ph.font.size = Pt(10)
        ph.font.bold = True
        ph.font.color.rgb = CRIMSON
        ph.space_before = Pt(6)
        pb = tf_l.add_paragraph()
        pb.text = b
        pb.font.size = Pt(8.8)
        pb.font.color.rgb = TEXT_DARK
        pb.space_before = Pt(2)

    # Right: Trader Action Example
    x_r = Inches(6.7)
    y_r = Inches(1.5)
    w_r = Inches(5.833)
    h_r = Inches(4.9)
    add_card(s7, x_r, y_r, w_r, h_r, RGBColor(254, 252, 232), RGBColor(254, 240, 138))

    tb_r = s7.shapes.add_textbox(
        x_r + Inches(0.25), y_r + Inches(0.2), w_r - Inches(0.5), h_r - Inches(0.4)
    )
    tf_r = tb_r.text_frame
    tf_r.word_wrap = True

    pr = tf_r.paragraphs[0]
    pr.text = "💡 實戰交易台行動範例：捕捉投行觀點共振"
    pr.font.size = Pt(13)
    pr.font.bold = True
    pr.font.color.rgb = RGBColor(146, 64, 14)

    examples_r = [
        (
            "【強共振交易】美債 2s10s 陡峭化 (High Conviction)",
            "• 依據：Barclays 與 HSBC 雙雙預警財政赤字溢價不可逆，且降息確立短端收益率頂部。\n• 交易員動作：直接在券商卡片點擊「過濾下方主題」➔ 勾選美債 2s10s 陡峭化主題 ➔ 送往 Trade Sheet。",
        ),
        (
            "【分歧套利交易】歐債法德 OAT vs 義大利 BTP",
            "• 依據：HSBC 大力看好 BTP 息收並做空 OAT；但市場多數空頭仍畏懼極端預算審查。\n• 交易員動作：佈局 Long BTP / Short OAT，設定 20bp 停利與 10bp 嚴格停損。",
        ),
        (
            "【直接跳轉研報庫】",
            "• 點擊券商卡片下方「查看研報清單」，系統一秒切換至研報資料庫並自動帶入該券商過濾器，查證分析師背後論據細節。",
        ),
    ]
    for h, b in examples_r:
        ph = tf_r.add_paragraph()
        ph.text = h
        ph.font.size = Pt(10)
        ph.font.bold = True
        ph.font.color.rgb = NAVY_DARK
        ph.space_before = Pt(6)
        pb = tf_r.add_paragraph()
        pb.text = b
        pb.font.size = Pt(8.8)
        pb.font.color.rgb = TEXT_DARK
        pb.space_before = Pt(2)

    add_action_banner(
        s7,
        "投行報告不是用來盲從的，而是用來測量「市場籌碼擁擠度」：利用橫向對比矩陣，找尋定價尚未完全反映的價值窪地。",
    )

    # ═══════════════════════════════════════════════════════════════════════
    # SLIDE 8: 交易主題一鍵轉化為 Trade Sheet
    # ═══════════════════════════════════════════════════════════════════════
    s8 = prs.slides.add_slide(blank_layout)
    add_header(
        s8,
        "Stage 6：11:30 交易主題一鍵勾選轉化為 Trade Sheet 交易單與參數設定",
        "11:30 Themes to Blotter",
        "08/12",
    )

    steps_trade = [
        (
            "Step 1: 勾選精選交易主題",
            "在各國利率交易主題總覽選取",
            "• 點擊主題卡片左上角核取方塊（Checkbox）。\n• 支援批次選取：可同時勾選跨市場策略（如美債 2s10s 陡化 + 歐債 BTP/OAT 利差）。\n• 卡片清楚標示：配置期限（核心/波段）、核心驅動因素與風險催化劑。",
            RGBColor(239, 246, 255),
            RGBColor(191, 219, 254),
            RGBColor(30, 64, 175),
        ),
        (
            "Step 2: 點擊「送至 Trade Sheet」",
            "自動傳遞結構化交易參數",
            "• 點擊頂部或卡片右上方按鈕「送出 N 個主題至 Trade Sheet」。\n• 系統自動將主題名稱、推薦表達式、國家幣別與期限結構寫入 Trade Sheet 暫存區。\n• 杜絕交易員手動複製貼上時產生之天期、方向或代碼打錯事故。",
            RGBColor(254, 242, 242),
            RGBColor(254, 202, 202),
            RGBColor(153, 27, 27),
        ),
        (
            "Step 3: 設定訂單風控參數",
            "量化配置、停利停損與風控配額",
            "• 契約規格：現券 (Treasury)、期貨 (TU/TY/FV) 或 Swap (IRS/OIS)。\n• 天期與部位：指定 Notional 或目標 DV01 額度。\n• 停利目標 (Take Profit)：如 2s10s 利差 +35bp。\n• 停損閥值 (Stop Loss)：如利差跌破 0bp 強制砍倉。",
            RGBColor(240, 253, 244),
            RGBColor(187, 247, 208),
            RGBColor(22, 101, 52),
        ),
    ]

    for idx, (head, subhead, body, bg_c, bd_c, text_c) in enumerate(steps_trade):
        x = Inches(0.8 + idx * 4.0)
        y = Inches(1.5)
        add_card(s8, x, y, Inches(3.733), Inches(4.9), bg_c, bd_c)

        tb = s8.shapes.add_textbox(
            x + Inches(0.2), y + Inches(0.2), Inches(3.333), Inches(4.5)
        )
        tf = tb.text_frame
        tf.word_wrap = True

        p1 = tf.paragraphs[0]
        p1.text = head
        p1.font.size = Pt(12)
        p1.font.bold = True
        p1.font.color.rgb = text_c

        p2 = tf.add_paragraph()
        p2.text = subhead
        p2.font.size = Pt(9.5)
        p2.font.bold = True
        p2.font.color.rgb = NAVY_DARK
        p2.space_before = Pt(3)

        p3 = tf.add_paragraph()
        p3.text = body
        p3.font.size = Pt(9)
        p3.font.color.rgb = TEXT_DARK
        p3.space_before = Pt(8)

    add_action_banner(
        s8,
        "一鍵入單杜絕人為失誤：從「研究論點 ➔ 結構化主題 ➔ Trade Sheet 訂單」全流程直通處理 (STP)，大幅縮短決策到執行的反應時間。",
    )

    # ═══════════════════════════════════════════════════════════════════════
    # SLIDE 9: 即時部位監控與 DV01 風控
    # ═══════════════════════════════════════════════════════════════════════
    s9 = prs.slides.add_slide(blank_layout)
    add_header(
        s9,
        "Stage 7：14:00 即時部位監控、天期敏感度分佈與 DV01 極端情境壓力測試",
        "14:00 Portfolio & DV01 Risk",
        "09/12",
    )

    # Left: Tenor Buckets
    x_pl = Inches(0.8)
    y_pl = Inches(1.5)
    w_pl = Inches(5.7)
    h_pl = Inches(4.9)
    add_card(s9, x_pl, y_pl, w_pl, h_pl, WHITE, SLATE_BORDER)

    tb_pl = s9.shapes.add_textbox(
        x_pl + Inches(0.25), y_pl + Inches(0.2), w_l - Inches(0.5), h_l - Inches(0.4)
    )
    tf_pl = tb_pl.text_frame
    tf_pl.word_wrap = True

    p = tf_pl.paragraphs[0]
    p.text = "📊 天期敏感度分佈監控 (Tenor Bucket Exposure)"
    p.font.size = Pt(13)
    p.font.bold = True
    p.font.color.rgb = NAVY_DARK

    tenor_items = [
        (
            "• 2Y Bucket (短端敏感度)",
            "主要承載 Policy Rate 降息定價部位；確認 Long 2Y 倉位是否與 Fed 點陣圖預期匹配，控制短端資金滾動成本。",
        ),
        (
            "• 5Y Bucket (中端曲線樞紐)",
            "承載 Belly 做多或做空操作；注意 2s5s30s Butterfly 蝶式利差是否出現非對稱變形。",
        ),
        (
            "• 10Y Bucket (基準核心定價)",
            "做為 2s10s 陡峭化空頭端或利差交易基準端，嚴格防杜拍賣日前長端久期突發性放大。",
        ),
        (
            "• 30Y Bucket (超長端發債溢價)",
            "監控美國與歐元區超長端養老金/保險買盤吸收度，嚴格設限超長端 DV01 限額，防止財政赤字溢價引發單日巨虧。",
        ),
    ]
    for h, b in tenor_items:
        ph = tf_pl.add_paragraph()
        ph.text = h
        ph.font.size = Pt(10)
        ph.font.bold = True
        ph.font.color.rgb = CRIMSON
        ph.space_before = Pt(6)
        pb = tf_pl.add_paragraph()
        pb.text = b
        pb.font.size = Pt(8.8)
        pb.font.color.rgb = TEXT_DARK
        pb.space_before = Pt(2)

    # Right: Stress Testing & Alerts
    x_pr = Inches(6.8)
    y_pr = Inches(1.5)
    w_pr = Inches(5.733)
    h_pr = Inches(4.9)
    add_card(s9, x_pr, y_pr, w_pr, h_pr, RGBColor(248, 250, 252), SLATE_BORDER)

    tb_pr = s9.shapes.add_textbox(
        x_pr + Inches(0.25), y_pr + Inches(0.2), w_pr - Inches(0.5), h_pr - Inches(0.4)
    )
    tf_pr = tb_pr.text_frame
    tf_pr.word_wrap = True

    pr = tf_pr.paragraphs[0]
    pr.text = "⚡ 極端宏觀情境壓力測試 (Scenario Stress Tests)"
    pr.font.size = Pt(13)
    pr.font.bold = True
    pr.font.color.rgb = NAVY_DARK

    stress_items = [
        (
            "• 情境 1：緊急降息 50bp 狂潮 (Bull Steepener Shock)",
            "評估短端跳水 50bp、長端僅下行 15bp 之預估 P&L 獲利，檢驗陡化策略之槓桿承受度。",
        ),
        (
            "• 情境 2：財政發債失敗與拍賣大尾部 (Supply Shock)",
            "模擬 10Y/30Y 殖利率單日暴衝 35bp，檢驗長端空頭保護（Short Duration）能否有效抵消資本利得損失。",
        ),
        (
            "• 情境 3：日圓大暴升破 135 (Carry Trade Unwind)",
            "評估全球跨境套利平倉引發的離岸美元流動性驟緊與外圍公債利差走闊衝擊。",
        ),
        (
            "• 系統即時 Alert 反應",
            "當個別天期或總部位 DV01 超過風控閾值，看板立即跳出黃色/紅色警示，交易員需在 30 分鐘內執行對沖減倉。",
        ),
    ]
    for h, b in stress_items:
        ph = tf_pr.add_paragraph()
        ph.text = h
        ph.font.size = Pt(10)
        ph.font.bold = True
        ph.font.color.rgb = RGBColor(3, 105, 161)
        ph.space_before = Pt(6)
        pb = tf_pr.add_paragraph()
        pb.text = b
        pb.font.size = Pt(8.8)
        pb.font.color.rgb = TEXT_DARK
        pb.space_before = Pt(2)

    add_action_banner(
        s9,
        "未雨綢繆的情境測試是交易員的救命繩索：每天 14:00 必看壓力測試報表，確保投資組合在最極端黑天鵝事件下依然具備生存能力。",
    )

    # ═══════════════════════════════════════════════════════════════════════
    # SLIDE 10: 盤後打卡、P&L 歸因與每日複盤
    # ═══════════════════════════════════════════════════════════════════════
    s10 = prs.slides.add_slide(blank_layout)
    add_header(
        s10,
        "Stage 8：17:30 盤後打卡、P&L 四因子歸因與每日複盤（Review Loop）閉環",
        "17:30 Daily Review & Attribution",
        "10/12",
    )

    # 4 attribution factors
    pnl_factors = [
        (
            "1. Carry & Roll-down (息收與滑滾)",
            "持券票息與曲線滾動收益",
            "• 量化持有債券每日賺取的票息現金流。\n• 評估收益率曲線向下傾斜帶來的自然滑滾資本利得（Roll-down Return）。\n• 確認 Carry 是否足以抵消融資拆借利率（Repo Cost）。",
            SKY_BLUE,
        ),
        (
            "2. Curve Shift (曲線平移與扭轉)",
            "總體久期平移與 2s10s 陡峭化貢獻",
            "• 區分是平行移動（Parallel Shift）還是斜率陡化（Steepening）所貢獻的損益。\n• 精算 2s10s 利差擴大帶來的正向 Alpha，驗證晨間假說正確性。",
            PURPLE,
        ),
        (
            "3. Spread P&L (跨國主權利差)",
            "法德利差、義法利差或英美利差",
            "• 檢視外圍公債利差（如 BTP-OAT、OAT-Bund）走勢對投資組合的具體損益貢獻。\n• 評估信評展望或政治事件對利差的擾動幅度。",
            EMERALD,
        ),
        (
            "4. FX & Basis (匯率與交叉基差)",
            "匯率波動與離岸美元換匯成本",
            "• 外幣計價資產之匯率避險（FX Hedging）損益。\n• 交叉貨幣基差交換（Cross-Currency Basis Swap）波動造成的評價損益。",
            GOLD,
        ),
    ]

    for idx, (head, subhead, body, color_theme) in enumerate(pnl_factors):
        x = Inches(0.8 + idx * 3.0)
        y = Inches(1.5)
        add_card(s10, x, y, Inches(2.75), Inches(3.7), WHITE, SLATE_BORDER)

        hbar = s10.shapes.add_shape(
            MSO_SHAPE.RECTANGLE, x, y, Inches(2.75), Inches(0.1)
        )
        hbar.fill.solid()
        hbar.fill.fore_color.rgb = color_theme
        hbar.line.fill.background()

        tb = s10.shapes.add_textbox(
            x + Inches(0.15), y + Inches(0.18), Inches(2.45), Inches(3.35)
        )
        tf = tb.text_frame
        tf.word_wrap = True

        p1 = tf.paragraphs[0]
        p1.text = head
        p1.font.size = Pt(11)
        p1.font.bold = True
        p1.font.color.rgb = NAVY_DARK

        p2 = tf.add_paragraph()
        p2.text = subhead
        p2.font.size = Pt(9)
        p2.font.bold = True
        p2.font.color.rgb = color_theme
        p2.space_before = Pt(2)

        p3 = tf.add_paragraph()
        p3.text = body
        p3.font.size = Pt(8.5)
        p3.font.color.rgb = TEXT_DARK
        p3.space_before = Pt(6)

    # Bottom Review Database Box
    add_card(
        s10,
        Inches(0.8),
        Inches(5.35),
        Inches(11.733),
        Inches(1.15),
        RGBColor(245, 243, 255),
        RGBColor(221, 214, 254),
    )
    tb_b10 = s10.shapes.add_textbox(
        Inches(1.0), Inches(5.45), Inches(11.333), Inches(0.95)
    )
    tf_b10 = tb_b10.text_frame
    tf_b10.word_wrap = True

    pb1 = tf_b10.paragraphs[0]
    pb1.text = "📝 盤後打卡沉澱：判斷正誤、執行問題與明日計畫 (Continuous Improvement)"
    pb1.font.size = Pt(11)
    pb1.font.bold = True
    pb1.font.color.rgb = RGBColor(109, 40, 217)

    pb2 = tf_b10.add_paragraph()
    pb2.text = "• 記錄「今日學習事項」與「執行偏差（Slippage）」；點擊【保存今日複盤】將當日 P&L、Net DV01 與風險快照永久保存於 SQLite 資料庫。\n• 歷史複盤清單永久可查：累計雙打卡天數與判斷勝率，持續消除個人心理盲點，打造機構級交易員長期正期望值！"
    pb2.font.size = Pt(8.8)
    pb2.font.color.rgb = TEXT_DARK
    pb2.space_before = Pt(2)

    add_action_banner(
        s10,
        "複盤是普通交易員與頂尖交易員的真正分水嶺：不認真複盤的交易員只是一直在重複犯同樣的錯誤，每日打卡將經驗轉化為永久資產。",
    )

    # ═══════════════════════════════════════════════════════════════════════
    # SLIDE 11: 實戰案例：美債 2s10s 陡化全生命週期
    # ═══════════════════════════════════════════════════════════════════════
    s11 = prs.slides.add_slide(blank_layout)
    add_header(
        s11,
        "實戰情境案例：美債 2s10s 久期中性陡峭化策略在 Dashboard 中的完整生命週期",
        "End-to-End Case Study",
        "11/12",
    )

    case_steps = [
        (
            "Phase 1: 研報觸發 (09:30)",
            "• 交易員在「研報庫」閱讀 HSBC Global Research (Reach P38) 與 Barclays 研報。\n• 發現核心推論：Fed 降息確定壓低 2Y，但 Q3/Q4 發債洪水使 10Y/30Y 期限溢價高企。\n• 研報給出量化目標：美債 2s10s 利差預計走陡 +35bp。",
        ),
        (
            "Phase 2: 熱力圖驗證 (10:00)",
            "• 切換熱力圖「a.) 經濟驅動維度」：赤字發債焦點權重高達 88 分。\n• 切換至「c.) 券商機構觀點」：比對橫向矩陣，Barclays 與 HSBC 皆看陡曲線，無重大反向分歧。\n• 確認非共識定價：市場短端尚未完全計入 2 次以上降息，具備極佳賠率。",
        ),
        (
            "Phase 3: 一鍵轉入 Trade Sheet (11:15)",
            "• 在交易主題總覽勾選「美債 2s10s 曲線陡峭化與期限溢價重定價」。\n• 點擊「送至 Trade Sheet」，自動建立 2.5:1 契約比例之久期中性陡化單。\n• 設定參數：進場利差 +8bp，停利目標 +33bp，停損閾值 -2bp。",
        ),
        (
            "Phase 4: 部位監控與收盤複盤 (17:30)",
            "• 盤中觀察：當日 2Y 利率下跌 6bp，10Y 僅跌 1bp，2s10s 利差走陡 +5bp，單日貢獻正向 P&L。\n• 盤後打卡：P&L 歸因記錄為「Curve Steepening +5bp 貢獻」。\n• 隔日計畫：若明日非農就業疲軟，利差達 +25bp 以上時分批減碼 30% 鎖定獲利。",
        ),
    ]

    for idx, (head, body) in enumerate(case_steps):
        x = Inches(0.8 + (idx % 2) * 5.95)
        y = Inches(1.5 + (idx // 2) * 2.5)
        add_card(s11, x, y, Inches(5.75), Inches(2.35), WHITE, SLATE_BORDER)

        # Left color strip
        strip = s11.shapes.add_shape(
            MSO_SHAPE.RECTANGLE, x, y, Inches(0.12), Inches(2.35)
        )
        strip.fill.solid()
        strip.fill.fore_color.rgb = (
            CRIMSON
            if idx == 0
            else SKY_BLUE if idx == 1 else EMERALD if idx == 2 else PURPLE
        )
        strip.line.fill.background()

        tb = s11.shapes.add_textbox(
            x + Inches(0.25), y + Inches(0.15), Inches(5.3), Inches(2.05)
        )
        tf = tb.text_frame
        tf.word_wrap = True

        p1 = tf.paragraphs[0]
        p1.text = head
        p1.font.size = Pt(11.5)
        p1.font.bold = True
        p1.font.color.rgb = NAVY_DARK

        p2 = tf.add_paragraph()
        p2.text = body
        p2.font.size = Pt(8.8)
        p2.font.color.rgb = TEXT_DARK
        p2.space_before = Pt(4)

    add_action_banner(
        s11,
        "案例總結：從情報獲取到交易執行僅需 4 步驟，全流程在同一工作台完成，徹底杜絕資訊斷層與延遲！",
    )

    # ═══════════════════════════════════════════════════════════════════════
    # SLIDE 12: 交易員心法與晨會報告一鍵匯出
    # ═══════════════════════════════════════════════════════════════════════
    s12 = prs.slides.add_slide(blank_layout)
    bg12 = s12.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(13.333), Inches(7.5)
    )
    bg12.fill.solid()
    bg12.fill.fore_color.rgb = NAVY_DARK
    bg12.line.fill.background()

    line12 = s12.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, Inches(0.8), Inches(1.1), Inches(11.733), Inches(0.06)
    )
    line12.fill.solid()
    line12.fill.fore_color.rgb = CRIMSON
    line12.line.fill.background()

    tb12_h = s12.shapes.add_textbox(
        Inches(0.8), Inches(0.35), Inches(11.0), Inches(0.7)
    )
    tf12_h = tb12_h.text_frame
    p = tf12_h.paragraphs[0]
    p.text = "總結：頂尖利率交易員的 4 大黃金準則與晨會 PPT 一鍵輸出"
    p.font.size = Pt(20)
    p.font.bold = True
    p.font.color.rgb = WHITE

    # Left: 4 Golden Rules
    x_c = Inches(0.8)
    y_c = Inches(1.4)
    w_c = Inches(5.7)
    h_c = Inches(5.4)
    add_card(s12, x_c, y_c, w_c, h_c, NAVY_CARD, RGBColor(51, 65, 85))

    tb_c = s12.shapes.add_textbox(
        x_c + Inches(0.25), y_c + Inches(0.2), w_c - Inches(0.5), h_c - Inches(0.4)
    )
    tf_c = tb_c.text_frame
    tf_c.word_wrap = True

    p = tf_c.paragraphs[0]
    p.text = "🏆 利率交易員 4 大黃金作戰心法 (Golden Rules)"
    p.font.size = Pt(13)
    p.font.bold = True
    p.font.color.rgb = RGBColor(254, 240, 138)

    rules = [
        (
            "Rule 1: 假說先於報價，邏輯重於衝動",
            "開盤前必先盤前打卡寫下 3 個假說與失效條件，不因盤中跳動隨機下單；行情符合假說才重倉，不符合假說堅決觀望。",
        ),
        (
            "Rule 2: 善用相對價值 (RV)，摒棄純裸久期",
            "單邊押注長債漲跌容易遭遇赤字發債突襲；以 2s10s 陡峭化、BTP vs OAT 利差對沖鎖定超額收益。",
        ),
        (
            "Rule 3: 緊盯主權存底與央行干預防線",
            "央行不是市場敵人，而是最確定的邊界條件；USD/JPY 142-145、ECB TPI 等防線能提供極佳的非對稱賠率。",
        ),
        (
            "Rule 4: 堅持雙打卡複盤，累積數據資產",
            "輸贏都要在盤後清楚記錄歸因（Carry、Curve、Spread、FX）；每天複盤 10 分鐘，勝過盲目交易 100 天。",
        ),
    ]
    for h, b in rules:
        ph = tf_c.add_paragraph()
        ph.text = h
        ph.font.size = Pt(10)
        ph.font.bold = True
        ph.font.color.rgb = WHITE
        ph.space_before = Pt(7)
        pb = tf_c.add_paragraph()
        pb.text = b
        pb.font.size = Pt(8.5)
        pb.font.color.rgb = RGBColor(203, 213, 225)
        pb.space_before = Pt(2)

    # Right: One-click export & meetings
    x_ck = Inches(6.8)
    y_ck = Inches(1.4)
    w_ck = Inches(5.733)
    h_ck = Inches(5.4)
    add_card(s12, x_ck, y_ck, w_ck, h_ck, NAVY_CARD, RGBColor(51, 65, 85))

    tb_ck = s12.shapes.add_textbox(
        x_ck + Inches(0.25), y_ck + Inches(0.2), w_ck - Inches(0.5), h_ck - Inches(0.4)
    )
    tf_ck = tb_ck.text_frame
    tf_ck.word_wrap = True

    p = tf_ck.paragraphs[0]
    p.text = "📊 一鍵匯出 PPT 與團隊晨會溝通 (Team Collaboration)"
    p.font.size = Pt(13)
    p.font.bold = True
    p.font.color.rgb = RGBColor(147, 197, 253)

    exports = [
        (
            "• 頂部導航列一鍵點擊【📊 匯出 PPT 簡報】",
            "系統即時生成包含宏觀利率、外匯存底、研報橫向對比與 Trade Sheet 的全套 12 頁專業投影片，秒轉發早會路演。",
        ),
        (
            "• 研報資料庫一鍵點擊【PPT / PDF / MD】",
            "支援個別研報及交易主題之本地原版 PDF 離線調閱與多格式報告匯出，滿足風控審查與稽核要求。",
        ),
        (
            "• 交易室晨會 5 分鐘高效率報告架構：",
            "  1. 盤前打卡假說分享 (1 min)\n  2. 投行觀點橫向矩陣對比 (2 mins)\n  3. Trade Sheet 今日擬執行策略 (1 min)\n  4. DV01 與極端情境壓力防禦 (1 min)",
        ),
        ("• 數位化賦能：", "讓每一位利率交易員都配備機構頂級研報中樞與量化風控武器！"),
    ]
    for h, b in exports:
        ph = tf_ck.add_paragraph()
        ph.text = h
        ph.font.size = Pt(9.5)
        ph.font.bold = True
        ph.font.color.rgb = WHITE
        ph.space_before = Pt(5)
        pb = tf_ck.add_paragraph()
        pb.text = b
        pb.font.size = Pt(8.5)
        pb.font.color.rgb = RGBColor(203, 213, 225)
        pb.space_before = Pt(1)

    p_disc = tf_ck.add_paragraph()
    p_disc.text = "【內部指引】本操作手冊為永豐商業銀行/永豐金控利率交易台標準作業程序，請各交易員每日嚴格落實雙打卡與風控限額。"
    p_disc.font.size = Pt(7.5)
    p_disc.font.color.rgb = RGBColor(148, 163, 184)
    p_disc.space_before = Pt(10)

    # Save
    output_dir = str(DATA_DIR)
    os.makedirs(output_dir, exist_ok=True)
    output_path = os.path.join(
        output_dir, "RatesDesk_Trader_Workflow_Guide_20260908.pptx"
    )
    prs.save(output_path)
    print(f"[SUCCESS] Trader Guide PPT generated successfully: {output_path}")
    print(f"[INFO] Total slides: {len(prs.slides)}")
    print(f"[INFO] File size: {os.path.getsize(output_path):,} bytes")
    return output_path


if __name__ == "__main__":
    create_trader_guide()
