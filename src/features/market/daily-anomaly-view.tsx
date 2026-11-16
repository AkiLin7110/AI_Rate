import { useCallback, useEffect, useRef, useState } from 'react';
import { request } from '@/shared/api-client';
import { Button } from '@/shared/ui/button-control';
import { Input } from '@/shared/ui/input-control';
import { Field, signed } from '@/shared/dashboard-helpers';
import { kindLabel, levelLabel } from '../backtest/normal-level-panel';
import type {
  DailyAnomaly,
  DailyScan,
  ScanParameters,
} from './daily-anomaly-types';

const control = 'h-9 rounded-lg border bg-white px-2 text-sm';
export const anomalyKey = (row: DailyAnomaly) =>
  `${row.instrument.country}:${row.instrument.series_id}`;
const number = (value: number | null, digits = 2) =>
  value === null ? '—' : value.toFixed(digits);
const unit = (row: DailyAnomaly) =>
  row.unit === 'points' ? '點' : row.unit === 'return_bp' ? '報酬bp' : 'bp';
const statusText = (row: DailyAnomaly) =>
  ({
    ok: row.is_anomaly ? '異常' : '正常範圍',
    stale_data: '行情日期落後',
    gap_data: '跨多個平日',
    invalid_data: '數值無效',
    insufficient_data: `基準不足 ${row.sample_count}/${row.required_count}`,
  })[row.status];

export function defaultScanDay() {
  const today = new Date().toLocaleDateString('sv-SE', {
    timeZone: 'Asia/Taipei',
  });
  const day = new Date(`${today}T00:00:00Z`);
  day.setUTCDate(day.getUTCDate() - 1);
  while ([0, 6].includes(day.getUTCDay())) day.setUTCDate(day.getUTCDate() - 1);
  return day.toISOString().slice(0, 10);
}

export function MoveChart({ row }: { row: DailyAnomaly }) {
  const values = row.history;
  if (!values.length) return null;
  const scale = Math.max(
    ...values.map((x) => Math.abs(x.move_bp)),
    row.threshold_bp || 0,
    0.01,
  );
  const width = 600,
    height = 170,
    zero = 82,
    barWidth = 550 / values.length;
  return (
    <figure className="rounded-xl bg-slate-50 p-3">
      <figcaption className="mb-2 text-xs text-slate-600">
        每日變動（{unit(row)}）· 最右為掃描日 · 虛線為異常門檻
      </figcaption>
      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="w-full"
        aria-label={`前${row.required_count}筆正常變動與掃描日變動比較`}
      >
        <line x1="25" x2="575" y1={zero} y2={zero} stroke="#94a3b8" />
        {row.threshold_bp !== null &&
          [-1, 1].map((sign) => (
            <line
              key={sign}
              x1="25"
              x2="575"
              y1={zero - ((sign * row.threshold_bp!) / scale) * 65}
              y2={zero - ((sign * row.threshold_bp!) / scale) * 65}
              stroke="#d97706"
              strokeDasharray="5 4"
            />
          ))}
        {values.map((point, i) => {
          const size = Math.max(0.7, (Math.abs(point.move_bp) / scale) * 65);
          return (
            <rect
              key={point.date}
              x={27 + i * barWidth}
              width={Math.max(1, barWidth - 5)}
              y={point.move_bp >= 0 ? zero - size : zero}
              height={size}
              fill={i === values.length - 1 ? '#d97706' : '#0891b2'}
            >
              <title>
                {`${point.date}：${signed(point.move_bp, 2)} ${unit(row)}`}
              </title>
            </rect>
          );
        })}
        <text x="25" y="165" fontSize="11" fill="#64748b">
          {values[0].date}
        </text>
        <text x="575" y="165" fontSize="11" textAnchor="end" fill="#64748b">
          {values.at(-1)?.date}
        </text>
      </svg>
    </figure>
  );
}

