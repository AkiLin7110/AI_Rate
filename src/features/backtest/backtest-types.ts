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
    | 'credit';
  unit?: string;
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
  equity: { date: string; net_bp: number }[];
  normal?: NormalProfile;
  pnl_basis?: 'dv01_bp' | 'return_bp';
  market_reaction?: ProductRow;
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
  };
  results: BacktestResult[];
};
