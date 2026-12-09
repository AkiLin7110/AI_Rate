import type { BriefDriver, BriefItem } from './market-brief-types';

function Channels({ driver }: { driver: BriefDriver }) {
  return (
    <dl className="mt-3 space-y-2 text-sm leading-7 text-slate-700">
      <div>
        <dt className="font-semibold text-cyan-800">利率</dt>
        <dd>{driver.rates}</dd>
      </div>
      <div>
        <dt className="font-semibold text-cyan-800">債券</dt>
        <dd>{driver.bonds}</dd>
      </div>
      <div>
        <dt className="font-semibold text-cyan-800">匯率</dt>
        <dd>{driver.fx}</dd>
      </div>
    </dl>
  );
}

export function BriefItemImpacts({ item }: { item: BriefItem }) {
  const analysis = item.analysis;
  return (
    <details className="mt-4 rounded-xl bg-cyan-50/60 p-3">
      <summary className="cursor-pointer text-sm font-semibold text-cyan-900">
        利率、債券及匯率影響 · 條件分析
      </summary>
      <p className="mt-2 text-xs leading-6 text-slate-600">
        分析依據：{analysis?.basis || '資訊不足'}。
        {analysis?.note || '尚無足夠文字判定傳導方向。'}
      </p>
      {analysis?.drivers.map((driver) => (
        <section key={driver.id} className="mt-3 border-t border-cyan-100 pt-3">
          <h4 className="text-sm font-semibold">{driver.label}</h4>
          <p className="mt-1 text-xs text-slate-500">
            文字線索：{driver.evidence.join('、')}
          </p>
          <p className="mt-2 text-sm leading-7 text-slate-700">
            {driver.condition}
          </p>
          <Channels driver={driver} />
        </section>
      ))}
      {!analysis?.drivers.length && (
        <p className="mt-2 text-sm leading-7 text-slate-600">
          此則文字未命中可解釋的總經主題；需閱讀原文及核對市場預期，暫不判定方向。
        </p>
      )}
    </details>
  );
}

export function BriefImpactOverview({ items }: { items: BriefItem[] }) {
  const themes = new Map<
    string,
    { driver: BriefDriver; stories: BriefItem[] }
  >();
  for (const item of items) {
    for (const driver of item.analysis?.drivers || []) {
      const group = themes.get(driver.id) || { driver, stories: [] };
      group.stories.push(item);
      themes.set(driver.id, group);
    }
  }
  const groups = [...themes.values()].sort(
    (a, b) => b.stories.length - a.stories.length,
  );
  return (
    <section
      className="rounded-2xl border border-cyan-100 bg-white p-4"
      aria-label="跨資產影響整理"
    >
      <h3 className="font-semibold text-slate-900">
        全球市場新聞 · 跨資產影響整理
      </h3>
      <p className="mt-2 text-xs leading-6 text-slate-500">
        依目前篩選的 {items.length}{' '}
        則新聞整理。以下為規則式條件分析，不代表事件結果；同一新聞可能涉及多項主題，不能以則數推定方向。
      </p>
      <div className="mt-3 grid gap-3 xl:grid-cols-3">
        {groups.slice(0, 3).map(({ driver, stories }) => (
          <section
            key={driver.id}
            className="min-w-0 rounded-xl bg-slate-50 p-3"
          >
            <h4 className="text-sm font-semibold">
              {driver.label} · {stories.length} 則
            </h4>
            <p className="mt-2 text-xs leading-6 text-slate-600">
              {driver.condition}
            </p>
            <Channels driver={driver} />
            <details className="mt-3 text-xs leading-6 text-slate-500">
              <summary className="cursor-pointer">相關新聞線索</summary>
              <ul className="mt-2 space-y-2">
                {stories.slice(0, 5).map((story) => (
                  <li key={story.id}>
                    {story.source_name}：{story.title}
                  </li>
                ))}
              </ul>
              {stories.length > 5 && (
                <p>另有 {stories.length - 5} 則，請用主題篩選查看。</p>
              )}
            </details>
          </section>
        ))}
      </div>
      {groups.length > 3 && (
        <p className="mt-3 text-xs text-slate-500">
          顯示新聞最多的三項主題；其他主題可由下方篩選及個別新聞展開查看。
        </p>
      )}
      {!groups.length && (
        <p className="mt-3 text-sm text-slate-500">
          目前文字不足以整理影響，請調整篩選或更新來源。
        </p>
      )}
    </section>
  );
}
