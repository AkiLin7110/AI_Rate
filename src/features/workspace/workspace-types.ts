import { type CentralBankForecastData } from '@/features/central-banks/forecast-paths';

export type WorkspacePoint = {
  id: string;
  entity_key: string;
  country: string;
  series_id: string;
  label: string;
  category: string;
  period: string;
  release_vintage: string;
  value: number | null;
  unit: string;
  status: string;
  verification_kind: string;
  verification_scope: string;
  verified_at: string;
  source_url: string;
  reference_url?: string;
  source_name: string;
  observation_notes: string;
  source_flags?: string;
  version_label: string;
  official_series?: null | {
    agency: string;
    series_id: string;
    scope: string;
    adjustment: string;
    frequency: string;
    formula: string;
    snapshot_date: string;
    data_url: string;
    api_url: string;
    release_url: string;
  };
  calculation: null | {
    formula: string;
    cutoff_period: string;
    definition: string;
    inputs: Array<{ artifact: string; periods: string[]; values: string[] }>;
  };
  update: null | { change_type: string; refreshed_at: string };
};

export type RefreshScope = 'data' | 'reports';

type CountryLedgerObservation = { period: string; value: number };

type CountryLedgerAbsolute = {
  id: string;
  label: string;
  unit: string;
  definition: string;
  note: string;
  source_name: string;
  source_url: string;
  relation: 'numerator' | 'context';
  history: CountryLedgerObservation[];
  provenance: {
    retrieved_at: string;
    source_updated_at?: string;
    artifact: string;
    sha256: string;
  };
};

export type CountryLedgerSeries = {
  id: string;
  account: 'real' | 'government' | 'financing' | 'private' | 'external';
  account_label: string;
  label: string;
  unit: string;
  frequency: string;
  definition: string;
  note: string;
  source_name: string;
  source_url: string;
  history: CountryLedgerObservation[];
  absolute?: CountryLedgerAbsolute;
};

export type CountryLedgerHistory = {
  generated_at: string;
  start_year: number;
  methodology: string;
  absolute_generated_at?: string;
  absolute_methodology?: string;
  countries: Record<
    string,
    { country: string; source_group: string; series: CountryLedgerSeries[] }
  >;
  scorecards: Record<string, CountryLedgerScorecard>;
};

export type CountryLedgerScorecard = {
  country: string;
  score: number;
  band: string;
  coverage_pct: number;
  periods: string[];
  interpretation: string;
  dimensions: Array<{
    key: CountryLedgerSeries['account'];
    label: string;
    weight: number;
    score: number;
    signal: string;
    evidence: string[];
  }>;
};

export type SovereignGdpAnalysis = {
  period: string;
  nominal_amount?: number;
  nominal_unit?: string;
  real_growth_pct: number;
  source_name: string;
  source_url: string;
  annual_history_source_url?: string;
  annual_history_release_vintage?: string;
  annual_history_verified_at?: string;
  annual_history?: Array<{
    period: string;
    real_growth_pct: number;
    nominal_amount: number;
  }>;
};

export type SovereignContextSnapshot = {
  code: string;
  name: string;
  gdp_analysis?: SovereignGdpAnalysis;
  debt?: {
    headline?: string;
    amount?: number;
    unit?: string;
    ratio_gdp?: number;
    reference_period?: string;
    definition?: string;
    trend?: string;
    source_url?: string;
  };
  fiscal?: {
    period?: string;
    interest_amount?: number;
    interest_unit?: string;
    interest_eur_bn?: number;
    interest_pct_gdp?: number;
    balance_pct_gdp?: number;
    expenditure_pct_gdp?: number;
    revenue_pct_gdp?: number;
    source_name?: string;
    source_url?: string;
    note?: string;
  };
  politics?: {
    system?: string;
    head_of_state?: string;
    head_of_government?: string;
    legislature?: string;
    government_status?: string;
    electoral_mechanism?: string;
    next_vote?: string;
    market_channel?: string;
    source_url?: string;
  };
  political_parties?: Array<{
    party: string;
    philosophy?: string;
    fiscal_stance?: string;
    rates_impact?: string;
  }>;
  mortgage_anchoring?: {
    benchmark_tenor?: string;
    benchmark_product?: string;
    current_average_rate?: string;
    fixed_rate_share_pct?: number;
    refinance_cliff?: string;
    transmission_channel?: string;
  };
  debt_auctions?: Array<{
    date: string;
    tenor: string;
    amount?: string;
    stop_yield?: string;
    wi_yield?: string;
    tail_bp?: number;
    btc?: number;
    dealer_pct?: number;
    attitude?: string;
  }>;
  market_conventions_and_flows?: Array<{
    name: string;
    description: string;
  }>;
  trading_themes?: Array<{
    title: string;
    narrative: string;
    rates_impact: string;
  }>;
};

