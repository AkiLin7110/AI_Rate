import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { signed } from '@/shared/dashboard-helpers';
import type { BacktestInstrument, BacktestResult } from './backtest-types';

export const kindLabel = (item: BacktestInstrument) =>
  ({
    curve: 'Curve',
    cross_country: '跨國利差',
    yield: '單一利率',
    swap_spread: 'Swap Spread',
    equity: '股市',
    fx: '匯率',
    fx_swap: 'FX Swap 遠期點',
    credit:
      item.credit_group === 'total_return'
        ? 'Credit 總報酬'
        : item.credit_group === 'cds'
          ? 'Credit CDS'
          : 'Credit OAS',
  })[item.kind ?? 'yield'];

export const isReturn = (item: BacktestInstrument) =>
  !['pct', 'bp', 'points'].includes(item.unit ?? 'pct');
export const isPoints = (item: BacktestInstrument) => item.unit === 'points';
export const moveUnitLabel = (item: BacktestInstrument) =>
  isPoints(item) ? '點' : 'bp';
export const basisLabel = (item: BacktestInstrument) =>
  isPoints(item)
    ? `遠期點差 · ${item.fx_pair ?? item.name}`
    : isReturn(item)
      ? '名目本金報酬 %'
      : '每單位 DV01 bp';
export const levelValue = (item: BacktestInstrument, value: number) =>
  item.display_unit === 'bp' && (item.unit ?? 'pct') === 'pct'
    ? value * 100
    : value;
export const pnlLabel = (item: BacktestInstrument, value: number, digits = 2) =>
  `${signed(isReturn(item) ? value / 100 : value, digits)} ${isReturn(item) ? '%' : moveUnitLabel(item)}`;

export const levelLabel = (item: BacktestInstrument, value: number | null) =>
  value === null
    ? '—'
    : item.display_unit === 'bp' || item.unit === 'bp'
      ? `${levelValue(item, value).toFixed(2)} bp`
      : (item.unit ?? 'pct') === 'pct'
        ? `${value.toFixed(3)}%`
        : item.unit === 'fx'
          ? value.toFixed(4)
          : `${value.toFixed(2)} 點`;

export function directionLabel(direction: number, item: BacktestInstrument) {
  if (isPoints(item))
    return direction > 0 ? '做多遠期點（點數上升）' : '做空遠期點（點數下降）';
  if (isReturn(item))
    return direction > 0 ? '做多（報價上升）' : '做空（報價下跌）';
  if (item.kind === 'swap_spread')
    return direction > 0
      ? 'Swap Spread 下降（多 IRS／空公債久期）'
      : 'Swap Spread 上升（空 IRS／多公債久期）';
  if (item.unit === 'bp')
    return direction > 0 ? '利差收窄曝險' : '利差擴大曝險';
  if (item.kind === 'curve')
    return direction > 0
      ? 'Curve 趨平（多長端／空短端）'
      : 'Curve 趨陡（空長端／多短端）';
  if (item.kind === 'cross_country')
    return direction > 0 ? '利差收窄（多 A／空 B）' : '利差擴大（空 A／多 B）';
  return direction > 0
    ? '做多存續期間（利率下跌）'
    : '做空存續期間（利率上升）';
}

export function deviationDriver(result: BacktestResult) {
  if (!result.normal) return '請重新啟動本機工作台後重跑';
  const contributions = result.normal?.contributions ?? [];
  const driver = [...contributions].sort(
    (a, b) => Math.abs(b.contribution_bp) - Math.abs(a.contribution_bp),
  )[0];
  return driver
    ? `${driver.name} 貢獻 ${pnlLabel(result.instrument, driver.contribution_bp)}`
    : '待補足正常水準樣本';
}

