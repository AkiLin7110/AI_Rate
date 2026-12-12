import { RefreshCw } from 'lucide-react';
import { useEffect, useState, type ComponentType } from 'react';
import { errorMessage, request } from '@/shared/api-client';
import { PositioningView } from './positioning';
import { TermPremiumView } from './term-premium';
import { BondSupplyView } from './bond-supply';
import { TreasuryFlowsView } from './treasury-flows';

const sources = {
  positioning: {
    name: 'CFTC · TFF 期貨週報',
    stamp: '部位日',
    maxAge: 12,
  },
  'term-premium': {
    name: '紐約聯準銀行 · ACM 日資料',
    stamp: '模型觀測日',
    maxAge: 10,
  },
  'bond-supply': {
    name: '美國財政部 · TreasuryDirect',
    stamp: '最近公告或標售結果',
    maxAge: 10,
  },
  'treasury-flows': {
    name: '美國財政部 · TIC 月報',
    stamp: '統計月份',
    maxAge: 90,
  },
};
type Source = keyof typeof sources;
type Snapshot<T> = {
  data: T | null;
  source: Source;
  fetchedAt: string | null;
  refreshing: boolean;
  message: string;
};

function checked(at: string | null) {
  if (!at) return '—';
  return new Date(Date.parse(at) + 8 * 3600_000)
    .toISOString()
    .slice(0, 16)
    .replace('T', ' ');
}

function Feed<T extends { asOf: string }>({
  source,
  view: View,
}: {
  source: Source;
  view: ComponentType<{ data: T }>;
}) {
  const [snapshot, setSnapshot] = useState<Snapshot<T> | null>(null);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState('');
  const [revision, refresh] = useState(0);
  const [now, setNow] = useState(() => Date.now());
  const config = sources[source];
  useEffect(() => {
    const controller = new AbortController();
    let timer: number | undefined;
    async function read(force = false) {
      try {
        const result = await request<Snapshot<T>>(
          '/desk/indicators/' + source,
          {
            method: force ? 'POST' : 'GET',
            body: force ? '{}' : undefined,
            signal: controller.signal,
            cache: 'no-store',
          },
        );
        if (controller.signal.aborted) return;
        if (
          result.source !== source ||
          typeof result.refreshing !== 'boolean' ||
          (result.data && !result.data.asOf)
        )
          throw new Error('資料來源或日期無法核對。');
        setError('');
        setSnapshot(result);
        setNow(Date.now());
        setBusy(result.refreshing);
        // Keep an open screen current without refreshing a remote source on
        // every visit. The API decides when its own source is due.
        timer = window.setTimeout(
          () => void read(),
          result.refreshing ? 2500 : 15 * 60_000,
        );
      } catch (e) {
        if (controller.signal.aborted) return;
        setError(errorMessage(e));
        setBusy(false);
      }
    }
    void read(revision > 0);
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [source, revision]);
  const data = snapshot?.data;
  const message = error || snapshot?.message;
  const old =
    data && (now - Date.parse(data.asOf)) / 86400_000 > config.maxAge + 1;
  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-white px-4 py-3 text-sm">
        <div aria-live="polite" className="min-w-0">
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
            <span className="font-semibold text-slate-800">{config.name}</span>
            {data && (
              <span>
                {config.stamp}{' '}
                {source === 'treasury-flows'
                  ? data.asOf.slice(0, 7)
                  : data.asOf}
              </span>
            )}
            {snapshot?.fetchedAt && (
              <span className="text-xs text-slate-500">
                同步時間（台北） {checked(snapshot.fetchedAt)}
              </span>
            )}
          </div>
          {busy && (
            <p className="mt-1 text-xs text-cyan-800">
              {data
                ? '正在核對官方最新資料，畫面保留上次快取。'
                : '正在讀取官方資料，首次下載可能需要一分鐘。'}
            </p>
          )}
          {!busy && message && (
            <p className="mt-1 text-xs text-amber-800">
              {message}
              {data ? ' 畫面保留上次成功同步的資料。' : ''}
            </p>
          )}
          {!busy && !message && !data && (
            <p className="mt-1 text-xs text-slate-500">
              尚無可用資料，請重新更新。
            </p>
          )}
          {old && (
            <p className="mt-1 text-xs text-amber-800">
              距資料日期已超過 {config.maxAge} 天，請核對最新發布狀態。
            </p>
          )}
        </div>
        <button
          type="button"
          className="desk-button"
          disabled={busy}
          onClick={() => {
            setBusy(true);
            refresh((n) => n + 1);
          }}
        >
          <RefreshCw
            size={15}
            className={busy ? 'motion-safe:animate-spin' : ''}
          />
          更新資料
        </button>
      </div>
      {data && <View data={data} />}
    </>
  );
}

const titles = {
  positioning: '市場部位與擁擠程度',
  'term-premium': '期限溢酬',
  'bond-supply': '公債供需與資金流',
};
export function DeskIndicatorView({ page }: { page: keyof typeof titles }) {
  const [flows, showFlows] = useState(false);
  return (
    <div className="desk-view" aria-label={titles[page]}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="flex items-center gap-3 text-lg font-semibold text-slate-900">
          {titles[page]}
          <span className="rounded bg-cyan-50 px-2 py-1 text-xs font-medium text-cyan-900">
            美國公債
          </span>
        </h2>
        {page === 'bond-supply' && (
          <fieldset aria-label="公債供需分析" className="flex flex-wrap gap-1">
            {['公債標售', '跨境資金流'].map((label, i) => (
              <button
                key={label}
                type="button"
                aria-pressed={flows === !!i}
                className={flows === !!i ? 'desk-primary' : 'desk-button'}
                onClick={() => showFlows(!!i)}
              >
                {label}
              </button>
            ))}
          </fieldset>
        )}
      </div>
      {page === 'positioning' ? (
        <Feed key={page} source={page} view={PositioningView} />
      ) : page === 'term-premium' ? (
        <Feed key={page} source={page} view={TermPremiumView} />
      ) : flows ? (
        <Feed
          key="treasury-flows"
          source="treasury-flows"
          view={TreasuryFlowsView}
        />
      ) : (
        <Feed key={page} source={page} view={BondSupplyView} />
      )}
    </div>
  );
}