export type TaxSystemMarket = {
  code: string;
  name: string;
  as_of?: string;
  headline?: string;
  tax_to_gdp?: {
    value: number;
    year: string;
    source: string;
    source_url: string;
  };
  revenue_mix?: Array<{ label: string; share: number }>;
  taxes?: Array<{
    category: string;
    headline_rate: string;
    base: string;
    effective_from?: string;
    regional?: string;
    source_url?: string;
  }>;
  reforms?: Array<{
    date: string;
    title: string;
    status: string;
    impact: string;
    source_url?: string;
  }>;
  transmission?: string[];
  fixed_income_tax_regime?: {
    wht_exemption?: string;
    capital_gains_regime?: string;
    stamp_duty_transaction?: string;
    desk_trading_implications?: string;
  };
};

export type FiscalPlaybookMarket = {
  code: string;
  name: string;
  as_of?: string;
  budget_process?: {
    title: string;
    current_stage?: string;
    source_url?: string;
    steps?: Array<{
      step: string;
      title: string;
      owner: string;
      reviewer: string;
      timing: string;
    }>;
  };
  political_calendar?: Array<{
    date: string;
    title: string;
    market_channel: string;
    source_url?: string;
  }>;
};

export type OfficialSource = { name: string; url: string };

export type VerifiedInternational = {
  verified_at: string;
  methodology: string;
  themes: Array<{
    id: string;
    title: string;
    parties: string;
    status: string;
    summary: string;
    first_move: string[];
    rates_transmission: string[];
    next_catalyst: string;
    verification_scope: string;
    verified_at: string;
    sources: OfficialSource[];
  }>;
  iran: {
    facts: Array<{
      label: string;
      value: string;
      detail: string;
      source_name: string;
      source_url: string;
      verified_at: string;
    }>;
    watchpoints: string[];
  };
  climate: {
    official_status: string;
    headline: string;
    period: string;
    next_update: string;
    source_name: string;
    source_url: string;
    verified_at: string;
    markets: Array<{
      code: string;
      physical: string;
      inflation: string;
      growth: string;
      rates: string;
    }>;
  };
  calendar: Array<{
    date: string;
    title: string;
    host: string;
    status: string;
    market_channel: string;
    source_name: string;
    source_url: string;
    verified_at: string;
  }>;
  reserves: Array<{
    code: string;
    name: string;
    period: string;
    display: string;
    detail: string;
    source_name: string;
    source_url: string;
    verified_at: string;
  }>;
  interventions: Array<{
    code: string;
    name: string;
    regime: string;
    equity: string;
    fx: string;
    bond: string;
    verified_at: string;
    sources: OfficialSource[];
  }>;
};

type VerifiedCentralBanks = {
  verified_at: string;
  methodology: string;
  banks: Record<
    string,
    {
      name: string;
      mandate: {
        title: string;
        summary: string;
        source_name: string;
        source_url: string;
      };
      governance: {
        title: string;
        summary: string;
        meeting_cycle: string;
        source_name: string;
        source_url: string;
      };
      operations: {
        title: string;
        anchor: string;
        benchmark: string;
        supply_model: string;
        tools: Array<{ name: string; role: string }>;
        sources: OfficialSource[];
      };
      balance_sheet: {
        title: string;
        status: string;
        milestones: Array<{ date: string; event: string }>;
        sources: OfficialSource[];
      };
    }
  >;
  national_overlays: Record<
    string,
    {
      name: string;
      official: string;
      institution: string;
      october_2026_vote: string;
      role: string;
    }
  >;
  national_overlay_sources: OfficialSource[];
  excluded_claims: Array<{ title: string; reason: string }>;
};

