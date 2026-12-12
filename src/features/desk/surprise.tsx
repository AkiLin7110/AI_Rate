import { useEffect, useMemo, useState } from 'react';
import { RefreshCw } from 'lucide-react';
import { errorMessage } from '@/shared/api-client';
import { countryNames } from '@/shared/workspace-helpers';
import { calendarCountries } from '../calendar/calendar-types';
import {
  loadSurpriseMoves,
  marketIndex,
  reactions,
  similarReleases,
  surpriseResults,
  syncSurprise,
  taipeiMinute,
  type SurpriseFeed,
  type SurpriseMoves,
  type SurpriseResult,
  type SurpriseScale,
} from './surprise-data';

const heading = 'font-semibold text-slate-900';
const note = 'text-xs leading-5 text-slate-500';
const scroll =
  'mt-3 max-h-80 overflow-auto [&_thead]:sticky [&_thead]:top-0 [&_thead]:bg-slate-50';

function number(value: number | null, signed = false, digits = 4) {
  return value == null || !Number.isFinite(value)
    ? '—'
    : value.toLocaleString('en-US', {
        maximumFractionDigits: digits,
        signDisplay: signed ? 'exceptZero' : 'auto',
      });
}
const delta = (value: number | null) => number(value, true, 3);
const stamp = (at: string) => at.replace('T', ' ');
function fetched(at: string | null) {
  const ms = Date.parse(at ?? '');
  return Number.isFinite(ms) ? stamp(taipeiMinute(ms)) : '—';
}
const releaseKey = (row: SurpriseResult) =>
  JSON.stringify([row.key, row.record.period, row.record.releaseAt]);

function useSurpriseFeed() {
  const [feed, setFeed] = useState<SurpriseFeed | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [refresh, setRefresh] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    let timer: number;
    let due = 0;
    let mode: Parameters<typeof syncSurprise>[0] = refresh ? 'force' : 'open';
    async function update() {
      if (Date.now() < due || document.visibilityState === 'hidden') return;
      window.clearTimeout(timer);
      due = Infinity;
      setLoading(true);
      try {
        const result = await syncSurprise(mode, controller.signal, setFeed);
        if (!result || controller.signal.aborted) return;
        setError('');
        mode = result.refreshing ? 'poll' : 'auto';
      } catch (reason) {
        if (controller.signal.aborted) return;
        setError(errorMessage(reason));
        mode = 'open';
      }
      setLoading(false);
      const delay = mode === 'poll' ? 2000 : 300_000;
      due = Date.now() + delay;
      timer = window.setTimeout(update, delay);
    }
    void update();
    document.addEventListener('visibilitychange', update);
    return () => {
      controller.abort();
      window.clearTimeout(timer);
      document.removeEventListener('visibilitychange', update);
    };
  }, [refresh]);
  return {
    feed,
    error,
    busy: loading || (!!feed?.refreshing && !error),
    refresh: () => setRefresh((id) => id + 1),
  };
}

