import { countryNames } from '@/shared/workspace-helpers';
import {
  amount,
  cumulativeFlow,
  ink,
  NetFlowChart,
  type Flow,
} from './treasury-flows';

export type IssuerFlowsData = {
  asOf: string;
  months: string[];
  issuers: Record<string, (Flow | null)[]>;
};

export function IssuerFlowsView({
  data,
  country,
  ecb,
}: {
  data: IssuerFlowsData;
  country: string;
  ecb: boolean;
}) {
  const { months, issuers } = data;
  const history = issuers[country];
  if (!history || history.length !== months.length)
    return <p>本期未提供此發行市場的資料。</p>;
  const unit = ecb ? '十億歐元' : '十億美元';
  const label = ecb ? '境外投資人' : '美國投資人';
  const latest = history.at(-1);
  const rows = months
    .map((month, i) => ({ month, point: history[i] }))
    .reverse();
  const series = ecb
    ? 'https://data.ecb.europa.eu/data/datasets/BPS/BPS.M.N.' +
      (country === 'EA' ? 'U2' : country) +
      '.W1.S13.S1.T.L.FA.P.F3.L.EUR._T.M.N.ALL'
    : 'https://ticdata.treasury.gov/resource-center/data-chart-center/tic/Documents/slt_table2.txt';
  const periods = ecb ? [1, 3, 6, 12] : [1, 3, 12];
  return (
    <>
      <section className="desk-panel">
        <h3 className="font-semibold text-slate-900">
          {label} · {countryNames[country]}中長期公債
        </h3>
        <p className="mt-1 text-xs leading-5 text-slate-600">
          {months.at(-1)} · {unit} · 正值為淨買入，負值為淨賣出。
          {ecb
            ? country === 'EA'
              ? '按歐元區當期組成統計，僅計區外投資人。'
              : '含其他歐元區成員國投資人。'
            : '僅涵蓋美國居民，無法代表全部境外需求。'}
          {country === 'EA' &&
            '統計範圍為歐元區，與歐盟共同發債的標售範圍不同。'}
        </p>
        {latest?.net == null && (
          <p className="mt-2 text-sm text-amber-800">
            本月淨買賣未公布，可回看下方各期數據。
          </p>
        )}
        <dl className="my-4 grid grid-cols-2 gap-2 lg:grid-cols-4">
          {periods.map((n) => {
            const net = cumulativeFlow(months, { history }, n);
            return (
              <div key={n} className="rounded-lg bg-slate-50 p-3">
                <dt className="text-xs text-slate-600">
                  {n === 1 ? '當月' : '近 ' + n + ' 個月'}淨買入
                </dt>
                <dd
                  className={
                    'mt-1 text-base font-semibold sm:text-xl ' + ink(net)
                  }
                >
                  {amount(net)}
                </dd>
              </div>
            );
          })}
          {!ecb && (
            <div className="rounded-lg bg-slate-50 p-3">
              <dt className="text-xs text-slate-600">月底持有額</dt>
              <dd className="mt-1 text-base font-semibold sm:text-xl">
                {amount(latest?.holding, false)}
              </dd>
            </div>
          )}
        </dl>
        <NetFlowChart months={months} history={history} unit={unit} />
      </section>
      <section className="desk-panel">
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
          <h3 className="font-semibold">資金流明細 · {unit}</h3>
          <a
            href={series}
            target="_blank"
            rel="noreferrer"
            className="text-sm text-cyan-800 underline"
          >
            {ecb ? '歐洲央行 BPS' : '美國財政部 TIC · SLT 表 2'}
          </a>
        </div>
        <p className="mb-3 text-xs leading-5 text-slate-500">
          {ecb
            ? '取一般政府長期債務證券的負債淨交易。估計及初值可能修訂。'
            : '取美國居民買賣外國政府中長期債券的淨交易額。持有額另受估值及其他調整影響。'}{' '}
          缺月不加總。
        </p>
        <div className="max-h-80 overflow-auto">
          <table
            className="desk-table [&_td:not(:first-child)]:text-right [&_th:not(:first-child)]:text-right"
            aria-label="發行市場資金流"
          >
            <thead className="sticky top-0">
              <tr>
                <th>年月</th>
                <th>淨買入</th>
                {ecb ? (
                  <th>發布狀態</th>
                ) : (
                  <>
                    <th>估值變動</th>
                    <th>月底持有額</th>
                  </>
                )}
              </tr>
            </thead>
            <tbody>
              {rows.map(({ month, point }) => (
                <tr key={month}>
                  <td>{month}</td>
                  <td className={ink(point?.net)}>{amount(point?.net)}</td>
                  {ecb ? (
                    <td>
                      {point?.net == null
                        ? '無公開值'
                        : point.status === 'E'
                          ? '估計'
                          : point.status === 'P'
                            ? '初值'
                            : '已公布'}
                    </td>
                  ) : (
                    <>
                      <td className={ink(point?.valuation)}>
                        {amount(point?.valuation)}
                      </td>
                      <td>{amount(point?.holding, false)}</td>
                    </>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}