export type VerifiedRegionalIndustry = {
  verified_at: string;
  methodology: string;
  legacy_inventory: Array<{
    title: string;
    status: 'restored' | 'source_only' | 'excluded';
    detail: string;
  }>;
  markets: Record<
    string,
    {
      name: string;
      map: ReferenceMap;
      equity: {
        benchmark: string;
        period: string;
        scope: string;
        source_name: string;
        source_url: string;
        status?: 'unverified';
        reason?: string;
        sectors: Array<{ label: string; value: number }>;
      };
      labor: {
        title: string;
        period: string;
        headline: string;
        observations: string[];
        source_name: string;
        source_url: string;
      };
      regional: {
        title: string;
        period: string;
        coverage: string;
        boundary: string;
        sources: OfficialSource[];
      };
    }
  >;
  excluded_claims: Array<{ title: string; reason: string }>;
};

export type RegionalSnapshotDetail = {
  code: string;
  name: string;
  dominant_industry: string;
  industry_mix: Array<{ label: string; value: number }>;
  wage_level: number;
  wage_unit: string;
  economic_period: string;
  governing_party?: string;
  opposition?: string;
};

export type ReviewSource = {
  source_name: string;
  source_url: string;
  checked_at: string;
  period?: string;
  published_at?: string;
  note?: string;
};

export type RegionalReviewMarket = {
  national?: ReviewSource & {
    system: string;
    structure: Array<{ label: string; value: string; source_url: string }>;
    leadership: Array<{
      office: string;
      holder: string;
      party?: string;
      source_url: string;
    }>;
    governing: Array<{ name: string; role: string; source_url: string }>;
    opposition: Array<{ name: string; role: string; source_url: string }>;
    note: string;
    sources: OfficialSource[];
  };
  companies: Array<
    ReviewSource & {
      name: string;
      headquarters: string;
      headquarters_source_url?: string;
      revenue: number;
      currency: string;
      unit: string;
      measure: string;
      scope: string;
      components?: Array<{ label: string; value: number }>;
    }
  >;
  economics: Array<
    ReviewSource & {
      id: string;
      title: string;
      unit: string;
      scope: string;
      geography: string;
      rows: Array<{
        code: string;
        name: string;
        value: number;
        status?: string;
      }>;
      missing_rows?: Array<{ code: string; name: string; reason: string }>;
    }
  >;
  politics: Array<
    ReviewSource & {
      code: string;
      name: string;
      office: string;
      holder: string;
      party?: string | null;
      party_source_url?: string;
      party_basis?:
        | 'party'
        | 'independent'
        | 'joint_holders'
        | 'parliamentary_group'
        | 'coalition'
        | 'election_party'
        | 'political_movement';
      party_sources?: OfficialSource[];
      scope?: string;
    }
  >;
  pending: Array<{
    topic: 'equity' | 'companies' | 'economics' | 'politics';
    detail: string;
    source_url?: string;
  }>;
};

export type RegionalReview = {
  checked_at: string;
  methodology: string;
  markets: Record<string, RegionalReviewMarket>;
};

export type RegionalStructureSnapshot = {
  as_of: string;
  methodology: string;
  markets: Record<
    string,
    {
      code: string;
      name: string;
      administration: {
        level: string;
        source_name?: string;
        source_url?: string;
        politics_source_url?: string;
        politics_as_of?: string;
        regions: Array<string | RegionalSnapshotDetail>;
      };
      demographics?: {
        national_population?:
          | string
          | { total: number; unit: string; period?: string; source?: string };
        national_gdp?:
          | string
          | { total: number; unit: string; period?: string; source?: string };
        nominal_gdp?: string;
        regions?: Array<{
          name: string;
          population: string;
          pop_share_pct: number;
          gdp_share_pct: number;
          main_industries: string;
        }>;
      };
    }
  >;
};

export type ReferenceMap = {
  title: string;
  classification: string;
  vintage: string;
  scope: string;
  note: string;
  attribution: string;
  license_url: string;
  sources: OfficialSource[];
  asset: string;
  asset_sha256: string;
  unit_count: number;
};

