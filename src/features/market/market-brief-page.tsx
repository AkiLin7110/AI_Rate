import { useEffect, useState } from 'react';
import { ExternalLink, Newspaper, RefreshCw } from 'lucide-react';
import { errorMessage, request } from '@/shared/api-client';
import { Button } from '@/shared/ui/button-control';
import { Input } from '@/shared/ui/input-control';
import type {
  BriefItem,
  BriefDigest,
  BriefReaction,
  BriefRefresh,
  BriefRegion,
  BriefSource,
  MarketBrief,
} from './market-brief-types';

import { BriefImpactOverview, BriefItemImpacts } from './market-brief-impacts';
import { BRIEF_REGIONS, inBriefRegion } from './market-brief-summary';
import { useBriefDigest } from './use-brief-digest';

export { inBriefRegion } from './market-brief-summary';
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
          {(item.regions || [item.region]).join(' · ')}
        </span>
        <span className="text-slate-500">{item.source_name}</span>
      </div>
      <h3 className="mt-3 text-base leading-relaxed font-semibold text-slate-900">
        {item.title}
      </h3>
      <p className="mt-2 text-xs text-slate-500">
        RSS 發布（台北）：
        <time dateTime={item.published_at}>{briefTime(item.published_at)}</time>
        {' · '}
        {item.source_kind === 'media' ? '行情參考日' : '當地日期'}：
        {item.market_date}（{item.market_timezone}）
      </p>
      <p className="mt-3 whitespace-pre-line text-sm leading-7 text-slate-700">
        {item.summary ||
          (item.delivery === 'google_news'
            ? '僅取得新聞標題，Google News 未提供原文摘要。'
            : '此來源未提供摘要，請開啟原文。')}
      </p>
      {item.publication_date_warning && (
        <p className="mt-3 rounded-lg bg-amber-50 p-3 text-xs leading-6 text-amber-900">
          {item.publication_date_warning}
        </p>
      )}
      <div className="mt-3 text-sm">
        <SourceLink
          url={item.url}
          label={
            item.delivery === 'google_news'
              ? '新聞連結（經 Google News）'
              : item.source_kind === 'media'
                ? '新聞原文'
                : '官方消息原文'
          }
        />
      </div>
      <BriefItemImpacts item={item} />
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
        Reuters 經 Google News 收錄（僅標題），Bloomberg 與 BBC 使用公開
        RSS；另保留 Fed、BoE、ECB 官方來源。
        公開摘要不等於全文，原文可能需訂閱。更新失敗時保留最近成功資料，以下列時間及過期標記為準；來源清單不保證完整或即時涵蓋全球。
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
            <p className="mt-2 text-slate-500">
              {source.delivery === 'google_news'
                ? '媒體 · Google News 收錄／僅標題'
                : source.kind === 'media'
                  ? '媒體 · 直接 RSS'
                  : '官方 · 直接 RSS'}
            </p>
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
              <SourceLink
                url={source.url}
                label={source.kind === 'media' ? '媒體網站' : '官方目錄'}
              />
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

