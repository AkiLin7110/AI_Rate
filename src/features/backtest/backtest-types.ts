export type BacktestInstrument = {
  series_id: string;
  country: string;
  name: string;
  ticker: string;
  tenor: string;
  points: number;
  first_date: string | null;
  last_date: string | null;
  kind?: 'yield' | 'cross_country' | 'curve';
  display_unit?: 'pct' | 'bp';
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
  z_score: number | null;
  percentile: number | null;
  contributions: {
    name: string;
    weight: number;
    current_pct: number;
    mean_pct: number;
    contribution_bp: number;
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
  };
  results: BacktestResult[];
};
