import type { BacktestResult } from './backtest-types';

export const focusOptions = [
  ['all', '全部商品'],
  ['combined', '研究 × 異常'],
  ['research', '研究線索'],
  ['abnormal', '偏離 ≥ 2σ'],
  ['signal', '近期訊號'],
  ['missing', '資料待補'],
] as const;
export type ScanFocus = (typeof focusOptions)[number][0];

export function scanFlags(r: BacktestResult) {
  const stale = r.normal?.age_days == null || r.normal.age_days > 7;
  const abnormal =
    !stale &&
    r.normal?.status === 'ok' &&
    r.normal.z_score != null &&
    Math.abs(r.normal.z_score) >= 2;
  const research = r.story?.status === 'leads' && r.story.leads.length > 0;
  const signal = r.status === 'ok' && !!r.signal && r.signal.age_days <= 7;
  return {
    research,
    abnormal,
    combined: research && abnormal,
    signal,
    missing: stale || r.status !== 'ok' || r.normal?.status !== 'ok',
  };
}

export function matchesFocus(r: BacktestResult, focus: ScanFocus) {
  return focus === 'all' || scanFlags(r)[focus];
}

export function attentionRank(r: BacktestResult) {
  const f = scanFlags(r);
  return f.combined
    ? 4
    : f.research && !f.missing
      ? 3
      : f.abnormal
        ? 2
        : f.signal
          ? 1
          : 0;
}

export function attentionLabel(r: BacktestResult) {
  const f = scanFlags(r);
  if (f.combined) return '研究 × 異常行情';
  if (f.missing) return f.research ? '研究線索 · 行情待補' : '行情／樣本待補';
  if (f.research) return '有相關研究線索';
  if (f.abnormal) return '異常行情 · 原因待查';
  if (f.signal) return '策略近期觸發訊號';
  return '未達關注條件';
}
