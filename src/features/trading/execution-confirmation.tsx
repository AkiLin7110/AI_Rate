import type { SyntheticEvent } from 'react';
import { button, input } from '@/shared/workspace-helpers';
import type { ManualLeg, RecordData } from '../workspace/workspace-types';
import { TradeCarry } from './trade-carry';
import { editTradeLeg } from './trade-carry-model';

export function ExecutionConfirmation({
  api,
  trade,
  legs,
  busy,
  onChange,
  onConfirm,
  onCancel,
}: {
  api: string;
  trade: RecordData;
  legs: ManualLeg[];
  busy: boolean;
  onChange: (legs: ManualLeg[]) => void;
  onConfirm: (event: SyntheticEvent<HTMLFormElement>) => void;
  onCancel: () => void;
}) {
  return (
    <form
      onSubmit={onConfirm}
      aria-label="確認成交資料"
      className="mt-4 space-y-4 rounded-xl border border-cyan-200 bg-cyan-50/50 p-4"
    >
      <h3 className="font-semibold">確認成交資料 · {trade.title}</h3>
      <p className="text-sm text-slate-600">
        商品、方向與預計規模已從計畫帶入。請核對實際數量／本金並填入成交價，確認後建立部位；原交易計畫保留。此操作僅記錄成交，不會送單。
      </p>
      {legs.map((leg, i) => (
        <fieldset key={i} className="rounded-lg border bg-white p-3">
          <legend className="px-1 text-sm font-semibold">
            第{i + 1}腿 · {leg.ticker} · {leg.tenor} ·{' '}
            {Number(leg.direction) === -1 ? 'Short／Pay' : 'Long／Receive'}
          </legend>
          <p className="mb-2 text-xs text-slate-500">
            計畫進場價 {trade.manual_legs?.[i].entry_price ?? '未設定'} ·
            預計數量 {trade.manual_legs?.[i].quantity || '—'} · 預計本金{' '}
            {trade.manual_legs?.[i].notional || '—'}
          </p>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {[
              ['book', '交易簿', 'text'],
              ['trade_date', '交易日期', 'date'],
              ['entry_price', '實際成交價格／利率', 'number'],
              ['quantity', '實際數量', 'number'],
              ['notional', '實際本金', 'number'],
            ].map(([key, label, type]) => (
              <label key={key} className="text-sm">
                第{i + 1}腿 {label}
                <input
                  className={input}
                  type={type}
                  step={type === 'number' ? 'any' : undefined}
                  min={
                    key === 'quantity' || key === 'notional' ? '0' : undefined
                  }
                  required={['book', 'trade_date', 'entry_price'].includes(key)}
                  value={leg[key] ?? ''}
                  disabled={busy}
                  onChange={(e) =>
                    onChange(editTradeLeg(legs, i, key, e.target.value))
                  }
                />
              </label>
            ))}
          </div>
        </fieldset>
      ))}
      <fieldset disabled={busy} className="min-w-0">
        <TradeCarry
          api={api}
          legs={legs}
          holdingPeriod={trade.holding_period}
          execution
          onChange={onChange}
        />
      </fieldset>
      <div className="flex gap-2">
        <button className={button} disabled={busy} type="submit">
          確認成交並建立部位
        </button>
        <button
          className={button}
          disabled={busy}
          type="button"
          onClick={onCancel}
        >
          取消
        </button>
      </div>
    </form>
  );
}
