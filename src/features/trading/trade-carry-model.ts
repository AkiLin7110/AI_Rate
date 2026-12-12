import type { ManualLeg } from '../workspace/workspace-types';
import {
  alignCurves,
  asNumber,
  calendarDays,
  currency,
  estimatePortfolio,
  horizons,
  importLeg,
  rollDownBp,
  shorter,
  type CurveRow,
  type Horizon,
} from '../desk/carry-model';

const text = (value: ManualLeg[string]) => String(value ?? '').trim();
const code = (value: ManualLeg[string]) => text(value).toUpperCase();
const positive = (value: unknown) =>
  Number.isFinite(Number(value)) && Number(value) > 0;
const withoutFx = (leg: ManualLeg) => {
  const next = { ...leg };
  delete next.carry_fx;
  return next;
};

export function appendTradeLeg(legs: ManualLeg[], leg: ManualLeg): ManualLeg[] {
  return [
    ...legs,
    legs[0]?.carry_mode === 'manual' ? { ...leg, carry_mode: 'manual' } : leg,
  ];
}

export function removeTradeLeg(legs: ManualLeg[], index: number): ManualLeg[] {
  const next = legs.filter((_, i) => i !== index);
  return index === 0 ? next.map(withoutFx) : next;
}

// The reference principal is captured with an explicit DV01. Avoid rescaling
// from the rounded number on each keystroke or losing it while replacing a size.
export function tradeCarryLeg(raw: ManualLeg) {
  const input = importLeg({
    asset_class: raw.asset_class,
    country: raw.country,
    currency: raw.currency,
    tenor: raw.tenor ?? raw.tenor_bucket,
    notional: raw.notional,
    direction: raw.direction,
  });
  if (!input) return null;
  const { leg, asset } = input;
  const scaled =
    positive(leg.notional) &&
    positive(raw.carry_size) &&
    Number(leg.notional) !== Number(raw.carry_size) &&
    positive(raw.carry_dv01);
  leg.dv01 = scaled
    ? String(
        Number(
          (
            Number(raw.carry_dv01) *
            (Number(leg.notional) / Number(raw.carry_size))
          ).toPrecision(12),
        ),
      )
    : text(raw.carry_dv01);
  leg.cost = text(raw.carry_cost);
  leg.funding = text(raw.carry_funding);
  leg.coupon =
    asset === 'cash' ? text(raw.carry_coupon) : text(raw.entry_price);
  leg.price = text(raw.carry_price);
  leg.rate = text(raw.carry_rate);
  leg.shortRate = text(raw.carry_short_rate);
  if ([360, 365].includes(Number(raw.carry_fixed_basis)))
    leg.fixedBasis = Number(raw.carry_fixed_basis);
  if ([360, 365].includes(Number(raw.carry_funding_basis)))
    leg.fundingBasis = Number(raw.carry_funding_basis);
  return { leg, asset, scaled, ccy: currency(leg.country) };
}

export function editTradeLeg(
  legs: ManualLeg[],
  index: number,
  field: string,
  value: string,
): ManualLeg[] {
  const before = legs[index];
  if (!before) return legs;
  if (field === 'carry_mode')
    return legs.map((item) => ({ ...item, carry_mode: value }));
  const edited: ManualLeg = { ...before, [field]: value };
  if (
    field === 'carry_dv01' ||
    (field === 'notional' &&
      positive(edited.carry_dv01) &&
      !positive(edited.carry_size))
  ) {
    edited.carry_size = positive(edited.notional) ? edited.notional : '';
  }
  const next = legs.slice();
  next[index] = edited;
  if (
    ['country', 'asset_class', 'currency', 'ticker', 'tenor'].includes(field) &&
    code(before[field]) !== code(value)
  ) {
    for (const k of Object.keys(edited)) {
      if (k.startsWith('carry_') && k !== 'carry_mode') delete edited[k];
    }
    if (index === 0 && (field === 'country' || field === 'currency'))
      return next.map(withoutFx);
    return next;
  }
  if (!['carry_fx', 'carry_rate', 'carry_short_rate'].includes(field))
    return next;
  const current = tradeCarryLeg(edited);
  if (!current) return next;
  const tenor =
    field === 'carry_rate' ? current.leg.years : shorter(current.leg.years);
  // Reuse the same FX quote and any shared manual curve node across legs.
  return next.map((raw, i) => {
    if (index === i) return raw;
    const other = tradeCarryLeg(raw);
    if (!other) return raw;
    if (field === 'carry_fx')
      return current.ccy === other.ccy ? { ...raw, carry_fx: value } : raw;
    if (
      other.asset !== current.asset ||
      other.leg.country !== current.leg.country
    )
      return raw;
    if (other.leg.years === tenor) return { ...raw, carry_rate: value };
    if (shorter(other.leg.years) === tenor)
      return { ...raw, carry_short_rate: value };
    return raw;
  });
}

