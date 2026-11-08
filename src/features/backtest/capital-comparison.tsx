import type { CapitalResult, CapitalScenario } from './backtest-types';
import { money } from './capital-results';

const peakCapital = (scenario: CapitalScenario) =>
  Math.max(
    0,
    ...(scenario.trades ?? []).map((trade) => trade.invested_capital),
  );

export function CapitalComparison({ capital }: { capital: CapitalResult }) {
  const baseline = capital.without_additions;
  if (baseline?.status !== 'ok')
    return (
      <p className="text-sm text-amber-800">
        服務尚未提供無加碼比較，請重新啟動工作台並重跑本金模擬。
      </p>
    );
  return (
    <section
      className="space-y-3 rounded-xl border p-3"
      aria-label="加碼與無加碼比較"
    >
      <h3 className="font-semibold">有加碼／無加碼損益比較</h3>
      <p className="text-xs text-muted-foreground">
        相同初始本金、策略、行情、原因有效期、成本與 bp
        停損；無加碼情境只投入初始本金。兩種情境各自判斷停損與退出，差額反映投入規模、加碼成本及交易路徑變化。
      </p>
      <div className="overflow-x-auto">
        <table
          className="w-full whitespace-nowrap text-left text-xs"
          aria-label="加碼情境比較表"
        >
          <thead>
            <tr>
              {[
                '情境',
                '淨損益（本金幣別）',
                '最大回撤（本金幣別）',
                '最高實際投入本金',
                '實際加碼次數',
                '已平倉／未平倉',
              ].map((label) => (
                <th key={label} className="p-2">
                  {label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {(
              [
                ['有加碼設定', capital],
                ['無加碼', baseline],
              ] as const
            ).map(([label, scenario]) => (
              <tr key={label} className="border-t">
                <th className="p-2 font-medium">{label}</th>
                <td className="p-2 tabular-nums">
                  {money(scenario.net_pnl ?? 0)}
                </td>
                <td className="p-2 tabular-nums">
                  {money(scenario.max_drawdown ?? 0)}
                </td>
                <td className="p-2 tabular-nums">
                  {money(peakCapital(scenario))}
                </td>
                <td className="p-2 tabular-nums">{scenario.add_count ?? 0}</td>
                <td className="p-2 tabular-nums">
                  {scenario.trades?.filter((trade) => trade.status === 'closed')
                    .length ?? 0}
                  ／
                  {scenario.trades?.filter((trade) => trade.status === 'open')
                    .length ?? 0}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="text-xs text-muted-foreground">
        損益差額 = 有加碼設定 −
        無加碼；正值表示加碼後多賺／少虧，負值表示少賺／多虧。未實際觸發加碼時，兩種結果相同。
      </p>
    </section>
  );
}
