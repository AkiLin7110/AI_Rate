import { fetchWithTimeout, readJson } from '@/shared/api-client';
import { ConsensusWind } from '@/features/research/consensus-gauge';
import { RegionalConsensus } from '@/features/research/regional-broker-consensus';
import {
  TodayResearch,
  type TodayReports,
} from '@/features/research/today-reports';
import { Button } from '@/shared/ui/button-control';
import { Compass } from 'lucide-react';
import { useEffect, useState } from 'react';

type Evidence = {
  report_id: string;
  report_title: string;
  broker: string;
  published_date: string;
  source_url: string;
  page: number;
  quote: string;
  stance: 'positive' | 'negative' | 'mixed' | 'unclassified';
  stance_label?: string;
  relationship?: string;
};
type ConsensusRow = {
  id: string;
  market: string;
  topic: string;
  status: string;
  direction: string;
  supporting_brokers: string[];
  opposing_brokers: string[];
  mixed_brokers: string[];
  unclassified_brokers: string[];
  broker_count: number;
  report_count: number;
  today_update_count?: number;
  strategies: Array<{
    id: string;
    label: string;
    brokers: string[];
    evidence: Evidence[];
  }>;
  evidence: Evidence[];
};
type Consensus = {
  as_of: string;
  newest_report_date: string | null;
  window_start: string | null;
  stale_days: number | null;
  report_count: number;
  broker_count: number;
  unreadable_reports: number;
  extraction_scope: string;
  scope: string;
  rows: ConsensusRow[];
  today_reports?: TodayReports;
};
const markets: Record<string, string> = {
  ALL: '全部市場（各國分開比較）',
  US: '美國',
  UK: '英國',
  EA: '歐元區',
  JP: '日本',
  AU: '澳洲',
  NZ: '紐西蘭',
  GLOBAL: '跨市場／地區未明',
};
const stanceLabels = {
  positive: '方向 A',
  negative: '方向 B',
  mixed: '同家觀點混合',
  unclassified: '方向未明',
};

