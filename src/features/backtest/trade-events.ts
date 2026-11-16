import type { BacktestResult, CapitalResult } from './backtest-types';
import { moveUnitLabel } from './normal-level-panel';

export const capitalExitLabels = {
  stop_loss: 'bp 停損',
  thesis_expired: '原因判斷到期',
  holding_period: '持有期結束',
  end_of_data: '期末持倉評價',
};
export const tradeEventLabels = {
  signal: '訊號',
  entry: '進場',
  add: '加碼',
  exit: '出場',
  stop: '停損出場',
};
export type TradeEvent = {
  id: string;
  date: string;
  kind: keyof typeof tradeEventLabels;
  direction: number;
  capital?: number;
  exitReason?: string;
};

export function tradeEvents(
  result: BacktestResult,
  capital?: CapitalResult,
): TradeEvent[] {
  const events: TradeEvent[] = [];
  if (capital) {
    for (const [index, trade] of (capital.trades ?? []).entries()) {
      for (const [batch, tranche] of trade.tranches.entries()) {
        const id = `${index}:${batch}`;
        events.push(
          {
            id: `${id}:signal`,
            date: tranche.signal_date,
            kind: 'signal',
            direction: trade.direction,
          },
          {
            id: `${id}:entry`,
            date: tranche.date,
            kind: batch ? 'add' : 'entry',
            direction: trade.direction,
            capital: tranche.capital,
          },
        );
      }
      if (trade.status === 'closed' && trade.exit_reason !== 'end_of_data')
        events.push({
          id: `${index}:exit`,
          date: trade.mark_date,
          kind: trade.exit_reason === 'stop_loss' ? 'stop' : 'exit',
          direction: trade.direction,
          exitReason:
            trade.exit_reason === 'stop_loss'
              ? `${result.instrument ? moveUnitLabel(result.instrument) : 'bp'} 停損`
              : capitalExitLabels[trade.exit_reason],
        });
    }
  } else {
    for (const [index, trade] of result.trades.entries()) {
      events.push(
        {
          id: `${index}:signal`,
          date: trade.signal_date,
          kind: 'signal',
          direction: trade.direction,
        },
        {
          id: `${index}:entry`,
          date: trade.entry_date,
          kind: 'entry',
          direction: trade.direction,
        },
      );
      if (trade.status === 'closed')
        events.push({
          id: `${index}:exit`,
          date: trade.mark_date,
          kind: 'exit',
          direction: trade.direction,
          exitReason: '持有期結束',
        });
    }
  }
  return events.sort((a, b) => a.date.localeCompare(b.date));
}

export function chartWithEvents(
  points: { date: string; value: number }[],
  events: TradeEvent[],
  comparison: { date: string; value: number }[] = [],
) {
  const baseline = new Map(
    comparison
      .filter((point) => Number.isFinite(point.value))
      .map((point) => [point.date, point.value]),
  );
  const byDate = new Map<string, TradeEvent[]>();
  for (const event of events) {
    const group = byDate.get(event.date) ?? [];
    group.push(event);
    byDate.set(event.date, group);
  }
  return points
    .filter((point) => Number.isFinite(point.value))
    .map((point) => ({
      ...point,
      withoutAdditions: baseline.get(point.date) ?? null,
      events: byDate.get(point.date) ?? [],
    }));
}
