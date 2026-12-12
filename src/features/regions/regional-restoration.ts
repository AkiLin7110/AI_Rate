import type {
  RegionalMarketSnapshot,
  RegionalReviewMarket,
  VerifiedRegionalIndustry,
} from '../workspace/workspace-types';

export type RegionalSection =
  | 'map'
  | 'inventory'
  | 'equity'
  | 'labor'
  | 'companies'
  | 'regional';

export const restorationLabels = {
  moved: ['已移至政治風險地圖', 'border-slate-200 bg-slate-50 text-slate-700'],
  restored: ['已恢復', 'border-emerald-200 bg-emerald-50 text-emerald-800'],
  snapshot: ['歷史快照', 'border-cyan-200 bg-cyan-50 text-cyan-800'],
  pending: ['待核實', 'border-amber-200 bg-amber-50 text-amber-900'],
  analysis: ['Desk 計算', 'border-violet-200 bg-violet-50 text-violet-800'],
} as const;

export function regionalRestorationInventory(
  market: VerifiedRegionalIndustry['markets'][string],
  snapshot?: RegionalMarketSnapshot,
  review?: RegionalReviewMarket,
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
    destination?: 'political-risk';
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
      status: review?.economics.length
        ? 'restored'
        : regions.length || details.length
          ? 'snapshot'
          : 'pending',
      detail: review?.economics.length
        ? `新增 ${review.economics.length} 組已核對發布版本，逐組列出期間、單位與官方來源；舊快照另列，未以新數據覆蓋不同口徑。`
        : `保留 ${regions.length} 個重點區域的人口／GDP 占比與 ${details.length} 個行政／統計區的產業、薪資舊快照；尚未逐列重新核實。`,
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
      status: 'moved',
      detail: `政治風險地圖集中顯示本次核對的 ${review?.politics.length ?? 0} 筆首長資料，以及 ${politics.length} 區原始歷史記錄（${snapshot?.administration?.politics_as_of || '日期未註明'}）。黨派或反對黨沒有逐筆證據時仍標待核實。`,
      destination: 'political-risk',
    },
    {
      title: '代表公司營收明細',
      status: review?.companies.length ? 'restored' : 'pending',
      detail: review?.companies.length
        ? `已補 ${review.companies.length} 家代表公司的官方營收、原幣別、期間、總部及來源；不是完整指數成分，不將合併營收視為 GDP 貢獻。`
        : '尚無可逐筆核對的代表公司營收；公司營收不等於國內或區域增加值。',
      section: 'companies',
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