export function SurpriseView() {
  const { feed, error, busy, refresh } = useSurpriseFeed();
  const cached =
    !busy &&
    !!feed?.attemptedAt &&
    (!feed.updatedAt || feed.attemptedAt > feed.updatedAt);
  const [market, setMarket] = useState('all');
  const [scale, setScale] = useState<SurpriseScale>('historyZ');
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 60_000);
    return () => window.clearInterval(timer);
  }, []);
  const results = useMemo(
    () => surpriseResults(feed?.rows ?? [], now),
    [feed, now],
  );
  const visible = results.filter(
    (row) => market === 'all' || row.record.market === market,
  );
  return (
    <div className="desk-view" aria-label="Economic Surprise">
      <section className="desk-panel">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-lg font-semibold">
              Economic Surprise · 經濟數據驚喜
            </h2>
            <p className="mt-1 text-sm text-slate-600">
              Bloomberg 公布值與調查中位數 · 近 90 日驚喜指數
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <select
              className="desk-input"
              aria-label="驚喜指數標準化方式"
              value={scale}
              onChange={(e) =>
                setScale(e.target.value === 'surveyZ' ? 'surveyZ' : 'historyZ')
              }
            >
              <option value="historyZ">歷史預期差 Z</option>
              <option value="surveyZ">當期調查 Z</option>
            </select>
            <button className="desk-primary" onClick={refresh} disabled={busy}>
              <RefreshCw
                size={15}
                className={busy ? 'animate-spin' : ''}
                aria-hidden
              />
              更新 Bloomberg
            </button>
          </div>
        </div>
        <output
          className="mt-3 block rounded-lg bg-slate-50 p-3 text-sm text-slate-700 [overflow-wrap:anywhere]"
          aria-label="Bloomberg 同步狀態"
        >
          <div className="flex flex-wrap gap-x-5 gap-y-1">
            <span className="font-medium">
              {busy
                ? '正在同步 Bloomberg…'
                : error
                  ? '同步中斷'
                  : cached
                    ? 'Bloomberg 未更新'
                    : 'Bloomberg 自動同步'}
            </span>
            <span>上次成功（台北） {fetched(feed?.updatedAt ?? null)}</span>
            {!!feed?.total && (
              <span>
                有資料的指標 {feed.covered} / {feed.total}
              </span>
            )}
          </div>
          {error ? (
            <p className="mt-1 text-amber-800" role="alert">
              {error} {results.length > 0 && '顯示上次載入的資料。'}
            </p>
          ) : (
            feed?.message && (
              <p
                className={
                  cached || feed.missing.length || !feed.updatedAt
                    ? 'mt-1 text-amber-800'
                    : 'mt-1'
                }
              >
                {feed.message}
              </p>
            )
          )}
          <div className={note + ' mt-1'}>
            {feed?.attemptedAt &&
              '最近嘗試（台北） ' + fetched(feed.attemptedAt) + ' · '}
            瀏覽時每 5 分鐘檢查一次，平時每 30 分鐘更新，公布前後加密至每 5
            分鐘。
          </div>
          {!!feed?.missing.length && (
            <details className="mt-1 text-xs leading-5 text-amber-800">
              <summary className="cursor-pointer">
                查看缺少的指標（{feed.missing.length}）
              </summary>
              {feed.missing.join('、')}
            </details>
          )}
        </output>
        <nav className="mt-3 flex flex-wrap gap-2" aria-label="經濟數據市場">
          {['all', ...calendarCountries].map((code) => {
            const all = code === 'all';
            const index = marketIndex(results, code, scale, now);
            const count = all
              ? results.length
              : results.filter((r) => r.record.market === code).length;
            return (
              <button
                key={code}
                aria-pressed={market === code}
                onClick={() => setMarket(code)}
                className="min-w-24 flex-1 rounded-lg border border-slate-200 p-3 text-left hover:border-cyan-500 aria-pressed:border-cyan-600 aria-pressed:bg-cyan-50"
              >
                <span className="block text-xs text-slate-600">
                  {countryNames[code] ?? '全部市場'}
                </span>
                <strong className="block text-xl tabular-nums text-slate-900">
                  {all ? count : number(index.value, true, 2)}
                </strong>
                <span className={note}>
                  {all
                    ? '筆資料'
                    : index.count
                      ? index.count + ' 筆有效'
                      : count
                        ? count + ' 筆 · 缺 Z'
                        : '無資料'}
                </span>
              </button>
            );
          })}
        </nav>
        <p className={note + ' mt-3'}>
          各市場取有效 Z
          乘以指標方向後的等權平均。資料不足時仍可查看單次預期差。欄位缺值以「—」表示。
        </p>
        <details className={note + ' mt-2'}>
          <summary className="cursor-pointer font-medium text-cyan-800">
            資料來源與計算方式
          </summary>
          Bloomberg 同一代碼、同次公布的 ACTUAL_RELEASE 減 BN_SURVEY_MEDIAN
          即為預期差。歷史調查不提供截止時刻。調查 Z
          為預期差除以當期調查標準差。歷史 Z
          為預期差減過去均值，再除以樣本標準差，採同市場、同指標、同代碼及同單位前
          24 筆有效公布，至少 5 筆。標準差為零或資料不足時留空。
          失業率等反向指標的 Z 乘以 −1
          後彙入市場指數。前值採前一期初值。僅有公布日的資料沿用 Bloomberg
          日期，有時分者顯示台北時間。
        </details>
      </section>
      {visible.length ? (
        <Releases key={market} rows={visible} all={results} />
      ) : (
        !busy && (
          <p className="desk-panel text-sm text-slate-600">
            {results.length
              ? '此市場尚無 Bloomberg 資料。'
              : '尚無 Bloomberg 公布資料。請確認終端機連線及資料權限。'}
          </p>
        )
      )}
    </div>
  );
}

