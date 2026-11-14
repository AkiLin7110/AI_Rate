import { useEffect, useRef, useState } from 'react';
import { apiRequest, errorMessage } from '@/shared/api-client';
import { button } from '@/shared/workspace-helpers';
import { pnlMoney, type PnlPeriod } from './position-pnl-types';

export type ExplanationContext = { api: string; asOf: string; source: string };
export type PositionExplanationData = {
  ticker: string;
  currency: string;
  direction: number;
  start: string;
  as_of: string;
  pnl: number | null;
  message: string;
  model: string | null;
  dv01: number | null;
  components: Record<string, number | null>;
  observation_count: number;
  observations: {
    pnl_date: string;
    price_pnl: number;
    baseline?: number | null;
    value?: number | null;
    delta_bp?: number;
    source_time?: string;
  }[];
  source_dates: string[];
  leads: {
    report_id: string;
    title: string;
    published_date: string;
    published_at?: string;
    source_name: string;
    source_url: string | null;
    has_pdf: boolean;
    excerpt: string;
    factors: string[];
    scope: string;
    retrospective: boolean;
  }[];
  coverage: {
    kind: string;
    label: string;
    dated_reports: number;
    matched_reports: number;
  }[];
  search_terms: string;
};
const componentLabels: Record<string, string> = {
  price_pnl: '行情價差',
  realized: '已實現',
  unrealized_change: '未實現變動',
  carry: 'Carry',
  fees: '成本（扣除）',
  other: '其他',
};
export const explanationPath = (
  id: string,
  context: ExplanationContext,
  period: PnlPeriod,
  currency: string,
) =>
  `/positions/${encodeURIComponent(id)}/explanation?${new URLSearchParams({ as_of: context.asOf, period, source: context.source, currency })}`;

export function ExplanationContent({
  data,
  api,
}: {
  data: PositionExplanationData;
  api: string;
}) {
  return (
    <div className="space-y-4 text-sm">
      <div className="rounded-xl bg-slate-50 p-3">
        <p>
          {data.start} ～ {data.as_of} · {data.currency}
        </p>
        <p className="mt-1 text-xl font-semibold">
          {data.pnl == null ? '待取得損益' : pnlMoney(data.pnl)}
        </p>
        <p className="mt-2 text-xs text-slate-500">{data.message}</p>
        {data.model === 'yield_dv01' && data.dv01 != null && (
          <p className="mt-2">
            {data.direction === 1
              ? '多／Receive：利率下降獲利'
              : '空／Pay：利率上升獲利'}
            。 損益 = −利率變動（bp）× 方向（{data.direction}）× DV01（
            {pnlMoney(data.dv01)} {data.currency}/bp）。
          </p>
        )}
        <dl className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs">
          {Object.entries(data.components).map(([key, value]) => (
            <div key={key}>
              <dt className="inline text-slate-500">
                {componentLabels[key] ?? key}：
              </dt>
              <dd className="inline">
                {value == null ? '未估值' : pnlMoney(value)}
              </dd>
            </div>
          ))}
        </dl>
      </div>
      <section>
        <h4 className="font-semibold">損益如何產生</h4>
        <p className="mt-1 text-xs text-slate-500">
          按實際估值日列示；統計日無行情時不補值。最多顯示最近 60 筆，共{' '}
          {data.observation_count} 筆。
        </p>
        <div className="mt-2 max-h-48 overflow-auto">
          {data.observations.map((row) => (
            <div key={row.pnl_date} className="border-b py-2 text-xs">
              <p className="flex justify-between gap-3">
                <span>{row.pnl_date}</span>
                <strong>
                  {pnlMoney(row.price_pnl)} {data.currency}
                </strong>
              </p>
              {row.delta_bp != null && (
                <p className="mt-1 text-slate-600">
                  {row.baseline?.toFixed(6)}% → {row.value?.toFixed(6)}% ·{' '}
                  {row.delta_bp > 0 ? '+' : ''}
                  {row.delta_bp.toFixed(4)} bp
                </p>
              )}
              {row.source_time && (
                <p className="text-slate-400">行情擷取：{row.source_time}</p>
              )}
            </div>
          ))}
          {!data.observations.length && (
            <p className="py-3 text-slate-500">此期間尚無可列示的逐日損益。</p>
          )}
        </div>
      </section>
      <section className="rounded-xl border p-3">
        <h4 className="font-semibold">
          {data.leads.length
            ? '市場原因：已找到相關原文線索'
            : '市場原因：尚無當日來源支持'}
        </h4>
        <p className="mt-1 text-xs text-slate-500">
          依實際有損益的日期、國家與商品比對保存的本文，最多比對 500 篇、列出 12
          篇線索；關鍵字相關不等於因果證據。預測或交易建議也不能證明當日行情原因。
        </p>
        <ul className="mt-2 space-y-1 text-xs" aria-label="獲利原因來源覆蓋">
          {data.coverage.map((item) => (
            <li key={item.kind}>
              {item.label}：
              {item.matched_reports
                ? `${item.matched_reports} 篇相關線索`
                : '無相符原文'}
              （本次比對 {item.dated_reports} 篇）
            </li>
          ))}
        </ul>
        <p className="mt-2 text-xs text-slate-500">
          BBG 行情通道尚未接入新聞；此處僅比對已保存的 BBG News，不代表已查遍
          Terminal 新聞。
        </p>
        {data.source_dates.length > 0 && (
          <p className="mt-2 break-words text-xs text-slate-500">
            待查日期：{data.source_dates.join('、')}
            <br />
            Terminal 查詢線索：{data.search_terms}
          </p>
        )}
      </section>
      {data.leads.map((lead) => (
        <article key={lead.report_id} className="rounded-xl border p-3">
          <p className="font-medium">{lead.title}</p>
          <p className="mt-1 text-xs text-slate-500">
            發布：{lead.published_at || lead.published_date} ·{' '}
            {lead.source_name} ·{' '}
            {lead.scope === 'tenor'
              ? '含相同天期'
              : '僅市場背景，未確認相同天期'}
          </p>
          <blockquote className="mt-2 whitespace-pre-wrap border-l-2 pl-3">
            {lead.excerpt}
          </blockquote>
          <p className="mt-2 text-xs text-slate-500">
            保存本文節錄；交易方向與因果仍待核對。
            {lead.retrospective ? '資料於事後新增或更新，僅供回顧。' : ''}{' '}
            主題：{lead.factors.join('、')}
          </p>
          <div className="mt-2 flex gap-3 text-xs text-cyan-800">
            {lead.source_url && (
              <a href={lead.source_url} target="_blank" rel="noreferrer">
                開啟來源
              </a>
            )}
            {lead.has_pdf && (
              <a
                href={`${api}/reports/${encodeURIComponent(lead.report_id)}/pdf`}
                target="_blank"
                rel="noreferrer"
              >
                原始 PDF
              </a>
            )}
          </div>
        </article>
      ))}
    </div>
  );
}

