import { Missing, Panel, countryNames } from '../../shared/workspace-helpers';
import type {
  DeskEnergyMonitor,
  VerifiedInternational,
} from '../workspace/workspace-types';

function energyRiskLabel(score: number) {
  if (score >= 75) return '極高';
  if (score >= 65) return '高';
  if (score >= 50) return '中高';
  return '可控';
}

function energyRiskClasses(score: number) {
  if (score >= 75)
    return {
      card: 'border-rose-300 bg-rose-50',
      badge: 'bg-rose-600 text-white',
      bar: 'bg-rose-600',
      text: 'text-rose-800',
    };
  if (score >= 65)
    return {
      card: 'border-orange-300 bg-orange-50',
      badge: 'bg-orange-100 text-orange-900',
      bar: 'bg-orange-500',
      text: 'text-orange-800',
    };
  if (score >= 50)
    return {
      card: 'border-amber-300 bg-amber-50',
      badge: 'bg-amber-100 text-amber-900',
      bar: 'bg-amber-500',
      text: 'text-amber-800',
    };
  return {
    card: 'border-emerald-300 bg-emerald-50',
    badge: 'bg-emerald-100 text-emerald-900',
    bar: 'bg-emerald-600',
    text: 'text-emerald-800',
  };
}

function dependencyDisplay(value: number) {
  if (value < 0) return `淨出口 ${Math.abs(value).toFixed(0)}%`;
  return `${value.toFixed(value % 1 ? 1 : 0)}%`;
}

const energyRatesChannel: Record<string, string> = {
  US: 'Brent／汽油價格 → 通膨預期與 Fed 路徑',
  UK: 'NBP／電價上限 → CPI、實質所得與 SONIA',
  EA: 'TTF／LNG 競價 → HICP 與 ECB 短端',
  DE: '天然氣／工業用電 → 製造業與 Bund',
  FR: '核電可用率／燃油 → 電價、CPI 與財政',
  IT: 'PSV／燃氣發電 → CPI、BTP 與補貼',
  ES: 'LNG／PVPC → 電價、旅遊成本與 Bonos',
};

function EnergyShareList({
  items,
}: {
  items: Array<{ name: string; share: number }>;
}) {
  return (
    <div className="space-y-2.5">
      {items.map((item) => (
        <div key={item.name}>
          <div className="flex items-center justify-between gap-3 text-xs">
            <span className="font-medium text-slate-700">{item.name}</span>
            <span className="font-mono font-semibold">
              {item.share.toFixed(item.share % 1 ? 1 : 0)}%
            </span>
          </div>
          <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-slate-100">
            <div
              className="h-full rounded-full bg-cyan-600"
              style={{ width: `${Math.min(item.share, 100)}%` }}
            />
          </div>
        </div>
      ))}
    </div>
  );
}

