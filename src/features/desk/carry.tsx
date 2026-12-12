import { useEffect, useState } from 'react';
import { errorMessage, request } from '@/shared/api-client';
import { taipeiDate } from '../trading/position-pnl-types';
import type { RecordData } from '../workspace/workspace-types';
import {
  alignCurves,
  asNumber,
  countries,
  currency,
  editCurve,
  estimate,
  horizons,
  importLeg,
  shorter,
  tenors,
  type Asset,
  type CurveRow,
  type Leg,
  type Quote,
} from './carry-model';

const strategies = {
  cash: '公債',
  irs: 'IRS／OIS',
  curve: 'Curve 曲線',
  cross: 'Cross-market 跨市場',
};
type Strategy = keyof typeof strategies;
const fmt = (n: number, decimals = 2) =>
  n.toLocaleString('zh-TW', {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
function example(strategy: Strategy, asset: Asset): Leg[] {
  const cross = strategy === 'cross';
  const curve = strategy === 'curve';
  const a: Leg = {
    country: cross && asset === 'cash' ? 'DE' : 'US',
    years: curve ? 5 : 10,
    direction: 1,
    notional: curve ? '1800000' : '1000000',
    dv01: '800',
    price: '100',
    coupon: asset === 'cash' ? '4' : '',
    funding: '3.5',
    cost: '0.5',
    rate: '4',
    shortRate: '3.8',
    fixedBasis: asset === 'cash' ? 365 : 360,
    fundingBasis: 360,
  };
  if (!cross && !curve) return [a];
  const country = !cross ? a.country : asset === 'cash' ? 'IT' : 'UK';
  return [
    a,
    {
      ...a,
      country,
      years: 10,
      direction: -1,
      notional: '1000000',
      rate: '4.5',
      shortRate: '4.1',
      fixedBasis: country === 'UK' ? 365 : a.fixedBasis,
      fundingBasis: country === 'UK' ? 365 : 360,
    },
  ];
}

function LegFields({
  leg,
  asset,
  index,
  quote,
  manual,
  linked,
  change,
}: {
  leg: Leg;
  asset: Asset;
  index: number;
  quote?: Quote;
  manual: boolean;
  linked: boolean;
  change: (patch: Partial<Leg>) => void;
}) {
  const cash = asset === 'cash';
  const prefix = index ? 'B' : 'A';
  const ccy = currency(leg.country);
  const short = shorter(leg.years);
  const field = (name: keyof Leg, label: string, placeholder?: string) => (
    <label className="desk-label">
      {label}
      <input
        type="number"
        step="any"
        aria-label={prefix + ' ' + label}
        className="desk-input"
        placeholder={placeholder ?? '請填寫'}
        value={leg[name]}
        onChange={(e) => change({ [name]: e.target.value })}
      />
    </label>
  );
  const basis = (key: 'fixedBasis' | 'fundingBasis', label: string) => (
    <label className="desk-label">
      {label}
      <select
        className="desk-input"
        value={leg[key]}
        onChange={(e) => change({ [key]: Number(e.target.value) })}
      >
        <option value={360}>ACT/360</option>
        <option value={365}>ACT/365</option>
      </select>
    </label>
  );
  return (
    <section className="desk-panel space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-semibold">
          腿 {prefix} · {ccy}
        </h3>
        {!manual && quote && (
          <span className="text-xs text-slate-600">
            {short}Y {fmt(quote.shortRate, 4)}% → {leg.years}Y{' '}
            {fmt(quote.rate, 4)}%
          </span>
        )}
      </div>
      <div className="grid grid-cols-2 gap-3 xl:grid-cols-3">
        <label className="desk-label">
          市場
          <select
            aria-label={prefix + ' 市場'}
            className="desk-input"
            value={leg.country}
            disabled={linked}
            onChange={(e) => change({ country: e.target.value })}
          >
            {Object.entries(countries[asset]).map(([key, name]) => (
              <option key={key} value={key}>
                {name}
              </option>
            ))}
          </select>
        </label>
        <label className="desk-label">
          天期
          <select
            className="desk-input"
            aria-label={prefix + ' 天期'}
            value={leg.years}
            onChange={(e) => change({ years: Number(e.target.value) })}
          >
            {tenors.map((n) => (
              <option key={n} value={n}>
                {n}Y
              </option>
            ))}
          </select>
        </label>
        <label className="desk-label">
          方向
          <select
            className="desk-input"
            aria-label={prefix + ' 方向'}
            value={leg.direction}
            onChange={(e) =>
              change({ direction: e.target.value === '1' ? 1 : -1 })
            }
          >
            {!leg.direction && (
              <option value={0} disabled>
                請選擇
              </option>
            )}
            <option value={1}>{cash ? '做多' : '收固定'}</option>
            <option value={-1}>{cash ? '放空' : '付固定'}</option>
          </select>
        </label>
        {manual && field('shortRate', short + 'Y 曲線 %')}
        {manual && field('rate', leg.years + 'Y 曲線 %')}
        {field('notional', cash ? '面額' : '名目本金')}
        {field('dv01', '整腿 DV01／bp')}
        {field('cost', '來回成本 bp')}
        {field(
          'coupon',
          cash ? '年票息 %' : '固定利率 %',
          cash ? undefined : '空白用曲線平價',
        )}
        {cash && field('price', '每百元全價')}
        {field('funding', cash ? 'Repo 年率 %' : '平均浮息年率 %')}
      </div>
      <details className="text-xs text-slate-600">
        <summary className="cursor-pointer">
          計息基準 · ACT/{leg.fixedBasis}、ACT/{leg.fundingBasis}
        </summary>
        <div className="mt-2 grid grid-cols-2 gap-3">
          {basis('fixedBasis', cash ? '票息' : '固定端')}
          {basis('fundingBasis', cash ? '融資' : '浮動端')}
        </div>
      </details>
    </section>
  );
}

type InputLeg = { label: string; asset: Asset; leg: Leg };
function ImportControl({ apply }: { apply: (item: InputLeg) => void }) {
  const [items, setItems] = useState<InputLeg[]>([]);
  const [status, setStatus] = useState('');
  const [loading, setLoading] = useState(false);
  async function load() {
    setLoading(true);
    setItems([]);
    setStatus('');
    try {
      const [positions, plans] = await Promise.all(
        ['/positions', '/trade-sheets'].map((path) =>
          request<{ items: RecordData[] }>(path),
        ),
      );
      const choices: InputLeg[] = [];
      function add(label: string, record: RecordData) {
        const item = importLeg(record);
        if (item)
          choices.push({
            ...item,
            label:
              `${label} · ${item.leg.country} ${item.leg.years}Y` +
              (item.isFuture ? ' · 期貨按公債現券試算' : ''),
          });
      }
      for (const row of positions.items)
        add('持倉 · ' + (row.ticker || row.external_position_id), row);
      for (const plan of plans.items)
        plan.manual_legs?.forEach((leg, i) =>
          add('計畫 · ' + plan.title + ' 第 ' + (i + 1) + ' 腿', {
            country: plan.country,
            asset_class: plan.asset_class,
            tenor: plan.tenor,
            ...leg,
          }),
        );
      setItems(choices);
      if (!choices.length)
        setStatus('沒有市場、幣別與標準天期可對應的公債、期貨或交換交易。');
    } catch (error) {
      setStatus(errorMessage(error));
    } finally {
      setLoading(false);
    }
  }
  return (
    <>
      <button className="desk-button" disabled={loading} onClick={load}>
        {loading ? '讀取中…' : '帶入既有交易'}
      </button>
      {items.length > 0 && (
        <select
          className="desk-input max-w-full sm:max-w-72"
          aria-label="選擇既有交易"
          value=""
          onChange={(e) => apply(items[Number(e.target.value)])}
        >
          <option value="" disabled>
            選擇單腿試算
          </option>
          {items.map((item, i) => (
            <option value={i} key={i}>
              {item.label}
            </option>
          ))}
        </select>
      )}
      {status && <span className="text-xs text-amber-800">{status}</span>}
    </>
  );
}

export function CarryView() {
  const [strategy, setStrategy] = useState<Strategy>('cash');
  const [asset, setAsset] = useState<Asset>('cash');
  const [legs, setLegs] = useState(() => example('cash', 'cash'));
  const [origin, setOrigin] = useState('');
  const [manual, setManual] = useState(false);
  const [fx, setFx] = useState('');
  const [version, setVersion] = useState(0);
  const [rows, setRows] = useState<CurveRow[] | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    const ctrl = new AbortController();
    request<{ items: CurveRow[] }>('/desk/curves', { signal: ctrl.signal })
      .then((data) => {
        if (!ctrl.signal.aborted) setRows(data.items);
      })
      .catch((e) => {
        if (!ctrl.signal.aborted) setError(errorMessage(e));
      });
    return () => ctrl.abort();
  }, [version]);
  function select(mode: Strategy, kind: Asset, item?: InputLeg) {
    setStrategy(mode);
    setAsset(kind);
    setOrigin(item?.label ?? '');
    setLegs(item ? [item.leg] : example(mode, kind));
    setFx('');
  }
  function change(index: number, patch: Partial<Leg>) {
    if (strategy === 'curve' && !patch.country) {
      setLegs(editCurve(legs, index, patch));
      return;
    }
    if (patch.country) setFx('');
    setLegs(
      legs.map((leg, i) => {
        const next = index === i ? { ...leg, ...patch } : leg;
        if (!patch.country || (i !== index && strategy !== 'curve'))
          return next;
        const uk = patch.country === 'UK';
        return {
          ...next,
          country: patch.country,
          fixedBasis: asset === 'cash' || uk ? 365 : 360,
          fundingBasis: uk ? 365 : 360,
        };
      }),
    );
  }
  const today = taipeiDate();
  const [a, b] = legs;
  const base = currency(a.country);
  const needFx = b && currency(b.country) !== base;
  const aligned =
    !manual && rows ? alignCurves(rows, asset, legs, today) : null;
  const quotes = manual
    ? legs.map((leg) => ({
        rate: asNumber(leg.rate),
        shortRate: asNumber(leg.shortRate),
      }))
    : aligned?.quotes;
  const date = aligned?.date ?? today;
  const warning =
    strategy === 'curve' && a.years === b.years
      ? '曲線策略請選擇不同天期。'
      : strategy === 'cross' && a.country === b.country
        ? '跨市場請選擇不同市場。'
        : needFx && !(asNumber(fx) > 0)
          ? '請輸入正的 B 腿換匯率。'
          : '';
  const results = horizons.map((horizon) => ({
    horizon,
    value:
      quotes && !warning
        ? estimate(
            asset,
            legs,
            quotes,
            date,
            horizon,
            needFx ? asNumber(fx) : 1,
          )
        : null,
  }));
  const first = results[0].value;
  return (
    <div className="desk-view">
      <section className="desk-panel space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="mr-auto font-semibold">持有收益與曲線騎乘</h2>
          <ImportControl
            apply={(item) => select(item.asset, item.asset, item)}
          />
          <button
            className="desk-button"
            onClick={() => select(strategy, asset)}
          >
            重設範例
          </button>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {(Object.keys(strategies) as Strategy[]).map((key) => (
            <button
              key={key}
              className={strategy === key ? 'desk-primary' : 'desk-button'}
              aria-pressed={strategy === key}
              onClick={() => {
                if (key !== strategy)
                  select(key, key === 'cash' || key === 'irs' ? key : asset);
              }}
            >
              {strategies[key]}
            </button>
          ))}
          {b && (
            <select
              aria-label="組合商品"
              className="desk-input"
              value={asset}
              onChange={(e) => select(strategy, e.target.value as Asset)}
            >
              <option value="cash">公債</option>
              <option value="irs">IRS／OIS</option>
            </select>
          )}
          <select
            aria-label="曲線來源"
            className="desk-input sm:ml-auto"
            value={manual ? 'manual' : 'market'}
            onChange={(e) => setManual(e.target.value === 'manual')}
          >
            <option value="market">Bloomberg 已存日線</option>
            <option value="manual">手填曲線</option>
          </select>
          {!manual && (
            <button
              className="desk-button"
              disabled={!rows && !error}
              onClick={() => {
                setRows(null);
                setError('');
                setVersion(version + 1);
              }}
            >
              重讀曲線
            </button>
          )}
        </div>
        <p className="text-sm text-slate-600">
          {manual ? (
            '手填情境 · ' + today + ' 起算，曲線數字均為假設。'
          ) : aligned ? (
            '共同報價日 ' + date + ' · ' + aligned.tickers.join(' ／ ')
          ) : (
            <span className="text-amber-800">
              {error ||
                (rows
                  ? '缺同日相鄰節點，未外插。請調整天期或改用手填曲線。'
                  : '讀取曲線中…')}
            </span>
          )}
          {aligned?.stale && (
            <strong className="ml-2 text-amber-800">行情已超過 7 天</strong>
          )}
        </p>
        <p className="text-xs text-slate-600">
          {origin
            ? '參數來源 · ' +
              origin +
              '。逐批成交不沿用原始規模，請核對並補齊欄位。'
            : '金額、DV01、票息、資金與成本為範例假設。切換策略或組合商品會重設參數。'}
          試算不寫回交易紀錄。
        </p>
        {needFx && (
          <label className="desk-label max-w-xs">
            B 腿換匯率 · 1 {currency(b.country)} 折合 {base}
            <input
              className="desk-input"
              type="number"
              step="any"
              value={fx}
              onChange={(e) => setFx(e.target.value)}
            />
          </label>
        )}
      </section>
      <section className="desk-panel space-y-2">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h3 className="font-semibold">靜態曲線試算 · {base}</h3>
          {first && (
            <span className="text-xs text-slate-600">
              平行上移 1 bp 損益 {fmt(first.parallel)} {base}
            </span>
          )}
        </div>
        <div className="overflow-x-auto">
          <table className="desk-table">
            <thead>
              <tr>
                <th>持有期</th>
                <th>Carry</th>
                <th>Roll-down</th>
                <th>來回成本</th>
                <th>淨損益</th>
                <th>損平{b ? '利差' : '利率'}變動 bp</th>
                {b && (
                  <>
                    <th>A 淨額</th>
                    <th>B 淨額</th>
                  </>
                )}
              </tr>
            </thead>
            <tbody>
              {results.map(({ horizon, value }) => (
                <tr key={horizon}>
                  <td>
                    {horizon}
                    {value && (
                      <span className="ml-2 text-xs text-slate-500">
                        {value.days} 天
                      </span>
                    )}
                  </td>
                  {value ? (
                    <>
                      <td>{fmt(value.carry)}</td>
                      <td>{fmt(value.roll)}</td>
                      <td>{fmt(value.cost)}</td>
                      <td
                        className={
                          value.net < 0
                            ? 'font-semibold text-rose-700'
                            : 'font-semibold text-teal-700'
                        }
                      >
                        {fmt(value.net)}
                      </td>
                      <td>
                        {value.breakeven == null
                          ? '無敏感度'
                          : fmt(value.breakeven)}
                      </td>
                      {value.b && (
                        <>
                          <td>{fmt(value.a.net)}</td>
                          <td>{fmt(value.b.net)}</td>
                        </>
                      )}
                    </>
                  ) : (
                    <td colSpan={b ? 7 : 5}>—</td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {warning ? (
          <p className="text-sm text-amber-800">{warning}</p>
        ) : (
          quotes &&
          !first && (
            <p className="text-sm text-amber-800">
              請補齊參數。本金、全價與 DV01 須為正，成本不可為負。
            </p>
          )
        )}
        <p className="text-xs text-slate-600">
          損平變動以騎乘後曲線為基準，正為上升、負為下降。
          {b && '利差為 B − A，假設 A、B 各反向移動一半。'}
          淨損益為負時，須往有利方向移動才會打平。
        </p>
        {first && (
          <details className="text-xs text-slate-600">
            <summary className="cursor-pointer">
              逐腿拆解 · {base} 與每單位 DV01 損益
            </summary>
            <div className="mt-2 overflow-x-auto">
              <table className="desk-table">
                <thead>
                  <tr>
                    <th>持有期</th>
                    <th>{asset === 'cash' ? '票息' : '固定端'}</th>
                    <th>{asset === 'cash' ? '融資' : '浮動端'}</th>
                    <th>Carry bp</th>
                    <th>Roll-down bp</th>
                    <th>淨損益 bp</th>
                  </tr>
                </thead>
                <tbody>
                  {results.map(
                    ({ horizon, value }) =>
                      value &&
                      [value.a, value.b].map((leg, i) => {
                        if (!leg) return null;
                        const scale = Math.abs(leg.signedDv01);
                        return (
                          <tr key={horizon + i}>
                            <td>
                              {horizon} · {i ? 'B' : 'A'}
                            </td>
                            <td>{fmt(leg.income)}</td>
                            <td>{fmt(leg.funding)}</td>
                            <td>{fmt(leg.carry / scale)}</td>
                            <td>{fmt(leg.roll / scale)}</td>
                            <td>{fmt(leg.net / scale)}</td>
                          </tr>
                        );
                      }),
                  )}
                </tbody>
              </table>
            </div>
          </details>
        )}
      </section>
      <div className={b ? 'grid gap-4 lg:grid-cols-2' : ''}>
        {legs.map((leg, i) => (
          <LegFields
            key={i}
            index={i}
            leg={leg}
            quote={aligned?.quotes[i]}
            asset={asset}
            manual={manual}
            linked={i === 1 && strategy === 'curve'}
            change={(patch) => change(i, patch)}
          />
        ))}
      </div>
      <details className="desk-panel space-y-2 text-sm text-slate-600">
        <summary className="cursor-pointer font-semibold">
          計算方式與限制
        </summary>
        <p>
          持有期按 7
          天或曆月計，月底缺日取月末，未調整假日。各腿的計息年數為實際天數除以選定基準，匯率與平均資金利率固定。
        </p>
        <p>
          {asset === 'cash'
            ? '多頭現金 Carry ＝ 面額 × 票息 × 計息年數 − 全價市值 × Repo 年率 × 融資年數。空頭反向。未含溢折價攤提、券源費、息票再投資與擔保品折扣。'
            : '收固定 Carry ＝ 本金 ×（固定利率 × 固定端年數 − 平均浮息 × 浮動端年數）。付固定反向。固定利率留白採起始天期曲線報價。未重建重設日、隔夜複利與折現現金流。'}
        </p>
        <p>
          Roll-down 以持有天數 ÷ 365
          縮短天期，依同日相鄰報價線性內插。多頭或收固定用原利率減騎乘後利率的
          bp 差乘整腿 DV01，反向換號。全期固定
          DV01，忽略凸性及個券相對基準利差變動。
        </p>
        <p>
          淨損益 ＝ Carry ＋ Roll-down − 來回成本 bp × 整腿
          DV01。每腿先用原幣估算，再按輸入匯率換算為 A
          腿幣別，未含匯兌與避險損益。
        </p>
        <p>
          方法參考 ·{' '}
          <a
            className="text-cyan-800 underline"
            target="_blank"
            rel="noreferrer"
            href="https://www.cmegroup.com/education/courses/introduction-to-treasuries/get-to-know-treasuries-ctd"
          >
            CME 公債持有收益
          </a>{' '}
          ／{' '}
          <a
            className="text-cyan-800 underline"
            target="_blank"
            rel="noreferrer"
            href="https://corporate.nordea.com/api/research/attachment/2796#page=2"
          >
            Nordea 交換利率與曲線騎乘
          </a>
        </p>
      </details>
    </div>
  );
}
