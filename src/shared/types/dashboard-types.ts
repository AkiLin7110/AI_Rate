import { navItems } from '../dashboard-helpers';

export type ViewKey = (typeof navItems)[number][0];

export type Risk = {
  totals: {
    dv01: number;
    pnl_twd: number;
    gross_long_dv01: number;
    gross_short_dv01: number;
  };
  groups: Array<{ key: string; dv01: number; pnl_twd: number }>;
  scenarios: Record<string, { label: string; pnl_twd: number }>;
  alerts: Array<{
    severity: string;
    scope: string;
    value: number;
    threshold: number;
  }>;
  position_count: number;
};

export type Overview = {
  as_of: string;
  connection: {
    connected: boolean;
    message: string;
    checked_at: string;
    errors?: string[];
    transport?: 'windows' | 'parallels' | 'ssh';
    host?: string;
    vm?: string;
    ssh_available?: boolean;
    checking?: boolean;
  };
  risk: Risk | null;
  policies: Array<{
    bank: string;
    rate: string;
    priced_bp: number;
    meetings: number;
    tone: string;
    source: string;
  }>;
  curves: Array<Record<string, string | number>>;
  supply: Array<Record<string, unknown>>;
  events: Array<Record<string, unknown>>;
};

export type SovereignTradingTheme = {
  id?: string;
  report_id?: string;
  country?: string;
  theme?: string;
  title?: string;
  driver?: string;
  driver_zh?: string;
  narrative?: string;
  research_recommendation?: string;
  recommended_expression?: string;
  original_section?: string;
  original_page?: string;
  original_paragraph?: string;
  rates_impact?: string;
  risk_catalyst?: string;
  horizon?: string;
  source?: string;
  source_name?: string;
  source_url?: string;
  published_date?: string;
  created_at?: string;
  updated_at?: string;
  asset_class?: string;
  pdf_filename?: string;
  pdf_size?: string | number;
  report_title?: string;
};

export type DataQualityReport = {
  generated_at: string;
  status: 'verified' | 'review_required' | 'blocked';
  summary: {
    config_urls_checked: number;
    unique_urls: number;
    database_rows_checked: number;
    errors: number;
    warnings: number;
    core_series_available: number;
    core_series_expected: number;
    surface_series_checked: number;
    surface_mismatches: number;
    unverified_observations: number;
    verified_observations: number;
    official_missing_observations?: number;
    verified_calculated_observations?: number;
    verified_bloomberg_observations?: number;
    superseded_observations?: number;
    communications_checked: number;
    unverified_communications: number;
    verified_pdf_identities?: number;
    verified_page_descriptions?: number;
    verified_body_excerpts?: number;
    verified_communications: number;
  };
  findings: Array<{
    severity: 'error' | 'warning';
    code: string;
    country: string;
    series_id?: string;
    message: string;
    source_url?: string;
  }>;
  coverage: Array<{
    country: string;
    dimension: string;
    series_id: string;
    label: string;
    status: 'verified' | 'present_unverified' | 'missing';
    reason?: string;
    source_url?: string;
    next_action?: string;
  }>;
  observation_inventory: Array<{
    version_label?: string;
    observation_notes?: string;
    reviewed_at?: string;
    country: string;
    series_id: string;
    period: string;
    release_vintage: string;
    value: number | null;
    unit: string;
    status:
      | 'unverified'
      | 'verified'
      | 'mismatch'
      | 'official_missing'
      | 'superseded';
    verification_kind?:
      | 'calculated'
      | 'published'
      | 'official_missing'
      | 'bloomberg'
      | 'superseded';
    bloomberg_url?: string;
    source_flags?: string;
    reference_url?: string;
    reason: string;
    next_action: string;
    current_source: string;
    source_url: string;
    official_source_url: string;
    verified_at: string;
  }>;
  speech_inventory: Array<{
    kind: 'communication' | 'official_profile';
    original_claim?: string;
    original_stance?: string;
    original_speaker?: string;
    original_date?: string;
    original_source_url?: string;
    event_date?: string;
    date_scope?: string;
    identity_source_url?: string;
    identity_status?: string;
    identity_verified_at?: string;
    signal_review?: string;
    verification_scope?: string;
    country: string;
    bank: string;
    date: string;
    speaker: string;
    title: string;
    summary: string;
    stance: string;
    source_url: string;
    current_source: string;
    official_source_url: string;
    verified_at: string;
    status: 'verified' | 'unverified' | 'mismatch';
    reason: string;
    next_action: string;
  }>;
  methodology: string;
};

