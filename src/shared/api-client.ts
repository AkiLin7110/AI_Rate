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
    public details?: Record<string, unknown>,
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
      data,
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

export class JobPollingError extends Error {
  constructor(
    public jobId: string,
    message: string,
  ) {
    super(message);
    this.name = 'JobPollingError';
  }
}
const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

export async function pollCrawlerJob(
  initial: CrawlerResult,
  onProgress?: (data: CrawlerResult) => void,
  options: {
    signal?: AbortSignal;
    timeoutMs?: number;
    intervalMs?: number;
  } = {},
) {
  let data = initial;
  const end = Date.now() + (options.timeoutMs ?? 2 * 60 * 60 * 1000);
  let failures = 0;
  while (data.job_id && data.state === 'running') {
    const jobId = data.job_id;
    onProgress?.(data);
    if (options.signal?.aborted)
      throw new ApiError('已取消進度查詢；背景工作仍會繼續。', 'cancelled');
    if (Date.now() >= end)
      throw new JobPollingError(
        data.job_id,
        '爬蟲進度查詢逾時；可重新讀取狀態接回原工作。',
      );
    await wait(options.intervalMs ?? 1500);
    try {
      data = await request<CrawlerResult>(`/crawler/jobs/${data.job_id}`, {
        signal: options.signal,
        timeoutMs: Math.max(1, Math.min(15000, end - Date.now())),
      });
      failures = 0;
    } catch (error) {
      if (error instanceof ApiError && error.retryable && ++failures < 3)
        continue;
      throw new JobPollingError(
        jobId,
        `${errorMessage(error)}；進度查詢中斷，請重新讀取狀態接回工作 ${data.job_id}。`,
      );
    }
  }
  onProgress?.(data);
  return data;
}
export async function awaitCrawlerResult(
  response: Response,
  onProgress?: (data: CrawlerResult) => void,
) {
  return pollCrawlerJob(await readJson<CrawlerResult>(response), onProgress);
}

const refreshStorageKey = (scope: DailyRefreshScope) =>
  `${getApiBase()}:refresh:${scope}`;
function savedRefresh(
  scope: DailyRefreshScope,
  jobId?: string | null,
): string | null {
  try {
    if (jobId === null) sessionStorage.removeItem(refreshStorageKey(scope));
    else if (jobId) sessionStorage.setItem(refreshStorageKey(scope), jobId);
    return sessionStorage.getItem(refreshStorageKey(scope));
  } catch {
    return null;
  }
}
export async function pollRefreshJob(
  jobId: string,
  onProgress?: (job: RefreshJobState) => void,
  options: {
    api?: string;
    signal?: AbortSignal;
    timeoutMs?: number;
    intervalMs?: number;
  } = {},
) {
  const terminal = new Set([
    'success',
    'partial',
    'offline',
    'failed',
    'blocked',
  ]);
  const end = Date.now() + (options.timeoutMs ?? 2 * 60 * 60 * 1000);
  let failures = 0;
  while (Date.now() < end) {
    try {
      const job = await apiRequest<RefreshJobState>(
        options.api ?? getApiBase(),
        `/refresh/${encodeURIComponent(jobId)}`,
        undefined,
        'GET',
        {
          signal: options.signal,
          timeoutMs: Math.max(1, Math.min(15000, end - Date.now())),
        },
      );
      failures = 0;
      onProgress?.(job);
      if (terminal.has(job.status)) return job;
      if (!['queued', 'running'].includes(job.status))
        throw new ApiError('服務回傳未知的工作狀態。', 'invalid_response');
    } catch (error) {
      if (!(error instanceof ApiError && error.retryable && ++failures < 3))
        throw new JobPollingError(
          jobId,
          `${errorMessage(error)}；進度查詢中斷，再按更新可接回原工作 ${jobId}。`,
        );
    }
    await wait(options.intervalMs ?? 2000);
  }
  throw new JobPollingError(
    jobId,
    `進度查詢逾時；再按更新可接回原工作 ${jobId}。`,
  );
}
const refreshMutations = new Map<
  string,
  ReturnType<typeof createMutationClient>
>();
export async function runDailyRefresh(
  mode: 'incremental' | 'backfill' = 'incremental',
  onProgress?: (job: RefreshJobState) => void,
  scope: DailyRefreshScope = 'data',
) {
  let jobId = savedRefresh(scope);
  const queueDeadline = Date.now() + 2 * 60 * 60 * 1000;
  while (!jobId) {
    const slot = `${getApiBase()}:${scope}`;
    let mutate = refreshMutations.get(slot);
    if (!mutate) {
      mutate = createMutationClient(getApiBase());
      refreshMutations.set(slot, mutate);
    }
    try {
      const created = await mutate<{ job_id: string }>('/refresh', {
        mode,
        confirm: true,
        retry_failed: true,
        include_data: scope === 'data',
        include_macro: scope === 'data',
        include_brokers: scope === 'reports',
      });
      if (typeof created.job_id !== 'string' || !created.job_id)
        throw new ApiError(
          '服務未回傳有效的刷新工作編號。',
          'invalid_response',
        );
      jobId = created.job_id;
      savedRefresh(scope, jobId);
    } catch (error) {
      if (
        !(error instanceof ApiError) ||
        error.status !== 409 ||
        error.code !== 'refresh_busy' ||
        typeof error.details?.job_id !== 'string' ||
        !error.details.job_id
      )
        throw error;
      const activeId = error.details.job_id;
      if (Date.now() >= queueDeadline)
        throw new JobPollingError(
          activeId,
          '等候其他更新逾時；請再按更新接續。',
        );
      const waitingProgress = (job: RefreshJobState) =>
        onProgress?.({
          ...job,
          message: `正在等候其他更新，完成後自動更新${scope === 'reports' ? '券報' : '數據'}：${job.message || '正在處理'}`,
        });
      waitingProgress({
        id: activeId,
        status: 'running',
        progress: 0,
        updated_at: '',
        message:
          typeof error.details.message === 'string'
            ? error.details.message
            : '',
      });
      await pollRefreshJob(activeId, waitingProgress, {
        timeoutMs: Math.max(1, queueDeadline - Date.now()),
      });
      // The completed job may belong to another scope; always run the requested sources.
      await wait(500);
    }
  }
  try {
    const result = await pollRefreshJob(jobId, onProgress);
    savedRefresh(scope, null);
    return result;
  } catch (error) {
    if (error instanceof JobPollingError && error.message.includes('HTTP 404'))
      savedRefresh(scope, null);
    throw error;
  }
}

type CrawlerReport = {
  original_format?: string;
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
