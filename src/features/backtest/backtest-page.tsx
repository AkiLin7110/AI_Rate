import { useEffect, useRef, useState } from 'react';
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { request } from '@/shared/api-client';
import { Empty, Field, signed } from '@/shared/dashboard-helpers';
import { Button } from '@/shared/ui/button-control';
import { Input } from '@/shared/ui/input-control';
import type {
  BacktestInstrument,
  BacktestResponse,
  BacktestResult,
} from './backtest-types';
import {
  NormalLevelPanel,
  deviationDriver,
  directionLabel,
  kindLabel,
  levelLabel,
  isReturn,
  pnlLabel,
} from './normal-level-panel';
import { MarketReactionPanel } from './market-reaction-panel';

const control = 'h-9 rounded-lg border border-input bg-white px-2 text-sm';
const cell = 'px-3 py-2 text-left whitespace-nowrap';
const sourceLabel = (source: string) =>
  ({
    bloomberg: 'Bloomberg',
    official: '官方行情',
    user_csv: '使用者 CSV（未核實）',
  })[source] ?? source;

export function BacktestResults({ data }: { data: BacktestResponse }) {
  const [selected, setSelected] = useState<string | null>(null);
  const results = data.results;
  const active =
    results.find(
      (r) => `${r.instrument.country}:${r.instrument.series_id}` === selected,
    ) ??
    results.find((r) => r.status === 'ok') ??
    results[0];
  const candidates = results.filter((r) => r.status === 'ok' && r.signal);
  const valid = results.filter((r) => r.status === 'ok');
  const missingNormalCount = results.filter((r) => !r.normal).length;
  return (
    <div className="space-y-5">
      <div className="rounded-xl border bg-slate-50 p-4 text-sm">
        <p className="font-semibold">
          本次結果 ·{' '}
          {data.parameters.strategy === 'momentum'
            ? '利率動能'
            : '利率均值回歸'}
        </p>
        <p className="mt-1 text-muted-foreground">
          {data.parameters.start_date} 至 {data.parameters.end_date} · 回看{' '}
          {data.parameters.lookback} 筆 · 持有 {data.parameters.holding_period}{' '}
          筆 · 門檻 {data.parameters.threshold_bp} bp · 來回成本{' '}
          {data.parameters.cost_bp} bp
          {' · 股匯／總報酬門檻 '}
          {data.parameters.threshold_pct ?? 1}% · 來回成本{' '}
          {data.parameters.return_cost_bp ?? 5} 報酬 bp
        </p>
        <p className="mt-1">
          {valid.length} 個商品可回測 · {results.length - valid.length}{' '}
          個資料不足 · {candidates.length} 個最近行情觸發訊號
        </p>
      </div>
      <section className="rounded-xl border bg-white p-4">
        <h2 className="font-semibold">各商品 Normal Level 與偏離掃描</h2>
        {missingNormalCount > 0 && (
          <div
            role="alert"
            className="mt-3 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900"
          >
            <p className="font-semibold">回測服務尚未載入新版</p>
            <p>
              目前服務未回傳 {missingNormalCount} 個商品的 Normal Level
              資料，已有行情不代表樣本不足。請重新啟動本機工作台後再執行回測。
            </p>
          </div>
        )}
        <p className="mt-1 text-xs text-muted-foreground">
          涵蓋商品反應全部類別與未觸發交易訊號的商品，依絕對 Z-score
          排序。正常水準獨立於策略回看筆數；點選商品查看基準區間、數值分解及市場原因檢核。
        </p>
        <div className="mt-3 max-h-96 overflow-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b bg-slate-50">
                {[
                  '商品／類別',
                  '觀察日',
                  '目前水準',
                  'Normal Level',
                  '偏離／單位',
                  'Z-score',
                  '主要偏離貢獻',
                ].map((label) => (
                  <th className={cell} key={label}>
                    {label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {[...results]
                .sort(
                  (a, b) =>
                    Math.abs(b.normal?.z_score ?? 0) -
                    Math.abs(a.normal?.z_score ?? 0),
                )
                .map((r) => (
                  <tr
                    className="border-b"
                    key={`${r.instrument.country}:${r.instrument.series_id}`}
                  >
                    <td className={cell}>
                      <button
                        type="button"
                        className="text-cyan-800 underline"
                        onClick={() =>
                          setSelected(
                            `${r.instrument.country}:${r.instrument.series_id}`,
                          )
                        }
                      >
                        {r.instrument.name} · {kindLabel(r.instrument)}
                      </button>
                    </td>
                    <td className={cell}>
                      {r.normal
                        ? (r.normal.as_of ?? '—')
                        : (r.last_date ?? '—')}
                      {r.normal?.age_days != null && r.normal.age_days > 7 && (
                        <span className="ml-2 text-amber-700">
                          行情偏舊 · {r.normal.age_days} 天
                        </span>
                      )}
                    </td>
                    <td className={cell}>
                      {levelLabel(
                        r.instrument,
                        r.normal?.current_value ?? null,
                      )}
                    </td>
                    <td className={cell}>
                      {!r.normal
                        ? '服務未提供正常水準'
                        : r.normal.status === 'ok'
                          ? levelLabel(r.instrument, r.normal.mean)
                          : `資料不足（${r.normal.sample_count}/${r.normal.required_count}）`}
                    </td>
                    <td className={cell}>
                      {r.normal?.deviation_bp == null
                        ? '—'
                        : pnlLabel(r.instrument, r.normal.deviation_bp)}
                    </td>
                    <td className={cell}>
                      {r.normal?.z_score == null
                        ? '—'
                        : `${signed(r.normal.z_score, 2)}σ`}
                    </td>
                    <td className={cell}>{deviationDriver(r)}</td>
                  </tr>
                ))}
            </tbody>
          </table>
        </div>
      </section>
      <section className="rounded-xl border bg-white p-4">
        <h2 className="font-semibold">機會觀察清單</h2>
        <p className="mt-1 text-xs text-muted-foreground">
          依本次期間內最後一筆行情判斷，待下一筆行情才可能進場。歷史結束日的訊號屬當時觀察，不是即時報價；結果依歷史淨損益排序。
        </p>
        {candidates.length ? (
          <div className="mt-3 grid gap-3 md:grid-cols-2">
            {candidates.map((r) => {
              const signal = r.signal!;
              return (
                <button
                  type="button"
                  key={`${r.instrument.country}:${r.instrument.series_id}`}
                  onClick={() =>
                    setSelected(
                      `${r.instrument.country}:${r.instrument.series_id}`,
                    )
                  }
                  className="rounded-lg border p-3 text-left hover:border-cyan-500"
                >
                  <p className="text-sm font-semibold">
                    {r.instrument.country} · {r.instrument.name}
                  </p>
                  <p className="mt-1 text-sm text-cyan-800">
                    {directionLabel(signal.direction, r.instrument)}
                  </p>
                  <p className="mt-1 text-xs">
                    訊號 {signal.date} · 水準{' '}
                    {levelLabel(r.instrument, signal.yield_pct)} · 策略偏移{' '}
                    {pnlLabel(r.instrument, signal.signal_bp)}
                  </p>
                  {r.normal?.status === 'ok' && (
                    <p className="mt-1 text-xs">
                      Normal {levelLabel(r.instrument, r.normal.mean)} · 偏離{' '}
                      {pnlLabel(r.instrument, r.normal.deviation_bp!)} ·{' '}
                      {deviationDriver(r)}
                    </p>
                  )}
                  <p
                    className={`mt-1 text-xs ${signal.age_days > 7 ? 'text-amber-700' : 'text-muted-foreground'}`}
                  >
                    距結束日 {signal.age_days} 天
                    {signal.age_days > 7 ? ' · 行情偏舊，請先補齊資料' : ''} ·
                    已平倉 {r.closed_count} 筆
                    {r.closed_count < 10 ? ' · 樣本偏少' : ''}
                    {r.open_count ? ' · 尚有持倉，先追蹤而不新增進場' : ''}
                  </p>
                </button>
              );
            })}
          </div>
        ) : (
          <p className="mt-3 text-sm text-muted-foreground">
            沒有符合門檻的訊號，或歷史資料不足。可補齊行情或調整條件後重跑。
          </p>
        )}
      </section>
      <section className="rounded-xl border bg-white p-4">
        <h2 className="font-semibold">商品績效排行</h2>
        <p className="mt-1 text-xs text-muted-foreground">
          各商品獨立回測；bp 為每單位 DV01 的損益（雙腿各配一單位
          DV01），非投資報酬率。股匯／總報酬指數為固定進場名目本金報酬（%）。兩種口徑分組排列，不以數值混排；資料期間不同時不宜直接比較。
        </p>
        <div className="mt-3 overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b bg-slate-50">
                {[
                  '商品／查看明細',
                  '資料筆數',
                  '期間',
                  '損益口徑',
                  '淨損益',
                  '最大回撤',
                  '已平倉／持倉',
                  '勝率',
                ].map((x) => (
                  <th className={cell} key={x}>
                    {x}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {results.map((r) => (
                <tr
                  key={`${r.instrument.country}:${r.instrument.series_id}`}
                  className="border-b"
                >
                  <td className={cell}>
                    <button
                      type="button"
                      className="text-cyan-800 underline"
                      onClick={() =>
                        setSelected(
                          `${r.instrument.country}:${r.instrument.series_id}`,
                        )
                      }
                    >
                      {r.instrument.country} · {r.instrument.name}
                    </button>
                  </td>
                  <td className={cell}>
                    {r.observation_count}
                    {r.status === 'insufficient_data' ? ' · 資料不足' : ''}
                  </td>
                  <td className={cell}>
                    {r.first_date
                      ? `${r.first_date} ～ ${r.last_date}`
                      : '無行情'}
                  </td>
                  <td className={cell}>
                    {isReturn(r.instrument)
                      ? '名目本金報酬 %'
                      : '每單位 DV01 bp'}
                  </td>
                  <td className={cell}>
                    {r.status === 'ok' ? pnlLabel(r.instrument, r.net_bp) : '—'}
                  </td>
                  <td className={cell}>
                    {r.status === 'ok'
                      ? pnlLabel(r.instrument, r.max_drawdown_bp)
                      : '—'}
                  </td>
                  <td className={cell}>
                    {r.closed_count}／{r.open_count}
                  </td>
                  <td className={cell}>
                    {r.win_rate === null
                      ? '—'
                      : `${(r.win_rate * 100).toFixed(1)}%`}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      {active && <BacktestDetail result={active} />}
    </div>
  );
}

function BacktestDetail({ result: r }: { result: BacktestResult }) {
  return (
    <section className="space-y-4 rounded-xl border bg-white p-4">
      <div>
        <h2 className="font-semibold">{r.instrument.name} · 回測明細</h2>
        <p className="mt-1 text-xs text-muted-foreground">
          {r.instrument.ticker} · 來源：
          {r.sources.map(sourceLabel).join('、') || '尚無行情'} · 期間前暖身資料{' '}
          {r.warmup_count} 筆
        </p>
      </div>
      <NormalLevelPanel result={r} />
      <MarketReactionPanel result={r} />
      {r.status === 'insufficient_data' ? (
        <Empty
          title="歷史資料不足"
          description="請先更新 Bloomberg 行情，補齊回看期及進場後行情，再使用已儲存的 Bloomberg／官方行情回測。"
        />
      ) : (
        <>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            {[
              ['含持倉淨損益', pnlLabel(r.instrument, r.net_bp)],
              ['已實現損益', pnlLabel(r.instrument, r.realized_bp)],
              ['逐日最大回撤', pnlLabel(r.instrument, r.max_drawdown_bp)],
              [
                '每筆已平倉平均',
                r.average_trade_bp === null
                  ? '—'
                  : pnlLabel(r.instrument, r.average_trade_bp),
              ],
            ].map(([label, value]) => (
              <div className="rounded-lg bg-slate-50 p-3" key={label}>
                <p className="text-xs text-muted-foreground">{label}</p>
                <p className="mt-1 text-lg font-semibold">{value}</p>
              </div>
            ))}
          </div>
          <h3 className="text-sm font-semibold">累積損益（含未平倉評價）</h3>
          <div className="h-64" aria-label="累積損益曲線">
            <ResponsiveContainer
              width="100%"
              height="100%"
              minWidth={0}
              initialDimension={{ width: 600, height: 256 }}
            >
              <LineChart
                data={r.equity.map((x) => ({
                  ...x,
                  net_bp: isReturn(r.instrument) ? x.net_bp / 100 : x.net_bp,
                }))}
              >
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis dataKey="date" minTickGap={40} tick={{ fontSize: 11 }} />
                <YAxis
                  tick={{ fontSize: 11 }}
                  unit={isReturn(r.instrument) ? '%' : ' bp'}
                />
                <Tooltip
                  formatter={(value) => [
                    `${Number(value).toFixed(2)} ${isReturn(r.instrument) ? '%' : 'bp'}`,
                    '累積淨損益',
                  ]}
                />
                <Line
                  type="linear"
                  dataKey="net_bp"
                  stroke="#0891b2"
                  dot={false}
                  isAnimationActive={false}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
          <h3 className="text-sm font-semibold">
            逐筆交易（{r.trades.length} 筆）
          </h3>
          {r.trades.length ? (
            <div className="max-h-96 overflow-auto">
              <table className="w-full text-xs">
                <thead>
                  <tr className="border-b bg-slate-50">
                    {[
                      '訊號日',
                      '進場日',
                      '出場／評價日',
                      '方向',
                      '進場水準',
                      '出場／評價水準',
                      '成本',
                      '淨損益',
                      '狀態',
                    ].map((x) => (
                      <th className={cell} key={x}>
                        {x}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {r.trades.map((t) => (
                    <tr className="border-b" key={t.entry_date}>
                      <td className={cell}>{t.signal_date}</td>
                      <td className={cell}>{t.entry_date}</td>
                      <td className={cell}>{t.mark_date}</td>
                      <td className={cell}>
                        {directionLabel(t.direction, r.instrument)}
                      </td>
                      <td className={cell}>
                        {levelLabel(r.instrument, t.entry_yield)}
                      </td>
                      <td className={cell}>
                        {levelLabel(r.instrument, t.mark_yield)}
                      </td>
                      <td className={cell}>
                        {pnlLabel(r.instrument, t.cost_bp)}
                      </td>
                      <td className={cell}>
                        {pnlLabel(r.instrument, t.net_bp)}
                      </td>
                      <td className={cell}>
                        {t.status === 'closed' ? '已平倉' : '持倉評價'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="text-sm text-muted-foreground">
              本期間沒有可執行的交易。
            </p>
          )}
        </>
      )}
    </section>
  );
}

export function BacktestView() {
  const today = new Date().toLocaleDateString('sv-SE', {
    timeZone: 'Asia/Taipei',
  });
  const defaultStart = new Date(`${today}T00:00:00Z`);
  defaultStart.setUTCDate(defaultStart.getUTCDate() - 365);
  const [instruments, setInstruments] = useState<BacktestInstrument[]>([]);
  const [catalogError, setCatalogError] = useState<string | null>(null);
  const [catalogLoading, setCatalogLoading] = useState(true);
  const [revision, setRevision] = useState(0);
  const [country, setCountry] = useState('all');
  const [kind, setKind] = useState('all');
  const [series, setSeries] = useState('all');
  const [data, setData] = useState<BacktestResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const running = useRef(false);
  const controller = useRef<AbortController | null>(null);
  useEffect(() => () => controller.current?.abort(), []);
  useEffect(() => {
    const abort = new AbortController();
    void request<{ items: BacktestInstrument[] }>('/backtests/instruments', {
      signal: abort.signal,
    })
      .then((response) => {
        setInstruments(response.items);
        setCatalogError(null);
      })
      .catch((err) => {
        if (!abort.signal.aborted)
          setCatalogError(err instanceof Error ? err.message : '無法讀取商品');
      })
      .finally(() => {
        if (!abort.signal.aborted) setCatalogLoading(false);
      });
    return () => abort.abort();
  }, [revision]);
  const available = instruments.filter(
    (i) =>
      (country === 'all' || (i.countries ?? [i.country]).includes(country)) &&
      (kind === 'all' || (i.kind ?? 'yield') === kind),
  );
  const selected = available.find((i) => i.series_id === series);
  return (
    <div className="space-y-5">
      <div>
        <h2 className="text-xl font-semibold">回測與機會</h2>
        <p className="mt-1 text-sm text-muted-foreground">
          使用商品反應全部數據：公債、IRS／OIS、Swap
          Spread、股市、匯率、Credit，並保留跨國利差與 Curve。
        </p>
      </div>
      <form
        className="space-y-4 rounded-xl border bg-white p-4"
        onSubmit={async (event) => {
          event.preventDefault();
          if (running.current) return;
          const form = new FormData(event.currentTarget);
          running.current = true;
          setBusy(true);
          setError(null);
          setData(null);
          const abort = new AbortController();
          controller.current = abort;
          try {
            const result = await request<BacktestResponse>('/backtests/run', {
              method: 'POST',
              signal: abort.signal,
              body: JSON.stringify(Object.fromEntries(form.entries())),
            });
            if (!abort.signal.aborted) setData(result);
          } catch (err) {
            if (!abort.signal.aborted)
              setError(err instanceof Error ? err.message : '回測失敗');
          } finally {
            running.current = false;
            if (!abort.signal.aborted) setBusy(false);
          }
        }}
      >
        <fieldset disabled={busy} className="space-y-4">
          <legend className="mb-3 font-semibold">策略設定</legend>
          {catalogLoading && (
            <output className="text-sm">正在讀取商品與資料覆蓋…</output>
          )}
          {catalogError && (
            <div role="alert" className="text-sm text-red-700">
              商品載入失敗：{catalogError}{' '}
              <Button
                type="button"
                variant="outline"
                onClick={() => {
                  setCatalogLoading(true);
                  setRevision((r) => r + 1);
                }}
              >
                重新載入商品
              </Button>
            </div>
          )}
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <Field label="商品類別">
              <select
                name="kind"
                aria-label="商品類別"
                className={control}
                value={kind}
                onChange={(e) => {
                  setKind(e.target.value);
                  setSeries('all');
                }}
              >
                <option value="all">全部類別</option>
                <option value="yield">單一利率</option>
                <option value="cross_country">跨國利差</option>
                <option value="curve">Curve（長端 − 短端）</option>
                <option value="swap_spread">Swap Spread</option>
                <option value="equity">股市</option>
                <option value="fx">匯率</option>
                <option value="credit">Credit（OAS／CDS／總報酬）</option>
              </select>
            </Field>
            <Field label="國家">
              <select
                name="country"
                aria-label="國家"
                className={control}
                value={country}
                onChange={(e) => {
                  setCountry(e.target.value);
                  setSeries('all');
                }}
              >
                <option value="all">全部國家</option>
                {['US', 'UK', 'EA', 'DE', 'FR', 'IT', 'ES'].map((c) => (
                  <option key={c}>{c}</option>
                ))}
              </select>
            </Field>
            <Field label="商品">
              <select
                name="series_id"
                aria-label="商品"
                className={control}
                value={series}
                onChange={(e) => setSeries(e.target.value)}
              >
                <option value="all">全部商品（掃描機會）</option>
                {available.map((i) => (
                  <option
                    key={`${i.country}:${i.series_id}`}
                    value={i.series_id}
                  >
                    {i.country} · {i.name} · {kindLabel(i)}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="Normal Level 樣本筆數">
              <Input
                name="normal_lookback"
                type="number"
                min="2"
                max="2520"
                step="1"
                defaultValue="60"
                required
              />
            </Field>
            <Field label="策略">
              <select name="strategy" aria-label="策略" className={control}>
                <option value="momentum">利率動能</option>
                <option value="mean_reversion">利率均值回歸</option>
              </select>
            </Field>
            <Field label="回看筆數">
              <Input
                name="lookback"
                type="number"
                min="2"
                max="252"
                step="1"
                defaultValue="20"
                required
              />
            </Field>
            <Field label="開始日期">
              <Input
                name="start_date"
                type="date"
                defaultValue={defaultStart.toISOString().slice(0, 10)}
                required
              />
            </Field>
            <Field label="結束日期">
              <Input
                name="end_date"
                type="date"
                defaultValue={today}
                required
              />
            </Field>
            <Field label="持有筆數">
              <Input
                name="holding_period"
                type="number"
                min="1"
                max="252"
                step="1"
                defaultValue="5"
                required
              />
            </Field>
            <Field label="觸發門檻（bp）">
              <Input
                name="threshold_bp"
                type="number"
                min="0.01"
                max="1000"
                step="0.01"
                defaultValue="5"
                required
              />
            </Field>
            <Field label="來回成本（bp）">
              <Input
                name="cost_bp"
                type="number"
                min="0"
                max="100"
                step="0.01"
                defaultValue="1"
                required
              />
            </Field>
            <Field label="股匯／總報酬門檻（%）">
              <Input
                name="threshold_pct"
                type="number"
                min="0.0001"
                max="1000"
                step="0.0001"
                defaultValue="1"
                required
              />
            </Field>
            <Field label="股匯／總報酬來回成本（報酬 bp）">
              <Input
                name="return_cost_bp"
                type="number"
                min="0"
                max="1000"
                step="0.01"
                defaultValue="5"
                required
              />
            </Field>
          </div>
          <p className="text-xs text-muted-foreground">
            {selected
              ? `已儲存行情 ${selected.points} 筆 · ${selected.first_date ?? '—'} ～ ${selected.last_date ?? '—'}`
              : `可掃描 ${available.length} 個商品，其中 ${available.filter((i) => i.points > 0).length} 個已有歷史行情。`}{' '}
            與商品反應共用完整商品目錄及有擷取紀錄的 Bloomberg
            行情；回測使用完整已儲存歷史，不限商品反應畫面的 210
            天。保留無行情商品；國家篩選包含共用歐元商品與所屬信用市場，雙腿取共同日期、不補值。
          </p>
          <Button
            type="submit"
            disabled={
              busy ||
              catalogLoading ||
              Boolean(catalogError) ||
              !available.length
            }
          >
            {busy ? '回測執行中…' : '執行回測與機會掃描'}
          </Button>
        </fieldset>
      </form>
      <details className="rounded-xl border bg-slate-50 p-4 text-sm">
        <summary className="cursor-pointer font-medium">
          計算方式與結果範圍
        </summary>
        <div className="mt-3 space-y-2 text-muted-foreground">
          <p>
            Normal Level 使用觀察日前 N 筆平均，正常區間為 ±1
            樣本標準差，與策略回看筆數分開設定。腿貢獻使用相同對齊日期；沒有足夠樣本時不計算基準。跨國利差為
            A−B，Curve 為長端−短端；每腿等 DV01，來回成本為整組交易總成本。
          </p>
          <p>
            動能策略比較目前與回看筆數前的利率，順著利率走勢交易；均值回歸比較目前利率與前
            N
            筆平均，反向交易。股匯與總報酬指數改以相對報價變動判斷動能／回歸。訊號達到各自門檻後，於下一筆行情進場，同商品不重疊持倉，按設定筆數持有後出場。
          </p>
          <p>
            損益 = 存續期間方向 ×（進場利率 − 出場利率）× 100 −
            成本。每次進出各扣一半來回成本。未平倉以最後行情評價，只扣進場成本。勝率與平均交易只計已平倉；回撤依逐筆行情的累積損益計算，包含未實現損益。
            OAS／CDS 已為 bp，不再乘 100。股匯／總報酬損益 = 方向
            ×（評價／進場報價 − 1）−
            成本，固定每筆進場名目本金，逐日評價不複利。報酬成本 100 bp =
            1%。Normal 偏離對利率／利差顯示 bp，對股匯／總報酬顯示相對平均的 %。
          </p>
          <p>
            使用目前資料庫中的歷史值，沒有當時資料版本保證；跨國同日收盤未必同時。不含債息、融資、匯率及避險成本、凸性及實際成交限制，不代表完整投資報酬。缺少行情不補值，持有筆數為可用觀察筆數，並非日曆天數。反覆調參後的歷史結果可能偏樂觀，請另選未參與調參的期間驗證。
          </p>
        </div>
      </details>
      {busy && <output className="block text-sm">正在使用歷史行情回測…</output>}
      {error && (
        <p
          role="alert"
          className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700"
        >
          {error}
        </p>
      )}
      {data && (
        <BacktestResults key={JSON.stringify(data.parameters)} data={data} />
      )}
    </div>
  );
}
