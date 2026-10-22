import { consensusWind } from './consensus-gauge-model.ts';

const regionalMarkets = [
  { id: 'US', label: '美國' },
  { id: 'UK', label: '英國' },
  { id: 'EA', label: '歐元區' },
  { id: 'JP', label: '日本' },
  { id: 'AU', label: '澳洲' },
  { id: 'NZ', label: '紐西蘭' },
];
export const regionalTopics = [
  { id: 'supply', label: '發債／供給' },
  { id: 'growth', label: '經濟成長' },
  { id: 'inflation', label: '通膨' },
  { id: 'policy', label: '央行政策' },
];
export type RegionalRow = Parameters<typeof consensusWind>[0] & {
  market: string;
  topic: string;
  status: string;
  broker_count: number;
  today_update_count?: number;
};

/** Keep every market/topic vote separate; never average macro directions. */
export function regionalConsensus(rows: RegionalRow[]) {
  const regions = regionalMarkets.map((market) => {
    const cells = regionalTopics.map((topic) => {
      const row = rows.find(
        (item) =>
          item.market === market.id && item.id === `${market.id}-${topic.id}`,
      );
      if (!row) return { topic, row: null, wind: null, candidate: false };
      const wind = consensusWind(row);
      const candidate =
        row.status === '偏一致' &&
        wind.showNeedle &&
        wind.mixed === 0 &&
        Math.max(wind.left, wind.right) >= 2 &&
        Math.max(wind.left, wind.right) / wind.classified >= 2 / 3;
      return { topic, row, wind, candidate };
    });
    const candidates = cells.filter((cell) => cell.candidate);
    const supportingHouses = new Set(
      candidates.flatMap((cell) => cell.row?.supporting_brokers || []),
    );
    return {
      ...market,
      cells,
      candidates,
      consensusTopics: candidates.length,
      supportingHouses: supportingHouses.size,
      coveredTopics: cells.filter((cell) => cell.row).length,
    };
  });
  const ranked = regions
    .filter((region) => region.consensusTopics > 0)
    .sort(
      (a, b) =>
        b.consensusTopics - a.consensusTopics ||
        b.supportingHouses - a.supportingHouses ||
        a.id.localeCompare(b.id),
    );
  return { regions, ranked };
}
