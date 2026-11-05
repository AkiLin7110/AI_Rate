export type BacktestInstrument = {
  series_id: string;
  country: string;
  name: string;
  ticker: string;
  tenor: string;
  points: number;
  first_date: string | null;
  last_date: string | null;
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
  };
  results: BacktestResult[];
};
