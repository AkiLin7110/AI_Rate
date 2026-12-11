"""Build a standalone, offline 16:9 HTML deck and its timed speaker script.

Run with project Python. Source text stays in slides.json. Local screenshots and
rendered decks are ignored by Git because they may contain licensed information.
"""
from __future__ import annotations
import base64
import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent

def esc(value: str) -> str:
    return html.escape(value).replace('\n', '<br>')

def media(name: str | None) -> str:
    if not name:
        return ''
    path = ROOT / 'local-assets' / name
    if not path.is_file():
        raise FileNotFoundError(f'Required screenshot missing: {path}')
    return 'data:image/png;base64,' + base64.b64encode(path.read_bytes()).decode()

def fonts() -> str:
    local = ROOT / 'local-assets' / 'fonts.css'
    if local.is_file():
        return local.read_text()
    return '@import url("https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;700&family=Noto+Sans+TC:wght@400;500;700;900&display=swap");'

def build() -> None:
    data = json.loads((ROOT / 'slides.json').read_text())
    slides = data['slides']
    main_count = data['main_count']
    sections = []
    notes = []
    elapsed = 0
    for index, slide in enumerate(slides):
        number = index + 1
        main = number <= main_count
        title = esc(slide['title'])
        items = ''.join(f'<article class="item"><span class="item-index">{i+1:02}</span><h3 class="editable" data-edit="s{number}-i{i}-h">{esc(item["label"])}</h3><p class="editable" data-edit="s{number}-i{i}-p">{esc(item["text"])}</p></article>' for i, item in enumerate(slide['items']))
        layout = slide['layout']
        visual = ''
        if layout == 'screenshot':
            visual = f'<figure class="capture {"macro" if number == 4 else "research"}"><div class="capture-frame"><img src="{media(slide["image"])}" alt="{esc(slide["lead"])}的本機實際介面截圖"></div><figcaption>實際介面 · 本機資料快照 · 2026.12.11<br>截圖供功能展示；資料日期與涵蓋以來源標示為準。</figcaption></figure>'
        if layout == 'ai':
            visual = '<div class="ai-visual" aria-label="每市場最多20則輸入，整理成最多5點重點"><div><strong>20</strong><span>則來源上限／市場</span></div><span class="ai-arrow">→</span><div><strong>5</strong><span>點摘要上限／市場</span></div><p>來源標題／RSS 摘要 → Codex 整合 → 引用與數值檢查</p></div>'
        section = f'''<!-- === SLIDE {number}: {html.escape(slide['title'].replace(chr(10), ' '))} === -->
<section class="slide layout-{layout} {'backup' if not main else ''} {'active visible' if index == 0 else ''}" data-slide="{number}" data-seconds="{slide['seconds']}" aria-label="第 {number} 頁：{html.escape(slide['title'])}">
  <header><span>AI_RATES <i>/</i> TRADING DESK</span><span>{'應用效益與推廣提案' if main else '細節與問答備用'}</span></header>
  <div class="heading"><div class="eyebrow">{esc(slide['tag'])}{' · 10 MINUTES' if number == 1 else ''}</div><h{'1' if number == 1 else '2'} class="editable reveal" data-edit="s{number}-title">{title}</h{'1' if number == 1 else '2'}><p class="lead editable reveal" data-edit="s{number}-lead">{esc(slide['lead'])}</p></div>
  <div class="slide-content">{visual}<div class="items">{items}</div></div>
  <footer><span>{'少一點登入與翻找，多一點研究與判斷' if main else 'BACKUP · 僅於追問時使用'}</span><span>{number:02} <i>/</i> {main_count if main else len(slides):02}</span></footer>
  <aside class="speaker-notes" hidden>{html.escape(slide['notes'])}</aside>
</section>'''
        sections.append(section)
        start = f'{elapsed//60:02}:{elapsed%60:02}' if main else 'Q&A'
        elapsed += slide['seconds']
        end = f'{elapsed//60:02}:{elapsed%60:02}' if main else ''
        refs = ''.join(f'<li><code>{html.escape(source)}</code></li>' for source in slide['sources'])
        notes.append(f'<section id="s{number}" class="note"><div class="timing">第 {number} 頁 · {start}{"–" + end if end else ""}{" · " + str(slide["seconds"]) + " 秒" if main else ""}</div><h2>{title}</h2><p class="spoken">{html.escape(slide["notes"])}</p><details><summary>畫面重點與內容依據</summary><ul>{"".join("<li><b>" + esc(item["label"]) + "</b>：" + esc(item["text"]) + "</li>" for item in slide["items"])}</ul><ul class="refs">{refs}</ul></details><a class="back" href="presentation.html#{number}">開啟這一頁簡報 ↗</a></section>')
    assert elapsed == 600, f'Main talk must total 600 seconds, got {elapsed}'
    css = fonts() + '\n' + (ROOT / 'deck.css').read_text()
    js = (ROOT / 'controller.js').read_text()
    toc = ''.join(f'<button type="button" data-goto="{i+1}"><small>{i+1:02} · {"主報告" if i<main_count else "BACKUP"}</small>{esc(s["title"]).replace("<br>", " ")}</button>' for i,s in enumerate(slides))
    document = f'''<!doctype html>
<html lang="zh-Hant"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="description" content="AI_Rates 交易室 AI 使用效益與推廣提案：10分鐘主報告、詳細備用與逐頁講稿"><title>{esc(data['title'])}</title><style>{css}</style></head>
<body><div class="deck-viewport"><main class="deck-stage" id="deckStage">{''.join(sections)}</main></div>
<!-- === NAVIGATION: outside the fixed stage === -->
<nav class="deck-controls" aria-label="簡報控制"><button id="prev" title="上一頁">←</button><button id="tocOpen" title="頁面索引（G）">索引</button><output id="counter" aria-live="polite"></output><button id="next" title="下一頁">→</button><button id="notesOpen" title="逐頁講稿（P）">講稿</button><button id="fullscreen" title="全螢幕（F）">全螢幕</button></nav>
<div class="edit-hotzone" title="編輯文字（E）"></div><button class="edit-toggle" id="editToggle">編輯文字 E</button><button class="save-edit" id="saveEdit">另存簡報 Ctrl+S</button>
<dialog id="toc"><div class="toc-heading"><h2>報告索引</h2><button id="tocClose">關閉 Esc</button></div><p>1–14 頁為 10 分鐘主報告；15–39 頁供細節追問。</p><div class="toc-grid">{toc}</div></dialog>
<script>{js}</script></body></html>'''
    (ROOT / 'presentation.html').write_text(document)
    coaching = ''.join(f'<article><h3>{esc(title)}</h3><p>{esc(text)}</p></article>' for title,text in data['coaching'])
    note_css = fonts() + '''
/* === SPEAKER DOCUMENT: readable at normal zoom and printable === */
*{box-sizing:border-box}body{margin:0;background:#f5f4ef;color:#183f40;font:21px/1.9 "Noto Sans TC",sans-serif}main{max-width:1040px;margin:auto;padding:50px 40px 100px}h1{font-size:42px;line-height:1.4}h2{font-size:32px;line-height:1.5}h3{font-size:24px}a{color:#9f3127}nav{display:flex;gap:20px;flex-wrap:wrap;border-bottom:2px solid #cf4436;padding-bottom:24px}section.note{padding:40px 0;border-bottom:1px solid #b7c1b9;scroll-margin-top:20px}.timing{font:18px "DM Sans",sans-serif;color:#9f3127;letter-spacing:1px}.spoken{font-size:23px;line-height:2.1}summary{cursor:pointer}code{font-size:16px;overflow-wrap:anywhere}.refs{color:#566963}.coach{padding:35px;background:#e7ece6;margin-top:60px}.coach article{padding:10px 0;border-bottom:1px solid #c1cdc5}.back{font-size:17px}button{font:inherit}@media print{body{background:white}main{padding:0;max-width:none}.note{break-inside:avoid}nav,.back{display:none}details{display:block}summary{display:none}.coach{break-before:page}h1{font-size:30px}h2{font-size:24px}.spoken{font-size:17px}body{font-size:16px}.refs{font-size:13px}}
'''
    note_document = f'''<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>AI_Rates｜10分鐘逐頁講稿與長官問答</title><style>{note_css}</style></head><body><main><nav><a href="presentation.html">開啟簡報</a><a href="#s15">跳到 backup 講稿</a><a href="#coaching">上台策略與老闆可能喜歡的原因</a><button onclick="window.print()">列印／另存講稿 PDF</button></nav><h1>AI_Rates｜10 分鐘逐頁講稿</h1><p>14 頁主報告，配置時間合計 10:00。請依說話速度排練；秒數為配時建議。後附 25 頁 backup 講解與問答，主報告結束後依追問選用。</p><p><b>報告口徑：</b>聚焦減少反覆登入 BBG、翻找與逐篇初讀券商報告的時間，爭取推廣給其他同仁。已實作、使用限制與後續建議分開說明；未提供的效益數字不自行填造。</p>{''.join(notes)}<section class="coach" id="coaching"><h2>上台策略｜僅供報告者準備</h2>{coaching}</section></main></body></html>'''
    (ROOT / 'speaker-notes.html').write_text(note_document)
    print(f'Built {len(slides)} slides ({main_count} main / {len(slides)-main_count} backup), 600 seconds')
    print('presentation.html:', (ROOT / 'presentation.html').stat().st_size, 'bytes')

if __name__ == '__main__':
    build()
