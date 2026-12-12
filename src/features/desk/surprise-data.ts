import { request } from '@/shared/api-client';
import type { SurpriseRecord } from './desk-types';

export type SurpriseScale = 'surveyZ' | 'historyZ';
export type SurpriseFeed = {
  rows: SurpriseRecord[];
  refreshing: boolean;
  updatedAt: string | null;
  attemptedAt: string | null;
  message: string;
  total: number;
  covered: number;
  missing: string[];
  intraday: {
    total: number;
    complete: number;
    available: number;
    updatedAt: string | null;
    message: string;
  };
};

// The previous endpoint returned user-entered rows without any feed metadata.
// Never treat those rows as Bloomberg observations after a partial deployment.
export function checkSurpriseFeed(feed: SurpriseFeed) {
  if (
    typeof feed?.refreshing !== 'boolean' ||
    !Number.isInteger(feed.intraday?.total) ||
    !Number.isInteger(feed.intraday?.complete) ||
    !Number.isInteger(feed.intraday?.available) ||
    !Array.isArray(feed.missing) ||
    !Array.isArray(feed.rows) ||
    !feed.rows.every((row) => row?.ticker && row.fetchedAt)
  )
    throw new Error('未收到 Bloomberg 資料來源與同步狀態，請確認服務版本。');
  return feed;
}

export async function readSurpriseCache(signal: AbortSignal) {
  const feed = checkSurpriseFeed(
    await request<SurpriseFeed>('/desk/surprise', {
      signal,
      cache: 'no-store',
    }),
  );
  if (signal.aborted) return;
  return feed;
}

export function pollDelay(feed: SurpriseFeed) {
  return feed.refreshing || feed.intraday.complete < feed.intraday.total
    ? 5000
    : 60_000;
}

export function taipeiMinute(at: number) {
  return new Date(at + 8 * 3600_000).toISOString().slice(0, 16);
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

const windows = [5, 30, 120] as const;

function reactions(row: SurpriseRecord, elapsed: number) {
  return windows.map((window) => {
    const ready = elapsed >= window;
    const two = ready ? row[`two${window}`] : null;
    const ten = ready ? row[`ten${window}`] : null;
    const policy = ready && row.policyLabel ? row[`policy${window}`] : null;
    return { window, two, ten, policy, slope: difference(ten, two) };
  });
}

function moveDescription(
  record: SurpriseRecord,
  released: boolean,
  elapsed: number,
) {
  if (!released) return '待公布。';
  if (record.actual == null) return '尚未取得公布值。';
  if (record.moveStatus === 'no_time' || elapsed < 0)
    return '缺少公布時刻，無法定位事件窗。';
  if (elapsed < 5) return '公布後滿 5 分鐘才有第一個事件窗。';
  switch (record.moveStatus) {
    case 'ready':
      return '已取得到期的 2Y 與 10Y 行情。';
    case 'partial':
      return '已完成查詢，部分事件窗缺少基準或對應分鐘報價。';
    case 'empty':
      return '已完成查詢，Bloomberg 未提供可配對的分鐘報價。';
    case 'pending':
      return '等待背景更新到期的事件窗。';
    default:
      return '尚無事件窗查詢狀態。';
  }
}

function strictlyEarlier(before: string, after: string) {
  // A date-only observation cannot be ordered relative to a same-day release.
  if (before.length === 10 || after.length === 10)
    return before.slice(0, 10) < after.slice(0, 10);
  return before < after;
}

export function surpriseResults(records: SurpriseRecord[], now: number) {
  const history = new Map<string, { releaseAt: string; error: number }[]>();
  const today = taipeiMinute(now).slice(0, 10);
  return [...records]
    .sort((a, b) => a.releaseAt.localeCompare(b.releaseAt))
    .map((record) => {
      const {
        market,
        ticker,
        indicator,
        unit,
        releaseAt,
        consensusAt,
        consensus,
        low,
        high,
        sd,
      } = record;
      const key = JSON.stringify([market, ticker, indicator, unit]);
      const dateOnly = releaseAt.length === 10;
      const time = dateOnly ? null : Date.parse(releaseAt + '+08:00');
      const snapshot = consensusAt ? Date.parse(consensusAt + '+08:00') : NaN;
      const released = time == null ? releaseAt <= today : time <= now;
      // A historical Bloomberg consensus is paired to the release by ticker
      // and date. It does not imply any particular survey cutoff time.
      const surveyReady =
        (consensusAt == null ||
          (snapshot <= now && strictlyEarlier(consensusAt, releaseAt))) &&
        (low == null || high == null || low <= high) &&
        (consensus == null || low == null || low <= consensus) &&
        (consensus == null || high == null || high >= consensus);
      const actual = released ? record.actual : null;
      const elapsed =
        time == null || !released || actual == null
          ? -1
          : (now - time) / 60_000;
      const error = surveyReady ? difference(actual, consensus) : null;
      const revision = released
        ? difference(record.revised, record.previous)
        : null;
      const series = history.get(key) ?? [];
      const prior: number[] = [];
      for (let i = series.length - 1; i >= 0 && prior.length < 24; i--) {
        if (strictlyEarlier(series[i].releaseAt, releaseAt))
          prior.push(series[i].error);
      }
      if (error != null) {
        series.push({ releaseAt, error });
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
        moveMessage: moveDescription(record, released, elapsed),
        moves: reactions(record, elapsed),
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
  const start = now - 90 * 86400_000;
  const startDate = taipeiMinute(start).slice(0, 10);
  const scores = rows.flatMap((row) => {
    const z = row[scale];
    return row.record.market === market &&
      row.released &&
      (row.time == null
        ? row.record.releaseAt > startDate
        : row.time <= now && row.time > start) &&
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
        strictlyEarlier(row.record.releaseAt, current.record.releaseAt) &&
        row.error != null &&
        Math.sign(row.error) === Math.sign(error),
    )
    .sort(
      (a, b) =>
        Math.abs(a.error! - error) - Math.abs(b.error! - error) ||
        b.record.releaseAt.localeCompare(a.record.releaseAt),
    )
    .slice(0, 5);
}
