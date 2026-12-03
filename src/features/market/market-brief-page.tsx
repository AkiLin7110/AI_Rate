import { useEffect, useState } from 'react';
import { ExternalLink, Newspaper, RefreshCw } from 'lucide-react';
import { errorMessage, request } from '@/shared/api-client';
import { Button } from '@/shared/ui/button-control';
import { Input } from '@/shared/ui/input-control';
import type {
  BriefItem,
  BriefReaction,
  BriefRefresh,
  BriefRegion,
  BriefSource,
  MarketBrief,
} from './market-brief-types';

const REGIONS: BriefRegion[] = ['Global', 'UK', 'EUR'];
const panel = 'rounded-2xl border border-slate-200 bg-white p-4';

export function briefToday() {
  return new Date().toLocaleDateString('sv-SE', { timeZone: 'Asia/Taipei' });
}

export function briefTime(value: string | null) {
  if (!value) return '尚無紀錄';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat('sv-SE', {
    timeZone: 'Asia/Taipei',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  }).format(date);
}

export function briefUrl(value: string | null) {
  if (!value) return null;
  try {
    const url = new URL(value);
    return ['http:', 'https:'].includes(url.protocol) &&
      !url.username &&
      !url.password
      ? url.href
      : null;
  } catch {
    return null;
  }
}

function SourceLink({ url, label }: { url: string | null; label: string }) {
  const href = briefUrl(url);
  return href ? (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      className="inline-flex items-center gap-1 text-cyan-700 underline-offset-4 hover:underline"
    >
      {label}
      <ExternalLink className="size-3.5 shrink-0" aria-hidden="true" />
    </a>
  ) : (
    <span className="text-slate-500">{label}（連結待補）</span>
  );
}

export function BriefReactionCard({
  row,
  marketDate = row.date,
}: {
  row: BriefReaction;
  marketDate?: string;
}) {
  const available =
    row.status === 'available' &&
    row.date === marketDate &&
    row.latest_date === row.date &&
    Boolean(row.source_run_id && row.received_at) &&
    row.previous_date !== null &&
    row.previous_date < row.date &&
    row.value !== null &&
    Number.isFinite(row.value) &&
    row.previous_value !== null &&
    Number.isFinite(row.previous_value) &&
    row.change !== null &&
    Number.isFinite(row.change);
  const status =
    row.status === 'publication_date_mismatch'
      ? '消息日期待核對'
      : row.status === 'non_trading_day'
        ? '非交易日'
        : row.status === 'invalid_data'
          ? '行情資料無效'
          : row.status === 'missing_baseline'
            ? '前期行情待補'
            : row.status === 'gap'
              ? '交易日缺口待核對'
              : '當日行情待補';
  return (
    <div className="min-w-0 rounded-xl bg-slate-50 p-3">
      <p className="text-xs text-slate-600">{row.name}</p>
      <p
        className={`mt-1 text-base font-semibold tabular-nums ${available ? (row.change! > 0 ? 'text-rose-700' : row.change! < 0 ? 'text-emerald-700' : 'text-slate-800') : 'text-slate-500'}`}
      >
        {available
          ? `${row.change! > 0 ? '+' : ''}${row.change!.toFixed(2)} ${row.unit}`
          : status}
      </p>
      <p className="mt-1 break-words text-xs text-slate-500">{row.ticker}</p>
      <p className="mt-1 text-xs text-slate-500">
        {available
          ? `${row.previous_date} → ${row.date}`
          : `目標日 ${marketDate}`}
      </p>
      <details className="mt-2 text-xs text-slate-500">
        <summary className="cursor-pointer">行情來源與時間</summary>
        <div className="mt-2 space-y-1 break-words">
          <div>
            來源：{row.source} · {row.field}
          </div>
          <div>最新可得日期：{row.latest_date || '尚無行情'}</div>
          <div>接收時間（台北）：{briefTime(row.received_at)}</div>
          <div>資料批次：{row.source_run_id || '尚無回執'}</div>
        </div>
      </details>
    </div>
  );
}

