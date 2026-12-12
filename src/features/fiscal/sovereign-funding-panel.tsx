import { Panel, Source, countryNames } from '../../shared/workspace-helpers';
import { fundingCheckedAt, sovereignFunding } from './sovereign-funding-data';

export function SovereignFundingPanel({ country }: { country: string }) {
  const market = sovereignFunding[country];
  if (!market) return null;
  const groups = [
    { title: '發行量', rows: market.issuance },
    { title: '到期償還', rows: market.redemption },
  ];
  const plans = [
    { title: '央行購債／縮表', plan: market.centralBank },
    { title: '發債機構買回／承接', plan: market.buybacks },
  ];
  return (
    <section aria-label="國債發行、到期與購債">
      <Panel title={`${countryNames[country]} · 國債發行、到期與購債`}>
        <p className="text-xs leading-5 text-slate-600">
          {market.issuer} · 回查 {fundingCheckedAt}
        </p>
        <div className="mt-4 grid gap-3 lg:grid-cols-2">
          {groups.map(({ title, rows }) => (
            <section
              key={title}
              aria-label={title}
              className="min-w-0 rounded-xl border p-4"
            >
              <h3 className="text-sm font-semibold">{title}</h3>
              {rows.map((row) => (
                <div
                  key={`${row.label}:${row.period}`}
                  className="mt-3 border-t pt-3"
                >
                  <p className="text-xs text-slate-600">
                    {row.label} · {row.status}
                  </p>
                  <p className="mt-1 font-mono text-lg font-semibold">
                    {row.value}
                  </p>
                  <p className="text-xs text-slate-600">{row.period}</p>
                  <Source url={row.source.url} label={row.source.name} />
                </div>
              ))}
              {title === '到期償還' && (
                <div className="mt-3">
                  <Source
                    url={market.maturities.url}
                    label={market.maturities.name}
                  />
                </div>
              )}
            </section>
          ))}
        </div>
        <div className="mt-3 grid gap-3 lg:grid-cols-2">
          {plans.map(({ title, plan }) => (
            <section
              key={title}
              aria-label={title}
              className="min-w-0 rounded-xl border p-4"
            >
              <h3 className="text-sm font-semibold">{title}</h3>
              {plan ? (
                <>
                  <p className="mt-2 text-sm leading-6">{plan.summary}</p>
                  <p className="mt-1 text-xs text-slate-600">{plan.period}</p>
                  <Source url={plan.source.url} label={plan.source.name} />
                </>
              ) : (
                <p className="mt-2 text-xs text-slate-600">
                  本次尚未核實已公布的定量買回計畫。
                </p>
              )}
            </section>
          ))}
        </div>
        {!!market.operations.length && (
          <div className="mt-4 overflow-x-auto rounded-xl border">
            <table className="w-full min-w-[600px] text-left text-xs">
              <caption className="px-3 py-2 text-left text-sm font-semibold">
                近期發行與到期日
              </caption>
              <thead className="bg-slate-50 text-slate-700">
                <tr>
                  {['債券', '標售／發行日', '到期日', '金額', '來源'].map(
                    (label) => (
                      <th className="px-3 py-2" key={label} scope="col">
                        {label}
                      </th>
                    ),
                  )}
                </tr>
              </thead>
              <tbody className="divide-y">
                {market.operations.map((row) => (
                  <tr key={`${row.instrument}:${row.date}`}>
                    <th className="px-3 py-2 font-medium" scope="row">
                      {row.instrument}
                    </th>
                    <td className="whitespace-nowrap px-3 py-2">{row.date}</td>
                    <td className="whitespace-nowrap px-3 py-2">
                      {row.maturity}
                    </td>
                    <td className="px-3 py-2">{row.amount || '—'}</td>
                    <td className="px-3 py-2">
                      <Source url={row.source.url} label={row.source.name} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
    </section>
  );
}
