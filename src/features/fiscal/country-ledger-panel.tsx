import { useEffect, useState } from 'react';
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  button,
  countryNames,
  Missing,
  Panel,
  Source,
} from '../../shared/workspace-helpers';
import type {
  CountryLedgerHistory,
  CountryLedgerScorecard,
  CountryLedgerSeries,
  FiscalPlaybookMarket,
  SovereignContextSnapshot,
  TaxSystemMarket,
  VerifiedFiscal,
} from '../workspace/workspace-types';
import { CountryBondSupply } from '../desk/desk-indicators';
import { SovereignFundingPanel } from './sovereign-funding-panel';

const countryLedgerAccounts = [
  {
    key: 'real',
    number: '01',
    title: '實體經濟帳',
    question: '經濟的名義收入能否支撐債務？',
    signals: '實質成長、名目 GDP、通膨、薪資與生產力',
    takeaway:
      '名目 GDP 成長能否長期高於政府平均融資成本，是債務可持續性的關鍵。',
  },
  {
    key: 'government',
    number: '02',
    title: '政府財政帳',
    question: '資金缺口有多大，支出品質如何？',
    signals: 'Primary balance、總赤字、債務／GDP、利息支出／稅收',
    takeaway:
      '利息支出／稅收通常比債務／GDP 更能反映短期壓力；基建與經常性補貼也會導向不同結果。',
  },
  {
    key: 'financing',
    number: '03',
    title: '債務融資帳',
    question: '誰在承接供給，政府多快需要重新定價？',
    signals:
      '平均到期年限、再融資量、固定／浮動利率、本幣／外幣、國內／海外持有人',
    takeaway:
      '高債務但期限長、以本幣融資，未必立即危險；短期限或外幣融資則更脆弱。',
  },
  {
    key: 'private',
    number: '04',
    title: '私人部門帳',
    question: '財政擴張是刺激過熱，還是抵銷去槓桿？',
    signals: '家庭儲蓄、房貸重定價、企業槓桿、銀行資產品質',
    takeaway:
      '若家庭與企業正在修復資產負債表，政府刺激可能只是抵銷私人去槓桿。',
  },
  {
    key: 'external',
    number: '05',
    title: '對外帳',
    question: '國家是資金提供者，還是依賴海外融資？',
    signals: '經常帳、淨國際投資部位、外匯存底、外幣負債',
    takeaway:
      '財政赤字與經常帳赤字並存時，更依賴海外資金，匯率與長端利率通常更敏感。',
  },
];

const countryLedgerCurveScenarios = [
  ['充分就業時擴大經常性赤字', '通膨、發債供給與期限溢酬上升，偏向熊陡'],
  ['衰退時暫時擴張財政', '支撐成長；前端仍主要取決於央行反應'],
  ['高債務、短平均期限', '升息快速傳入利息支出，財政與貨幣政策互相牽制'],
  ['長期限、本幣債、國內資金穩定', '再融資風險較低，可承受較高債務存量'],
  ['經常帳赤字加海外持債偏高', '匯率走弱或外資撤出時，長端風險較大'],
  ['緊縮財政但成長同步下修', '通常有利債券，但稅基惡化可能削弱改善幅度'],
] as const;

function ledgerScoreTone(score: number) {
  if (score >= 65)
    return {
      text: 'text-rose-800',
      bar: 'bg-rose-500',
      panel: 'border-rose-200 bg-rose-50',
    };
  if (score >= 55)
    return {
      text: 'text-amber-800',
      bar: 'bg-amber-500',
      panel: 'border-amber-200 bg-amber-50',
    };
  if (score >= 45)
    return {
      text: 'text-slate-800',
      bar: 'bg-slate-500',
      panel: 'border-slate-200 bg-slate-50',
    };
  if (score >= 35)
    return {
      text: 'text-cyan-800',
      bar: 'bg-cyan-500',
      panel: 'border-cyan-200 bg-cyan-50',
    };
  return {
    text: 'text-emerald-800',
    bar: 'bg-emerald-500',
    panel: 'border-emerald-200 bg-emerald-50',
  };
}

function CountryLedgerScore({
  scorecard,
}: {
  scorecard?: CountryLedgerScorecard;
}) {
  if (!scorecard) return null;
  const overallTone = ledgerScoreTone(scorecard.score);
  return (
    <section
      aria-labelledby="country-ledger-score"
      className="my-5 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm"
    >
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[.14em] text-slate-500">
            Five-account rates score
          </p>
          <h3
            id="country-ledger-score"
            className="mt-1 text-lg font-semibold text-slate-900"
          >
            長端利率壓力評分
          </h3>
          <p className="mt-2 max-w-3xl text-xs leading-5 text-slate-600">
            {scorecard.interpretation}
          </p>
        </div>
        <div
          className={`min-w-40 rounded-2xl border p-4 text-right ${overallTone.panel}`}
        >
          <p className="text-xs font-semibold text-slate-500">結構性壓力分</p>
          <p
            className={`mt-1 font-mono text-4xl font-bold ${overallTone.text}`}
          >
            {scorecard.score.toFixed(1)}
          </p>
          <p className={`mt-1 text-xs font-semibold ${overallTone.text}`}>
            {scorecard.band}
          </p>
        </div>
      </div>

      <div className="mt-5 grid gap-3 md:grid-cols-2 xl:grid-cols-5">
        {scorecard.dimensions.map((dimension) => {
          const tone = ledgerScoreTone(dimension.score);
          return (
            <article
              key={dimension.key}
              className={`rounded-xl border p-4 ${tone.panel}`}
              data-ledger-score={dimension.key}
            >
              <div className="flex items-start justify-between gap-2">
                <div>
                  <p className="text-xs font-semibold text-slate-700">
                    {dimension.label}
                  </p>
                  <p className="mt-1 text-[10px] text-slate-500">
                    權重 {dimension.weight}%
                  </p>
                </div>
                <span className={`font-mono text-xl font-bold ${tone.text}`}>
                  {dimension.score.toFixed(0)}
                </span>
              </div>
              <div className="mt-3 h-2 overflow-hidden rounded-full bg-white/80 ring-1 ring-slate-200">
                <div
                  className={`h-full rounded-full ${tone.bar}`}
                  style={{ width: `${dimension.score}%` }}
                />
              </div>
              <p className={`mt-2 text-xs font-semibold ${tone.text}`}>
                {dimension.signal}
              </p>
              <ul className="mt-3 space-y-1 text-[11px] leading-4 text-slate-600">
                {dimension.evidence.map((item) => (
                  <li key={item}>• {item}</li>
                ))}
              </ul>
            </article>
          );
        })}
      </div>

      <div className="mt-4 flex flex-wrap items-center justify-between gap-2 rounded-xl bg-slate-50 px-4 py-3 text-xs text-slate-600">
        <span>
          資料涵蓋 {scorecard.coverage_pct}% · 最新已發布期間混合：
          {scorecard.periods.join('、')}
        </span>
        <span>0–100 分；50 為中性，分數越高代表長端上行壓力越大</span>
      </div>
      <details className="mt-3 text-xs text-slate-600">
        <summary className="cursor-pointer font-semibold text-slate-700">
          評分方法與限制
        </summary>
        <p className="mt-2 leading-5">
          總分權重：實體 15%、政府 30%、融資 25%、私人 10%、對外
          20%。每一帳同時讀取最新水準與前期變化；美國對外帳以同年官方名目 GDP
          換算占比。這是歷史結構的 Desk
          分析，不是即時行情、信用評等、違約機率或買賣建議；不同官方口徑不宜把小幅分差視為精確排名。
        </p>
      </details>
    </section>
  );
}

