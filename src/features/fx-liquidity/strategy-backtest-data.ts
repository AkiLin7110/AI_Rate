export type StrategySelection = {
  strategy: string;
  horizon: number;
  spread_multiplier: number;
  stub_shift_bp: number;
};

export const DEFAULT_SELECTION: StrategySelection = {
  strategy: 'rv_EUR_AUD_month_turn',
  horizon: 5,
  spread_multiplier: 1,
  stub_shift_bp: 0,
};

export type StrategyDescriptor = {
  id: string;
  label: string;
  role: string;
  event: string;
  event_label: string;
  direction_source: string;
  legs: {
    pair: string;
    direction: number | null;
    near_receive: string | null;
    near_pay: string | null;
    far_receive: string | null;
    far_pay: string | null;
  }[];
};

export type StrategySummary = StrategySelection & {
  role: string;
  total_net_pnl_usd: number | null;
  closed_net_pnl_usd: number;
  closed_gross_pnl_usd: number;
  closed_spread_drag_usd: number;
  max_drawdown_pct: number | null;
  daily_nav_sharpe_252: number | null;
  closed_trades: number;
  open_trades: number;
  signals: number;
  rejected_entries: number;
  blocked_after_entry: number;
  complete_nav: boolean;
  closed_win_rate: number | null;
  mean_closed_net_pnl_usd: number | null;
  median_closed_net_pnl_usd: number | null;
};

export type StrategyDay = {
  day: string;
  net_nav_usd: number | null;
  gross_nav_usd: number | null;
  cumulative_net_pnl_usd: number | null;
  cumulative_gross_pnl_usd: number | null;
  daily_pnl_usd: number | null;
  gross_daily_pnl_usd: number | null;
  drawdown_pct: number | null;
  drawdown_usd: number | null;
  active_trades: number;
  reference_notional_usd: number | null;
  funded_debt_usd: number | null;
};

export type StrategyMonth = {
  month: string;
  first: string;
  last: string;
  net_pnl_usd: number | null;
  gross_pnl_usd: number | null;
  starting_net_nav_usd: number | null;
  ending_net_nav_usd: number | null;
  complete: boolean;
  observations: number;
  entries: number;
  closed: number;
};

export type StrategyTrade = {
  trade_id: string;
  entry: string;
  planned_exit: string;
  realized_exit: string;
  status: string;
  gross_pnl_usd: number | null;
  net_pnl_usd: number | null;
  last_mark_usd: number | null;
  spread_drag_usd: number | null;
  reference_notional_usd: number;
  rolls: number;
  contracts: {
    pair: string;
    day: string;
    near: string;
    far: string;
    direction: string;
    is_roll: boolean;
    near_base: number;
    near_quote: number;
    far_base: number;
    far_quote: number;
  }[];
};

type BaseSnapshot = {
  selection: StrategySelection;
  options: {
    horizons: number[];
    spread_multipliers: number[];
    stub_shifts_bp: number[];
  };
  strategies: StrategyDescriptor[];
  comparison: StrategySummary[];
};

export type ReadyStrategySnapshot = BaseSnapshot & {
  status: 'ready';
  created_at_taipei: string;
  version: string;
  assumptions: {
    notional_usd_per_leg: number;
    initial_research_capital_usd: number;
    sharpe_benchmark_daily: number;
  };
  period: {
    training_start: string;
    training_end: string;
    requested_start: string;
    requested_end: string;
    first: string | null;
    last: string | null;
  };
  detail: {
    summary: StrategySummary;
    daily: StrategyDay[];
    monthly: StrategyMonth[];
    trades: StrategyTrade[];
    max_drawdown_usd: number | null;
    reconciliation: {
      complete: boolean;
      sum_daily_pnl_usd: number | null;
      sum_monthly_pnl_usd: number | null;
      total_net_pnl_usd: number | null;
    };
  };
  scope: {
    artifact_hashes_checked: boolean;
    exploratory_model: boolean;
    actual_execution_verified: boolean;
    actual_csa_verified: boolean;
    causal_established: boolean;
    recomputed_or_sent_orders: boolean;
  };
};

export type StrategySnapshot =
  | ReadyStrategySnapshot
  | (BaseSnapshot & { status: 'unavailable'; reason: string; detail: null });

export const selectionKey = (s: StrategySelection) =>
  `${s.strategy}:${s.horizon}:${s.spread_multiplier}:${s.stub_shift_bp}`;

export function money(value: number | null | undefined, digits = 2) {
  return value == null || !Number.isFinite(value)
    ? '—'
    : new Intl.NumberFormat('en-US', {
        minimumFractionDigits: digits,
        maximumFractionDigits: digits,
        signDisplay: 'exceptZero',
      }).format(value);
}

export const percent = (value: number | null | undefined, digits = 5) =>
  value == null || !Number.isFinite(value) ? '—' : `${money(value, digits)}%`;

export const tradeStatus = (status: string) =>
  ({
    closed_model_closeout: '已平倉',
    open_at_cutoff: '期末未平倉',
    rejected_at_entry: '未進場',
    blocked_after_entry: '入場後資料缺口',
  })[status] ?? status;

export const pnlTone = (value: number | null | undefined) =>
  value == null || value === 0 ? '' : value > 0 ? 'fx-profit' : 'fx-loss';

export function csvText(headers: string[], rows: unknown[][]) {
  const cell = (value: unknown) =>
    `"${(value == null ? '' : typeof value !== 'string' && typeof value !== 'number' && typeof value !== 'boolean' ? JSON.stringify(value) : String(value)).replaceAll('"', '""')}"`;
  return (
    '\uFEFF' +
    [headers, ...rows].map((row) => row.map(cell).join(',')).join('\r\n')
  );
}

export function downloadCsv(
  filename: string,
  headers: string[],
  rows: unknown[][],
) {
  const url = URL.createObjectURL(
    new Blob([csvText(headers, rows)], { type: 'text/csv;charset=utf-8;' }),
  );
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 0);
}
