export const isMichiganMedian = (seriesId: string) =>
  seriesId === 'UMICH_1Y_INFL';

export function bloombergBadge(seriesId: string) {
  return isMichiganMedian(seriesId)
    ? 'Bloomberg 月中位數已核對'
    : 'Bloomberg 年增率已核對';
}

export function referenceLabel(seriesId: string, period: string) {
  if (isMichiganMedian(seriesId)) return '密西根大學調查';
  return period === '2025-10'
    ? 'BLS 當月未發布 CPI，查看缺值說明'
    : '對照當月 BLS 公告';
}
