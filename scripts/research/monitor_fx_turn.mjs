// Rebuild a formula-driven daily workbook from one validated Bloomberg snapshot.
import fs from "node:fs/promises";
import path from "node:path";
import {createRequire} from "node:module";
import {pathToFileURL} from "node:url";
import assert from "node:assert/strict";
const [, , out, runtime] = process.argv;
const require = createRequire(path.join(runtime, "package.json"));
const {Workbook, SpreadsheetFile} = await import(pathToFileURL(require.resolve("@oai/artifact-tool")));
const data = JSON.parse(await fs.readFile(path.join(out,"data.json"),"utf8"));
const wb = Workbook.create();
const sheets = ["今日監控","進場日曆","進出場","跨年紀錄","成本設定","損益模型","報價輸入","資金曲線","說明"].map(n=>wb.worksheets.add(n));
const [main,timing,exit,trend,cost,build,raw,rates,guide]=sheets;
const R=(s,r)=>s.getRange(r);
const put=(s,r,x)=>{R(s,r).values=[[x]]};
const form=(s,r,x)=>{R(s,r).formulas=[["="+x]]};
const serial=x=>Date.parse(x+"T00:00:00Z")/86400000+25569;
const L=i=>i<26?String.fromCharCode(65+i):"A"+L(i-26);
const fmt='#,##0.00;(#,##0.00);0.00', pts='0.000;-0.000;0.000', pct='0.0000%;-0.0000%;0.0000%', datefmt='yyyy/mm/dd';
const check=[],print=[],font="Helvetica Neue",ink="#213D50",teal="#0F6765",light="#DEEDF0";
function head(s,i,labels){
  const keys=labels.split(" "),r=s.getRangeByIndexes(i-1,1,1,keys.length);
  r.values=[keys]; r.format.fill="#F2F2F2";r.format.font.bold=true;r.format.horizontalAlignment="center";
  check.push("--neutral-header",s.name+"!B"+i+":"+L(keys.length)+i);
}
function init(s,title,note,labels,n,widths=[]){
  const keys=labels.split(" "),end=L(keys.length),body=R(s,"A2:"+end+n);
  body.format.font={name:font,size:10,color:ink};body.format.verticalAlignment="center";body.format.rowHeight=14;
  s.showGridLines=false;s.tabColor=sheets.indexOf(s)<4?teal:s===cost?"#BF8636":"#6D8BA3";
  R(s,"A1").format.columnWidth=2.83203125;
  keys.forEach((h,i)=>s.getCell(0,i+1).format.columnWidth=widths[i]||Math.max(14,4+2*h.length));
  put(s,"B2",title);const row=R(s,"B2:"+end+"2");row.format.font={name:font,size:14,color:ink,bold:true};row.format.rowHeight=23;
  row.format.borders={bottom:{style:"thin",color:"#84A9B3"}};
  put(s,"B3",s.name);R(s,"B3").format.font.color=teal;
  put(s,"B5",note);R(s,"B5").format.font.italic=true;head(s,7,labels);
  if(s!==guide&&s!==cost){s.freezePanes.freezeRows(7);s.freezePanes.freezeColumns(3)}
  check.push("--title",s.name+"!B2:"+end+"2","--gutter",s.name+"!A");
  print.push(sheets.indexOf(s)<4?"--print-output":"--print-input",s.name);
}
function band(s,row,last,text){
  put(s,"A"+row,"x");R(s,"A"+row).format.font.color="#CBDBE0";
  put(s,"B"+row,text);let r=R(s,"B"+row+":"+last+row);r.format.fill=light;r.format.font.bold=true;
  r.format.borders={preset:"outside",style:"thin",color:"#C8D9DE"};
}
function columns(s,cols,style,last=27,first=8){
  for(const col of cols.split(" "))R(s,col+first+":"+col+last).setNumberFormat(style);
}
function values(s,i,rows){
  if(rows.length)s.getRangeByIndexes(i-1,1,rows.length,rows[0].length).values=rows;
}
const cfg=[
 ["美元本金","usd","USD","交付的美元金額，遠期起息用近端遠期匯率換算左幣本金。"],
 ["固定資金加點","fixed_bp","bp／年","美元借款與外幣存放相對各自 OIS 的合計摩擦。"],
 ["滾動資金加點","roll_bp","bp／年","美元按 SOFR 滾動，另計本欄合計摩擦。"],
 ["起息前預留","reserve_bp","bp／年","預設為 0。免收期間從即期交割至後段起息，壓測及反手亦免收。"],
 ["每筆手續費","ticket","USD","直接交易一筆，合成遠期兩筆，反手再一筆。"],
 ["壓測加點下限","stress_bp","bp／年","起息後加點取較高值。僅當預留費大於零才對預留費套用下限。"],
 ["價差倍數","spread_multiple","倍","以各腿中價對稱拉寬，1 表示沿用原價差。"],
 ["尾款匯率衝擊","residual_shock","%","外幣正餘額除以 1 加衝擊，負餘額除以 1 減衝擊。"],
 ["滾動額外壓力","roll_shock_bp","bp／年","壓力情境另外上調美元資金成本。"]
];
init(cost,"資金與風險假設  ｜  藍字可試算","本頁調整即時反映在損益模型及今日監控。每日重建時讀取同資料夾 costs.json，永久變更請改該檔。",
  "輸入項目 試算值 單位 計算方式 欄位代碼",21,[23,18,14,76,24]);
