import { useEffect, useState } from 'react';
import { apiRequest, errorMessage } from '@/shared/api-client';
import { PnlPeriodCards, pnlPeriods, pnlTone } from './pnl-period-cards';
import { pnlMoney, type PnlPeriod } from './position-pnl-types';
import { FolderHoldings, type LedgerHoldingsData } from './folder-holdings';

type Metrics = Record<PnlPeriod, number | null>;
type ReportRow = Metrics & {
  id: string;
  label: string;
  source_ref: string;
  source_file: string;
  week_available: number;
  components?: (Omit<Metrics, 'week'> & { label: string })[];
};
type Report = {
  source: string;
  label: string;
  currency: string;
  file: string;
  report_date: string;
  week_start: string;
  week_dates: string[];
  missing_weekdays: string[];
  metrics: Metrics;
  rows: ReportRow[];
};
type FolderPnlData = {
  as_of: string;
  folder: string;
  file_count: number;
  latest_data_date: string | null;
  reports: Report[];
  warnings: string[];
  holdings: LedgerHoldingsData | null;
};
const money = (value: number | null) =>
  value == null ? '尚無資料' : pnlMoney(value);

export function FolderPnlPanel({
  api,
  asOf,
  revision,
  sourceId,
}: {
  api: string;
  asOf: string;
  revision: number;
  sourceId?: string;
}) {
  const [data, setData] = useState<FolderPnlData | null>(null);
  const [error, setError] = useState('');
  const [loadedContext, setLoadedContext] = useState('');
  const context = `${asOf}|${revision}`;
  useEffect(() => {
    const controller = new AbortController();
    void apiRequest<FolderPnlData>(
      api,
      `/positions/pnl/folder?${new URLSearchParams({ as_of: asOf })}`,
      undefined,
      'GET',
      { signal: controller.signal },
    )
      .then((next) => {
        if (!controller.signal.aborted) {
          setData(next);
          setError('');
          setLoadedContext(context);
        }
      })
      .catch((e) => {
        if (!controller.signal.aborted) {
          setData(null);
          setError(errorMessage(e));
          setLoadedContext(context);
        }
      });
    return () => controller.abort();
  }, [api, asOf, context]);
  const current = loadedContext === context;
  return (
    <section aria-label="人工帳本資料夾損益" className="min-w-0 space-y-4">
      <details className="text-xs leading-relaxed text-slate-600">
        <summary className="w-fit cursor-pointer font-medium text-cyan-800">
          估值口徑與資料範圍
        </summary>
        <p className="mt-2 font-semibold">
          來源：Murex及債券損益／YYYYMMDD_mpl.xlsx
        </p>
        <p>
          讀取所選日以前最近的報表。Murex 取交易簿彙總列；債券取各幣別區塊的
          sum。兩份報表分開核對，金額沿用原表 TWD，原幣名稱用來區分債券組合。
        </p>
        <p>
          Daily、Monthly、Yearly 沿用報表日值；Weekly 加總該報表當週可用日報的
          Daily。缺日不補零，月／年累計不跨檔相加。
        </p>
      </details>
      {sourceId && (
        <p className="text-sm font-medium text-amber-800">
          資料夾報表為完整交易簿，尚未對應來源交易計畫；此處不套用計畫篩選。
        </p>
      )}
      {!current && (
        <output className="block text-sm">正在讀取資料夾損益…</output>
      )}
      {current && error && (
        <p role="alert" className="text-sm text-red-700">
          資料夾損益讀取失敗：{error}
        </p>
      )}
      {current && data && (
        <>
          <p className="text-xs text-slate-500">
            統計日期 {asOf} · 可用檔案 {data.file_count} 份 · 最近報表{' '}
            {data.latest_data_date ?? '尚無資料'}
          </p>
          {data.latest_data_date && data.latest_data_date < asOf && (
            <p className="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-900">
              所選日沒有報表，以下顯示 {data.latest_data_date} 報表日的績效。
            </p>
          )}
          {data.warnings.map((warning) => (
            <p
              key={warning}
              role="alert"
              className="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-900"
            >
              {warning}
            </p>
          ))}
          {!data.reports.length && (
            <p className="text-sm text-slate-500">
              所選日以前尚無損益報表。請將 YYYYMMDD_mpl.xlsx 放入專案根目錄的
              「Murex及債券損益」資料夾，再按「重新整理總覽」。
            </p>
          )}
          {data.reports.map((report) => (
            <section
              key={report.source}
              aria-label={report.label}
              className="min-w-0 space-y-4 rounded-2xl bg-slate-50 p-3 sm:p-4"
            >
              <div className="space-y-1">
                <h4 className="flex items-center gap-2 font-semibold text-slate-900">
                  {report.label}
                  <span className="rounded-md bg-cyan-100/60 px-2 py-1 text-xs font-medium text-cyan-900">
                    {report.currency}
                  </span>
                </h4>
                <p className="break-all text-xs text-slate-600">
                  報表日 {report.report_date} · {report.file}
                </p>
              </div>
              <PnlPeriodCards
                currency={report.currency}
                missingLabel="尚無資料"
                getCard={(key, label) => ({
                  ariaLabel: `${report.label} ${label}`,
                  value: report.metrics[key],
                  date:
                    key === 'week'
                      ? `${report.week_start} ～ ${report.report_date}`
                      : report.report_date,
                  detail:
                    key === 'week' ? (
                      <p>{report.week_dates.length} 份日報小計</p>
                    ) : key !== 'day' ? (
                      <p>報表{key === 'month' ? '月' : '年'}累計</p>
                    ) : undefined,
                })}
              />
              {!!report.missing_weekdays.length && (
                <p className="text-xs text-amber-800">
                  Weekly 為部分小計，未提供日報的平日：
                  {report.missing_weekdays.join('、')}（可能含休市日）。
                </p>
              )}
              <div className="max-w-full overflow-x-auto rounded-xl border border-slate-200 bg-white">
                <table className="w-full min-w-[610px] text-left text-xs tabular-nums">
                  <thead>
                    <tr className="border-b border-slate-200 bg-slate-100/80 text-slate-600">
                      <th className="px-3 py-2.5">交易簿／債券組合</th>
                      {pnlPeriods.map(([key, label]) => (
                        <th key={key} className="px-3 py-2.5 text-right">
                          {label}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {report.rows.map((row) => (
                      <tr
                        key={row.id}
                        className="border-b border-slate-100 last:border-0 hover:bg-cyan-50/40"
                      >
                        <td className="px-3 py-2.5">
                          <p className="mb-0.5 font-semibold wrap-anywhere">
                            {row.label}
                          </p>
                          <p className="text-slate-500">
                            {row.source_file} · {row.source_ref}
                          </p>
                        </td>
                        {pnlPeriods.map(([key]) => (
                          <td
                            key={key}
                            className={`whitespace-nowrap px-3 py-2.5 text-right align-top font-medium ${pnlTone(row[key])}`}
                          >
                            {money(row[key])}
                            {key === 'week' && (
                              <p className="mt-0.5 font-normal text-slate-500">
                                {row.week_available}/{report.week_dates.length}{' '}
                                份日報有資料
                              </p>
                            )}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {report.source === 'bonds' && (
                <details>
                  <summary className="w-fit cursor-pointer text-sm font-medium text-cyan-800">
                    查看債券損益組成
                  </summary>
                  <div className="mt-2 grid gap-3 lg:grid-cols-2">
                    {report.rows
                      .filter((row) => row.components)
                      .map((row) => (
                        <div
                          key={row.id}
                          className="min-w-0 overflow-x-auto rounded-xl border border-slate-200 bg-white p-3"
                        >
                          <p className="text-sm font-medium">
                            {row.label} · {report.currency}
                          </p>
                          <table className="mt-2 w-full whitespace-nowrap text-xs tabular-nums">
                            <thead>
                              <tr>
                                <th className="p-1 text-left">項目</th>
                                {pnlPeriods
                                  .filter(([key]) => key !== 'week')
                                  .map(([key, label]) => (
                                    <th className="p-1 text-right" key={key}>
                                      {label}
                                    </th>
                                  ))}
                              </tr>
                            </thead>
                            <tbody>
                              {row.components?.map((component) => (
                                <tr key={component.label}>
                                  <td className="p-1">{component.label}</td>
                                  {(['day', 'month', 'year'] as const).map(
                                    (key) => (
                                      <td
                                        className={`p-1 text-right ${pnlTone(component[key])}`}
                                        key={key}
                                      >
                                        {money(component[key])}
                                      </td>
                                    ),
                                  )}
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      ))}
                  </div>
                </details>
              )}
            </section>
          ))}
          {data.holdings && (
            <FolderHoldings key={data.holdings.file} data={data.holdings} />
          )}
        </>
      )}
    </section>
  );
}
