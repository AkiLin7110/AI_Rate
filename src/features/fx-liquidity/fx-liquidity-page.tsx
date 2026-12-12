import { useEffect, useMemo, useState, type ReactNode } from 'react';
import { apiRequest } from '@/shared/api-client';
import { button, input, Panel } from '@/shared/workspace-helpers';
import { AudIssuanceFlow } from './aud-issuance-flow';
import { AudKangarooCalendar } from './aud-kangaroo-calendar';
import { FxRateCurves } from './fx-rate-curves';
import { StrategyBacktestDashboard } from './strategy-backtest';
import {
  PairResearchUpdate,
  XccyFramework,
  XccySeasonality,
} from './fx-xccy-panels';
import {
  checklistStatus,
  MetricRows,
  MonitorDataStatus,
  OfficialOperationsPanel,
  pairKey,
  scenarioLinks,
  useMonitorData,
} from './monitor-data';
import type { ProductData, ProductRow } from '../products/product-types';
import {
  forwardOutright,
  localFundingBasis,
  PIP,
  swapPoints,
  tenorDays,
  turnPremiumPips,
} from './fx-liquidity-math';
import {
  basisDefinition,
  basisFormulaBack,
  basisFormulaFront,
  briefConclusion,
  monitorItems,
  morningBrief,
  pricingFormula,
  pricingSensitivity,
  researchFlow,
  researchPairFor,
  researchPairs,
  researchSource,
  rfqFields,
  rfqNote,
  scenarios,
  sgdReading,
  tradingPrinciple,
  turnExamples,
  turnNote,
  type ResearchPair,
} from './fx-liquidity-research';

const tabs = [
  ['overview', '五幣對總覽'],
  ['xccy', 'XCCY 資金框架'],
  ['seasonality', '2027 季節性'],
  ['monetary-backtest', '策略回測 Dashboard'],
  ['cip', 'CIP 定價試算'],
  ['basis', 'Local Funding Basis'],
  ['turn', 'Turn Premium'],
  ['monitor', '每日監控 · 情境診斷'],
  ['brief', '晨會摘要模板'],
  ['aud-flow', 'AUD 發債 Flow 回測'],
  ['kangaroo-cal', 'Kangaroo 事件 Calendar'],
] as const;
type TabKey = (typeof tabs)[number][0];

const spotSeries: Record<string, string> = {
  'EUR/USD': 'PRODUCT_EURUSD',
  'GBP/USD': 'PRODUCT_GBPUSD',
};

const fixed = (value: number, digits = 2) =>
  Number.isFinite(value) ? value.toFixed(digits) : '—';
const signed = (value: number, digits = 2) =>
  Number.isFinite(value)
    ? `${value > 0 ? '+' : ''}${value.toFixed(digits)}`
    : '—';
const tone = (value: number) =>
  value > 0 ? 'text-rose-700' : value < 0 ? 'text-emerald-700' : '';
const cite = (page: string) => (
  <span className="ml-1 text-xs font-normal text-slate-400">［{page}］</span>
);

/** Bloomberg forward points → pips (1 pip = 0.0001), honouring FWD_SCALE. */
export function quotedPips(row: ProductRow) {
  if (!row.latest) return null;
  const scale = row.forward_scale ?? 4;
  // Round away binary noise (44.77 → 44.7699999…) before it reaches inputs.
  return Math.round((row.latest.value / 10 ** scale / PIP) * 1e6) / 1e6;
}

function NumberField({
  label,
  value,
  onChange,
  step = '0.01',
}: {
  label: string;
  value: number;
  onChange: (value: number) => void;
  step?: string;
}) {
  return (
    <label className="flex min-w-0 flex-col gap-1 text-xs text-slate-500">
      {label}
      <input
        type="number"
        step={step}
        className={input}
        value={Number.isFinite(value) ? value : ''}
        onChange={(e) => onChange(e.target.valueAsNumber)}
      />
    </label>
  );
}

function PairSelect({
  value,
  onChange,
  label = 'Pair',
}: {
  value: string;
  onChange: (pair: string) => void;
  label?: string;
}) {
  return (
    <label className="flex min-w-0 flex-col gap-1 text-xs text-slate-500">
      {label}
      <select
        aria-label={label}
        className={input}
        value={value}
        onChange={(e) => onChange(e.target.value)}
      >
        {researchPairs.map((item) => (
          <option key={item.pair}>{item.pair}</option>
        ))}
      </select>
    </label>
  );
}

function Kpi({
  label,
  value,
  note,
  className = '',
}: {
  label: string;
  value: string;
  note?: string;
  className?: string;
}) {
  return (
    <div className="rounded-xl border bg-white p-3">
      <p className="text-xs text-slate-500">{label}</p>
      <p className={`font-mono text-2xl font-semibold ${className}`}>{value}</p>
      {note && <p className="text-xs text-slate-500">{note}</p>}
    </div>
  );
}

