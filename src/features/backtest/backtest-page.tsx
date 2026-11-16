import { useCallback, useEffect, useRef, useState } from 'react';
import { request } from '@/shared/api-client';
import { Empty, Field } from '@/shared/dashboard-helpers';
import { Button } from '@/shared/ui/button-control';
import { Input } from '@/shared/ui/input-control';
import type {
  BacktestInstrument,
  BacktestResponse,
  BacktestResult,
  CapitalResult,
} from './backtest-types';
import {
  NormalLevelPanel,
  directionLabel,
  kindLabel,
  levelLabel,
  pnlLabel,
} from './normal-level-panel';
import { MarketReactionPanel } from './market-reaction-panel';
import { ReasonCapitalPanel } from './reason-capital-panel';
import { CapitalMetrics, CapitalTrades } from './capital-results';
import { BacktestCharts } from './backtest-charts';
import { CapitalComparison } from './capital-comparison';
import { resultId } from './result-order';
import { ResultsWorkbench } from './results-workbench';

const control = 'h-9 rounded-lg border border-input bg-white px-2 text-sm';
const cell = 'px-4 py-3 text-left whitespace-nowrap tabular-nums';
const sourceLabel = (source: string) =>
  ({
    bloomberg: 'Bloomberg',
    official: '官方行情',
    user_csv: '使用者 CSV（未核實）',
  })[source] ?? source;

export function BacktestResults({ data }: { data: BacktestResponse }) {
  return (
    <ResultsWorkbench
      data={data}
      renderDetail={(active) => (
        <BacktestDetail
          key={resultId(active)}
          result={active}
          parameters={data.parameters}
        />
      )}
    />
  );
}