export function ResearchConsensus({
  api,
  onOpenReport,
}: {
  api: string;
  onOpenReport: (id: string) => void;
}) {
  const [windowDays, setWindowDays] = useState('7');
  const [market, setMarket] = useState('ALL');
  const [revision, setRevision] = useState(0);
  const [focusedRow, setFocusedRow] = useState<{ id: string } | null>(null);
  const [data, setData] = useState<Consensus | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  useEffect(() => {
    const controller = new AbortController();
    queueMicrotask(() => {
      if (!controller.signal.aborted) {
        setLoading(true);
        setError('');
        setData(null);
      }
    });
    void fetchWithTimeout(`${api}/reports/consensus?window=${windowDays}`, {
      signal: AbortSignal.any([controller.signal, AbortSignal.timeout(45000)]),
    })
      .then(async (response) => {
        const body = await readJson<Consensus & { error?: string }>(response);
        if (!response.ok)
          throw new Error(body.error || `HTTP ${response.status}`);
        if (!controller.signal.aborted) setData(body);
      })
      .catch((reason) => {
        if (!controller.signal.aborted)
          setError(
            reason?.name === 'TimeoutError'
              ? '原版研報整理逾時，請重新載入。'
              : reason instanceof Error
                ? reason.message
                : '共識資料無法載入。',
          );
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [api, windowDays, revision]);
  const rows = (data?.rows || []).filter(
    (row) => market === 'ALL' || row.market === market,
  );
  const todayByReport = new Map(
    data?.today_reports?.items.map((item) => [item.report_id, item]) || [],
  );
  useEffect(() => {
    if (!focusedRow) return;
    const element = document.getElementById(`consensus-${focusedRow.id}`);
    element?.scrollIntoView({
      block: 'start',
      behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches
        ? 'instant'
        : 'smooth',
    });
    element?.focus({ preventScroll: true });
  }, [focusedRow, market]);
  const proof = (item: Evidence, index: number) => (
    <article
      key={`${item.report_id}-${item.page}-${index}`}
      className="min-w-0 space-y-2 rounded-lg border bg-slate-50 p-3 text-xs"
    >
      <p className="font-semibold">
        {item.broker} · {item.published_date} · 第 {item.page} 頁
      </p>
      {todayByReport.has(item.report_id) && (
        <p className="text-cyan-800">
          {todayByReport.get(item.report_id)?.activity_label}
        </p>
      )}
      {item.relationship && (
        <p className="text-slate-500">與驅動議題的連結：{item.relationship}</p>
      )}
      <blockquote className="break-words border-l-2 border-cyan-400 pl-3 leading-relaxed">
        {item.quote}
      </blockquote>
      <p className="break-words text-slate-500">{item.report_title}</p>
      <div className="flex flex-wrap gap-3">
        <button
          type="button"
          className="text-cyan-700 underline"
          onClick={() => onOpenReport(item.report_id)}
        >
          查看這篇研報
        </button>
        <a
          className="text-cyan-700 underline"
          href={`${api}/reports/${encodeURIComponent(item.report_id)}/pdf`}
          target="_blank"
          rel="noreferrer"
        >
          原版 PDF
        </a>
        <a
          className="text-cyan-700 underline"
          href={item.source_url}
          target="_blank"
          rel="noreferrer"
        >
          券商來源
        </a>
      </div>
    </article>
  );
  return (
    <section data-testid="research-consensus" className="min-w-0 space-y-4">
      <div className="rounded-xl border bg-white p-5">
        <h2 className="flex items-center gap-2 text-lg font-bold">
          <Compass
            className="size-5 shrink-0 text-cyan-700"
            aria-hidden="true"
          />
          市場 Consensus → 交易焦點
        </h2>
        <p className="mt-2 text-sm leading-relaxed text-slate-600">
          先看發債供給、經濟成長與通膨的方向，再看研報明示哪些久期、曲線或利差策略。相同議題受到關注，不代表方向已有共識。
        </p>
        <p className="mt-2 text-xs leading-relaxed text-slate-500">
          風向球：指針越偏向一側，研報方向票數的淨差越大；同家混合觀點會減弱偏移。少於兩家方向明確，或兩邊同票時不顯示指針。這不是利率走勢預測或交易勝率。
        </p>
        <div className="mt-4 flex flex-wrap items-center gap-3">
          <label className="text-xs font-medium">
            研報範圍
            <select
              aria-label="共識研報範圍"
              className="ml-2 rounded-md border bg-white p-2"
              value={windowDays}
              onChange={(event) => setWindowDays(event.target.value)}
            >
              <option value="7">最新可用 7 日</option>
              <option value="30">最新可用 30 日</option>
              <option value="all">全部歷史</option>
            </select>
          </label>
          <label className="text-xs font-medium">
            詳情市場
            <select
              aria-label="共識市場"
              className="ml-2 max-w-full rounded-md border bg-white p-2"
              value={market}
              onChange={(event) => setMarket(event.target.value)}
            >
              {Object.entries(markets).map(([key, label]) => (
                <option value={key} key={key}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <Button
            size="sm"
            variant="outline"
            disabled={loading}
            onClick={() => setRevision((value) => value + 1)}
          >
            重新整理共識
          </Button>
        </div>
        {data && (
          <div className="mt-4 space-y-1 text-xs text-slate-500">
            <p>
              分析日 {data.as_of} · 研報期間 {data.window_start || '全部歷史'}{' '}
              ～ {data.newest_report_date || '尚無原版研報'} ·{' '}
              {data.report_count} 篇／{data.broker_count} 家券商
            </p>
            <p>
              {data.scope} {data.extraction_scope}
            </p>
            {data.stale_days !== null && data.stale_days > 3 && (
              <output className="block rounded-md bg-amber-50 p-2 font-semibold text-amber-800">
                最新可讀研報距分析日 {data.stale_days}{' '}
                天；以下代表該研報期間，尚不足以確認今天的市場共識。
              </output>
            )}
            {data.unreadable_reports > 0 && (
              <p>
                另有 {data.unreadable_reports} 篇 PDF
                未通過讀取檢查，未列入比較。
              </p>
            )}
          </div>
        )}
      </div>
      {loading && (
        <output className="block rounded-xl border bg-white p-6 text-sm">
          正在核對原版研報並整理 Consensus…
        </output>
      )}
      {error && (
        <div
          role="alert"
          className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm"
        >
          <p>{error}</p>
          <Button
            className="mt-3"
            variant="outline"
            onClick={() => setRevision((value) => value + 1)}
          >
            重新載入共識
          </Button>
        </div>
      )}
      {!loading && data?.today_reports && (
        <TodayResearch data={data.today_reports} onOpenReport={onOpenReport} />
      )}
      {!loading && data && (
        <RegionalConsensus
          rows={data.rows}
          period={`${data.window_start || '全部歷史'} ～ ${data.newest_report_date || '尚無可用研報'}`}
          staleDays={data.stale_days}
          onSelect={(row) => {
            setMarket(row.market);
            setFocusedRow({ id: row.id });
          }}
        />
      )}
      {!loading && data && !rows.length && (
        <p className="rounded-xl border bg-white p-6 text-sm text-slate-600">
          此範圍沒有足夠的原文證據。請調整市場／期間，或在研報库更新原版報告。
        </p>
      )}
      <div className="grid min-w-0 gap-4 xl:grid-cols-2">
        {rows.map((row) => (
          <article
            key={row.id}
            id={`consensus-${row.id}`}
            tabIndex={-1}
            className="min-w-0 scroll-mt-36 rounded-xl border bg-white p-4 focus-visible:outline-2 focus-visible:outline-cyan-700 md:p-5 lg:scroll-mt-24"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="font-bold">
                {markets[row.market]} · {row.topic}
              </h3>
              {!!row.today_update_count && (
                <span className="text-xs font-semibold text-cyan-800">
                  今日入庫／內容更新 {row.today_update_count} 篇
                </span>
              )}
              <span
                className={`rounded-full px-3 py-1 text-xs font-semibold ${row.status === '偏一致' ? 'bg-cyan-50 text-cyan-800' : row.status === '存在分歧' ? 'bg-amber-50 text-amber-800' : 'bg-slate-100 text-slate-600'}`}
              >
                {row.status}
              </span>
            </div>
            <div className="mt-4 grid min-w-0 gap-5 sm:grid-cols-2">
              <div className="min-w-0 space-y-2 text-sm">
                <p className="text-xs font-semibold text-slate-500">
                  1. 研報風向與分歧
                </p>
                <ConsensusWind row={row} />
                <p className="text-xs leading-relaxed text-slate-600">
                  「{row.direction}」：
                  {row.supporting_brokers.join('、') || '未找到'}；反向：
                  {row.opposing_brokers.join('、') || '未找到'}；混合：
                  {row.mixed_brokers.join('、') || '未找到'}。
                </p>
                <p className="text-xs text-slate-500">
                  共 {row.broker_count} 家提及、{row.report_count}{' '}
                  篇。方向未明：{row.unclassified_brokers.join('、') || '無'}。
                </p>
              </div>
              <div className="min-w-0 space-y-2">
                <p className="text-xs font-semibold text-slate-500">
                  2. 同篇研報明示的交易策略
                </p>
                {row.strategies.length ? (
                  row.strategies.map((strategy) => (
                    <details
                      key={strategy.id}
                      className="rounded-lg border border-cyan-100 bg-cyan-50/40 p-3 text-sm"
                    >
                      <summary className="cursor-pointer font-semibold">
                        {strategy.label} · {strategy.brokers.length} 家
                      </summary>
                      <div className="mt-3 space-y-2">
                        {strategy.evidence.map(proof)}
                      </div>
                    </details>
                  ))
                ) : (
                  <p className="text-sm text-slate-500">
                    議題受到關注，但已讀原文未明示可辨識的策略；請查看研報全文。
                  </p>
                )}
              </div>
            </div>
            <details className="mt-4 border-t pt-3 text-sm">
              <summary className="cursor-pointer font-medium text-cyan-800">
                3. 查看支持、反向與方向未明的原文
              </summary>
              <p className="my-2 text-xs text-slate-500">
                方向 A／B
                由原文詞句分類；可核對原文，辨識條件句、不同期間與同家觀點混合的情況。
              </p>
              <div className="grid min-w-0 gap-3 lg:grid-cols-2">
                {row.evidence.map((item, index) => (
                  <div key={`${item.report_id}-${index}`} className="min-w-0">
                    <p className="mb-1 text-xs text-slate-500">
                      {item.stance_label || stanceLabels[item.stance]}
                    </p>
                    {proof(item, index)}
                  </div>
                ))}
              </div>
            </details>
          </article>
        ))}
      </div>
    </section>
  );
}