values(cost,8,cfg.map(([a,b,c,d])=>[a,data.cost[b],c,d,b]));
R(cost,"D8:D16").format.horizontalAlignment="center";R(cost,"C8:C16").format.font.color="#0000FF";R(cost,"C8:C16").format.fill="#EEF6FF";columns(cost,"C",fmt,16);R(cost,"C15").setNumberFormat("0.00%");
put(cost,"B18","設定有效");
form(cost,"C18","IF(AND(COUNT(C8:C16)=9,MIN(C8:C16)>=0,C8>0,C14>=1,C15<1),1,0)");
put(cost,"E18","1 表示有效。空白、負值或不合理的壓力設定會停止試算。");
const snapshot=data.asof+"  ·  "+data.source+"  ·  "+(data.fresh?"當日快照，成交前重詢":"歷史參考，禁止據此進場");
init(raw,"報價與分段利率因子  ｜  "+data.asof,"Bloomberg 即期採中價。遠期點數單位為 0.0001。三個因子是持有期間的利息率，未年化。原始報價與交割日保留於每日 JSON。",
"幣別 交易 起息 到期 天數 預留天 即期 短Bid 短Ask 長Bid 長Ask 本幣因子 固定因子 滾動因子 跨年 當日",27,[12,15,16,16,10,10]);
values(raw,8,data.rows.map(x=>[x.ccy,x.trade,serial(x.start),serial(x.end),x.days,x.wait,x.spot,x.nb,x.na,x.fb,x.fa,x.local,x.fixed,x.rolling,+x.turn,+data.fresh]));
columns(raw,"D E",datefmt);columns(raw,"I J K L",pts);columns(raw,"H","0.000000");columns(raw,"M N O","0.000000%");
R(raw,"D8:Q27").format.font.color="#0000FF";
init(build,"現金流與損益兩平  ｜  每筆 USD","右側列示壓測與資金容許加點。USD 隱含利率扣除對應美元 OIS 得溢價，尚未扣手續費與資金加點。負損益以括號表示。",
"幣別 組合 Bid Ask 近端匯率 採用點數 左幣本金 每點美元 毛收入 固定成本 滾動成本 固定淨利 滾動淨利 固定兩平 滾動兩平 隱含美元 溢價bp 壓測點數 壓測近端 壓測尾款 壓測毛利 固定壓測 滾動壓測 固定上限bp 滾動上限bp 反手兩平 狀態",27,[11,16,12,12,14,14,19,14]);
for(let i=8;i<=27;i++){
  const a=data.rows[i-8],eur=a.ccy==="EUR",ff=!!a.near,leg=ff?2:1;
  const rawcol=l=>"'報價輸入'!"+l+i,p=l=>l+i,k=n=>"'成本設定'!$C$"+n;
  const D=k(8),d=rawcol("F"),w=rawcol("G"),s=rawcol("H"),loc=rawcol("M"),usd=rawcol("N"),fl=rawcol("O");
  const fee=(n,stress=false)=>{
    const bp=r=>stress?"MAX("+k(r)+","+k(13)+")":k(r);
    const reserve=stress?"IF("+k(11)+"=0,0,"+bp(11)+")":k(11);
    return D+"*("+d+"*"+bp(n)+"+"+w+"*"+reserve+")/3600000+"+leg+"*"+k(12)
  };
  const sign=eur?"+":"-",minus=eur?"-":"+";
  const base=[
   rawcol("B"),rawcol("C"),rawcol("K")+"-"+rawcol("J"),rawcol("L")+"-"+rawcol("I"),
   s+"+"+rawcol(eur?"J":"I")+"/10000",p(eur?"D":"E"),eur?D+"/"+p("F"):D,
   p("H")+"/10000"+(eur?"":"/"+s),
   eur?p("H")+"*("+loc+"*"+s+"+"+p("G")+"/10000)":D+"*("+p("F")+"*"+loc+"-"+p("G")+"/10000)/"+s,
   D+"*"+usd+"+"+fee(9),D+"*"+fl+"+"+fee(10),p("J")+"-"+p("K"),p("J")+"-"+p("L"),
   p("G")+minus+p("M")+"/"+p("I"),p("G")+minus+p("N")+"/"+p("I"),
   'IFERROR('+p("J")+"/"+D+"*360/"+d+',"n.a.")',"("+p("Q")+"-"+usd+"*360/"+d+")*10000",
   p("G")+minus+"("+p("E")+"-"+p("D")+")*("+k(14)+"-1)/2",
   p("F")+sign+"("+rawcol("J")+"-"+rawcol("I")+")*("+k(14)+"-1)/20000",
   eur?D+"/"+p("T")+"*"+loc+"*"+s:D+"*("+p("T")+"*"+loc+"-"+p("S")+"/10000)/"+s,
   p("U")+"/IF("+p("U")+">=0,1+"+k(15)+",1-"+k(15)+")"+(eur?"+"+D+"/"+p("T")+"*"+p("S")+"/10000":""),
   p("V")+"-"+D+"*"+usd+"-("+fee(9,true)+")",
   p("V")+"-"+D+"*"+fl+"-("+fee(10,true)+")-"+D+"*"+d+"*"+k(16)+"/3600000",
   k(9)+"+"+p("M")+"*3600000/"+D+"/"+d,k(10)+"+"+p("N")+"*3600000/"+D+"/"+d,
   ff?p("G")+minus+"("+D+"*"+w+"*"+k(11)+"/3600000+3*"+k(12)+")/"+p("I"):'""',
   'IF('+rawcol("P")+'=0,"未跨年",IF('+rawcol("Q")+'=0,"僅參考",IF(MIN(M'+i+',W'+i+')>0,IF(MIN(N'+i+',X'+i+')>0,"兩者可詢","固定詢價"),IF(MIN(N'+i+',X'+i+')>0,"滾動詢價","略過"))))'
  ];
  R(build,"B"+i+":AB"+i).formulas=[base.map((x,j)=>"="+(j<=5?x:'IF('+k(18)+'=1,'+x+','+(j===26?'"檢查成本"':'""')+')'))];
}
columns(build,"D E G O P S AA",pts);columns(build,"F T","0.000000");columns(build,"H I J K L M N R U V W X Y Z",fmt);columns(build,"Q",pct);