export type ReferenceGeometry = {
  country: string;
  regions: Array<{
    id: string;
    name: string;
    path: string;
    label_x: number;
    label_y: number;
  }>;
  panels: Array<{ name: string; x: number; y: number }>;
};

export type RegionalMarketSnapshot =
  RegionalStructureSnapshot['markets'][string];

export type RegionalDemographicRow = NonNullable<
  NonNullable<RegionalMarketSnapshot['demographics']>['regions']
>[number];

export type RegionalHeatmapMetric =
  | 'population'
  | 'gdp'
  | 'productivity'
  | 'wage'
  | 'industry';

export type VerifiedFiscal = {
  verified_at: string;
  methodology: string;
  legacy_inventory: Array<{
    title: string;
    status: 'partial' | 'pending' | 'analysis' | 'moved';
    detail: string;
  }>;
  corrections: Array<{
    title: string;
    detail: string;
    source_name: string;
    source_url: string;
  }>;
  markets: Record<
    string,
    {
      metrics: Array<{
        id: string;
        label: string;
        value: number;
        unit: string;
        period: string;
        scope: string;
        kind: 'actual' | 'provisional';
        vintage: string;
        source_name: string;
        source_url: string;
      }>;
      facts: Array<{
        section: 'tax' | 'funding' | 'budget';
        title: string;
        detail: string;
        scope: string;
        period: string;
        status: 'verified' | 'source_only';
        source_name: string;
        source_url: string;
      }>;
      pending: string[];
    }
  >;
};

type DeskEnergyFuel = {
  fuel: 'Oil' | 'Natural Gas';
  import_dependency_pct: number;
  dependency_label: string;
  origin_basis: string;
  origins: Array<{ name: string; share: number }>;
  users: Array<{ name: string; share: number }>;
  peak_note: string;
  buying_windows: Array<{ window: string; action: string; trigger: string }>;
  iran_link: string;
  signals: string[];
  source_name: string;
  source_url: string;
};

type DeskEnergyMarket = {
  code: string;
  name: string;
  iran_exposure: string;
  hormuz_risk_score: number;
  summary: string;
  fuels: DeskEnergyFuel[];
};

export type DeskEnergyMonitor = {
  as_of: string;
  methodology: string;
  status: 'desk_analysis_pending_field_verification' | 'unavailable';
  markets: DeskEnergyMarket[];
};

export type EuroAreaHicpBreadth = {
  reference_period: string;
  released_at: string;
  threshold: number;
  source_name: string;
  source_url: string;
  voting_source_url: string;
  country_count: number;
  above_threshold_count: number;
  voting_country_count: number;
  countries: Array<{
    country: string;
    name: string;
    annual_rate: number;
    unit: string;
    has_vote: boolean;
    received_at: string;
  }>;
};

export type Workspace = {
  generated_at: string;
  categories: Record<string, string>;
  countries: string[];
  series: Array<{
    country: string;
    series_id: string;
    label: string;
    category: string;
    latest: WorkspacePoint;
    history: WorkspacePoint[];
  }>;
  communications: Array<{
    id: string;
    country: string;
    bank: string;
    date: string;
    speaker: string;
    title: string;
    summary: string;
    original_excerpt: string;
    source_url: string;
    verified_at: string;
    verification_scope: string;
    source_section: string;
    date_scope: string;
  }>;
  decisions: Workspace['communications'];
  officials: Array<{
    country: string;
    speaker: string;
    role: string;
    source_url: string;
    verified_at: string;
  }>;
  updates: {
    day: string;
    items: Array<{
      country: string;
      entity_key: string;
      kind: string;
      label: string;
      period: string;
      display: string;
      source_url: string;
      change_type: string;
      refreshed_at: string;
    }>;
    last_run: null | { message: string; state: string };
    counts: Record<string, number>;
  };
  quality: Record<string, number>;
  unavailable: Record<string, string>;
  country_ledger: CountryLedgerHistory;
  sovereign_context?: Record<string, SovereignContextSnapshot>;
  tax_system?: Record<string, TaxSystemMarket>;
  fiscal_playbook?: Record<string, FiscalPlaybookMarket>;
  energy_monitor?: DeskEnergyMonitor;
  central_bank_frameworks: VerifiedCentralBanks;
  central_bank_analysis: CentralBankDeskAnalysisData;
  central_bank_forecasts?: CentralBankForecastData;
  hicp_breadth: EuroAreaHicpBreadth;
  regional_industry: VerifiedRegionalIndustry;
  regional_structure: RegionalStructureSnapshot;
  regional_review?: RegionalReview;
  fiscal_review: VerifiedFiscal;
  quotes: unknown[];
  international_events: VerifiedInternational;
  valuation_available: boolean;
};

