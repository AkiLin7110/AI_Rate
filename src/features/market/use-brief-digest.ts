import { useEffect, useState } from 'react';
import { errorMessage, request } from '@/shared/api-client';
import type {
  BriefDigest,
  BriefItem,
  BriefRegion,
  BriefSource,
} from './market-brief-types';

export function useBriefDigest({
  items,
  sources,
  asOf,
  days,
  region,
  publisher,
  theme,
  refreshing,
}: {
  items: BriefItem[];
  sources: BriefSource[];
  asOf: string;
  days: number;
  region: BriefRegion;
  publisher: string;
  theme: string;
  refreshing: boolean;
}) {
  const body = JSON.stringify({ as_of: asOf, days, region, publisher, theme });
  const key = JSON.stringify([
    body,
    items.map((item) => [
      item.id,
      item.title,
      item.summary,
      item.published_at,
      item.publication_date_warning,
    ]),
    sources.map((source) => [source.id, source.stale, source.status]),
  ]);
  const empty = items.length === 0;
  const [retry, setRetry] = useState({ revision: 0, force: false, key: '' });
  const [snapshot, setSnapshot] = useState<{
    key: string;
    result?: BriefDigest;
    error?: string;
  } | null>(null);
  const visible = snapshot?.key === key ? snapshot : null;
  const result = visible?.result;
  const pending =
    !empty &&
    !visible?.error &&
    (refreshing || !result || ['running', 'waiting'].includes(result.status));

  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    let polls = 0;
    const store = (value: BriefDigest) => {
      if (!controller.signal.aborted) setSnapshot({ key, result: value });
    };
    const failed = (error: unknown) => {
      if (!controller.signal.aborted)
        setSnapshot({ key, error: errorMessage(error) });
    };
    const read = async (previous?: BriefDigest) => {
      try {
        const next =
          previous?.status === 'running' && previous.id
            ? await request<BriefDigest>(
                '/market-brief/summaries/' + encodeURIComponent(previous.id),
                { signal: controller.signal },
              )
            : await request<BriefDigest>('/market-brief/summaries', {
                method: 'POST',
                signal: controller.signal,
                body: JSON.stringify({
                  ...JSON.parse(body),
                  force: retry.key === key && retry.force,
                }),
              });
        if (controller.signal.aborted) return;
        store(next);
        if (['running', 'waiting'].includes(next.status)) {
          if (++polls >= 190)
            throw new Error('摘要等待逾時，請按重試摘要接續取得結果。');
          timer = setTimeout(() => void read(next), 2000);
        }
      } catch (error) {
        failed(error);
      }
    };
    timer = setTimeout(() => {
      store({ status: 'waiting', message: '正在整合繁體中文市場重點…' });
      if (refreshing)
        store({
          status: 'waiting',
          message: '正在等候新聞來源更新完成，再產生摘要…',
        });
      else if (empty)
        store({
          status: 'ready',
          message: '所選條件尚無新聞可整理',
          markets: [],
          references: [],
        });
      else void read();
    }, 500);
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [body, key, empty, retry, refreshing]);

  return {
    result,
    pending,
    error:
      visible?.error || (result?.status === 'error' ? result.message : null),
    regenerate: () =>
      setRetry((value) => ({
        revision: value.revision + 1,
        force: result?.status === 'ready' || result?.status === 'error',
        key,
      })),
  };
}
