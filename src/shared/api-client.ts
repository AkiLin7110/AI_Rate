import type { RecordData } from '../features/workspace/workspace-types';
import type {
  DailyRefreshScope,
  RefreshJobState,
} from './types/dashboard-types';

export class ApiError extends Error {
  constructor(
    message: string,
    public code: string,
    public status?: number,
    public retryable = false,
  ) {
    super(message);
    this.name = 'ApiError';
  }
}

export const errorMessage = (
  error: unknown,
  fallback = '請求失敗，請稍後重試。',
) => (error instanceof Error ? error.message : fallback);

export const getApiBase = (
  configuredUrl = import.meta.env?.VITE_RATES_API_URL,
): string => {
  if (configuredUrl) return configuredUrl;
  if (typeof window !== 'undefined' && window.location?.hostname)
    return `${window.location.protocol}//${window.location.hostname}:8765/api`;
  return 'http://127.0.0.1:8765/api';
};
export const API = getApiBase();
export type ApiOptions = RequestInit & { timeoutMs?: number };

type TransportContext = {
  signal: AbortSignal;
  callerSignal?: AbortSignal | null;
  location: string;
  timeoutMs: number;
};
const transports = new WeakMap<Response, TransportContext>();
function transportError(error: unknown, context?: TransportContext): ApiError {
  if (
    context?.callerSignal?.aborted &&
    context.callerSignal.reason?.name !== 'TimeoutError'
  )
    return new ApiError('已取消請求。', 'cancelled');
  if (
    context?.signal.aborted ||
    (error instanceof Error &&
      ['TimeoutError', 'AbortError'].includes(error.name))
  )
    return new ApiError(
      `請求逾時：${context?.location ?? '服務回應'}；請確認服務後重試。`,
      'timeout',
      undefined,
      true,
    );
  return new ApiError(
    `無法連線至 ${context?.location ?? '服務'}；請確認服務與網路後重試。${error instanceof Error ? `（${error.message}）` : ''}`,
    'network',
    undefined,
    true,
  );
}

export async function fetchWithTimeout(
  url: RequestInfo | URL,
  options: ApiOptions = {},
) {
  const { timeoutMs = 30000, signal: callerSignal, ...init } = options;
  const location =
    typeof url === 'string' ? url : url instanceof URL ? url.href : url.url;
  const deadline = AbortSignal.timeout(timeoutMs);
  const signal = callerSignal
    ? AbortSignal.any([callerSignal, deadline])
    : deadline;
  const context = { signal, callerSignal, location, timeoutMs };
  try {
    const response = await fetch(url, { ...init, signal });
    transports.set(response, context);
    return response;
  } catch (error) {
    throw transportError(error, context);
  }
}

export async function readJson<T>(response: Response): Promise<T> {
  let data: Record<string, unknown>;
  try {
    data = await response.json();
  } catch (error) {
    const context = transports.get(response);
    if (
      context?.signal.aborted ||
      (error instanceof Error &&
        ['TimeoutError', 'AbortError', 'TypeError'].includes(error.name))
    )
      throw transportError(error, context);
    const status = `HTTP ${response.status}`;
    throw new ApiError(
      response.ok
        ? `${status}：服務回傳的資料不是有效 JSON，請重新讀取。`
        : `${status}：服務回傳空內容或非 JSON 錯誤，請確認服務後重試。`,
      response.ok ? 'invalid_response' : 'http',
      response.status,
      !response.ok && response.status >= 500,
    );
  }
  if (!response.ok) {
    const reason =
      typeof data?.error === 'string'
        ? data.error
        : Array.isArray(data?.errors)
          ? data.errors.join('；')
          : typeof data?.message === 'string'
            ? data.message
            : '服務無法完成請求';
    throw new ApiError(
      `${reason}（HTTP ${response.status}）`,
      typeof data?.code === 'string' ? data.code : 'http',
      response.status,
      data?.retryable === true ||
        response.status >= 500 ||
        response.status === 429,
    );
  }
  return data as T;
}

export async function request<T>(
  path: string,
  options?: ApiOptions,
): Promise<T> {
  const headers = new Headers(options?.headers);
  if (options?.body && !headers.has('Content-Type'))
    headers.set('Content-Type', 'application/json');
  return readJson<T>(
    await fetchWithTimeout(`${getApiBase()}${path}`, { ...options, headers }),
  );
}

export async function apiRequest<T = RecordData>(
  api: string,
  path: string,
  body?: RecordData,
  method = 'POST',
  options: ApiOptions & { idempotencyKey?: string } = {},
) {
  const { idempotencyKey, ...init } = options;
  const headers = new Headers(init.headers);
  if (body) {
    headers.set('Content-Type', 'application/json');
    headers.set('X-Idempotency-Key', idempotencyKey || crypto.randomUUID());
  }
  return readJson<T>(
    await fetchWithTimeout(api + path, {
      ...init,
      method: body ? method : 'GET',
      headers,
      ...(body ? { body: JSON.stringify(body) } : {}),
    }),
  );
}

// Keep a key until the outcome is known. Editing a payload starts a new operation.
export function createMutationClient(api: string) {
  const pending = new Map<string, { body: string; key: string }>();
  return async function mutate<T = RecordData>(
    path: string,
    body: RecordData,
    method = 'POST',
  ) {
    const slot = `${method}:${path}`;
    const serialized = JSON.stringify(body);
    const previous = pending.get(slot);
    const operation =
      previous?.body === serialized
        ? previous
        : { body: serialized, key: crypto.randomUUID() };
    pending.set(slot, operation);
    try {
      const result = await apiRequest<T>(api, path, body, method, {
        idempotencyKey: operation.key,
      });
      pending.delete(slot);
      return result;
    } catch (error) {
      // Validation failed before the mutation; an uncertain server/network result keeps its key.
      if (
        error instanceof ApiError &&
        error.status &&
        error.status >= 400 &&
        error.status < 500 &&
        error.status !== 429
      )
        pending.delete(slot);
      throw error;
    }
  };
}

export async function awaitCrawlerResult(
  response: Response,
  onProgress?: (data: CrawlerResult) => void,
) {
  return pollCrawlerJob(await readJson<CrawlerResult>(response), onProgress);
}

export async function pollCrawlerJob(
  initial: CrawlerResult,
  onProgress?: (data: CrawlerResult) => void,
) {
  let data = initial;
  while (data.job_id && data.state === 'running') {
    onProgress?.(data);
    await new Promise((resolve) => setTimeout(resolve, 1500));
    const poll = await fetchWithTimeout(`${API}/crawler/jobs/${data.job_id}`);
    data = await readJson<CrawlerResult>(poll);
  }
  onProgress?.(data);
  return data;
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
