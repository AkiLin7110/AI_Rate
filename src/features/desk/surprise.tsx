import { useEffect, useMemo, useState } from 'react';
import { countryNames, Source } from '@/shared/workspace-helpers';
import type { Workspace } from '../workspace/workspace-types';
import { unifiedCalendarEvents } from '../calendar/calendar-data';
import { calendarCheckedAt } from '../calendar/calendar-schedule';
import { calendarCountries } from '../calendar/calendar-types';
import { useDeskRecords } from './desk-records';
import { surpriseHistory, surpriseSources } from './surprise-history';
import type { SurpriseRecord } from './desk-types';
import {
  calendarSeed,
  marketIndex,
  similarReleases,
  surpriseResults,
  taipeiMinute,
  type SurpriseResult,
  type SurpriseScale,
} from './surprise-data';

const schedule = unifiedCalendarEvents()
  .filter((e) => e.type === 'economic')
  .map((event) => ({ event, seed: calendarSeed(event) }));
const heading = 'font-semibold text-slate-900';
const note = 'text-xs leading-5 text-slate-500';
const scroll =
  'mt-3 max-h-72 overflow-auto [&_thead]:sticky [&_thead]:top-0 [&_thead]:bg-slate-50';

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
const releaseKey = (row: SurpriseResult) =>
  JSON.stringify([row.key, row.record.period, row.record.releaseAt]);
type Edit = ((seed: Partial<SurpriseRecord>) => void) | undefined;

export function SurpriseView({ workspace }: { workspace: Workspace | null }) {
  const [market, setMarket] = useState('all');
  const {
    rows,
    editor,
    edit: openEditor,
    ready,
    historical,
  } = useDeskRecords(
    'surprise',
    {
      market: calendarCountries.find((code) => code === market),
    },
    { rows: surpriseHistory, sources: surpriseSources },
  );
  const edit = ready ? openEditor : undefined;
  const [scale, setScale] = useState<SurpriseScale>('surveyZ');
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 60_000);
    return () => window.clearInterval(timer);
  }, []);
  const results = useMemo(() => surpriseResults(rows, now), [rows, now]);
  const visible = results.filter(
    (row) => market === 'all' || row.record.market === market,
  );
  const today = taipeiMinute(now).slice(0, 10);
  return (
    <div className="desk-view" aria-label="Economic Surprise">
      <section className="desk-panel">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-lg font-semibold">
              Economic Surprise · 經濟數據驚喜
            </h2>
            <p className="mt-1 text-sm text-slate-600">
              {rows.length
                ? '比較近 90 日各市場驚喜指數，點選市場查看公布前共識、初值與利率變動。'
                : '從排程或 Macro 帶入指標，補上公布前共識及初值後比較預期差，再登錄 2Y、10Y 與政策定價變動。'}
            </p>
          </div>
          {!!rows.length && (
            <select
              className="desk-input"
              aria-label="驚喜指數標準化方式"
              value={scale}
              onChange={(e) =>
                setScale(e.target.value === 'surveyZ' ? 'surveyZ' : 'historyZ')
              }
            >
              <option value="surveyZ">當期調查 Z</option>
              <option value="historyZ">歷史預期差 Z</option>
            </select>
          )}
        </div>
        <div className="mt-3 flex flex-wrap gap-2">
          {['all', ...calendarCountries].map((code) => {
            if (!rows.length)
              return (
                <button
                  key={code}
                  className={market === code ? 'desk-primary' : 'desk-button'}
                  aria-pressed={market === code}
                  onClick={() => setMarket(code)}
                >
                  {countryNames[code] ?? '全部市場'}
                </button>
              );
            const all = code === 'all';
            const index = marketIndex(results, code, scale, now);
            const next = schedule.find(
              ({ event }) => event.country === code && event.date >= today,
            )?.event;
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
                  {all ? rows.length : number(index.value, true, 2)}
                </strong>
                <span className={note} title={next?.title}>
                  {all
                    ? historical
                      ? '筆快照'
                      : '筆登錄'
                    : index.count
                      ? index.count + ' 筆有效'
                      : next
                        ? '排程 ' + next.date.slice(5).replace('-', '/')
                        : '無有效樣本'}
                </span>
              </button>
            );
          })}
        </div>
        {!!rows.length && (
          <p className={note + ' mt-3'}>
            截至台北 {stamp(taipeiMinute(now))}，各市場取有效 Z
            乘指標方向後的等權平均。無有效樣本時顯示「—」及下一個已收錄的排程日期。
          </p>
        )}
        <details className={note + ' mt-2'}>
          <summary className="cursor-pointer font-medium text-cyan-800">
            計算方式與資料要求
          </summary>
          預期差為首次公布值減公布前市場共識。調查 Z
          為預期差除以本次調查標準差。歷史 Z
          為預期差減過去均值，再除以樣本標準差，採同市場、同指標及同單位前 24
          筆有效公布，至少 5
          筆。標準差為零或資料不足時留空。方向只用於指數，失業率這類低於預期代表較強的指標可填
          −1。請將年增、月增及不同版本分開命名，並在來源註明共識及行情出處。
        </details>
      </section>
      {editor}
      {visible.length ? (
        <Releases rows={visible} all={results} edit={edit} />
      ) : rows.length ? (
        <p className={note}>此市場尚無登錄。</p>
      ) : null}
      <ReferenceData
        workspace={workspace}
        market={market}
        today={today}
        edit={edit}
      />
    </div>
  );
}