function BacktestDetail({
  result: r,
  parameters,
}: {
  result: BacktestResult;
  parameters: BacktestResponse['parameters'];
}) {
  const [capital, setCapital] = useState<CapitalResult | null>(
    r.capital ?? null,
  );
  const [mode, setMode] = useState<'fixed' | 'capital'>(
    r.capital?.status === 'ok' ? 'capital' : 'fixed',
  );
  const capitalChanged = useCallback((next: CapitalResult | null) => {
    setCapital(next);
    setMode(next?.status === 'ok' ? 'capital' : 'fixed');
  }, []);
  const showingCapital = mode === 'capital' && capital?.status === 'ok';
  return (
    <section className="space-y-5 rounded-2xl border bg-white p-4 sm:p-5">
      <div>
        <p className="mb-1 text-xs font-medium text-cyan-700">
          商品明細 · {r.instrument.country} · {kindLabel(r.instrument)}
        </p>
        <h2 className="text-lg font-semibold">
          {r.instrument.name} · 回測明細
        </h2>
        <p className="mt-1 text-xs text-muted-foreground">
          {r.instrument.ticker} · 來源：
          {r.sources.map(sourceLabel).join('、') || '尚無行情'} · 期間前暖身資料{' '}
          {r.warmup_count} 筆
        </p>
      </div>
      <NormalLevelPanel result={r} />
      <ReasonCapitalPanel
        key={resultId(r)}
        result={r}
        parameters={parameters}
        onCapitalChange={capitalChanged}
      />
      <MarketReactionPanel result={r} />
      {r.status === 'insufficient_data' ? (
        <Empty
          title="歷史資料不足"
          description="請先更新 Bloomberg 行情，補齊回看期及進場後行情，再使用已儲存的 Bloomberg／官方行情回測。"
        />
      ) : (
        <>
          <fieldset
            className="min-w-0 flex flex-wrap gap-2"
            aria-label="回測損益口徑"
          >
            <Button
              type="button"
              variant={mode === 'fixed' ? 'default' : 'outline'}
              aria-pressed={mode === 'fixed'}
              onClick={() => setMode('fixed')}
            >
              固定單位回測
            </Button>
            <Button
              type="button"
              variant={showingCapital ? 'default' : 'outline'}
              aria-pressed={Boolean(showingCapital)}
              disabled={capital?.status !== 'ok'}
              onClick={() => setMode('capital')}
            >
              本金模擬（含加碼）
            </Button>
          </fieldset>
          {showingCapital && capital ? (
            <section
              className="space-y-4 min-w-0"
              aria-label="下方本金回測內容"
            >
              <h3 className="font-semibold">本金回測結果 · 含初始投入與加碼</h3>
              <p className="text-xs text-muted-foreground">
                與上方本金模擬使用同一份結果。損益與回撤採本金幣別；行情標記對應實際模擬執行日。
              </p>
              <CapitalMetrics capital={capital} extended />
              <CapitalComparison capital={capital} />
              <BacktestCharts result={r} capital={capital} />
              <h3 className="text-sm font-semibold">
                本金逐筆交易（{capital.trades?.length ?? 0} 筆）
              </h3>
              <CapitalTrades capital={capital} instrument={r.instrument} />
            </section>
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
              <BacktestCharts result={r} />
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
                          <th
                            className={`${cell} sticky top-0 z-10 bg-slate-50 text-xs font-medium text-slate-500`}
                            key={x}
                          >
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
  const [scanMode, setScanMode] = useState<'initial' | 'manual' | null>(null);
  const [automaticResult, setAutomaticResult] = useState(false);
  const busy = scanMode !== null;
  const formRef = useRef<HTMLFormElement>(null);
  const initialStarted = useRef(false);
  const controller = useRef<AbortController | null>(null);
  const executeScan = useCallback(
    async (form: HTMLFormElement, automatic = false) => {
      const payload = Object.fromEntries(new FormData(form).entries());
      controller.current?.abort();
      const abort = new AbortController();
      controller.current = abort;
      setScanMode(automatic ? 'initial' : 'manual');
      setError(null);
      setData(null);
      try {
        const result = await request<BacktestResponse>('/backtests/run', {
          timeoutMs: 180000,
          method: 'POST',
          signal: abort.signal,
          body: JSON.stringify(payload),
        });
        if (!abort.signal.aborted && controller.current === abort) {
          setData(result);
          setAutomaticResult(automatic);
        }
      } catch (err) {
        if (!abort.signal.aborted && controller.current === abort)
          setError(err instanceof Error ? err.message : '回測失敗');
      } finally {
        if (!abort.signal.aborted && controller.current === abort)
          setScanMode(null);
      }
    },
    [],
  );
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
  useEffect(() => {
    if (
      catalogLoading ||
      catalogError ||
      !instruments.length ||
      initialStarted.current ||
      !formRef.current
    )
      return;
    initialStarted.current = true;
    void executeScan(formRef.current, true);
  }, [catalogLoading, catalogError, instruments, executeScan]);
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
          設定範圍與策略，從正常水準偏離、交易訊號及歷史績效觀察商品。
        </p>
      </div>
      <form
        ref={formRef}
        className="space-y-4 rounded-xl border bg-white p-4"
        onSubmit={(event) => {
          event.preventDefault();
          if (!busy) void executeScan(event.currentTarget);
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
          <div className="space-y-5">
            <div>
              <h3 className="mb-3 text-xs font-semibold uppercase tracking-wider text-slate-500">
                01 · 掃描範圍
              </h3>
              <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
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
                    <option value="fx_swap">FX Swap 遠期點</option>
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
              </div>
            </div>
            <div className="border-t pt-4">
              <h3 className="mb-3 text-xs font-semibold tracking-wider text-slate-500">
                02 · 策略與期間
              </h3>
              <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
                <Field label="策略">
                  <select name="strategy" aria-label="策略" className={control}>
                    <option value="momentum">
                      {kind === 'fx_swap' || selected?.unit === 'points'
                        ? '遠期點動能'
                        : '利率動能'}
                    </option>
                    <option value="mean_reversion">
                      {kind === 'fx_swap' || selected?.unit === 'points'
                        ? '遠期點均值回歸'
                        : '利率均值回歸'}
                    </option>
                  </select>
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
              </div>
            </div>
            <details className="rounded-xl border bg-white p-3 sm:p-4">
              <summary className="cursor-pointer text-sm font-medium">
                進階設定 · 正常水準、門檻與成本
              </summary>
              <div className="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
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
                <Field label="FX Swap 觸發門檻（點）">
                  <Input
                    name="threshold_points"
                    type="number"
                    min="0.01"
                    max="100000"
                    step="0.01"
                    defaultValue="2"
                    required
                  />
                </Field>
                <Field label="FX Swap 來回成本（點）">
                  <Input
                    name="point_cost"
                    type="number"
                    min="0"
                    max="100000"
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
            </details>
          </div>
          <p className="text-xs text-muted-foreground">
            {selected
              ? `已儲存行情 ${selected.points} 筆 · ${selected.first_date ?? '—'} ～ ${selected.last_date ?? '—'}`
              : `可掃描 ${available.length} 個商品，其中 ${available.filter((i) => i.points > 0).length} 個已有歷史行情。`}
          </p>
          <details className="text-xs text-muted-foreground">
            <summary className="cursor-pointer">行情覆蓋與資料來源</summary>
            <p className="mt-2 leading-relaxed">
              與商品反應共用完整商品目錄及有擷取紀錄的 Bloomberg
              行情；回測使用完整已儲存歷史，不限商品反應畫面的 210 天。
              保留無行情商品；國家篩選包含共用歐元商品與所屬信用市場，雙腿取共同日期、不補值。
            </p>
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
            FX Swap 使用原生遠期點：動能順勢、均值回歸反向，固定單位損益為方向
            ×（評價點數 − 進場點數）−
            點數成本。允許負值與跨零，不除以進場點數；Normal
            偏離亦為點差。各幣對點數尺度不同，損益排名按幣對分組。這是遠期點行情模擬，未包含即期腿、交割、折現、換期與資金成本；金額試算需另填每點敏感度。
          </p>
          <p>
            使用目前資料庫中的歷史值，沒有當時資料版本保證；跨國同日收盤未必同時。不含債息、融資、匯率及避險成本、凸性及實際成交限制，不代表完整投資報酬。缺少行情不補值，持有筆數為可用觀察筆數，並非日曆天數。反覆調參後的歷史結果可能偏樂觀，請另選未參與調參的期間驗證。
          </p>
        </div>
      </details>
      {busy && (
        <output className="block text-sm">
          {scanMode === 'initial'
            ? '正在使用已儲存行情載入預設分析…'
            : '正在使用歷史行情回測…'}
        </output>
      )}
      {error && (
        <p
          role="alert"
          className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700"
        >
          {error}
        </p>
      )}
      {data && (
        <>
          {automaticResult && (
            <p className="text-sm text-muted-foreground">
              已使用既有行情載入預設分析；修改條件後，按「執行回測與機會掃描」更新結果。
            </p>
          )}
          <BacktestResults key={JSON.stringify(data.parameters)} data={data} />
        </>
      )}
    </div>
  );
}