function CountryLedgerFramework({
  country,
  ledger,
}: {
  country: string;
  ledger: CountryLedgerHistory;
}) {
  return (
    <Panel title={`${countryNames[country]} · 國家帳本`}>
      <div className="rounded-2xl bg-slate-950 p-5 text-white md:p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-xs font-semibold uppercase tracking-[.18em] text-cyan-300">
            Sovereign balance-sheet framework
          </p>
          <span className="rounded-full border border-white/20 px-3 py-1 text-xs text-slate-300">
            分析框架 · 非即時數據
          </span>
        </div>
        <p className="mt-4 max-w-4xl text-lg font-semibold leading-relaxed md:text-xl">
          誰在借錢、誰在提供資金、用什麼貨幣、借多久，以及借來做什麼？
        </p>
        <p className="mt-3 max-w-4xl text-sm leading-7 text-slate-300">
          把國家帳本視為一套資金流量與資產負債表，不只看政府赤字或債務比率。
        </p>
      </div>

      <CountryLedgerScore scorecard={ledger.scorecards?.[country]} />

      <div className="my-5 rounded-2xl border border-cyan-200 bg-cyan-50 p-5 text-center">
        <p className="text-xs font-semibold uppercase tracking-[.16em] text-cyan-800">
          部門金融餘額恆等式
        </p>
        <p className="mt-3 font-mono text-base font-semibold text-slate-900 md:text-lg">
          私人部門盈餘 + 政府盈餘 + 海外部門盈餘 = 0
        </p>
        <p className="mx-auto mt-3 max-w-3xl text-sm leading-6 text-slate-600">
          政府赤字必然對應私人部門累積金融資產，或由外國資金承接。赤字本身不是結論，關鍵是如何融資以及最後流向哪裡。
        </p>
      </div>

      <section aria-labelledby="country-ledger-five-accounts">
        <div className="mb-4 flex flex-wrap items-end justify-between gap-2">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[.14em] text-slate-500">
              Five-account review
            </p>
            <h3
              id="country-ledger-five-accounts"
              className="mt-1 text-lg font-semibold text-slate-900"
            >
              利率交易的五本帳
            </h3>
          </div>
          <p className="text-xs text-slate-500">由成長能力讀到最終融資來源</p>
        </div>
        <div className="grid gap-3 lg:grid-cols-2">
          {countryLedgerAccounts.map((account, index) => (
            <article
              key={account.number}
              className={`rounded-2xl border border-slate-200 bg-slate-50 p-5 ${index === countryLedgerAccounts.length - 1 ? 'lg:col-span-2' : ''}`}
            >
              <div className="flex items-start gap-4">
                <span className="font-mono text-2xl font-semibold text-cyan-700">
                  {account.number}
                </span>
                <div>
                  <h4 className="font-semibold text-slate-900">
                    {account.title}
                  </h4>
                  <p className="mt-1 text-sm font-medium text-slate-700">
                    {account.question}
                  </p>
                  <p className="mt-3 text-xs leading-5 text-slate-500">
                    <span className="font-semibold text-slate-700">觀察：</span>
                    {account.signals}
                  </p>
                  <p className="mt-2 text-sm leading-6 text-slate-600">
                    {account.takeaway}
                  </p>
                </div>
              </div>
            </article>
          ))}
        </div>
      </section>

      <section aria-labelledby="country-ledger-curve" className="mt-6">
        <div className="mb-3">
          <p className="text-xs font-semibold uppercase tracking-[.14em] text-slate-500">
            Curve translation
          </p>
          <h3
            id="country-ledger-curve"
            className="mt-1 text-lg font-semibold text-slate-900"
          >
            殖利率曲線的直觀解讀
          </h3>
        </div>
        <div className="overflow-x-auto rounded-2xl border border-slate-200">
          <table className="w-full min-w-[680px] border-collapse text-left text-sm">
            <caption className="sr-only">國家帳本變化與常見市場含義</caption>
            <thead className="bg-slate-100 text-xs uppercase tracking-wide text-slate-600">
              <tr>
                <th className="w-[42%] px-4 py-3 font-semibold">
                  國家帳本變化
                </th>
                <th className="px-4 py-3 font-semibold">常見市場含義</th>
              </tr>
            </thead>
            <tbody>
              {countryLedgerCurveScenarios.map(([change, implication]) => (
                <tr
                  key={change}
                  className="border-t border-slate-200 align-top"
                >
                  <th className="px-4 py-3 font-medium text-slate-800">
                    {change}
                  </th>
                  <td className="px-4 py-3 leading-6 text-slate-600">
                    {implication}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <div className="mt-6 rounded-2xl border border-amber-200 bg-amber-50 p-5">
        <p className="text-xs font-semibold uppercase tracking-[.14em] text-amber-800">
          Desk decision sequence
        </p>
        <div className="mt-3 grid gap-3 md:grid-cols-3">
          {[
            '先判斷資金缺口',
            '再判斷融資結構',
            '最後判斷央行是否願意或被迫吸收缺口',
          ].map((step, index) => (
            <div
              key={step}
              className="flex items-center gap-3 rounded-xl bg-white/75 p-3"
            >
              <span className="flex size-7 shrink-0 items-center justify-center rounded-full bg-amber-200 text-xs font-bold text-amber-900">
                {index + 1}
              </span>
              <span className="text-sm font-semibold text-slate-800">
                {step}
              </span>
            </div>
          ))}
        </div>
        <p className="mt-4 text-sm leading-6 text-amber-950">
          不宜只用「赤字大＝看空債券」判斷；需將景氣位置、支出用途、到期結構、貨幣與持有人同時納入。
        </p>
      </div>
    </Panel>
  );
}

function formatLedgerValue(value: number) {
  return value.toLocaleString('zh-TW', { maximumFractionDigits: 2 });
}

function CountryLedgerHistoryPanel({
  country,
  ledger,
}: {
  country: string;
  ledger: CountryLedgerHistory;
}) {
  const [account, setAccount] =
    useState<CountryLedgerSeries['account']>('real');
  useEffect(
    () =>
      queueMicrotask(() => {
        setAccount('real');
      }),
    [country],
  );
  const countryData = ledger.countries[country];
  const visible =
    countryData?.series.filter((item) => item.account === account) ?? [];
  const activeAccount = countryLedgerAccounts.find(
    (item) => item.key === account,
  );

  return (
    <Panel title={`${countryNames[country]} · 官方國家帳本歷史`}>
      <div className="mb-5 flex flex-wrap items-start justify-between gap-3 rounded-xl border border-cyan-100 bg-cyan-50 p-4">
        <div>
          <p className="text-sm font-semibold text-slate-900">
            {countryData?.source_group ?? '官方統計'}
          </p>
          <p className="mt-1 text-xs leading-5 text-slate-600">
            {ledger.start_year} 年起的已發布歷史；年度、Q4
            或年平均口徑均依卡片標示，不做跨國插值。
          </p>
          <p className="mt-2 text-xs leading-5 text-slate-600">
            比例與絕對金額同時顯示；金額只配對同一期間，不以百分比反推。名目 GDP
            僅為規模參考。
          </p>
        </div>
        <span className="rounded-full border border-cyan-200 bg-white px-3 py-1 text-xs text-cyan-800">
          比例快照{' '}
          {new Date(ledger.generated_at).toLocaleDateString('zh-TW', {
            timeZone: 'Asia/Taipei',
          })}
        </span>
      </div>

      <nav
        aria-label="國家帳本資料分類"
        className="desk-tabs mb-5 flex flex-wrap gap-2"
      >
        {countryLedgerAccounts.map((item) => (
          <button
            key={item.key}
            type="button"
            aria-pressed={account === item.key}
            className={`${button} ${account === item.key ? 'bg-cyan-100' : ''}`}
            onClick={() =>
              setAccount(item.key as CountryLedgerSeries['account'])
            }
          >
            {item.number} {item.title}
          </button>
        ))}
      </nav>

      {activeAccount && (
        <div className="mb-4 rounded-xl bg-slate-50 p-4 text-sm">
          <p className="font-semibold text-slate-800">
            {activeAccount.question}
          </p>
          <p className="mt-1 text-xs leading-5 text-slate-500">
            框架觀察：{activeAccount.signals}
          </p>
        </div>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        {visible.map((item) => {
          const latest = item.history[item.history.length - 1];
          const amounts = new Map(
            item.absolute?.history.map((row) => [row.period, row.value]) ?? [],
          );
          const latestAmount = amounts.get(latest.period);
          const chartData = item.history.map((row) => ({
            ...row,
            amount: amounts.get(row.period) ?? null,
          }));
          return (
            <article
              key={item.id}
              data-ledger-series={item.id}
              className="desk-metric min-w-0 rounded-xl border bg-white p-4"
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <p className="text-xs font-semibold uppercase tracking-[.12em] text-cyan-700">
                    {item.account_label}
                  </p>
                  <h3 className="mt-1 font-semibold text-slate-900">
                    {item.label}
                  </h3>
                </div>
                <span className="rounded-full border bg-slate-50 px-2.5 py-1 text-xs text-slate-600">
                  {item.frequency === 'annual' ? '年度' : item.frequency}
                </span>
              </div>
              <p className="my-4 font-mono text-2xl font-bold text-slate-950">
                {formatLedgerValue(latest.value)}{' '}
                <span className="text-sm font-normal text-slate-500">
                  {item.unit}
                </span>
              </p>
              <p className="text-xs text-slate-500">
                最新已發布期間：{latest.period}
              </p>
              {item.absolute ? (
                <div
                  data-ledger-absolute={item.id}
                  className="mt-3 rounded-lg border border-emerald-200 bg-emerald-50 p-3"
                >
                  <p className="text-sm font-semibold text-emerald-900">
                    {item.absolute.label}
                  </p>
                  <p className="mt-1 font-mono text-xl font-semibold text-slate-950">
                    {latestAmount === undefined
                      ? '該期未發布／未取得'
                      : formatLedgerValue(latestAmount)}{' '}
                    <span className="text-sm font-normal">
                      {latestAmount === undefined ? '' : item.absolute.unit}
                    </span>
                  </p>
                  <p className="mt-1 text-xs text-slate-600">
                    同期間 {latest.period} ·{' '}
                    {item.absolute.relation === 'context'
                      ? '規模參考，非成長率換算'
                      : '官方金額系列'}{' '}
                    · bn = 十億
                  </p>
                </div>
              ) : (
                <p className="mt-3 text-xs text-emerald-800">
                  此指標已為絕對金額 · {item.unit} · bn = 十億
                </p>
              )}
              <div
                className="mt-3 h-48 min-w-0"
                aria-label={`${item.label} ${ledger.start_year} 年起歷史趨勢`}
              >
                <ResponsiveContainer
                  width="100%"
                  height="100%"
                  initialDimension={{ width: 300, height: 192 }}
                >
                  <LineChart
                    data={chartData}
                    margin={{ top: 12, right: 8, bottom: 0, left: 0 }}
                  >
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis
                      dataKey="period"
                      tick={{ fontSize: 10 }}
                      minTickGap={28}
                    />
                    <YAxis
                      yAxisId="ratio"
                      tick={{ fontSize: 10 }}
                      domain={['auto', 'auto']}
                      width={42}
                    />
                    {item.absolute && (
                      <YAxis
                        yAxisId="amount"
                        orientation="right"
                        tick={{ fontSize: 10 }}
                        domain={['auto', 'auto']}
                        width={45}
                        tickFormatter={(value: number) =>
                          Math.abs(value) >= 1000
                            ? `${(value / 1000).toFixed(1)}k`
                            : formatLedgerValue(value)
                        }
                      />
                    )}
                    <Tooltip
                      formatter={(value, name) => [
                        `${formatLedgerValue(Number(value))} ${name === 'amount' ? item.absolute?.unit : item.unit}`,
                        name === 'amount' ? item.absolute?.label : item.label,
                      ]}
                    />
                    <Line
                      dataKey="value"
                      yAxisId="ratio"
                      stroke="#0891b2"
                      strokeWidth={2.5}
                      dot={{ r: 2.5 }}
                      isAnimationActive={false}
                    />
                    {item.absolute && (
                      <Line
                        dataKey="amount"
                        yAxisId="amount"
                        stroke="#059669"
                        strokeWidth={2}
                        strokeDasharray="5 3"
                        connectNulls={false}
                        dot={{ r: 2 }}
                        isAnimationActive={false}
                      />
                    )}
                  </LineChart>
                </ResponsiveContainer>
              </div>
              {item.absolute && (
                <p className="mt-2 text-xs text-slate-500">
                  <span className="text-cyan-700">實線／左軸：{item.unit}</span>{' '}
                  ·{' '}
                  <span className="text-emerald-700">
                    虛線／右軸：{item.absolute.unit}
                  </span>
                </p>
              )}
              <p className="mt-3 text-xs leading-5 text-slate-600">
                {item.definition}
              </p>
              {item.note && (
                <p className="mt-2 rounded-lg border border-amber-200 bg-amber-50 p-2 text-xs leading-5 text-amber-900">
                  {item.note}
                </p>
              )}
              <div className="mt-3 text-xs">
                <Source url={item.source_url} label={item.source_name} />
              </div>
              {item.absolute && (
                <div className="mt-3 space-y-2 text-xs leading-5 text-slate-600">
                  <p>{item.absolute.definition}</p>
                  <p>{item.absolute.note}</p>
                  <p>
                    金額取回：
                    {new Date(
                      item.absolute.provenance.retrieved_at,
                    ).toLocaleDateString('zh-TW', { timeZone: 'Asia/Taipei' })}
                    ；與原比例的資料版本可能不同。
                  </p>
                  <Source
                    url={item.absolute.source_url}
                    label={`金額來源 · ${item.absolute.source_name}`}
                  />
                </div>
              )}
              <details className="mt-3 border-t border-slate-200 pt-3 text-xs">
                <summary className="cursor-pointer font-semibold text-slate-700">
                  查看全部歷史（{item.history.length} 期）
                </summary>
                <div className="mt-3 max-h-64 overflow-auto rounded-lg border">
                  <table className="w-full min-w-[280px] border-collapse text-left">
                    <thead className="sticky top-0 bg-slate-100">
                      <tr>
                        <th className="px-3 py-2">期間</th>
                        <th className="px-3 py-2 text-right">
                          原指標（{item.unit}）
                        </th>
                        {item.absolute && (
                          <th className="px-3 py-2 text-right">
                            絕對金額（{item.absolute.unit}）
                          </th>
                        )}
                      </tr>
                    </thead>
                    <tbody>
                      {[...item.history].reverse().map((row) => (
                        <tr key={row.period} className="border-t">
                          <td className="px-3 py-2">{row.period}</td>
                          <td className="px-3 py-2 text-right font-mono">
                            {formatLedgerValue(row.value)} {item.unit}
                          </td>
                          {item.absolute && (
                            <td className="px-3 py-2 text-right font-mono">
                              {amounts.has(row.period)
                                ? formatLedgerValue(amounts.get(row.period)!)
                                : '未發布／未取得'}
                            </td>
                          )}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </details>
            </article>
          );
        })}
      </div>
    </Panel>
  );
}

function RestoredFiscalDetails({
  country,
  sovereignContext,
  taxSystem,
  playbook,
}: {
  country: string;
  sovereignContext?: SovereignContextSnapshot;
  taxSystem?: TaxSystemMarket;
  playbook?: FiscalPlaybookMarket;
}) {
  if (!sovereignContext && !taxSystem && !playbook) return null;
  const debt = sovereignContext?.debt;
  const fiscal = sovereignContext?.fiscal;
  const interestDisplay =
    fiscal?.interest_amount != null
      ? `${fiscal.interest_amount} ${fiscal.interest_unit ?? ''}`.trim()
      : fiscal?.interest_eur_bn != null
        ? `${fiscal.interest_eur_bn} EUR bn`
        : null;
  const regime = taxSystem?.fixed_income_tax_regime;
  const politics = sovereignContext?.politics;
  const mortgage = sovereignContext?.mortgage_anchoring;
  const budget = playbook?.budget_process;

  return (
    <Panel title={`已恢復顯示的財政與市場明細 · ${countryNames[country]}`}>
      <p className="mb-4 text-xs text-slate-500">
        已移除殖利率曲線與
        OIS；其餘舊版財政、稅制、債務、標售、政治與房貸內容已依修正後口徑恢復顯示。
      </p>
      <div className="space-y-4">
        {taxSystem &&
          (taxSystem.tax_to_gdp || taxSystem.revenue_mix?.length) && (
            <section className="rounded-lg border p-4">
              <h3 className="text-sm font-semibold text-slate-900">
                稅收／GDP 與稅收組成
              </h3>
              {taxSystem.headline && (
                <p className="mt-1 text-xs text-slate-600">
                  {taxSystem.headline}
                </p>
              )}
              {taxSystem.tax_to_gdp && (
                <p className="mt-2 text-sm">
                  總稅負／GDP：
                  <span className="font-mono font-semibold">
                    {taxSystem.tax_to_gdp.value}%
                  </span>{' '}
                  <span className="text-xs text-slate-500">
                    ({taxSystem.tax_to_gdp.year} ·{' '}
                    <Source
                      url={taxSystem.tax_to_gdp.source_url}
                      label={taxSystem.tax_to_gdp.source}
                    />
                    )
                  </span>
                </p>
              )}
              {taxSystem.revenue_mix && taxSystem.revenue_mix.length > 0 && (
                <div className="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                  {taxSystem.revenue_mix.map((item) => (
                    <div
                      key={item.label}
                      className="flex items-center justify-between rounded border bg-slate-50 px-3 py-2 text-xs"
                    >
                      <span className="text-slate-700">{item.label}</span>
                      <span className="font-mono font-semibold">
                        {item.share}%
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </section>
          )}

        {taxSystem &&
          (taxSystem.taxes?.length || taxSystem.reforms?.length) && (
            <section className="rounded-lg border p-4">
              <h3 className="text-sm font-semibold text-slate-900">
                主要稅制與稅改
              </h3>
              {taxSystem.taxes && taxSystem.taxes.length > 0 && (
                <div className="mt-3 grid gap-3 lg:grid-cols-2">
                  {taxSystem.taxes.map((t) => (
                    <div
                      key={`${t.category}-${t.headline_rate}`}
                      className="rounded border bg-slate-50 p-3 text-xs"
                    >
                      <div className="flex flex-wrap justify-between gap-2 font-semibold text-slate-900">
                        <span>{t.category}</span>
                        <span className="font-mono">{t.headline_rate}</span>
                      </div>
                      <p className="mt-1 text-slate-600">{t.base}</p>
                      {t.regional && (
                        <p className="mt-1 text-slate-500">{t.regional}</p>
                      )}
                      {t.source_url && (
                        <div className="mt-1">
                          <Source url={t.source_url} label="官方來源" />
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}
              {taxSystem.reforms && taxSystem.reforms.length > 0 && (
                <div className="mt-3 space-y-2">
                  <p className="text-xs font-semibold text-slate-700">
                    稅改動向
                  </p>
                  {taxSystem.reforms.map((r) => (
                    <div
                      key={`${r.date}-${r.title}`}
                      className="rounded border p-2.5 text-xs"
                    >
                      <div className="flex flex-wrap justify-between gap-2">
                        <span className="font-semibold">{r.title}</span>
                        <span className="text-slate-500">
                          {r.date} · {r.status}
                        </span>
                      </div>
                      <p className="mt-1 text-slate-600">{r.impact}</p>
                    </div>
                  ))}
                </div>
              )}
            </section>
          )}

        {regime && (
          <section className="rounded-lg border p-4">
            <h3 className="text-sm font-semibold text-slate-900">
              公債投資稅務（已依官方口徑修正）
            </h3>
            <dl className="mt-2 space-y-2 text-xs leading-5 text-slate-700">
              {regime.wht_exemption && (
                <div>
                  <dt className="font-semibold text-slate-900">利息預扣稅</dt>
                  <dd>{regime.wht_exemption}</dd>
                </div>
              )}
              {regime.capital_gains_regime && (
                <div>
                  <dt className="font-semibold text-slate-900">資本利得稅制</dt>
                  <dd>{regime.capital_gains_regime}</dd>
                </div>
              )}
              {regime.stamp_duty_transaction && (
                <div>
                  <dt className="font-semibold text-slate-900">
                    印花稅與交易稅
                  </dt>
                  <dd>{regime.stamp_duty_transaction}</dd>
                </div>
              )}
              {regime.desk_trading_implications && (
                <div>
                  <dt className="font-semibold text-slate-900">交易室影響</dt>
                  <dd>{regime.desk_trading_implications}</dd>
                </div>
              )}
            </dl>
          </section>
        )}

        {budget && (
          <section className="rounded-lg border p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-sm font-semibold text-slate-900">
                預算制度與時程：{budget.title}
              </h3>
              {budget.source_url && (
                <Source url={budget.source_url} label="官方程序來源" />
              )}
            </div>
            {budget.current_stage && (
              <p className="mt-1 text-xs text-slate-600">
                參考階段：{budget.current_stage}
              </p>
            )}
            {budget.steps && budget.steps.length > 0 && (
              <ol className="mt-3 grid gap-2 md:grid-cols-2">
                {budget.steps.map((s) => (
                  <li
                    key={s.step}
                    className="rounded border bg-slate-50 p-2.5 text-xs"
                  >
                    <p className="font-semibold text-slate-900">
                      {s.step}. {s.title}
                    </p>
                    <p className="mt-1 text-slate-600">
                      主辦：{s.owner} · 審查：{s.reviewer}
                    </p>
                    <p className="text-slate-500">時程：{s.timing}</p>
                  </li>
                ))}
              </ol>
            )}
          </section>
        )}

        {(debt || fiscal) && (
          <section className="rounded-lg border p-4">
            <h3 className="text-sm font-semibold text-slate-900">
              債務存量、赤字與利息概況
            </h3>
            <div className="mt-3 grid gap-3 lg:grid-cols-2">
              {debt && (
                <div className="rounded border bg-slate-50 p-3 text-xs">
                  <p className="font-semibold text-slate-900">
                    {debt.headline ?? '政府債務'}
                  </p>
                  <p className="mt-1 font-mono text-sm font-semibold">
                    {debt.amount} {debt.unit}
                    {debt.ratio_gdp != null ? ` (${debt.ratio_gdp}% GDP)` : ''}
                  </p>
                  {debt.reference_period && (
                    <p className="mt-1 text-slate-500">
                      口徑期間：{debt.reference_period}
                    </p>
                  )}
                  {debt.definition && (
                    <p className="mt-1 text-slate-600">{debt.definition}</p>
                  )}
                  {debt.trend && (
                    <p className="mt-1 text-slate-600">{debt.trend}</p>
                  )}
                  {debt.source_url && (
                    <div className="mt-1">
                      <Source url={debt.source_url} label="官方債務來源" />
                    </div>
                  )}
                </div>
              )}
              {fiscal && (
                <div className="rounded border bg-slate-50 p-3 text-xs">
                  <p className="font-semibold text-slate-900">
                    財政收支與利息 ({fiscal.period})
                  </p>
                  <div className="mt-2 grid grid-cols-2 gap-2 font-mono">
                    {fiscal.balance_pct_gdp != null && (
                      <div>財政餘額：{fiscal.balance_pct_gdp}% GDP</div>
                    )}
                    {fiscal.interest_pct_gdp != null && (
                      <div>利息／GDP：{fiscal.interest_pct_gdp}%</div>
                    )}
                    {fiscal.revenue_pct_gdp != null && (
                      <div>收入／GDP：{fiscal.revenue_pct_gdp}%</div>
                    )}
                    {fiscal.expenditure_pct_gdp != null && (
                      <div>支出／GDP：{fiscal.expenditure_pct_gdp}%</div>
                    )}
                    {interestDisplay && <div>利息金額：{interestDisplay}</div>}
                  </div>
                  {fiscal.note && (
                    <p className="mt-2 text-slate-600">{fiscal.note}</p>
                  )}
                  {fiscal.source_url && (
                    <div className="mt-1">
                      <Source
                        url={fiscal.source_url}
                        label={fiscal.source_name ?? '官方財政來源'}
                      />
                    </div>
                  )}
                </div>
              )}
            </div>
            {debt?.amount != null && (
              <div className="mt-3 rounded border border-cyan-200 bg-cyan-50 p-3 text-xs text-slate-700">
                <p className="font-semibold text-slate-900">
                  升息 25bp 債務敏感度（靜態全額重定價上限情境）
                </p>
                <p className="mt-1">
                  以債務存量 {debt.amount} {debt.unit ?? ''} × 0.25%
                  推算，全額重定價之年度利息上限變化約{' '}
                  <span className="font-mono font-semibold">
                    {(debt.amount * 0.0025).toLocaleString('zh-TW', {
                      maximumFractionDigits: 4,
                    })}{' '}
                    {debt.unit ?? ''}
                  </span>
                  （換算為基礎貨幣單位之靜態情境；實際首年影響視到期結構與固定／浮動比例而定，不採用未核實之固定首年重定價
                  proxy）。
                </p>
              </div>
            )}
          </section>
        )}

        {sovereignContext?.debt_auctions &&
          sovereignContext.debt_auctions.length > 0 && (
            <section className="rounded-lg border p-4">
              <h3 className="text-sm font-semibold text-slate-900">
                公債標售紀錄
              </h3>
              <div className="mt-3 overflow-x-auto">
                <table className="min-w-full text-left text-xs">
                  <thead className="bg-slate-50 text-slate-600">
                    <tr>
                      <th className="px-3 py-2">日期</th>
                      <th className="px-3 py-2">天期</th>
                      <th className="px-3 py-2">得標利率</th>
                      <th className="px-3 py-2">Tail (bp)</th>
                      <th className="px-3 py-2">BTC</th>
                      <th className="px-3 py-2">Dealer %</th>
                      <th className="px-3 py-2">市場反應</th>
                    </tr>
                  </thead>
                  <tbody>
                    {sovereignContext.debt_auctions.map((a) => (
                      <tr
                        key={`${a.date}-${a.tenor}`}
                        className="border-t font-mono"
                      >
                        <td className="px-3 py-2">{a.date}</td>
                        <td className="px-3 py-2">{a.tenor}</td>
                        <td className="px-3 py-2">{a.stop_yield ?? '—'}</td>
                        <td className="px-3 py-2">{a.tail_bp ?? '—'}</td>
                        <td className="px-3 py-2">{a.btc ?? '—'}</td>
                        <td className="px-3 py-2">{a.dealer_pct ?? '—'}</td>
                        <td className="px-3 py-2 font-sans">
                          {a.attitude ?? '—'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}

        {(politics ||
          sovereignContext?.political_parties?.length ||
          playbook?.political_calendar?.length) && (
          <section className="rounded-lg border p-4">
            <h3 className="text-sm font-semibold text-slate-900">
              政治制度、政黨偏好與投票時程
            </h3>
            {politics && (
              <div className="mt-2 space-y-1 text-xs leading-5 text-slate-700">
                {politics.system && (
                  <p>
                    <span className="font-semibold">政體：</span>
                    {politics.system}
                  </p>
                )}
                {politics.legislature && (
                  <p>
                    <span className="font-semibold">立法機構：</span>
                    {politics.legislature}
                  </p>
                )}
                {politics.government_status && (
                  <p>
                    <span className="font-semibold">執政狀態：</span>
                    {politics.government_status}
                  </p>
                )}
                {politics.next_vote && (
                  <p>
                    <span className="font-semibold">下次選舉／投票：</span>
                    {politics.next_vote}
                  </p>
                )}
                {politics.market_channel && (
                  <p>
                    <span className="font-semibold">利率傳導管道：</span>
                    {politics.market_channel}
                  </p>
                )}
                {politics.source_url && (
                  <div>
                    <Source url={politics.source_url} label="官方制度來源" />
                  </div>
                )}
              </div>
            )}
            {sovereignContext?.political_parties &&
              sovereignContext.political_parties.length > 0 && (
                <div className="mt-3 grid gap-3 lg:grid-cols-2">
                  {sovereignContext.political_parties.map((p) => (
                    <div
                      key={p.party}
                      className="rounded border bg-slate-50 p-3 text-xs"
                    >
                      <p className="font-semibold text-slate-900">{p.party}</p>
                      {p.fiscal_stance && (
                        <p className="mt-1 text-slate-600">
                          財政立場：{p.fiscal_stance}
                        </p>
                      )}
                      {p.rates_impact && (
                        <p className="mt-1 text-slate-600">
                          利率影響：{p.rates_impact}
                        </p>
                      )}
                    </div>
                  ))}
                </div>
              )}
            {playbook?.political_calendar &&
              playbook.political_calendar.length > 0 && (
                <div className="mt-3 space-y-2">
                  <p className="text-xs font-semibold text-slate-700">
                    政治與財政時程
                  </p>
                  {playbook.political_calendar.map((ev) => (
                    <div
                      key={`${ev.date}-${ev.title}`}
                      className="flex flex-wrap justify-between gap-2 rounded border p-2 text-xs"
                    >
                      <span>
                        <span className="font-mono font-semibold">
                          {ev.date}
                        </span>{' '}
                        · {ev.title}
                      </span>
                      <span className="text-slate-500">
                        {ev.market_channel}
                      </span>
                    </div>
                  ))}
                </div>
              )}
          </section>
        )}

        {mortgage && (
          <section className="rounded-lg border p-4">
            <h3 className="text-sm font-semibold text-slate-900">
              房貸利率錨與重定價機制
            </h3>
            <dl className="mt-2 space-y-1.5 text-xs leading-5 text-slate-700">
              {mortgage.benchmark_tenor && (
                <div>
                  <dt className="inline font-semibold">基準天期：</dt>
                  <dd className="inline">{mortgage.benchmark_tenor}</dd>
                </div>
              )}
              {mortgage.benchmark_product && (
                <div>
                  <dt className="inline font-semibold">定價錨：</dt>
                  <dd className="inline">{mortgage.benchmark_product}</dd>
                </div>
              )}
              {mortgage.current_average_rate && (
                <div>
                  <dt className="inline font-semibold">參考利率：</dt>
                  <dd className="inline font-mono">
                    {mortgage.current_average_rate}
                    {mortgage.fixed_rate_share_pct != null
                      ? `（固定利率占比 ${mortgage.fixed_rate_share_pct}%）`
                      : ''}
                  </dd>
                </div>
              )}
              {mortgage.refinance_cliff && (
                <div>
                  <dt className="inline font-semibold">重定價斷崖：</dt>
                  <dd className="inline">{mortgage.refinance_cliff}</dd>
                </div>
              )}
              {mortgage.transmission_channel && (
                <div>
                  <dt className="inline font-semibold">傳導管道：</dt>
                  <dd className="inline">{mortgage.transmission_channel}</dd>
                </div>
              )}
            </dl>
          </section>
        )}

        {(sovereignContext?.market_conventions_and_flows?.length ||
          sovereignContext?.trading_themes?.length) && (
          <section className="rounded-lg border p-4">
            <h3 className="text-sm font-semibold text-slate-900">
              市場慣例、資金流與交易主題
            </h3>
            {sovereignContext.market_conventions_and_flows &&
              sovereignContext.market_conventions_and_flows.length > 0 && (
                <div className="mt-3 grid gap-3 lg:grid-cols-2">
                  {sovereignContext.market_conventions_and_flows.map((flow) => (
                    <div
                      key={flow.name}
                      className="rounded border bg-slate-50 p-3 text-xs"
                    >
                      <p className="font-semibold text-slate-900">
                        {flow.name}
                      </p>
                      <p className="mt-1 leading-5 text-slate-600">
                        {flow.description}
                      </p>
                    </div>
                  ))}
                </div>
              )}
            {sovereignContext.trading_themes &&
              sovereignContext.trading_themes.length > 0 && (
                <div className="mt-3 grid gap-3 lg:grid-cols-2">
                  {sovereignContext.trading_themes.map((theme) => (
                    <div
                      key={theme.title}
                      className="rounded border p-3 text-xs"
                    >
                      <p className="font-semibold text-slate-900">
                        {theme.title}
                      </p>
                      <p className="mt-1 leading-5 text-slate-600">
                        {theme.narrative}
                      </p>
                      <p className="mt-1 leading-5 text-slate-700">
                        利率影響：{theme.rates_impact}
                      </p>
                    </div>
                  ))}
                </div>
              )}
          </section>
        )}
      </div>
    </Panel>
  );
}

function FiscalReview({
  country,
  data,
  sovereignContext,
  taxSystem,
  playbook,
}: {
  country: string;
  data: VerifiedFiscal;
  sovereignContext?: SovereignContextSnapshot;
  taxSystem?: TaxSystemMarket;
  playbook?: FiscalPlaybookMarket;
}) {
  const [section, setSection] = useState<
    'inventory' | 'metrics' | 'funding' | 'tax' | 'budget'
  >('funding');
  const market = data.markets[country];
  const labels = {
    partial: '部分已核實',
    pending: '待核實',
    analysis: '分析／情境',
    moved: '另頁已提供',
  };
  const statusTones = {
    partial: 'border-emerald-200 bg-emerald-50 text-emerald-800',
    pending: 'border-amber-200 bg-amber-50 text-amber-800',
    analysis: 'border-cyan-200 bg-cyan-50 text-cyan-800',
    moved: 'border-slate-200 bg-slate-50 text-slate-700',
  };
  const tabs = [
    ['metrics', '財政與債務數值'],
    ['funding', '發債與標售'],
    ['tax', '稅制與公債稅務'],
    ['budget', '預算制度'],
  ] as const;
  return (
    <div className="space-y-4" data-fiscal-country={country}>
      <Panel title={`${countryNames[country]} · 財政`}>
        <nav aria-label="財政核實內容" className="mt-4 flex flex-wrap gap-2">
          {tabs.map(([key, label]) => (
            <button
              key={key}
              type="button"
              className={`${button} ${section === key ? 'bg-cyan-100' : ''}`}
              aria-pressed={section === key}
              onClick={() => setSection(key)}
            >
              {label}
            </button>
          ))}
        </nav>
      </Panel>
      {section === 'metrics' && (
        <Panel title="已回查官方公告的財政與債務">
          <p className="mb-3 text-xs leading-5 text-slate-500">
            年度、季度與月度不拼接；實際值仍可能隨官方修訂。下列公告版本不是本次核對日期的即時行情。
          </p>
          <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
            {market.metrics.map((row) => (
              <article
                key={row.id}
                data-fiscal-metric={row.id}
                className="min-w-0 rounded-lg border p-4"
              >
                <p className="text-xs text-slate-500">
                  {row.period} ·{' '}
                  {row.kind === 'provisional' ? '官方初值' : '官方實際值'}
                </p>
                <h3 className="mt-1 text-sm font-semibold">{row.label}</h3>
                <p className="mt-2 font-mono text-xl font-semibold text-slate-950">
                  {row.value.toLocaleString('zh-TW', {
                    maximumFractionDigits: 3,
                  })}{' '}
                  <span className="text-sm font-normal">{row.unit}</span>
                </p>
                <p className="mt-2 text-xs leading-5 text-slate-600">
                  {row.scope}
                </p>
                <p className="mt-2 text-xs text-slate-500">
                  公告版本 {row.vintage}
                </p>
                <div className="mt-2 text-xs">
                  <Source url={row.source_url} label={row.source_name} />
                </div>
              </article>
            ))}
          </div>
        </Panel>
      )}
      {section === 'funding' && (
        <>
          <CountryBondSupply country={country} />
          <SovereignFundingPanel country={country} />
        </>
      )}
      {['funding', 'tax', 'budget'].includes(section) && (
        <Panel title={tabs.find(([key]) => key === section)?.[1] ?? ''}>
          <div className="grid gap-3 lg:grid-cols-2">
            {market.facts
              .filter((row) => row.section === section)
              .map((row) => (
                <article
                  key={row.title}
                  data-fiscal-status={row.status}
                  className="min-w-0 rounded-lg border p-4"
                >
                  <div className="flex flex-wrap justify-between gap-2">
                    <h3 className="text-sm font-semibold">{row.title}</h3>
                    <span
                      className={`rounded-full border px-2 py-1 text-xs ${row.status === 'verified' ? 'border-emerald-200 bg-emerald-50 text-emerald-800' : 'border-amber-200 bg-amber-50 text-amber-800'}`}
                    >
                      {row.status === 'verified'
                        ? '限定範圍已核實'
                        : '僅來源入口 · 待核實'}
                    </span>
                  </div>
                  <p className="mt-3 text-sm leading-6 text-slate-700">
                    {row.detail}
                  </p>
                  <p className="mt-2 text-xs leading-5 text-slate-500">
                    {row.period} · {row.scope}
                  </p>
                  <div className="mt-2 text-xs">
                    <Source url={row.source_url} label={row.source_name} />
                  </div>
                </article>
              ))}
          </div>
        </Panel>
      )}
      <button
        type="button"
        aria-pressed={section === 'inventory'}
        onClick={() =>
          setSection(section === 'inventory' ? 'funding' : 'inventory')
        }
        className="text-xs text-slate-500 underline-offset-2 hover:underline"
      >
        歷史資料索引
      </button>
      {section === 'inventory' && (
        <>
          <Panel title="舊版財政內容逐項清單">
            <p className="mb-3 text-xs leading-5 text-slate-600">
              財政歷史資料回查 {data.verified_at} · {data.methodology}
            </p>
            <div className="grid gap-3 lg:grid-cols-2">
              {data.legacy_inventory.map((row) => (
                <article key={row.title} className="rounded-lg border p-3">
                  <div className="flex flex-wrap justify-between gap-2">
                    <h3 className="text-sm font-semibold">{row.title}</h3>
                    <span
                      className={`rounded-full border px-2 py-1 text-xs ${statusTones[row.status]}`}
                    >
                      {labels[row.status]}
                    </span>
                  </div>
                  <p className="mt-2 text-sm leading-6 text-slate-600">
                    {row.detail}
                  </p>
                </article>
              ))}
            </div>
          </Panel>
          <RestoredFiscalDetails
            country={country}
            sovereignContext={sovereignContext}
            taxSystem={taxSystem}
            playbook={playbook}
          />
          <Panel title="本次修正的錯誤與口徑">
            <div className="space-y-3">
              {data.corrections.map((row) => (
                <article
                  key={row.title}
                  className="rounded-lg border border-amber-200 bg-amber-50 p-3"
                >
                  <h3 className="text-sm font-semibold">{row.title}</h3>
                  <p className="mt-1 text-sm leading-6">{row.detail}</p>
                  <div className="mt-2 text-xs">
                    <Source url={row.source_url} label={row.source_name} />
                  </div>
                </article>
              ))}
            </div>
          </Panel>
        </>
      )}
      <Panel title={`${countryNames[country]}仍待核實／未恢復的內容`}>
        <ul className="list-disc space-y-2 pl-5 text-sm leading-6 text-slate-600">
          {market.pending.map((reason) => (
            <li key={reason}>{reason}</li>
          ))}
        </ul>
      </Panel>
    </div>
  );
}

export function CountryRatesFiscal({
  country,
  ledger,
  reviewed,
  unavailable,
  sovereignContext,
  taxSystem,
  playbook,
}: {
  country: string;
  ledger: CountryLedgerHistory;
  reviewed: VerifiedFiscal;
  unavailable: string;
  sovereignContext?: SovereignContextSnapshot;
  taxSystem?: TaxSystemMarket;
  playbook?: FiscalPlaybookMarket;
}) {
  const [section, setSection] = useState<'review' | 'history' | 'framework'>(
    'review',
  );
  return (
    <div className="space-y-5">
      <nav
        aria-label="財政內容"
        className="inline-flex max-w-full gap-1 overflow-x-auto rounded-xl border bg-white p-1 shadow-sm"
      >
        <button
          type="button"
          aria-pressed={section === 'review'}
          className={`${button} shrink-0 ${section === 'review' ? 'bg-cyan-100' : 'border-transparent'}`}
          onClick={() => setSection('review')}
        >
          財政內容與核實
        </button>
        <button
          type="button"
          aria-pressed={section === 'history'}
          className={`${button} shrink-0 ${section === 'history' ? 'bg-cyan-100' : 'border-transparent'}`}
          onClick={() => setSection('history')}
        >
          官方歷史數據
        </button>
        <button
          type="button"
          aria-pressed={section === 'framework'}
          className={`${button} shrink-0 ${section === 'framework' ? 'bg-cyan-100' : 'border-transparent'}`}
          onClick={() => setSection('framework')}
        >
          了解分析框架
        </button>
      </nav>
      {section === 'review' ? (
        <FiscalReview
          key={country}
          country={country}
          data={reviewed}
          sovereignContext={sovereignContext}
          taxSystem={taxSystem}
          playbook={playbook}
        />
      ) : section === 'history' ? (
        <CountryLedgerHistoryPanel country={country} ledger={ledger} />
      ) : (
        <CountryLedgerFramework country={country} ledger={ledger} />
      )}
      <details className="desk-panel rounded-xl border bg-white p-4 text-sm shadow-sm">
        <summary className="cursor-pointer font-semibold text-slate-800">
          尚未接入的財政項目
        </summary>
        <div className="mt-3">
          <Missing reason={unavailable} />
        </div>
      </details>
    </div>
  );
}
