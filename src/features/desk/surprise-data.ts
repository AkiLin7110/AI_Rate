import type { CalendarEvent } from '../calendar/calendar-types';
import type { SurpriseRecord } from './desk-types';

export type SurpriseScale = 'surveyZ' | 'historyZ';

export function taipeiMinute(at: number) {
  return new Date(at + 8 * 3600_000).toISOString().slice(0, 16);
}

// Only the two explicitly timed schedules in the verified snapshot are mapped.
// Dates without a clock and zone stay local dates, never midnight releases.
export function calendarSeed(event: CalendarEvent): Partial<SurpriseRecord> {
  const [indicator, period] = event.title.split(/[（）]/);
  const seed: Partial<SurpriseRecord> = {
    market: event.country,
    indicator,
    period: period && !period.includes('版') ? period : '',
    source: '排程 ' + event.sources[0].url,
  };
  const slot =
    event.country === 'US' && event.detail.includes('08:30美東時間')
      ? ['America/New_York', '08:30']
      : event.country === 'UK' && event.detail.includes('07:00英國時間')
        ? ['Europe/London', '07:00']
        : null;
  if (slot && event.precision === 'day') {
    const offset = new Intl.DateTimeFormat('en', {
      timeZone: slot[0],
      timeZoneName: 'longOffset',
    })
      .formatToParts(new Date(event.date + 'T12:00:00Z'))
      .find((part) => part.type === 'timeZoneName')?.value;
    if (offset)
      seed.releaseAt = taipeiMinute(
        Date.parse(event.date + 'T' + slot[1] + (offset.slice(3) || 'Z')),
      );
  }
  return seed;
}

function difference(a: number | null, b: number | null) {
  if (a == null || b == null || !Number.isFinite(a - b)) return null;
  return Number((a - b).toPrecision(12));
}

function historicalZ(error: number | null, history: number[]) {
  if (
    error == null ||
    history.length < 5 ||
    Math.max(...history) === Math.min(...history)
  )
    return null;
  const mean = history.reduce((sum, n) => sum + n, 0) / history.length;
  const variance =
    history.reduce((sum, n) => sum + (n - mean) ** 2, 0) / (history.length - 1);
  return variance > 0 ? (error - mean) / Math.sqrt(variance) : null;
}

const windows = [5, 30, 120, 'Close'] as const;

function reactions(row: SurpriseRecord, elapsed: number) {
  return windows.map((window) => {
    const ready = elapsed >= (window === 'Close' ? 0 : window);
    const two = ready ? row[`two${window}`] : null;
    const ten = ready ? row[`ten${window}`] : null;
    const policy = ready && row.policyLabel ? row[`policy${window}`] : null;
    return { window, two, ten, policy, slope: difference(ten, two) };
  });
}

export function surpriseResults(records: SurpriseRecord[], now: number) {
  const history = new Map<string, { time: number; error: number }[]>();
  return [...records]
    .sort((a, b) => a.releaseAt.localeCompare(b.releaseAt))
    .map((record) => {
      const {
        market,
        indicator,
        unit,
        releaseAt,
        consensusAt,
        consensus,
        low,
        high,
        sd,
      } = record;
      const key = JSON.stringify([market, indicator, unit]);
      const time = Date.parse(releaseAt + '+08:00');
      const snapshot = consensusAt ? Date.parse(consensusAt + '+08:00') : NaN;
      const released = time <= now;
      const surveyReady =
        snapshot < time &&
        snapshot <= now &&
        (low == null || high == null || low <= high) &&
        (consensus == null || low == null || low <= consensus) &&
        (consensus == null || high == null || high >= consensus);
      const actual = released ? record.actual : null;
      const error = surveyReady ? difference(actual, consensus) : null;
      const revision = released
        ? difference(record.revised, record.previous)
        : null;
      const series = history.get(key) ?? [];
      const prior: number[] = [];
      for (let i = series.length - 1; i >= 0 && prior.length < 24; i--) {
        if (series[i].time < time) prior.push(series[i].error);
      }
      if (error != null) {
        series.push({ time, error });
        history.set(key, series);
      }
      const range =
        !surveyReady || actual == null || low == null || high == null
          ? null
          : actual > high
            ? '高於上緣'
            : actual < low
              ? '低於下緣'
              : '區間內';
      return {
        record,
        key,
        time,
        released,
        surveyReady,
        actual,
        error,
        revision,
        range,
        surveyZ: error != null && sd != null && sd > 0 ? error / sd : null,
        historyZ: historicalZ(error, prior),
        sample: prior.length,
        moves: reactions(record, (now - time) / 60_000),
      };
    })
    .reverse();
}

export type SurpriseResult = ReturnType<typeof surpriseResults>[number];

export function marketIndex(
  rows: SurpriseResult[],
  market: string,
  scale: SurpriseScale,
  now: number,
) {
  const scores = rows.flatMap((row) => {
    const z = row[scale];
    return row.record.market === market &&
      row.time <= now &&
      row.time > now - 90 * 86400_000 &&
      z != null &&
      Number.isFinite(z)
      ? [z * row.record.direction]
      : [];
  });
  return {
    count: scores.length,
    value: scores.length
      ? scores.reduce((sum, n) => sum + n, 0) / scores.length
      : null,
  };
}

export function similarReleases(
  rows: SurpriseResult[],
  current: SurpriseResult,
) {
  const error = current.error;
  if (error == null) return [];
  return rows
    .filter(
      (row) =>
        row.key === current.key &&
        row.time < current.time &&
        row.error != null &&
        Math.sign(row.error) === Math.sign(error),
    )
    .sort(
      (a, b) =>
        Math.abs(a.error! - error) - Math.abs(b.error! - error) ||
        b.time - a.time,
    )
    .slice(0, 5);
}
