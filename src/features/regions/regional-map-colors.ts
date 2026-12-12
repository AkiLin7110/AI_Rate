import type { RegionalMapReview } from './regional-map-data';
import { verifiedPersonalParty } from './regional-party-data';

export type MapColorMetric = 'income' | 'wages' | 'politics';
export const mapColorMetrics = {
  income: 'GDP／GVA',
  wages: '薪資／工時報酬',
  politics: '已核實黨籍',
};
const ramp = ['#ccfbf1', '#5eead4', '#14b8a6', '#0f766e', '#134e4a'];
const absent = '#cbd5e1';
const grouped = '#fbbf24';
type Paint = {
  fill: string;
  label: string;
  status: 'value' | 'missing' | 'grouped';
};
type LegendItem = { fill: string; label: string; count: number };
const format = (value: number) =>
  value.toLocaleString('en-US', { maximumFractionDigits: 3 });
const partyName = (name: string) => (name === 'Democrat' ? 'Democratic' : name);
const familiarPartyColors: Record<string, string> = {
  Democratic: '#2563eb',
  Republican: '#dc2626',
  無黨籍: '#64748b',
};

export const regionalPartyColor = (party: string, index: number) =>
  familiarPartyColors[party] ||
  `hsl(${((index * 137.508) % 360).toFixed(3)} 60% ${42 + (index % 3) * 8}%)`;

/** Color only reviewed, comparable observations; grouped geography never invents a total. */
export function regionalMapColors(
  reviews: RegionalMapReview[],
  metric: MapColorMetric,
  cohortId = '',
) {
  const cohorts =
    metric === 'politics'
      ? []
      : [
          ...new Map(
            reviews.flatMap((review) =>
              review[metric].map(
                (fact) => [fact.release.id, fact.release] as const,
              ),
            ),
          ).values(),
        ].sort(
          (a, b) =>
            (b.period || '').localeCompare(a.period || '') ||
            a.id.localeCompare(b.id),
        );
  const cohort =
    cohorts.find((release) => release.id === cohortId) ?? cohorts[0];
  const legend: LegendItem[] = [];
  let paints: Paint[];
  if (metric === 'politics') {
    const parties = [
      ...new Set(
        reviews.flatMap((review) => {
          const row = review.politics[0];
          return review.politics.length === 1 && verifiedPersonalParty(row)
            ? [partyName(row.party!)]
            : [];
        }),
      ),
    ].sort();
    const colors = new Map(
      parties.map((party, index) => [party, regionalPartyColor(party, index)]),
    );
    paints = reviews.map((review) => {
      if (review.politics.length > 1)
        return {
          fill: grouped,
          label: '多首長，請查看分列資料',
          status: 'grouped',
        };
      const row = review.politics[0];
      if (!row || !verifiedPersonalParty(row))
        return {
          fill: absent,
          label: '黨籍待核實／無對應職位',
          status: 'missing',
        };
      const party = partyName(row.party!);
      return {
        fill: colors.get(party)!,
        label: `${party} · ${row.holder}（回查 ${row.checked_at}）`,
        status: 'value',
      };
    });
    for (const party of parties)
      legend.push({
        fill: colors.get(party)!,
        label: party,
        count: reviews.filter(
          (review) =>
            review.politics.length === 1 &&
            verifiedPersonalParty(review.politics[0]) &&
            partyName(review.politics[0].party || '') === party,
        ).length,
      });
  } else {
    const values = reviews
      .flatMap((review) => {
        const facts = review[metric];
        return facts.length === 1 &&
          facts[0].release.id === cohort?.id &&
          Number.isFinite(facts[0].row.value)
          ? [facts[0].row.value]
          : [];
      })
      .sort((a, b) => a - b);
    // Quantile boundaries preserve ties and make skewed regional totals readable.
    const bins = Math.min(5, values.length);
    const bounds = [
      ...new Set(
        Array.from(
          { length: bins },
          (_, i) => values[Math.ceil(((i + 1) * values.length) / bins) - 1],
        ),
      ),
    ];
    const bin = (value: number) => bounds.findIndex((bound) => value <= bound);
    const color = (index: number) =>
      ramp[
        bounds.length === 1 ? 2 : Math.round((index * 4) / (bounds.length - 1))
      ];
    bounds.forEach((bound, index) =>
      legend.push({
        fill: color(index),
        label:
          index === 0
            ? `${format(values[0])}–${format(bound)}`
            : `> ${format(bounds[index - 1])}–${format(bound)}`,
        count: values.filter((value) => bin(value) === index).length,
      }),
    );
    paints = reviews.map((review) => {
      const facts = review[metric];
      if (facts.length > 1)
        return {
          fill: grouped,
          label: '多統計區，請查看分列資料',
          status: 'grouped',
        };
      const fact = facts[0];
      if (
        !fact ||
        fact.release.id !== cohort?.id ||
        !Number.isFinite(fact.row.value)
      )
        return {
          fill: absent,
          label: '此版本無可比較值／待核實',
          status: 'missing',
        };
      return {
        fill: color(bin(fact.row.value)),
        label: `${format(fact.row.value)} ${fact.release.unit}（${fact.release.period}）`,
        status: 'value',
      };
    });
  }
  const count = (status: Paint['status']) =>
    paints.filter((paint) => paint.status === status).length;
  legend.push({
    fill: absent,
    label:
      metric === 'politics'
        ? '黨籍待核實／無對應職位'
        : '此版本無可比較值／待核實',
    count: count('missing'),
  });
  if (count('grouped'))
    legend.push({
      fill: grouped,
      label: '多統計區／多首長（分列）',
      count: count('grouped'),
    });
  return { cohorts, cohort, paints, legend, colored: count('value') };
}