const idx=data.rows.map((a,j)=>({a,i:8+j})).sort((a,b)=>Number(b.a.turn)-Number(a.a.turn));
init(main,"EUR、CAD 跨年美元監控  ｜  "+snapshot,"每筆以美元計，負值以括號表示。按是否跨年排序。EUR 採 B/S 看 Bid，CAD 採 S/B 看 Ask。兩平皆已計入資金及交易費用。",
 "幣別 交易 期間 跨年 溢價bp 點數 固定兩平 滾動兩平 固定淨利 滾動淨利 訊號 固定壓測 滾動壓測 Bid Ask 隱含美元",35,[10,13,19,9,11,11,12,12,13,13,14,13,13,12,12,13]);
const link=(s,l,i)=>"='"+s.name+"'!"+l+i;
for(const [j,{a,i}] of idx.entries()){
  const t=j+8;
  put(main,"D"+t,a.start.slice(5).replace("-","/")+" – "+a.end.slice(5).replace("-","/"));
  put(main,"E"+t,a.turn?"是":"否");
  R(main,"B"+t+":C"+t).formulas=[["B","C"].map(l=>link(build,l,i))];
  R(main,"F"+t+":Q"+t).formulas=[["R","G","O","P","M","N","AB","W","X","D","E","Q"].map(l=>link(build,l,i))];
  if(!a.turn)R(main,"B"+t+":Q"+t).format.fill="#F3F5F7";
  else if(a.trade==="2W×3W"||a.trade==="1W×2W"||a.trade==="1W"||a.trade==="2W"){
    R(main,"B"+t+":Q"+t).format.fill=light;R(main,"B"+t+":Q"+t).format.font.bold=true;
  }
}
R(main,"L8:L27").format.horizontalAlignment="center";R(main,"B8:C27").format.font.color="#008000";
columns(main,"F J K M N",fmt);columns(main,"G H I O P",pts);columns(main,"Q",pct);
R(main,"J8:K27").conditionalFormats.addCustom("=J8>0",{fill:"#E0F0EA",font:{bold:true,color:teal}});
band(main,29,"Q","判讀規則  ｜  請先確認交易日、起訖日與可成交報價");
for(const [j,line] of [
 "點數是可供應美元的一側。EUR 須高於兩平點，CAD 須低於兩平點。實際跨期由 Bloomberg 的兩個交割日判斷。",
 "溢價未扣額外成本。固定與滾動各自須通過淨利及壓測雙重門檻，才進入詢價。歷史與假日快照不發進場訊號。",
 "滾動以月 SOFR 期貨估計。固定以美元 OIS 作資金基準。預留費設為零時，起息前不計費，起息後按實際天數計息。",
 "同一組報價可能構成多種交易，損益不可加總。試算僅適用表頭報價日。資料擷取時間（台北） "+data.captured
].entries())put(main,"B"+(30+j),line);
put(main,"B34","進場日曆依 2020–2025 年六次跨年比較各天期的最佳觀察日。歷史排名不會觸發詢價訊號。");
init(timing,"跨年 FF 進場日曆  ｜  "+data.asof,
 "從遠端首次跨年起算，缺價日照計。各組鎖定與滾動分別按六年平均淨利排名。標示日期為預估，實際交割以 BBG 為準。",
 "幣別 天期 報價日位置 首日 末日 鎖定觀察日 鎖定序 鎖定均利 勝率 滾動觀察日 滾動序 滾動均利 勝率 同序年數 同序鎖定 同序滾動",26,
 [10,13,14,14,14,15,10,12,10,15,10,12,10,12,12,12]);
