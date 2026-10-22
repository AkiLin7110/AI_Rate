import {
  Activity,
  AlertTriangle,
  ArrowRight,
  BarChart3,
  CheckCircle2,
  CircleGauge,
  Compass,
  Landmark,
  Route,
  Scale,
  ShieldCheck,
  Target,
  TrendingDown,
  TrendingUp,
} from 'lucide-react';

import {
  classifyCurrentRegime,
  taipeiSnapshotDate,
  type MacroGuideSeries,
  type RegimeEvidence,
} from '@/features/macro/regime-classifier';
import { Badge } from '@/shared/ui/badge-control';
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/shared/ui/card-control';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/shared/ui/table-control';

type MacroGuideCode = 'US' | 'UK' | 'EA' | 'DE' | 'FR' | 'IT' | 'ES';

export type { MacroGuideSeries } from '@/features/macro/regime-classifier';

const countryGuide: Record<
  MacroGuideCode,
  {
    label: string;
    bank: string;
    inflation: string;
    labor: string;
    demand: string;
    market: string;
    anchor: string;
  }
> = {
  US: {
    label: '美國',
    bank: 'Fed',
    inflation: 'PPI → CPI / Supercore → Core PCE',
    labor: 'NFP + 失業率 → JOLTS → AHE / ECI',
    demand: 'ISM / PMI 新訂單 → 零售 → GDP / Atlanta Fed nowcast',
    market: 'SOFR / 2Y UST → 2s10s → 5Y5Y / breakeven',
    anchor: '以 Core PCE 趨勢與 ECI 交叉確認 Fed 能否持續降息。',
  },
  UK: {
    label: '英國',
    bank: 'BoE',
    inflation: 'CPI → Core CPI → Services CPI',
    labor: 'HMRC RTI / LFS → AWE 私部門常態工資 → DMP 調薪預期',
    demand: 'PMI → CBI 訂單與零售 → 月度 GDP',
    market: 'SONIA → 2Y Gilt → 2s10s → RPI breakeven',
    anchor: '服務通膨與私部門工資是 BoE 判斷國內價格黏性的主軸。',
  },
  EA: {
    label: '歐元區',
    bank: 'ECB',
    inflation: 'Headline HICP → Core / Services HICP → 國別廣度',
    labor: '失業率 → ECB Negotiated Wages → Labour Cost Index',
    demand: 'Flash PMI → 工業生產 / 零售 → GDP',
    market: '€STR → Schatz / 2Y OIS → Bund 曲線 → 5Y5Y inflation swap',
    anchor: '服務 HICP、協商薪資與 PMI 共同決定 ECB 對通膨回落的信心。',
  },
  DE: {
    label: '德國',
    bank: 'ECB',
    inflation: '德國 HICP / CPI → 服務價格 → 歐元區 HICP',
    labor: '失業率 → 協商薪資 → 單位勞動成本',
    demand: 'ifo 預期 → PMI 新訂單 → 工業生產 / GDP',
    market: '€STR → Schatz → Bund 曲線 → 歐元區 5Y5Y',
    anchor: '德國工業循環是歐元區成長的領先變數，但利率決策仍看全區資料。',
  },
  FR: {
    label: '法國',
    bank: 'ECB',
    inflation: '法國 HICP / CPI → 服務價格 → 歐元區 HICP',
    labor: '就業 → 薪資 → 單位勞動成本',
    demand: 'INSEE / PMI → 家計消費 → GDP',
    market: '€STR → OAT / Bund spread → 歐元區曲線',
    anchor: '將本國服務通膨與內需放回歐元區加權結果，避免單一國家過度外推。',
  },
  IT: {
    label: '義大利',
    bank: 'ECB',
    inflation: '義大利 HICP / CPI → 服務價格 → 歐元區 HICP',
    labor: '失業率 → 合約薪資 → 單位勞動成本',
    demand: 'PMI → 工業生產 / 零售 → GDP',
    market: '€STR → BTP / Bund spread → 歐元區曲線',
    anchor: '實體資料與 BTP 利差需分開判讀：後者還包含財政與風險溢價。',
  },
  ES: {
    label: '西班牙',
    bank: 'ECB',
    inflation: '西班牙 HICP / CPI → 服務價格 → 歐元區 HICP',
    labor: '失業率 → 薪資 → 單位勞動成本',
    demand: 'PMI → 旅遊 / 零售 → GDP',
    market: '€STR → Bonos / Bund spread → 歐元區曲線',
    anchor:
      '服務業與旅遊循環可領先總體成長，但 ECB 判斷仍以全區薪資通膨為核心。',
  },
};

