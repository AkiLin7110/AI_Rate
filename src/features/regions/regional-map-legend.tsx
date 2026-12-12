import { input } from '../../shared/workspace-helpers';
import {
  mapColorMetrics,
  type MapColorMetric,
  type regionalMapColors,
} from './regional-map-colors';

export function RegionalMapLegend({
  metric,
  onMetric,
  colors,
  onCohort,
}: {
  metric: MapColorMetric;
  onMetric: (metric: MapColorMetric) => void;
  colors: ReturnType<typeof regionalMapColors>;
  onCohort: (id: string) => void;
}) {
  return (
    <section
      aria-label="地圖著色概覽"
      className="space-y-3 rounded-xl border bg-white p-3"
    >
      <div className="grid gap-3 md:grid-cols-2">
        <label className="text-sm font-medium text-slate-700">
          地圖著色指標
          <select
            aria-label="地圖著色指標"
            className={`${input} mt-1`}
            value={metric}
            onChange={(event) => onMetric(event.target.value as MapColorMetric)}
          >
            {Object.entries(mapColorMetrics).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        {metric !== 'politics' && (
          <label className="text-sm font-medium text-slate-700">
            已核實資料版本
            <select
              aria-label="已核實資料版本"
              className={`${input} mt-1`}
              value={colors.cohort?.id || ''}
              onChange={(event) => onCohort(event.target.value)}
              disabled={!colors.cohorts.length}
            >
              {!colors.cohorts.length && (
                <option value="">尚無已核實版本</option>
              )}
              {colors.cohorts.map((release) => (
                <option key={release.id} value={release.id}>
                  {release.period} · {release.title} · {release.unit}
                </option>
              ))}
            </select>
          </label>
        )}
      </div>
      <div aria-live="polite">
        <p className="text-sm font-semibold text-slate-800">
          {mapColorMetrics[metric]} · {colors.colored}/{colors.paints.length}{' '}
          區可著色
        </p>
        <p className="mt-1 text-xs leading-5 text-slate-600">
          {metric === 'politics'
            ? '依首長已核實個人／聯任黨籍及無黨籍分類；僅有議會組別或聯盟的資料不當作個人黨籍著色。色彩不代表風險高低或議會多數。回查日期與證據請點選區域查看。'
            : colors.cohort
              ? `${colors.cohort.period} · ${colors.cohort.unit}；同一版本內由淺至深表示低至高，按分位數分級，保留同值。僅比較本市場已收錄選區，不跨版本、單位或 GDP／GVA 混排。`
              : '尚無可比較的已核實數值。'}
        </p>
        {colors.cohort && metric !== 'politics' && (
          <p className="mt-1 text-xs leading-5 text-slate-500">
            口徑：{colors.cohort.scope}
          </p>
        )}
        <ul
          aria-label="地圖色階圖例"
          className="mt-2 flex flex-wrap gap-x-4 gap-y-2 text-xs text-slate-700"
        >
          {colors.legend.map((item) => (
            <li key={item.label} className="flex items-center gap-1.5">
              <span
                aria-hidden="true"
                className="inline-block h-3.5 w-5 shrink-0 rounded-sm border border-slate-400"
                style={{ backgroundColor: item.fill }}
              />
              {item.label}（{item.count} 區）
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}
