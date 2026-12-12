export type PricingRecord = {
  bank: 'US' | 'UK' | 'EA';
  asOf: string;
  meeting: string;
  base: number | null;
  rate: number;
  desk: number | null;
  broker: number | null;
  source: string;
};

export type SurpriseRecord = {
  ticker: string;
  fetchedAt: string;
  moveStatus?:
    | 'pending'
    | 'ready'
    | 'partial'
    | 'empty'
    | 'no_time'
    | 'upcoming';
  moveSources?: string[];
  movesAt?: string | null;
  surveyCount: number | null;
  market: 'US' | 'UK' | 'EA' | 'DE' | 'FR' | 'IT' | 'ES';
  indicator: string;
  period: string;
  unit: string;
  releaseAt: string;
  consensusAt: string | null;
  direction: 1 | -1;
  source: string;
  policyLabel: string | null;
  previous: number | null;
  revised: number | null;
  consensus: number | null;
  low: number | null;
  high: number | null;
  sd: number | null;
  actual: number | null;
} & Record<
  `${'two' | 'ten' | 'policy'}${'5' | '30' | '120' | 'Close'}`,
  number | null
>;

export type DeskRecords = {
  pricing: PricingRecord;
};
