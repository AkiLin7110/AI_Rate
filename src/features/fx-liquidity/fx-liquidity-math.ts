// Simple-interest CIP helpers following the research note's conventions:
// USD leg ACT/360, local leg ACT/360 (EUR) or ACT/365F (GBP/AUD/NZD/SGD),
// and 1 pip = 0.0001. These are illustrative, not full multi-curve pricing.
import type { ResearchPair } from './fx-liquidity-research';

export const PIP = 1e-4;

type Leg = Pick<ResearchPair, 'localFront' | 'localDayCount'>;

/** Forward outright from spot and money-market rates in percent. */
export function forwardOutright(
  pair: Leg,
  spot: number,
  usdRatePct: number,
  localRatePct: number,
  days: number,
) {
  const usdFactor = 1 + (usdRatePct / 100) * (days / 360);
  const localFactor = 1 + (localRatePct / 100) * (days / pair.localDayCount);
  return pair.localFront
    ? (spot * usdFactor) / localFactor
    : (spot * localFactor) / usdFactor;
}

/** CIP swap points in pips. */
export function swapPoints(
  pair: Leg,
  spot: number,
  usdRatePct: number,
  localRatePct: number,
  days: number,
) {
  return (
    (forwardOutright(pair, spot, usdRatePct, localRatePct, days) - spot) / PIP
  );
}

/**
 * FX-implied local funding rate (percent) and the report's Local Funding Basis (bp)
 * from a quoted swap in pips, the USD rate and the local OIS rate.
 */
export function localFundingBasis(
  pair: Leg,
  spot: number,
  quotedPips: number,
  usdRatePct: number,
  localOisPct: number,
  days: number,
) {
  const forward = spot + quotedPips * PIP;
  const usdGrowth = 1 + (usdRatePct / 100) * (days / 360);
  const growth = pair.localFront
    ? (spot / forward) * usdGrowth
    : (forward / spot) * usdGrowth;
  const impliedPct = ((growth - 1) / (days / pair.localDayCount)) * 100;
  return { impliedPct, basisBp: (impliedPct - localOisPct) * 100 };
}

/**
 * Absolute pips carried by an annualised USD funding premium over a short
 * broken-date period. Positive for local-front pairs, negative for USD/SGD.
 */
export function turnPremiumPips(
  pair: Leg,
  spot: number,
  premiumBp: number,
  days: number,
) {
  const pips = (spot * (premiumBp / 1e4) * (days / 360)) / PIP;
  return pair.localFront ? pips : -pips;
}

export const tenorDays: Record<string, number> = {
  '1W': 7,
  '1M': 30,
  '3M': 90,
  '6M': 180,
  '1Y': 365,
};