export type RefreshJobState = {
  id: string;
  status: string;
  progress: number;
  message: string;
  updated_at: string;
  result?: Record<string, unknown>;
};

export type DailyRefreshScope = 'data' | 'reports';

type ReportHeatmapMacroItem = {
  id: string;
  name_zh: string;
  name_en: string;
  category: string;
  heat_score: number;
  heat_level: 'VERY HIGH' | 'HIGH' | 'MEDIUM';
  mention_count: number;
  theme_count: number;
  consensus_bias: string;
  affected_countries: string[];
  affected_tenors: string;
  key_drivers: string[];
  theme_ids: string[];
};

type ReportHeatmapStrategyItem = {
  id: string;
  name_zh: string;
  name_en: string;
  category: string;
  heat_score: number;
  heat_level: 'VERY HIGH' | 'HIGH' | 'MEDIUM';
  recommendation_count: number;
  dominant_expressions: string[];
  typical_horizon: string;
  countries: string[];
  theme_ids: string[];
};

type ReportHeatmapBrokerItem = {
  id: string;
  broker_name: string;
  name_zh: string;
  brand_color: string;
  accent_color: string;
  badge_class: string;
  flagship_product: string;
  chief_analysts: string;
  report_count: number;
  theme_count: number;
  core_macro_stance: string;
  core_curve_bias: string;
  top_recommendations: string[];
  covered_markets: string[];
  theme_ids: string[];
  latest_report_date?: string;
  latest_report_title?: string;
  has_flagship?: boolean;
};

type CrossBrokerComparisonItem = {
  dimension: string;
  barclays_view: string;
  hsbc_view: string;
  jpm_view?: string;
  ms_view?: string;
  nomura_view?: string;
  anz_view?: string;
  consensus: string;
  broker_views?: Record<string, string>;
};

type ThematicTimelinePhase = {
  id: 'tightening_lag' | 'growth_scare' | 'bull_steepening';
  time_range: string;
  phase_name: string;
  phase_en: string;
  regime_label: string;
  curve_state: string;
  badge_class: string;
  color: string;
  macro_narrative: string;
  dominant_drivers: string[];
  dominant_expressions: string[];
  trader_stance: string;
  key_events: string[];
  theme_count: number;
};

type ThematicParadigmShift = {
  dimension: string;
  phase_1: string;
  phase_2: string;
  phase_3: string;
};

export type ThematicTimelineItem = {
  id: string;
  date: string;
  date_label?: string;
  week_id?: string;
  week_label?: string;
  month_id?: string;
  month_label?: string;
  is_past_week?: boolean;
  phase_id: 'tightening_lag' | 'growth_scare' | 'bull_steepening';
  broker_id: string;
  broker_name: string;
  broker_badge_class: string;
  country: string;
  title: string;
  driver: string;
  driver_zh?: string;
  research_recommendation?: string;
  recommended_expression: string;
  original_section?: string;
  original_page?: string;
  original_paragraph?: string;
  horizon: string;
  risk_catalyst: string;
  report_id: string;
  report_title?: string;
  source_url?: string;
  pdf_filename?: string;
  pdf_size?: number;
  reaction_weights?: {
    employment: number;
    fiscal_supply: number;
    inflation: number;
    growth: number;
    policy_rates: number;
  };
  dominant_dimension?:
    | 'employment'
    | 'fiscal_supply'
    | 'inflation'
    | 'growth'
    | 'policy_rates';
  dominant_label?: string;
  stance?:
    | 'dovish'
    | 'hawkish'
    | 'steepener'
    | 'flattener'
    | 'spread'
    | 'neutral';
  stance_label?: string;
  stance_score?: number;
  turn_label?: string | null;
  trigger_reason?: string;
  macro_context?: Array<{ label: string; value: string; period: string }>;
};

type ThematicDailyGroup = {
  date: string;
  label: string;
  date_label?: string;
  is_past_week?: boolean;
  macro_summary: string;
  theme_count: number;
  reaction_weights?: {
    employment: number;
    fiscal_supply: number;
    inflation: number;
    growth: number;
    policy_rates: number;
  };
  dominant_dimension?: string;
  dominant_label?: string;
  items: ThematicTimelineItem[];
};

type ThematicWeeklyGroup = {
  week_id: string;
  week_label: string;
  date_range: string;
  full_date_range?: string;
  regime_label: string;
  curve_state: string;
  macro_narrative: string;
  trader_stance: string;
  is_past_week?: boolean;
  is_current_week?: boolean;
  theme_count: number;
  reaction_weights?: {
    employment: number;
    fiscal_supply: number;
    inflation: number;
    growth: number;
    policy_rates: number;
  };
  dominant_dimension?: string;
  dominant_label?: string;
  items: ThematicTimelineItem[];
};