export function BriefNewsCard({ item }: { item: BriefItem }) {
  return (
    <article className={panel}>
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <span className="rounded-full bg-cyan-50 px-2 py-1 font-medium text-cyan-800">
          {item.region}
        </span>
        <span className="text-slate-500">{item.source_name}</span>
      </div>
      <h3 className="mt-3 text-base leading-relaxed font-semibold text-slate-900">
        {item.title}
      </h3>
      <p className="mt-2 text-xs text-slate-500">
        RSS 發布（台北）：
        <time dateTime={item.published_at}>{briefTime(item.published_at)}</time>
        {' · '}當地日期：{item.market_date}（{item.market_timezone}）
      </p>
      <p className="mt-3 whitespace-pre-line text-sm leading-7 text-slate-700">
        {item.summary || '此來源未提供摘要，請開啟原文。'}
      </p>
      {item.publication_date_warning && (
        <p className="mt-3 rounded-lg bg-amber-50 p-3 text-xs leading-6 text-amber-900">
          {item.publication_date_warning}
        </p>
      )}
      <div className="mt-3 text-sm">
        <SourceLink url={item.url} label="官方消息原文" />
      </div>
      <div className="mt-4 border-t border-slate-100 pt-4">
        <p className="mb-2 text-sm font-medium text-slate-700">同日市場表現</p>
        <div className="grid gap-2 sm:grid-cols-3">
          {item.reactions.map((row) => (
            <BriefReactionCard
              key={`${row.ticker}:${row.field}`}
              row={row}
              marketDate={item.market_date}
            />
          ))}
        </div>
        {!item.reactions.length && (
          <p className="text-sm text-slate-500">
            當日行情待補，尚無可核對的市場反應。
          </p>
        )}
      </div>
    </article>
  );
}

export function BriefSources({ sources }: { sources: BriefSource[] }) {
  return (
    <section className={panel} aria-label="快訊來源與更新狀態">
      <h3 className="font-semibold text-slate-900">消息來源與更新狀態</h3>
      <p className="mt-2 text-xs leading-6 text-slate-500">
        Global 目前採 Fed
        官方消息，涵蓋美國與全球政策相關公告，並非完整全球新聞線。
        更新失敗時保留最近成功資料，以下列時間及過期標記為準。
      </p>
      <div className="mt-3 grid gap-3 lg:grid-cols-3">
        {sources.map((source) => (
          <div
            key={source.id}
            className="rounded-xl border border-slate-100 p-3 text-xs"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-semibold">
                {source.region} · {source.label}
              </span>
              <span
                className={
                  source.status === 'ok' && !source.stale
                    ? 'text-emerald-700'
                    : 'text-amber-700'
                }
              >
                {source.status === 'ok'
                  ? '取得成功'
                  : source.status === 'error'
                    ? '取得失敗'
                    : '尚未更新'}
                {source.stale ? ' · 資料過期' : ''}
              </span>
            </div>
            <p className="mt-2">
              最近成功（台北）：{briefTime(source.last_success)}
            </p>
            <p className="mt-1">
              最近嘗試（台北）：{briefTime(source.attempted_at)}
            </p>
            <p className="mt-1">
              最新消息（台北）：{briefTime(source.newest_at)}
            </p>
            <p className="mt-1">已保存 {source.item_count} 則</p>
            {source.error && (
              <p className="mt-2 break-words text-amber-800">{source.error}</p>
            )}
            <div className="mt-2 flex flex-wrap gap-3">
              <SourceLink url={source.url} label="官方目錄" />
              <SourceLink url={source.feed_url} label="RSS" />
            </div>
          </div>
        ))}
      </div>
      {!sources.length && (
        <p className="mt-3 text-sm text-slate-500">尚無來源更新紀錄。</p>
      )}
    </section>
  );
}

