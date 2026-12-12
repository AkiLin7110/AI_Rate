import { Missing, Panel, Source } from '../../shared/workspace-helpers';
import type { RegionalReviewMarket } from '../workspace/workspace-types';

export function NationalPoliticalContext({
  country,
  review,
}: {
  country: string;
  review?: RegionalReviewMarket;
}) {
  const national = review?.national;
  if (!national)
    return (
      <Panel title="政治架構與執政／在野">
        <Missing reason="此市場的全國政治架構與政黨關係尚無完整留存證據；不由地方首長黨籍推定。" />
      </Panel>
    );
  return (
    <section aria-label="政治架構與執政在野">
      <Panel
        title={
          country === 'EA'
            ? '歐盟／歐元區政治架構與議會黨團'
            : '政治架構與目前執政／主要在野黨'
        }
      >
        <p className="text-xs text-slate-500">核實回查 {national.checked_at}</p>
        <p className="mt-3 text-sm font-semibold leading-6 text-slate-800">
          {national.system}
        </p>
        <div className="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
          {national.leadership.map((row) => (
            <article
              key={`${row.office}-${row.holder}`}
              className="rounded-xl border p-3"
            >
              <h3 className="text-xs text-slate-500">{row.office}</h3>
              <p className="mt-1 text-sm font-semibold">{row.holder}</p>
              {row.party && (
                <p className="mt-1 text-xs text-slate-600">{row.party}</p>
              )}
              <Source url={row.source_url} label="任職／身分來源" />
            </article>
          ))}
        </div>
        <div className="mt-3 grid gap-3 lg:grid-cols-2">
          {[
            {
              title:
                country === 'EA'
                  ? '主要議會合作／支持黨團'
                  : '現任政府／執政與支持政黨',
              rows: national.governing,
            },
            {
              title:
                country === 'EA'
                  ? '其他主要議會黨團'
                  : '主要在野黨／非政府黨團',
              rows: national.opposition,
            },
          ].map((group) => (
            <details
              key={group.title}
              aria-label={group.title}
              className="group rounded-xl border p-3"
            >
              <summary className="cursor-pointer text-sm font-semibold">
                {group.title}
                <span className="mt-1 block text-xs font-normal leading-5 text-slate-600 group-open:hidden">
                  {group.rows.map((row) => row.name).join('、') ||
                    '尚無逐項核實資料'}
                </span>
              </summary>
              <ul className="mt-2 space-y-3">
                {group.rows.map((row) => (
                  <li key={row.name}>
                    <p className="text-sm font-semibold text-slate-800">
                      {row.name}
                    </p>
                    <p className="mt-1 text-xs leading-5 text-slate-600">
                      {row.role}
                    </p>
                    <Source url={row.source_url} label="政黨角色來源" />
                  </li>
                ))}
              </ul>
              {!group.rows.length && (
                <p className="mt-2 text-xs text-slate-500">
                  尚無足以逐項列示的核實資料。
                </p>
              )}
            </details>
          ))}
        </div>
        <p className="mt-3 rounded-lg border border-amber-100 bg-amber-50 p-3 text-xs leading-6 text-amber-950">
          {national.note}
        </p>
        <details className="mt-3 text-xs">
          <summary className="cursor-pointer font-semibold text-slate-700">
            展開制度細節與核實來源
          </summary>
          {national.period && (
            <p className="mt-2 text-slate-500">{national.period}</p>
          )}
          <div className="mt-2 grid gap-3 md:grid-cols-2">
            {national.structure.map((fact) => (
              <article
                key={fact.label}
                className="rounded-lg border bg-slate-50 p-3"
              >
                <h3 className="text-sm font-semibold">{fact.label}</h3>
                <p className="mt-1 leading-5 text-slate-600">{fact.value}</p>
                <Source url={fact.source_url} label="制度來源" />
              </article>
            ))}
          </div>
          <ul className="mt-2 space-y-1">
            {national.sources.map((source) => (
              <li key={source.url}>
                <Source url={source.url} label={source.name} />
              </li>
            ))}
          </ul>
        </details>
      </Panel>
    </section>
  );
}
