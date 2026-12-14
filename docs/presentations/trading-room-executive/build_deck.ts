/** Build editable PowerPoint decks and a timed speaking guide from checked content. */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const PptxGenJS = require('pptxgenjs');
const sharp = require('sharp');
const skillDir = process.env.PPTX_SKILL_DIR;
if (!skillDir) throw new Error('Set PPTX_SKILL_DIR to the installed pptx skill directory.');
const { applyTheme } = require(path.join(skillDir, 'scripts/apply_theme.js'));
const root = path.dirname(fileURLToPath(import.meta.url));
const output = path.join(root, 'output');
const input = JSON.parse(fs.readFileSync(path.join(root, 'content.json'), 'utf8'));
const assets = process.env.RATES_DECK_ASSETS || path.resolve(root, '../ai-rates-adoption/local-assets');
fs.mkdirSync(output, { recursive: true });
const THEME = {
  name: 'Rates Desk Executive', headFontFace: 'Arial', bodyFontFace: 'Arial',
  colors: { dk1: '070D1A', lt1: 'FFFFFF', dk2: '405B62', lt2: 'EDF4F3',
    accent1: '0891B2', accent2: 'B8324D', accent3: '22D3EE', accent4: '5A786B',
    accent5: '6C7288', accent6: '94A3B8', hlink: '0891B2', folHlink: 'B8324D' },
};
const W = 13.333333, H = 7.5;
const sectionMain = 'Block 1｜主報告（10 分鐘）', sectionBackup = 'Block 2｜備援與功能詳解';
const crops = {
  'macro.png': { left: 275, top: 365, width: 1295, height: 610 },
  'reports.png': { left: 275, top: 185, width: 1295, height: 775 },
  'news.png': { left: 295, top: 790, width: 620, height: 210 },
};
for (const [file, crop] of Object.entries(crops)) {
  const src = path.join(assets, file);
  if (!fs.existsSync(src)) throw new Error(`Missing local screenshot: ${src}`);
  // Crop only for slide readability. Preserve the original screenshot unchanged.
  await sharp(src).extract(crop).png().toFile(path.join(output, file));
}

function assertContent() {
  if (input.main_count !== 9 || input.slides.slice(0,9).reduce((n,s)=>n+s.seconds,0) !== 600)
    throw new Error('Main report must have nine slides and exactly 600 seconds.');
  for (const s of input.slides) {
    if (!s.title || !s.notes || !s.items.length || !s.sources.length) throw new Error(`Incomplete slide ${s.id}`);
    for (const ref of s.sources) {
      const file = ref.split(':')[0];
      if (!fs.existsSync(path.resolve(root, '../../..', file))) throw new Error(`Missing source ${ref}`);
    }
  }
}
assertContent();

