import { useEffect, useState } from 'react';
import { RefreshCw } from 'lucide-react';
import { apiRequest, errorMessage } from '@/shared/api-client';
import type { ManualLeg } from '../workspace/workspace-types';
import { horizons, shorter, type CurveRow } from '../desk/carry-model';
import { taipeiDate } from './position-pnl-types';
import {
  editTradeLeg,
  planHorizon,
  tradeCarryPreview,
} from './trade-carry-model';

const format = (n?: number | null, digits = 2, signed = true) =>
  n == null || !Number.isFinite(n)
    ? '—'
    : n.toLocaleString('en-US', {
        minimumFractionDigits: digits,
        maximumFractionDigits: digits,
        signDisplay: signed ? 'exceptZero' : 'auto',
      });
const color = (n?: number | null) =>
  !n ? 'text-slate-700' : n > 0 ? 'text-emerald-700' : 'text-rose-700';
type Props = {
  api: string;
  legs: ManualLeg[];
  holdingPeriod?: string;
  execution?: boolean;
  onChange: (legs: ManualLeg[]) => void;
};

function useDailyCurves(api: string, enabled: boolean) {
  const [version, reload] = useState(0);
  const [state, setState] = useState<{
    rows: CurveRow[] | null;
    error: string;
  }>({ rows: null, error: '' });
  useEffect(() => {
    if (!enabled) return;
    const ctrl = new AbortController();
    void apiRequest<{ items: CurveRow[] }>(
      api,
      '/desk/curves',
      undefined,
      'GET',
      { signal: ctrl.signal },
    )
      .then((data) => {
        if (!Array.isArray(data.items)) throw new Error('無法讀取曲線節點');
        if (!ctrl.signal.aborted) setState({ rows: data.items, error: '' });
      })
      .catch((e) => {
        if (!ctrl.signal.aborted)
          setState({ rows: null, error: errorMessage(e) });
      });
    return () => ctrl.abort();
  }, [api, version, enabled]);
  return {
    ...state,
    refresh: () => {
      setState({ rows: null, error: '' });
      reload((v) => v + 1);
    },
  };
}