export function BriefDigestCards({
  result,
  items,
  region,
}: {
  result?: BriefDigest;
  items: BriefItem[];
  region: BriefRegion;
}) {
  const markets = region === 'Global' ? BRIEF_REGIONS : [region];
  const names = { Global: '全球', UK: '英國', EUR: '歐洲', Asia: '亞洲' };
  const references = result?.references ?? [];
  return (
    <div
      className={
        'mt-4 grid gap-4 ' + (markets.length > 1 ? 'xl:grid-cols-2' : '')
      }
    >
      {markets.map((market) => {
        const digest = result?.markets?.find(
          (entry) => entry.region === market,
        );
        const count =
          digest?.count ??
          items.filter((item) => inBriefRegion(item, market)).length;
        const used = new Set(
          digest?.points.flatMap((point) => point.source_ids) ?? [],
        );
        return (
          <section
            key={market}
            aria-label={market + ' 市場新聞總結'}
            className="min-w-0 rounded-xl border border-slate-200 bg-slate-50/70 p-4"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h4 className="text-base font-semibold text-slate-900">
                {names[market]}市場重點 · {market}
              </h4>
              <span className="text-xs text-slate-500">{count} 則新聞</span>
            </div>
            {digest && count > 0 && (
              <p className="mt-2 text-xs leading-5 text-slate-500">
                整合最新 {digest.reviewed_count} 則 · {digest.source_count}{' '}
                個來源
                {result?.generated_at &&
                  ' · 產生時間（台北）：' + briefTime(result.generated_at)}
              </p>
            )}
            <ul className="mt-3 space-y-4">
              {digest?.points.map((point, index) => (
                <li key={index} className="border-t border-slate-200 pt-3">
                  <p className="break-words text-sm leading-7 text-slate-800">
                    {point.text}
                  </p>
                  <div className="mt-1 flex flex-wrap gap-3 text-xs">
                    {point.source_ids.map((identity) => {
                      const number = references.findIndex(
                        (ref) => ref.id === identity,
                      );
                      const ref = references[number];
                      return ref ? (
                        <SourceLink
                          key={identity}
                          url={ref.url}
                          label={'來源 ' + (number + 1)}
                        />
                      ) : null;
                    })}
                  </div>
                </li>
              ))}
            </ul>
            {!count && (
              <p className="mt-3 text-sm leading-7 text-slate-500">
                所選條件下尚無 {market} 新聞可整理，請調整篩選或更新快訊。
              </p>
            )}
            {count > 0 && !digest?.points.length && (
              <p className="mt-3 text-sm leading-7 text-slate-500">
                {result?.status === 'error'
                  ? '整合摘要尚未完成，請重試。'
                  : '正在產生繁體中文整合重點…'}
              </p>
            )}
            {used.size > 0 && (
              <details className="mt-4 border-t border-slate-200 pt-3 text-xs">
                <summary className="cursor-pointer font-semibold text-slate-600">
                  查看摘要來源與資訊限制
                </summary>
                <ol className="mt-3 space-y-3">
                  {references.map((ref, index) =>
                    used.has(ref.id) ? (
                      <li key={ref.id}>
                        <SourceLink
                          url={ref.url}
                          label={'[' + (index + 1) + '] ' + ref.title}
                        />
                        <p className="mt-1 leading-5 text-slate-500">
                          {ref.source_name} · {briefTime(ref.published_at)} ·{' '}
                          {ref.basis === 'title_only'
                            ? '僅標題資訊'
                            : '標題與 RSS 摘要'}
                        </p>
                        {ref.publication_date_warning && (
                          <p className="mt-1 text-amber-800">
                            {ref.publication_date_warning}
                          </p>
                        )}
                        {(ref.stale || ref.source_failed) && (
                          <p className="mt-1 text-amber-800">
                            來源
                            {ref.source_failed
                              ? '更新失敗，沿用最近成功內容'
                              : '資料過期'}
                            ，請核對發布時間。
                          </p>
                        )}
                      </li>
                    ) : null,
                  )}
                </ol>
              </details>
            )}
          </section>
        );
      })}
    </div>
  );
}

export function BriefMarketSummaries({
  items,
  region,
  sources,
  asOf,
  days,
  publisher,
  theme,
  refreshing,
}: {
  items: BriefItem[];
  region: BriefRegion;
  sources: BriefSource[];
  asOf: string;
  days: number;
  publisher: string;
  theme: string;
  refreshing: boolean;
}) {
  const { result, pending, error, regenerate } = useBriefDigest({
    items,
    sources,
    asOf,
    days,
    region,
    publisher,
    theme,
    refreshing,
  });
  return (
    <section className={panel} aria-label="個別市場新聞總結">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h3 className="font-semibold text-slate-900">
          個別市場新聞總結 · 繁體中文重點
        </h3>
        <Button
          variant="outline"
          onClick={regenerate}
          disabled={pending || !items.length}
        >
          {error ? '重試摘要' : '重新產生摘要'}
        </Button>
      </div>
      <p className="mt-2 text-xs leading-6 text-slate-500">
        整合相關消息、共同主軸與分歧，每市場最多納入最新 20 則。以本機 Codex
        產生，相同資料沿用快取；重新產生會使用帳號額度。來源僅有標題時保留資訊限制。
      </p>
      {pending && (
        <output className="mt-3 block text-sm text-cyan-800">
          {result?.message || '正在整合繁體中文市場重點…'}
        </output>
      )}
      {error && (
        <p
          role="alert"
          className="mt-3 rounded-lg bg-amber-50 p-3 text-sm text-amber-900"
        >
          {error}
        </p>
      )}
      <BriefDigestCards
        result={error ? { ...result, status: 'error', message: error } : result}
        items={items}
        region={region}
      />
    </section>
  );
}

