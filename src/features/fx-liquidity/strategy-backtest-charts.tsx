import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { money, type StrategyDay } from './strategy-backtest-data';

const axis = { fill: 'var(--muted-foreground)', fontSize: 11 };
const tooltip = {
  background: 'var(--popover)',
  color: 'var(--popover-foreground)',
  border: '1px solid var(--border)',
  borderRadius: 8,
  fontSize: 12,
};
const compact = (value: number) =>
  new Intl.NumberFormat('en-US', {
    notation: 'compact',
    maximumFractionDigits: 1,
  }).format(value);

export function CumulativeProfitChart({ rows }: { rows: StrategyDay[] }) {
  return (
    <figure
      aria-label="累計損益圖，美元"
      className="fx-backtest-chart"
      data-points={rows.length}
    >
      <ResponsiveContainer
        width="100%"
        height="100%"
        minWidth={0}
        initialDimension={{ width: 800, height: 280 }}
      >
        <LineChart
          data={rows}
          accessibilityLayer
          margin={{ top: 12, right: 16, left: 0, bottom: 2 }}
        >
          <CartesianGrid
            vertical={false}
            stroke="var(--border)"
            strokeDasharray="3 3"
          />
          <XAxis
            dataKey="day"
            tick={axis}
            minTickGap={38}
            tickFormatter={(v: string) => v.slice(2)}
            axisLine={false}
            tickLine={false}
          />
          <YAxis
            tick={axis}
            width={74}
            tickFormatter={compact}
            axisLine={false}
            tickLine={false}
          />
          <Tooltip
            contentStyle={tooltip}
            itemStyle={{ color: 'var(--popover-foreground)' }}
            labelStyle={{ color: 'var(--popover-foreground)' }}
            formatter={(value) => `${money(Number(value))} USD`}
          />
          <Legend iconType="plainline" wrapperStyle={{ fontSize: 12 }} />
          <ReferenceLine
            y={0}
            stroke="var(--muted-foreground)"
            strokeOpacity={0.5}
          />
          <Line
            type="linear"
            dataKey="cumulative_gross_pnl_usd"
            name="毛損益"
            stroke="#899bad"
            strokeWidth={1.5}
            strokeDasharray="5 4"
            dot={false}
            connectNulls={false}
            isAnimationActive={false}
          />
          <Line
            type="linear"
            dataKey="cumulative_net_pnl_usd"
            name="淨損益"
            stroke="#2a78d6"
            strokeWidth={2.3}
            dot={false}
            connectNulls={false}
            isAnimationActive={false}
          />
        </LineChart>
      </ResponsiveContainer>
    </figure>
  );
}

export function ProfitBarChart({
  rows,
  label,
}: {
  rows: { label: string; value: number | null }[];
  label: string;
}) {
  return (
    <figure
      aria-label={label}
      className="fx-backtest-chart fx-backtest-chart-bars"
      data-points={rows.length}
    >
      <ResponsiveContainer
        width="100%"
        height="100%"
        minWidth={0}
        initialDimension={{ width: 600, height: 240 }}
      >
        <BarChart
          data={rows.map((row) => ({
            ...row,
            fill:
              row.value == null
                ? '#899bad'
                : row.value >= 0
                  ? '#18977b'
                  : '#cf6541',
          }))}
          accessibilityLayer
          margin={{ top: 10, right: 12, left: 0, bottom: 4 }}
        >
          <CartesianGrid
            vertical={false}
            stroke="var(--border)"
            strokeDasharray="3 3"
          />
          <XAxis
            dataKey="label"
            tick={axis}
            minTickGap={22}
            tickFormatter={(v: string) => v.slice(2)}
            axisLine={false}
            tickLine={false}
          />
          <YAxis
            tick={axis}
            width={70}
            tickFormatter={compact}
            axisLine={false}
            tickLine={false}
          />
          <Tooltip
            contentStyle={tooltip}
            itemStyle={{ color: 'var(--popover-foreground)' }}
            labelStyle={{ color: 'var(--popover-foreground)' }}
            formatter={(value) => `${money(Number(value))} USD`}
            cursor={{ fill: 'var(--muted)', opacity: 0.5 }}
          />
          <ReferenceLine
            y={0}
            stroke="var(--muted-foreground)"
            strokeOpacity={0.6}
          />
          <Bar
            dataKey="value"
            name="淨損益"
            maxBarSize={28}
            isAnimationActive={false}
            radius={[2, 2, 0, 0]}
          />
        </BarChart>
      </ResponsiveContainer>
    </figure>
  );
}
