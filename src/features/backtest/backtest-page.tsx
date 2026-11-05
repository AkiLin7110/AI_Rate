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
import { Textarea } from '@/shared/ui/textarea-control';
import type {
  BacktestInstrument,
  BacktestResponse,
  BacktestResult,
} from './backtest-types';

const control = 'h-9 rounded-lg border border-input bg-white px-2 text-sm';
const cell = 'px-3 py-2 text-left whitespace-nowrap';
const directionLabel = (direction: number) =>
  direction > 0 ? '做多存續期間（利率下跌）' : '做空存續期間（利率上升）';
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
        </p>
        <p className="mt-1">
          {valid.length} 個商品可回測 · {results.length - valid.length}{' '}
          個資料不足 · {candidates.length} 個最近行情觸發訊號
        </p>
      </div>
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
                    {directionLabel(signal.direction)}
                  </p>
                  <p className="mt-1 text-xs">
                    訊號 {signal.date} · 利率 {signal.yield_pct.toFixed(3)}% ·
                    偏移 {signed(signal.signal_bp)} bp
                  </p>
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
          各商品獨立回測；bp 為每單位 DV01
          的損益，非投資報酬率。資料期間不同時，排行不宜直接比較。
        </p>
        <div className="mt-3 overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b bg-slate-50">
                {[
                  '商品／查看明細',
                  '資料筆數',
                  '期間',
                  '淨損益 bp',
                  '最大回撤 bp',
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
                    {r.status === 'ok' ? signed(r.net_bp, 2) : '—'}
                  </td>
                  <td className={cell}>
                    {r.status === 'ok' ? r.max_drawdown_bp.toFixed(2) : '—'}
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
      {r.status === 'insufficient_data' ? (
        <Empty
          title="歷史資料不足"
          description="請補齊回看期及進場後行情；可使用已儲存的 Bloomberg／官方行情，或貼入單一商品的 CSV。"
        />
      ) : (
        <>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            {[
              ['含持倉淨損益', `${signed(r.net_bp, 2)} bp`],
              ['已實現損益', `${signed(r.realized_bp, 2)} bp`],
              ['逐日最大回撤', `${r.max_drawdown_bp.toFixed(2)} bp`],
              [
                '每筆已平倉平均',
                r.average_trade_bp === null
                  ? '—'
                  : `${signed(r.average_trade_bp, 2)} bp`,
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
              <LineChart data={r.equity}>
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis dataKey="date" minTickGap={40} tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} unit=" bp" />
                <Tooltip
                  formatter={(value) => [
                    `${Number(value).toFixed(2)} bp`,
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
                      '進場利率 %',
                      '出場／評價 %',
                      '成本 bp',
                      '淨損益 bp',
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
                        {t.direction > 0 ? '多存續期間' : '空存續期間'}
                      </td>
                      <td className={cell}>{t.entry_yield.toFixed(3)}</td>
                      <td className={cell}>{t.mark_yield.toFixed(3)}</td>
                      <td className={cell}>{t.cost_bp.toFixed(2)}</td>
                      <td className={cell}>{signed(t.net_bp, 2)}</td>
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
  const [country, setCountry] = useState('US');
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
    (i) => country === 'all' || i.country === country,
  );
  const selected = available.find((i) => i.series_id === series);
  return (
    <div className="space-y-5">
      <div>
        <h2 className="text-xl font-semibold">回測與機會</h2>
        <p className="mt-1 text-sm text-muted-foreground">
          檢驗利率策略，找出值得追蹤的商品與進出場條件。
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
            <Field label="利率商品">
              <select
                name="series_id"
                aria-label="利率商品"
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
                    {i.country} · {i.name}
                  </option>
                ))}
              </select>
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
          </div>
          <p className="text-xs text-muted-foreground">
            {selected
              ? `已儲存行情 ${selected.points} 筆 · ${selected.first_date ?? '—'} ～ ${selected.last_date ?? '—'}`
              : `可掃描 ${available.length} 個利率商品，其中 ${available.filter((i) => i.points > 0).length} 個已有歷史行情。`}{' '}
            僅納入百分比利率序列，排除價格型期貨與示範行情。
          </p>
          <details className="rounded-lg border p-3">
            <summary className="cursor-pointer text-sm font-medium">
              貼入歷史利率 CSV（選填）
            </summary>
            <div className="mt-3 space-y-2">
              <p className="text-xs text-muted-foreground">
                先選單一商品，再貼入 date,value 標頭與每日行情；value
                為百分比利率，例如
                4.25。暖身行情可早於開始日期。此資料只用於本次回測，不寫入資料庫。
              </p>
              <Field label="歷史利率 CSV">
                <Textarea
                  name="csv_text"
                  className="max-h-48 overflow-y-auto"
                  rows={6}
                  maxLength={2000000}
                  placeholder={'date,value\n2026-01-02,4.25\n2026-01-05,4.20'}
                />
              </Field>
            </div>
          </details>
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
            動能策略比較目前與回看筆數前的利率，順著利率走勢交易；均值回歸比較目前利率與前
            N
            筆平均，反向交易。訊號達到門檻後，於下一筆行情進場，同商品不重疊持倉，按設定筆數持有後出場。
          </p>
          <p>
            損益 = 存續期間方向 ×（進場利率 − 出場利率）× 100 −
            成本。每次進出各扣一半來回成本。未平倉以最後行情評價，只扣進場成本。勝率與平均交易只計已平倉；回撤依逐筆行情的累積損益計算，包含未實現損益。
          </p>
          <p>
            使用目前資料庫中的歷史值，沒有當時資料版本保證；不含債息、融資、凸性及實際成交限制，不代表完整投資報酬。缺少行情不補值，持有筆數為可用觀察筆數，並非日曆天數。反覆調參後的歷史結果可能偏樂觀，請另選未參與調參的期間驗證。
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
