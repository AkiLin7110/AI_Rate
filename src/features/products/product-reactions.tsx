import { useEffect, useMemo, useState } from 'react';
import {
  apiRequest,
  createMutationClient,
  pollRefreshJob,
} from '@/shared/api-client';
import { button, countryNames, Panel } from '@/shared/workspace-helpers';
import { FxDeskNote } from '@/features/fx-liquidity/fx-desk-note';
import { researchPairFor } from '@/features/fx-liquidity/fx-liquidity-research';
import {
  productPeriods,
  type ProductData,
  type ProductJob,
  type ProductRow,
  type TrendPoint,
} from './product-types';

const cell = 'px-3 py-3 text-right align-top whitespace-nowrap';
const assetNames = {
  cash: '公債殖利率',
  irs: 'IRS／OIS 交換利率',
  swap_spread: 'Swap Spread 交換利差',
  equity: '股市指數',
  fx: '匯市',
  credit: 'Credit 信用市場',
  fx_swap: 'FX Swap 遠期點',
};
const number = (value: number, digits = 2) =>
  value.toLocaleString('en-US', {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
const signed = (value: number) => `${value > 0 ? '+' : ''}${number(value)}`;
const rateAssets = ['cash', 'irs', 'swap_spread'] as const;

export const creditRegions = [
  { key: 'credit-us', country: 'US', label: '美國 Credit' },
  { key: 'credit-europe', country: 'EA', label: '歐洲 Credit' },
  { key: 'credit-uk', country: 'UK', label: '英國 Credit' },
] as const;

export function ProductTrend({
  points,
  label,
}: {
  points: TrendPoint[];
  label: string;
}) {
  if (points.length < 2)
    return <span className="text-xs text-slate-400">趨勢資料不足</span>;
  const values = points.map((point) => point.value);
  const low = Math.min(...values);
  const high = Math.max(...values);
  const start = Date.parse(points[0].date);
  const elapsed = Date.parse(points[points.length - 1].date) - start;
  const path = points
    .map((point) => {
      const x = 3 + ((Date.parse(point.date) - start) / (elapsed || 1)) * 98;
      const y =
        high === low ? 16 : 28 - ((point.value - low) / (high - low)) * 24;
      return `${x.toFixed(2)},${y.toFixed(2)}`;
    })
    .join(' ');
  const last = points[points.length - 1];
  const color =
    last.value > points[0].value
      ? '#be123c'
      : last.value < points[0].value
        ? '#047857'
        : '#64748b';
  return (
    <svg
      viewBox="0 0 104 32"
      aria-label={label}
      className="ml-auto mt-1 h-8 w-28"
    >
      <title>
        {`${label}：${points[0].date} 至 ${last.date}；${number(points[0].value, 4)} → ${number(last.value, 4)}`}
      </title>
      <path d="M3 28H101" stroke="#e2e8f0" fill="none" />
      <polyline
        points={path}
        fill="none"
        stroke={color}
        strokeWidth="1.75"
        strokeLinejoin="round"
        strokeLinecap="round"
      />
    </svg>
  );
}

export function ProductTable({ items }: { items: ProductRow[] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b bg-slate-50 text-xs text-slate-500">
            <th scope="col" className="px-3 py-3 text-left">
              市場／商品
            </th>
            <th scope="col" className={cell}>
              最新值／資料日
            </th>
            {productPeriods.map(([key, label]) => (
              <th scope="col" className={cell} key={key}>
                {label}／趨勢
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {items.map((item) => (
            <tr className="border-b border-slate-100" key={item.series_id}>
              <th
                scope="row"
                className="min-w-48 px-3 py-3 text-left align-top font-normal"
              >
                <div className="font-semibold text-slate-900">{item.name}</div>
                <div className="mt-1 text-xs text-slate-500">
                  {countryNames[item.country]} ·{' '}
                  {item.tenor || assetNames[item.asset_class]}
                </div>
                {item.quote && (
                  <div className="mt-1 max-w-64 text-xs text-slate-500">
                    {item.quote}
                  </div>
                )}
                <details className="mt-1 text-xs text-slate-500">
                  <summary className="cursor-pointer">Bloomberg 來源</summary>
                  <p className="mt-1">
                    {item.ticker} · {item.field}
                  </p>
                  {item.latest?.components
                    ? item.latest.components.map((leg) => (
                        <div
                          className="mt-2 max-w-64 break-words"
                          key={leg.ticker}
                        >
                          <p>
                            {leg.name} · {number(leg.value, 3)}% · {leg.date}
                          </p>
                          <p>
                            {leg.ticker} · {leg.field}
                          </p>
                          <p>
                            擷取{' '}
                            {new Date(leg.received_at).toLocaleString('zh-TW')}
                          </p>
                          <p className="break-all">版本 {leg.source_run_id}</p>
                        </div>
                      ))
                    : item.latest && (
                        <>
                          <p>
                            擷取{' '}
                            {new Date(item.latest.received_at).toLocaleString(
                              'zh-TW',
                            )}
                          </p>
                          <p className="max-w-64 break-all">
                            版本 {item.latest.source_run_id}
                          </p>
                        </>
                      )}
                </details>
              </th>
              <td className={`${cell} font-mono tabular-nums`}>
                {item.latest ? (
                  <>
                    <div className="font-semibold">
                      {number(
                        item.latest.value,
                        item.unit === 'fx' ? 4 : item.unit === 'pct' ? 3 : 2,
                      )}
                      {item.unit === 'pct'
                        ? '%'
                        : item.unit === 'bp'
                          ? ' bp'
                          : item.unit === 'points'
                            ? ' 點'
                            : ''}
                    </div>
                    <div className="mt-1 text-xs text-slate-500">
                      {item.latest.date}
                    </div>
                    {item.status === 'stale' && (
                      <div className="mt-1 text-xs text-amber-700">
                        資料已逾 {item.age_days} 天
                      </div>
                    )}
                  </>
                ) : (
                  <span className="text-xs text-amber-700">尚無行情</span>
                )}
              </td>
              {productPeriods.map(([period, label]) => {
                const change = item.changes[period];
                return (
                  <td
                    className={cell}
                    key={period}
                    title={
                      change.baseline_date
                        ? `${change.baseline_date} → ${item.latest?.date}`
                        : '歷史不足或來源有缺口'
                    }
                  >
                    <div
                      className={`font-mono tabular-nums ${change.value === null ? 'text-slate-400' : change.value > 0 ? 'text-rose-700' : change.value < 0 ? 'text-emerald-700' : 'text-slate-600'}`}
                    >
                      {change.value === null
                        ? '—'
                        : `${signed(change.value)} ${change.unit === 'points' ? '點' : change.unit}`}
                    </div>
                    <ProductTrend
                      points={item.trends[period]}
                      label={`${item.name} ${label}`}
                    />
                    <div className="mt-1 text-[10px] text-slate-400">
                      {change.baseline_date
                        ? `基準 ${change.baseline_date}`
                        : '比較資料不足'}
                    </div>
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function CreditMarkets({
  items,
  regionLabel,
}: {
  items: ProductRow[];
  regionLabel?: string;
}) {
  const [group, setGroup] = useState('all');
  const matching = items.filter(
    (item) => group === 'all' || item.credit_group === group,
  );
  return (
    <section aria-label="Credit 市場表現">
      <Panel
        title={regionLabel ? `${regionLabel} 市場表現` : 'Credit 市場表現'}
      >
        <p className="text-sm text-slate-600">
          {regionLabel || 'USD／EUR／GBP'} · 公司債利差與含息總報酬
        </p>
        <p className="mt-2 text-xs leading-relaxed text-slate-500">
          OAS 與 CDS 顯示利差及擴大／收斂的 bp
          變動；總報酬顯示含息指數及原幣別報酬率。各指數依其區域、評級與幣別定義追蹤。
        </p>
        <nav aria-label="Credit 指標" className="my-3 flex flex-wrap gap-2">
          {[
            ['all', '全部 Credit'],
            ['oas', '公司債利差 OAS'],
            ['cds', 'CDX／iTraxx'],
            ['total_return', '公司債總報酬'],
          ]
            .filter(
              ([key]) =>
                key === 'all' ||
                items.some((item) => item.credit_group === key),
            )
            .map(([key, label]) => (
              <button
                key={key}
                className={`${button} ${group === key ? 'bg-cyan-100' : ''}`}
                aria-pressed={group === key}
                onClick={() => setGroup(key)}
              >
                {label}
              </button>
            ))}
        </nav>
        <p className="mb-3 text-xs text-slate-500">
          {matching.filter((item) => item.latest).length}／{matching.length}{' '}
          個有行情 · 使用上方「更新 Bloomberg 行情」一併更新 ·
          各期間小圖獨立縮放
        </p>
        {matching.length > 0 ? (
          <ProductTable items={matching} />
        ) : (
          <p className="text-sm text-amber-700">
            尚無 Credit 清單，請重新讀取行情。
          </p>
        )}
      </Panel>
    </section>
  );
}

export function FxSwapMarkets({
  items,
  onOpenLiquidity,
}: {
  items: ProductRow[];
  onOpenLiquidity?: (pair: string) => void;
}) {
  const [pair, setPair] = useState('all');
  const pairs = [
    ...new Set(items.map((item) => item.fx_pair).filter(Boolean)),
  ] as string[];
  const [notePair, setNotePair] = useState('');
  const matching = items.filter(
    (item) => pair === 'all' || item.fx_pair === pair,
  );
  const researched = pairs.filter((value) => researchPairFor(value));
  const shownNote =
    pair !== 'all'
      ? pair
      : researched.includes(notePair)
        ? notePair
        : researched[0];
  return (
    <section aria-label="FX Swap 市場">
      <Panel title="FX Swap 市場 · 遠期點">
        <p className="text-sm text-slate-600">
          依幣對與天期查看原始遠期點。Daily、Weekly、Monthly、3M
          顯示點差，保留負值與零值。
        </p>
        <p className="mt-2 text-xs text-slate-500">
          不同幣對點數尺度不同；這裡未換算年化利率、即期匯率報酬或跨幣別 Basis。
        </p>
        {pairs.includes('USD/SGD') &&
          (pair === 'all' || pair === 'USD/SGD') && (
            <p className="mt-1 text-xs text-amber-700">
              USD/SGD 的本幣位於報價後端，必須反向解讀 points：SGD 變貴 →
              USD/SGD points 上行；USD 變貴 → points 下行。
            </p>
          )}
        <label className="my-3 flex items-center gap-2 text-sm">
          幣對
          <select
            aria-label="FX Swap 幣對"
            className="rounded-lg border bg-white p-2"
            value={pair}
            onChange={(e) => setPair(e.target.value)}
          >
            <option value="all">全部幣對</option>
            {pairs.map((value) => (
              <option key={value} value={value}>
                {value}
              </option>
            ))}
          </select>
        </label>
        {matching.length ? (
          <div
            className={
              researched.length
                ? 'grid gap-4 2xl:grid-cols-[minmax(0,1fr)_320px]'
                : ''
            }
          >
            {shownNote && (
              <FxDeskNote
                pair={shownNote}
                available={pair === 'all' ? researched : [pair]}
                onSelectPair={setNotePair}
                onOpenLiquidity={onOpenLiquidity}
              />
            )}
            <div className="min-w-0 2xl:order-first">
              <ProductTable items={matching} />
            </div>
          </div>
        ) : (
          <p className="text-sm text-amber-700">
            此市場尚無 FX Swap 商品清單，請重新讀取或切換市場。
          </p>
        )}
      </Panel>
    </section>
  );
}

export function ProductReactions({
  api,
  onOpenFxLiquidity,
}: {
  api: string;
  onOpenFxLiquidity?: (pair: string) => void;
}) {
  const mutate = useMemo(() => createMutationClient(api), [api]);
  const [data, setData] = useState<ProductData | null>(null);
  const [country, setCountry] = useState('US');
  const [asset, setAsset] = useState('all');
  const [rateAsset, setRateAsset] =
    useState<(typeof rateAssets)[number]>('cash');
  const [error, setError] = useState('');
  const [job, setJob] = useState<ProductJob | null>(null);
  const [starting, setStarting] = useState(false);
  const [reload, setReload] = useState(0);
  const creditCountry = country === 'US' || country === 'UK' ? country : 'EA';
  const selectedCreditRegions = creditRegions.filter(
    (region) => country === 'all' || region.country === creditCountry,
  );
  const busy =
    starting || Boolean(job && ['queued', 'running'].includes(job.status));

  useEffect(() => {
    let active = true;
    void apiRequest<ProductData>(api, '/products')
      .then((snapshot) => {
        if (active) {
          setData(snapshot);
          setJob(snapshot.job);
          setError('');
        }
      })
      .catch((reason: Error) => {
        if (active) setError(reason.message);
      });
    return () => {
      active = false;
    };
  }, [api, reload]);

  const activeJobId =
    job && ['queued', 'running'].includes(job.status) ? job.id : null;
  useEffect(() => {
    if (!activeJobId) return;
    const controller = new AbortController();
    void pollRefreshJob(
      activeJobId,
      (progress) => {
        if (
          !controller.signal.aborted &&
          ['queued', 'running'].includes(progress.status)
        )
          setJob(progress as ProductJob);
      },
      { api, signal: controller.signal, intervalMs: 1500 },
    )
      .then(async (terminal) => {
        const snapshot = await apiRequest<ProductData>(api, '/products');
        if (!controller.signal.aborted) {
          setData(snapshot);
          setJob(terminal as ProductJob);
          setError('');
        }
      })
      .catch((reason: Error) => {
        if (!controller.signal.aborted) {
          setError(reason.message);
          setJob(null);
        }
      });
    return () => controller.abort();
  }, [api, activeJobId]);

  const refresh = async () => {
    setStarting(true);
    setError('');
    try {
      const created = await mutate<{ job_id: string }>('/products/refresh', {
        confirm: true,
        ...(asset === 'fx_swap' ? { asset_class: 'fx_swap' } : {}),
      });
      setJob({
        id: created.job_id,
        status: 'queued',
        progress: 0,
        message: '正在連接 Bloomberg',
      });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '行情更新失敗');
    } finally {
      setStarting(false);
    }
  };

  const matching =
    data?.items.filter((item) =>
      asset === 'credit'
        ? item.asset_class === 'credit' &&
          (country === 'all' || item.country === creditCountry)
        : item.asset_class !== 'credit' &&
          (country === 'all' || item.markets.includes(country)) &&
          (asset === 'all' ||
            (asset === 'rates'
              ? item.asset_class === rateAsset
              : item.asset_class === asset)),
    ) ?? [];
  const failures =
    job?.result?.batches?.filter((batch) =>
      ['failed', 'blocked_after_failure'].includes(batch.status),
    ) ?? [];
  const rateTabs = data && asset === 'rates' && (
    <div
      role="tablist"
      aria-label="利率商品"
      className="mb-3 flex flex-wrap gap-2"
    >
      {rateAssets.map((key, index) => (
        <button
          key={key}
          id={`rates-tab-${key}`}
          role="tab"
          aria-selected={rateAsset === key}
          aria-controls="rates-products-panel"
          tabIndex={rateAsset === key ? 0 : -1}
          className={`${button} ${rateAsset === key ? 'bg-cyan-100' : ''}`}
          onClick={() => setRateAsset(key)}
          onKeyDown={(event) => {
            const next =
              event.key === 'ArrowRight'
                ? (index + 1) % rateAssets.length
                : event.key === 'ArrowLeft'
                  ? (index + rateAssets.length - 1) % rateAssets.length
                  : event.key === 'Home'
                    ? 0
                    : event.key === 'End'
                      ? rateAssets.length - 1
                      : null;
            if (next === null) return;
            event.preventDefault();
            setRateAsset(rateAssets[next]);
            document.getElementById(`rates-tab-${rateAssets[next]}`)?.focus();
          }}
        >
          {assetNames[key]}
        </button>
      ))}
    </div>
  );
  const ratePanelProps =
    asset === 'rates'
      ? {
          id: 'rates-products-panel',
          role: 'tabpanel' as const,
          'aria-labelledby': `rates-tab-${rateAsset}`,
          tabIndex: 0,
        }
      : {};
  return (
    <div className="space-y-5">
      <Panel title="商品行情與反應">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <p className="text-sm text-slate-600">
              七個市場 · 公債、IRS／OIS 與 Swap Spread 各 tenor · 股市 · 匯市 ·
              FX Swap
            </p>
            <p className="mt-1 text-xs text-slate-500">
              Bloomberg 日頻行情 · 依各市場收盤時間更新 · 紅升綠跌
            </p>
          </div>
          <button
            className={button}
            disabled={busy}
            onClick={() => void refresh()}
          >
            {busy
              ? '行情更新中…'
              : asset === 'fx_swap'
                ? '更新 FX Swap 行情'
                : '更新 Bloomberg 行情'}
          </button>
        </div>
        {job && (
          <output
            className="mt-3 block rounded-lg bg-slate-50 p-3 text-sm"
            aria-live="polite"
          >
            {busy
              ? `正在更新 ${Math.round(job.progress * 100)}% · ${job.message}`
              : job.status === 'success'
                ? '行情更新完成'
                : job.status === 'partial'
                  ? '部分行情未取得；已保存可用商品，缺值可重試。'
                  : job.status === 'offline'
                    ? `Bloomberg 尚未連線；目前顯示已保存的行情。${job.message}`
                    : `行情未完成：${job.message}`}
          </output>
        )}
        {failures.length > 0 && (
          <details className="mt-2 text-xs text-amber-800">
            <summary>查看未取得商品</summary>
            {failures.map((batch, index) => (
              <p className="mt-1" key={index}>
                {batch.tickers.join('、')}：{batch.message || batch.status}
              </p>
            ))}
          </details>
        )}
        {error && (
          <div
            role="alert"
            className="mt-3 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm"
          >
            {error}
            <button
              className={`${button} ml-3`}
              onClick={() => setReload((value) => value + 1)}
            >
              重新讀取
            </button>
          </div>
        )}
        {data && (
          <>
            <nav aria-label="商品市場" className="mt-4 flex flex-wrap gap-2">
              {[
                ['all', '全部市場'],
                ...data.countries.map((code) => [code, countryNames[code]]),
              ].map(([code, name]) => (
                <button
                  key={code}
                  className={`${button} ${country === code ? 'bg-cyan-100' : ''}`}
                  aria-pressed={country === code}
                  onClick={() => setCountry(code)}
                >
                  {name}
                </button>
              ))}
            </nav>
            <nav aria-label="商品分類" className="mt-3 flex flex-wrap gap-2">
              {[
                ['all', '全部商品'],
                ['rates', '利率'],
                ['equity', '股市'],
                ['fx', '匯市'],
                ['credit', 'Credit'],
                ['fx_swap', 'FX Swap 市場'],
              ].map(([key, label]) => (
                <button
                  key={key}
                  className={`${button} ${asset === key ? 'bg-cyan-100' : ''}`}
                  aria-pressed={asset === key}
                  onClick={() => setAsset(key)}
                >
                  {label}
                </button>
              ))}
            </nav>
            <p className="mt-3 text-xs text-slate-500">
              目前 {matching.length} 個商品 ·{' '}
              {matching.filter((item) => item.latest).length} 個有行情 ·
              尚無行情可按上方更新補齊最近六個月資料
            </p>
            <details className="mt-3 text-xs text-slate-500">
              <summary className="cursor-pointer">期間與計算方式</summary>
              <p className="mt-2 max-w-4xl leading-relaxed">
                {data.methodology} 公債與 Swap Spread 列出
                1、2、3、5、7、10、20、30Y，未獲授權或無該 tenor
                時保留缺值。趨勢圖各自縮放，線的斜率不可跨商品比較。
              </p>
            </details>
          </>
        )}
      </Panel>
      {!data && !error && (
        <output className="block p-4 text-sm text-slate-500">
          正在載入商品行情…
        </output>
      )}
      {asset !== 'credit' && asset !== 'fx_swap' && (
        <section aria-label="七市場商品表現" className="space-y-5">
          <div className="space-y-5">
            {data &&
              Object.entries(assetNames).map(([key, name]) => {
                if (key === 'fx_swap') return null;
                const items = matching.filter(
                  (item) => item.asset_class === key,
                );
                return items.length > 0 ||
                  (asset === 'rates' && key === rateAsset) ? (
                  <Panel key={asset === 'rates' ? 'rates' : key} title={name}>
                    {rateTabs}
                    <div {...ratePanelProps}>
                      {key === 'swap_spread' && (
                        <p className="mb-3 text-xs leading-relaxed text-slate-500">
                          同日同天期 IRS／OIS − 公債殖利率，水準與變動皆以 bp
                          表示。
                          正值代表交換利率較高；上升代表利差擴大，下降代表利差收斂。
                          歐元區使用德國公債基準，其餘使用各國公債；缺少共同報價日則保留缺值。
                        </p>
                      )}
                      {items.length > 0 ? (
                        <ProductTable items={items} />
                      ) : (
                        <p className="text-sm text-slate-500">
                          此市場尚無此類商品，請切換利率分頁或市場。
                        </p>
                      )}
                    </div>
                  </Panel>
                ) : null;
              })}
          </div>
        </section>
      )}
      {data &&
        (asset === 'fx_swap' ||
          (asset === 'all' &&
            matching.some((item) => item.asset_class === 'fx_swap'))) && (
          <FxSwapMarkets
            key={`fx-swap:${country}`}
            items={matching.filter((item) => item.asset_class === 'fx_swap')}
            onOpenLiquidity={onOpenFxLiquidity}
          />
        )}
      {data &&
        asset === 'credit' &&
        selectedCreditRegions.map((region) => (
          <CreditMarkets
            key={`${country}:${region.key}`}
            regionLabel={
              country !== 'all' && !['US', 'UK', 'EA'].includes(country)
                ? `${countryNames[country]}（歐洲指數） Credit`
                : region.label
            }
            items={matching.filter((item) => item.country === region.country)}
          />
        ))}
    </div>
  );
}
