// "展開完整回測與本金模擬" for the AUD 1W/1M calendar spread tab: the same
// layout as the backtest workbench (fixed-unit vs capital mode, metrics,
// with/without comparison, market and P&L charts with trade markers, trade
// list with tranches), driven by backend/market/aud_kangaroo_calendar.py.
import { useMemo, useState } from 'react';
import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceDot,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { Button } from '@/shared/ui/button-control';
import { input } from '@/shared/workspace-helpers';
import { TradeMarker } from '../backtest/backtest-charts';

export type Tranche = {
  date: string;
  kind: 'initial' | 'add' | 'reduce';
  capital: number;
  spread: number;
  z: number | null;
};
export type CapitalTrade = {
  entry_date: string;
  exit_date: string;
  direction: 'LONG' | 'SHORT';
  exit_reason: string;
  hold_days: number;
  tranches: Tranche[];
  closing_capital: number;
  peak_capital: number;
  net_pnl: number;
  return_pct: number;
  desk_pnl: number;
};
export type CapitalScenario = {
  net_pnl: number;
  max_drawdown: number;
  add_count: number;
  reduce_count: number;
  stop_count: number;
  peak_capital: number;
  trades: CapitalTrade[];
};
export type CapitalView = {
  with_adjust: CapitalScenario;
  without_adjust: CapitalScenario;
  chart: {
    date: string;
    spread: number;
    z: number | null;
    with_adjust: number;
    without_adjust: number;
  }[];
};
export type DetailTrade = {
  entry_date: string;
  exit_date: string;
  direction: 'LONG' | 'SHORT';
  entry_z: number;
  exit_z: number | null;
  entry_spread: number;
  exit_spread: number;
  hold_days: number;
  net_bps: number;
  pnl_aud: number;
  exit_reason: string;
};

export const CAPITAL_FIELDS = [
  ['add_step_z', '加碼間距（Z 比進場再擴大 σ）'],
  ['add_fraction', '每次加碼（初始本金倍數，0＝不加碼）'],
  ['max_multiple', '最高投入（初始本金倍數）'],
  ['reduce_z', '減碼 |Z|（回到此值以內）'],
  ['reduce_fraction', '減碼比例（0～1，0＝不減碼）'],
] as const;
export type CapitalFieldKey = (typeof CAPITAL_FIELDS)[number][0];
export const CAPITAL_DEFAULTS: Record<CapitalFieldKey, string> = {
  add_step_z: '0.5',
  add_fraction: '1',
  max_multiple: '2',
  reduce_z: '0.75',
  reduce_fraction: '0.5',
};

const fmt = (value: number | null | undefined, digits = 2) =>
  value == null || !Number.isFinite(value) ? '—' : value.toFixed(digits);
export const audMoney = (value: number) =>
  `${value < 0 ? '−' : ''}A$${Math.abs(Math.round(value)).toLocaleString('en-US')}`;
export const audSigned = (value: number) =>
  `${value > 0 ? '+' : value < 0 ? '−' : ''}A$${Math.abs(Math.round(value)).toLocaleString('en-US')}`;
const millions = (value: number) =>
  `A$${(value / 1e6).toLocaleString('en-US', { maximumFractionDigits: 2 })}M`;

type Kind = 'entry' | 'add' | 'reduce' | 'exit' | 'stop';
type ChartEvent = {
  id: string;
  date: string;
  kind: Kind;
  direction: number;
  text: string;
};
const kindLabel: Record<Kind, string> = {
  entry: '進場',
  add: '加碼',
  reduce: '減碼',
  exit: '出場',
  stop: '停損出場',
};
const reduceColor = '#059669';