type Preview = ReturnType<typeof tradeCarryPreview>;
type Item = NonNullable<Preview['previews'][number]>;
function LegInputs({
  raw,
  index,
  item,
  manual,
  base,
  change,
}: {
  raw: ManualLeg;
  index: number;
  item: Item;
  manual: boolean;
  base?: string;
  change: (field: string, value: string) => void;
}) {
  const { leg, asset, quote, ccy, missing, rolls, solo, scaled } = item;
  const cash = asset === 'cash';
  const prefix = '第' + (index + 1) + '腿';
  const direction = leg.direction
    ? leg.direction === 1
      ? cash
        ? '做多'
        : '收固定'
      : cash
        ? '放空'
        : '付固定'
    : '方向待填';
  // Keep optional scenario fields out of native validation of the trade form.
  const field = (key: string, label: string, value?: string) => (
    <label className="desk-label">
      <span>{label}</span>
      <input
        type="text"
        inputMode="decimal"
        className="desk-input w-full"
        aria-label={prefix + ' ' + label}
        value={value ?? raw[key] ?? ''}
        placeholder="待填"
        autoComplete="off"
        onKeyDown={(e) => {
          if (e.key === 'Enter') e.preventDefault();
        }}
        onChange={(e) => change(key, e.target.value)}
      />
    </label>
  );
  const basis = (key: string, label: string, n: number) => (
    <label className="desk-label">
      {label}
      <select
        aria-label={prefix + ' ' + label}
        className="desk-input"
        value={n}
        onChange={(e) => change(key, e.target.value)}
      >
        <option value="360">ACT/360</option>
        <option value="365">ACT/365</option>
      </select>
    </label>
  );
  return (
    <section className="min-w-0 space-y-2.5 rounded-lg border border-slate-200 bg-white p-3">
      <div className="flex flex-wrap items-baseline justify-between gap-x-2 gap-y-1 text-xs text-slate-600">
        <strong className="text-sm text-slate-900">
          {prefix} · {leg.country} {leg.years}Y{' '}
          {item.isFuture ? '期貨' : cash ? '公債' : 'IRS／OIS'} · {direction} ·{' '}
          {ccy}
        </strong>
        {raw.ticker && (
          <span className="[overflow-wrap:anywhere]">{raw.ticker}</span>
        )}
      </div>
      <div className="flex flex-wrap items-center justify-between gap-1 text-xs text-slate-600">
        <span>
          {quote ? (
            <>
              {shorter(leg.years)}Y {format(quote.shortRate, 4, false)}% →{' '}
              {leg.years}Y {format(quote.rate, 4, false)}%
            </>
          ) : (
            '等待曲線節點'
          )}
          {solo && ' · 單腿 ' + solo.date}
        </span>
        <span>方向調整後騎乘（bp）</span>
      </div>
      <div className="grid grid-cols-2 gap-1 sm:grid-cols-4">
        {horizons.map((h, i) => (
          <div
            className="flex min-w-0 flex-wrap items-baseline justify-between gap-1 rounded bg-slate-50 px-2 py-1.5 text-xs text-slate-500"
            key={h}
          >
            {h}
            <strong className={'text-sm ' + color(rolls[i])}>
              {format(rolls[i])}
            </strong>
          </div>
        ))}
      </div>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
        {field('carry_dv01', '整腿 DV01', scaled ? leg.dv01 : undefined)}
        {field('carry_funding', cash ? 'Repo 年率 %' : '平均浮息年率 %')}
        {field('carry_cost', '來回成本 bp')}
        {cash && field('carry_coupon', '年票息 %')}
        {cash && field('carry_price', '每百元全價')}
        {base &&
          base !== ccy &&
          field('carry_fx', '1 ' + ccy + ' 折合 ' + base)}
        {manual && field('carry_rate', '起始利率 %')}
        {manual && field('carry_short_rate', '短端利率 %')}
      </div>
      <div className="text-xs leading-5 text-slate-600">
        {item.isFuture
          ? '按同國、同天期公債現券試算。請填等值本金與現券參數，期貨口數及進場價不會代入。'
          : cash
            ? '請核對每百元含息全價，進場價格不會自動套用。'
            : leg.coupon
              ? '固定端採進場利率 ' + leg.coupon + '%。'
              : '進場利率空白，固定端採同天期曲線平價。'}
        {scaled && (
          <span className="block font-semibold text-cyan-800">
            DV01 已按本金比例換算，請核對或直接修改。
          </span>
        )}
        {!!missing.length && (
          <span className="block text-amber-800">
            請補齊或核對{missing.join('、')}。
          </span>
        )}
      </div>
      <details className="text-xs text-slate-600">
        <summary className="cursor-pointer">
          計息基準 · ACT/{leg.fixedBasis}、ACT/{leg.fundingBasis}
        </summary>
        <div className="mt-2 grid grid-cols-2 gap-2">
          {basis('carry_fixed_basis', cash ? '票息' : '固定端', leg.fixedBasis)}
          {basis(
            'carry_funding_basis',
            cash ? '融資' : '浮動端',
            leg.fundingBasis,
          )}
        </div>
      </details>
    </section>
  );
}

