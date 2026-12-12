import type { PricingRecord } from './desk-types';

// Two observations from the 11 Dec 2026 table. Preserve the quoted upper bound
// until conversion. Later rows in the source use a superseded FOMC calendar.
const quotes: [PricingRecord['bank'], string, number, number][] = [
  ['US', '2027-01-27', 4.46, 4.42],
  ['US', '2027-03-17', 4.62, 4.6],
  ['US', '2027-04-28', 4.7, 4.68],
  ['US', '2027-06-09', 4.79, 4.78],
  ['US', '2027-07-28', 4.81, 4.8],
  ['US', '2027-09-15', 4.81, 4.82],
  ['EA', '2026-12-17', 2.75, 2.74],
  ['EA', '2027-02-04', 2.78, 2.79],
  ['EA', '2027-03-18', 2.91, 2.91],
  ['EA', '2027-04-29', 2.94, 2.94],
  ['EA', '2027-06-10', 2.99, 3.0],
];
export const pricingHistory: PricingRecord[] = quotes.flatMap(
  ([bank, meeting, current, week]) =>
    [current, week].map((value, i) => ({
      bank,
      meeting,
      asOf: i ? '2026-12-04' : '2026-12-11',
      base: bank === 'US' ? (i ? 3.875 : 4.125) : 2.5,
      rate: bank === 'US' ? Number((value - 0.125).toFixed(3)) : value,
      source: bank === 'US' ? '25bp · ZQ 上限轉中點' : '25bp · €STR 期貨',
      broker: null,
      desk: null,
    })),
);
export const pricingSources = (
  <span className="[&_a]:underline">
    2026/12/11 及前週的{' '}
    <a href="https://25bp.eu/en/methodology/" target="_blank" rel="noreferrer">
      25bp 延遲期貨估算
    </a>
    ，連結會隨市場更新。
    <a
      href="https://25bp.eu/en/fed/rate-path/"
      target="_blank"
      rel="noreferrer"
    >
      Fed
    </a>{' '}
    前六場按目標上限減 12.5 bp 換算中點，
    <a
      href="https://25bp.eu/en/ecb/rate-path/"
      target="_blank"
      rel="noreferrer"
    >
      ECB
    </a>{' '}
    採存款利率。未收錄 BoE。基準見
    <a
      href="https://www.federalreserve.gov/newsevents/pressreleases/monetary20261028a1.htm"
      target="_blank"
      rel="noreferrer"
    >
      {' '}
      Fed 10 月
    </a>
    、
    <a
      href="https://www.federalreserve.gov/newsevents/pressreleases/monetary20261209a1.htm"
      target="_blank"
      rel="noreferrer"
    >
      12 月
    </a>
    、
    <a
      href="https://www.ecb.europa.eu/press/economic-bulletin/html/eb202607.en.html"
      target="_blank"
      rel="noreferrer"
    >
      ECB 10 月
    </a>
    。
  </span>
);