export function chartEvents(
  trades: DetailTrade[],
  capital: CapitalScenario | null,
): ChartEvent[] {
  const events: ChartEvent[] = [];
  const close = (
    id: string,
    date: string,
    direction: number,
    reason: string,
    extra = '',
  ) =>
    events.push({
      id: `${id}:exit`,
      date,
      kind: reason === 'STOP' ? 'stop' : 'exit',
      direction,
      text: `${reason === 'STOP' ? '停損出場' : '出場'}（${reason}）${extra}`,
    });
  if (capital) {
    capital.trades.forEach((trade, index) => {
      const direction = trade.direction === 'LONG' ? 1 : -1;
      trade.tranches.forEach((tranche, batch) => {
        const kind: Kind = tranche.kind === 'initial' ? 'entry' : tranche.kind;
        events.push({
          id: `${index}:${batch}`,
          date: tranche.date,
          kind,
          direction,
          text: `${kindLabel[kind]} · ${trade.direction} · ${tranche.capital < 0 ? '減少' : '投入'} ${millions(Math.abs(tranche.capital))} · Z ${fmt(tranche.z)}`,
        });
      });
      close(
        String(index),
        trade.exit_date,
        direction,
        trade.exit_reason,
        ` · 平倉本金 ${millions(trade.closing_capital)} · ${audSigned(trade.net_pnl)}`,
      );
    });
    return events;
  }
  trades.forEach((trade, index) => {
    const direction = trade.direction === 'LONG' ? 1 : -1;
    events.push({
      id: `${index}:entry`,
      date: trade.entry_date,
      kind: 'entry',
      direction,
      text: `進場 · ${trade.direction} · Z ${fmt(trade.entry_z)}`,
    });
    close(
      String(index),
      trade.exit_date,
      direction,
      trade.exit_reason,
      ` · ${audSigned(trade.pnl_aud)}`,
    );
  });
  return events;
}

function Marker({
  cx = 0,
  cy = 0,
  event,
  offset,
  description,
  legend = false,
}: {
  cx?: number;
  cy?: number;
  event: Pick<ChartEvent, 'kind' | 'direction'>;
  offset: number;
  description: string;
  legend?: boolean;
}) {
  if (event.kind !== 'reduce')
    return (
      <TradeMarker
        cx={cx}
        cy={cy}
        event={{
          id: description,
          date: '',
          kind: event.kind,
          direction: event.direction,
        }}
        offset={offset}
        description={description}
        legend={legend}
      />
    );
  const x = cx + offset;
  return (
    <g
      aria-label={description}
      data-trade-event={legend ? undefined : 'reduce'}
    >
      <title>{description}</title>
      <rect
        x={x - 5}
        y={cy - 5}
        width={10}
        height={10}
        fill={reduceColor}
        stroke="white"
      />
      <path d={`M ${x - 3} ${cy} L ${x + 3} ${cy}`} stroke="white" />
    </g>
  );
}

