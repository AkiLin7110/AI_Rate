import { useState } from 'react';
import { button, input } from '@/shared/workspace-helpers';

type Trade = {
  id: string;
  trade_number: string;
  book: string;
  label: string;
  product: string;
  currency: string;
  maturity: string | null;
  state: string;
  reason: string;
  source_ref: string;
};
type Bond = {
  label: string;
  currency: string;
  size: number | null;
  size_label: string | null;
  bpv_usd: number | null;
  state: string;
  source_ref: string;
};
export type LedgerHoldingsData = {
  file: string;
  report_date: string;
  murex: {
    available: boolean;
    message?: string;
    held_count?: number;
    review_count?: number;
    dead_count?: number;
    unknown_count?: number;
    products?: { label: string; count: number }[];
    items: Trade[];
  };
  bonds: {
    available: boolean;
    held_count: number;
    flat_count: number;
    unknown_count: number;
    items: Bond[];
  };
};
const number = (value: number | null) =>
  value == null
    ? '原表未提供'
    : value.toLocaleString('zh-TW', { maximumFractionDigits: 4 });

export function FolderHoldings({ data }: { data: LedgerHoldingsData }) {
  const [state, setState] = useState('held');
  const [book, setBook] = useState('');
  const [product, setProduct] = useState('');
  const [page, setPage] = useState(0);
  const murex = data.murex;
  const filtered = murex.items.filter(
    (trade) =>
      trade.state === state &&
      (!book || trade.book === book) &&
      (!product || trade.product === product),
  );
  const lastPage = Math.max(0, Math.ceil(filtered.length / 12) - 1);
  const currentPage = Math.min(page, lastPage);
  return (
    <section
      aria-label="帳本持倉"
      className="min-w-0 space-y-4 rounded-2xl bg-slate-50 p-3 sm:p-4"
    >
      <div>
        <h4 className="font-semibold">目前持有部位（帳本辨識）</h4>
        <p className="break-all text-xs text-slate-500">
          截至報表日 {data.report_date} · {data.file}
        </p>
        <p className="mt-1 text-xs text-slate-600">
          Murex 依 LIVE 狀態與到期日辨識；已過到期日、日期缺漏或重複的 LIVE
          另列待核對。
          每筆為交易紀錄，尚未做多空互抵；原表未提供方向、本金或口數，無法據此確認淨部位。
        </p>
      </div>
      <div className="grid gap-2 sm:grid-cols-3">
        <article
          aria-label="Murex 持有筆數"
          className="rounded-xl border border-slate-200 bg-white p-3 shadow-xs"
        >
          <p className="text-xs text-slate-500">Murex 未到期／到期當日 LIVE</p>
          <p className="mt-1 text-xl font-semibold">
            {murex.available ? `${murex.held_count} 筆` : '無法辨識'}
          </p>
        </article>
        <article
          aria-label="Murex 待核對筆數"
          className="rounded-xl border border-slate-200 bg-white p-3 shadow-xs"
        >
          <p className="text-xs text-slate-500">Murex 待核對交易</p>
          <p className="mt-1 text-xl font-semibold">
            {murex.available
              ? `${(murex.review_count ?? 0) + (murex.unknown_count ?? 0)} 筆`
              : '無法辨識'}
          </p>
        </article>
        <article
          aria-label="債券持有組合數"
          className="rounded-xl border border-slate-200 bg-white p-3 shadow-xs"
        >
          <p className="text-xs text-slate-500">債券非零規模／BPV 組合</p>
          <p className="mt-1 text-xl font-semibold">
            {data.bonds.available ? `${data.bonds.held_count} 組` : '無法辨識'}
          </p>
        </article>
      </div>
      <h5 className="text-sm font-semibold">Murex 交易持倉</h5>
      {!murex.available ? (
        <p className="text-sm text-slate-500">{murex.message}</p>
      ) : (
        <>
          <p className="text-xs text-slate-500">
            {murex.products
              ?.map((item) => `${item.label} ${item.count} 筆`)
              .join(' · ') || '沒有可確認的 LIVE 交易'}
            {' · '}DEAD {murex.dead_count} 筆已排除
            {!!murex.unknown_count &&
              ` · 另有 ${murex.unknown_count} 筆狀態無法辨識`}
          </p>
          <div className="grid gap-3 md:grid-cols-3">
            <label className="min-w-0 text-xs font-medium text-slate-600">
              持倉範圍
              <select
                aria-label="帳本持倉範圍"
                className={`${input} bg-white!`}
                value={state}
                onChange={(event) => {
                  setState(event.target.value);
                  setPage(0);
                }}
              >
                <option value="held">目前持有（{murex.held_count}）</option>
                <option value="review">待核對（{murex.review_count}）</option>
                <option value="unclassified">
                  其他狀態待核對（{murex.unknown_count}）
                </option>
              </select>
            </label>
            <label className="min-w-0 text-xs font-medium text-slate-600">
              交易簿
              <select
                aria-label="帳本持倉交易簿"
                className={`${input} bg-white!`}
                value={book}
                onChange={(event) => {
                  setBook(event.target.value);
                  setPage(0);
                }}
              >
                <option value="">全部交易簿</option>
                {[...new Set(murex.items.map((trade) => trade.book))]
                  .sort()
                  .map((value) => (
                    <option key={value}>{value}</option>
                  ))}
              </select>
            </label>
            <label className="min-w-0 text-xs font-medium text-slate-600">
              商品類別
              <select
                aria-label="帳本持倉商品類別"
                className={`${input} bg-white!`}
                value={product}
                onChange={(event) => {
                  setProduct(event.target.value);
                  setPage(0);
                }}
              >
                <option value="">全部商品</option>
                {[...new Set(murex.items.map((trade) => trade.product))]
                  .sort()
                  .map((value) => (
                    <option key={value}>{value}</option>
                  ))}
              </select>
            </label>
          </div>
          <div className="max-w-full overflow-x-auto rounded-xl border border-slate-200 bg-white">
            <table
              aria-label="Murex 帳本持倉明細"
              className="w-full min-w-[740px] text-left text-xs"
            >
              <thead>
                <tr className="border-b border-slate-200 bg-slate-100/80 text-slate-600">
                  {[
                    '商品／類別',
                    '交易簿／交易編號',
                    '幣別',
                    '到期日／辨識狀態',
                    '原表位置',
                  ].map((label) => (
                    <th className="px-3 py-2" key={label}>
                      {label}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {filtered
                  .slice(currentPage * 12, (currentPage + 1) * 12)
                  .map((trade) => (
                    <tr
                      key={trade.id}
                      className="border-b border-slate-100 last:border-0 hover:bg-cyan-50/40"
                    >
                      <td className="px-3 py-2">
                        <p className="font-semibold">{trade.label}</p>
                        <p className="text-slate-500">{trade.product}</p>
                      </td>
                      <td className="px-3 py-2">
                        <p>{trade.book}</p>
                        <p className="text-slate-500">{trade.trade_number}</p>
                      </td>
                      <td className="px-3 py-2">{trade.currency}</td>
                      <td className="px-3 py-2">
                        <p>{trade.maturity ?? '日期未提供'}</p>
                        <p
                          className={
                            trade.state !== 'held'
                              ? 'text-amber-800'
                              : 'text-slate-500'
                          }
                        >
                          {trade.reason}
                        </p>
                      </td>
                      <td className="px-3 py-2">{trade.source_ref}</td>
                    </tr>
                  ))}
              </tbody>
            </table>
          </div>
          {!filtered.length && (
            <p className="text-sm text-slate-500">此篩選沒有交易紀錄。</p>
          )}
          <div className="flex flex-wrap items-center justify-end gap-2 text-xs">
            <span>
              共 {filtered.length} 筆 · 第 {currentPage + 1}/{lastPage + 1} 頁
            </span>
            <button
              className={button}
              disabled={!currentPage}
              onClick={() => setPage(currentPage - 1)}
            >
              上一頁持倉
            </button>
            <button
              className={button}
              disabled={currentPage >= lastPage}
              onClick={() => setPage(currentPage + 1)}
            >
              下一頁持倉
            </button>
          </div>
        </>
      )}
      <h5 className="text-sm font-semibold">債券組合持倉</h5>
      <p className="text-xs text-slate-500">
        依原表規模或 BPV
        非零辨識，不以歷史損益判斷是否仍持有。未提供個別券號；規模未註明單位時沿用原值，BPV
        使用原表 USD 數值。
      </p>
      {!data.bonds.available ? (
        <p className="text-sm text-slate-500">
          債券表日期不符或沒有可用資料，無法確認持倉。
        </p>
      ) : (
        <div className="max-w-full overflow-x-auto rounded-xl border border-slate-200 bg-white">
          <table
            aria-label="債券帳本持倉明細"
            className="w-full min-w-[600px] text-left text-xs [&_th:nth-child(3)]:text-right [&_th:nth-child(4)]:text-right"
          >
            <thead>
              <tr className="border-b border-slate-200 bg-slate-100/80 text-slate-600">
                {[
                  '債券組合',
                  '持倉辨識',
                  '規模（原表）',
                  'BPV（USD）',
                  '原表位置',
                ].map((label) => (
                  <th className="px-3 py-2" key={label}>
                    {label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.bonds.items.map((bond) => (
                <tr
                  key={bond.currency}
                  className="border-b border-slate-100 last:border-0 hover:bg-cyan-50/40"
                >
                  <td className="px-3 py-2 font-semibold">{bond.label}</td>
                  <td className="px-3 py-2">
                    {bond.state === 'held'
                      ? '有持倉訊號'
                      : bond.state === 'flat'
                        ? '規模與 BPV 皆為 0'
                        : '資料不足，待核對'}
                  </td>
                  <td className="px-3 py-2 text-right align-top tabular-nums">
                    <p>{number(bond.size)}</p>
                    <p className="text-slate-500">
                      {bond.size_label || '單位未註明'}
                    </p>
                  </td>
                  <td className="px-3 py-2 text-right align-top tabular-nums">
                    {number(bond.bpv_usd)}
                  </td>
                  <td className="px-3 py-2">{bond.source_ref}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
