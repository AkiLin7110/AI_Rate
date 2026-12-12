import { resolveCalendarEvents } from '../calendar/calendar-data';
import { calendarSchedule } from '../calendar/calendar-schedule';
import type { CentralBankForecastData } from '../central-banks/forecast-paths';
import type { PricingRecord } from './desk-types';

export type PricingBank = PricingRecord['bank'];
export const banks = {
  US: {
    name: 'Fed',
    policy: '聯邦基金目標區間中點',
    overnight: 'SOFR',
    ccy: 'usd',
  },
  UK: { name: 'BoE', policy: 'Bank Rate', overnight: 'SONIA', ccy: 'gbp' },
  EA: { name: 'ECB', policy: '存款機制利率', overnight: '€STR', ccy: 'eur' },
};

// The revised schedule is tentative. It stays out of the confirmed Calendar.
// October 2027 is a strategy discussion without a policy decision.
const fedSchedule = {
  released: '2026-11-12',
  url: 'https://www.federalreserve.gov/newsevents/pressreleases/monetary20261112a.htm',
  decisions: [
    '2027-01-27',
    '2027-03-17',
    '2027-04-28',
    '2027-06-09',
    '2027-07-28',
    '2027-09-15',
    '2027-11-17',
    '2028-01-26',
  ],
};
const confirmed = resolveCalendarEvents(calendarSchedule).filter(
  (event) => event.type === 'central-bank' && event.precision === 'day',
);

function decisionDates(bank: PricingBank, asOf: string) {
  const dates = new Map<string, { url: string; tentative: boolean }>();
  for (const event of confirmed) {
    const day = event.endDate ?? event.date;
    if (event.country === bank && day >= asOf)
      dates.set(day, { url: event.sources[0].url, tentative: false });
  }
  if (bank === 'US' && asOf >= fedSchedule.released) {
    for (const day of fedSchedule.decisions) {
      if (day >= asOf && !dates.has(day))
        dates.set(day, { url: fedSchedule.url, tentative: true });
    }
  }
  return dates;
}

function earlierDay(asOf: string, days: number) {
  const date = new Date(asOf);
  date.setUTCDate(date.getUTCDate() - days);
  if (days === 1) {
    while ([0, 6].includes(date.getUTCDay()))
      date.setUTCDate(date.getUTCDate() - 1);
  }
  return date.toISOString().slice(0, 10);
}

function bp(level?: number | null, reference?: number | null) {
  if (level == null || reference == null) return null;
  return Number(((level - reference) * 100).toFixed(6));
}

export function pricingCurve(
  rows: PricingRecord[],
  bank: PricingBank,
  asOf: string,
) {
  const day = earlierDay(asOf, 1);
  const week = earlierDay(asOf, 7);
  const snapshot = (date: string) =>
    new Map(
      rows
        .filter((r) => r.bank === bank && r.asOf === date && r.meeting >= asOf)
        .map((r) => [r.meeting, r]),
    );
  const current = snapshot(asOf);
  const priorDay = snapshot(day);
  const priorWeek = snapshot(week);
  const bases = new Set(
    [...current.values()].flatMap((row) =>
      row.base == null ? [] : [row.base],
    ),
  );
  const base = bases.size === 1 ? [...bases][0] : null;
  const dates = decisionDates(bank, asOf);
  const meetings = [...new Set([...dates.keys(), ...current.keys()])].sort();
  const points = meetings.map((meeting, index) => {
    const event = dates.get(meeting);
    const record = current.get(meeting);
    const rate = record?.rate ?? null;
    const previous = meetings[index - 1];
    // The shared calendar starts with the December decisions. A gap, or an extra
    // unverified date, cannot be attributed to a single policy meeting.
    const anchor =
      index === 0
        ? asOf >= fedSchedule.released
          ? base
          : null
        : dates.has(previous)
          ? current.get(previous)?.rate
          : null;
    return {
      meeting,
      event,
      record,
      rate,
      step: event ? bp(rate, anchor) : null,
      cumulative: bp(rate, base),
      dayChange: bp(rate, priorDay.get(meeting)?.rate),
      weekChange: bp(rate, priorWeek.get(meeting)?.rate),
      desk: record?.desk ?? null,
      broker: record?.broker ?? null,
      deskGap: bp(record?.desk, rate),
      brokerGap: bp(record?.broker, rate),
    };
  });
  return {
    points,
    base,
    conflict: bases.size > 1,
    quotes: current.size,
    day,
    week,
  };
}

export function policyForecast(
  data: CentralBankForecastData | undefined,
  bank: PricingBank,
  asOf: string,
) {
  const release = data?.banks[bank]?.releases.find(
    (r) => r.forecast_date <= asOf,
  );
  if (!release) return null;
  const baseline = release.scenarios.find((s) => s.scenario_key === 'baseline');
  const path = baseline?.paths.find(
    (p) => p.metric_id === 'policy_rate' && p.status === 'published',
  );
  return { release, path };
}

export function historicalLevel(
  history: [string, number][] | undefined,
  asOf: string,
) {
  return history?.findLast(([date]) => date <= asOf);
}

// A separate sensitivity estimate. Never use it to fill a meeting quote.
export function shortEndEstimate(
  bank: PricingBank,
  oneWeek?: [string, number],
  oneMonth?: [string, number],
) {
  if (
    !oneWeek ||
    !oneMonth ||
    oneWeek[0] !== oneMonth[0] ||
    !Number.isFinite(oneWeek[1]) ||
    !Number.isFinite(oneMonth[1])
  )
    return { reason: '缺少同日 1W 與 1M 報價。' };
  const date = oneWeek[0];
  if (date < fedSchedule.released)
    return { reason: '報價早於決議排程涵蓋期間。' };
  const meetings = [...decisionDates(bank, date)]
    .map(([meeting, event]) => ({
      meeting,
      event,
      days: (Date.parse(meeting) - Date.parse(date)) / 86400000,
    }))
    .filter((p) => p.days < 30);
  if (meetings.length !== 1) return { reason: '1M 期間未涵蓋唯一一場決議。' };
  const { days, meeting, event } = meetings[0];
  if (days <= 7) return { reason: '1W 尚未到期就有決議。' };
  const after = 30 - days - 1;
  if (after < 5) return { reason: '1M 會後計息不足 5 日。' };
  return {
    date,
    meeting,
    event,
    after,
    move: ((oneMonth[1] - oneWeek[1]) * 100 * 30) / after,
  };
}