export function AnomalyDetail({ row }: { row: DailyAnomaly }) {
  const item = row.instrument;
  return (
    <section
      aria-label="每日異常明細"
      className="space-y-4 rounded-2xl border bg-white p-4"
    >
      <div>
        <p className="text-xs text-slate-500">
          {item.country} · {kindLabel(item)} · {row.as_of || '尚無行情'}
        </p>
        <h3 className="mt-1 text-lg font-semibold">{item.name}</h3>
        <p className="break-words text-xs text-slate-500">{item.ticker}</p>
      </div>
      <div className="grid grid-cols-3 gap-2">
        {[
          [
            '本日變動',
            row.move_bp === null
              ? '—'
              : `${signed(row.move_bp, 2)} ${unit(row)}`,
          ],
          ['正常日跳動均值', `${number(row.mean_abs_bp)} ${unit(row)}`],
          [
            '放大倍數',
            row.ratio === null ? '基準為零／不足' : `${number(row.ratio)} 倍`,
          ],
        ].map(([label, value]) => (
          <div key={label} className="rounded-xl bg-slate-50 p-3">
            <p className="text-xs text-slate-500">{label}</p>
            <p className="mt-1 text-sm font-semibold tabular-nums">{value}</p>
          </div>
        ))}
      </div>
      {row.status === 'ok' ? (
        <>
          <p className="text-sm">
            行情由 {levelLabel(item, row.previous_value!)}（{row.previous_date}
            ）變為 {levelLabel(item, row.current_value!)}，單日
            {row.move_bp! >= 0 ? '上升' : '下降'}{' '}
            {number(Math.abs(row.move_bp!))} {unit(row)}。異常門檻為{' '}
            {number(row.threshold_bp)} {unit(row)}；
            {row.is_anomaly ? '本日幅度達異常門檻。' : '本日幅度在設定門檻內。'}
          </p>
          <MoveChart row={row} />
          {row.contributions.length > 0 && (
            <div className="rounded-xl border p-3 text-sm">
              <p className="font-medium">各腿對利差變動的貢獻</p>
              {row.contributions.map((leg) => (
                <p key={leg.name}>
                  {leg.name}：變動 {signed(leg.move_bp, 2)} bp × {leg.weight} ={' '}
                  {signed(leg.contribution_bp, 2)} bp
                </p>
              ))}
            </div>
          )}
          <div className="border-t pt-4">
            <h4 className="font-semibold">解釋行情 · 當日來源線索</h4>
            <p className="mt-1 text-xs text-slate-500">
              依同日內文中的市場、商品類別與因素配對；市場背景、方向與因果仍待核對。
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            {row.explanation?.coverage.map((source) => (
              <span
                key={source.kind}
                className="rounded-full bg-slate-100 px-3 py-1 text-xs"
              >
                {source.label}：{source.matched_reports} 篇相關／
                {source.dated_reports} 篇當日
              </span>
            ))}
          </div>
          {row.explanation?.status === 'leads' ? (
            row.explanation.leads.map((lead) => (
              <article
                key={lead.report_id}
                className="space-y-2 rounded-xl border p-3 text-sm"
              >
                <p className="font-medium">{lead.title}</p>
                <p className="text-xs text-slate-500">
                  {lead.source_name} · 發布：{lead.published_at}
                </p>
                <blockquote className="border-l-2 pl-3">
                  {lead.excerpt}
                </blockquote>
                <p className="text-xs text-slate-600">
                  內文因素：{lead.factors.join('、')}。
                  {lead.retrospective && '此來源於事後新增或更新，供回顧核對。'}
                </p>
                <a
                  href={lead.source_url}
                  target="_blank"
                  rel="noreferrer"
                  className="text-cyan-700 underline"
                >
                  開啟來源
                </a>
              </article>
            ))
          ) : (
            <p className="rounded-xl bg-amber-50 p-3 text-sm">
              {row.explanation?.status === 'unavailable'
                ? '來源庫暫時無法讀取；數值掃描已完成。'
                : '本次未找到當日相關內文支持行情原因。可補入當日 Commentary、BBG News 或 Research Daily 後重新掃描。'}
            </p>
          )}
          {row.explanation?.limited && (
            <p className="text-xs text-amber-700">
              來源檢索上限為最近 300 篇、每篇前 10,000 字，目前有內容超出範圍。
            </p>
          )}
        </>
      ) : (
        <p className="rounded-xl bg-amber-50 p-3 text-sm">
          {statusText(row)}。需 {row.required_count}{' '}
          筆有效單日變動作基準，且掃描日與前一筆行情必須相隔一個平日。請確認休市或補齊報價後重掃。
        </p>
      )}
    </section>
  );
}

