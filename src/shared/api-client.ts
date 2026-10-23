import type { RecordData } from '../features/workspace/workspace-types';
import type {
  DailyRefreshScope,
  RefreshJobState,
} from './types/dashboard-types';

export async function awaitCrawlerResult(
  response: Response,
  onProgress?: (data: CrawlerResult) => void,
) {
  const data = (await response.json()) as CrawlerResult;
  if (!response.ok)
    throw new Error(data.message || data.error || `HTTP ${response.status}`);
  return pollCrawlerJob(data, onProgress);
}

export async function pollCrawlerJob(
  initial: CrawlerResult,
  onProgress?: (data: CrawlerResult) => void,
) {
  let data = initial;
  while (data.job_id && data.state === 'running') {
    onProgress?.(data);
    await new Promise((resolve) => setTimeout(resolve, 1500));
    const poll = await fetch(`${API}/crawler/jobs/${data.job_id}`);
    if (!poll.ok) throw new Error('無法查詢爬蟲進度；請重新載入狀態。');
    data = await poll.json();
  }
  onProgress?.(data);
  return data;
}

export const getApiBase = (
  configuredUrl = import.meta.env?.VITE_RATES_API_URL,
): string => {
  if (configuredUrl) {
    return configuredUrl;
  }
  if (typeof window !== 'undefined' && window.location?.hostname) {
    return `${window.location.protocol}//${window.location.hostname}:8765/api`;
  }
  return 'http://127.0.0.1:8765/api';
};

export const API = getApiBase();

export async function request<T>(
  path: string,
  options?: RequestInit,
): Promise<T> {
  const headers = new Headers(options?.headers);
  if (options?.body && !headers.has('Content-Type'))
    headers.set('Content-Type', 'application/json');
  const base = getApiBase();
  const response = await fetch(`${base}${path}`, {
    ...options,
    headers,
  });
  const data = (await response.json()) as T & {
    error?: string;
    errors?: string[];
  };
  if (!response.ok)
    throw new Error(
      data.error ?? data.errors?.join(', ') ?? `HTTP ${response.status}`,
    );
  return data as T;
}

export async function runDailyRefresh(
  mode: 'incremental' | 'backfill' = 'incremental',
  onProgress?: (job: RefreshJobState) => void,
  scope: DailyRefreshScope = 'data',
) {
  const created = await request<{ job_id: string }>('/refresh', {
    method: 'POST',
    body: JSON.stringify({
      mode,
      confirm: true,
      include_data: scope === 'data',
      include_macro: scope === 'data',
      include_brokers: scope === 'reports',
    }),
  });
  const terminal = new Set([
    'success',
    'partial',
    'offline',
    'failed',
    'blocked',
  ]);
  for (let attempt = 0; attempt < 3600; attempt += 1) {
    const job = await request<RefreshJobState>(`/refresh/${created.job_id}`);
    onProgress?.(job);
    if (terminal.has(job.status)) return job;
    await new Promise((resolve) => window.setTimeout(resolve, 2000));
  }
  throw new Error('刷新工作逾時；可在資料管理頁查看背景工作狀態');
}

export async function apiRequest<T = RecordData>(
  api: string,
  path: string,
  body?: RecordData,
  method = 'POST',
) {
  const r = await fetch(
    api + path,
    body
      ? {
          method,
          headers: {
            'Content-Type': 'application/json',
            'X-Idempotency-Key': crypto.randomUUID(),
          },
          body: JSON.stringify(body),
        }
      : undefined,
  );
  const d = (await r.json()) as T & { error?: string; errors?: string[] };
  if (!r.ok) throw Error(d.error || d.errors?.join('；') || `HTTP ${r.status}`);
  return d;
}

type CrawlerReport = {
  id: string;
  title: string;
  published_date?: string;
  source_name?: string;
  source_url?: string;
  report_cadence?: string;
  cadence?: string;
  pdf_filename?: string;
  pdf_size?: number;
};
export type CrawlerResult = {
  status: string;
  mode?: string;
  broker_id?: string;
  broker_name?: string;
  executed_at?: string;
  stage?: string;
  active_broker?: string;
  current_report?: { title: string; url?: string } | null;
  results?: CrawlerResult[];
  issues?: CrawlerIssue[];
  coverage_complete?: boolean;
  source_view?: string;
  live_validation?: string;
  window?: {
    start?: string;
    end?: string;
    start_date?: string;
    end_date?: string;
    last_success?: string;
    date_basis?: string;
    filtered?: boolean;
    continuation?: boolean;
    requested_end?: string;
  };
  counts?: {
    discovered?: number;
    downloaded?: number;
    duplicates?: number;
    skipped?: number;
    failed?: number;
    added?: number;
    updated?: number;
  };
  message?: string;
  error?: string;
  job_id?: string;
  state?: string;
  logs?: string[];
  items?: CrawlerReport[];
  added?: number;
  updated?: number;
  total_added?: number;
  total_updated?: number;
  latest_report_id?: string;
  latest_report_title?: string;
  latest_report_date?: string;
};
export type CrawlerIssue = {
  broker_id: string;
  stage: string;
  code: string;
  message: string;
  action?: string;
  title?: string;
  url?: string;
  http_status?: number | null;
  detail?: string;
  retryable?: boolean;
  skipped?: boolean;
};
export type CrawlerStatus = {
  engine_status?: string;
  last_job?: CrawlerResult | null;
  database_reports_count: number;
  database_themes_count: number;
  system_time: string;
  crawlers: Array<{
    id: string;
    last_run?: CrawlerResult | null;
    last_success?: string | null;
  }>;
};
