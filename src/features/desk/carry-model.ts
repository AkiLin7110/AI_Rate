import type { ProductRow } from '../products/product-types';
import type { RecordData } from '../workspace/workspace-types';

export type Asset = 'cash' | 'irs';
export type CurveRow = Pick<
  ProductRow,
  'country' | 'tenor' | 'ticker' | 'series_id'
> & {
  asset_class: Asset;
  history: { date: string; value: number }[];
};
export const countries = {
  cash: {
    US: '美國',
    UK: '英國',
    DE: '德國',
    FR: '法國',
    IT: '義大利',
    ES: '西班牙',
  },
  irs: { US: 'USD SOFR OIS', UK: 'GBP SONIA OIS', EA: 'EUR IRS' },
};
export const currency = (country: string) =>
  country === 'US' ? 'USD' : country === 'UK' ? 'GBP' : 'EUR';
export const tenors = [1, 2, 3, 5, 7, 10, 20, 30];
export const shorter = (years: number) =>
  tenors[tenors.indexOf(years) - 1] ?? 0.25;
export const horizons = ['1W', '1M', '3M', '6M'] as const;
export type Horizon = (typeof horizons)[number];
export type Leg = {
  country: string;
  years: number;
  direction: 1 | -1 | 0;
  notional: string;
  dv01: string;
  price: string;
  coupon: string;
  funding: string;
  cost: string;
  rate: string;
  shortRate: string;
  fixedBasis: number;
  fundingBasis: number;
};
export type Quote = { rate: number; shortRate: number };

// Adjacent legs on one curve may share a node. Retain its existing rate
// when a tenor changes and propagate subsequent edits in either direction.
export function editCurve(legs: Leg[], index: number, patch: Partial<Leg>) {
  const next = legs.map((leg, i) =>
    i === index ? { ...leg, ...patch } : { ...leg },
  );
  const edited = next[index];
  const other = next[1 - index];
  if (!other) return next;
  if (edited.years === shorter(other.years)) {
    if (patch.rate != null) other.shortRate = patch.rate;
    else edited.rate = other.shortRate;
  }
  if (other.years === shorter(edited.years)) {
    if (patch.shortRate != null) other.rate = patch.shortRate;
    else edited.shortRate = other.rate;
  }
  return next;
}

// Require the same observation date for every endpoint of every leg.
export function alignCurves(
  rows: CurveRow[],
  asset: Asset | Asset[],
  legs: Leg[],
  today: string,
) {
  if (!legs.length || (Array.isArray(asset) && asset.length !== legs.length))
    return null;
  const endpoints = legs.flatMap((leg, i) =>
    [leg.years, shorter(leg.years)].map((years) => {
      const row = rows.find(
        (r) =>
          r.country === leg.country &&
          r.asset_class === (Array.isArray(asset) ? asset[i] : asset) &&
          r.tenor === `${years}Y`,
      );
      const history = new Map(
        row?.history
          .filter((p) => p.date <= today && Number.isFinite(p.value))
          .map((p) => [p.date, p.value]),
      );
      return { history, ticker: row?.ticker };
    }),
  );
  const date = [...endpoints[0].history.keys()]
    .sort()
    .reverse()
    .find((d) => endpoints.every((e) => e.history.has(d)));
  if (!date) return null;
  return {
    date,
    stale: Date.parse(today) - Date.parse(date) > 7 * 86400000,
    quotes: legs.map((_, i) => ({
      rate: endpoints[i * 2].history.get(date)!,
      shortRate: endpoints[i * 2 + 1].history.get(date)!,
    })),
    tickers: endpoints.map((e) => e.ticker),
  };
}

export function calendarDays(date: string, horizon: Horizon) {
  if (horizon === '1W') return 7;
  const start = new Date(date);
  const month = start.getUTCMonth() + parseInt(horizon, 10);
  const year = start.getUTCFullYear();
  const last = new Date(Date.UTC(year, month + 1, 0)).getUTCDate();
  return (
    (Date.UTC(year, month, Math.min(last, start.getUTCDate())) -
      start.getTime()) /
    86400000
  );
}

export const asNumber = (s: string) => (s.trim() ? Number(s) : NaN);

// Signed yield pickup, available even before the trader sizes the leg.
export function rollDownBp(leg: Leg, quote: Quote, days: number) {
  const { direction, years } = leg;
  const fraction = days / 365 / (years - shorter(years));
  if (
    !direction ||
    !tenors.includes(years) ||
    ![quote.rate, quote.shortRate, fraction].every(Number.isFinite) ||
    fraction <= 0 ||
    fraction > 1
  )
    return null;
  const bp = direction * (quote.rate - quote.shortRate) * 100 * fraction;
  return Number.isFinite(bp) ? bp : null;
}

function legPnl(
  asset: Asset,
  leg: Leg,
  quote: Quote,
  days: number,
  fx: number,
) {
  const { direction, fixedBasis, fundingBasis } = leg;
  const notional = asNumber(leg.notional);
  const dv01 = asNumber(leg.dv01);
  const costBp = asNumber(leg.cost);
  const fundingRate = asNumber(leg.funding);
  const cash = asset === 'cash';
  const price = cash ? asNumber(leg.price) : 100;
  const fixed = !cash && !leg.coupon.trim() ? quote.rate : asNumber(leg.coupon);
  const rollBp = rollDownBp(leg, quote, days);
  if (
    rollBp == null ||
    ![fixed, fundingRate, notional, dv01, costBp, fx, price].every(
      Number.isFinite,
    ) ||
    price <= 0 ||
    notional <= 0 ||
    dv01 <= 0 ||
    costBp < 0 ||
    fx <= 0
  )
    return null;

  const signedNotional = direction * fx * notional;
  const income = signedNotional * (fixed / 100) * (days / fixedBasis);
  const funding =
    -signedNotional *
    (price / 100) *
    (fundingRate / 100) *
    (days / fundingBasis);
  const carry = income + funding;
  const signedDv01 = direction * dv01 * fx;
  const roll = dv01 * fx * rollBp;
  const cost = costBp * dv01 * fx;
  const net = carry + roll - cost;
  if (!signedDv01 || !Number.isFinite(net / signedDv01)) return null;
  return { carry, roll, cost, net, signedDv01, income, funding };
}

