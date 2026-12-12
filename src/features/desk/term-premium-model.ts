// Each array is in percent, indexed by maturity (1Y first, 10Y last).
export type AcmRow = {
  date: string;
  fitted: number[];
  expected: number[];
  premium: number[];
};
export type TermPremiumData = { asOf: string; rows: AcmRow[] };
export const maturities = Array.from({ length: 10 }, (_, i) => i + 1);
export const windows = [
  [0.25, '近 3 個月'],
  [1, '近 1 年'],
  [3, '近 3 年'],
  [5, '近 5 年'],
] as const;

function monthsBefore(date: string, n: number) {
  const point = new Date(date);
  const month = point.getUTCMonth() - n;
  const year = point.getUTCFullYear();
  const last = new Date(Date.UTC(year, month + 1, 0)).getUTCDate();
  return new Date(Date.UTC(year, month, Math.min(point.getUTCDate(), last)))
    .toISOString()
    .slice(0, 10);
}

function bp(value: number) {
  return Number((value * 100).toFixed(5));
}

function differences(current: AcmRow, ref: AcmRow | undefined, index: number) {
  if (!ref) return null;
  return {
    date: ref.date,
    fitted: bp(current.fitted[index] - ref.fitted[index]),
    expected: bp(current.expected[index] - ref.expected[index]),
    premium: bp(current.premium[index] - ref.premium[index]),
  };
}

export function summarizePremium(rows: AcmRow[], years: number, tenor: number) {
  const current = rows.at(-1)!;
  const day = Date.parse(current.date);
  const week = 7 * 86400000;
  const cutoff = monthsBefore(current.date, years * 12);
  const sample = rows.filter((row) => row.date > cutoff);
  const prior = sample.slice(0, -1);
  const index = tenor - 1;

  // Compare with the last available mark on or before the reference date.
  // Reject gaps longer than one week. No interpolation or future marks.
  const dates = [
    ['1D', day - 86400000],
    ['1W', day - week],
    ['1M', Date.parse(monthsBefore(current.date, 1))],
    ['3M', Date.parse(monthsBefore(current.date, 3))],
    ['YTD', Date.UTC(new Date(day).getUTCFullYear(), 0, 0)],
  ] as const;
  const bases = dates.map(([label, target]) => {
    const base = rows.findLast((r) => Date.parse(r.date) <= target);
    return {
      label,
      base: base && target - Date.parse(base.date) <= week ? base : undefined,
    };
  });

  const curve = maturities.map((maturity, i) => {
    const premium = current.premium[i];
    const below = prior.reduce(
      (n, r) =>
        n + (r.premium[i] < premium ? 1 : r.premium[i] === premium ? 0.5 : 0),
      0,
    );
    return {
      maturity,
      fitted: current.fitted[i],
      expected: current.expected[i],
      premium: bp(premium),
      rank: prior.length >= 20 ? (100 * below) / prior.length : null,
      changes: bases.map(({ label, base }) => ({
        label,
        delta: differences(current, base, i),
      })),
    };
  });
  const points = sample.map((row) => ({
    date: row.date,
    premium: bp(row.premium[index]),
    expected: row.expected[index],
    fitted: row.fitted[index],
  }));
  return { curve, points, selected: curve[index] };
}
