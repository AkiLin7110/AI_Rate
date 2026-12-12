import {
  button,
  countryNames,
  Missing,
  Panel,
} from '../../shared/workspace-helpers';
import {
  wageBargainingCheckedAt,
  wageBargainingMarkets,
} from './wage-bargaining-data';

export function WageBargainingPanel({
  country,
  onCountry,
}: {
  country: string;
  onCountry: (country: string) => void;
}) {
  const market = wageBargainingMarkets[country];
  if (!market) return <Missing reason="此市場尚未整理調薪協商資料。" />;
  return (
    <section aria-label="調薪協商排程與慣例" className="space-y-4">
      <Panel title={`${countryNames[country]} · 調薪協商排程與慣例`}>
        <p className="text-xs leading-5 text-slate-500">
          來源回查 {wageBargainingCheckedAt} ·
          制度慣例與已公布排程分開列示；未公告日期不自動推算。
        </p>
        <div className="mt-4 grid gap-3 md:grid-cols-3">
          {[
            ['協商制度', market.system],
            ['參與者', market.actors],
            ['常見週期', market.cycle],
          ].map(([title, detail]) => (
            <div key={title} className="rounded-xl border bg-slate-50 p-4">
              <h3 className="text-sm font-semibold text-slate-800">{title}</h3>
              <p className="mt-2 text-sm leading-6 text-slate-700">{detail}</p>
            </div>
          ))}
        </div>
        <p className="mt-4 rounded-lg border border-cyan-100 bg-cyan-50 p-3 text-sm leading-6 text-cyan-950">
          觀察重點：{market.watch}
        </p>
        <div className="mt-3 flex flex-wrap gap-x-4 gap-y-2 text-xs">
          {market.sources.map((source) => (
            <a
              key={source.url}
              href={source.url}
              target="_blank"
              rel="noreferrer"
              className="text-cyan-800 underline"
            >
              {source.name} ↗
            </a>
          ))}
        </div>
      </Panel>
      <Panel title="協商排程與觀察節點">
        <p className="mb-4 text-xs leading-5 text-slate-500">
          協約到期 → 提出要求／談判 → 協議 → 分期或追溯生效 →
          薪資統計反映。各階段日期分開核對；法定最低工資調整亦另列。
        </p>
        <ol className="space-y-3" aria-label="調薪協商排程">
          {market.schedule.map((row) => (
            <li
              key={`${row.title}-${row.when}`}
              className="grid gap-3 rounded-xl border p-4 md:grid-cols-[200px_1fr]"
            >
              <div>
                <p className="text-sm font-semibold text-slate-900">
                  {row.when}
                </p>
                <p className="mt-2 text-xs font-medium text-cyan-800">
                  {row.kind}
                </p>
                <span
                  className={`mt-2 inline-block rounded-full px-2 py-1 text-xs ${row.status === '日期待核實' ? 'bg-amber-100 text-amber-900' : 'bg-slate-100 text-slate-700'}`}
                >
                  {row.status}
                </span>
              </div>
              <div>
                <h3 className="text-sm font-semibold">{row.title}</h3>
                <p className="mt-1 text-sm leading-6 text-slate-600">
                  {row.detail}
                </p>
                <a
                  className="mt-2 inline-block text-xs text-cyan-800 underline"
                  href={row.source.url}
                  target="_blank"
                  rel="noreferrer"
                >
                  {row.source.name} ↗
                </a>
              </div>
            </li>
          ))}
        </ol>
      </Panel>
      <Panel title="各國協商慣例速覽">
        <div className="overflow-x-auto">
          <table
            aria-label="七市場調薪協商慣例"
            className="w-full min-w-[680px] text-left text-sm"
          >
            <thead>
              <tr className="border-b text-slate-500">
                <th className="p-3">市場</th>
                <th className="p-3">制度</th>
                <th className="p-3">週期與排程</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(wageBargainingMarkets).map(([code, row]) => (
                <tr
                  key={code}
                  className={`border-b align-top ${country === code ? 'bg-cyan-50' : ''}`}
                >
                  <th className="p-3">
                    <button
                      className={`${button} whitespace-nowrap`}
                      aria-label={`查看${countryNames[code]}調薪協商`}
                      aria-pressed={country === code}
                      onClick={() => onCountry(code)}
                    >
                      {countryNames[code]}
                    </button>
                  </th>
                  <td className="p-3 leading-6">{row.system}</td>
                  <td className="p-3 leading-6">{row.cycle}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>
    </section>
  );
}
