import { useState } from 'react';
import { Search } from 'lucide-react';
import { Source } from '../../shared/workspace-helpers';
import type { GovernmentEntry, GovernmentRegion } from './regional-government';

function GovernmentValue({ entry }: { entry: GovernmentEntry }) {
  return (
    <div className="min-w-0 break-words">
      <p className="text-sm font-semibold text-slate-900">{entry.value}</p>
      {entry.kind && (
        <p className="mt-0.5 text-xs text-slate-600">{entry.kind}</p>
      )}
    </div>
  );
}

export function RegionalGovernmentDirectory({
  regions,
  active,
  paints,
  isEuroArea,
  onSelect,
  onShowRoster,
}: {
  regions: GovernmentRegion[];
  active?: GovernmentRegion;
  paints: Map<string, string>;
  isEuroArea: boolean;
  onSelect: (id: string) => void;
  onShowRoster: () => void;
}) {
  const [query, setQuery] = useState('');
  const title = isEuroArea ? '各成員國執政黨' : '各行政區執政黨';
  const needle = query.trim().toLocaleLowerCase();
  const visible = regions.filter(
    (region) =>
      region.name.toLocaleLowerCase().includes(needle) ||
      region.entries.some((entry) =>
        `${entry.name} ${entry.value} ${entry.kind}`
          .toLocaleLowerCase()
          .includes(needle),
      ),
  );
  return (
    <aside
      aria-label={title}
      className="min-w-0 rounded-2xl border bg-white p-4 shadow-sm"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-semibold text-slate-900">
          {active?.name ?? title}
        </h3>
        {active ? (
          <button
            type="button"
            className="text-xs font-semibold text-cyan-800 underline"
            onClick={() => onSelect('')}
          >
            查看全部地區
          </button>
        ) : (
          <p className="text-xs text-slate-500">{regions.length} 區</p>
        )}
      </div>
      {active ? (
        <>
          <ul className="mt-2 divide-y divide-slate-100" aria-live="polite">
            {active.entries.map((entry) => (
              <li key={entry.code} className="py-3">
                {active.entries.length > 1 && (
                  <p className="mb-1 text-xs text-slate-500">{entry.name}</p>
                )}
                <GovernmentValue entry={entry} />
                {entry.date && (
                  <p className="mt-1 text-xs text-slate-500">
                    資料日期 {entry.date}
                  </p>
                )}
                {entry.note && (
                  <p className="mt-1 text-xs leading-5 text-slate-600">
                    {entry.note}
                  </p>
                )}
                {!!entry.sources.length && (
                  <ul className="mt-2 space-y-1 text-xs">
                    {entry.sources.map((source) => (
                      <li key={source.url}>
                        <Source url={source.url} label={source.name} />
                      </li>
                    ))}
                  </ul>
                )}
              </li>
            ))}
          </ul>
          <button
            type="button"
            className="mt-2 text-xs font-semibold text-cyan-800 underline"
            onClick={onShowRoster}
          >
            查看此區首長名冊
          </button>
        </>
      ) : (
        <>
          <label className="relative mt-3 block">
            <Search
              aria-hidden="true"
              className="absolute left-2.5 top-2.5 h-4 w-4 text-slate-400"
            />
            <input
              type="search"
              aria-label="搜尋區域或執政黨"
              placeholder="搜尋區域或執政黨"
              className="w-full rounded-lg border py-2 pl-8 pr-2 text-sm"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
            />
          </label>
          <ul
            className="mt-3 max-h-[420px] divide-y overflow-y-auto overscroll-contain"
            aria-label="地區與政黨清單"
          >
            {visible.map((region) => (
              <li key={region.id}>
                <button
                  type="button"
                  data-government-region={region.id}
                  className="flex w-full gap-2.5 rounded-md px-1 py-2.5 text-left hover:bg-slate-50 focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-cyan-600"
                  onClick={() => onSelect(region.id)}
                >
                  <span
                    aria-hidden="true"
                    className="mt-1 h-2.5 w-2.5 shrink-0 rounded-sm border border-slate-900/15"
                    style={{ backgroundColor: paints.get(region.id) }}
                  />
                  <span className="min-w-0">
                    <span className="block text-xs text-slate-600">
                      {region.name}
                    </span>
                    {region.entries.map((entry) => (
                      <span
                        key={entry.code}
                        className="mt-0.5 block break-words text-sm font-semibold text-slate-900"
                      >
                        {region.entries.length > 1 && `${entry.name} · `}
                        {entry.value}
                        {entry.kind && (
                          <span className="ml-1 text-xs font-normal text-slate-500">
                            （{entry.kind}）
                          </span>
                        )}
                      </span>
                    ))}
                  </span>
                </button>
              </li>
            ))}
          </ul>
          {visible.length === 0 && (
            <p className="mt-2 text-sm text-slate-500">
              找不到符合的區域或政黨。
            </p>
          )}
        </>
      )}
    </aside>
  );
}
