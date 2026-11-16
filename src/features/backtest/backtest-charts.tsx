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
import type { BacktestResult, CapitalResult } from './backtest-types';
import {
  directionLabel,
  isReturn,
  isPoints,
  moveUnitLabel,
  levelLabel,
  levelValue,
} from './normal-level-panel';
import { money, moneyDifference } from './capital-results';
import {
  chartWithEvents,
  tradeEventLabels,
  tradeEvents,
  type TradeEvent,
} from './trade-events';

const colors = {
  signal: '#64748b',
  entry: '#0891b2',
  add: '#7c3aed',
  exit: '#d97706',
  stop: '#dc2626',
};
const eventColor = (event: Pick<TradeEvent, 'kind' | 'direction'>) =>
  event.kind === 'entry' && event.direction < 0
    ? '#4f46e5'
    : colors[event.kind];

export function TradeMarker({
  cx = 0,
  cy = 0,
  event,
  offset,
  description,
  onPointerEnter,
  onPointerLeave,
  legend = false,
}: {
  cx?: number;
  cy?: number;
  event: TradeEvent;
  offset: number;
  description: string;
  onPointerEnter?: () => void;
  onPointerLeave?: () => void;
  legend?: boolean;
}) {
  const x = cx + offset;
  const color = eventColor(event);
  const side = event.direction < 0 ? -1 : 1;
  return (
    <g
      aria-label={description}
      data-trade-event={legend ? undefined : event.kind}
      data-trade-side={legend ? undefined : side > 0 ? 'long' : 'short'}
      onPointerEnter={onPointerEnter}
      onPointerLeave={onPointerLeave}
    >
      <title>{description}</title>
      {event.kind === 'entry' ? (
        <path
          d={`M ${x} ${cy - 6 * side} L ${x - 5} ${cy + 4 * side} L ${x + 5} ${cy + 4 * side} Z`}
          fill={color}
          stroke="white"
        />
      ) : event.kind === 'add' ? (
        <>
          <path
            d={`M ${x} ${cy - 6} L ${x - 5} ${cy} L ${x} ${cy + 6} L ${x + 5} ${cy} Z`}
            fill={color}
            stroke="white"
          />
          <path
            d={`M ${x - 3} ${cy + 1.5 * side} L ${x} ${cy - 1.5 * side} L ${x + 3} ${cy + 1.5 * side}`}
            fill="none"
            stroke="white"
            strokeWidth={1.4}
            strokeLinecap="round"
          />
        </>
      ) : event.kind === 'stop' ? (
        <path
          d={`M ${x - 5} ${cy - 5} L ${x + 5} ${cy + 5} M ${x + 5} ${cy - 5} L ${x - 5} ${cy + 5}`}
          stroke={color}
          strokeWidth={3}
        />
      ) : (
        <circle
          cx={x}
          cy={cy}
          r={5}
          fill={event.kind === 'signal' ? 'white' : color}
          stroke={color}
          strokeWidth={2}
        />
      )}
    </g>
  );
}

function EventChart({
  points,
  events,
  label,
  unit,
  format,
  describe,
  fitData = false,
  comparison,
}: {
  points: { date: string; value: number }[];
  events: TradeEvent[];
  label: string;
  unit: string;
  format: (value: number) => string;
  describe: (event: TradeEvent) => string;
  fitData?: boolean;
  comparison?: { date: string; value: number }[];
}) {
  const data = useMemo(
    () => chartWithEvents(points, events, comparison),
    [points, events, comparison],
  );
  const [hovered, setHovered] = useState<(typeof data)[number] | null>(null);
  const details = (point: (typeof data)[number]) => (
    <div className="max-w-80 space-y-1 rounded-lg border bg-white p-3 text-xs shadow-sm">
      <p className="font-semibold">{point.date}</p>
      <p>
        {comparison ? '有加碼設定：' : ''}
        {format(point.value)}
      </p>
      {comparison && (
        <>
          <p>
            無加碼：
            {point.withoutAdditions === null
              ? '資料不足'
              : format(point.withoutAdditions)}
          </p>
          {point.withoutAdditions !== null && (
            <p>
              損益差額（有−無）：
              {moneyDifference(point.value - point.withoutAdditions)}
            </p>
          )}
        </>
      )}
      {point.events.map((event) => (
        <p key={event.id} style={{ color: eventColor(event) }}>
          {describe(event)}
        </p>
      ))}
    </div>
  );
  return (
    <div className="relative h-64 min-w-0" aria-label={label}>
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
            domain={fitData ? ['auto', 'auto'] : [0, 'auto']}
            tick={{ fontSize: 11 }}
            unit={unit}
            width={72}
            tickFormatter={(value: number) =>
              value.toLocaleString('zh-TW', { maximumFractionDigits: 2 })
            }
          />
          <Tooltip
            active={hovered ? false : undefined}
            content={({ active, payload }) => {
              const point = payload?.[0]?.payload as
                | (typeof data)[number]
                | undefined;
              if (!active || !point) return null;
              return details(point);
            }}
          />
          <Line
            type="linear"
            dataKey="value"
            stroke="#0891b2"
            dot={false}
            isAnimationActive={false}
          />
          {comparison && (
            <Line
              type="linear"
              dataKey="withoutAdditions"
              name="無加碼"
              className="without-additions-line"
              stroke="#d97706"
              strokeDasharray="6 4"
              dot={false}
              connectNulls={false}
              isAnimationActive={false}
            />
          )}
          {data.flatMap((point) =>
            point.events.map((event, index) => (
              <ReferenceDot
                key={event.id}
                x={point.date}
                y={point.value}
                r={5}
                ifOverflow="visible"
                shape={
                  <TradeMarker
                    event={event}
                    offset={(index - (point.events.length - 1) / 2) * 10}
                    description={`${point.date} · ${describe(event)}`}
                    onPointerEnter={() => setHovered(point)}
                    onPointerLeave={() => setHovered(null)}
                  />
                }
              />
            )),
          )}
        </LineChart>
      </ResponsiveContainer>
      {hovered && (
        <div
          className="pointer-events-none absolute right-2 top-2 z-10"
          role="tooltip"
        >
          {details(hovered)}
        </div>
      )}
    </div>
  );
}

