import {
  classifyCurrentRegime,
  periodMonth,
  taipeiSnapshotDate,
  type MacroGuideHistoryPoint,
  type MacroGuideSeries,
} from './regime-classifier';

export function policyHistoryMonths(asOf: string): string[] {
  const snapshot = taipeiSnapshotDate(asOf);
  const end = snapshot ? periodMonth(snapshot) : null;
  if (end === null) return [];
  return Array.from({ length: 12 }, (_, offset) => {
    const index = end - 11 + offset;
    return `${Math.floor(index / 12)}-${String((index % 12) + 1).padStart(2, '0')}`;
  });
}

export function policyHistoryDate(month: string, asOf: string): string {
  if (!/^\d{4}-\d{2}$/.test(month)) return '';
  if (taipeiSnapshotDate(asOf)?.startsWith(month)) return asOf;
  const index = periodMonth(month);
  if (index === null) return '';
  // Noon in Taipei avoids crossing a month boundary when classifying dates.
  return new Date(
    Date.UTC(Math.floor(index / 12), (index % 12) + 1, 0, 4),
  ).toISOString();
}

export function policyHistoryInput(
  input: MacroGuideSeries[],
  month: string,
): MacroGuideSeries[] {
  const end = periodMonth(month);
  if (end === null || !/^\d{4}-\d{2}$/.test(month)) return [];
  return input.flatMap((series) => {
    const candidates = [...series.history];
    // A current observation may be absent from a legacy history payload.
    if (!candidates.some((point) => point.period === series.period))
      candidates.push({
        period: series.period,
        value: series.value,
        status: series.status,
        unit: series.unit,
        source_url: series.sourceUrl,
        source_flags: series.sourceFlags,
        release_vintage: series.releaseVintage,
        calculation: series.cutoffPeriod
          ? { cutoff_period: series.cutoffPeriod }
          : null,
      });
    const byPeriod = new Map<number, MacroGuideHistoryPoint>();
    for (const point of candidates) {
      const index = periodMonth(point.period);
      if (index === null || index > end) continue;
      const previous = byPeriod.get(index);
      const vintageOrder = (point.release_vintage ?? '').localeCompare(
        previous?.release_vintage ?? '',
      );
      if (
        !previous ||
        vintageOrder > 0 ||
        (vintageOrder === 0 && point.period.length < previous.period.length)
      )
        byPeriod.set(index, point);
    }
    const history = [...byPeriod.entries()]
      .sort(([a], [b]) => a - b)
      .map(([, point]) => point);
    const latest = history.at(-1);
    if (!latest) return [];
    // Keep missing latest observations and all earlier warmup points. Never
    // substitute today's value, flags, source or YTD cutoff into an older month.
    return [
      {
        ...series,
        value: latest.value,
        period: latest.period,
        status: latest.status,
        unit: latest.unit ?? series.unit,
        sourceUrl: latest.source_url,
        sourceFlags: latest.source_flags,
        releaseVintage: latest.release_vintage,
        cutoffPeriod: latest.calculation?.cutoff_period,
        history,
      },
    ];
  });
}

export function buildPolicyHistory(
  countries: string[],
  series: MacroGuideSeries[],
  asOf: string,
) {
  const months = policyHistoryMonths(asOf);
  const inputs = months.map((month) => policyHistoryInput(series, month));
  return {
    months,
    rows: countries.map((country) => ({
      country,
      cells: months.map((month, index) => ({
        month,
        asOf: policyHistoryDate(month, asOf),
        regime: classifyCurrentRegime(
          country,
          inputs[index],
          policyHistoryDate(month, asOf),
        ),
      })),
    })),
  };
}