const calendar=data.timing||[];
if(!calendar.length)put(timing,"B8","未載入 2020–2025 年回測，或報價日在訓練期內。");
values(timing,8,calendar.map(r=>{
 const f=r.fixed.peak,u=r.rolling.peak,c=r.current;
 return [r.ccy,r.trade,r.status,serial(r.first),serial(r.last),
   r.fixed.target?serial(r.fixed.target):"無對應日",f?.seq,f?.fixed,f?.wf,
   r.rolling.target?serial(r.rolling.target):"無對應日",u?.seq,u?.rolling,u?.wr,c?.n,c?.fixed,c?.rolling].map(v=>v??null);
}));
columns(timing,"E F G K",datefmt,19);columns(timing,"I M P Q",fmt,19);columns(timing,"J N","0.0%",19);
for(const [i,r] of calendar.entries()){
 for(const [mode,block] of [["fixed",["G","J"]],["rolling",["K","N"]]]){
  if(r.seq&&r[mode].target===data.asof) R(timing,block[0]+(8+i)+":"+block[1]+(8+i)).format.fill=light;
 }
}
band(timing,21,"Q","如何使用  ｜  每個幣別的六個組合有重疊，同日損益不可相加");
values(timing,22,[
 ["歷史均利單位為每 100 萬美元的 USD。起息前零成本，起息後合計 12 bp／年，另扣 10 美元及兩腿買賣價差，持有至到期。修改今日成本不會重估歷史。"],
 ["同序指報價日落在該組合的第幾個跨年交易日，右三欄列出該序號可用年數與均利。淺色只提示觀察日。核對交割時暫停同序比較。"],
 ["歷史領先日為樣本內結果，每組最多六年。實際詢價仍須使用今日監控的淨利、壓測及即時報價。缺報價或休市不可沿用舊訊號。"]
]);
const ffs=idx.filter(o=>o.a.near&&o.a.turn),end=8+ffs.length;
init(exit,"進出場條件  ｜  遠期起息的兩個交割日都要相同","反手兩平是假設即期沒有變動及尾款為零的初篩值。EUR 等反手 Ask 低於門檻，CAD 等反手 Bid 高於門檻。預留上限為使各自淨利歸零的預留年費率。",
 "幣別 合成 起息 到期 進場 邊際條件 反手條件 反手兩平 固定上限bp 滾動上限bp 固定預留上限bp 滾動預留上限bp",end+15+data.exits.length,[11,16,16,16,12,17,17,14,16,16,19,19]);
