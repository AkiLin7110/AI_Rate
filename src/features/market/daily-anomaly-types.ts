import type { BacktestInstrument } from '../backtest/backtest-types';

export type ScanParameters = {
  as_of: string;
  lookback: number;
  multiple: number;
  min_move_bp: number;
  min_move_points?: number;
};
export type DailyAnomaly = {
  instrument: BacktestInstrument;
  status:
    | 'ok'
    | 'insufficient_data'
    | 'stale_data'
    | 'gap_data'
    | 'invalid_data';
  is_anomaly: boolean;
  as_of: string | null;
  previous_date: string | null;
  previous_value: number | null;
  current_value: number | null;
  unit: 'market_bp' | 'return_bp' | 'points';
  move_bp: number | null;
  mean_abs_bp: number | null;
  mean_bp: number | null;
  std_bp: number | null;
  ratio: number | null;
  threshold_bp: number | null;
  sample_count: number;
  required_count: number;
  history: { date: string; move_bp: number }[];
  contributions: {
    name: string;
    move_bp: number;
    weight: number;
    contribution_bp: number;
  }[];
  explanation?: {
    status: 'leads' | 'no_match' | 'unavailable';
    limited: boolean;
    coverage: {
      kind: string;
      label: string;
      dated_reports: number;
      matched_reports: number;
    }[];
    leads: {
      report_id: string;
      title: string;
      kind: string;
      source_name: string;
      source_url: string;
      published_at: string;
      excerpt: string;
      factors: string[];
      retrospective: boolean;
    }[];
  };
};
export type DailyScan = {
  parameters: ScanParameters;
  summary: {
    total: number;
    eligible: number;
    anomalies: number;
    unavailable: number;
  };
  results: DailyAnomaly[];
};