export function NormalLevelPanel({ result: r }: { result: BacktestResult }) {
  const n = r.normal;
  if (!n) return null;
  return (
    <section className="space-y-3 rounded-xl border border-cyan-100 bg-cyan-50/40 p-4">
      <h3 className="font-semibold">Normal Level 與偏離原因</h3>
      <p className="text-xs text-muted-foreground">
        {kindLabel(r.instrument)} · {r.instrument.formula ?? r.instrument.name}
        {r.instrument.legs
          ? '；A 為第一腿、B 為第二腿，交易方向指存續期間。'
          : ''}
      </p>
      {r.instrument.quote && (
        <p className="text-xs text-muted-foreground">{r.instrument.quote}</p>
      )}
      {n.age_days != null && (
        <p
          className={`text-xs ${n.age_days > 7 ? 'font-medium text-amber-700' : 'text-muted-foreground'}`}
        >
          距結束日 {n.age_days} 天
          {n.age_days > 7
            ? ' · 行情偏舊，請先補齊資料再評估偏離。'
            : ' · 此為所選期間最後觀察，並非即時報價。'}
        </p>
      )}
      {n.status !== 'ok' ? (
        <p className="text-sm">
          正常水準資料不足：需最新觀察之前 {n.required_count} 筆，已有{' '}
          {n.sample_count} 筆；本次期間內須有行情。
          {n.as_of ? ` 最新觀察 ${n.as_of}。` : ''}
        </p>
      ) : (
        <>
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            {[
              ['目前水準', levelLabel(r.instrument, n.current_value)],
              ['Normal Level（歷史平均）', levelLabel(r.instrument, n.mean)],
              ['偏離 Normal', pnlLabel(r.instrument, n.deviation_bp!)],
              [
                'Z-score / 歷史百分位',
                `${n.z_score === null ? '—（歷史零波動）' : `${signed(n.z_score, 2)}σ`} / ${n.percentile!.toFixed(1)}%`,
              ],
            ].map(([label, value]) => (
              <div className="rounded-lg bg-white p-3" key={label}>
                <p className="text-xs text-muted-foreground">{label}</p>
                <p className="mt-1 font-semibold">{value}</p>
              </div>
            ))}
          </div>
          <p className="text-xs text-muted-foreground">
            觀察日 {n.as_of} · 基準 {n.first_date} ～ {n.last_date}，前{' '}
            {n.sample_count} 筆（排除觀察日） · 正常區間（平均 ±1 樣本標準差）：
            {levelLabel(r.instrument, n.lower)} ～{' '}
            {levelLabel(r.instrument, n.upper)}
            。此為歷史統計參考，並非基本面公允價值或保證回歸區間。
          </p>
          <div className="h-52" aria-label="商品水準與 Normal Level">
            <ResponsiveContainer
              width="100%"
              height="100%"
              minWidth={0}
              initialDimension={{ width: 600, height: 208 }}
            >
              <LineChart
                data={n.history.map((x) => ({
                  ...x,
                  value: levelValue(r.instrument, x.value),
                }))}
              >
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis dataKey="date" minTickGap={40} tick={{ fontSize: 11 }} />
                <YAxis
                  domain={['auto', 'auto']}
                  tick={{ fontSize: 11 }}
                  unit={
                    r.instrument.display_unit === 'bp' ||
                    r.instrument.unit === 'bp'
                      ? ' bp'
                      : isReturn(r.instrument)
                        ? ''
                        : '%'
                  }
                />
                <Tooltip
                  formatter={(value) => [Number(value).toFixed(3), '商品水準']}
                />
                {[n.mean!, n.lower!, n.upper!].map((value, index) => (
                  <ReferenceLine
                    key={index}
                    y={levelValue(r.instrument, value)}
                    stroke={index === 0 ? '#0891b2' : '#94a3b8'}
                    strokeDasharray="4 4"
                  />
                ))}
                <Line
                  type="linear"
                  dataKey="value"
                  stroke="#0f172a"
                  dot={false}
                  isAnimationActive={false}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
          <p className="text-xs text-muted-foreground">
            黑線為基準樣本與最新行情；藍虛線為本次 Normal，灰虛線為
            ±1σ；固定參考線不代表各歷史日當時可得的基準。
          </p>
          <h4 className="text-sm font-semibold">可驗證的數值分解</h4>
          <p className="text-sm">
            {deviationDriver(r)}。各腿以相同基準日期計算，貢獻合計為商品偏離。
          </p>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr>
                  {[
                    '商品腿／公式權重',
                    '目前水準',
                    '同日期樣本平均',
                    '偏離貢獻',
                  ].map((label) => (
                    <th className="whitespace-nowrap px-2 py-2" key={label}>
                      {label}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {n.contributions.map((c) => (
                  <tr className="border-t" key={c.name}>
                    <td className="px-2 py-2">
                      {c.name}（{c.weight > 0 ? '+' : '−'}1）
                    </td>
                    <td className="px-2 py-2">
                      {levelLabel(
                        {
                          ...r.instrument,
                          unit: c.unit ?? 'pct',
                          display_unit: c.unit ?? 'pct',
                        },
                        c.current_value ?? c.current_pct,
                      )}
                    </td>
                    <td className="px-2 py-2">
                      {levelLabel(
                        {
                          ...r.instrument,
                          unit: c.unit ?? 'pct',
                          display_unit: c.unit ?? 'pct',
                        },
                        c.mean_value ?? c.mean_pct,
                      )}
                    </td>
                    <td className="whitespace-nowrap px-2 py-2">
                      {pnlLabel(r.instrument, c.contribution_bp)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="space-y-1 rounded-lg border bg-white p-3 text-xs">
            <h4 className="font-semibold">市場原因待驗證</h4>
            <p>
              {r.instrument.kind === 'equity'
                ? '對照獲利預期、成長、折現率與風險偏好，檢查股市指數偏離；價格指數不含股息。'
                : r.instrument.kind === 'fx'
                  ? '對照報價方向、相對利率、國際收支與風險情緒；此處衡量報價變動，未含外匯利差或遠期點。'
                  : r.instrument.kind === 'credit'
                    ? '對照違約與評級風險、流動性、信用供給及風險偏好；總報酬另受利率與票息影響，CDS generic 含換券影響。'
                    : r.instrument.kind === 'swap_spread'
                      ? '對照交換市場、融資、抵押品稀缺性與公債供給，判斷 IRS／OIS 與公債利率相對變動。'
                      : r.instrument.kind === 'curve'
                        ? '對照短端央行路徑與長端通膨／期限溢酬、公債供給及資金流，判斷斜率偏離是政策重估還是長端風險補償。'
                        : r.instrument.kind === 'cross_country'
                          ? '對照兩國央行路徑、成長與通膨差、主權信用與供給、匯率避險成本，判斷利差偏離是否有結構性理由。'
                          : '對照央行路徑、成長與通膨、期限／信用溢酬、發債供給及資金流，判斷利率中樞是否已改變。'}
            </p>
            <p>
              這些是研究檢核項，尚未連結當時事件證據，不能視為已證實成因。統計偏離本身不等於進場訊號；請搭配行情日期、交易成本、回測及風險限額判斷。
            </p>
          </div>
        </>
      )}
    </section>
  );
}