export function DailyAnomalyView() {
  const [parameters, setParameters] = useState<ScanParameters>(() => ({
    as_of: defaultScanDay(),
    lookback: 20,
    multiple: 2,
    min_move_bp: 2,
    min_move_points: 2,
  }));
  const [data, setData] = useState<DailyScan | null>(null);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState('');
  const [search, setSearch] = useState('');
  const [country, setCountry] = useState('all');
  const [kind, setKind] = useState('all');
  const [filter, setFilter] = useState('anomalies');
  const [selected, setSelected] = useState('');
  const controller = useRef<AbortController | null>(null);
  const scan = useCallback((next: ScanParameters) => {
    controller.current?.abort();
    const abort = new AbortController();
    controller.current = abort;
    return request<DailyScan>('/market/daily-anomalies', {
      method: 'POST',
      body: JSON.stringify(next),
      signal: abort.signal,
      timeoutMs: 60000,
    })
      .then((result) => {
        if (abort.signal.aborted || controller.current !== abort) return;
        setData(result);
      })
      .catch((e) => {
        if (!abort.signal.aborted)
          setError(e instanceof Error ? e.message : '掃描失敗');
      })
      .finally(() => {
        if (!abort.signal.aborted && controller.current === abort)
          setBusy(false);
      });
  }, []);
  const startScan = (next: ScanParameters) => {
    setBusy(true);
    setError('');
    setData(null);
    setSelected('');
    void scan(next);
  };
  useEffect(() => {
    void scan({
      as_of: defaultScanDay(),
      lookback: 20,
      multiple: 2,
      min_move_bp: 2,
      min_move_points: 2,
    });
    return () => controller.current?.abort();
  }, [scan]);
  const rows = (data?.results || []).filter(
    (row) =>
      (kind === 'all' || (row.instrument.kind ?? 'yield') === kind) &&
      (country === 'all' ||
        (row.instrument.countries || [row.instrument.country]).includes(
          country,
        )) &&
      (filter === 'all' ||
        (filter === 'anomalies' ? row.is_anomaly : row.status !== 'ok')) &&
      `${row.instrument.name} ${row.instrument.ticker} ${row.instrument.series_id}`
        .toLowerCase()
        .includes(search.toLowerCase()),
  );
  const active = rows.find((row) => anomalyKey(row) === selected) || rows[0];
  return (
    <div className="space-y-5">
      <header>
        <h2 className="text-xl font-semibold">每日跳動範圍異常掃描</h2>
        <p className="mt-1 text-sm text-slate-600">
          找出單日變動明顯超過平常的商品，再核對當日市場故事。
        </p>
      </header>
      <form
        className="rounded-2xl border bg-white p-4"
        onSubmit={(event) => {
          event.preventDefault();
          startScan(parameters);
        }}
      >
        <fieldset
          disabled={busy}
          className="grid gap-3 sm:grid-cols-2 xl:grid-cols-6"
        >
          <Field label="掃描日期">
            <Input
              aria-label="掃描日期"
              type="date"
              value={parameters.as_of}
              required
              onChange={(e) =>
                setParameters((p) => ({ ...p, as_of: e.target.value }))
              }
            />
          </Field>
          <Field label="基準日變動筆數">
            <Input
              aria-label="基準日變動筆數"
              type="number"
              min={2}
              max={120}
              required
              value={parameters.lookback}
              onChange={(e) =>
                setParameters((p) => ({
                  ...p,
                  lookback: Number(e.target.value),
                }))
              }
            />
          </Field>
          <Field label="平均日跳動倍數">
            <Input
              aria-label="平均日跳動倍數"
              type="number"
              min={1}
              max={100}
              step={0.1}
              required
              value={parameters.multiple}
              onChange={(e) =>
                setParameters((p) => ({
                  ...p,
                  multiple: Number(e.target.value),
                }))
              }
            />
          </Field>
          <Field label="FX Swap 最低變動（點）">
            <Input
              aria-label="FX Swap 最低變動（點）"
              type="number"
              min={0.01}
              max={100000}
              step={0.01}
              required
              value={parameters.min_move_points ?? 2}
              onChange={(e) =>
                setParameters((p) => ({
                  ...p,
                  min_move_points: Number(e.target.value),
                }))
              }
            />
          </Field>
          <Field label="最低變動（bp）">
            <Input
              aria-label="最低變動（bp）"
              type="number"
              min={0.01}
              max={100000}
              step={0.01}
              required
              value={parameters.min_move_bp}
              onChange={(e) =>
                setParameters((p) => ({
                  ...p,
                  min_move_bp: Number(e.target.value),
                }))
              }
            />
          </Field>
          <div className="flex items-end">
            <Button type="submit" className="w-full">
              {busy ? '正在掃描…' : '重新掃描每日異常'}
            </Button>
          </div>
        </fieldset>
        <p className="mt-3 text-xs text-slate-500">
          基準採掃描日前的每日變動絕對值平均，不含掃描日；20 筆基準加掃描日共需
          22 筆收盤報價。利率／利差用市場 bp，股匯／總報酬用報酬 bp（100bp =
          1%）。FX Swap
          使用原生遠期點差，保留零與負值；另採最低點數門檻，同樣套用平均日跳動倍數。預設日期為台北日期前一個平日；週末往前取週五，休市或缺報價另列待補。
        </p>
      </form>
      {busy && (
        <output className="block rounded-xl border p-4 text-sm">
          正在讀取已保存行情與當日來源…
        </output>
      )}
      {error && (
        <div
          role="alert"
          className="rounded-xl border border-red-200 p-4 text-sm text-red-700"
        >
          {error}
          <Button
            variant="outline"
            className="ml-2"
            onClick={() => startScan(parameters)}
          >
            重試每日掃描
          </Button>
        </div>
      )}
      {data && (
        <>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            {[
              ['掃描日', data.parameters.as_of],
              ['異常商品', data.summary.anomalies],
              ['可計算商品', data.summary.eligible],
              ['待補／需確認', data.summary.unavailable],
            ].map(([label, value]) => (
              <div key={label} className="rounded-xl border bg-white p-4">
                <p className="text-xs text-slate-500">{label}</p>
                <p className="mt-1 text-xl font-semibold tabular-nums">
                  {value}
                </p>
              </div>
            ))}
          </div>
          <p className="text-xs text-slate-500">
            本次門檻：{data.parameters.multiple} 倍 × 前{' '}
            {data.parameters.lookback} 筆平均日跳動，且至少{' '}
            {data.parameters.min_move_bp} bp；FX Swap 至少{' '}
            {data.parameters.min_move_points ?? 2}{' '}
            點。異常是幅度提示，可搭配來源核對方向與原因。
          </p>
          <div className="flex flex-wrap gap-3">
            <Input
              aria-label="搜尋異常商品"
              placeholder="搜尋商品／BBG 代碼"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="max-w-xs"
            />
            <select
              aria-label="異常掃描國家"
              className={control}
              value={country}
              onChange={(e) => setCountry(e.target.value)}
            >
              <option value="all">全部市場</option>
              {['US', 'UK', 'EA', 'DE', 'FR', 'IT', 'ES'].map((c) => (
                <option key={c}>{c}</option>
              ))}
            </select>
            <select
              aria-label="異常結果篩選"
              className={control}
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
            >
              <option value="anomalies">只看異常</option>
              <option value="all">全部商品</option>
              <option value="unavailable">待補資料</option>
            </select>
            <select
              aria-label="異常掃描商品類別"
              className={control}
              value={kind}
              onChange={(e) => setKind(e.target.value)}
            >
              <option value="all">全部類別</option>
              {[
                'yield',
                'curve',
                'cross_country',
                'swap_spread',
                'equity',
                'fx',
                'fx_swap',
                'credit',
              ].map((value) => (
                <option key={value} value={value}>
                  {kindLabel({ kind: value } as DailyAnomaly['instrument'])}
                </option>
              ))}
            </select>
            <p className="self-center text-sm text-slate-500">
              {rows.length} 個商品
            </p>
          </div>
          {!rows.length ? (
            <p className="rounded-xl border bg-white p-5 text-sm">
              此篩選沒有異常商品；可查看全部商品或待補資料。
            </p>
          ) : (
            <div className="grid items-start gap-4 xl:grid-cols-2">
              <div
                className="max-h-[650px] overflow-auto rounded-2xl border bg-white"
                aria-label="每日異常商品清單"
              >
                <table className="w-full text-left text-sm">
                  <thead className="sticky top-0 bg-slate-50 text-xs text-slate-600">
                    <tr>
                      {['商品／報價日', '日變動', '正常均值', '倍數／狀態'].map(
                        (label) => (
                          <th key={label} className="p-3">
                            {label}
                          </th>
                        ),
                      )}
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((row) => (
                      <tr
                        key={anomalyKey(row)}
                        className={`border-t ${active === row ? 'bg-cyan-50' : ''}`}
                      >
                        <td className="p-3">
                          <button
                            className="text-left font-medium text-cyan-800 underline underline-offset-2"
                            aria-pressed={active === row}
                            onClick={() => setSelected(anomalyKey(row))}
                          >
                            {row.instrument.name}
                          </button>
                          <p className="text-xs text-slate-500">
                            {row.instrument.country} · {row.as_of || '無報價'}
                          </p>
                        </td>
                        <td className="whitespace-nowrap p-3 tabular-nums">
                          {row.move_bp === null
                            ? '—'
                            : `${row.move_bp >= 0 ? '↑' : '↓'} ${signed(row.move_bp, 2)}`}
                          <p className="text-xs text-slate-500">{unit(row)}</p>
                        </td>
                        <td className="p-3 tabular-nums">
                          {number(row.mean_abs_bp)}
                        </td>
                        <td className="p-3">
                          <p className="font-semibold tabular-nums">
                            {row.ratio === null ? '—' : `${number(row.ratio)}×`}
                          </p>
                          <p
                            className={`text-xs ${row.is_anomaly ? 'text-amber-700' : 'text-slate-500'}`}
                          >
                            {statusText(row)}
                          </p>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {active && <AnomalyDetail row={active} />}
            </div>
          )}
        </>
      )}
    </div>
  );
}