function Releases({
  rows,
  all,
  edit,
}: {
  rows: SurpriseResult[];
  all: SurpriseResult[];
  edit: Edit;
}) {
  const [selected, setSelected] = useState('');
  const [query, setQuery] = useState('');
  const filtered = rows.filter(({ record: r }) =>
    [r.indicator, r.period, r.releaseAt].some((v) =>
      v.toLowerCase().includes(query.trim().toLowerCase()),
    ),
  );
  const current =
    filtered.find((row) => releaseKey(row) === selected) ??
    filtered.find((row) => row.released) ??
    filtered.at(-1);
  return (
    <section className="desk-panel">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className={heading}>公布與預期差 · {filtered.length} 筆</h2>
        <input
          className="desk-input"
          type="search"
          aria-label="搜尋經濟公布"
          value={query}
          placeholder="指標、統計期或公布日期"
          onChange={(e) => setQuery(e.target.value)}
        />
      </div>
      <div className={scroll}>
        <table className="desk-table" aria-label="公布與預期差">
          <thead>
            <tr>
              {[
                '公布時間（台北）',
                '市場／指標',
                '統計期',
                '單位',
                '前值',
                '修正後',
                '修正幅度',
                '共識',
                '初值',
                '預期差',
                '調查 Z',
                '歷史 Z',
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
                      onClick={() => setSelected(releaseKey(row))}
                    >
                      {r.market} · {r.indicator}
                    </button>
                  </td>
                  <td>{r.period}</td>
                  <td>{r.unit}</td>
                  <td>{number(r.previous)}</td>
                  <td>{row.released ? number(r.revised) : '—'}</td>
                  <td>{delta(row.revision)}</td>
                  <td>{row.surveyReady ? number(r.consensus) : '—'}</td>
                  <td>{row.released ? number(row.actual) : '待公布'}</td>
                  <td className="font-semibold">{delta(row.error)}</td>
                  <td>{delta(row.surveyZ)}</td>
                  <td>{delta(row.historyZ)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {current ? (
        <Reaction row={current} all={all} edit={edit} />
      ) : (
        <p className={note}>查無符合的公布紀錄。</p>
      )}
    </section>
  );
}

function Reaction({
  row,
  all,
  edit,
}: {
  row: SurpriseResult;
  all: SurpriseResult[];
  edit: Edit;
}) {
  const r = row.record;
  const similar = similarReleases(all, row);
  const concurrent = all.filter(
    (other) => other !== row && other.time === row.time,
  );
  return (
    <div className="mt-4 space-y-2 border-t border-slate-200 pt-4 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className={heading}>
          {countryNames[r.market]} · {r.indicator} · {r.period}（{r.unit}）
        </h3>
        <button
          className="desk-button"
          disabled={!edit}
          onClick={() => edit?.(r)}
        >
          帶入公布與行情
        </button>
      </div>
      <div className="flex flex-wrap gap-x-5 gap-y-1 tabular-nums">
        <span>
          共識時間{' '}
          {row.surveyReady && r.consensusAt ? stamp(r.consensusAt) : '待核實'}
        </span>
        <span>
          預測區間{' '}
          {row.surveyReady && r.low != null && r.high != null
            ? number(r.low) + ' ～ ' + number(r.high)
            : '—'}{' '}
          {row.range}
        </span>
        <span>調查標準差 {row.surveyReady ? number(r.sd) : '—'}</span>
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
                  <th>政策定價</th>
                </tr>
              </thead>
              <tbody>
                {row.moves.map((move) => (
                  <tr key={move.window}>
                    <td>
                      {move.window === 'Close'
                        ? '收盤'
                        : '+' + move.window + ' 分'}
                    </td>
                    <td>{delta(move.two)}</td>
                    <td>{delta(move.ten)}</td>
                    <td>{delta(move.slope)}</td>
                    <td>{delta(move.policy)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className={note}>
            以公布前 5 分鐘為基準。
            {r.policyLabel && '政策定價採 ' + r.policyLabel + '。'}
            盤中與收盤變動需另行登錄，可能受其他消息影響，缺值不以日線補齊。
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
                    <th>政策定價</th>
                    <th>期限</th>
                  </tr>
                </thead>
                <tbody>
                  {similar.map((item) => {
                    const move = item.moves[1];
                    return (
                      <tr key={releaseKey(item)}>
                        <td>{item.record.releaseAt.slice(0, 10)}</td>
                        <td>{delta(item.error)}</td>
                        <td>{delta(move.two)}</td>
                        <td>{delta(move.ten)}</td>
                        <td>{delta(move.policy)}</td>
                        <td>{item.record.policyLabel || '—'}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
          <p className={note}>
            同市場、指標及單位，取先前預期差同號且最接近的 5 筆。
          </p>
        </div>
      </div>
    </div>
  );
}

function ReferenceData({
  market,
  workspace,
  today,
  edit,
}: {
  market: string;
  workspace: Workspace | null;
  today: string;
  edit: Edit;
}) {
  const [past, setPast] = useState(false);
  const [query, setQuery] = useState('');
  const events = schedule.filter(
    ({ event }) =>
      (market === 'all' || event.country === market) &&
      (past ? event.date < today : event.date >= today),
  );
  const series = workspace?.series.filter(
    (s) =>
      (market === 'all' || s.country === market) &&
      s.latest.status === 'verified' &&
      s.latest.value != null &&
      !s.series_id.startsWith('MACRO_') &&
      (s.label + ' ' + s.series_id)
        .toLowerCase()
        .includes(query.trim().toLowerCase()),
  );
  return (
    <div className="grid min-w-0 gap-4 xl:grid-cols-2">
      <section className="desk-panel">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className={heading}>經濟發布排程 · {events.length} 筆</h2>
          <button className="desk-button" onClick={() => setPast(!past)}>
            {past ? '查看今日起排程' : '查看過去排程'}
          </button>
        </div>
        <p className={note}>
          行事曆核對於 {calendarCheckedAt}
          。日期沿用來源所在地，僅已核實美東或英國時間者換算台北時間。
        </p>
        <div className={scroll}>
          <table className="desk-table" aria-label="經濟發布排程">
            <thead>
              <tr>
                <th>當地日期</th>
                <th>台北時間</th>
                <th>市場／發布</th>
                <th>登錄</th>
              </tr>
            </thead>
            <tbody>
              {(past ? events.reverse() : events).map(({ event, seed }) => (
                <tr key={event.id}>
                  <td>{event.date}</td>
                  <td>{seed.releaseAt?.slice(11) ?? '待核對'}</td>
                  <td>
                    <div className="min-w-32 max-w-60 whitespace-normal">
                      {event.country} ·{' '}
                      <Source label={event.title} url={event.sources[0].url} />
                    </div>
                  </td>
                  <td>
                    <button
                      className="desk-button"
                      aria-label={'帶入排程 ' + event.title}
                      disabled={!edit}
                      onClick={() => edit?.(seed)}
                    >
                      帶入
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {!events.length && <p className={note}>此範圍無已核實排程。</p>}
        </div>
      </section>
      <section className="desk-panel">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className={heading}>Macro 最新版本參考</h2>
          <input
            className="desk-input"
            type="search"
            placeholder="搜尋總經指標"
            aria-label="搜尋總經指標"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>
        <p className={note}>
          已核實數值可能經過修訂，僅帶入市場、指標、統計期與單位。請另查初值與公布前共識。
        </p>
        <div className={scroll}>
          <table className="desk-table" aria-label="總經最新版本">
            <thead>
              <tr>
                <th>市場／指標</th>
                <th>統計期</th>
                <th>最新值</th>
                <th>登錄</th>
              </tr>
            </thead>
            <tbody>
              {series?.map(({ country, label, series_id, latest }) => {
                const code = calendarCountries.find((c) => c === country);
                return (
                  code && (
                    <tr key={latest.id}>
                      <td>
                        <div className="min-w-32 max-w-60 whitespace-normal">
                          {code} ·{' '}
                          {latest.source_url ? (
                            <Source label={label} url={latest.source_url} />
                          ) : (
                            label
                          )}
                        </div>
                      </td>
                      <td>{latest.period}</td>
                      <td>
                        {number(latest.value)} {latest.unit}
                      </td>
                      <td>
                        <button
                          className="desk-button"
                          aria-label={'帶入指標 ' + label}
                          disabled={!edit}
                          onClick={() =>
                            edit?.({
                              market: code,
                              indicator: label + ' (' + series_id + ')',
                              period: latest.period,
                              unit: latest.unit,
                            })
                          }
                        >
                          帶入
                        </button>
                      </td>
                    </tr>
                  )
                );
              })}
            </tbody>
          </table>
          {!series?.length && (
            <p className={note}>
              {workspace ? '查無已核實序列。' : '總經快照尚未載入。'}
            </p>
          )}
        </div>
      </section>
    </div>
  );
}
