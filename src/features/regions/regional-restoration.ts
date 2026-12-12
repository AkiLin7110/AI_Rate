import type {
  RegionalMarketSnapshot,
  VerifiedRegionalIndustry,
} from '../workspace/workspace-types';

export type RegionalSection =
  | 'map'
  | 'inventory'
  | 'equity'
  | 'labor'
  | 'regional'
  | 'politics';

export const restorationLabels = {
  restored: ['已恢復', 'border-emerald-200 bg-emerald-50 text-emerald-800'],
  snapshot: ['歷史快照', 'border-cyan-200 bg-cyan-50 text-cyan-800'],
  pending: ['待核實', 'border-amber-200 bg-amber-50 text-amber-900'],
  analysis: ['Desk 計算', 'border-violet-200 bg-violet-50 text-violet-800'],
} as const;

export function regionalRestorationInventory(
  market: VerifiedRegionalIndustry['markets'][string],
  snapshot?: RegionalMarketSnapshot,
) {
  const demographics = snapshot?.demographics;
  const details = (snapshot?.administration?.regions ?? []).filter(
    (row) => typeof row !== 'string',
  );
  const regions = demographics?.regions ?? [];
  const politics = details.filter(
    (row) => row.governing_party || row.opposition,
  );
  const hasTotals = Boolean(
    demographics?.national_population &&
    (demographics.national_gdp || demographics.nominal_gdp),
  );
  type Item = {
    title: string;
    status: keyof typeof restorationLabels;
    detail: string;
    section?: RegionalSection;
  };
  const inventory: Item[] = [
    {
      title: '大型股指數產業權重',
      status: market.equity.status === 'unverified' ? 'pending' : 'restored',
      detail:
        market.equity.status === 'unverified'
          ? (market.equity.reason ?? '完整權重待核實。')
          : `${market.equity.benchmark} · ${market.equity.period}；沿用已審閱的發行商快照，非即時權重。`,
      section: 'equity',
    },
    {
      title: '產業薪資／勞動成本',
      status: 'restored',
      detail: `${market.labor.period}；保留當地官方原始量尺，資料期間與來源在薪資頁顯示。`,
      section: 'labor',
    },
    {
      title: '行政／參考區域地圖',
      status: 'restored',
      detail: `${market.map.classification}；${market.map.unit_count} 區。邊界範圍與統計分類逐項區分。`,
      section: 'map',
    },
    {
      title: '區域 GDP／GVA 與產業分解',
      status: regions.length || details.length ? 'snapshot' : 'pending',
      detail: `保留 ${regions.length} 個重點區域的人口／GDP 占比與 ${details.length} 個行政／統計區的產業、薪資舊快照；尚未逐列重新核實。`,
      section: 'regional',
    },
    {
      title: '全國人口與名目 GDP 總量',
      status: hasTotals ? 'snapshot' : 'pending',
      detail: hasTotals
        ? '已恢復原工作區總量、單位與原記錄期間；各值期間可能不同，最新修訂待逐筆核實。'
        : '原快照缺少人口或 GDP 總量，不宣稱完整恢復。',
      section: 'regional',
    },
    {
      title: '地方執政／反對黨',
      status: politics.length ? 'snapshot' : 'pending',
      detail: `保留 ${politics.length} 區原始政治文字供回查；日期 ${snapshot?.administration?.politics_as_of || '未記錄'}。尚未核實現任職位、執政聯盟或反對黨。`,
      section: 'politics',
    },
    {
      title: '公司營收／GDP proxy',
      status: 'pending',
      detail:
        '現存區域快照未保存可核對的代表公司、總部與營收明細。公司營收亦不等於國內或區域增加值，暫不重建數值。',
    },
    {
      title: 'GDP／人口占比比值',
      status: regions.length ? 'analysis' : 'pending',
      detail:
        '已提供舊快照 GDP 占比 ÷ 人口占比的算式與輸入；原始期間及版次尚未逐列核實，不視為官方勞動生產力。',
      section: 'regional',
    },
  ];
  return inventory;
}