export function PositionExplanation({
  id,
  ticker,
  currency,
  context,
  period,
  onClose,
}: {
  id: string;
  ticker: string;
  currency: string;
  context: ExplanationContext;
  period: PnlPeriod;
  onClose: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [state, setState] = useState<{
    data?: PositionExplanationData;
    error?: string;
  }>({});
  const [retry, setRetry] = useState(0);
  const api = context.api;
  const path = explanationPath(id, context, period, currency);
  useEffect(() => {
    dialog.current?.showModal();
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    void apiRequest<PositionExplanationData>(api, path, undefined, 'GET', {
      signal: controller.signal,
    })
      .then((data) => {
        if (!controller.signal.aborted) setState({ data });
      })
      .catch((error) => {
        if (!controller.signal.aborted)
          setState({ error: errorMessage(error) });
      });
    return () => controller.abort();
  }, [api, path, retry]);
  return (
    <dialog
      ref={dialog}
      aria-label={`${ticker} 損益原因`}
      onClose={onClose}
      onCancel={onClose}
      className="m-auto max-h-[85vh] w-[min(44rem,94vw)] overflow-auto rounded-2xl border p-5 shadow-xl backdrop:bg-slate-900/40"
    >
      <div className="mb-4 flex items-center justify-between gap-3">
        <h3 className="font-semibold">{ticker} · 損益原因</h3>
        <button type="button" className={button} onClick={onClose} autoFocus>
          關閉
        </button>
      </div>
      {state.error ? (
        <div role="alert">
          <p>{state.error}</p>
          <button
            type="button"
            className={`${button} mt-2`}
            onClick={() => {
              setState({});
              setRetry((value) => value + 1);
            }}
          >
            重新讀取
          </button>
        </div>
      ) : state.data ? (
        <ExplanationContent data={state.data} api={context.api} />
      ) : (
        <output>讀取損益與來源中…</output>
      )}
    </dialog>
  );
}