function Totals({
  preview,
  holdingPeriod,
}: {
  preview: Preview;
  holdingPeriod?: string;
}) {
  const { results, base } = preview;
  const chosen = planHorizon(holdingPeriod);
  const point = results.find((r) => r.horizon === chosen)?.value;
  const first = results[0].value;
  return (
    <div className="min-w-0 space-y-2">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <strong className="text-sm">組合試算{base && ' · ' + base}</strong>
        {point && (
          <span className="text-sm font-semibold">
            {chosen} 預計淨收益{' '}
            <span className={color(point.net)}>
              {format(point.net)} {base}
            </span>
          </span>
        )}
      </div>
      <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
        <table
          className="desk-table [&_td:not(:first-child)]:text-right [&_th:not(:first-child)]:text-right"
          aria-label="持有期試算"
        >
          <thead>
            <tr>
              <th>持有期</th>
              <th>Carry</th>
              <th>Roll-down</th>
              <th>來回成本</th>
              <th>淨收益</th>
              <th>損平變動（bp）</th>
            </tr>
          </thead>
          <tbody>
            {results.map(({ horizon, days, value: v }) => (
              <tr
                key={horizon}
                className={horizon === chosen ? 'bg-cyan-50 font-semibold' : ''}
              >
                <td>
                  {horizon} · {days} 天
                </td>
                <td>{format(v?.carry)}</td>
                <td>{format(v?.roll)}</td>
                <td>{format(v?.cost, 2, false)}</td>
                <td className={'font-semibold ' + color(v?.net)}>
                  {format(v?.net)}
                </td>
                <td>{format(v?.breakeven)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="text-xs leading-5 text-slate-600">
        {first ? (
          <>
            {first.spread
              ? '損平採第 2 腿減第 1 腿利差，兩腿等幅反向移動，正值為擴大、負值為收窄。'
              : '損平採全部利率平行移動，正值為上升、負值為下降。'}
            {first.breakeven == null && '此情境淨敏感度為零，無單一損平點。'}{' '}
            利率平行上移 1 bp，組合損益變動 {format(first.parallel)} {base}。
          </>
        ) : (
          '各腿資料及同日曲線齊備後才計算整組淨收益。缺值以「—」顯示。'
        )}
        假設曲線不變，以整腿 DV01 線性試算，未計凸性、匯兌及避險損益。
        {preview.previews.some((item) => item?.isFuture) &&
          '期貨採公債現券估算，未計期貨基差與轉倉損益。'}
      </p>
    </div>
  );
}

export function TradeCarry({
  api,
  legs,
  holdingPeriod,
  execution = false,
  onChange,
}: Props) {
  const daily = legs.length > 0 && legs[0].carry_mode !== 'manual';
  const { rows, error, refresh } = useDailyCurves(api, daily);
  const today = taipeiDate();
  const preview = tradeCarryPreview(legs, rows, today, execution);
  const { manual, aligned, cutoff, dateOk, previews, base } = preview;
  const change = (i: number, field: string, value: string) =>
    onChange(editTradeLeg(legs, i, field, value));
  return (
    <section
      className="desk-view rounded-xl border border-cyan-200 bg-cyan-50/40 p-3 sm:p-4"
      aria-label="開倉前 Carry & Roll-down"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="font-semibold">開倉前 Carry &amp; Roll-down</h3>
          <p className="text-xs leading-5 text-slate-600">
            {execution
              ? '依實際成交欄位試算，調整不回寫原計畫。'
              : '試算假設隨計畫保存，不會建立部位。'}
          </p>
        </div>
        {!!legs.length && (
          <div className="flex flex-wrap gap-2">
            <select
              className="desk-input"
              aria-label="試算曲線來源"
              value={manual ? 'manual' : 'daily'}
              onChange={(e) => change(0, 'carry_mode', e.target.value)}
            >
              <option value="daily">Bloomberg 已存日線</option>
              <option value="manual">手填曲線</option>
            </select>
            {daily && (
              <button
                type="button"
                className="desk-button"
                disabled={!rows && !error}
                onClick={refresh}
              >
                <RefreshCw size={14} />
                重讀曲線
              </button>
            )}
          </div>
        )}
      </div>
      {!legs.length ? (
        <p className="text-sm text-slate-600">
          新增公債、期貨或 IRS／OIS
          交易腿後，可先看各期騎乘，再補齊成本試算淨收益。
        </p>
      ) : (
        <>
          <div className="text-xs leading-5 text-slate-600">
            {dateOk ? (
              <>
                試算起日 {cutoff}
                {execution && ' · 依最早交易日，最晚採台北今日'} ·{' '}
                {!previews.some(Boolean) ? (
                  '請先核對下方交易腿。'
                ) : manual ? (
                  '各腿採手填利率，請使用同日曲線。'
                ) : aligned ? (
                  <>
                    共同報價日 {aligned.date}
                    {aligned.stale && (
                      <strong className="text-amber-800">
                        {' '}
                        · 報價已超過 7 天，請核對。
                      </strong>
                    )}
                  </>
                ) : error ? (
                  <span className="text-amber-800">
                    {error} 可改用手填曲線。
                  </span>
                ) : !rows ? (
                  '讀取曲線中…'
                ) : (
                  <span className="text-amber-800">
                    未找到完整同日曲線，可改用手填曲線。1Y 需補 0.25Y 短端。
                  </span>
                )}
              </>
            ) : (
              '請先核對各腿交易日期。'
            )}{' '}
            DV01 採整腿原幣金額／bp，本金變動時按比例換算。
          </div>
          <div
            className={
              'grid min-w-0 items-start gap-3 ' +
              (legs.length > 1 ? 'xl:grid-cols-2' : '')
            }
          >
            {previews.map((item, i) =>
              item ? (
                <LegInputs
                  key={i}
                  index={i}
                  item={item}
                  base={base}
                  manual={manual}
                  raw={legs[i]}
                  change={(field, value) => change(i, field, value)}
                />
              ) : (
                <p
                  key={i}
                  className="rounded-lg bg-amber-50 p-3 text-sm text-amber-900"
                >
                  第{i + 1}
                  腿無法對應試算曲線。請核對國家、商品（bond、cash、future、IRS、OIS）、對應幣別及
                  1、2、3、5、7、10、20、30Y 天期。
                </p>
              ),
            )}
          </div>
          <Totals preview={preview} holdingPeriod={holdingPeriod} />
        </>
      )}
    </section>
  );
}