type ThematicMonthlyGroup = {
  month_id: string;
  month_label: string;
  regime_label: string;
  curve_state: string;
  macro_narrative: string;
  trader_stance: string;
  paradigm_summary: string;
  theme_count: number;
  reaction_weights?: {
    employment: number;
    fiscal_supply: number;
    inflation: number;
    growth: number;
    policy_rates: number;
  };
  dominant_dimension?: string;
  dominant_label?: string;
  items: ThematicTimelineItem[];
};

type ThematicTimelineData = {
  periods: ThematicTimelinePhase[];
  paradigm_shifts: ThematicParadigmShift[];
  reaction_dimensions?: Array<{
    key: string;
    label: string;
    en: string;
    color: string;
    badge: string;
    description: string;
  }>;
  daily_groups?: ThematicDailyGroup[];
  weekly_groups?: ThematicWeeklyGroup[];
  monthly_groups?: ThematicMonthlyGroup[];
  timeline_items: ThematicTimelineItem[];
  summary?: {
    total_items: number;
    daily_count?: number;
    weekly_count?: number;
    monthly_count?: number;
    phase_counts: Record<string, number>;
    as_of: string;
  };
};

interface RatesTableColumn {
  key: string;
  label: string;
  type: string;
}

export interface RatesTableData {
  id: string;
  type: string;
  title: string;
  subtitle?: string;
  columns: RatesTableColumn[];
  rows: Array<Record<string, string | number | null>>;
  chart_data?: Array<{
    tenor: string;
    close: number;
    avg3m?: number;
    low3m?: number;
    high3m?: number;
    d1?: number;
    wtd?: number;
    category?: string;
  }>;
}

export type ReportHeatmapData = {
  reports?: Record<string, unknown>[];
  macro_themes: ReportHeatmapMacroItem[];
  strategy_themes: ReportHeatmapStrategyItem[];
  broker_views?: ReportHeatmapBrokerItem[];
  cross_broker_comparison?: CrossBrokerComparisonItem[];
  country_focus_matrix: Record<
    string,
    { macro_focus: string; strategy_focus: string; heat_score: number }
  >;
  market_takeaways: {
    headline: string;
    zero_inference?: {
      broker_id?: string;
      broker_name?: string;
      report_title?: string;
      date?: string;
      core_conclusion: string;
      key_arguments_and_data: string[];
      strategy_recommendations: string;
      quote_evidence: string;
      is_flagship?: boolean;
      flagship_badge?: string;
      report_tier?: string;
      tables?: RatesTableData[];
    };
    broker_zero_inference?: Record<
      string,
      {
        broker_id?: string;
        broker_name?: string;
        name_zh?: string;
        report_title?: string;
        date?: string;
        core_conclusion?: string;
        key_arguments_and_data?: string[];
        strategy_recommendations?: string;
        quote_evidence?: string;
        is_flagship?: boolean;
        flagship_badge?: string;
        report_tier?: string;
        tables?: RatesTableData[];
      }
    >;
    broker_reports_catalog?: Record<
      string,
      Array<{
        id: string;
        title: string;
        date: string;
        score: number;
        is_flagship?: boolean;
        flagship_badge?: string;
        report_tier?: string;
        zero_inference?: {
          broker_id?: string;
          broker_name?: string;
          report_title?: string;
          date?: string;
          core_conclusion?: string;
          key_arguments_and_data?: string[];
          strategy_recommendations?: string;
          quote_evidence?: string;
          is_flagship?: boolean;
          flagship_badge?: string;
          report_tier?: string;
          tables?: RatesTableData[];
        };
      }>
    >;
    top_macro_drivers: Array<{
      rank: number;
      dimension: string;
      detail: string;
      bias: string;
      affected: string;
      quote?: string;
    }>;
    top_trade_expressions: Array<{
      rank: number;
      strategy: string;
      expression: string;
      horizon: string;
      confidence: string;
      quote?: string;
    }>;
  };
  thematic_timeline?: ThematicTimelineData;
  summary?: {
    timeframe?: string;
    timeframe_label?: string;
    window_start?: string;
    window_end?: string;
    total_reports: number;
    total_themes: number;
    all_reports_cnt?: number;
    all_themes_cnt?: number;
    as_of: string;
  };
};
