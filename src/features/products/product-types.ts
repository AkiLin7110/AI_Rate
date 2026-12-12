export const productPeriods = [
  ['daily', 'Daily'],
  ['weekly', 'Weekly'],
  ['monthly', 'Monthly'],
  ['3m', '3M'],
] as const;

export type ProductPeriod = (typeof productPeriods)[number][0];
export type TrendPoint = { date: string; value: number };
export type ProductRow = {
  series_id: string;
  country: string;
  markets: string[];
  asset_class:
    | 'cash'
    | 'irs'
    | 'swap_spread'
    | 'equity'
    | 'fx'
    | 'credit'
    | 'fx_swap';
  fx_pair?: string;
  forward_scale?: number;
  credit_group?: 'oas' | 'cds' | 'total_return';
  name: string;
  ticker: string;
  field: string;
  tenor: string;
  unit: string;
  quote?: string;
  latest:
    | (TrendPoint & {
        received_at: string;
        source_run_id: string;
        components?: Array<
          TrendPoint & {
            name: string;
            ticker: string;
            field: string;
            received_at: string;
            source_run_id: string;
          }
        >;
      })
    | null;
  status: 'missing' | 'stale' | 'available';
  age_days: number | null;
  changes: Record<
    ProductPeriod,
    {
      value: number | null;
      baseline_date: string | null;
      target_date: string | null;
      unit: 'bp' | '%' | 'points';
    }
  >;
  trends: Record<ProductPeriod, TrendPoint[]>;
};

export type ProductJob = {
  id: string;
  status: string;
  progress: number;
  message: string;
  result?: {
    batches?: Array<{ status: string; message?: string; tickers: string[] }>;
  };
};

type FxRateNode = {
  implied: number | null;
  ois: number | null;
  usd_implied: number | null;
  usd_ois: number | null;
};

export type FxRateFrame = {
  date: string;
  pairs: Record<string, Record<string, FxRateNode>>;
};

export type ProductData = {
  generated_at: string;
  countries: string[];
  methodology: string;
  items: ProductRow[];
  fx_rate_curves?: FxRateFrame[];
  job: ProductJob | null;
};
