import { Missing, Panel, Source } from '../../shared/workspace-helpers';
import type {
  RegionalReviewMarket,
  ReviewSource,
} from '../workspace/workspace-types';

export function ReviewEvidence({ source }: { source: ReviewSource }) {
  return (
    <div className="mt-3 space-y-1 text-xs leading-5 text-slate-500">
      <p>
        資料期：{source.period || '來源未列'}
        {source.published_at
          ? ` · 發布／更新：${source.published_at}`
          : ''} ·
        回查：
        {source.checked_at}
      </p>
      <Source url={source.source_url} label={source.source_name} />
      {source.note && (
        <details>
          <summary className="cursor-pointer font-medium">
            來源與口徑備註
          </summary>
          <p className="mt-1">{source.note}</p>
        </details>
      )}
    </div>
  );
}

export function ReviewedCompanies({
  review,
}: {
  review?: RegionalReviewMarket;
}) {
  const rows = review?.companies ?? [];
  return (
    <Panel title="代表公司 · 已核對營收明細">
      <p className="text-sm leading-6 text-slate-600">
        依公司官方財報原幣別與期間列示，涵蓋範圍以個別公司說明為準；這是代表公司清單，並非完整指數成分。
        合併營收包含跨國業務，不代表總部所在地 GDP 或產業增加值，不計算
        Revenue/GDP 貢獻。
      </p>
      {rows.length ? (
        <div className="mt-4 grid gap-4 lg:grid-cols-2">
          {rows.map((row) => (
            <article
              key={`${row.name}:${row.period}`}
              className="rounded-xl border p-4"
            >
              <h3 className="font-semibold text-slate-950">{row.name}</h3>
              <p className="mt-1 text-xs text-slate-500">
                總部／註冊地：{row.headquarters}
              </p>
              {row.headquarters_source_url && (
                <Source
                  url={row.headquarters_source_url}
                  label="總部／註冊地官方來源"
                />
              )}
              <p className="mt-3 font-mono text-xl font-semibold text-slate-950">
                {row.revenue.toLocaleString('en-US', {
                  maximumFractionDigits: 3,
                })}{' '}
                {row.currency} {row.unit}
              </p>
              <p className="mt-2 text-sm text-slate-700">
                {row.measure} · {row.scope}
              </p>
              <ReviewEvidence source={row} />
              {!!row.components?.length && (
                <details className="mt-3 rounded-lg border p-3 text-xs">
                  <summary className="cursor-pointer font-semibold">
                    分項營收（同期間、同單位）
                  </summary>
                  <table className="mt-2 w-full text-left">
                    <tbody>
                      {row.components.map((part) => (
                        <tr key={part.label} className="border-t">
                          <td className="py-2 pr-3">{part.label}</td>
                          <td className="py-2 text-right font-mono">
                            {part.value.toLocaleString('en-US', {
                              maximumFractionDigits: 3,
                            })}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </details>
              )}
            </article>
          ))}
        </div>
      ) : (
        <Missing reason="尚無可逐筆核對的公司營收資料。" />
      )}
      <ReviewPending review={review} topic="companies" />
    </Panel>
  );
}

export function ReviewedEconomics({
  review,
}: {
  review?: RegionalReviewMarket;
}) {
  return (
    <div className="space-y-4" aria-label="已核對區域經濟資料">
      <p className="rounded-lg border border-cyan-100 bg-cyan-50 p-3 text-sm leading-6 text-slate-700">
        下列為本次可取得並核對的發布版本。各指標保留各自的資料期、單位及地理分類；不與後方舊快照合併計算人口、GDP
        或薪資比率。
      </p>
      {(review?.economics ?? []).map((release) => (
        <Panel key={release.id} title={release.title}>
          <p className="text-sm leading-6 text-slate-600">{release.scope}</p>
          <p className="mt-1 text-xs text-slate-500">
            {release.geography} · {release.unit} · {release.rows.length} 筆
          </p>
          <ReviewEvidence source={release} />
          {!!release.missing_rows?.length && (
            <details className="mt-3 rounded-lg bg-amber-50 p-3 text-xs leading-5 text-amber-950">
              <summary className="cursor-pointer font-semibold">
                本版缺值 {release.missing_rows.length} 筆；不補零或混入其他年度
              </summary>
              <ul className="mt-2 max-h-64 list-disc overflow-auto pl-5">
                {release.missing_rows.map((row) => (
                  <li key={row.code}>
                    {row.name} ({row.code})：{row.reason}
                  </li>
                ))}
              </ul>
            </details>
          )}
          {release.rows.length ? (
            <details
              className="mt-4 rounded-lg border"
              open={release.rows.length <= 60}
            >
              <summary className="cursor-pointer px-4 py-3 text-sm font-semibold">
                查看全部 {release.rows.length} 筆數據
              </summary>
              <div className="max-h-[520px] overflow-auto border-t">
                <table
                  aria-label={`${release.title} · ${release.period}`}
                  className="w-full min-w-[420px] text-left text-sm"
                >
                  <thead className="sticky top-0 bg-slate-50 text-xs text-slate-600">
                    <tr>
                      <th className="px-4 py-3">區域／統計單位</th>
                      <th className="px-4 py-3 text-right">{release.unit}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {release.rows.map((row) => (
                      <tr key={row.code}>
                        <td className="px-4 py-3">
                          <span className="font-semibold">{row.name}</span>
                          <span className="ml-2 text-xs text-slate-400">
                            {row.code}
                          </span>
                          {row.status && (
                            <span className="ml-2 rounded bg-amber-50 px-1.5 py-0.5 text-xs text-amber-900">
                              來源旗標：{row.status}
                            </span>
                          )}
                        </td>
                        <td className="px-4 py-3 text-right font-mono">
                          {row.value.toLocaleString('en-US', {
                            maximumFractionDigits: 3,
                          })}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </details>
          ) : (
            <Missing reason="此發布版本未提供所選地區的可用數值；保留缺值紀錄與官方來源。" />
          )}
        </Panel>
      ))}
      {!review?.economics.length && (
        <Missing reason="尚無本次可逐筆核對的新區域數據；下方仍保留舊快照。" />
      )}
      <ReviewPending review={review} topic="economics" />
    </div>
  );
}

export function ReviewPending({
  review,
  topic,
}: {
  review?: RegionalReviewMarket;
  topic: RegionalReviewMarket['pending'][number]['topic'];
}) {
  const rows = review?.pending.filter((row) => row.topic === topic) ?? [];
  return rows.length ? (
    <div className="mt-4 space-y-2 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs leading-5 text-amber-950">
      <p className="font-semibold">本次回查仍有缺口</p>
      {rows.map((row) => (
        <div key={row.detail}>
          <p>{row.detail}</p>
          {row.source_url && <Source url={row.source_url} label="回查來源" />}
        </div>
      ))}
    </div>
  ) : null;
}
