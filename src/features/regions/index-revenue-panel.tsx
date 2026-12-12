import { useState } from 'react';
import { button, input, Panel, Source } from '../../shared/workspace-helpers';
import type {
  OfficialSource,
  RegionalReviewMarket,
} from '../workspace/workspace-types';
import snapshot from './data/index-revenues-2026-12-12.json';
import { ReviewedCompanies } from './reviewed-regional-data';

type Revenue = {
  value: number;
  currency: string;
  period: string;
  measure: string;
  source: string;
};

type IndexConstituent = {
  id: string;
  name: string;
  symbols?: string[];
  revenue?: Revenue;
};

type IndexRevenueData = {
  asOf: string;
  source: OfficialSource;
  members: IndexConstituent[];
};
const indexes: Record<string, IndexRevenueData> = snapshot;
const pageSize = 25;
const formatMillions = new Intl.NumberFormat('en-US', {
  maximumFractionDigits: 3,
});

export default function IndexRevenuePanel({
  country,
  benchmark,
  review,
}: {
  country: string;
  benchmark: string;
  review?: RegionalReviewMarket;
}) {
  const [query, setQuery] = useState('');
  const [onlyMissing, setOnlyMissing] = useState(false);
  const [page, setPage] = useState(0);
  const index = indexes[country];
  if (!index) return null;

  const known = index.members.filter((row) => row.revenue).length;
  const missing = index.members.length - known;
  const search = query.trim().toLocaleLowerCase();
  const matching = index.members.filter(
    (row) =>
      (!onlyMissing || !row.revenue) &&
      [row.name, row.id, ...(row.symbols ?? [])].some((term) =>
        term.toLocaleLowerCase().includes(search),
      ),
  );
  const pages = Math.max(1, Math.ceil(matching.length / pageSize));
  const currentPage = Math.min(page, pages - 1);
  const start = currentPage * pageSize;
  const rows = matching.slice(start, start + pageSize);
  return (
    <section className="space-y-4" aria-label="指數成分股營收">
      <Panel title={`${benchmark} · 成分公司營收`}>
        <div className="flex flex-wrap items-end justify-between gap-3 text-sm">
          <div>
            <p className="font-semibold">
              {index.members.length} 家公司 · {known} 家有年度營收
            </p>
            <p className="mt-1 text-xs text-slate-600">
              成分名單版本 {index.asOf}
            </p>
            <Source url={index.source.url} label={index.source.name} />
          </div>
          <p className="max-w-lg text-xs leading-5 text-slate-600">
            各公司沿用財年截止日、原幣別與申報口徑。投資信託列財報的投資收入。多個股別合併至同一發行人。
          </p>
        </div>
        <div className="mt-4 flex flex-wrap items-center gap-3">
          <input
            aria-label="搜尋指數成分公司"
            className={`${input} w-full max-w-xs`}
            placeholder="搜尋公司、代碼或識別碼"
            type="search"
            value={query}
            onChange={(event) => {
              setQuery(event.target.value);
              setPage(0);
            }}
          />
          {missing > 0 && (
            <label className="flex items-center gap-2 text-xs text-slate-700">
              <input
                type="checkbox"
                checked={onlyMissing}
                onChange={(event) => {
                  setOnlyMissing(event.target.checked);
                  setPage(0);
                }}
              />
              只看營收待補（{missing}）
            </label>
          )}
          <output className="text-xs text-slate-600" aria-live="polite">
            符合 {matching.length} 家
          </output>
        </div>
        {rows.length > 0 ? (
          <>
            <div className="mt-3 overflow-x-auto">
              <table
                className="w-full min-w-[640px] text-left text-sm"
                aria-label={`${benchmark} 各公司年度營收`}
              >
                <thead className="bg-slate-50 text-xs text-slate-600">
                  <tr>
                    <th scope="col" className="px-3 py-2">
                      公司／代碼
                    </th>
                    <th scope="col" className="px-3 py-2">
                      年度營收（原幣百萬）
                    </th>
                    <th scope="col" className="px-3 py-2">
                      財年末
                    </th>
                    <th scope="col" className="px-3 py-2">
                      來源
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {rows.map((row) => (
                    <tr key={row.id}>
                      <th scope="row" className="px-3 py-2 font-semibold">
                        {row.name}
                        <span className="block text-xs font-normal text-slate-500">
                          {row.symbols?.join('／') || row.id}
                        </span>
                      </th>
                      {row.revenue ? (
                        <>
                          <td className="px-3 py-2">
                            <span className="font-mono">
                              {row.revenue.currency}{' '}
                              {formatMillions.format(
                                row.revenue.value / 1_000_000,
                              )}
                            </span>
                            <span className="block text-xs text-slate-500">
                              {row.revenue.measure}
                            </span>
                          </td>
                          <td className="whitespace-nowrap px-3 py-2 text-xs">
                            {row.revenue.period}
                          </td>
                          <td className="px-3 py-2">
                            <Source
                              url={row.revenue.source}
                              label="財報／公告"
                            />
                          </td>
                        </>
                      ) : (
                        <td
                          colSpan={3}
                          className="px-3 py-2 text-xs text-slate-500"
                        >
                          營收待核實
                        </td>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {pages > 1 && (
              <nav
                aria-label="成分公司分頁"
                className="mt-3 flex flex-wrap items-center gap-2"
              >
                <button
                  className={button}
                  type="button"
                  disabled={currentPage === 0}
                  onClick={() => setPage(currentPage - 1)}
                >
                  上一頁
                </button>
                <span className="text-xs text-slate-600">
                  第 {currentPage + 1}／{pages} 頁
                </span>
                <button
                  className={button}
                  type="button"
                  disabled={currentPage === pages - 1}
                  onClick={() => setPage(currentPage + 1)}
                >
                  下一頁
                </button>
              </nav>
            )}
          </>
        ) : (
          <p className="mt-4 text-sm text-slate-600">沒有符合條件的公司。</p>
        )}
      </Panel>
      {!!review?.companies.length && (
        <details className="rounded-xl border bg-white p-4">
          <summary className="cursor-pointer text-sm font-semibold">
            公司公告與分項營收
          </summary>
          <div className="mt-4">
            <ReviewedCompanies review={review} />
          </div>
        </details>
      )}
    </section>
  );
}