export type TradingTarget = {
  view: 'positions' | 'trades';
  tradeSheetId: string;
};

export type ManualLeg = {
  country?: string;
  asset_class?: string;
  ticker?: string;
  currency?: string;
  tenor?: string;
  tenor_bucket?: string;
  direction?: string | number;
  notional?: string | number;
  quantity?: string | number;
  entry_price?: string | number;
  [key: string]: string | number | undefined;
};
export type RecordData = {
  deleted_at?: string | null;
  has_executions?: boolean;
  group_id?: string | null;
  exit_rate?: string | number | null;
  rate_pnl_estimate?: {
    move_bp: number;
    dv01: number;
    gross_pnl: number;
    currency: string;
  } | null;
  bbg_model?: string;
  bbg_ticker?: string;
  bbg_field?: string;
  bbg_effective_from?: string;
  bbg_dv01?: string | number;
  bbg_multiplier?: string | number;
  linked_trade_sheet_id?: string;
  record_source?: string;
  view_difference?: string;
  tomorrow_plan?: string;
  id?: string;
  title?: string;
  country?: string;
  asset_class?: string;
  ticker?: string;
  currency?: string;
  tenor?: string;
  tenor_bucket?: string;
  direction?: string | number;
  notional?: string | number;
  quantity?: string | number;
  entry_price?: string | number;
  book?: string;
  external_position_id?: string;
  trade_date?: string;
  status?: string;
  review_date?: string;
  judgment?: string;
  learning?: string;
  next_action?: string;
  morning_checkin_at?: string;
  evening_checkout_at?: string;
  reference_ids?: string[];
  manual_legs?: ManualLeg[];
  input_mode?: string;
  market_pricing?: string;
  rationale?: string;
  catalyst?: string;
  holding_period?: string;
  source_theme_ids?: string[];
  source_theme_titles?: string[];
  source_name?: string;
  source_url?: string;
  report_date?: string;
  published_date?: string;
  body?: string;
  key_points?: string;
  inference?: string;
  outcome?: string;
  pdf_available?: boolean;
  pdf_filename?: string;
  report_cadence?: string;
  cadence?: string;
  driver?: string;
  recommended_expression?: string;
  risk_catalyst?: string;
  horizon?: string;
  updated_at?: string;
  created_at?: string;
  message?: string;
  [key: string]: unknown;
};

type CentralBankDeskAnalysisData = {
  as_of: string;
  classification_note: string;
  logic: {
    stance_score: string;
    reaction_weights: string;
    impact_order: string;
    guardrail: string;
  };
  banks: Record<
    string,
    {
      name: string;
      committee: string;
      stance_score: number;
      stance_label: string;
      stance_counts: Record<
        'hawkish' | 'neutral' | 'dovish' | 'unclassified',
        number
      >;
      officials: Array<{
        id: string;
        name: string;
        role: string;
        voting: boolean;
        stance: 'hawkish' | 'neutral' | 'dovish' | 'unclassified';
        signal: string;
        evidence_date: string;
        source_url: string;
      }>;
      reaction_function: {
        methodology: string;
        weights: Record<
          'inflation' | 'growth' | 'employment' | 'wages' | 'policy',
          number
        >;
        as_of: string;
        source_url: string;
        dominant_driver:
          | 'inflation'
          | 'growth'
          | 'employment'
          | 'wages'
          | 'policy';
        dominant_driver_label: string;
      };
      market_scenarios: Array<{
        id: string;
        title: string;
        trigger: string;
        policy_path: string;
        front_end: string;
        long_end: string;
        curve: string;
        fx: string;
      }>;
    }
  >;
};