R(exit,"F8:H"+end).format.horizontalAlignment="center";
ffs.forEach(({i,a},j)=>{
 const t=8+j,eu=a.ccy==="EUR";
 values(exit,t,[[a.ccy,a.trade,serial(a.start),serial(a.end),a.side,eu?"Bid > 兩平":"Ask < 兩平",eu?"Ask < 右值":"Bid > 右值"]]);
 R(exit,"I"+t+":K"+t).formulas=[["AA","Y","Z"].map(l=>link(build,l,i))];
 R(exit,"L"+t+":M"+t).formulas=[["M","N"].map(l=>"=IF('成本設定'!$C$18=1,'成本設定'!$C$11+'損益模型'!"+l+i+"*3600000/'成本設定'!$C$8/'報價輸入'!G"+i+",\"\")")];
});
if(ffs.length){columns(exit,"D E",datefmt,end-1);columns(exit,"I",pts,end-1);columns(exit,"J K L M",fmt,end-1)}
else put(exit,"B8","目前沒有跨年後段。");
band(exit,end+1,"K","部位管理  ｜  模型不會下單");
for(const [j,line] of [
 "進場須另確認同時成交的雙邊報價、融資額度和到期外幣餘額的處理。直接交易持有到期，合成遠期用同左幣本金對作。",
 "提早退出應先核對近遠端。可用同日起訖的反向報價時，計入第三腿、即期差額及其利息，再比較續抱與退出。",
 "退出淨利高於續抱且為正，才考慮獲利了結。預估淨利轉負或資金加點超出上限時重新詢價，避免錯日平倉。",
 "跨年已起息時，按原遠端日期詢剩餘天期報價，另計已實現利息與解約成本。不可用等長的新合約代替原到期日。",
 "下方測試歷史合成報價今日能否反手。未記錄實際成交，歷史續抱為當時固定估計，未納入提前解約報價。"
].entries())put(exit,"B"+(end+2+j),line);
head(exit,end+8,"幣別 原報價日 合成 反手 反手點數 右幣差額 成本美元 退出淨利 原續抱估計 本金美元");
if(data.exits.length){
 values(exit,end+9,data.exits.map(x=>[x.ccy,serial(x.entry),x.trade,x.reverse,x.q,x.gap,x.fees,x.exit_net,x.hold,x.principal]));
 const last=end+8+data.exits.length;
 columns(exit,"C",datefmt,last,end+9);columns(exit,"F",pts,last,end+9);columns(exit,"G H I J K",fmt,last,end+9);
}else put(exit,"B"+(end+9),"沒有起訖日完全匹配的歷史合成單。");
init(trend,"跨年觀察紀錄  ｜  最多 36 個報價日","按本次更新的預留費率重算歷史報價，其餘成本沿用當日設定。試算不改歷史。比較時請核對起訖日。",
 "報價日 幣別 交易 起息 到期 溢價bp 點數 固定兩平 滾動兩平 固定淨利 滾動淨利 固定壓測 滾動壓測",Math.max(9,data.trend.length+7),[16,11,14,16,16]);