// All legs must be priced together in the first leg's currency. A missing
// input on any leg invalidates the total, including the break-even move.
export function estimatePortfolio(
  assets: Asset[],
  legs: Leg[],
  quotes: Quote[],
  date: string,
  horizon: Horizon,
  fx: number[],
) {
  if (
    !legs.length ||
    legs.length > 20 ||
    assets.length !== legs.length ||
    quotes.length !== legs.length ||
    fx.length !== legs.length ||
    fx[0] !== 1
  )
    return null;
  const days = calendarDays(date, horizon);
  const parts = [];
  let carry = 0,
    roll = 0,
    cost = 0,
    net = 0,
    parallel = 0;
  for (let i = 0; i < legs.length; i++) {
    if (!legs[i] || !assets[i] || !quotes[i]) return null;
    const part = legPnl(assets[i], legs[i], quotes[i], days, fx[i]);
    if (!part) return null;
    parts.push(part);
    carry += part.carry;
    roll += part.roll;
    cost += part.cost;
    net += part.net;
    parallel -= part.signedDv01;
  }
  const spread =
    legs.length === 2 &&
    (assets[0] !== assets[1] ||
      legs[0].country !== legs[1].country ||
      legs[0].years !== legs[1].years);
  // Equal and opposite moves in A and B widen B−A by one basis point.
  const delta = spread
    ? (parts[0].signedDv01 - parts[1].signedDv01) / 2
    : parallel;
  if (![carry, roll, cost, net, parallel, delta].every(Number.isFinite))
    return null;
  const breakeven = delta ? -net / delta : null;
  return { days, carry, roll, cost, net, parallel, breakeven, spread, parts };
}

export function estimate(
  asset: Asset,
  legs: Leg[],
  quotes: Quote[],
  date: string,
  horizon: Horizon,
  fxB: number,
) {
  const days = calendarDays(date, horizon);
  const a = legPnl(asset, legs[0], quotes[0], days, 1);
  const b = legs[1] && legPnl(asset, legs[1], quotes[1], days, fxB);
  if (!a || (legs[1] && !b)) return null;
  const net = a.net + (b?.net ?? 0);
  // +1bp B−A means A falls 0.5bp and B rises 0.5bp.
  const delta = b ? (a.signedDv01 - b.signedDv01) / 2 : -a.signedDv01;
  if (!Number.isFinite(net) || !Number.isFinite(delta)) return null;
  return {
    days,
    a,
    b,
    net,
    carry: a.carry + (b?.carry ?? 0),
    roll: a.roll + (b?.roll ?? 0),
    cost: a.cost + (b?.cost ?? 0),
    breakeven: delta ? -net / delta : null,
    parallel: -a.signedDv01 - (b?.signedDv01 ?? 0),
  };
}

// Never infer an entry price as the bond's coupon, or a batch's initial size as today's exposure.
export function importLeg(
  record: RecordData,
): { leg: Leg; asset: Asset; isFuture: boolean } | null {
  const kind = String(record.asset_class ?? '')
    .trim()
    .toLowerCase();
  // Use the national cash curve only for this estimate. Keep the actual contract intact.
  const isFuture = kind === 'future' || kind === 'futures';
  const asset =
    kind === 'irs' || kind === 'ois' || kind === 'swap'
      ? 'irs'
      : kind === 'bond' || kind === 'cash' || isFuture
        ? 'cash'
        : null;
  let country = String(record.country ?? '')
    .trim()
    .toUpperCase();
  if (asset === 'irs' && ['DE', 'FR', 'IT', 'ES'].includes(country))
    country = 'EA';
  const tenor = String(record.tenor_bucket || record.tenor || '')
    .trim()
    .toUpperCase();
  const years = Number(tenor.match(/^(\d+)Y$/)?.[1]);
  if (
    !asset ||
    !Object.hasOwn(countries[asset], country) ||
    !tenors.includes(years) ||
    (record.currency &&
      String(record.currency).trim().toUpperCase() !== currency(country))
  )
    return null;
  const direction = Number(record.direction);
  const verifiedRate =
    !record.has_executions && record.bbg_model === 'yield_dv01';
  const leg: Leg = {
    country,
    years,
    direction: direction === 1 || direction === -1 ? direction : 0,
    notional:
      !record.has_executions && Number(record.notional) > 0
        ? String(record.notional)
        : '',
    dv01:
      verifiedRate && Number(record.bbg_dv01) > 0
        ? String(record.bbg_dv01)
        : '',
    coupon:
      verifiedRate && asset === 'irs' ? String(record.entry_price ?? '') : '',
    price: '',
    funding: '',
    cost: '',
    rate: '',
    shortRate: '',
    fixedBasis: asset === 'cash' || country === 'UK' ? 365 : 360,
    fundingBasis: country === 'UK' ? 365 : 360,
  };
  return { leg, asset, isFuture };
}
