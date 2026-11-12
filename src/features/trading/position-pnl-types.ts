export const pnlComponents = [
  ['realized', '本日已實現價差'],
  ['unrealized_change', '本日未實現評價變動'],
  ['carry', '票息／Carry 淨收入'],
  ['fees', '交易成本（填正數）'],
  ['other', '其他損益'],
] as const;
export type PnlComponent = (typeof pnlComponents)[number][0];
export type PnlTotals = {
  count: number;
  position_count: number;
  net_pnl: number | null;
  components: Record<PnlComponent, number | null>;
};
export type PnlEntry = Record<PnlComponent, number> & {
  position_id: string;
  external_position_id?: string;
  pnl_date: string;
  currency: string;
  notes: string;
  net_pnl: number;
  source: 'manual' | 'csv';
};
export type PnlGroup = PnlTotals & { label: string };
export type PnlPeriod = 'day' | 'week' | 'month' | 'year';
export type PnlView = 'daily' | 'weekly' | 'monthly' | 'yearly' | 'composition';
export type PnlDimension = 'ticker' | 'country' | 'asset_class' | 'book';
export type PositionPnlData = {
  as_of: string;
  week_start: string;
  month_start: string;
  year_start: string;
  history_start: string;
  currency: string;
  currencies: string[];
  missing_active_count: number;
  day: PnlTotals;
  week: PnlTotals;
  month: PnlTotals;
  year: PnlTotals;
  daily: (PnlTotals & { date: string })[];
  weekly: (PnlTotals & {
    start_date: string;
    end_date: string;
    recorded_days: number;
  })[];
  monthly: (PnlTotals & { date: string })[];
  yearly: (PnlTotals & { date: string })[];
  composition: Record<PnlPeriod, Record<PnlDimension, PnlGroup[]>>;
  entries: PnlEntry[];
};
export type PnlImportPreview = {
  preview_token: string;
  valid_count: number;
  committed: boolean;
  errors: string[];
  items: PnlEntry[];
};

export const pnlMoney = (value: number | null | undefined) =>
  value == null
    ? '尚未登錄'
    : new Intl.NumberFormat('zh-TW', {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
        signDisplay: 'exceptZero',
      }).format(value);
export const taipeiDate = () =>
  new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Asia/Taipei',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).format(new Date());