export function BriefContents({
  data,
  region,
  refreshing = false,
}: {
  data: MarketBrief;
  region: BriefRegion;
  refreshing?: boolean;
}) {
  const [publisher, setPublisher] = useState('all');
  const [theme, setTheme] = useState('all');
  const [page, setPage] = useState(1);
  const regional = data.items.filter((item) => inBriefRegion(item, region));
  const publishers = [
    ...new Set(regional.map((item) => item.source_name)),
  ].sort();
  const themes = new Map(
    regional.flatMap((item) =>
      (item.analysis?.drivers || []).map(
        (driver) => [driver.id, driver.label] as const,
      ),
    ),
  );
  const items = regional.filter(
    (item) =>
      (publisher === 'all' || item.source_name === publisher) &&
      (theme === 'all' ||
        item.analysis?.drivers.some((driver) => driver.id === theme)),
  );
  const pages = Math.max(1, Math.ceil(items.length / 12));
  const currentPage = Math.min(page, pages);
  const reports = data.reports.filter(
    (report) => region === 'Global' || report.regions.includes(region),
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
      <div className={`${panel} flex flex-wrap items-end gap-3`}>
        <label className="space-y-1 text-xs text-slate-600">
          新聞來源
          <select
            aria-label="新聞來源篩選"
            value={publisher}
            onChange={(event) => {
              setPublisher(event.target.value);
              setPage(1);
            }}
            className="block h-9 max-w-full rounded-lg border border-slate-200 bg-white px-2 text-sm"
          >
            <option value="all">全部來源</option>
            {publishers.map((name) => (
              <option key={name} value={name}>
                {name}
              </option>
            ))}
          </select>
        </label>
        <label className="space-y-1 text-xs text-slate-600">
          影響主題
          <select
            aria-label="影響主題篩選"
            value={theme}
            onChange={(event) => {
              setTheme(event.target.value);
              setPage(1);
            }}
            className="block h-9 max-w-full rounded-lg border border-slate-200 bg-white px-2 text-sm"
          >
            <option value="all">全部主題</option>
            {[...themes].map(([id, label]) => (
              <option key={id} value={id}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <p className="pb-2 text-xs text-slate-500">
          符合 {items.length} 則 · 每頁 12 則
        </p>
      </div>
      {region === 'Asia' && (
        <p className="text-xs leading-6 text-slate-500">
          亞洲行情目前僅提供 USD/JPY
          參考，尚未接入亞洲公債與股市日線；新聞可同時歸屬多個市場。
        </p>
      )}
      <BriefMarketSummaries
        items={items}
        region={region}
        sources={data.sources}
        asOf={data.as_of}
        days={data.days}
        publisher={publisher}
        theme={theme}
        refreshing={refreshing}
      />
      <BriefImpactOverview items={items} />
      <section aria-label={`${region} 每日消息`} className="space-y-3">
        {items.slice((currentPage - 1) * 12, currentPage * 12).map((item) => (
          <BriefNewsCard key={item.id} item={item} />
        ))}
        {!items.length && (
          <div className={`${panel} text-sm leading-7 text-slate-500`}>
            所選期間尚無符合篩選的 {region}{' '}
            消息。可調整來源、主題、日期範圍或更新快訊；來源狀態見下方。
          </div>
        )}
      </section>
      {pages > 1 && (
        <nav
          aria-label="新聞分頁"
          className="flex flex-wrap items-center justify-center gap-3"
        >
          <Button
            variant="outline"
            disabled={currentPage <= 1}
            onClick={() => setPage(currentPage - 1)}
          >
            上一頁
          </Button>
          <span className="text-sm text-slate-600">
            第 {currentPage} / {pages} 頁
          </span>
          <Button
            variant="outline"
            disabled={currentPage >= pages}
            onClick={() => setPage(currentPage + 1)}
          >
            下一頁
          </Button>
        </nav>
      )}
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
        setRefresh({ running: true, message: '正在確認全球新聞來源更新…' });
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
              全球市場新聞、利率／債券／匯率影響分析，以及可核對的同日行情。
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
          同日市場表現，不代表消息造成的即時反應。官方消息依當地日期配對；媒體新聞依標示的參考市場日曆配對，未推定事件發生時點。缺少當日或基準資料時不沿用舊值。
        </p>
        {refresh.message && (
          <output className="mt-2 block text-xs text-slate-600">
            {refresh.message}
          </output>
        )}
      </section>
      <div
        role="tablist"
        aria-label="快訊市場分類"
        className="flex flex-wrap gap-2"
      >
        {BRIEF_REGIONS.map((item) => (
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
                ? data.items.filter((row) => inBriefRegion(row, item)).length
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
      {data && (
        <BriefContents
          key={`${key}:${region}`}
          data={data}
          region={region}
          refreshing={refresh.running}
        />
      )}
      {!data && !loading && (
        <p className="text-sm text-slate-500">
          尚未取得快訊，請按「更新快訊」重試。
        </p>
      )}
    </div>
  );
}