const Callout = ({
  children,
  warn = false,
}: {
  children: ReactNode;
  warn?: boolean;
}) => (
  <p
    className={`my-3 rounded-r-lg border-l-4 p-3 text-sm leading-relaxed ${warn ? 'border-amber-500 bg-amber-50' : 'border-cyan-500 bg-cyan-50'}`}
  >
    {children}
  </p>
);

const DirectionBadge = ({ pair }: { pair: ResearchPair }) => (
  <span
    className={`rounded-full border px-2 py-0.5 text-xs ${pair.localFront ? 'bg-slate-50 text-slate-500' : 'border-amber-300 bg-amber-50 text-amber-700'}`}
  >
    {pair.localFront ? '本幣在前' : '本幣在後 · 反向解讀 points'}
  </span>
);

function Overview({
  pair,
  setPair,
  openTab,
}: {
  pair: ResearchPair;
  setPair: (pair: string) => void;
  openTab: (tab: TabKey) => void;
}) {
  return (
    <>
      <Panel title="五個 Pair 的核心差異">
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
          {researchPairs.map((item) => (
            <button
              key={item.pair}
              type="button"
              aria-pressed={item.pair === pair.pair}
              onClick={() => setPair(item.pair)}
              className={`rounded-xl border p-3 text-left text-sm transition ${item.pair === pair.pair ? 'border-cyan-500 ring-2 ring-cyan-100' : 'hover:border-cyan-400'}`}
            >
              <p className="text-base font-semibold">{item.pair}</p>
              <DirectionBadge pair={item} />
              <p className="mt-2 text-xs text-slate-500">本幣 O/N</p>
              <p>{item.overnight}</p>
              <p className="mt-1 text-xs text-slate-500">交易台第一優先</p>
              <p>{item.priority}</p>
            </button>
          ))}
        </div>
      </Panel>
      <Panel title={pair.pair}>
        <p className="-mt-2 mb-3 text-xs text-slate-400">
          原報告 {pair.page}、p.2、p.10–11
        </p>
        <div className="grid gap-4 text-sm md:grid-cols-3">
          <dl className="space-y-2">
            <dt className="text-xs text-slate-500">資金基準與結構</dt>
            <dd>{pair.base}</dd>
            <dt className="text-xs text-slate-500">現金／信用指標</dt>
            <dd>{pair.cash}</dd>
            <dt className="text-xs text-slate-500">主要結構性 Flow</dt>
            <dd>{pair.flow}</dd>
          </dl>
          <dl className="space-y-2">
            <dt className="text-xs text-slate-500">P1 本幣側</dt>
            <dd>{pair.p1}</dd>
            <dt className="text-xs text-slate-500">P2 交叉驗證</dt>
            <dd>{pair.p2}</dd>
            <dt className="text-xs text-slate-500">優先排查的錯誤</dt>
            <dd className="text-rose-700">{pair.pitfall}</dd>
          </dl>
          <div>
            <p className="text-xs text-slate-500">
              流動性因素（{pair.factors.length}）
            </p>
            <div className="my-1 flex flex-wrap gap-1">
              {pair.factors.map((factor) => (
                <span
                  key={factor}
                  className="rounded-full border bg-slate-50 px-2 py-0.5 text-xs text-slate-600"
                >
                  {factor}
                </span>
              ))}
            </div>
            <p className="mt-2 text-xs text-slate-500">策略研究焦點</p>
            <p>{pair.study}</p>
          </div>
        </div>
        <Callout>
          <b className="mr-1">{pair.local} Desk 快速判讀</b>
          {pair.desk}
        </Callout>
        <PairResearchUpdate pair={pair.pair} />
        <div className="mt-3 flex flex-wrap gap-2">
          <button
            type="button"
            className={button}
            onClick={() => openTab('xccy')}
          >
            查看 XCCY 資金框架
          </button>
          <button
            type="button"
            className={button}
            onClick={() => openTab('seasonality')}
          >
            查看 {pair.local} 2027 季節性
          </button>
        </div>
      </Panel>
      <Panel title="統一研究流程">
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {researchFlow.map(([step, text, tab]) => (
            <div key={step} className="rounded-xl border p-3 text-sm">
              <p className="text-xs text-slate-500">{step}</p>
              <p className="my-2">{text}</p>
              <button
                type="button"
                className="text-xs text-cyan-700 hover:underline"
                onClick={() => openTab(tab)}
              >
                →{' '}
                {tab === 'cip'
                  ? 'CIP 定價試算'
                  : tab === 'basis'
                    ? 'Local Funding Basis'
                    : '每日監控'}
              </button>
            </div>
          ))}
        </div>
      </Panel>
    </>
  );
}