if(data.trend.length){
 values(trend,8,[...data.trend].reverse().map(r=>[serial(r.asof),r.ccy,r.trade,serial(r.start),serial(r.end),r.premium,r.points,r.fixed_be,r.rolling_be,r.fixed_net,r.rolling_net,r.fixed_stress,r.rolling_stress]));
 const last=data.trend.length+7;
 columns(trend,"B E F",datefmt,last);columns(trend,"G K L M N",fmt,last);columns(trend,"H I J",pts,last);
}else put(trend,"B8","尚無跨年報價。");
init(rates,"SOFR 期貨與利率投入  ｜  "+data.asof,"月均利率為 100 減 SR1 買賣中價。已知天數含上月延續的假日利率。扣除已定部分後，剩餘天數假設同一利率。",
 "合約 月份 Bid Ask 月均利率 日數 待估天數 已定利率和 待估年利率",36,[23,14,15,15,15,12,15,17,17]);
values(rates,8,data.monthly.map(x=>[x.ticker,x.month,x.bid,x.ask,x.avg,x.days,x.unknown,x.known_sum,x.forecast]));
columns(rates,"D E","0.0000",10);columns(rates,"F I J",pct,10);
head(rates,12,"幣別 期限 即期Bid 即期Ask 近端日 遠端日 本幣OIS 美元OIS 當地利率代碼");
const items=[];
for(const c of ["EUR","CAD"]){
 const spot=data.book[c+" Curncy"];
 for(const [t,z] of [["1W","1Z"],["2W","2Z"],["3W","3Z"],["1M","A"]]){
  const local=(c==="EUR"?"EESWE":"CDSO")+z+" Curncy";
  items.push([c,t,+spot.PX_BID,+spot.PX_ASK,serial(data.dates[c+" Curncy"]),serial(data.dates[c+t+" Curncy"]),+data.book[local].PX_LAST/100,+data.book["USOSFR"+z+" Curncy"].PX_LAST/100,local]);
 }
}
values(rates,13,items);columns(rates,"F G",datefmt,20,13);columns(rates,"H I","0.00000%",20,13);columns(rates,"D E","0.00000",20,13);
R(rates,"J13:J20").format.horizontalAlignment="center";band(rates,22,"J","資金估算說明");
put(rates,"B23","最近的已發布 SOFR 利率日為 "+Object.keys(data.fixes).sort().at(-1)+"。預測依各利率適用的實際天數滾動複利。");
put(rates,"B24","期貨僅供推估，未假設承做期貨。月均分配無法辨識跨年單日跳升，請另看滾動壓測。");
put(rates,"B25","OIS 依同名義期間估計，假日及結算慣例可能與換匯不同。實際存借條件由成本欄調整。");

init(guide,"模型口徑與每日更新","這是可重新產生的研究快照。沒有任何委託送往交易系統。",
 "主題 內容     ",26,[22,23,20,20,20,20,20]);