export function planHorizon(period?: string): Horizon | undefined {
  const key = code(period).replace(/\s+/g, '');
  return horizons.find(
    (h) =>
      h === key ||
      (h === '1W'
        ? /^(1|一)(週|周)$/.test(key)
        : key === h[0] + '個月' || key === h[0] + '月'),
  );
}

export function tradeCarryPreview(
  legs: ManualLeg[],
  rows: CurveRow[] | null,
  today: string,
  execution = false,
) {
  const manual = legs[0]?.carry_mode === 'manual';
  const dates = execution ? legs.map((raw) => text(raw.trade_date)) : [];
  const dateOk = dates.every(
    (d) =>
      /^\d{4}-\d{2}-\d{2}$/.test(d) &&
      Number.isFinite(Date.parse(d)) &&
      new Date(d).toISOString().slice(0, 10) === d,
  );
  const cutoff = dateOk ? [today, ...dates].sort()[0] : today;
  const items = legs.map(tradeCarryLeg);
  const known = items.filter((item) => item != null);
  const base = items[0]?.ccy;
  const assets = known.map((item) => item.asset);
  const inputs = known.map((item) => item.leg);
  const aligned =
    rows && !manual && dateOk
      ? alignCurves(rows, assets, inputs, cutoff)
      : null;
  const fx = items.map((item, i) =>
    item?.ccy === base ? 1 : asNumber(text(legs[i].carry_fx)),
  );
  const previews = items.map((item, i) => {
    if (!item) return null;
    const { asset, leg } = item;
    const common = aligned && aligned.quotes[known.indexOf(item)];
    const solo =
      !manual && dateOk && rows && !common
        ? alignCurves(rows, asset, [leg], cutoff)
        : null;
    const quote = manual
      ? { rate: asNumber(leg.rate), shortRate: asNumber(leg.shortRate) }
      : common || solo?.quotes[0];
    const missing: string[] = [];
    if (!leg.direction) missing.push('方向需為 1 或 -1');
    if (!positive(leg.notional)) missing.push('本金');
    if (!positive(leg.dv01)) missing.push('DV01');
    if (asset === 'cash') {
      if (!Number.isFinite(asNumber(leg.coupon))) missing.push('票息');
      if (!positive(leg.price)) missing.push('全價');
    } else if (leg.coupon && !Number.isFinite(asNumber(leg.coupon)))
      missing.push('進場利率');
    if (!Number.isFinite(asNumber(leg.funding)))
      missing.push(asset === 'cash' ? 'Repo' : '平均浮息');
    if (!(asNumber(leg.cost) >= 0 && Number.isFinite(asNumber(leg.cost))))
      missing.push('來回成本');
    if (base && !positive(fx[i])) missing.push('換匯率');
    if (
      manual &&
      (!Number.isFinite(quote?.rate) || !Number.isFinite(quote?.shortRate))
    )
      missing.push('手填曲線');
    return {
      ...item,
      quote,
      solo,
      missing,
      rolls: horizons.map((h) =>
        quote && dateOk
          ? rollDownBp(leg, quote, calendarDays(cutoff, h))
          : null,
      ),
    };
  });
  const ready =
    dateOk &&
    (manual || !!aligned) &&
    previews.every((p) => p && !p.missing.length && p.quote);
  const results = horizons.map((horizon) => ({
    horizon,
    days: calendarDays(cutoff, horizon),
    value: ready
      ? estimatePortfolio(
          assets,
          inputs,
          previews.map((p) => p!.quote!),
          cutoff,
          horizon,
          fx,
        )
      : null,
  }));
  return { manual, base, aligned, dateOk, cutoff, previews, results };
}
