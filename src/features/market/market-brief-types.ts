export type BriefRegion = 'Global' | 'UK' | 'EUR' | 'Asia';

export type BriefReaction = {
  name: string;
  ticker: string;
  field: string;
  source: 'Bloomberg';
  status:
    | 'available'
    | 'missing_day'
    | 'missing_baseline'
    | 'gap'
    | 'invalid_data'
    | 'publication_date_mismatch'
    | 'non_trading_day';
  date: string;
  previous_date: string | null;
  latest_date: string | null;
  value: number | null;
  previous_value: number | null;
  change: number | null;
  unit: 'bp' | '%';
  received_at: string | null;
  source_run_id: string | null;
};

export type BriefDriver = {
  id: string;
  label: string;
  evidence: string[];
  condition: string;
  rates: string;
  bonds: string;
  fx: string;
};

export type BriefAnalysis = {
  method: 'keyword_scenarios';
  basis: string;
  drivers: BriefDriver[];
  note: string;
};

export type BriefItem = {
  regions?: BriefRegion[];
  source_id?: string;
  source_kind?: 'official' | 'media';
  delivery?: 'direct_rss' | 'google_news';
  analysis?: BriefAnalysis;
  publication_date_warning?: string | null;
  id: string;
  title: string;
  summary: string;
  url: string;
  region: BriefRegion;
  source_name: string;
  published_at: string;
  published_date: string;
  market_date: string;
  market_timezone: string;
  first_seen_at: string;
  reactions: BriefReaction[];
};

export type BriefSource = {
  kind?: 'official' | 'media';
  delivery?: 'direct_rss' | 'google_news';
  id: string;
  label: string;
  region: BriefRegion;
  url: string;
  feed_url: string;
  status: 'ok' | 'error' | 'never';
  last_success: string | null;
  attempted_at: string | null;
  error: string | null;
  newest_at: string | null;
  item_count: number;
  stale: boolean;
};

export type BriefRefresh = { running: boolean; message: string };

export type BriefReport = {
  id: string;
  title: string;
  published_at: string;
  source_name: string;
  url: string | null;
  regions: string[];
};

export type MarketBrief = {
  as_of: string;
  start_date: string;
  days: number;
  generated_at: string;
  warnings: string[];
  refresh: BriefRefresh;
  sources: BriefSource[];
  items: BriefItem[];
  reports: BriefReport[];
};

export type BriefDigest = {
  id?: string;
  status: 'running' | 'waiting' | 'ready' | 'error';
  message: string;
  generated_at?: string | null;
  markets?: Array<{
    region: BriefRegion;
    count: number;
    reviewed_count: number;
    source_count: number;
    latest_at: string | null;
    points: Array<{ text: string; source_ids: string[] }>;
  }>;
  references?: Array<{
    id: string;
    title: string;
    url: string;
    source_name: string;
    published_at: string;
    basis: 'title_only' | 'title_and_rss_summary';
    publication_date_warning?: string | null;
    stale: boolean;
    source_failed: boolean;
  }>;
};
