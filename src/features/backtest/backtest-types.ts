import type { ProductRow } from '../products/product-types';

export type BacktestInstrument = {
  series_id: string;
  country: string;
  name: string;
  ticker: string;
  tenor: string;
  points: number;
  first_date: string | null;
  last_date: string | null;
  kind?:
    | 'yield'
    | 'cross_country'
    | 'curve'
    | 'swap_spread'
    | 'equity'
    | 'fx'
    | 'fx_swap'
    | 'credit';
  unit?: string;
  fx_pair?: string;
  display_unit?: string;
  credit_group?: string;
  quote?: string;
  field?: string;
  countries?: string[];
  formula?: string;
  legs?: {
    country: string;
    series_id: string;
    name: string;
    ticker: string;
    tenor: string;
  }[];
};
export type NormalProfile = {
  status: 'ok' | 'insufficient_data';
  required_count: number;
  sample_count: number;
  as_of: string | null;
  age_days: number | null;
  first_date: string | null;
  last_date: string | null;
  current_value: number | null;
  mean: number | null;
  lower: number | null;
  upper: number | null;
  deviation_bp: number | null;
  deviation_value?: number | null;
  deviation_unit?: string;
  z_score: number | null;
  percentile: number | null;
  contributions: {
    name: string;
    weight: number;
    current_pct: number;
    mean_pct: number;
    contribution_bp: number;
    unit?: string;
    current_value?: number;
    mean_value?: number;
  }[];
  history: { date: string; value: number }[];
};
export type BacktestTrade = {
  signal_date: string;
  entry_date: string;
  mark_date: string;
  direction: number;
  entry_yield: number;
  mark_yield: number;
  status: 'closed' | 'open';
  gross_bp: number;
  cost_bp: number;
  net_bp: number;
};
export type BacktestResult = {
  instrument: BacktestInstrument;
  status: 'ok' | 'insufficient_data';
  observation_count: number;
  warmup_count: number;
  first_date: string | null;
  last_date: string | null;
  sources: string[];
  net_bp: number;
  realized_bp: number;
  max_drawdown_bp: number;
  closed_count: number;
  open_count: number;
  win_rate: number | null;
  average_trade_bp: number | null;
  signal: {
    date: string;
    direction: number;
    signal_bp: number;
    yield_pct: number;
    age_days: number;
  } | null;
  trades: BacktestTrade[];
  equity: { date: string; net_bp: number; value?: number }[];
  normal?: NormalProfile;
  pnl_basis?: 'dv01_bp' | 'return_bp' | 'forward_points';
  market_reaction?: ProductRow;
  reasons?: DeviationReasons;
  capital?: CapitalResult;
  bp_defaults?: BpDefaults;
  story?: StoryScan;
};

export type StoryScan = {
  status: 'leads' | 'no_match' | 'unavailable';
  as_of: string;
  verification?: 'original_not_checked';
  leads: {
    report_id: string;
    report_title: string;
    source_name: string;
    source_url: string;
    published_date: string;
    market: string;
    factors: string[];
  }[];
};

export type BpDefaults = {
  status:
    | 'ok'
    | 'insufficient_data'
    | 'zero_volatility'
    | 'stale_data'
    | 'out_of_range';
  as_of: string;
  required_count: number;
  sample_count: number;
  first_date: string | null;
  last_date: string | null;
  unit: 'market_bp' | 'return_bp' | 'points';
  std_bp: number | null;
  suggested_bp: number | null;
};
export type BacktestResponse = {
  parameters: {
    start_date: string;
    end_date: string;
    strategy: string;
    lookback: number;
    holding_period: number;
    threshold_bp: number;
    cost_bp: number;
    normal_lookback?: number;
    kind?: string;
    threshold_pct?: number;
    return_cost_bp?: number;
    threshold_points?: number;
    point_cost?: number;
  };
  results: BacktestResult[];
};

export type DeviationReasons = {
  status: 'research_hypotheses' | 'insufficient_evidence' | 'unavailable';
  as_of: string | null;
  persistence: 'unresolved';
  report_count?: number;
  evidence: {
    report_id: string;
    report_title: string;
    source_name: string;
    source_url: string;
    published_date: string;
    market: string;
    factors: string[];
    quote: string;
    page: number;
    duration_quotes: string[];
  }[];
};
export type CapitalScenario = {
  status: 'ok' | 'needs_sensitivity';
  message?: string;
  parameters: {
    initial_capital: number;
    stop_loss_bp: number;
    move_unit?: 'market_bp' | 'return_bp' | 'points';
    point_value_per_million?: number;
    max_multiple: number;
    add_profit_bp: number;
    confirmed_on: string;
    valid_until: string;
    persistence: 'continuing' | 'fading';
  };
  net_pnl?: number;
  realized_pnl?: number;
  max_drawdown?: number;
  stop_count?: number;
  add_count?: number;
  equity?: { date: string; net_pnl: number; value?: number }[];
  trades?: {
    signal_date: string;
    entry_date: string;
    mark_date: string;
    direction: number;
    status: 'closed' | 'open';
    exit_reason:
      | 'stop_loss'
      | 'thesis_expired'
      | 'holding_period'
      | 'end_of_data';
    invested_capital: number;
    net_pnl: number;
    return_pct: number;
    move_bp: number;
    cost: number;
    stop_budget: number;
    tranches: {
      date: string;
      signal_date: string;
      value: number;
      capital: number;
    }[];
  }[];
  recommendation?: null | {
    action: 'add';
    signal_date: string;
    capital: number;
    total_after: number;
    status: 'manual_confirmation_required';
  };
};
export type CapitalResult = CapitalScenario & {
  without_additions?: CapitalScenario;
};