export function BriefContents({
  data,
  region,
}: {
  data: MarketBrief;
  region: BriefRegion;
}) {
  const items = data.items.filter((item) => item.region === region);
  const reports = data.reports.filter((report) =>
    report.regions.includes(region),
  );
  return (
    <div className="space-y-4">
      {data.warnings?.length > 0 && (
        <div
          role="alert"
          className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900"
        >
          {data.warnings.map((warning, index) => (
            <p key={`${index}:${warning}`}>{warning}</p>
          ))}
        </div>
      )}
      <p className="text-xs text-slate-500">
        發布日期範圍（台北）：{data.start_date} 至 {data.as_of} · 快照產生：
        {briefTime(data.generated_at)}
      </p>
      <section aria-label={`${region} 每日消息`} className="space-y-3">
        {items.map((item) => (
          <BriefNewsCard key={item.id} item={item} />
        ))}
        {!items.length && (
          <div className={`${panel} text-sm leading-7 text-slate-500`}>
            所選期間尚無 {region}{' '}
            消息。可擴大日期範圍或更新快訊；來源狀態見下方。
          </div>
        )}
      </section>
      <section className={panel} aria-label="延伸閱讀">
        <h3 className="font-semibold">延伸閱讀 · 本地券商報告</h3>
        <p className="mt-1 text-xs text-slate-500">
          所選期間已保存的相關報告；不作為官方消息或已證實的因果解釋。
        </p>
        <ul className="mt-3 space-y-3">
          {reports.map((report) => (
            <li key={report.id} className="text-sm">
              <SourceLink url={report.url} label={report.title} />
              <p className="mt-1 text-xs text-slate-500">
                {report.source_name} · {report.published_at} · {report.id}
              </p>
            </li>
          ))}
        </ul>
        {!reports.length && (
          <p className="mt-3 text-sm text-slate-500">
            尚無所選期間的相關券商報告。
          </p>
        )}
      </section>
      <BriefSources sources={data.sources} />
    </div>
  );
}

