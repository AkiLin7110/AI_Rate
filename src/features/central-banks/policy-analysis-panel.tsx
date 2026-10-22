import { useEffect, useState } from 'react';
import {
  Missing,
  Panel,
  Source,
  SourceLinks,
  button,
  scopes,
} from '../../shared/workspace-helpers';
import type { Workspace } from '../workspace/workspace-types';

const deskStanceLabels = {
  hawkish: '偏鷹',
  neutral: '中性',
  dovish: '偏鴿',
  unclassified: '未分類',
};

const deskStanceStyles = {
  hawkish: 'border-rose-200 bg-rose-50 text-rose-800',
  neutral: 'border-slate-200 bg-slate-50 text-slate-700',
  dovish: 'border-cyan-200 bg-cyan-50 text-cyan-800',
  unclassified: 'border-amber-200 bg-amber-50 text-amber-800',
};

const reactionLabels = {
  inflation: '通膨',
  growth: '成長',
  employment: '就業',
  wages: '薪資',
  policy: '政策溝通',
};

function CentralBankDeskAnalysis({
  data,
  country,
}: {
  data: Workspace;
  country: string;
}) {
  const bankCode = ['DE', 'FR', 'IT', 'ES'].includes(country) ? 'EA' : country;
  const analysis = data.central_bank_analysis;
  const bank = analysis?.banks[bankCode];
  const [scenario, setScenario] = useState('hawkish');
  if (!analysis || !bank) return null;
  const selectedScenario =
    bank.market_scenarios.find((row) => row.id === scenario) ??
    bank.market_scenarios[0];
  const stanceGroups = (
    ['hawkish', 'neutral', 'dovish', 'unclassified'] as const
  )
    .map((stance) => ({
      stance,
      rows: bank.officials.filter((row) => row.stance === stance),
    }))
    .filter((group) => group.rows.length > 0);
  const weightEntries = Object.entries(bank.reaction_function.weights) as Array<
    [keyof typeof reactionLabels, number]
  >;

  return (
    <div className="space-y-4">
      <div className="rounded-xl border border-violet-200 bg-violet-50 p-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <p className="text-xs font-semibold text-violet-800">
              恢復的交易台分析層 · 非央行官方分類／預測
            </p>
            <h3 className="mt-1 text-lg font-semibold text-slate-950">
              {bank.name} 央行光譜、反應函數與市場影響
            </h3>
            <p className="mt-2 max-w-4xl text-sm leading-6 text-slate-700">
              {analysis.classification_note}{' '}
              下列市場影響為條件式情境，必須配合實際資料意外與市場既有定價使用。
            </p>
          </div>
          <span className="rounded-full border border-violet-300 bg-white px-3 py-1 text-xs font-medium text-violet-800">
            Desk analysis · as-of {analysis.as_of}
          </span>
        </div>
      </div>

      <Panel title="央行官員立場光譜">
        <div className="mb-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
          <div className="rounded-lg border border-violet-200 bg-violet-50 p-3">
            <p className="text-xs font-semibold text-violet-700">
              加權光譜分數
            </p>
            <p className="mt-1 font-mono text-2xl font-semibold">
              {bank.stance_score > 0 ? '+' : ''}
              {bank.stance_score.toFixed(3)}
            </p>
            <p className="mt-1 text-xs text-slate-600">{bank.stance_label}</p>
          </div>
          {(['hawkish', 'neutral', 'dovish', 'unclassified'] as const).map(
            (stance) => (
              <div
                key={stance}
                className={`rounded-lg border p-3 ${deskStanceStyles[stance]}`}
              >
                <p className="text-xs font-semibold">
                  {deskStanceLabels[stance]}
                </p>
                <p className="mt-1 font-mono text-2xl font-semibold">
                  {bank.stance_counts[stance] ?? 0}
                </p>
                <p className="mt-1 text-xs">位委員</p>
              </div>
            ),
          )}
        </div>
        <div
          className={`grid gap-4 ${stanceGroups.length >= 3 ? 'xl:grid-cols-3' : 'xl:grid-cols-2'}`}
        >
          {stanceGroups.map(({ stance, rows }) => (
            <section
              key={stance}
              className={`rounded-xl border p-3 ${deskStanceStyles[stance]}`}
            >
              <div className="mb-3 flex items-center justify-between">
                <h4 className="text-sm font-semibold">
                  {deskStanceLabels[stance]}
                </h4>
                <span className="font-mono text-xs">{rows.length} 位</span>
              </div>
              <div className="space-y-2">
                {rows.map((official) => (
                  <article
                    key={official.id}
                    className="rounded-lg border bg-white p-3 text-slate-800"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <p className="text-sm font-semibold">{official.name}</p>
                        <p className="text-xs text-slate-500">
                          {official.role}
                        </p>
                      </div>
                      <span className="shrink-0 rounded-full border px-2 py-1 text-[10px]">
                        {official.voting ? '有投票權' : '無投票權'}
                      </span>
                    </div>
                    <p className="mt-2 text-xs leading-5 text-slate-600">
                      {official.signal}
                    </p>
                    <a
                      href={official.source_url}
                      target="_blank"
                      rel="noreferrer"
                      className="mt-2 inline-block text-xs text-blue-700"
                    >
                      證據日 {official.evidence_date} ↗
                    </a>
                  </article>
                ))}
              </div>
            </section>
          ))}
        </div>
      </Panel>

      <Panel title="預測性反應函數與市場影響">
        <div className="grid gap-4 xl:grid-cols-[1fr_1.35fr]">
          <section className="rounded-xl border bg-slate-50 p-4">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <p className="text-sm font-semibold">訊號權重</p>
                <p className="mt-1 text-xs text-slate-500">
                  當期主要定價錨：{bank.reaction_function.dominant_driver_label}
                </p>
              </div>
              <a
                href={bank.reaction_function.source_url}
                target="_blank"
                rel="noreferrer"
                className="text-xs text-blue-700"
              >
                官方原始資料頁 ↗
              </a>
            </div>
            <div className="mt-4 space-y-3">
              {weightEntries.map(([key, value]) => (
                <div key={key}>
                  <div className="mb-1 flex items-center justify-between text-xs">
                    <span
                      className={
                        key === bank.reaction_function.dominant_driver
                          ? 'font-semibold text-violet-800'
                          : 'text-slate-600'
                      }
                    >
                      {reactionLabels[key]}
                    </span>
                    <span className="font-mono font-semibold">{value}%</span>
                  </div>
                  <div className="h-2 overflow-hidden rounded-full bg-white ring-1 ring-slate-200">
                    <div
                      className={`h-full rounded-full ${key === bank.reaction_function.dominant_driver ? 'bg-violet-600' : 'bg-slate-400'}`}
                      style={{ width: `${Math.min(Math.max(value, 0), 100)}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
            <p className="mt-4 rounded-lg border bg-white p-3 text-xs leading-5 text-slate-600">
              {bank.reaction_function.methodology}
            </p>
          </section>

          <section className="rounded-xl border bg-white p-4">
            <p className="text-sm font-semibold">條件式市場影響</p>
            <div className="mt-3 flex flex-wrap gap-2">
              {bank.market_scenarios.map((row) => (
                <button
                  key={row.id}
                  type="button"
                  className={`${button} ${scenario === row.id ? 'border-violet-700 bg-violet-700 text-white hover:bg-violet-800' : ''}`}
                  onClick={() => setScenario(row.id)}
                >
                  {row.title}
                </button>
              ))}
            </div>
            {selectedScenario && (
              <div className="mt-4 space-y-3">
                <div className="rounded-lg border border-amber-200 bg-amber-50 p-3">
                  <p className="text-xs font-semibold text-amber-900">
                    觸發條件
                  </p>
                  <p className="mt-1 text-sm leading-6 text-slate-700">
                    {selectedScenario.trigger}
                  </p>
                </div>
                <div className="grid gap-3 sm:grid-cols-2">
                  {[
                    ['政策路徑', selectedScenario.policy_path],
                    ['短端', selectedScenario.front_end],
                    ['長端', selectedScenario.long_end],
                    ['曲線', selectedScenario.curve],
                    ['匯率', selectedScenario.fx],
                  ].map(([label, value]) => (
                    <div
                      key={label}
                      className="rounded-lg border bg-slate-50 p-3"
                    >
                      <p className="text-xs font-semibold text-slate-500">
                        {label}
                      </p>
                      <p className="mt-1 text-xs leading-5 text-slate-700">
                        {value}
                      </p>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </section>
        </div>
        <details
          className="mt-4 rounded-lg border border-cyan-200 bg-cyan-50 p-3 text-sm"
          open
        >
          <summary className="cursor-pointer font-semibold text-cyan-950">
            判斷邏輯
          </summary>
          <ol className="mt-3 grid gap-3 md:grid-cols-2">
            <li className="rounded-lg bg-white p-3">
              <span className="font-semibold">1. 光譜：</span>
              <span className="text-xs leading-5 text-slate-600">
                {analysis.logic.stance_score}
              </span>
            </li>
            <li className="rounded-lg bg-white p-3">
              <span className="font-semibold">2. 權重：</span>
              <span className="text-xs leading-5 text-slate-600">
                {analysis.logic.reaction_weights}
              </span>
            </li>
            <li className="rounded-lg bg-white p-3">
              <span className="font-semibold">3. 傳導：</span>
              <span className="text-xs leading-5 text-slate-600">
                {analysis.logic.impact_order}
              </span>
            </li>
            <li className="rounded-lg bg-white p-3">
              <span className="font-semibold">4. 防呆：</span>
              <span className="text-xs leading-5 text-slate-600">
                {analysis.logic.guardrail}
              </span>
            </li>
          </ol>
        </details>
      </Panel>
    </div>
  );
}

function CentralBankVerifiedFramework({
  data,
  country,
}: {
  data: Workspace;
  country: string;
}) {
  const bankCode = ['DE', 'FR', 'IT', 'ES'].includes(country) ? 'EA' : country;
  const reviewed = data.central_bank_frameworks;
  const bank = reviewed.banks[bankCode];
  const overlay = reviewed.national_overlays[country];
  if (!bank) return null;
  return (
    <div className="space-y-4">
      <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <p className="text-xs font-semibold text-emerald-800">
              原央行工作區 · 官方內容重新核實
            </p>
            <h3 className="mt-1 text-lg font-semibold text-slate-900">
              {bank.name}
            </h3>
            <p className="mt-2 max-w-4xl text-sm leading-6 text-slate-700">
              {reviewed.methodology}
            </p>
          </div>
          <span className="rounded-full border border-emerald-300 bg-white px-3 py-1 text-xs font-medium text-emerald-800">
            核實完成 · {reviewed.verified_at}
          </span>
        </div>
      </div>

      {overlay && (
        <article className="rounded-xl border border-cyan-200 bg-cyan-50 p-4">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <p className="text-xs text-cyan-800">{overlay.institution}</p>
              <h3 className="mt-1 font-semibold">
                {overlay.official} · {overlay.name}央行總裁
              </h3>
            </div>
            <span className="rounded-full bg-white px-2.5 py-1 text-xs text-cyan-900">
              2026-10 {overlay.october_2026_vote}
            </span>
          </div>
          <p className="mt-2 text-sm leading-6 text-slate-700">
            {overlay.role}
          </p>
          <SourceLinks sources={reviewed.national_overlay_sources} />
        </article>
      )}

      <div className="grid gap-4 xl:grid-cols-2">
        {[bank.mandate, bank.governance].map((section) => (
          <article
            key={section.title}
            className="rounded-xl border bg-white p-4 shadow-sm"
          >
            <div className="flex items-center justify-between gap-3">
              <h3 className="font-semibold">{section.title}</h3>
              <span className="rounded-full bg-emerald-50 px-2 py-1 text-xs text-emerald-800">
                官方已核實
              </span>
            </div>
            <p className="mt-3 text-sm leading-6 text-slate-700">
              {section.summary}
            </p>
            {'meeting_cycle' in section &&
              typeof section.meeting_cycle === 'string' && (
                <p className="mt-2 text-xs text-slate-500">
                  {section.meeting_cycle}
                </p>
              )}
            <a
              href={section.source_url}
              target="_blank"
              rel="noreferrer"
              className="mt-3 inline-block text-xs text-blue-700"
            >
              {section.source_name} ↗
            </a>
          </article>
        ))}
      </div>

      <article className="rounded-xl border bg-white p-4 shadow-sm">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h3 className="font-semibold">{bank.operations.title}</h3>
            <p className="mt-1 text-sm text-slate-600">
              {bank.operations.supply_model}
            </p>
          </div>
          <span className="rounded-full bg-emerald-50 px-2 py-1 text-xs text-emerald-800">
            官方已核實
          </span>
        </div>
        <div className="mt-4 grid gap-3 md:grid-cols-2">
          <div className="rounded-lg border bg-slate-50 p-3">
            <p className="text-xs font-semibold text-slate-500">政策錨</p>
            <p className="mt-1 text-sm font-medium">{bank.operations.anchor}</p>
          </div>
          <div className="rounded-lg border bg-slate-50 p-3">
            <p className="text-xs font-semibold text-slate-500">市場基準</p>
            <p className="mt-1 text-sm font-medium">
              {bank.operations.benchmark}
            </p>
          </div>
        </div>
        <div className="mt-3 grid gap-3 md:grid-cols-2">
          {bank.operations.tools.map((tool) => (
            <div key={tool.name} className="rounded-lg border p-3">
              <p className="text-sm font-semibold">{tool.name}</p>
              <p className="mt-1 text-xs leading-5 text-slate-600">
                {tool.role}
              </p>
            </div>
          ))}
        </div>
        <SourceLinks sources={bank.operations.sources} />
      </article>

      <article className="rounded-xl border bg-white p-4 shadow-sm">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h3 className="font-semibold">{bank.balance_sheet.title}</h3>
            <p className="mt-1 max-w-4xl text-sm leading-6 text-slate-700">
              {bank.balance_sheet.status}
            </p>
          </div>
          <span className="rounded-full bg-emerald-50 px-2 py-1 text-xs text-emerald-800">
            官方已核實
          </span>
        </div>
        <ol className="mt-4 grid gap-3 md:grid-cols-2">
          {bank.balance_sheet.milestones.map((row) => (
            <li key={row.date} className="rounded-lg border p-3">
              <p className="font-mono text-xs text-slate-500">{row.date}</p>
              <p className="mt-1 text-sm leading-6">{row.event}</p>
            </li>
          ))}
        </ol>
        <SourceLinks sources={bank.balance_sheet.sources} />
      </article>

      <details className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm">
        <summary className="cursor-pointer font-semibold text-amber-950">
          官方事實層的排除項目（{reviewed.excluded_claims.length}）
        </summary>
        <p className="mt-2 text-xs leading-5 text-amber-900">
          其中「鷹鴿立場光譜」與「預測性反應函數與市場影響」已在上方以交易台分析層恢復；它們仍不會被標成央行官方事實。
        </p>
        <div className="mt-3 grid gap-2 md:grid-cols-3">
          {reviewed.excluded_claims.map((row) => (
            <div
              key={row.title}
              className="rounded-lg border border-amber-200 bg-white p-3"
            >
              <p className="font-semibold">{row.title}</p>
              <p className="mt-1 text-xs leading-5 text-slate-600">
                {row.reason}
              </p>
            </div>
          ))}
        </div>
      </details>
    </div>
  );
}

export function Communications({
  data,
  country,
}: {
  data: Workspace;
  country: string;
}) {
  const [page, setPage] = useState(0);
  useEffect(
    () =>
      queueMicrotask(() => {
        setPage(0);
      }),
    [country],
  );
  const bankCountry = ['DE', 'FR', 'IT', 'ES'].includes(country)
    ? 'EA'
    : country;
  const rows = data.communications.filter((r) => r.country === bankCountry);
  const visible = rows.slice(page * 20, page * 20 + 20);
  return (
    <div className="space-y-4">
      <CentralBankDeskAnalysis data={data} country={country} />
      <CentralBankVerifiedFramework data={data} country={country} />
      <Panel title="央行決議、投票與官方發言">
        {bankCountry !== country && (
          <p className="mb-3 rounded border bg-cyan-50 p-3 text-sm">
            ECB 歐元區共通政策；下方原始資料歸屬 EA，不推定為本國官員立場。
          </p>
        )}
        <p className="mb-3 text-xs text-slate-500">
          只展示所列核對範圍；文件身分、頁面介紹與會議投票不能證明目前鷹鴿立場。日期依原證據範圍呈現。
        </p>
        <details className="mb-4 rounded-lg border p-3 text-sm">
          <summary className="cursor-pointer font-semibold">
            官方名單：姓名與職稱（
            {
              (data.officials ?? []).filter((r) => r.country === bankCountry)
                .length
            }{' '}
            位）
          </summary>
          <p className="my-2 text-xs text-slate-500">
            僅核對名單身分；不代表個人發言、訊號或鷹鴿立場已核實。
          </p>
          <div className="grid gap-2 md:grid-cols-2">
            {(data.officials ?? [])
              .filter((r) => r.country === bankCountry)
              .map((r) => (
                <article key={r.speaker} className="rounded border p-3">
                  <p>
                    {r.speaker} · {r.role}
                  </p>
                  <p className="text-xs">
                    官方姓名與職稱已核對 · 核對 {r.verified_at}
                  </p>
                  <Source url={r.source_url} />
                </article>
              ))}
          </div>
        </details>
        {visible.map((r) => (
          <article key={r.id} className="mb-3 rounded-lg border p-3 text-sm">
            <p className="font-semibold">
              {r.speaker} · {r.title}
            </p>
            <p className="my-1 text-xs text-slate-500">
              {r.date} {r.date_scope} · 核對 {r.verified_at}
            </p>
            <p className="mb-2 text-xs text-emerald-800">
              {scopes[r.verification_scope] ?? r.verification_scope}
            </p>
            <p className="whitespace-pre-wrap leading-relaxed">{r.summary}</p>
            {r.original_excerpt && r.original_excerpt !== r.summary && (
              <blockquote className="my-2 border-l-2 pl-3">
                {r.original_excerpt}
              </blockquote>
            )}
            <p className="text-xs">{r.source_section}</p>
            <Source url={r.source_url} />
          </article>
        ))}
        {!rows.length && (
          <Missing reason="此國家尚無完成上述範圍核對的央行資料。" />
        )}
        <div className="flex items-center gap-3">
          <button
            className={button}
            disabled={!page}
            onClick={() => setPage(page - 1)}
          >
            上一頁
          </button>
          <span className="text-xs">
            {rows.length} 筆 · 第 {page + 1} 頁
          </span>
          <button
            className={button}
            disabled={(page + 1) * 20 >= rows.length}
            onClick={() => setPage(page + 1)}
          >
            下一頁
          </button>
        </div>
      </Panel>
    </div>
  );
}