values(guide,8,[
 ["更新時點","台北時間平日 22:15。以紐約當日 Bloomberg 快照為優先。資料未齊時採最近完整共同交易日的 BDH，僅供參考。"],
 ["時效","當日標記驗證更新日與交易日，無法保證同步可成交秒價。失敗時沿用的舊檔不得當成當日報價。"],
 ["美元方向","EUR/USD 近買遠賣歐元，USD/CAD 近賣遠買美元。兩者近端都交付美元。Bid、Ask 均相對左幣。"],
 ["合成點數","合成 Bid = 長 Bid 減短 Ask，Ask = 長 Ask 減短 Bid。短端遠期價決定起始匯率。每點為 0.0001。"],
 ["資金因子","以長端本息因子除短端本息因子再減 1。USD、EUR 採實際天數／360，CAD 採實際天數／365。"],
 ["美元溢價","把換匯點數與外幣收益按進場即期折為美元，扣除美元 OIS，再按實際持有日數換成年化 bp。"],
 ["淨利","扣美元利息、持有期加點、起息前預留與票費。正數表示相對該情境資金成本有盈餘。尾款歸還仍有匯率風險。"],
 ["兩平點數","EUR 用成交點數減淨利除每點美元，CAD 用成交點數加淨利除每點美元。預留費只計到後段起息。"],
 ["監控邊界","每日從同一組 1W、2W、3W、1M 生成直接交易及所有後段。沒有跨年期間時保留基準價，暫無跨年進場。"],
 ["檔案","costs.json 保存每日設定，history 保存原始快照。每次產生新版工作簿。試算頁只更動當次檔案。"],
 ["資料來源","Bloomberg PX_BID、PX_ASK、PX_LAST、SETTLE_DT、SOFRRATE Index。當日取 LAST_UPDATE_DT 檢查更新日。"],
 ["SR1 定義","https://www.cmegroup.com/markets/interest-rates/stirs/one-month-sofr/specs"],
 ["SOFR 來源","https://www.newyorkfed.org/markets/reference-rates/sofr"]
]);
wb.recalculate();
const get=(s,a)=>R(s,a).values[0][0];
const close=(a,b,msg)=>assert(typeof a==="number"&&Math.abs(a-b)<1e-6,msg+" "+a+" / "+b);
for(const [j,{a,i}] of idx.entries()){
  for(const [l,k] of Object.entries({D:"bid",E:"ask",M:"fixed_net",N:"rolling_net",O:"fixed_be",P:"rolling_be",R:"premium",W:"fixed_stress",X:"rolling_stress",Y:"fixed_limit",Z:"rolling_limit"}))
    close(get(build,l+i),a[k],a.ccy+a.trade+l);
  close(get(main,"J"+(j+8)),a.fixed_net,"summary");
  assert.equal(get(main,"L"+(j+8)),a.signal);
}
const first=idx[0].a;
// Switching between waived and charged reserve must affect both funding scenarios.
const example=idx.findIndex(o=>o.a.wait>0);
const ref=idx[example].a;
for (const bp of [0,12]){
 put(cost,"C11",bp);wb.recalculate();
 const stress=b=>b===0?0:Math.max(b,data.cost.stress_bp);
 const delta=(stress(data.cost.reserve_bp)-stress(bp))*ref.wait*data.cost.usd/3600000;
 close(get(main,"M"+(example+8)),ref.fixed_stress+delta,"reserve stress");
 close(get(main,"N"+(example+8)),ref.rolling_stress+delta,"roll reserve stress");
}
put(cost,"C11",data.cost.reserve_bp);wb.recalculate();
for(const [i,key] of [[10,"rolling_net"],[11,"fixed_net"],[12,"fixed_net"]]){
 const ffIndex=idx.findIndex(o=>o.a.near),ff=idx[ffIndex].a;
 const base=data.cost[cfg[i-8][1]];
 put(cost,"C"+i,base+1);wb.recalculate();
 close(get(main,(i===10?"K":"J")+(8+ffIndex)),ff[key]-(i===12?2:data.cost.usd*(i===10?ff.days:ff.wait)/3600000),"driver");
 put(cost,"C"+i,base);wb.recalculate();
}
// Exercise input dependence, including zero and missing drivers, then restore.
for(const bp of [0,data.cost.fixed_bp+9]){
 put(cost,"C9",bp);wb.recalculate();
 close(get(main,"J8"),first.fixed_net+(data.cost.fixed_bp-bp)*first.days*data.cost.usd/3600000,"cost change");
 close(get(main,"K8"),first.rolling_net,"rolling");
}
R(cost,"C9").clear({applyTo:"contents"});wb.recalculate();assert.equal(get(main,"L8"),"檢查成本");
put(cost,"C9",data.cost.fixed_bp);wb.recalculate();close(get(main,"J8"),first.fixed_net,"restore");
const opts={print:["--middle",...print],style:["--middle",...print,...check],formula:["--business-rule","成本設定!C18","空白資金成本若按零計算會產生錯誤獲利訊號，因此須先確認九項輸入有值。","--direct-link","今日監控!F8:Q27"],order:[]};
await fs.writeFile(path.join(out,"opts.json"),JSON.stringify(opts));
for(const [s,i,range] of [[main,0,"A1:Q34"],[exit,1,"A1:K"+(end+10)],[cost,2,"A1:F19"],[build,3,"A1:K12"],[rates,4,"A1:J25"],[timing,5,"A1:Q25"]]){
  const im=await wb.render({sheetName:s.name,range,scale:0.89,format:"png"});
  await fs.writeFile(path.join(out,"view"+i+".png"),new Uint8Array(await im.arrayBuffer()));
}
await(await SpreadsheetFile.exportXlsx(wb)).save(path.join(out,"monitor.xlsx"));