export function MarketBriefView({
  onOpenProducts,
}: {
  onOpenProducts?: () => void;
}) {
  const [asOf, setAsOf] = useState(briefToday);
  const [days, setDays] = useState(7);
  const [region, setRegion] = useState<BriefRegion>('Global');
  const [refreshRequest, setRefreshRequest] = useState({
    revision: 0,
    force: false,
  });
  const [snapshot, setSnapshot] = useState<{
    key: string;
    data: MarketBrief;
  } | null>(null);
  const [refresh, setRefresh] = useState<BriefRefresh>({
    running: false,
    message: '',
  });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const key = `${asOf}:${days}`;
  const data = snapshot?.key === key ? snapshot.data : null;

  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    let polls = 0;
    const read = async () => {
      const result = await request<MarketBrief>(
        `/market-brief?as_of=${encodeURIComponent(asOf)}&days=${days}`,
        { signal: controller.signal, timeoutMs: 15000 },
      );
      if (!controller.signal.aborted) {
        setSnapshot({ key: `${asOf}:${days}`, data: result });
        setRefresh(result.refresh);
      }
      return result;
    };
    const failed = (err: unknown) => {
      if (controller.signal.aborted) return;
      setError(errorMessage(err));
      setRefresh({ running: false, message: '更新未完成，請重試。' });
      setLoading(false);
    };
    const poll = async () => {
      try {
        const result = await read();
        if (controller.signal.aborted || !result.refresh.running) return;
        if (++polls >= 60) {
          setError('快訊更新等待逾時，已停止輪詢；可按「更新快訊」重試。');
          setRefresh({
            running: false,
            message: '等待逾時，背景工作可能仍在執行。',
          });
          return;
        }
        timer = setTimeout(() => void poll(), 2000);
      } catch (err) {
        failed(err);
      }
    };
    const start = async () => {
      setLoading(true);
      setError(null);
      setRefresh({ running: false, message: '' });
      try {
        await read();
        if (controller.signal.aborted) return;
        setLoading(false);
        setRefresh({ running: true, message: '正在確認官方來源更新…' });
        const result = await request<{ refresh: BriefRefresh }>(
          '/market-brief/refresh',
          {
            method: 'POST',
            body: JSON.stringify({ force: refreshRequest.force }),
            signal: controller.signal,
            timeoutMs: 15000,
          },
        );
        if (controller.signal.aborted) return;
        setRefresh(result.refresh);
        if (result.refresh.running) timer = setTimeout(() => void poll(), 2000);
        else await read();
      } catch (err) {
        failed(err);
      }
    };
    queueMicrotask(() => {
      if (!controller.signal.aborted) void start();
    });
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [asOf, days, refreshRequest]);

  return (
    <div className="space-y-4">
      <section className={panel}>
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <h2 className="flex items-center gap-2 text-xl font-semibold">
              <Newspaper className="size-5 text-cyan-700" aria-hidden="true" />
              每日市場快訊
            </h2>
            <p className="mt-2 text-sm leading-7 text-slate-600">
              官方消息、來源連結與同日公債／股票／匯率表現。
            </p>
          </div>
          {onOpenProducts && (
            <Button variant="outline" onClick={onOpenProducts}>
              查看商品行情
            </Button>
          )}
        </div>
        <div className="mt-4 flex flex-wrap items-end gap-3">
          <label
            htmlFor="market-brief-as-of"
            className="space-y-1 text-xs text-slate-600"
          >
            截至日期（台北）
            <Input
              id="market-brief-as-of"
              aria-label="快訊截至日期"
              type="date"
              value={asOf}
              max={briefToday()}
              onChange={(event) => {
                if (event.target.value) {
                  setAsOf(event.target.value);
                  setRefreshRequest((value) => ({ ...value, force: false }));
                }
              }}
              className="block w-40"
            />
          </label>
          <label className="space-y-1 text-xs text-slate-600">
            查詢期間
            <select
              aria-label="快訊查詢期間"
              value={days}
              onChange={(event) => {
                setDays(Number(event.target.value));
                setRefreshRequest((value) => ({ ...value, force: false }));
              }}
              className="block h-8 rounded-lg border border-slate-200 bg-white px-3 text-sm"
            >
              {[1, 3, 7].map((n) => (
                <option key={n} value={n}>
                  近 {n} 日
                </option>
              ))}
            </select>
          </label>
          <Button
            disabled={loading || refresh.running}
            onClick={() =>
              setRefreshRequest((value) => ({
                revision: value.revision + 1,
                force: true,
              }))
            }
          >
            <RefreshCw
              className={`size-4 ${refresh.running ? 'animate-spin' : ''}`}
              aria-hidden="true"
            />
            {refresh.running ? '更新中…' : '更新快訊'}
          </Button>
        </div>
        <p className="mt-4 rounded-lg bg-amber-50 px-3 py-2 text-xs leading-6 text-amber-900">
          同日市場表現，不代表消息造成的即時反應。行情依消息來源的當地日期配對；缺少當日或基準資料時不沿用舊值。
        </p>
        {refresh.message && (
          <output className="mt-2 block text-xs text-slate-600">
            {refresh.message}
          </output>
        )}
      </section>
      <div role="tablist" aria-label="快訊市場分類" className="flex gap-2">
        {REGIONS.map((item) => (
          <button
            key={item}
            role="tab"
            aria-selected={region === item}
            onClick={() => setRegion(item)}
            className={`rounded-lg px-4 py-2 text-sm font-medium ${region === item ? 'bg-cyan-700 text-white' : 'border border-slate-200 bg-white text-slate-600'}`}
          >
            {item}{' '}
            <span className="ml-1 text-xs">
              {data
                ? data.items.filter((row) => row.region === item).length
                : '—'}
            </span>
          </button>
        ))}
      </div>
      {error && (
        <div
          role="alert"
          className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900"
        >
          {error}
        </div>
      )}
      {loading && (
        <output className="block text-sm text-slate-500">
          正在讀取快訊與來源狀態…
        </output>
      )}
      {data && <BriefContents data={data} region={region} />}
      {!data && !loading && (
        <p className="text-sm text-slate-500">
          尚未取得快訊，請按「更新快訊」重試。
        </p>
      )}
    </div>
  );
}