async function build(fileName, slides) {
  const p = new PptxGenJS();
  p.layout = 'LAYOUT_WIDE';
  p.author = 'Rates Desk'; p.subject = 'AI 效益、資料流程與交易室操作 SOP';
  p.title = input.title; p.company = 'Rates Desk'; p.lang = 'zh-TW';
  p.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
  const C = p.SchemeColor;
  const S = p.ShapeType;
  function text(sl, value, x, y, w, h, size=24, color=C.text1, extra={}) {
    sl.addText(value, { x,y,w,h,fontSize:size,color,margin:0,isTextBox:true,
      breakLine:false, valign:'mid', paraSpaceAfter:0, ...extra, objectName:extra.objectName || value.slice(0,30) });
  }
  function shape(sl, x,y,w,h,fill=C.background2, extra={}) {
    sl.addShape(S.roundRect, { x,y,w,h,rectRadius:0.15,radius:0.15,
      fill:{color:fill},line:{color:fill,transparency:100},...extra,
      objectName:extra.objectName || '內容背景' });
  }
  function pill(sl, label, x, y, w=1.65, h=0.36, fill='0E2A3B', fgColor='67E8F9') {
    sl.addShape(S.roundRect, { x, y, w, h, rectRadius: 0.14, radius: 0.14,
      fill: { color: fill }, line: { color: '164E63', width: 1 }, objectName: label });
    text(sl, label, x + 0.1, y + 0.02, w - 0.2, h - 0.04, 13, fgColor, { bold: true, align: 'center' });
  }
  for (const [name,dark,backup] of [['LIGHT',false,false],['DARK',true,false],['BACKUP',false,true]]) {
    p.defineSlideMaster({ title:name, background:{color:dark?'070D1A':C.background1}, margin:[0.5,0.6,0.5,0.6],
      slideNumber:{ x:12.05,y:7.02,w:0.65,h:0.24,color:dark?'94A3B8':C.text2,fontSize:11,align:'right',margin:0 },
      objects:[
        {text:{text:backup?'AI_RATES  /  Block 2：備援與功能詳解（B01–B33）':'AI_RATES  /  Block 1：交易室研究工作台',
          options:{x:0.6,y:7.02,w:8,h:0.25,fontSize:11,color:dark?'94A3B8':C.text2,margin:0,isTextBox:true,objectName:'共用頁尾'}}},
        {placeholder:{text:'',options:{name:'title',type:'title',x:0.6,y:0.78,w:12.1,h:1.2,
          fontSize:34,bold:true,color:dark?'FFFFFF':C.text1,margin:0,breakLine:false}}},
        {placeholder:{text:'',options:{name:'lead',type:'body',x:0.6,y:0.42,w:12.1,h:0.32,
          fontSize:14,bold:true,color:dark?'22D3EE':C.accent1,margin:0}}}
      ]
    });
  }
  p.addSection({title:sectionMain});
  for (const s of slides) {
    const backup = s.id > input.main_count;
    if (s.id===input.main_count+1) p.addSection({title:sectionBackup});
    const dark = ['cover','workflow','closing'].includes(s.layout);
    const sl = p.addSlide({masterName:backup?'BACKUP':dark?'DARK':'LIGHT', sectionTitle:backup?sectionBackup:sectionMain});
    let title=s.title;
    if (backup && title.length > 26 && !title.includes('\n')) {
      const pos=title.indexOf('｜');
      if(pos>=0) title=title.slice(0,pos+1)+'\n'+title.slice(pos+1);
    }
    sl.addText(title, {placeholder:'title'});
    const leadPrefix = backup ? `Block 2 · ${s.tag}｜` : `${String(s.id).padStart(2,'0')} · `;
    sl.addText(leadPrefix + (s.lead || '供長官追問與操作參考'), {placeholder:'lead'});
    const notes = `${s.tag}｜${s.seconds ? s.seconds+' 秒' : '依提問選用'}\n\n${s.notes}\n\n依據：\n${s.sources.join('\n')}\n${s.screenshot_note || ''}`;
    sl.addNotes(notes);
    if (['cover','closing'].includes(s.layout)) {
      text(sl, s.layout==='cover'
        ? '雙區塊簡報架構：Block 1 主報告 9 頁（10 分鐘）／ Block 2 備援與操作 SOP 33 頁（B01–B33）'
        : '期待的組織效益：效率可量測、判斷可追溯、研究可接續，先試用再決定擴大',
        0.6, 2.08, 12.1, 0.36, 14, '94A3B8');
      s.items.forEach((it,i)=>{
        const x=0.6+i*4.15;
        sl.addShape(S.roundRect, { x, y:2.68, w:3.83, h:2.55, rectRadius:0.14, radius:0.14,
          fill:{color:'101B2E'}, line:{color: i===0?'22D3EE':'26364F', width: i===0?1.5:1}, objectName:`卡片_${it.label}` });
        pill(sl, `${String(i+1).padStart(2,'0')} · ${it.label}`, x+0.26, 2.94, 1.55, 0.36);
        text(sl, it.text, x+0.26, 3.52, 3.31, 0.96, 20, 'E2E8F0');
        text(sl, '詳見主報告與備援詳解 →', x+0.26, 4.68, 3.31, 0.3, 13, '22D3EE', {bold:true});
      });
      text(sl, s.layout==='cover'?'10 分鐘主報告 · 含 33 頁互動備援與逐頁講稿':'建議決策：選場景（晨會準備＋研報初讀）、定窗口、設四維度驗收',
        0.6, 5.82, 12.1, 0.42, 16, '94A3B8');
    } else if (s.layout==='workflow') {
      text(sl, '依交易室日常工作串聯四大階段；各模組細節與 SOP 收錄於 Block 2 備援詳解（B01–B33）',
        0.6, 2.08, 12.1, 0.36, 14, '94A3B8');
      s.items.forEach((it,i)=>{
        const x=0.6+i*3.08, w=2.88;
        sl.addShape(S.roundRect, { x, y:2.68, w, h:2.65, rectRadius:0.14, radius:0.14,
          fill:{color:'101B2E'}, line:{color: i===0?'22D3EE':'26364F', width: i===0?1.6:1}, objectName:`流程_${it.label}` });
        pill(sl, `${String(i+1).padStart(2,'0')} · ${it.label}`, x+0.2, 2.94, 1.55, 0.36);
        text(sl, it.text, x+0.2, 3.52, w-0.4, 1.12, 19, 'E2E8F0');
        text(sl, '對應功能詳解 →', x+0.2, 4.78, w-0.4, 0.3, 12.5, '22D3EE', {bold:true});
      });
      text(sl, '十四個導覽入口；各模組依來源頻率與可得性更新（詳見 B01 完整功能版圖）',
        0.6, 5.82, 12.1, 0.42, 15, '94A3B8');
    } else if (s.layout==='screenshot') {
      const img=path.join(output,s.image);
      const meta=await sharp(img).metadata();
      const box={x:0.6,y:2.25,w:8.05,h:4.2};
      const scale=Math.min(box.w/meta.width,box.h/meta.height);
      const iw=meta.width*scale,ih=meta.height*scale;
      shape(sl,box.x-0.02,box.y-0.02,box.w+0.04,box.h+0.04,C.background2);
      sl.addImage({path:img,x:box.x,y:s.image==='news.png'?box.y+0.08:box.y+(box.h-ih)/2,w:iw,h:ih,
        altText:`${s.lead}；實際隔離副本截圖局部放大，非即時行情。`,objectName:`實際畫面 ${s.image}`});
      if(s.image==='news.png') {
        ['篩選公開來源','AI 整合主軸','逐點回查來源'].forEach((label,i)=>{
          shape(sl,0.82+i*2.6,5.68,2.4,0.5,C.background1);
          text(sl,label,0.92+i*2.6,5.73,2.2,0.36,20,C.accent1,{bold:true});
        });
      }
      s.items.forEach((it,i)=>{
        const y=2.25+i*1.32;
        text(sl,it.label,9.0,y,3.55,0.42,24,C.accent1,{bold:true});
        text(sl,it.text,9.0,y+0.46,3.55,0.68,22,C.text1);
      });
      text(sl,'實際畫面局部放大｜本機隔離副本 2026-12-11；未觸發更新／AI 重產',0.6,6.64,12.1,0.25,12,C.text2);
    } else if(s.layout==='pipeline') {
      const headers=['資料來源','處理方式','呈現方式'];
      headers.forEach((v,i)=>text(sl,v,0.85+i*4.15,2.25,3.55,0.4,23,C.accent1,{bold:true}));
      s.items.forEach((it,i)=>{
        const y=2.85+i*0.88;
        shape(sl,0.6,y,12.1,0.68,i%2===0?C.background2:C.background1);
        const parts=it.text.split(' → ');
        text(sl,it.label+'\n'+parts[0],0.83,y+0.04,3.48,0.66,22,C.text1,{bold:true});
        text(sl,parts[1],4.98,y+0.04,3.48,0.66,22,C.text1);
        text(sl,parts[2],9.13,y+0.04,3.38,0.66,22,C.text1);
      });
      text(sl,'本機保存：七市場資料庫＋共享工作庫＋文件原件庫；Funding 另讀來源快照',0.6,6.57,12.1,0.3,16,C.text2);
    } else if(s.layout==='sop') {
      s.items.forEach((it,i)=>{
        const col=i%3,row=Math.floor(i/3),x=0.6+col*4.15,y=2.35+row*2.05;
        shape(sl,x,y,3.83,1.72,C.background2);
        text(sl,it.label,x+0.22,y+0.21,3.39,0.5,26,C.accent1,{bold:true});
        text(sl,it.text,x+0.22,y+0.85,3.39,0.58,23,C.text1);
      });
      text(sl,'每一步留下產出：資料狀態 → 研究重點 → 原件論據 → 計畫 → 成交紀錄 → 複盤',0.6,6.64,12.1,0.25,15,C.text2);
    } else {
      const count=s.items.length;
      s.items.forEach((it,i)=>{
        const isThree=count===3;
        const col=isThree?i:i%2,row=isThree?0:Math.floor(i/2);
        const x=0.6+col*(isThree?4.15:6.2);
        const y=isThree?2.55:2.35+row*2.12;
        const w=isThree?3.83:5.9,h=isThree?3.25:1.82;
        shape(sl,x,y,w,h,C.background2);
        if(isThree){
          text(sl,String(i+1).padStart(2,'0'),x+0.25,y+0.25,1,0.7,40,C.accent1,{bold:true});
          text(sl,it.label,x+0.25,y+1.22,w-0.5,0.65,26,C.text1,{bold:true});
          text(sl,it.text,x+0.25,y+2.02,w-0.5,0.95,24,C.text1);
        } else {
          text(sl,it.label,x+0.25,y+0.18,w-0.5,0.48,24,C.accent1,{bold:true});
          const size=backup?21:24;
          text(sl,it.text,x+0.25,y+0.78,w-0.5,0.88,size,C.text1);
        }
      });
      if(s.layout==='metrics')text(sl,'待量測項目｜目前未宣稱已節省分鐘數、降低成本或提高交易報酬',0.6,6.67,12.1,0.25,15,C.text2);
    }
  }
  const target=path.join(output,fileName);
  await p.writeFile({fileName:target});
  await applyTheme(target,THEME);
  console.log(target);
}
await build('AI_Rates_長官報告_10分鐘_含備援.pptx',input.slides);
await build('AI_Rates_長官報告_10分鐘_主報告.pptx',input.slides.slice(0,input.main_count));
let elapsed=0;
function time(n){return `${Math.floor(n/60)}:${String(n%60).padStart(2,'0')}`;}
let guide=`${input.title}\n版本日期：${input.date}\n主報告 9 頁／600 秒；備援 33 頁（不計入 10 分鐘）\n\n使用方式\n主報告版適合直接播放；完整版第 10 頁起為備援，依提問跳頁。\n逐頁講稿亦已寫入 PowerPoint 講者備註；以下時段含看圖與換頁停頓，請先試講。\n主報告內文採 22–28 pt，備援正文 21–24 pt；標題 36 pt。截圖屬輔助證據。\n\n老闆可能喜歡的原因\n1. 把成果連到晨會準備、研報初讀與交接，對應重複工作的改善。\n2. 可以沿來源、期間、原件和人工紀錄追問，讓討論有根據。\n3. 有試用場景、負責窗口與驗收方法，容易決定是否投入資源。\n4. 清楚區分 AI、規則計算與人的責任，呈現可管理的落地方式。\n這些是提案的說服邏輯，無法保證主管喜好或獎金；後續採用與量測成果更有說服力。\n\n10 分鐘主報告配時\n`;
for(const s of input.slides.slice(0,9)){
 guide+=`${String(s.id).padStart(2,'0')}｜${time(elapsed)}–${time(elapsed+s.seconds)}｜${s.title.replaceAll('\n','／')}\n`;
 elapsed+=s.seconds;
}
guide+='\n備援頁索引（括號為 PowerPoint 頁碼）\n';
for(const s of input.slides.slice(9))guide+=`${s.title}（${s.id}）\n`;
guide+='\n逐頁講稿與追問答覆\n';
elapsed=0;
for(const s of input.slides){
 guide+=`\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n第 ${s.id} 頁｜${s.title.replaceAll('\n','／')}\n`;
 if(s.seconds){guide+=`配時 ${time(elapsed)}–${time(elapsed+s.seconds)}（${s.seconds} 秒）\n`;elapsed+=s.seconds;}
 else guide+='備援頁：依提問使用，不逐頁報告\n';
 guide+=`\n畫面重點\n${s.items.map(i=>`${i.label}：${i.text}`).join('\n')}\n\n口述稿\n${s.notes}\n\n查核依據\n${s.sources.join('\n')}\n`;
 if(s.screenshot_note)guide+=s.screenshot_note+'\n';
}
fs.writeFileSync(path.join(output,'AI_Rates_逐頁講稿與追問手冊.txt'),guide);
