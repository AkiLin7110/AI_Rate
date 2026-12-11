export const fundingCurrencies = [
  'USD',
  'EUR',
  'JPY',
  'CAD',
  'GBP',
  'CHF',
] as const;
export type FundingCurrency = (typeof fundingCurrencies)[number];
export type FundingRow = {
  category: string;
  indicator: string;
  source: string;
  decimals: number;
  last_date: string | null;
  today: number | null;
  m1: number | null;
  m3: number | null;
  y1: number | null;
  pct_rank: number | null;
  emp_pct: number | null;
  direction: 'high_tight' | 'high_loose' | null;
  signal_type: 'tight' | 'loose' | 'neutral' | 'unavailable';
  signal_text: string;
};
export type FundingSnapshot = {
  status: 'ready' | 'unavailable';
  updated_at: string | null;
  source_file: string | null;
  currencies: Partial<Record<FundingCurrency, FundingRow[]>>;
  reason: string | null;
};

export function fundingSummary(rows: FundingRow[]) {
  const assessed = rows.filter((row) => row.signal_type !== 'unavailable');
  const tight = assessed.filter((row) => row.signal_type === 'tight').length;
  const loose = assessed.filter((row) => row.signal_type === 'loose').length;
  const state: FundingRow['signal_type'] = !assessed.length
    ? 'unavailable'
    : tight > loose
      ? 'tight'
      : loose > tight
        ? 'loose'
        : 'neutral';
  return { tight, loose, assessed: assessed.length, state };
}

export function fundingNumber(
  value: number | null,
  decimals: number,
  signed = false,
) {
  if (value === null || !Number.isFinite(value)) return '—';
  return value.toLocaleString('en-US', {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
    signDisplay: signed ? 'exceptZero' : 'auto',
  });
}

export function fundingChange(today: number | null, prior: number | null) {
  return today === null || prior === null ? null : today - prior;
}

export function filterFunding(rows: FundingRow[], query: string) {
  const term = query.trim().toLowerCase();
  return rows.filter((row) =>
    `${row.category} ${row.indicator} ${row.source}`
      .toLowerCase()
      .includes(term),
  );
}
