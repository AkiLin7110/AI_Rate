import { button, input } from '@/shared/workspace-helpers';
import type { RecordData, TradingTarget } from '../workspace/workspace-types';

export function PositionList({
  rows,
  deletedRows,
  status,
  sourceId,
  onStatus,
  onClearSource,
  onEdit,
  onClose,
  onDelete,
  onRestore,
  onNavigateTrade,
  busy,
}: {
  rows: RecordData[];
  deletedRows: RecordData[];
  status: string;
  sourceId?: string;
  onStatus: (status: string) => void;
  onClearSource: () => void;
  onEdit: (row: RecordData) => void;
  onClose: (row: RecordData) => void;
  onDelete: (row: RecordData) => void;
  onRestore: (row: RecordData) => void;
  onNavigateTrade?: (target: TradingTarget) => void;
  busy: boolean;
}) {
  const linked = sourceId
    ? rows.filter((row) => row.linked_trade_sheet_id === sourceId)
    : rows;
  const deleted = sourceId
    ? deletedRows.filter((row) => row.linked_trade_sheet_id === sourceId)
    : deletedRows;
  const visible =
    status === 'deleted'
      ? deleted
      : linked.filter(
          (row) =>
            status === 'all' ||
            (status === 'closed'
              ? row.status === 'closed'
              : row.status !== 'closed'),
        );
  return (
    <section aria-label="持倉清單" className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm">
          持倉 {linked.filter((row) => row.status !== 'closed').length} 筆 ·
          已關閉 {linked.filter((row) => row.status === 'closed').length} 筆 ·
          已刪除 {deleted.length} 筆
        </p>
        <label className="text-sm">
          顯示部位狀態
          <select
            aria-label="顯示部位狀態"
            className={input}
            value={status}
            onChange={(e) => onStatus(e.target.value)}
          >
            <option value="active">持倉中</option>
            <option value="closed">已關閉</option>
            <option value="all">全部</option>
            <option value="deleted">已刪除</option>
          </select>
        </label>
      </div>
      {sourceId && (
        <div className="rounded border border-cyan-200 bg-cyan-50 p-3 text-sm">
          正在查看來源交易計畫的部位。
          <button className={button} onClick={onClearSource}>
            顯示所有來源
          </button>
        </div>
      )}
      <p className="text-xs text-slate-500">
        價差損益試算：以成交與平倉利率及整筆部位 DV01 線性估算，未含成本與
        carry；需填平倉利率並設定利率
        DV01。此處試算不自動寫入日、週、月、年損益。
      </p>
      <div className="overflow-x-auto rounded-lg border">
        <table className="w-full whitespace-nowrap text-left text-sm">
          <caption className="sr-only">
            實際持倉與成交資料；不含即時估值
          </caption>
          <thead className="bg-slate-50 text-slate-600">
            <tr>
              {[
                '商品／天期',
                '交易簿／日期',
                '國家／幣別',
                '方向',
                '實際數量',
                '實際本金',
                '成交價格／利率',
                '平倉利率',
                '價差損益試算',
                '狀態／來源',
                '操作',
              ].map((label) => (
                <th key={label} scope="col" className="p-3">
                  {label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {visible.map((row) => (
              <tr key={row.id} className="border-t">
                <td className="p-3 font-semibold">
                  {row.ticker}
                  <span className="block text-xs font-normal text-slate-500">
                    {row.asset_class} · {row.tenor_bucket || '—'}
                  </span>
                </td>
                <td className="p-3">
                  {row.book}
                  <span className="block text-xs text-slate-500">
                    {row.trade_date || '—'}
                  </span>
                </td>
                <td className="p-3">
                  {row.country}／{row.currency}
                </td>
                <td className="p-3">
                  {Number(row.direction) === -1
                    ? 'Short／Pay'
                    : 'Long／Receive'}
                </td>
                <td className="p-3">{row.quantity ?? '—'}</td>
                <td className="p-3">{row.notional ?? '—'}</td>
                <td className="p-3">
                  {row.entry_price ?? '—'}
                  {row.bbg_model === 'yield_dv01' ? '%' : ''}
                </td>
                <td className="p-3">
                  {row.exit_rate == null ? '—' : `${row.exit_rate}%`}
                </td>
                <td className="p-3">
                  {row.rate_pnl_estimate ? (
                    <>
                      <span
                        className={
                          row.rate_pnl_estimate.gross_pnl < 0
                            ? 'text-red-700'
                            : 'text-emerald-700'
                        }
                      >
                        {row.rate_pnl_estimate.gross_pnl.toLocaleString(
                          'en-US',
                          {
                            minimumFractionDigits: 2,
                            maximumFractionDigits: 2,
                          },
                        )}{' '}
                        {row.rate_pnl_estimate.currency}
                      </span>
                      <span className="block text-xs text-slate-500">
                        利率變動 {row.rate_pnl_estimate.move_bp > 0 ? '+' : ''}
                        {row.rate_pnl_estimate.move_bp} bp · DV01{' '}
                        {row.rate_pnl_estimate.dv01.toLocaleString('en-US')}/bp
                      </span>
                    </>
                  ) : (
                    '—'
                  )}
                </td>
                <td className="p-3">
                  {row.deleted_at
                    ? '已刪除'
                    : row.status === 'closed'
                      ? '已關閉'
                      : '持倉中'}
                  <span className="block text-xs text-slate-500">
                    {row.record_source === 'user_input'
                      ? '使用者輸入'
                      : '舊紀錄／來源待確認'}
                  </span>
                  {row.linked_trade_sheet_id && onNavigateTrade && (
                    <button
                      className="text-xs text-cyan-800 underline"
                      onClick={() =>
                        onNavigateTrade({
                          view: 'trades',
                          tradeSheetId: row.linked_trade_sheet_id!,
                        })
                      }
                    >
                      查看原始交易計畫
                    </button>
                  )}
                </td>
                <td className="p-3">
                  <div className="flex gap-2">
                    {row.deleted_at ? (
                      <button
                        className={button}
                        disabled={busy}
                        onClick={() => onRestore(row)}
                      >
                        復原部位
                      </button>
                    ) : (
                      <>
                        <button
                          className={button}
                          disabled={busy}
                          onClick={() => onEdit(row)}
                        >
                          編輯部位
                        </button>
                        {row.has_executions && (
                          <span className="max-w-32 whitespace-normal text-xs text-slate-500">
                            平倉請至組合的逐批成交登錄
                          </span>
                        )}
                        {row.status !== 'closed' && !row.has_executions && (
                          <button
                            className={button}
                            disabled={busy}
                            onClick={() => onClose(row)}
                          >
                            關閉部位
                          </button>
                        )}
                        <button
                          className={`${button} text-red-700`}
                          disabled={busy}
                          onClick={() => onDelete(row)}
                        >
                          刪除部位
                        </button>
                      </>
                    )}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {!visible.length && (
          <p className="p-6 text-center text-sm text-slate-500">
            此範圍尚無部位。可新增、匯入，或從 Trade Sheet 確認成交後建立。
          </p>
        )}
      </div>
    </section>
  );
}
