import type { BacktestInstrument, CapitalResult } from './backtest-types';
import { levelLabel, moveUnitLabel } from './normal-level-panel';
import { capitalExitLabels } from './trade-events';

export const money = (value: number) =>
  value.toLocaleString('zh-TW', { maximumFractionDigits: 2 });
export const moneyDifference = (value: number) =>
  `${value > 0 ? '+' : ''}${money(value)}`;

export function CapitalMetrics({
  capital,
  extended = false,
}: {
  capital: CapitalResult;
  extended?: boolean;
}) {
  const baseline =
    capital.without_additions?.status === 'ok'
      ? capital.without_additions
      : null;
  const metrics = [
    [
      baseline ? '有加碼設定淨損益（本金幣別）' : '淨損益（本金幣別）',
      money(capital.net_pnl ?? 0),
    ],
    ...(baseline
      ? [
          ['無加碼淨損益（本金幣別）', money(baseline.net_pnl ?? 0)],
          [
            '加碼損益差額（有−無）',
            moneyDifference((capital.net_pnl ?? 0) - (baseline.net_pnl ?? 0)),
          ],
        ]
      : []),
    ['最大回撤（本金幣別）', money(capital.max_drawdown ?? 0)],
    ['模擬加碼次數', capital.add_count ?? 0],
    [
      `${capital.parameters.move_unit === 'points' ? '點數' : 'bp'} 停損次數`,
      capital.stop_count ?? 0,
    ],
    ...(extended
      ? [
          ['已實現損益（本金幣別）', money(capital.realized_pnl ?? 0)],
          [
            '已平倉／未平倉',
            `${capital.trades?.filter((t) => t.status === 'closed').length ?? 0}／${capital.trades?.filter((t) => t.status === 'open').length ?? 0}`,
          ],
        ]
      : []),
  ];
  return (
    <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
      {metrics.map(([label, value]) => (
        <div key={label} className="rounded-lg bg-slate-50 p-3">
          <p className="text-xs text-muted-foreground">{label}</p>
          <p className="mt-1 font-semibold tabular-nums">{value}</p>
        </div>
      ))}
    </div>
  );
}

export function CapitalTrades({
  capital,
  instrument,
}: {
  capital: CapitalResult;
  instrument: BacktestInstrument;
}) {
  if (!capital.trades?.length)
    return (
      <p className="text-sm text-muted-foreground">
        原因確認後的有效期間內，沒有可執行的交易。
      </p>
    );
  return (
    <div className="max-h-96 overflow-auto">
      <table
        className="w-full whitespace-nowrap text-left text-xs"
        aria-label="本金逐筆交易"
      >
        <thead className="sticky top-0 bg-slate-50">
          <tr>
            {[
              '進場／評價日',
              '累計投入本金',
              '淨損益',
              '本金報酬',
              `獲利方向變動（${moveUnitLabel(instrument)}）`,
              '狀態／退出原因',
              '分批投入明細',
            ].map((label) => (
              <th className="p-3" key={label}>
                {label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {capital.trades.map((trade) => (
            <tr key={trade.entry_date} className="border-b">
              <td className="p-3">
                {trade.entry_date}
                <span className="block text-muted-foreground">
                  {trade.mark_date}
                </span>
              </td>
              <td className="p-3 tabular-nums">
                {money(trade.invested_capital)}
                <span className="block text-muted-foreground">
                  {moveUnitLabel(instrument)} 停損對應損失{' '}
                  {money(trade.stop_budget)}（未含成本）
                </span>
              </td>
              <td className="p-3 tabular-nums">{money(trade.net_pnl)}</td>
              <td className="p-3 tabular-nums">
                {trade.return_pct.toFixed(2)}%
              </td>
              <td className="p-3 tabular-nums">{trade.move_bp.toFixed(2)}</td>
              <td className="p-3">
                {trade.exit_reason === 'stop_loss'
                  ? `${moveUnitLabel(instrument)} 停損`
                  : capitalExitLabels[trade.exit_reason]}
              </td>
              <td className="p-3">
                {trade.tranches.map((batch, index) => (
                  <p key={batch.date}>
                    {index ? '加碼' : '初始'} {batch.date} ·{' '}
                    {money(batch.capital)} ·{' '}
                    {levelLabel(instrument, batch.value)}
                  </p>
                ))}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