export function EnergyRiskWorkspace({
  monitor,
  verifiedIran,
  country,
  onCountryChange,
}: {
  monitor?: DeskEnergyMonitor;
  verifiedIran: VerifiedInternational['iran'];
  country: string;
  onCountryChange: (country: string) => void;
}) {
  const markets = [...(monitor?.markets ?? [])].sort(
    (left, right) => right.hormuz_risk_score - left.hormuz_risk_score,
  );
  const active =
    markets.find((market) => market.code === country) ?? markets[0];
  if (!active) return <Missing reason="能源監測資料目前無法載入。" />;
  const highRiskCount = markets.filter(
    (market) => market.hormuz_risk_score >= 65,
  ).length;
  const average = Math.round(
    markets.reduce((sum, market) => sum + market.hormuz_risk_score, 0) /
      markets.length,
  );
  const oilFlow = verifiedIran.facts.find((fact) =>
    fact.label.includes('石油流量'),
  );
  const lngFlow = verifiedIran.facts.find((fact) =>
    fact.label.includes('LNG 流量'),
  );

  return (
    <div className="space-y-5" data-testid={`energy-risk-workspace-${country}`}>
      <Panel title="各國能源風險雷達">
        <div className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-xs leading-6 text-amber-950">
          <strong>資料邊界：</strong>荷姆茲石油／LNG
          流量為已核實官方事實；國別分數、進口依賴、來源占比與利率傳導為交易台結構分析，尚待逐欄核對，不代表官方評級或即時供應中斷機率。
        </div>
        <div className="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {[
            [
              '最高風險',
              `${markets[0].code} · ${markets[0].hormuz_risk_score}`,
              `${countryNames[markets[0].code]} · ${energyRiskLabel(markets[0].hormuz_risk_score)}`,
            ],
            [
              '高風險市場',
              `${highRiskCount} / ${markets.length}`,
              '分數 65 以上',
            ],
            ['跨國平均', String(average), '相對排序，不代表機率'],
            [
              '目前市場',
              `${active.code} · ${active.hormuz_risk_score}`,
              energyRatesChannel[active.code],
            ],
          ].map(([label, value, note]) => (
            <div key={label} className="rounded-xl border bg-slate-50 p-4">
              <p className="text-xs font-semibold tracking-wide text-slate-500">
                {label}
              </p>
              <p className="mt-1.5 font-mono text-2xl font-bold">{value}</p>
              <p className="mt-1.5 text-xs leading-5 text-slate-600">{note}</p>
            </div>
          ))}
        </div>
        <div className="mt-4 grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {markets.map((market, index) => {
            const tone = energyRiskClasses(market.hormuz_risk_score);
            const oil = market.fuels.find((fuel) => fuel.fuel === 'Oil');
            const gas = market.fuels.find(
              (fuel) => fuel.fuel === 'Natural Gas',
            );
            const selected = market.code === active.code;
            return (
              <button
                key={market.code}
                type="button"
                aria-pressed={selected}
                onClick={() => onCountryChange(market.code)}
                className={`rounded-xl border p-4 text-left transition hover:shadow-md ${tone.card} ${selected ? 'ring-2 ring-cyan-600' : ''}`}
              >
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <p className="font-mono text-xs font-bold text-slate-400">
                      #{index + 1}
                    </p>
                    <p className="mt-1 text-sm font-bold">
                      {countryNames[market.code]}{' '}
                      <span className="font-mono text-xs text-slate-500">
                        {market.code}
                      </span>
                    </p>
                  </div>
                  <div className="text-right">
                    <p
                      className={`font-mono text-2xl font-extrabold ${tone.text}`}
                    >
                      {market.hormuz_risk_score}
                    </p>
                    <span
                      className={`mt-1 inline-flex rounded-full px-2 py-0.5 text-[10px] font-semibold ${tone.badge}`}
                    >
                      {energyRiskLabel(market.hormuz_risk_score)}
                    </span>
                  </div>
                </div>
                <div className="mt-3 h-2 overflow-hidden rounded-full bg-white">
                  <div
                    className={`h-full rounded-full ${tone.bar}`}
                    style={{ width: `${market.hormuz_risk_score}%` }}
                  />
                </div>
                <div className="mt-3 grid grid-cols-2 gap-2 text-xs">
                  <div className="rounded-lg border border-white bg-white/80 p-2">
                    <span className="block text-[9px] text-slate-500">
                      原油依賴
                    </span>
                    <strong className="font-mono">
                      {oil ? dependencyDisplay(oil.import_dependency_pct) : '—'}
                    </strong>
                  </div>
                  <div className="rounded-lg border border-white bg-white/80 p-2">
                    <span className="block text-[9px] text-slate-500">
                      天然氣依賴
                    </span>
                    <strong className="font-mono">
                      {gas ? dependencyDisplay(gas.import_dependency_pct) : '—'}
                    </strong>
                  </div>
                </div>
                <p className="mt-3 text-xs font-medium leading-5 text-slate-700">
                  {energyRatesChannel[market.code]}
                </p>
              </button>
            );
          })}
        </div>
      </Panel>

      <Panel title="已核實的全球能源瓶頸">
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {verifiedIran.facts.map((fact) => (
            <a
              key={fact.label}
              href={fact.source_url}
              target="_blank"
              rel="noreferrer"
              className="rounded-xl border bg-slate-50 p-4 hover:border-cyan-300 hover:bg-cyan-50/40"
            >
              <p className="text-xs font-semibold text-slate-500">
                {fact.label}
              </p>
              <p className="mt-2 font-mono text-xl font-bold">{fact.value}</p>
              <p className="mt-2 text-xs leading-5 text-slate-600">
                {fact.detail}
              </p>
              <p className="mt-2 text-[10px] text-emerald-700">
                已核對 · {fact.verified_at} ↗
              </p>
            </a>
          ))}
        </div>
        {(oilFlow || lngFlow) && (
          <p className="mt-3 text-xs text-slate-500">
            核心壓力點：荷姆茲承載約全球石油液體消費 20%，且 LNG
            流量超過全球貿易 20%；價格衝擊可能先於實體短缺出現。
          </p>
        )}
      </Panel>

      <Panel
        title={`${countryNames[active.code]} ${active.code} · 油氣曝險拆解`}
      >
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="max-w-4xl">
            <p className="text-sm font-semibold text-slate-900">
              {active.iran_exposure}
            </p>
            <p className="mt-2 text-sm leading-6 text-slate-700">
              {active.summary}
            </p>
          </div>
          <span
            className={`rounded-full px-3 py-1 text-xs font-semibold ${energyRiskClasses(active.hormuz_risk_score).badge}`}
          >
            風險 {active.hormuz_risk_score} ·{' '}
            {energyRiskLabel(active.hormuz_risk_score)}
          </span>
        </div>
        <div className="mt-5 grid gap-4 xl:grid-cols-2">
          {active.fuels.map((fuel) => (
            <article
              key={fuel.fuel}
              className="rounded-xl border border-slate-200 p-4"
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <h3 className="font-semibold">
                    {fuel.fuel === 'Oil' ? '原油與油品' : '天然氣與 LNG'}
                  </h3>
                  <p className="mt-1 text-xs text-slate-500">
                    {fuel.origin_basis}
                  </p>
                </div>
                <div className="text-right">
                  <p className="font-mono text-xl font-bold">
                    {dependencyDisplay(fuel.import_dependency_pct)}
                  </p>
                  <p className="text-[10px] text-slate-500">
                    {fuel.dependency_label}
                  </p>
                </div>
              </div>
              <div className="mt-4 grid gap-4 sm:grid-cols-2">
                <div>
                  <p className="mb-2 text-xs font-semibold text-slate-600">
                    主要來源
                  </p>
                  <EnergyShareList items={fuel.origins} />
                </div>
                <div>
                  <p className="mb-2 text-xs font-semibold text-slate-600">
                    主要使用部門
                  </p>
                  <EnergyShareList items={fuel.users} />
                </div>
              </div>
              <div className="mt-4 rounded-lg border border-rose-200 bg-rose-50 p-3">
                <p className="text-[10px] font-semibold text-rose-700">
                  荷姆茲／全球價格傳導
                </p>
                <p className="mt-1 text-xs leading-5 text-rose-950">
                  {fuel.iran_link}
                </p>
              </div>
              <div className="mt-3 rounded-lg border bg-slate-50 p-3">
                <p className="text-[10px] font-semibold text-slate-500">
                  季節高峰
                </p>
                <p className="mt-1 text-xs leading-5">{fuel.peak_note}</p>
              </div>
              <div className="mt-3 flex flex-wrap gap-1.5">
                {fuel.signals.map((signal) => (
                  <span
                    key={signal}
                    className="rounded-full border bg-white px-2 py-1 text-[10px] text-cyan-800"
                  >
                    {signal}
                  </span>
                ))}
              </div>
              <details className="mt-4 rounded-lg border bg-white p-3 text-xs">
                <summary className="cursor-pointer font-semibold">
                  採購與避險窗口
                </summary>
                <div className="mt-3 space-y-2">
                  {fuel.buying_windows.map((item) => (
                    <div
                      key={`${item.window}-${item.action}`}
                      className="rounded border bg-slate-50 p-2"
                    >
                      <p className="font-mono font-semibold text-cyan-800">
                        {item.window}
                      </p>
                      <p className="mt-1 leading-5">{item.action}</p>
                      <p className="mt-1 text-slate-500">
                        觸發：{item.trigger}
                      </p>
                    </div>
                  ))}
                </div>
              </details>
              <a
                href={fuel.source_url}
                target="_blank"
                rel="noreferrer"
                className="mt-3 inline-block text-xs text-blue-700 hover:underline"
              >
                {fuel.source_name} ↗
              </a>
            </article>
          ))}
        </div>
        <p className="mt-4 text-[10px] leading-5 text-slate-500">
          as-of {monitor?.as_of ?? '—'} ·{' '}
          {monitor?.methodology ?? '能源監測資料待重新載入。'}
        </p>
      </Panel>
    </div>
  );
}
