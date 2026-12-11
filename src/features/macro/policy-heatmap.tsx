import { useState } from 'react';
import { PolicyHistoryHeatmap } from './policy-history-heatmap';
import { countryNames, Source } from '../../shared/workspace-helpers';
import {
  classifyCurrentRegime,
  policyCategoryGapReason,
  taipeiSnapshotDate,
  type MacroGuideSeries,
} from './regime-classifier';

import { policyOutlook, policySignalStyles } from './policy-signals';

export { policyOutlook, policySignalStyles } from './policy-signals';

const evidenceCategories = [
  'inflation',
  'growth',
  'employment',
  'wages',
  'surveys',
];

export function MacroPolicyHeatmap({
  countries,
  series,
  categories,
  asOf,
  onOpenCategory,
  defaultView = 'year',
}: {
  countries: string[];
  series: MacroGuideSeries[];
  categories: Record<string, string>;
  asOf: string;
  onOpenCategory: (country: string, category: string) => void;
  defaultView?: 'year' | 'latest';
}) {
  const [view, setView] = useState(defaultView);
  const rows = countries.map((country) => {
    const regime = classifyCurrentRegime(country, series, asOf);
    const countrySeries = series.filter((s) => s.country === country);
    const missingReason = (category: string) =>
      policyCategoryGapReason(category, countrySeries, asOf);
    const reasons = regime
      ? regime.evidence
          .slice(0, 2)
          .filter((evidence) => evidence.policySignal === 'unavailable')
          .map((evidence) => `${evidence.label}：${evidence.unavailableReason}`)
      : ['inflation', 'growth'].map(
          (category) =>
            `${categories[category] ?? category}：${missingReason(category)}`,
        );
    return {
      country,
      regime,
      outlook: policyOutlook(regime),
      reasons,
      missingReason,
    };
  });
  return (
    <section aria-label="政策環境 Heatmap" className="min-w-0 space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="text-lg font-bold text-slate-900">
            {view === 'year'
              ? 'Heatmap · 過去12個月'
              : 'Heatmap · 政策環境總覽'}
          </h3>
          <p className="mt-1 text-sm text-slate-600">
            {view === 'year'
              ? '比較各國一年來的通膨、需求與政策壓力變化。'
              : '一眼比較：目前資料更支持緊縮，還是提供寬鬆空間？'}
          </p>
        </div>
        <p className="text-xs text-slate-500">
          資料快照 {taipeiSnapshotDate(asOf) ?? '日期待確認'}
        </p>
      </div>
      <fieldset
        aria-label="Heatmap 顯示方式"
        className="min-w-0 inline-flex gap-1 rounded-xl bg-slate-100 p-1"
      >
        {(
          [
            ['year', '過去12個月'],
            ['latest', '最新總覽'],
          ] as const
        ).map(([key, label]) => (
          <button
            type="button"
            key={key}
            aria-pressed={view === key}
            onClick={() => setView(key)}
            className={`rounded-lg px-4 py-2 text-xs font-semibold transition-colors focus-visible:outline-2 focus-visible:outline-cyan-600 ${view === key ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-500 hover:text-slate-900'}`}
          >
            {label}
          </button>
        ))}
      </fieldset>
      <div aria-label="Heatmap 圖例" className="flex flex-wrap gap-2">
        {Object.entries(policySignalStyles).map(([key, style]) => (
          <span
            key={key}
            className={`rounded-md border px-2.5 py-1 text-xs font-semibold ${style.tone}`}
          >
            {style.label}
          </span>
        ))}
      </div>
      {view === 'year' ? (
        <PolicyHistoryHeatmap
          countries={countries}
          series={series}
          asOf={asOf}
          onOpenCategory={onOpenCategory}
        />
      ) : (
        <>
          <p className="text-xs leading-5 text-slate-500">
            綜合判讀以通膨與實質成長的組合為主，搭配就業、薪資與調查確認；不將各格等權加總。點選色塊可查看該類原始資料。
          </p>
          <div className="overflow-x-auto rounded-2xl border border-slate-200 bg-white shadow-sm">
            <table className="w-full min-w-[1080px] table-fixed border-separate border-spacing-0 text-left text-xs">
              <caption className="sr-only">
                各國政策環境與分類訊號；紅色偏緊縮、綠色偏寬鬆，灰色資料不足或中性。
              </caption>
              <colgroup>
                <col className="w-24" />
                <col span={Object.keys(categories).length + 1} />
              </colgroup>
              <thead className="bg-slate-50 text-slate-600">
                <tr>
                  <th
                    scope="col"
                    className="sticky left-0 z-10 bg-slate-50 p-3"
                  >
                    國家／地區
                  </th>
                  <th scope="col" className="p-3 font-semibold">
                    綜合判讀
                  </th>
                  {Object.entries(categories).map(([key, label]) => (
                    <th key={key} scope="col" className="p-3">
                      {label}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map(
                  ({ country, regime, outlook, reasons, missingReason }) => (
                    <tr key={country} data-policy-country={country}>
                      <th
                        scope="row"
                        className="sticky left-0 z-10 border-t border-slate-200 bg-white p-3 align-top"
                      >
                        <span className="block text-sm text-slate-900">
                          {countryNames[country] ?? country}
                        </span>
                        <span className="mt-1 block font-normal text-slate-500">
                          {country}
                        </span>
                        {['DE', 'FR', 'IT', 'ES'].includes(country) && (
                          <span className="mt-2 block font-normal leading-5 text-slate-500">
                            本國環境
                            <br />
                            政策由 ECB 決定
                          </span>
                        )}
                      </th>
                      <td
                        aria-label={`${countryNames[country] ?? country}綜合判讀：${policySignalStyles[outlook].label}`}
                        className="border-t border-slate-200 p-1.5 align-top"
                      >
                        <div
                          data-policy-cell="outlook"
                          title={[regime?.name, ...reasons]
                            .filter(Boolean)
                            .join(' · ')}
                          className={`grid h-52 grid-rows-[24px_28px_32px_minmax(0,1fr)_32px] gap-y-1 overflow-hidden rounded-xl border p-3 ${policySignalStyles[outlook].tone}`}
                        >
                          <p className="w-fit max-w-full truncate rounded-md bg-white/60 px-2 py-0.5 text-[11px] font-bold">
                            {policySignalStyles[outlook].label}
                          </p>
                          <p className="row-span-2 line-clamp-3 self-start text-sm font-semibold leading-5">
                            {regime?.shortName ?? '尚無可用的近期證據'}
                          </p>
                          <div className="min-h-0">
                            {outlook === 'unavailable' && (
                              <p
                                className="line-clamp-3 text-[10px] leading-4"
                                data-policy-unavailable-reason
                              >
                                {reasons.join('；')}
                              </p>
                            )}
                          </div>
                          <p className="flex items-center border-t border-current/10 text-[11px]">
                            判讀信心：
                            {outlook === 'unavailable'
                              ? '低'
                              : regime?.confidence}
                          </p>
                        </div>
                      </td>
                      {Object.keys(categories).map((category) => {
                        const evidence =
                          regime?.evidence[
                            evidenceCategories.indexOf(category)
                          ];
                        const context = !evidenceCategories.includes(category);
                        const count = series.filter(
                          (s) =>
                            s.country === country &&
                            s.category === category &&
                            s.status === 'verified' &&
                            typeof s.value === 'number' &&
                            Number.isFinite(s.value),
                        ).length;
                        const signal = evidence?.policySignal ?? 'unavailable';
                        const style = policySignalStyles[signal];
                        return (
                          <td
                            key={category}
                            className="border-t border-slate-200 p-1.5 align-top"
                          >
                            <button
                              type="button"
                              onClick={() => onOpenCategory(country, category)}
                              aria-label={`查看${countryNames[country] ?? country}${categories[category]}資料`}
                              title={
                                evidence
                                  ? [
                                      evidence.indicator,
                                      evidence.value,
                                      evidence.period,
                                      evidence.reading,
                                      evidence.unavailableReason,
                                      evidence.statusNote,
                                    ]
                                      .filter(Boolean)
                                      .join(' · ')
                                  : context
                                    ? '保留原始口徑，不合成方向'
                                    : missingReason(category)
                              }
                              data-policy-cell={category}
                              className={`grid h-52 w-full grid-rows-[24px_28px_32px_minmax(0,1fr)_32px] gap-y-1 overflow-hidden rounded-xl border p-3 text-left transition-[box-shadow,filter] hover:shadow-md hover:brightness-[0.98] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cyan-600 ${context ? 'border-slate-200 bg-slate-50/50 text-slate-600' : style.tone}`}
                            >
                              <span className="w-fit max-w-full truncate rounded-md bg-white/60 px-2 py-0.5 text-[11px] font-bold">
                                {context ? '背景參考' : style.label}
                              </span>
                              <span className="block truncate font-mono text-2xl font-semibold leading-7 tracking-tight tabular-nums">
                                {context ? (
                                  <>
                                    {count}
                                    <span className="ml-1 font-sans text-[10px] font-normal tracking-normal">
                                      項已核實
                                    </span>
                                  </>
                                ) : (
                                  (evidence?.value ?? '缺值')
                                )}
                              </span>
                              <span className="line-clamp-2 self-start text-[11px] leading-4">
                                {context
                                  ? '保留原始口徑，不合成方向'
                                  : (evidence?.indicator ?? '尚無可用主序列')}
                              </span>
                              <span className="line-clamp-3 self-start text-[10px] leading-[14px] opacity-70">
                                {evidence?.period ??
                                  (context ? '點選查看來源與統計口徑' : '—')}
                              </span>
                              <span className="min-h-0 border-t border-current/10 pt-1">
                                {!context && signal === 'unavailable' ? (
                                  <span
                                    className="line-clamp-2 text-[10px] leading-[14px]"
                                    data-policy-unavailable-reason
                                  >
                                    {evidence?.unavailableReason ??
                                      missingReason(category)}
                                  </span>
                                ) : evidence?.statusNote ? (
                                  <span className="line-clamp-2 text-[10px] leading-[14px]">
                                    {evidence.statusNote}
                                  </span>
                                ) : null}
                              </span>
                            </button>
                          </td>
                        );
                      })}
                    </tr>
                  ),
                )}
              </tbody>
            </table>
          </div>
          {rows.length === 0 && (
            <p className="py-4 text-sm text-slate-500">尚無可用國家資料。</p>
          )}
          {rows.length === 1 && rows[0].regime && (
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 text-sm leading-6">
              <p className="font-semibold text-slate-900">判讀依據</p>
              <p className="mt-1 text-slate-700">{rows[0].regime.summary}</p>
              <p className="mt-1 text-slate-600">{rows[0].regime.policyRead}</p>
              <div className="mt-3 grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
                {rows[0].regime.evidence.map((evidence) => (
                  <div
                    key={evidence.label}
                    className="rounded-lg border border-slate-200 bg-white p-3 text-xs"
                  >
                    <p className="font-semibold">
                      {evidence.label} · {evidence.reading}
                    </p>
                    {evidence.sourceUrl && <Source url={evidence.sourceUrl} />}
                  </div>
                ))}
              </div>
              {rows[0].regime.limitations.length > 0 && (
                <p className="mt-3 text-xs text-amber-800">
                  待確認：{rows[0].regime.limitations.join(' ')}
                </p>
              )}
            </div>
          )}
        </>
      )}
      <details className="rounded-lg border border-slate-200 p-3 text-xs leading-6 text-slate-600">
        <summary className="cursor-pointer font-semibold">如何判讀色塊</summary>
        <p className="mt-2">
          先選近期已核實且可判讀的資料；同類候選優先較新統計期間，同期沿用既有指標優先順序。通膨優先可用核心
          PCE／CPI／HICP，核心不可用時採整體消費者通膨；各序列保留自身歷史與來源，不混接。高於
          2.5% 且回落時標示分歧，高於門檻且未回落則偏緊縮。實質 GDP
          非正成長偏寬鬆，有韌性則寬鬆急迫性較低。失業率上升、薪資降溫偏寬鬆；反向偏緊縮。調查將景氣與通膨預期分開確認，景氣偏弱但預期上升時標示分歧。
        </p>
        <p>
          沿用環境分類門檻：GDP 季增 ≥0.5%／月增 ≥0.3% 視為有韌性，SAAR
          先換算單季；通膨與薪資近 2–3 個連續期變化超過 ±0.15pp、失業率超過
          ±0.10pp 才算上／下行。PMI／ISM 以 50、淨差額以 0 為分界，ifo
          看自身趨勢。
        </p>
        <p>
          年度／YTD、過舊（月資料超過 4 個月、季資料超過 6
          個月）、未來期間、缺值及未核實資料不提供方向。缺少通膨或實質成長的近期證據時，綜合判讀顯示資料不足。其他數據保留為背景參考。此為工作台條件式判讀，色塊表示政策壓力方向。
        </p>
      </details>
    </section>
  );
}