export function BacktestCharts({
  result,
  capital,
}: {
  result: BacktestResult;
  capital?: CapitalResult;
}) {
  const events = tradeEvents(result, capital);
  const instrument = result.instrument;
  const factor = levelValue(instrument, 1);
  const marketHistory = capital ? (capital.equity ?? []) : result.equity;
  const market = marketHistory
    .filter((point) => point.value !== undefined)
    .map((point) => ({
      date: point.date,
      value: levelValue(instrument, point.value!),
    }));
  const pnl = capital
    ? (capital.equity ?? []).map((point) => ({
        date: point.date,
        value: point.net_pnl,
      }))
    : result.equity.map((point) => ({
        date: point.date,
        value: isReturn(instrument) ? point.net_bp / 100 : point.net_bp,
      }));
  const comparison =
    capital?.without_additions?.status === 'ok'
      ? (capital.without_additions.equity ?? []).map((point) => ({
          date: point.date,
          value: point.net_pnl,
        }))
      : undefined;
  const describe = (event: TradeEvent) =>
    `${tradeEventLabels[event.kind]} · ${directionLabel(event.direction, instrument)}${event.capital !== undefined ? ` · 投入 ${money(event.capital)}` : ''}${event.exitReason ? ` · ${event.exitReason}` : ''}`;
  const marketUnit =
    instrument.display_unit === 'bp' || instrument.unit === 'bp'
      ? ' bp'
      : (instrument.unit ?? 'pct') === 'pct'
        ? '%'
        : instrument.unit === 'fx'
          ? ''
          : ' 點';
  return (
    <div
      className="space-y-3 min-w-0"
      aria-label={capital ? '本金交易圖表' : '固定單位交易圖表'}
    >
      <h3 className="text-sm font-semibold">行情與交易訊號</h3>
      <div
        className="flex flex-wrap gap-x-4 gap-y-1 text-xs"
        aria-label="交易標記圖例"
      >
        {(
          [
            ['signal', 1, '訊號'],
            ['entry', 1, '做多進場'],
            ['entry', -1, '做空進場'],
            ['add', 1, '做多加碼'],
            ['add', -1, '做空加碼'],
            ['exit', 1, '出場'],
            ['stop', 1, '停損出場'],
          ] as const
        ).map(([kind, direction, description]) => (
          <span
            key={description}
            className="inline-flex items-center gap-1"
            style={{ color: eventColor({ kind, direction }) }}
          >
            <svg
              width="18"
              height="18"
              viewBox="-9 -9 18 18"
              aria-hidden="true"
            >
              <TradeMarker
                event={{ id: description, date: '', kind, direction }}
                offset={0}
                description={description}
                legend
              />
            </svg>
            {description}
          </span>
        ))}
      </div>
      <p className="text-xs text-muted-foreground">
        訊號日與成交日分開標示；進場與加碼於下一筆行情執行。移到圖上可查看日期、方向及事件；未平倉僅期末評價，不畫出場標記。
      </p>
      <p className="text-xs text-muted-foreground">
        ▲ 做多、▼ 做空；加碼菱形內的箭頭表示相同方向。
        {isPoints(instrument)
          ? '多空指遠期點數方向。'
          : isReturn(instrument)
            ? '多空指報價方向。'
            : instrument.legs?.length
              ? '多空指第一腿方向：做多為多 A／空 B，做空為空 A／多 B。'
              : '多空指存續期間曝險。'}
      </p>
      {market.length ? (
        <EventChart
          points={market}
          events={events}
          label="行情與進出場訊號圖"
          fitData
          unit={marketUnit}
          format={(value) => levelLabel(instrument, value / factor)}
          describe={describe}
        />
      ) : (
        <p className="text-xs text-amber-800">
          服務未提供完整行情水準，請重新啟動工作台後重新掃描；損益圖仍可查看交易標記。
        </p>
      )}
      <h3 className="text-sm font-semibold">
        {capital
          ? '本金累積損益（本金幣別，含未平倉評價）'
          : '累積損益（含未平倉評價）'}
      </h3>
      {comparison && (
        <p className="flex flex-wrap gap-x-4 text-xs" aria-label="加碼比較圖例">
          <span className="text-cyan-700">實線：有加碼設定</span>
          <span className="text-amber-700">虛線：無加碼</span>
          <span>交易標記對應有加碼設定；提示同時列出兩者與差額。</span>
        </p>
      )}
      <EventChart
        points={pnl}
        comparison={comparison}
        events={events}
        label={capital ? '本金累積損益曲線' : '累積損益曲線'}
        unit={
          capital
            ? ''
            : isReturn(instrument)
              ? '%'
              : ` ${moveUnitLabel(instrument)}`
        }
        format={(value) =>
          capital
            ? `${money(value)}（本金幣別）`
            : `${value.toFixed(2)} ${isReturn(instrument) ? '%' : moveUnitLabel(instrument)}`
        }
        describe={describe}
      />
    </div>
  );
}