function EventChart({
  data,
  events,
  label,
  value,
  comparison,
  unit,
  format,
}: {
  data: CapitalView['chart'];
  events: ChartEvent[];
  label: string;
  value: 'spread' | 'with_adjust' | 'without_adjust';
  comparison?: 'without_adjust';
  unit: string;
  format: (point: CapitalView['chart'][number]) => string[];
}) {
  const byDate = useMemo(() => {
    const map = new Map<string, ChartEvent[]>();
    for (const event of events)
      map.set(event.date, [...(map.get(event.date) ?? []), event]);
    return map;
  }, [events]);
  return (
    <div className="h-64 min-w-0" aria-label={label}>
      <ResponsiveContainer
        width="100%"
        height="100%"
        minWidth={0}
        initialDimension={{ width: 600, height: 256 }}
      >
        <LineChart
          data={data}
          margin={{ top: 14, right: 24, bottom: 4, left: 4 }}
        >
          <CartesianGrid strokeDasharray="3 3" />
          <XAxis dataKey="date" minTickGap={40} tick={{ fontSize: 11 }} />
          <YAxis
            domain={['auto', 'auto']}
            tick={{ fontSize: 11 }}
            unit={unit}
            width={72}
            tickFormatter={(tick: number) =>
              tick.toLocaleString('zh-TW', { maximumFractionDigits: 1 })
            }
          />
          <Tooltip
            content={({ active, payload }) => {
              const point = payload?.[0]?.payload as
                | CapitalView['chart'][number]
                | undefined;
              if (!active || !point) return null;
              return (
                <div className="max-w-80 space-y-1 rounded-lg border bg-white p-3 text-xs shadow-sm">
                  <p className="font-semibold">{point.date}</p>
                  {format(point).map((line) => (
                    <p key={line}>{line}</p>
                  ))}
                  {(byDate.get(point.date) ?? []).map((event) => (
                    <p key={event.id}>{event.text}</p>
                  ))}
                </div>
              );
            }}
          />
          <Line
            type="linear"
            dataKey={value}
            stroke="#0891b2"
            dot={false}
            isAnimationActive={false}
          />
          {comparison && (
            <Line
              type="linear"
              dataKey={comparison}
              stroke="#d97706"
              strokeDasharray="6 4"
              dot={false}
              isAnimationActive={false}
            />
          )}
          {data.flatMap((point) =>
            (byDate.get(point.date) ?? []).map((event, index, all) => (
              <ReferenceDot
                key={event.id}
                x={point.date}
                y={point[value]}
                r={5}
                ifOverflow="visible"
                shape={
                  <Marker
                    event={event}
                    offset={(index - (all.length - 1) / 2) * 10}
                    description={`${point.date} · ${event.text}`}
                  />
                }
              />
            )),
          )}
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

function Legend({ capital }: { capital: boolean }) {
  const items: [Kind, number, string][] = [
    ['entry', 1, 'LONG 進場'],
    ['entry', -1, 'SHORT 進場'],
    ...(capital
      ? ([
          ['add', 1, 'LONG 加碼'],
          ['add', -1, 'SHORT 加碼'],
          ['reduce', 1, '減碼'],
        ] as [Kind, number, string][])
      : []),
    ['exit', 1, '出場'],
    ['stop', 1, '停損出場'],
  ];
  return (
    <div
      className="flex flex-wrap gap-x-4 gap-y-1 text-xs"
      aria-label="交易標記圖例"
    >
      {items.map(([kind, direction, text]) => (
        <span key={text} className="inline-flex items-center gap-1">
          <svg width="18" height="18" viewBox="-9 -9 18 18" aria-hidden="true">
            <Marker
              event={{ kind, direction }}
              offset={0}
              description={text}
              legend
            />
          </svg>
          {text}
        </span>
      ))}
    </div>
  );
}

function Tiles({ items }: { items: [string, string][] }) {
  return (
    <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
      {items.map(([label, value]) => (
        <div key={label} className="rounded-lg bg-slate-50 p-3">
          <p className="text-xs text-muted-foreground">{label}</p>
          <p className="mt-1 font-semibold tabular-nums">{value}</p>
        </div>
      ))}
    </div>
  );
}

export function CalendarBacktestDetail({
  label,
  trades,
  winRate,
  capital,
  form,
  onFormChange,
  onApply,
}: {
  label: string;
  trades: DetailTrade[];
  winRate: number | null;
  capital: CapitalView;
  form: Record<CapitalFieldKey, string>;
  onFormChange: (key: CapitalFieldKey, value: string) => void;
  onApply: () => void;
}) {
  const [mode, setMode] = useState<'fixed' | 'capital'>('capital');
  const withAdjust = capital.with_adjust;
  const plain = capital.without_adjust;
  const showCapital = mode === 'capital';
  const events = useMemo(
    () => chartEvents(trades, showCapital ? withAdjust : null),
    [trades, showCapital, withAdjust],
  );
  const pnlLine = (point: CapitalView['chart'][number]) =>
    showCapital
      ? [
          `有加減碼：${audSigned(point.with_adjust)}`,
          `無加減碼：${audSigned(point.without_adjust)}`,
          `差額（有−無）：${audSigned(point.with_adjust - point.without_adjust)}`,
        ]
      : [`累積損益：${audSigned(point.without_adjust)}`];
  return (
    <section className="space-y-5 p-4 pt-0 sm:p-5 sm:pt-0">
      <p className="text-xs text-muted-foreground">
        {label} ·
        每日收盤評價；進場、加碼、減碼與出場都以當日收盤價差成交，與原版規則相同。
      </p>
      <form
        className="space-y-3 rounded-xl border p-3"
        aria-label="加減碼設定"
        onSubmit={(event) => {
          event.preventDefault();
          onApply();
        }}
      >
        <h3 className="font-semibold">加減碼設定</h3>
        <p className="text-xs text-muted-foreground">
          進出場日期與原版完全相同，只改變持有期間的部位大小。持有中（進場後、出場前）每日收盤：Z
          回到減碼 |Z|
          以內時，各批部位同比例減碼並實現該部分損益（每筆一次）；否則 Z
          每比進場 Z
          再擴大一個加碼間距，就加碼一次，直到最高投入本金；減碼後不再加碼。每批部位開倉時扣來回成本，損益
          ＝ 方向 × 價差變動 × 0.0001 × 本金 × 7/365。
        </p>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-5">
          {CAPITAL_FIELDS.map(([key, text]) => (
            <label
              key={key}
              className="flex flex-col justify-between text-xs text-slate-500"
            >
              {text}
              <input
                className={`${input} mt-1`}
                value={form[key]}
                onChange={(event) => onFormChange(key, event.target.value)}
              />
            </label>
          ))}
        </div>
        <Button type="submit" variant="outline">
          重新模擬
        </Button>
      </form>
      <fieldset
        className="flex min-w-0 flex-wrap gap-2"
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
          variant={showCapital ? 'default' : 'outline'}
          aria-pressed={showCapital}
          onClick={() => setMode('capital')}
        >
          本金模擬（含加減碼）
        </Button>
      </fieldset>
      {showCapital ? (
        <section className="min-w-0 space-y-4" aria-label="本金回測內容">
          <h3 className="font-semibold">本金回測結果 · 含初始投入與加減碼</h3>
          <Tiles
            items={[
              ['有加減碼淨損益', audSigned(withAdjust.net_pnl)],
              ['無加減碼淨損益', audSigned(plain.net_pnl)],
              [
                '加減碼損益差額（有−無）',
                audSigned(withAdjust.net_pnl - plain.net_pnl),
              ],
              ['逐日最大回撤（含持倉評價）', audMoney(withAdjust.max_drawdown)],
              ['加碼次數', String(withAdjust.add_count)],
              ['減碼次數', String(withAdjust.reduce_count)],
              ['停損次數', String(withAdjust.stop_count)],
              ['最高投入本金', millions(withAdjust.peak_capital)],
            ]}
          />
          <section
            className="space-y-3 rounded-xl border p-3"
            aria-label="加減碼與無加減碼比較"
          >
            <h3 className="font-semibold">有加減碼／無加減碼損益比較</h3>
            <div className="overflow-x-auto">
              <table className="w-full whitespace-nowrap text-left text-xs">
                <thead>
                  <tr>
                    {[
                      '情境',
                      '淨損益',
                      '逐日最大回撤',
                      '最高投入本金',
                      '加碼次數',
                      '減碼次數',
                      '交易筆數',
                    ].map((text) => (
                      <th key={text} className="p-2">
                        {text}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {(
                    [
                      ['有加減碼', withAdjust],
                      ['無加減碼（原版固定本金）', plain],
                    ] as const
                  ).map(([name, scenario]) => (
                    <tr key={name} className="border-t">
                      <th className="p-2 font-medium">{name}</th>
                      <td className="p-2 tabular-nums">
                        {audSigned(scenario.net_pnl)}
                      </td>
                      <td className="p-2 tabular-nums">
                        {audMoney(scenario.max_drawdown)}
                      </td>
                      <td className="p-2 tabular-nums">
                        {millions(scenario.peak_capital)}
                      </td>
                      <td className="p-2 tabular-nums">{scenario.add_count}</td>
                      <td className="p-2 tabular-nums">
                        {scenario.reduce_count}
                      </td>
                      <td className="p-2 tabular-nums">
                        {scenario.trades.length}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="text-xs text-muted-foreground">
              無加減碼情境即原版規則（每筆固定初始本金），淨損益與上方回測結果相同。逐日最大回撤含持倉中的每日評價，因此大於只看平倉損益的最大回撤。
            </p>
          </section>
        </section>
      ) : (
        <Tiles
          items={[
            ['淨損益', audSigned(plain.net_pnl)],
            ['逐日最大回撤（含持倉評價）', audMoney(plain.max_drawdown)],
            [
              '每筆平均',
              trades.length ? audSigned(plain.net_pnl / trades.length) : '—',
            ],
            ['勝率', winRate == null ? '—' : `${winRate.toFixed(1)}%`],
          ]}
        />
      )}
      <div className="min-w-0 space-y-3">
        <h3 className="text-sm font-semibold">價差與交易訊號</h3>
        <Legend capital={showCapital} />
        <p className="text-xs text-muted-foreground">
          ▲ LONG、▼ SHORT；移到圖上可查看當日價差、Z 與事件。
        </p>
        <EventChart
          data={capital.chart}
          events={events}
          label="價差與進出場訊號圖"
          value="spread"
          unit=" bp"
          format={(point) => [
            `1W−1M 價差：${fmt(point.spread)} bp`,
            `Z：${fmt(point.z)}`,
          ]}
        />
        <h3 className="text-sm font-semibold">
          {showCapital
            ? '本金累積損益（A$，含持倉評價）'
            : '累積損益（A$，含持倉評價）'}
        </h3>
        {showCapital && (
          <p
            className="flex flex-wrap gap-x-4 text-xs"
            aria-label="加減碼比較圖例"
          >
            <span className="text-cyan-700">實線：有加減碼</span>
            <span className="text-amber-700">虛線：無加減碼</span>
          </p>
        )}
        <EventChart
          data={capital.chart}
          events={events}
          label={showCapital ? '本金累積損益曲線' : '累積損益曲線'}
          value={showCapital ? 'with_adjust' : 'without_adjust'}
          comparison={showCapital ? 'without_adjust' : undefined}
          unit=""
          format={pnlLine}
        />
      </div>
      {showCapital ? (
        <>
          <h3 className="text-sm font-semibold">
            本金逐筆交易（{withAdjust.trades.length} 筆）
          </h3>
          <div className="max-h-96 overflow-auto">
            <table
              className="w-full whitespace-nowrap text-left text-xs"
              aria-label="本金逐筆交易"
            >
              <thead className="sticky top-0 bg-slate-50">
                <tr>
                  {[
                    '進場／出場',
                    '方向',
                    '最高投入／平倉本金',
                    '淨損益',
                    '固定本金損益',
                    '差額',
                    '本金報酬',
                    '原因',
                    '分批明細',
                  ].map((text) => (
                    <th key={text} className="p-3">
                      {text}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {withAdjust.trades.map((trade) => (
                  <tr key={trade.entry_date} className="border-b align-top">
                    <td className="p-3">
                      {trade.entry_date}
                      <span className="block text-muted-foreground">
                        {trade.exit_date}（{trade.hold_days} 列）
                      </span>
                    </td>
                    <td className="p-3">{trade.direction}</td>
                    <td className="p-3 tabular-nums">
                      {millions(trade.peak_capital)}
                      <span className="block text-muted-foreground">
                        {millions(trade.closing_capital)}
                      </span>
                    </td>
                    <td className="p-3 tabular-nums">
                      {audSigned(trade.net_pnl)}
                    </td>
                    <td className="p-3 tabular-nums">
                      {audSigned(trade.desk_pnl)}
                    </td>
                    <td className="p-3 tabular-nums">
                      {audSigned(trade.net_pnl - trade.desk_pnl)}
                    </td>
                    <td className="p-3 tabular-nums">
                      {trade.return_pct.toFixed(4)}%
                    </td>
                    <td className="p-3">{trade.exit_reason}</td>
                    <td className="p-3">
                      {trade.tranches.map((tranche) => (
                        <p key={`${tranche.kind}:${tranche.date}`}>
                          {tranche.kind === 'initial'
                            ? '初始'
                            : tranche.kind === 'add'
                              ? '加碼'
                              : '減碼'}{' '}
                          {tranche.date} · {millions(Math.abs(tranche.capital))}{' '}
                          · {fmt(tranche.spread, 1)} bp · Z {fmt(tranche.z)}
                        </p>
                      ))}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="text-xs text-muted-foreground">
            本金報酬 ＝ 淨損益 ÷ 最高投入本金（名目本金，非保證金）。
          </p>
        </>
      ) : (
        <>
          <h3 className="text-sm font-semibold">
            逐筆交易（{trades.length} 筆）
          </h3>
          <div className="max-h-96 overflow-auto">
            <table className="w-full min-w-[760px] text-right text-xs">
              <thead className="sticky top-0 bg-slate-50 text-slate-500">
                <tr>
                  <th className="py-1 text-left font-medium">進場</th>
                  <th className="text-left font-medium">出場</th>
                  <th className="font-medium">方向</th>
                  <th className="font-medium">進場 Z</th>
                  <th className="font-medium">出場 Z</th>
                  <th className="font-medium">價差 bp</th>
                  <th className="font-medium">持有</th>
                  <th className="font-medium">淨 bp</th>
                  <th className="font-medium">損益</th>
                  <th className="font-medium">原因</th>
                </tr>
              </thead>
              <tbody>
                {trades.map((trade) => (
                  <tr key={trade.entry_date} className="border-t">
                    <td className="py-1.5 text-left">{trade.entry_date}</td>
                    <td className="text-left">{trade.exit_date}</td>
                    <td>{trade.direction}</td>
                    <td>{fmt(trade.entry_z)}</td>
                    <td>{fmt(trade.exit_z)}</td>
                    <td>
                      {fmt(trade.entry_spread, 1)} → {fmt(trade.exit_spread, 1)}
                    </td>
                    <td>{trade.hold_days} 列</td>
                    <td>{fmt(trade.net_bps)}</td>
                    <td>{audSigned(trade.pnl_aud)}</td>
                    <td>{trade.exit_reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}