function Releases({
  rows,
  all,
}: {
  rows: SurpriseResult[];
  all: SurpriseResult[];
}) {
  const [selected, setSelected] = useState('');
  const [quotes, setQuotes] = useState<Record<string, SurpriseMoves>>({});
  const [query, setQuery] = useState('');
  const [tab, setTab] = useState<string | null>(null);
  const [limit, setLimit] = useState(100);
  const search = query.trim().toLowerCase();
  const found = rows.filter(({ record: r }) =>
    [r.indicator, r.ticker, r.period, r.releaseAt].some((v) =>
      v.toLowerCase().includes(search),
    ),
  );
  const published = found.filter((row) => row.actual != null);
  const upcoming = found.filter((row) => !row.released).reverse();
  const unavailable = found.filter((row) => row.released && row.actual == null);
  const groups = [
    { label: '已公布', items: published },
    { label: '待公布', items: upcoming },
    { label: '缺公布值', items: unavailable },
  ];
  const active =
    groups.find((g) => g.label === tab && g.items.length) ??
    groups.find((g) => g.items.length) ??
    groups[0];
  const matching = active.items;
  const filtered = matching.slice(0, limit);
  const current =
    filtered.find((row) => releaseKey(row) === selected) ??
    filtered.find((row) => row.actual != null) ??
    filtered[0];
  const requested =
    current &&
    selected === releaseKey(current) &&
    !current.blocked &&
    !quotes[selected];
  const ticker = current?.record.ticker;
  const releaseAt = current?.record.releaseAt;
  useEffect(() => {
    if (!requested) return;
    const controller = new AbortController();
    const receive = (response: SurpriseMoves) => {
      if (!controller.signal.aborted) {
        setQuotes((previous) => ({ ...previous, [selected]: response }));
      }
    };
    void loadSurpriseMoves(ticker, releaseAt, controller.signal)
      .then(receive)
      .catch((reason) =>
        receive({ moves: {}, sources: [], message: errorMessage(reason) }),
      );
    return () => controller.abort();
  }, [requested, selected, ticker, releaseAt]);
  return (
    <section className="desk-panel">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className={heading}>公布與預期差 · {matching.length} 筆</h2>
        <div className="flex flex-wrap gap-2">
          {groups.map((group) => (
            <button
              key={group.label}
              className={group === active ? 'desk-primary' : 'desk-button'}
              aria-pressed={group === active}
              disabled={!group.items.length}
              onClick={() => {
                setTab(group.label);
                setLimit(100);
              }}
            >
              {group.label} {group.items.length}
            </button>
          ))}
        </div>
        <input
          className="desk-input"
          type="search"
          aria-label="搜尋經濟公布"
          value={query}
          placeholder="指標、代碼、統計期或公布日"
          onChange={(e) => {
            setQuery(e.target.value);
            setTab(null);
            setLimit(100);
          }}
        />
      </div>
      <div className={scroll}>
        <table className="desk-table" aria-label="公布與預期差">
          <thead>
            <tr>
              {[
                '公布日／台北時間',
                '市場／指標',
                '統計期',
                '單位',
                '共識',
                '初值',
                '預期差',
                '歷史 Z',
                '調查 Z',
                '前值',
                '修正後',
                '修正幅度',
                'Bloomberg 代碼',
              ].map((label) => (
                <th key={label}>{label}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {filtered.map((row) => {
              const r = row.record;
              return (
                <tr
                  key={releaseKey(row)}
                  className={current === row ? 'bg-cyan-50' : ''}
                >
                  <td>{stamp(r.releaseAt)}</td>
                  <td>
                    <button
                      className="font-medium text-cyan-800 underline"
                      aria-pressed={current === row}
                      onClick={() => {
                        const id = releaseKey(row);
                        setSelected(id);
                        setQuotes((previous) => {
                          const copy = { ...previous };
                          delete copy[id];
                          return copy;
                        });
                      }}
                    >
                      {r.market} · {r.indicator}
                    </button>
                  </td>
                  <td>{r.period || '—'}</td>
                  <td>{r.unit}</td>
                  <td>{row.surveyReady ? number(r.consensus) : '—'}</td>
                  <td>{row.released ? number(row.actual) : '待公布'}</td>
                  <td className="font-semibold">{delta(row.error)}</td>
                  <td>{delta(row.historyZ)}</td>
                  <td>{delta(row.surveyZ)}</td>
                  <td>{number(r.previous)}</td>
                  <td>{row.released ? number(r.revised) : '—'}</td>
                  <td>{delta(row.revision)}</td>
                  <td>{r.ticker}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {matching.length > limit && (
        <button
          className="desk-button mt-2"
          onClick={() => setLimit((n) => n + 100)}
        >
          載入更多（已顯示 {filtered.length} / {matching.length}）
        </button>
      )}
      {current ? (
        <Reaction
          row={current}
          all={all}
          quotes={quotes}
          requested={requested}
        />
      ) : (
        <p className={note}>查無符合的公布紀錄。</p>
      )}
    </section>
  );
}

function Reaction({
  row,
  all,
  quotes,
  requested,
}: {
  row: SurpriseResult;
  all: SurpriseResult[];
  quotes: Record<string, SurpriseMoves>;
  requested: boolean;
}) {
  const r = row.record;
  const quote = row.blocked ? undefined : quotes[releaseKey(row)];
  const combined = { ...r, ...quote?.moves };
  const moves = reactions(combined, row.elapsed);
  const similar = similarReleases(all, row);
  const concurrent = all.filter(
    (other) => row.time != null && other !== row && other.time === row.time,
  );
  return (
    <div className="mt-4 space-y-2 border-t border-slate-200 pt-4 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className={heading}>
          {countryNames[r.market]} · {r.indicator}（{r.unit}） ·{' '}
          {stamp(r.releaseAt)}
        </h3>
        <span className={note}>
          {r.ticker} · 取得時間（台北） {fetched(r.fetchedAt)}
        </span>
      </div>
      <div className="flex flex-wrap gap-x-5 gap-y-1 tabular-nums">
        {row.surveyReady && r.consensusAt && (
          <span>共識時間 {stamp(r.consensusAt)}</span>
        )}
        <span>
          預測區間{' '}
          {row.surveyReady && r.low != null && r.high != null
            ? number(r.low) + ' ～ ' + number(r.high)
            : '—'}{' '}
          {row.range}
        </span>
        <span>調查標準差 {row.surveyReady ? number(r.sd) : '—'}</span>
        <span>調查家數 {row.surveyReady ? number(r.surveyCount) : '—'}</span>
        <span>歷史樣本 {row.sample} 筆</span>
        <span>指數方向 {r.direction === -1 ? '反向' : '正向'}</span>
      </div>
      <p className={note + ' break-all'}>資料來源 · {r.source}</p>
      {concurrent.length > 0 && (
        <p className="text-xs text-amber-800">
          同時公布的其他紀錄 ·{' '}
          {concurrent
            .map((item) => item.record.market + ' ' + item.record.indicator)
            .join('、')}
        </p>
      )}
      <div className="grid gap-4 xl:grid-cols-2">
        <div className="min-w-0">
          <h4 className={heading}>事件窗變動（bp）</h4>
          <div className="overflow-x-auto">
            <table className="desk-table" aria-label="事件窗變動">
              <thead>
                <tr>
                  <th>時間</th>
                  <th>2Y</th>
                  <th>10Y</th>
                  <th>10Y − 2Y</th>
                  <th>政策代理</th>
                </tr>
              </thead>
              <tbody>
                {moves
                  .filter((move) => move.window !== 'Close')
                  .map((move) => (
                    <tr key={move.window}>
                      <td>+{move.window} 分</td>
                      <td>{delta(move.two)}</td>
                      <td>{delta(move.ten)}</td>
                      <td>{delta(move.slope)}</td>
                      <td>{delta(move.policy)}</td>
                    </tr>
                  ))}
              </tbody>
            </table>
          </div>
          <output
            className={note + ' block [overflow-wrap:anywhere]'}
            aria-label="事件窗行情狀態"
          >
            {row.blocked ??
              (quote
                ? quote.message
                : requested
                  ? '正在讀取 Bloomberg 盤中行情…'
                  : '點選上方指標即可查詢 Bloomberg 盤中行情。')}
            {quote?.sources?.length ? ' ' + quote.sources.join('、') : ''}
          </output>
          <p className={note}>
            以公布前 5 分鐘為基準。
            {combined.policyLabel &&
              '政策代理採 ' + combined.policyLabel + '。'}
            缺值不以日線補齊。
          </p>
        </div>
        <div className="min-w-0">
          <h4 className={heading}>相似公布 · 30 分鐘變動（bp）</h4>
          {!similar.length ? (
            <p className={note}>尚無可比較的歷史預期差。</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="desk-table" aria-label="相似公布">
                <thead>
                  <tr>
                    <th>公布日</th>
                    <th>預期差</th>
                    <th>2Y</th>
                    <th>10Y</th>
                    <th>政策代理</th>
                    <th>期限</th>
                  </tr>
                </thead>
                <tbody>
                  {similar.map((item) => {
                    const previous = {
                      ...item.record,
                      ...quotes[releaseKey(item)]?.moves,
                    };
                    const move = reactions(previous, item.elapsed)[1];
                    return (
                      <tr key={releaseKey(item)}>
                        <td>{item.record.releaseAt.slice(0, 10)}</td>
                        <td>{delta(item.error)}</td>
                        <td>{delta(move.two)}</td>
                        <td>{delta(move.ten)}</td>
                        <td>{delta(move.policy)}</td>
                        <td>{previous.policyLabel || '—'}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
          <p className={note}>
            同市場、同指標、同代碼及同單位，取先前預期差同號且最接近的 5 筆。
          </p>
        </div>
      </div>
    </div>
  );
}
