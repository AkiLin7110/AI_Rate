import { Missing, Panel, Source } from '../../shared/workspace-helpers';
import type {
  RegionalMarketSnapshot,
  RegionalSnapshotDetail,
} from '../workspace/workspace-types';
import type { RegionalReviewMarket } from '../workspace/workspace-types';
import { ReviewPending } from '../regions/reviewed-regional-data';
import {
  partyEvidenceLabel,
  partyValueLabel,
  verifiedPersonalParty,
} from '../regions/regional-party-data';

export function CurrentRegionalGovernance({
  review,
  selection,
  onShowAll,
}: {
  review?: RegionalReviewMarket;
  selection?: { name: string; codes: readonly string[] };
  onShowAll?: () => void;
}) {
  const allRows = review?.politics ?? [];
  const rows = selection
    ? allRows.filter((row) => selection.codes.includes(row.code))
    : allRows;
  return (
    <Panel
      title={
        selection
          ? `${selection.name} · 已核對首長`
          : '地方／成員國首長 · 本次核對版本'
      }
    >
      {selection && onShowAll && (
        <button
          type="button"
          className="mb-3 text-sm font-semibold text-cyan-800 underline"
          onClick={onShowAll}
        >
          顯示完整首長名冊
        </button>
      )}
      <p className="text-sm leading-6 text-slate-600">
        按政府、議會、政黨名冊及有日期的可信報導逐筆列出職位、姓名、政治身份與回查日期。首長身分不代表整個地區的政黨控制，議會組別、政治聯盟與選舉黨別亦不冒充個人黨籍；下方風險顏色仍依原制度與事件分級。
      </p>
      <p className="mt-3 text-xs text-slate-600">
        個人／聯任黨籍或無黨籍已核實 {rows.filter(verifiedPersonalParty).length}
        /{rows.length}{' '}
        筆；其餘分別標示僅有議會組別、聯盟或尚待核實，不視為同一種黨籍證據。
      </p>
      {rows.length ? (
        <div className="mt-4 max-h-[580px] overflow-auto">
          <table
            className="w-full min-w-[740px] text-left text-sm"
            aria-label="本次核對政治首長"
          >
            <thead className="sticky top-0 bg-slate-50 text-xs text-slate-600">
              <tr>
                <th className="px-4 py-3">地區</th>
                <th className="px-4 py-3">職位／姓名</th>
                <th className="px-4 py-3">首長黨籍／證據類別</th>
                <th className="px-4 py-3">期間與來源</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {rows.map((row) => (
                <tr key={row.code}>
                  <td className="px-4 py-3 font-semibold">{row.name}</td>
                  <td className="px-4 py-3">
                    <p>
                      {row.office} · {row.holder}
                    </p>
                    {row.scope && (
                      <p className="mt-1 text-xs text-slate-500">{row.scope}</p>
                    )}
                  </td>
                  <td className="px-4 py-3">
                    {row.party
                      ? `${partyValueLabel(row)}：${row.party}`
                      : '待逐筆核實'}
                    <p className="mt-1 text-xs text-slate-500">
                      {partyEvidenceLabel(row)}
                    </p>
                    {row.party_source_url && (
                      <div className="mt-1 text-xs">
                        <Source
                          url={row.party_source_url}
                          label="政治身份來源"
                        />
                      </div>
                    )}
                    {row.party_sources
                      ?.filter((source) => source.url !== row.party_source_url)
                      .map((source) => (
                        <div key={source.url} className="mt-1 text-xs">
                          <Source url={source.url} label={source.name} />
                        </div>
                      ))}
                  </td>
                  <td className="px-4 py-3 text-xs leading-5">
                    <p>
                      {row.period || '官方現任名冊'} · 回查 {row.checked_at}
                    </p>
                    <Source url={row.source_url} label={row.source_name} />
                    {row.note && (
                      <details className="mt-1 text-slate-500">
                        <summary className="cursor-pointer font-medium">
                          任期與來源備註
                        </summary>
                        <p className="mt-1">{row.note}</p>
                      </details>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <Missing
          reason={
            selection
              ? '尚無與此選區對應的已核實地方首長。'
              : '本次尚無可逐筆確認的最新首長資料。'
          }
        />
      )}
      <ReviewPending review={review} topic="politics" />
    </Panel>
  );
}

export function RegionalPoliticalSnapshot({
  snapshot,
}: {
  snapshot?: RegionalMarketSnapshot;
}) {
  const administration = snapshot?.administration;
  const rows = (administration?.regions ?? []).filter(
    (row): row is RegionalSnapshotDetail =>
      typeof row !== 'string' && Boolean(row.governing_party || row.opposition),
  );
  return (
    <Panel title="地方執政／反對黨 · 原始歷史快照">
      <p className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm leading-6 text-amber-950">
        僅恢復原記錄供回查，尚未逐區重新核實；不代表現任政府或最新選舉結果。
        原記錄日期：{administration?.politics_as_of || '未註明'}。
        舊版可能以州長、中央政府或策略主管機關代理地方執政；反對黨也不是完整名單。
      </p>
      <p className="mt-3 text-xs text-slate-500">{administration?.level}</p>
      {administration?.politics_source_url && (
        <div className="mt-3 text-xs">
          <Source
            url={administration.politics_source_url}
            label="原快照政治來源入口（非逐筆證據）"
          />
        </div>
      )}
      {rows.length ? (
        <div className="mt-4 overflow-x-auto">
          <table className="w-full min-w-[640px] text-left text-sm">
            <thead className="bg-slate-50 text-xs text-slate-600">
              <tr>
                <th className="px-4 py-3">行政／統計區</th>
                <th className="px-4 py-3">原記錄執政／代理標籤</th>
                <th className="px-4 py-3">原記錄反對黨</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {rows.map((row) => (
                <tr key={row.code}>
                  <td className="px-4 py-3 font-semibold">{row.name}</td>
                  <td className="px-4 py-3">{row.governing_party || '—'}</td>
                  <td className="px-4 py-3">{row.opposition || '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <Missing reason="原快照沒有可恢復的地方政治明細。" />
      )}
    </Panel>
  );
}
