import { Source, button } from '../../shared/workspace-helpers';
import { ReviewEvidence } from './reviewed-regional-data';
import { partyEvidenceLabel, partyValueLabel } from './regional-party-data';
import type {
  RegionalMapObservation,
  RegionalMapReview,
} from './regional-map-data';

function EconomicObservations({
  observations,
  empty,
}: {
  observations: RegionalMapObservation[];
  empty: string;
}) {
  return observations.length ? (
    <div className="space-y-3">
      {observations.map(({ row, release, missingPeriods }) => (
        <article
          key={`${release.id}:${row.code}`}
          className="rounded-lg border bg-white p-3"
        >
          <p className="text-sm font-semibold text-slate-900">
            {row.name}{' '}
            <span className="font-mono text-xs text-slate-400">{row.code}</span>
          </p>
          <p className="mt-1 text-xs text-slate-600">{release.title}</p>
          <p className="mt-2 font-mono text-lg font-semibold text-slate-950">
            {row.value.toLocaleString('en-US', { maximumFractionDigits: 3 })}{' '}
            <span className="text-xs font-normal">{release.unit}</span>
          </p>
          {row.status && (
            <p className="mt-1 text-xs text-amber-900">
              來源旗標：{row.status}
            </p>
          )}
          {!!missingPeriods.length && (
            <p className="mt-2 text-xs text-amber-900">
              來源 {missingPeriods.join('、')} 版未提供此區數值，顯示最新可用{' '}
              {release.period} 已核對值。
            </p>
          )}
          <p className="mt-2 text-xs leading-5 text-slate-600">
            {release.scope}
          </p>
          <ReviewEvidence source={release} />
        </article>
      ))}
    </div>
  ) : (
    <p className="rounded-lg bg-slate-50 p-3 text-xs leading-5 text-slate-600">
      {empty}
    </p>
  );
}

export function RegionalMapDetails({
  title,
  review,
  scopeNote,
  outsideMap,
  onOpenPolitics,
}: {
  title: string;
  review: RegionalMapReview;
  scopeNote?: string;
  outsideMap?: boolean;
  onOpenPolitics?: () => void;
}) {
  return (
    <section
      aria-label="所選區域核實資料"
      className="space-y-3 rounded-xl border border-cyan-200 bg-cyan-50/40 p-4"
    >
      <div>
        <p className="text-xs font-semibold text-cyan-800">
          本次逐區核對資料{outsideMap ? ' · 地圖範圍外' : ''}
        </p>
        <h3 className="mt-1 text-lg font-semibold text-slate-950">{title}</h3>
        <p className="mt-1 text-xs text-slate-500">
          統計／行政代碼：{review.codes.join('、') || '尚無已審閱對照'}
        </p>
      </div>
      {scopeNote && (
        <p className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs leading-5 text-amber-950">
          {scopeNote}
        </p>
      )}
      {outsideMap && (
        <p className="text-xs leading-5 text-slate-600">
          此區有已核對資料，但目前地圖未繪出其邊界；不套到其他選區。
        </p>
      )}
      <div className="grid items-start gap-3 lg:grid-cols-3">
        <section aria-label="區域 GDP 或 GVA" className="min-w-0 space-y-2">
          <h4 className="text-sm font-semibold text-slate-900">GDP／GVA</h4>
          <EconomicObservations
            observations={review.income}
            empty="尚無與此行政／統計單位對應的逐區核實 GDP 或 GVA。"
          />
        </section>
        <section aria-label="區域薪資" className="min-w-0 space-y-2">
          <h4 className="text-sm font-semibold text-slate-900">
            薪資／工時雇員報酬
          </h4>
          <EconomicObservations
            observations={review.wages}
            empty="尚無此區已核實的逐區薪資；不以全國薪資代替，也不將缺值補零。"
          />
        </section>
        <section aria-label="區域政治" className="min-w-0 space-y-2">
          <h4 className="text-sm font-semibold text-slate-900">
            政治 · 已核對首長
          </h4>
          {review.politics.length ? (
            review.politics.map((row) => (
              <article
                key={row.code}
                className="rounded-lg border bg-white p-3"
              >
                <p className="text-sm font-semibold text-slate-900">
                  {row.name}
                </p>
                <p className="mt-1 text-xs text-slate-600">{row.office}</p>
                <p className="mt-2 font-semibold text-slate-950">
                  {row.holder}
                </p>
                <p className="mt-2 text-xs text-slate-700">
                  {partyValueLabel(row)}：{row.party || '待逐筆核實'}
                </p>
                <p className="mt-1 text-xs text-slate-500">
                  {partyEvidenceLabel(row)}
                </p>
                {row.party_source_url && (
                  <div className="mt-1 text-xs">
                    <Source url={row.party_source_url} label="政治身份來源" />
                  </div>
                )}
                {row.party_sources
                  ?.filter((source) => source.url !== row.party_source_url)
                  .map((source) => (
                    <div key={source.url} className="mt-1 text-xs">
                      <Source url={source.url} label={source.name} />
                    </div>
                  ))}
                {row.scope && (
                  <p className="mt-2 text-xs leading-5 text-slate-600">
                    {row.scope}
                  </p>
                )}
                <ReviewEvidence source={row} />
              </article>
            ))
          ) : (
            <p className="rounded-lg bg-slate-50 p-3 text-xs leading-5 text-slate-600">
              尚無與此選區對應的已核實地方首長；不以中央政府或其他行政層級代理。
            </p>
          )}
          <p className="text-xs leading-5 text-slate-500">
            首長與黨籍不等於完整執政聯盟或反對黨名單。政治舊快照保留於政治風險地圖歷史區。
          </p>
          {onOpenPolitics && (
            <button type="button" className={button} onClick={onOpenPolitics}>
              查看政治風險地圖
            </button>
          )}
        </section>
      </div>
    </section>
  );
}
