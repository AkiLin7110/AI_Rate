import type { BacktestResult } from './backtest-types';
import { attentionRank } from './scan-focus';
import { isPoints, isReturn } from './normal-level-panel';

export const resultSortOptions = [
  ['attention', '優先關注｜研究 × 異常行情'],
  ['z_score', '偏離程度｜絕對 Z-score'],
  ['net_bp', '淨損益｜依損益口徑分組'],
  ['win_rate', '勝率'],
  ['max_drawdown_bp', '最大回撤｜依損益口徑分組'],
  ['closed_count', '已平倉筆數'],
  ['latest', '行情日期'],
  ['name', '商品名稱'],
  ['country', '國家'],
  ['kind', '商品類別'],
] as const;

export type ResultSortKey = (typeof resultSortOptions)[number][0];
export type ResultOrder = { key: ResultSortKey; direction: 'asc' | 'desc' };

export const resultId = (r: BacktestResult) =>
  `${r.instrument.country}:${r.instrument.series_id}`;

export function profitBasis(r: BacktestResult) {
  if (isPoints(r.instrument))
    return `forward_points:${r.instrument.fx_pair ?? r.instrument.ticker}`;
  return r.pnl_basis ?? (isReturn(r.instrument) ? 'return_bp' : 'dv01_bp');
}

function sortValue(
  r: BacktestResult,
  key: ResultSortKey,
): string | number | null {
  switch (key) {
    case 'attention':
      return attentionRank(r);
    case 'name':
      return r.instrument.name;
    case 'country':
      return r.instrument.country;
    case 'kind':
      return r.instrument.kind ?? 'yield';
    case 'latest':
      return r.normal?.as_of ?? r.last_date;
    case 'z_score':
      return r.normal?.status === 'ok' && r.normal.z_score != null
        ? Math.abs(r.normal.z_score)
        : null;
    default:
      return r.status === 'ok' ? r[key] : null;
  }
}

export function sortResults(results: BacktestResult[], order: ResultOrder) {
  const grouped = ['net_bp', 'max_drawdown_bp'].includes(order.key);
  return [...results].sort((a, b) => {
    const av = sortValue(a, order.key);
    const bv = sortValue(b, order.key);
    // Missing values always follow valid observations, including ascending order.
    if (av == null || bv == null) {
      if (av != null) return -1;
      if (bv != null) return 1;
    } else {
      if (grouped && profitBasis(a) !== profitBasis(b))
        return profitBasis(a).localeCompare(profitBasis(b));
      const compared =
        typeof av === 'number' && typeof bv === 'number'
          ? av - bv
          : String(av).localeCompare(String(bv), 'zh-Hant', { numeric: true });
      if (compared) return order.direction === 'asc' ? compared : -compared;
    }
    if (order.key === 'attention') {
      const z =
        Math.abs(b.normal?.z_score ?? 0) - Math.abs(a.normal?.z_score ?? 0);
      if (z) return z;
    }
    return resultId(a).localeCompare(resultId(b));
  });
}
