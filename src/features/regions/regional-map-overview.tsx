import type {
  RegionalMapObservation,
  RegionalMapReview,
} from './regional-map-data';
import { partyEvidenceLabel, partyValueLabel } from './regional-party-data';

export type RegionalOverviewRow = {
  id: string;
  name: string;
  review: RegionalMapReview;
  outsideMap?: boolean;
};

function OverviewMetric({
  observations,
}: {
  observations: RegionalMapObservation[];
}) {
  if (!observations.length)
    return <span className="text-xs text-slate-500">待核實／未提供</span>;
  if (observations.length > 1)
    return (
      <div className="text-xs leading-5 text-slate-600">
        <p className="font-semibold">{observations.length} 個統計區分列</p>
        <p>
          資料期：
          {[...new Set(observations.map(({ release }) => release.period))].join(
            '、',
          )}
        </p>
        <p>選區後查看各區原值</p>
      </div>
    );
  const { row, release } = observations[0];
  return (
    <div className="space-y-1 text-xs leading-5">
      <a
        className="font-mono font-semibold text-cyan-800 underline"
        href={release.source_url}
        target="_blank"
        rel="noreferrer"
        aria-label={`${row.name} ${release.title} ${release.period} 來源`}
      >
        {row.value.toLocaleString('en-US', { maximumFractionDigits: 3 })}{' '}
        {release.unit}
      </a>
      <p className="text-slate-500">
        {release.title} · {release.period}
      </p>
      {row.status && <p className="text-amber-900">來源旗標：{row.status}</p>}
    </div>
  );
}

export function RegionalMapOverview({
  countryName,
  rows,
  onSelect,
}: {
  countryName: string;
  rows: RegionalOverviewRow[];
  onSelect: (id: string) => void;
}) {
  const outside = rows.filter((row) => row.outsideMap).length;
  return (
    <section
      aria-label="區域地圖概覽"
      className="min-w-0 space-y-3 rounded-xl border border-cyan-200 bg-cyan-50/40 p-4"
    >
      <div>
        <h3 className="text-lg font-semibold text-slate-950">
          {countryName} · 區域概覽
        </h3>
        <p className="mt-1 text-sm leading-6 text-slate-600">
          先比較各區資料，點選區域名稱或地圖即可查看完整明細；將選單切回「請選擇區域」可返回此概覽。
        </p>
        <p className="mt-1 text-xs text-slate-500">
          {rows.length - outside} 個地圖選區
          {outside ? `，另含 ${outside} 個未繪入地圖的地區` : ''}
          。各列保留原口徑與年份，跨統計區的資料分列查閱。
        </p>
      </div>
      <div className="max-h-[560px] overflow-auto rounded-lg border bg-white">
        <table
          aria-label="各區 GDP 薪資與政治概覽"
          className="w-full min-w-[880px] text-left text-sm"
        >
          <thead className="sticky top-0 bg-slate-50 text-xs text-slate-600">
            <tr>
              <th className="px-4 py-3">區域</th>
              <th className="px-4 py-3">GDP／GVA</th>
              <th className="px-4 py-3">薪資／工時報酬</th>
              <th className="px-4 py-3">已核對首長</th>
            </tr>
          </thead>
          <tbody className="divide-y">
            {rows.map((region) => (
              <tr key={region.id} className="align-top hover:bg-cyan-50/50">
                <td className="px-4 py-3">
                  <button
                    type="button"
                    className="text-left font-semibold text-cyan-800 underline focus-visible:outline-cyan-600"
                    aria-label={`查看 ${region.name} 區域明細`}
                    onClick={() => onSelect(region.id)}
                  >
                    {region.name}
                  </button>
                  {region.outsideMap && (
                    <p className="mt-1 text-xs text-amber-900">地圖範圍外</p>
                  )}
                </td>
                <td className="px-4 py-3">
                  <OverviewMetric observations={region.review.income} />
                </td>
                <td className="px-4 py-3">
                  <OverviewMetric observations={region.review.wages} />
                </td>
                <td className="px-4 py-3 text-xs leading-5">
                  {region.review.politics.length === 1 ? (
                    <>
                      <a
                        className="font-semibold text-cyan-800 underline"
                        href={region.review.politics[0].source_url}
                        target="_blank"
                        rel="noreferrer"
                      >
                        {region.review.politics[0].holder}
                      </a>
                      <p className="text-slate-500">
                        {region.review.politics[0].office}
                      </p>
                      <p className="text-slate-500">
                        {partyValueLabel(region.review.politics[0])}：
                        {region.review.politics[0].party || '待核實'}
                      </p>
                      <p className="text-slate-500">
                        {partyEvidenceLabel(region.review.politics[0])}
                      </p>
                    </>
                  ) : region.review.politics.length ? (
                    <p>
                      {region.review.politics.length} 個職位分列，選區後查看
                    </p>
                  ) : (
                    <span className="text-slate-500">無對應已核實首長</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