function CipCalculator({ initial }: { initial: ResearchPair }) {
  const [pairKey, setPairKey] = useState(initial.pair);
  const pair = researchPairFor(pairKey) ?? initial;
  const [spot, setSpot] = useState(pair.example.spot);
  const [usd, setUsd] = useState(pair.example.usd);
  const [local, setLocal] = useState(pair.example.local);
  const [days, setDays] = useState(90);
  const [usdPremium, setUsdPremium] = useState(20);
  const [localPremium, setLocalPremium] = useState(0);
  const choose = (next: string) => {
    const item = researchPairFor(next);
    if (!item) return;
    setPairKey(next);
    setSpot(item.example.spot);
    setUsd(item.example.usd);
    setLocal(item.example.local);
  };
  const base = swapPoints(pair, spot, usd, local, days);
  const shocked = swapPoints(
    pair,
    spot,
    usd + usdPremium / 100,
    local + localPremium / 100,
    days,
  );
  return (
    <>
      <Panel title="統一定價公式">
        <Callout>
          {pricingFormula}
          {cite('p.2')}
          <br />
          <span className="text-xs text-slate-500">
            USD 端用 ACT/360，EUR 端示意 ACT/360，GBP / AUD / NZD / SGD 端示意
            ACT/365F；點數採 1 pip = 0.0001。{cite('p.9')}
          </span>
        </Callout>
        <div className="grid gap-3 sm:grid-cols-3 xl:grid-cols-7">
          <PairSelect value={pairKey} onChange={choose} label="CIP 幣對" />
          <NumberField
            label="Spot"
            value={spot}
            onChange={setSpot}
            step="0.0001"
          />
          <NumberField label="USD rate %" value={usd} onChange={setUsd} />
          <NumberField
            label={`${pair.local} rate %`}
            value={local}
            onChange={setLocal}
          />
          <NumberField label="天數" value={days} onChange={setDays} step="1" />
          <NumberField
            label="USD premium bp"
            value={usdPremium}
            onChange={setUsdPremium}
            step="1"
          />
          <NumberField
            label={`${pair.local} premium bp`}
            value={localPremium}
            onChange={setLocalPremium}
            step="1"
          />
        </div>
        <div className="mt-4 grid gap-3 md:grid-cols-3">
          <Kpi
            label="基準 points（OIS-implied）"
            value={signed(base)}
            note={`F = ${fixed(forwardOutright(pair, spot, usd, local, days), 5)}`}
            className={tone(base)}
          />
          <Kpi
            label="加入 premium 後 points"
            value={signed(shocked)}
            note={`F = ${fixed(forwardOutright(pair, spot, usd + usdPremium / 100, local + localPremium / 100, days), 5)}`}
            className={tone(shocked)}
          />
          <Kpi
            label="變動（pips）"
            value={signed(shocked - base)}
            note={`USD ${signed(usdPremium, 0)}bp · ${pair.local} ${signed(localPremium, 0)}bp`}
            className={tone(shocked - base)}
          />
        </div>
        <Callout warn={!pair.localFront}>
          {pair.localFront ? pricingSensitivity : sgdReading}
        </Callout>
      </Panel>
      <Panel title="五 Pair 統一定價案例（90 天假設）">
        <p className="-mt-2 mb-3 text-xs text-slate-500">
          以下 spot 與利率均為教學情境，並非 2026/11/10
          市場成交價。每組只讓指定一腿 funding premium 增加 20bp，其他參數固定。
          {cite('p.9')}
        </p>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b bg-slate-50 text-xs text-slate-500">
                <th className="px-3 py-2 text-left">Pair</th>
                <th className="px-3 py-2 text-right">Spot</th>
                <th className="px-3 py-2 text-right">USD / local rate</th>
                <th className="px-3 py-2 text-right">基準 points</th>
                <th className="px-3 py-2 text-right">USD +20bp</th>
                <th className="px-3 py-2 text-right">Local +20bp</th>
                <th className="px-3 py-2 text-right">與報告核對</th>
              </tr>
            </thead>
            <tbody>
              {researchPairs.map((item) => {
                const { spot: s, usd: u, local: l, points } = item.example;
                const values = [
                  swapPoints(item, s, u, l, 90),
                  swapPoints(item, s, u + 0.2, l, 90),
                  swapPoints(item, s, u, l + 0.2, 90),
                ];
                const matches = values.every(
                  (value, index) => Math.abs(value - points[index]) < 0.006,
                );
                return (
                  <tr key={item.pair} className="border-b border-slate-100">
                    <th className="px-3 py-2 text-left">{item.pair}</th>
                    <td className="px-3 py-2 text-right font-mono">
                      {fixed(s, 4)}
                    </td>
                    <td className="px-3 py-2 text-right font-mono">
                      {fixed(u)}% / {fixed(l)}%
                    </td>
                    {values.map((value, index) => (
                      <td
                        key={index}
                        className={`px-3 py-2 text-right font-mono ${tone(value)}`}
                      >
                        {signed(value)}
                      </td>
                    ))}
                    <td className="px-3 py-2 text-right text-xs">
                      {matches ? (
                        <span className="text-emerald-700">一致</span>
                      ) : (
                        <span className="text-amber-700">
                          報告 {points.map((p) => signed(p)).join(' / ')}
                        </span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Panel>
    </>
  );
}

function BasisCalculator({
  initial,
  forwards,
  spots,
}: {
  initial: ResearchPair;
  forwards: ProductRow[];
  spots: Record<string, ProductRow | undefined>;
}) {
  const [pairKey, setPairKey] = useState(initial.pair);
  const [tenor, setTenor] = useState('3M');
  const pair = researchPairFor(pairKey) ?? initial;
  const liveFor = (p: string, t: string) =>
    forwards.find((row) => row.fx_pair === p && row.tenor === t && row.latest);
  const defaults = (p: ResearchPair, t: string) => {
    const live = liveFor(p.pair, t);
    const spotRow = spots[p.pair];
    const pips = live ? quotedPips(live) : null;
    return {
      spot: spotRow?.latest?.value ?? p.example.spot,
      pips:
        pips ??
        swapPoints(
          p,
          p.example.spot,
          p.example.usd,
          p.example.local,
          tenorDays[t],
        ),
    };
  };
  const [spot, setSpot] = useState(() => defaults(initial, '3M').spot);
  const [pips, setPips] = useState(() => defaults(initial, '3M').pips);
  const [usd, setUsd] = useState(initial.example.usd);
  const [local, setLocal] = useState(initial.example.local);
  const [days, setDays] = useState(90);
  const reset = (p: ResearchPair, t: string) => {
    const next = defaults(p, t);
    setSpot(next.spot);
    setPips(next.pips);
    setDays(tenorDays[t]);
  };
  const live = liveFor(pair.pair, tenor);
  const spotRow = spots[pair.pair];
  const { impliedPct, basisBp } = localFundingBasis(
    pair,
    spot,
    pips,
    usd,
    local,
    days,
  );
  return (
    <Panel title="Local Funding Basis 反推">
      <p className="text-sm text-slate-600">
        {basisDefinition}
        {cite('p.3')}
      </p>
      <div className="mt-3 grid gap-3 sm:grid-cols-3 xl:grid-cols-7">
        <PairSelect
          value={pairKey}
          label="Basis 幣對"
          onChange={(next) => {
            const item = researchPairFor(next);
            if (!item) return;
            setPairKey(next);
            setUsd(item.example.usd);
            setLocal(item.example.local);
            reset(item, tenor);
          }}
        />
        <label className="flex min-w-0 flex-col gap-1 text-xs text-slate-500">
          天期
          <select
            aria-label="Basis 天期"
            className={input}
            value={tenor}
            onChange={(e) => {
              setTenor(e.target.value);
              reset(pair, e.target.value);
            }}
          >
            {Object.keys(tenorDays).map((key) => (
              <option key={key}>{key}</option>
            ))}
          </select>
        </label>
        <NumberField
          label="Spot"
          value={spot}
          onChange={setSpot}
          step="0.0001"
        />
        <NumberField
          label="報價 points（pips）"
          value={pips}
          onChange={setPips}
        />
        <NumberField label="USD OIS %" value={usd} onChange={setUsd} />
        <NumberField
          label={`${pair.local} OIS %`}
          value={local}
          onChange={setLocal}
        />
        <NumberField label="天數" value={days} onChange={setDays} step="1" />
      </div>
      <p className="mt-2 text-xs text-slate-500">
        {live?.latest
          ? `報價 points 預設帶入 Bloomberg ${live.name} ${live.latest.date} 收盤 ${fixed(live.latest.value)} 點`
          : `${pair.pair} ${tenor} 尚無 Bloomberg 遠期點，預設為報告教學假設推算值，請手動輸入`}
        ；
        {spotRow?.latest
          ? `Spot 帶入 ${spotRow.ticker} ${spotRow.latest.date}`
          : 'Spot 預設為報告教學假設'}
        ；USD 與 {pair.local} OIS
        目前未自動擷取，預設為報告教學假設，請以當日曲線覆寫。
      </p>
      <div className="mt-4 grid gap-3 md:grid-cols-3">
        <Kpi
          label={`FX-implied ${pair.local} funding`}
          value={`${fixed(impliedPct, 3)}%`}
        />
        <Kpi label={`${pair.local} OIS`} value={`${fixed(local, 3)}%`} />
        <Kpi
          label="Local Funding Basis"
          value={`${signed(basisBp, 1)} bp`}
          className={tone(basisBp)}
          note="正值代表 FX Swap 取得本幣資金較本幣 OIS 昂貴"
        />
      </div>
      <Callout>
        {pair.localFront ? basisFormulaFront : basisFormulaBack}
      </Callout>
    </Panel>
  );
}

function Bars({
  label,
  values,
  labels,
  digits,
  color,
}: {
  label: string;
  values: number[];
  labels: string[];
  digits: number;
  color: string;
}) {
  const width = 460;
  const height = 210;
  const max = Math.max(...values.map(Math.abs), 1e-9) * 1.18;
  const slot = (width - 40) / values.length;
  return (
    <figure>
      <figcaption className="mb-1 text-xs text-slate-500">{label}</figcaption>
      <svg viewBox={`0 0 ${width} ${height}`} className="w-full">
        <title>{label}</title>
        <line
          x1="30"
          x2={width - 6}
          y1={height - 26}
          y2={height - 26}
          stroke="#d6dde8"
        />
        {values.map((value, index) => {
          const h = ((height - 56) * Math.abs(value)) / max;
          const x = 30 + index * slot + slot * 0.2;
          const y = height - 26 - h;
          return (
            <g key={labels[index]}>
              <rect
                x={x}
                y={y}
                width={slot * 0.6}
                height={h}
                rx="3"
                fill={color}
              />
              <text
                x={x + slot * 0.3}
                y={y - 5}
                fontSize="11"
                textAnchor="middle"
                fill="#334155"
              >
                {value.toFixed(digits)}
              </text>
              <text
                x={x + slot * 0.3}
                y={height - 9}
                fontSize="10"
                textAnchor="middle"
                fill="#64748b"
              >
                {labels[index]}
              </text>
            </g>
          );
        })}
      </svg>
    </figure>
  );
}

function TurnPremium({ initial }: { initial: ResearchPair }) {
  const [pairKey, setPairKey] = useState(initial.pair);
  const pair = researchPairFor(pairKey) ?? initial;
  const [spot, setSpot] = useState(pair.example.spot);
  const pips = turnExamples.map(([, days, bp]) =>
    turnPremiumPips(pair, spot, bp, days),
  );
  const labels = turnExamples.map(([period]) => period);
  return (
    <>
      <Panel title="Turn Premium 不宜只用年化 bp 看待">
        <p className="text-sm text-slate-600">
          {turnNote}
          {cite('p.9')}
        </p>
        <div className="my-3 grid max-w-md grid-cols-2 gap-3">
          <PairSelect
            value={pairKey}
            label="換算幣對"
            onChange={(next) => {
              const item = researchPairFor(next);
              if (!item) return;
              setPairKey(next);
              setSpot(item.example.spot);
            }}
          />
          <NumberField
            label="Spot"
            value={spot}
            onChange={setSpot}
            step="0.0001"
          />
        </div>
        <div className="grid gap-4 md:grid-cols-2">
          <Bars
            label="額外年化 funding premium（bp，純假設）"
            values={turnExamples.map(([, , bp]) => bp)}
            labels={labels}
            digits={0}
            color="#93c5fd"
          />
          <Bars
            label={`換算為該區間 ${pair.pair} 絕對 points（pips，USD 腿 ACT/360）`}
            values={pips.map(Math.abs)}
            labels={labels}
            digits={2}
            color="#1e3a5f"
          />
        </div>
        <div className="mt-3 overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b bg-slate-50 text-xs text-slate-500">
                <th className="px-3 py-2 text-left">例示期間</th>
                <th className="px-3 py-2 text-right">日數</th>
                <th className="px-3 py-2 text-right">額外年化 premium</th>
                <th className="px-3 py-2 text-right">≈ points</th>
                <th className="px-3 py-2 text-left">可能解釋</th>
              </tr>
            </thead>
            <tbody>
              {turnExamples.map(([period, days, bp, reading], index) => (
                <tr key={period} className="border-b border-slate-100">
                  <td className="px-3 py-2">{period}</td>
                  <td className="px-3 py-2 text-right font-mono">{days}</td>
                  <td className="px-3 py-2 text-right font-mono">+{bp}bp</td>
                  <td className="px-3 py-2 text-right font-mono">
                    {signed(pips[index])}
                  </td>
                  <td className="px-3 py-2">{reading}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>
      <Panel title="日曆、季底與交易時段">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b bg-slate-50 text-xs text-slate-500">
                <th className="px-3 py-2 text-left">Pair</th>
                <th className="px-3 py-2 text-left">本地特殊日期</th>
                <th className="px-3 py-2 text-left">跨國日曆／時段</th>
                <th className="px-3 py-2 text-left">特別留意</th>
              </tr>
            </thead>
            <tbody>
              {researchPairs.map((item) => (
                <tr key={item.pair} className="border-b border-slate-100">
                  <th className="px-3 py-2 text-left">{item.pair}</th>
                  {item.calendar.map((text) => (
                    <td key={text} className="px-3 py-2">
                      {text}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="mt-2 text-xs text-slate-500">
          所有 pair 都先核對 Near／Far value date、T+2／holiday
          adjustments、O/N、T/N、S/N 的實際 calendar days。{cite('p.10')}
        </p>
      </Panel>
    </>
  );
}

const readStore = (key: string) => {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
};
const writeStore = (key: string, value: string) => {
  try {
    window.localStorage.setItem(key, value);
  } catch {
    // Checklist ticks are a per-browser convenience only.
  }
};

function Monitor({
  api,
  forwards,
  initialPair,
}: {
  api: string;
  forwards: ProductRow[];
  initialPair: string;
}) {
  const monitor = useMonitorData(api);
  const snapshot = monitor.data;
  const metrics = snapshot?.metrics ?? {};
  const day = new Date().toLocaleDateString('sv-SE', {
    timeZone: 'Asia/Taipei',
  });
  const storeKey = `fx-liquidity-monitor:${day}`;
  const [ticks, setTicks] = useState<string[]>(() => {
    try {
      return JSON.parse(readStore(storeKey) || '[]') as string[];
    } catch {
      return [];
    }
  });
  const [filter, setFilter] = useState(initialPair);
  const live = forwards.filter((row) => row.latest).length;
  const status: Record<string, string> = {
    points: `已接 Bloomberg 1W–1Y：${live}／${forwards.length} 有行情；ON／TN 未擷取`,
    ois: '短天期 OIS 尚未擷取',
    basis: '由 Local Funding Basis 分頁試算',
    rfq: '需逐筆 RFQ 紀錄',
    usdrepo: '尚未擷取',
    localrepo: '尚未擷取',
    turn: '見 Turn Premium 分頁',
    research: '見報告與 Commentary',
  };
  const toggle = (key: string) => {
    const next = ticks.includes(key)
      ? ticks.filter((item) => item !== key)
      : [...ticks, key];
    setTicks(next);
    writeStore(storeKey, JSON.stringify(next));
  };
  return (
    <>
      <div className="grid gap-5 xl:grid-cols-2">
        <Panel title="每日共通監控">
          <p className="-mt-2 mb-2 text-xs text-slate-500">
            {cite('p.10')} 勾選只保存在此瀏覽器，每日重新開始。
          </p>
          {monitorItems.map(([priority, item, question, source]) => (
            <label
              key={item}
              className="flex items-start gap-2 border-b py-2 text-sm last:border-0"
            >
              <input
                type="checkbox"
                className="mt-1"
                checked={ticks.includes(item)}
                onChange={() => toggle(item)}
              />
              <span className="min-w-0 flex-1">
                <span
                  className={`mr-1.5 rounded px-1.5 py-0.5 text-[11px] font-bold ${priority === 'P1' ? 'bg-rose-100 text-rose-800' : priority === 'P2' ? 'bg-amber-100 text-amber-800' : 'bg-indigo-100 text-indigo-800'}`}
                >
                  {priority}
                </span>
                <b>{item}</b>
                <span className="block text-xs text-slate-500">{question}</span>
              </span>
              <span className="max-w-44 shrink-0 text-right text-[11px] text-slate-500">
                {checklistStatus(source, snapshot, status[source])}
              </span>
            </label>
          ))}
        </Panel>
        <Panel title="情境診斷">
          <fieldset className="-mt-1 mb-2 flex flex-wrap gap-1.5">
            <legend className="sr-only">情境幣對</legend>
            {['all', ...researchPairs.map((item) => item.pair)].map((key) => (
              <button
                key={key}
                type="button"
                aria-pressed={filter === key}
                onClick={() => setFilter(key)}
                className={`rounded-md border px-2 py-1 text-xs ${filter === key ? 'border-cyan-500 bg-cyan-100' : 'bg-white'}`}
              >
                {key === 'all' ? '全部' : key}
              </button>
            ))}
          </fieldset>
          {scenarios
            .filter(
              ([, , , pairs]) => filter === 'all' || pairs.includes(filter),
            )
            .map(([seen, first, verify, pairs]) => {
              const link = scenarioLinks[seen];
              const scoped = filter === 'all' ? pairs : [filter];
              return (
                <details
                  key={seen}
                  className="border-b py-2 text-sm last:border-0"
                >
                  <summary className="cursor-pointer font-medium">
                    {seen}
                  </summary>
                  <dl className="mt-1 pl-4">
                    <dt className="text-xs text-slate-500">第一優先解釋</dt>
                    <dd>{first}</dd>
                    <dt className="mt-1 text-xs text-slate-500">如何驗證</dt>
                    <dd>{verify}</dd>
                    {link && (
                      <>
                        <dt className="mt-2 text-xs text-slate-500">
                          串接資料（Bloomberg／官方）
                        </dt>
                        <dd>
                          {snapshot ? (
                            <MetricRows
                              keys={link.keys(scoped)}
                              metrics={metrics}
                            />
                          ) : (
                            <span className="text-xs text-slate-400">
                              尚未載入資料
                            </span>
                          )}
                          {link.gaps && (
                            <p className="mt-1 text-[11px] text-amber-700">
                              未自動化：{link.gaps}
                            </p>
                          )}
                        </dd>
                      </>
                    )}
                  </dl>
                </details>
              );
            })}
          <p className="mt-2 text-xs text-slate-400">［p.11］</p>
        </Panel>
      </div>
      <Panel title="資料串接 · 指標總表">
        <p className="-mt-2 mb-2 text-xs text-slate-500">
          價格與利率取自
          Bloomberg（日資料）；政府與央行的操作、發債與購債取自官方 API。利差以
          bp 表示、Δ 為與前 1／5／20 筆觀測的差，1 年 z
          以近一年觀測計算。幣對篩選與右上情境診斷共用。
        </p>
        <MonitorDataStatus {...monitor} />
        <div className="mt-3">
          <MetricRows
            metrics={metrics}
            keys={Object.keys(metrics).filter((key) =>
              filter === 'all'
                ? !key.startsWith('usd.') &&
                  /\.(basis_1M|basis_3M|ois_spread_3M|overnight_policy|term_spread)$/.test(
                    key,
                  )
                : key.startsWith(`${pairKey(filter)}.`),
            )}
          />
          {!snapshot && (
            <p className="mt-2 text-xs text-slate-500">
              尚無資料；請按「更新 Bloomberg 與官方資料」（Bloomberg
              須已連線），或「只更新官方資料」。
            </p>
          )}
        </div>
      </Panel>
      <OfficialOperationsPanel data={snapshot} />
      <Panel title="建議紀錄的逐筆 RFQ 欄位">
        <div className="flex flex-wrap gap-1.5">
          {rfqFields.map((field) => (
            <span
              key={field}
              className="rounded-full border bg-slate-50 px-2 py-0.5 text-xs text-slate-600"
            >
              {field}
            </span>
          ))}
        </div>
        <p className="mt-2 text-sm text-slate-600">
          {rfqNote}
          {cite('p.10–11')}
        </p>
        <p className="mt-1 text-xs text-slate-500">
          目前 dashboard 未保存逐筆 RFQ；此清單供日後擴充 Trade Sheet 欄位參考。
        </p>
      </Panel>
    </>
  );
}

function MorningBrief({
  forwards,
  frames,
}: {
  forwards: ProductRow[];
  frames: ProductData['fx_rate_curves'];
}) {
  const [selected, setSelected] = useState('all');
  const [copied, setCopied] = useState('');
  const pairs =
    selected === 'all' ? researchPairs.map((item) => item.pair) : [selected];
  const [text, setText] = useState('');
  const template = pairs.map((pair) => morningBrief[pair]).join('\n\n');
  const value = text || template;
  return (
    <Panel title="90 秒交易晨會摘要模板">
      <p className="-mt-2 mb-2 text-xs text-slate-500">
        方括號為待填欄位。下方行情取自 Bloomberg 即期、遠期點與 OIS 日報價。
        {cite('p.12')}
      </p>
      <fieldset className="mb-2 flex flex-wrap gap-1.5">
        <legend className="sr-only">晨會幣對</legend>
        {['all', ...researchPairs.map((item) => item.pair)].map((key) => (
          <button
            key={key}
            type="button"
            aria-pressed={selected === key}
            onClick={() => {
              setSelected(key);
              setText('');
            }}
            className={`rounded-md border px-2 py-1 text-xs ${selected === key ? 'border-cyan-500 bg-cyan-100' : 'bg-white'}`}
          >
            {key === 'all' ? '全部五組' : key}
          </button>
        ))}
      </fieldset>
      <textarea
        aria-label="晨會摘要"
        className={`${input} min-h-40 leading-relaxed`}
        value={value}
        onChange={(e) => setText(e.target.value)}
      />
      <div className="mt-2 flex items-center gap-2">
        <button
          type="button"
          className={button}
          onClick={() => {
            void navigator.clipboard?.writeText(value).then(
              () => setCopied('已複製'),
              () => setCopied('請手動選取複製'),
            );
          }}
        >
          複製
        </button>
        <button type="button" className={button} onClick={() => setText('')}>
          還原模板
        </button>
        <span className="text-xs text-slate-500">{copied}</span>
      </div>
      <div className="mt-4 overflow-x-auto">
        <table className="w-full text-sm">
          <caption className="mb-1 text-left text-xs text-slate-500">
            行情參考（最新值／Daily 點差）
          </caption>
          <thead>
            <tr className="border-b bg-slate-50 text-xs text-slate-500">
              <th className="px-3 py-2 text-left">Pair</th>
              {Object.keys(tenorDays).map((tenor) => (
                <th key={tenor} className="px-3 py-2 text-right">
                  {tenor}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {pairs.map((pair) => (
              <tr key={pair} className="border-b border-slate-100">
                <th className="px-3 py-2 text-left">{pair}</th>
                {Object.keys(tenorDays).map((tenor) => {
                  const row = forwards.find(
                    (item) => item.fx_pair === pair && item.tenor === tenor,
                  );
                  const change = row?.changes.daily.value;
                  return (
                    <td key={tenor} className="px-3 py-2 text-right font-mono">
                      {row?.latest ? (
                        <>
                          {fixed(row.latest.value)}
                          <span
                            className={`block text-xs ${tone(change ?? 0)}`}
                          >
                            {change == null ? '—' : signed(change)}
                          </span>
                        </>
                      ) : (
                        <span className="text-xs text-slate-400">缺資料</span>
                      )}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {frames && (
        <FxRateCurves
          pairs={pairs}
          frames={frames}
          newerForwards={forwards.some(
            (row) =>
              pairs.includes(row.fx_pair ?? '') &&
              row.latest &&
              row.latest.date > (frames[0]?.date ?? ''),
          )}
        />
      )}
      <Callout>
        <b className="mr-1">整體策略結論</b>
        {briefConclusion}
      </Callout>
    </Panel>
  );
}

export function FxLiquidityView({
  api,
  initialPair = 'EUR/USD',
}: {
  api: string;
  initialPair?: string;
}) {
  const [tab, setTab] = useState<TabKey>('overview');
  const [pairKey, setPairKey] = useState(
    researchPairFor(initialPair) ? initialPair : 'EUR/USD',
  );
  const [data, setData] = useState<ProductData | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    let active = true;
    void apiRequest<ProductData>(api, '/products')
      .then((snapshot) => {
        if (active) setData(snapshot);
      })
      .catch((reason: Error) => {
        if (active) setError(reason.message);
      });
    return () => {
      active = false;
    };
  }, [api]);
  const forwards = useMemo(
    () =>
      (data?.items ?? []).filter(
        (row) => row.asset_class === 'fx_swap' && researchPairFor(row.fx_pair),
      ),
    [data],
  );
  const spots = useMemo(
    () =>
      Object.fromEntries(
        Object.entries(spotSeries).map(([pair, id]) => [
          pair,
          data?.items.find((row) => row.series_id === id),
        ]),
      ),
    [data],
  );
  const pair = researchPairFor(pairKey) ?? researchPairs[0];
  return (
    <div className="space-y-5">
      <Panel title="FX Swap 流動性 · 五幣對研究工作台">
        <p className="-mt-1 text-xs text-slate-500">
          五幣對研究（2026-11-10）＋ Wells Fargo XCCY／2027
          季節性（2026-11-23）＋ 12/07
          討論摘要。研究文字與報告觀點分別標示來源；試算預設值為五幣對報告的教學假設。
        </p>
        <Callout>
          <b className="mr-1">交易判斷原則</b>
          {tradingPrinciple}
          {cite('p.1')}
        </Callout>
        {error && (
          <p className="text-xs text-amber-700">
            Bloomberg 遠期點暫時無法讀取（{error}）；試算仍可手動輸入。
          </p>
        )}
        <div
          role="tablist"
          aria-label="FX Swap 流動性分頁"
          className="no-scrollbar -mb-1 flex gap-1 overflow-x-auto border-b"
        >
          {tabs.map(([key, label]) => (
            <button
              key={key}
              role="tab"
              type="button"
              aria-selected={tab === key}
              id={`fx-liquidity-tab-${key}`}
              aria-controls="fx-liquidity-panel"
              tabIndex={tab === key ? 0 : -1}
              onClick={() => setTab(key)}
              onKeyDown={(event) => {
                const index = tabs.findIndex(([item]) => item === key);
                const next =
                  event.key === 'ArrowRight'
                    ? (index + 1) % tabs.length
                    : event.key === 'ArrowLeft'
                      ? (index + tabs.length - 1) % tabs.length
                      : event.key === 'Home'
                        ? 0
                        : event.key === 'End'
                          ? tabs.length - 1
                          : -1;
                if (next < 0) return;
                event.preventDefault();
                setTab(tabs[next][0]);
                document
                  .getElementById(`fx-liquidity-tab-${tabs[next][0]}`)
                  ?.focus();
              }}
              className={`whitespace-nowrap border-b-2 px-3 py-2.5 text-sm ${tab === key ? 'border-slate-900 font-semibold text-slate-900' : 'border-transparent text-slate-500 hover:text-slate-800'}`}
            >
              {label}
            </button>
          ))}
        </div>
      </Panel>
      <div
        role="tabpanel"
        id="fx-liquidity-panel"
        aria-labelledby={`fx-liquidity-tab-${tab}`}
        className="space-y-5"
      >
        {tab === 'overview' && (
          <Overview pair={pair} setPair={setPairKey} openTab={setTab} />
        )}
        {tab === 'xccy' && <XccyFramework />}
        {tab === 'seasonality' && (
          <XccySeasonality initialCurrency={pair.local} />
        )}
        {tab === 'cip' && <CipCalculator key={pair.pair} initial={pair} />}
        {tab === 'basis' && (
          <BasisCalculator
            key={`${pair.pair}:${data ? 'live' : 'none'}`}
            initial={pair}
            forwards={forwards}
            spots={spots}
          />
        )}
        {tab === 'turn' && <TurnPremium key={pair.pair} initial={pair} />}
        {tab === 'monitor' && (
          <Monitor api={api} forwards={forwards} initialPair={pair.pair} />
        )}
        {tab === 'brief' && (
          <MorningBrief forwards={forwards} frames={data?.fx_rate_curves} />
        )}
        {tab === 'aud-flow' && <AudIssuanceFlow api={api} />}
        {tab === 'kangaroo-cal' && <AudKangarooCalendar api={api} />}
        {tab === 'monetary-backtest' && <StrategyBacktestDashboard api={api} />}
      </div>
      <p className="text-xs text-slate-400">
        {researchSource.notice} XCCY／季節性為 2026-11-23 報告的 2027
        展望，非即時報價或已實現結果。
      </p>
    </div>
  );
}