const workflow = [
  {
    step: '01',
    title: '先定義 Regime',
    detail: '同時看「通膨方向」與「成長方向」，不先猜降息次數。',
    accent: 'border-violet-200 bg-violet-50 text-violet-900',
  },
  {
    step: '02',
    title: '拆通膨性質',
    detail: '分清能源衝擊、商品循環與薪資驅動的服務黏性。',
    accent: 'border-rose-200 bg-rose-50 text-rose-900',
  },
  {
    step: '03',
    title: '用勞市確認',
    detail: '就業看需求量，薪資看成本壓力；兩者不能互相取代。',
    accent: 'border-amber-200 bg-amber-50 text-amber-900',
  },
  {
    step: '04',
    title: '放入央行函數',
    detail: '評估央行更在意當前通膨，還是未來成長與就業風險。',
    accent: 'border-cyan-200 bg-cyan-50 text-cyan-900',
  },
  {
    step: '05',
    title: '用市場做確認',
    detail: '比較前端利率、曲線、通膨預期；價格是驗證，不是經濟事實。',
    accent: 'border-emerald-200 bg-emerald-50 text-emerald-900',
  },
];

const scenarios = [
  {
    regime: '再通膨 / No landing',
    signals: '核心通膨↑、薪資↑、成長穩定、調查↑',
    policy: '降息遞延，終點利率上修',
    curve: '前端利率先上；常見 bear flattening',
    tone: 'text-rose-700',
    icon: TrendingUp,
  },
  {
    regime: '良性去通膨',
    signals: '核心通膨↓、薪資↓、成長仍正、就業緩降',
    policy: '有秩序降息，不需緊急寬鬆',
    curve: '前端溫和下行；曲線逐步陡峭化',
    tone: 'text-emerald-700',
    icon: CheckCircle2,
  },
  {
    regime: '硬著陸 / 需求衝擊',
    signals: '成長↓、調查↓、失業↑、薪資↓',
    policy: '寬鬆加速，就業風險壓過通膨',
    curve: '前端利率快速下；常見 bull steepening',
    tone: 'text-cyan-700',
    icon: TrendingDown,
  },
  {
    regime: '供給型滯脹',
    signals: 'Headline 通膨↑、成長↓，核心/薪資訊號分歧',
    policy: '反應函數矛盾；先看通膨預期是否去錨',
    curve: '曲線與 breakeven 波動放大，不應只做單邊判斷',
    tone: 'text-amber-700',
    icon: Scale,
  },
];

const confirmationRules = [
  [
    '方向',
    '最新值相對前期是加速還是降溫？',
    '年增率可能受基期干擾，一定並看月/季增。',
  ],
  [
    '廣度',
    '變化是單一分項，還是多數分項同向？',
    '單一能源或汽車分項的跳動，不等於內生壓力。',
  ],
  [
    '持續性',
    '訊號是一次驚喜，還是連續 3 期形成趨勢？',
    '央行通常不會因單次公布改變中期路徑。',
  ],
  [
    '驚喜差',
    '公布值與共識差多少？前值是否被修正？',
    '市場交易「相對預期」，不只交易絕對水準。',
  ],
] as const;

export function MacroIntegrationGuide({
  currentCode,
  currentSeries = [],
  asOf,
}: {
  currentCode: string;
  currentSeries?: MacroGuideSeries[];
  asOf?: string;
}) {
  const code = (
    currentCode in countryGuide ? currentCode : 'EA'
  ) as MacroGuideCode;
  const guide = countryGuide[code];
  const currentRegime = classifyCurrentRegime(code, currentSeries, asOf);
  const snapshotDate = taipeiSnapshotDate(asOf);
  const evidenceTone: Record<RegimeEvidence['signal'], string> = {
    hot: 'border-rose-200 bg-rose-50 text-rose-950',
    cool: 'border-cyan-200 bg-cyan-50 text-cyan-950',
    neutral: 'border-slate-200 bg-slate-50 text-slate-950',
    warning: 'border-amber-200 bg-amber-50 text-amber-950',
  };

  return (
    <div className="space-y-5" data-testid={`macro-integration-guide-${code}`}>
      <Card className="overflow-hidden border-0 bg-slate-950 text-white shadow-sm ring-1 ring-slate-800">
        <CardContent className="relative p-6 sm:p-8">
          <div className="absolute -right-16 -top-20 size-64 rounded-full bg-cyan-500/15 blur-3xl" />
          <div className="absolute -bottom-24 left-1/3 size-56 rounded-full bg-violet-500/10 blur-3xl" />
          <div className="relative max-w-4xl">
            <div className="mb-4 flex flex-wrap items-center gap-2">
              <Badge className="border border-cyan-400/30 bg-cyan-400/10 text-cyan-200 shadow-none">
                {guide.label} · {guide.bank} Reaction Function
              </Badge>
              <Badge className="border border-white/15 bg-white/5 text-slate-300 shadow-none">
                交易台閱讀流程
              </Badge>
            </div>
            <h2 className="text-2xl font-bold tracking-tight sm:text-3xl">
              如何把 Macro 指標結合起來看
            </h2>
            <p className="mt-3 max-w-3xl text-sm leading-7 text-slate-300">
              不用單一數字下結論。先判斷通膨與成長處於哪種
              regime，再用就業、薪資與前瞻調查確認趨勢是否有廣度與持續性，最後才轉譯成央行路徑與利率曲線。
            </p>
            <div className="mt-5 rounded-xl border border-white/10 bg-white/5 p-4 text-sm leading-6 text-slate-200">
              <span className="font-semibold text-white">
                {guide.label}當前的核心錨：
              </span>
              {guide.anchor}
            </div>
          </div>
        </CardContent>
      </Card>

      {currentRegime ? (
        <Card
          className={`overflow-hidden border shadow-sm ${currentRegime.tone}`}
          data-testid={`current-regime-${code}`}
        >
          <CardHeader className="border-b border-black/5 pb-4">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <Badge className="border border-current/15 bg-white/65 text-current shadow-none">
                    目前經濟 Regime
                  </Badge>
                  <Badge className="border border-current/15 bg-white/65 text-current shadow-none">
                    信心程度：{currentRegime.confidence}
                  </Badge>
                  {snapshotDate && (
                    <span className="font-mono text-[10px] opacity-60">
                      資料快照 {snapshotDate} · 台北時間
                    </span>
                  )}
                </div>
                <CardTitle className="mt-3 flex items-center gap-2 text-xl sm:text-2xl">
                  <Compass className="size-6 shrink-0" />
                  {currentRegime.name}
                </CardTitle>
                <CardDescription className="mt-2 max-w-4xl text-current opacity-75">
                  {currentRegime.summary}
                </CardDescription>
              </div>
              <div className="rounded-xl border border-current/10 bg-white/65 px-4 py-3 text-right shadow-xs">
                <p className="text-[10px] font-semibold uppercase tracking-wider opacity-55">
                  Desk classification
                </p>
                <p className="mt-1 text-lg font-bold">
                  {currentRegime.shortName}
                </p>
              </div>
            </div>
          </CardHeader>
          <CardContent className="space-y-4 pt-5">
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
              {currentRegime.evidence.map((item) => (
                <div
                  key={item.label}
                  className={`rounded-xl border p-3.5 ${evidenceTone[item.signal]}`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold opacity-65">
                      {item.label}
                    </span>
                    <CircleGauge className="size-4 opacity-50" />
                  </div>
                  <p className="mt-2 font-mono text-xl font-bold">
                    {item.value}
                  </p>
                  <p className="mt-1 text-xs font-semibold">{item.indicator}</p>
                  <p className="mt-1 break-words text-[10px] leading-5 opacity-65">
                    {item.period}
                  </p>
                  <p className="mt-1 text-[11px] leading-5 opacity-70">
                    {item.reading}
                  </p>
                  {item.sourceUrl && (
                    <a
                      href={item.sourceUrl}
                      target="_blank"
                      rel="noreferrer"
                      className="mt-2 inline-block text-xs font-semibold underline underline-offset-2"
                    >
                      檢查來源 ↗
                    </a>
                  )}
                </div>
              ))}
            </div>
            <div className="grid gap-3 lg:grid-cols-2">
              <div className="rounded-xl border border-current/10 bg-white/65 p-4">
                <p className="flex items-center gap-2 text-xs font-bold">
                  <ShieldCheck className="size-4" />
                  政策與曲線翻譯
                </p>
                <p className="mt-2 text-xs leading-6 opacity-80">
                  {currentRegime.policyRead}
                </p>
              </div>
              <div className="rounded-xl border border-current/10 bg-white/65 p-4">
                <p className="flex items-center gap-2 text-xs font-bold">
                  <AlertTriangle className="size-4" />
                  何時不再符合
                </p>
                <p className="mt-2 text-xs leading-6 opacity-80">
                  {currentRegime.invalidation}
                </p>
              </div>
            </div>
            {currentRegime.limitations.length > 0 && (
              <div className="rounded-xl border border-current/10 bg-white/65 p-4">
                <p className="text-xs font-bold">未確認的訊號與資料限制</p>
                <ul className="mt-2 list-disc space-y-1 pl-4 text-xs leading-5 opacity-80">
                  {currentRegime.limitations.map((item) => (
                    <li key={item}>{item}</li>
                  ))}
                </ul>
              </div>
            )}
            <p className="text-[10px] leading-5 opacity-60">
              判定採工作台已核實資料，快照日期不等於統計期間。這是條件式交易台判讀。
            </p>
            <details className="rounded-lg border border-current/10 bg-white/50 p-3 text-xs leading-6">
              <summary className="cursor-pointer font-semibold">
                分類規則與口徑
              </summary>
              <p className="mt-2">
                US 優先 Core PCE，UK 優先 Core CPI，EA 優先 Core
                HICP；整體指數另作交叉確認。PPI、RPI、CPIH不合成通膨分數。YTD僅作背景，不與完整年度比較短期動能。
              </p>
              <p>
                近3個連續月／季首末變化超過 ±0.15pp 判為上／下行；失業率使用
                ±0.10pp。少於3期會標出實際期數，缺期不跨越。GDP優先實質季增；SAAR換算為單季增幅。季度
                ≤0 為偏弱、≥0.5% 為有韌性，月度 ≥0.3% 為有韌性；YTD
                &lt;0.5%／≥1.5%僅作弱／強背景。
              </p>
              <p>
                通膨
                &gt;2.5%作偏高警示，這些是交易台篩選門檻，並非央行政策觸發值。調查淨差額以0、PMI／ISM以50為分界，ifo僅看自身變化。月資料超過4個月、季資料超過6個月會降低信心；缺少通膨／GDP或主要證據過舊時停止分類。
              </p>
              <p>
                信心程度是證據完整度的序位：主要資料與連續歷史齊備、無上述限制才列高；存在缺口或衝突列中等；主資料不足、年度背景或訊號分歧列低。它不是統計機率。
              </p>
              <p className="mt-2">
                口徑參考：
                <a
                  className="underline"
                  href="https://www.federalreserve.gov/faqs/economy_14419.htm"
                  target="_blank"
                  rel="noreferrer"
                >
                  Fed 通膨衡量
                </a>{' '}
                ·{' '}
                <a
                  className="underline"
                  href="https://www.ecb.europa.eu/stats/macroeconomic_and_sectoral/hicp/html/index.en.html"
                  target="_blank"
                  rel="noreferrer"
                >
                  ECB HICP
                </a>{' '}
                ·{' '}
                <a
                  className="underline"
                  href="https://www.ons.gov.uk/economy/inflationandpriceindices"
                  target="_blank"
                  rel="noreferrer"
                >
                  ONS 價格指數
                </a>
              </p>
            </details>
          </CardContent>
        </Card>
      ) : (
        <Card className="border-dashed border-slate-300 bg-slate-50">
          <CardContent className="flex items-start gap-3 p-5 text-sm text-slate-600">
            <AlertTriangle className="mt-0.5 size-5 shrink-0 text-amber-600" />
            <div>
              <p className="font-semibold text-slate-800">
                目前 Regime 尚無法判定
              </p>
              <p className="mt-1 text-xs">
                本國尚缺足夠的已核實 Macro 序列，不以空白或舊值猜測。
              </p>
            </div>
          </CardContent>
        </Card>
      )}

      <Card className="border-0 ring-1 ring-slate-200/80">
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Route className="size-5 text-cyan-700" />
            五步綜合判讀流程
          </CardTitle>
          <CardDescription>
            每次數據公布都按同一順序檢查，避免被單月噪音帶著跑。
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="grid gap-3 lg:grid-cols-5">
            {workflow.map((item, index) => (
              <div key={item.step} className="relative flex lg:block">
                <div
                  className={`h-full flex-1 rounded-xl border p-4 ${item.accent}`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-[11px] font-bold opacity-60">
                      STEP {item.step}
                    </span>
                    <CircleGauge className="size-4 opacity-65" />
                  </div>
                  <p className="mt-3 text-sm font-bold">{item.title}</p>
                  <p className="mt-2 text-xs leading-5 opacity-80">
                    {item.detail}
                  </p>
                </div>
                {index < workflow.length - 1 && (
                  <ArrowRight className="mx-1 hidden size-4 self-center text-slate-300 lg:block" />
                )}
              </div>
            ))}
          </div>
        </CardContent>
      </Card>

      <section className="grid gap-5 xl:grid-cols-[1.2fr_1fr]">
        <Card className="border-0 ring-1 ring-slate-200/80">
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Activity className="size-5 text-violet-700" />
              {guide.label}指標的傳導鏈
            </CardTitle>
            <CardDescription>
              從實體經濟證據一路連到政策定價，中間任一環斷裂都要降低信心。
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            {[
              [
                '1',
                '價格壓力',
                guide.inflation,
                'bg-rose-50 text-rose-900 border-rose-200',
              ],
              [
                '2',
                '勞動持續性',
                guide.labor,
                'bg-amber-50 text-amber-900 border-amber-200',
              ],
              [
                '3',
                '需求與領先指標',
                guide.demand,
                'bg-violet-50 text-violet-900 border-violet-200',
              ],
              [
                '4',
                '市場驗證',
                guide.market,
                'bg-cyan-50 text-cyan-900 border-cyan-200',
              ],
            ].map(([number, title, detail, tone]) => (
              <div
                key={number}
                className={`grid gap-2 rounded-xl border p-4 sm:grid-cols-[32px_150px_1fr] sm:items-center ${tone}`}
              >
                <span className="flex size-8 items-center justify-center rounded-full bg-white/80 font-mono text-xs font-bold shadow-xs">
                  {number}
                </span>
                <span className="text-sm font-bold">{title}</span>
                <span className="text-xs leading-5 opacity-80">{detail}</span>
              </div>
            ))}
          </CardContent>
        </Card>

        <Card className="border-0 ring-1 ring-slate-200/80">
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Target className="size-5 text-emerald-700" />
              「四檢查」確認訊號
            </CardTitle>
            <CardDescription>
              一個數字至少過這四關，才能提高政策判斷的權重。
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            {confirmationRules.map(([title, question, caution], index) => (
              <div
                key={title}
                className="rounded-xl border border-slate-200 bg-slate-50 p-3.5"
              >
                <div className="flex items-center gap-2">
                  <span className="flex size-6 items-center justify-center rounded-md bg-slate-900 font-mono text-[10px] font-bold text-white">
                    {index + 1}
                  </span>
                  <p className="text-sm font-bold text-slate-900">{title}</p>
                </div>
                <p className="mt-2 text-xs leading-5 text-slate-700">
                  {question}
                </p>
                <p className="mt-1 text-[11px] leading-5 text-slate-500">
                  注意：{caution}
                </p>
              </div>
            ))}
          </CardContent>
        </Card>
      </section>

      <Card className="border-0 ring-1 ring-slate-200/80">
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <BarChart3 className="size-5 text-indigo-700" />
            組合情境→央行→曲線
          </CardTitle>
          <CardDescription>
            這是方向性框架；實際部位還要扣除市場已定價的降息幅度與風險溢價。
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="overflow-hidden rounded-xl border border-slate-200">
            <Table>
              <TableHeader className="bg-slate-50">
                <TableRow>
                  <TableHead className="w-[180px]">經濟 Regime</TableHead>
                  <TableHead>指標組合</TableHead>
                  <TableHead>政策翻譯</TableHead>
                  <TableHead>常見利率反應</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {scenarios.map((item) => {
                  const Icon = item.icon;
                  return (
                    <TableRow key={item.regime}>
                      <TableCell>
                        <div className="flex items-center gap-2 font-semibold text-slate-900">
                          <Icon className={`size-4 ${item.tone}`} />
                          {item.regime}
                        </div>
                      </TableCell>
                      <TableCell className="text-xs leading-5 text-slate-700">
                        {item.signals}
                      </TableCell>
                      <TableCell className="text-xs leading-5 text-slate-700">
                        {item.policy}
                      </TableCell>
                      <TableCell className="text-xs leading-5 text-slate-700">
                        {item.curve}
                      </TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          </div>
        </CardContent>
      </Card>

      <section className="grid gap-5 lg:grid-cols-3">
        {[
          {
            icon: Activity,
            title: '公布前：建立基準線',
            items: [
              '先記錄共識、前值與前值修正風險',
              '確認市場已定價的政策路徑',
              '預先寫下哪個分項才是本次的真正 trigger',
            ],
            tone: 'text-violet-700 bg-violet-50',
          },
          {
            icon: CircleGauge,
            title: '公布當下：先拆驚喜',
            items: [
              '區分 headline 與 core，再找主要貢獻分項',
              '比較 1M、3M 年化與 YoY，不只看一個口徑',
              '看前端、曲線與通膨預期是否同向',
            ],
            tone: 'text-cyan-700 bg-cyan-50',
          },
          {
            icon: Landmark,
            title: '公布後：更新反應函數',
            items: [
              '問這筆資料改變的是第一次行動時點，還是後續速度',
              '用下一個勞市/通膨指標設定驗證點',
              '當數據與價格背離，優先查已定價與部位擁擠',
            ],
            tone: 'text-emerald-700 bg-emerald-50',
          },
        ].map((section) => {
          const Icon = section.icon;
          return (
            <Card
              key={section.title}
              className="border-0 ring-1 ring-slate-200/80"
            >
              <CardHeader className="pb-3">
                <CardTitle className="flex items-center gap-2 text-base">
                  <span className={`rounded-lg p-2 ${section.tone}`}>
                    <Icon className="size-4" />
                  </span>
                  {section.title}
                </CardTitle>
              </CardHeader>
              <CardContent>
                <ol className="space-y-3">
                  {section.items.map((item, index) => (
                    <li
                      key={item}
                      className="flex gap-2.5 text-xs leading-5 text-slate-700"
                    >
                      <span className="font-mono font-bold text-slate-400">
                        0{index + 1}
                      </span>
                      <span>{item}</span>
                    </li>
                  ))}
                </ol>
              </CardContent>
            </Card>
          );
        })}
      </section>

      <div className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-xs leading-6 text-amber-950">
        <span className="font-bold">判讀原則：</span>
        單一指標只調整信念，不直接決定部位。至少等到「方向、廣度、持續性」中有兩項確認，再把判斷映射到政策時點、終點利率或曲線。本頁是交易台分析框架，不是央行官方模型或投資建議。
      </div>
    </div>
  );
}
