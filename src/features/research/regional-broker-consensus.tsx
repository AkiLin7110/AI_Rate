import {
  regionalConsensus,
  regionalTopics,
  type RegionalRow,
} from '@/features/research/regional-consensus-model';

export function RegionalConsensus({
  rows,
  onSelect,
  period,
  staleDays,
}: {
  rows: RegionalRow[];
  onSelect: (row: RegionalRow) => void;
  period: string;
  staleDays: number | null;
}) {
  const { regions, ranked } = regionalConsensus(rows);
  return (
    <section
      data-testid="regional-consensus"
      className="min-w-0 space-y-5 rounded-xl border bg-white p-4 md:p-5"
    >
      <div>
        <h2 className="text-lg font-bold">各地區風向總覽 · 共識集中在哪裡？</h2>
        <p
          className={`mt-2 text-xs leading-relaxed ${staleDays !== null && staleDays > 3 ? 'font-medium text-amber-800' : 'text-slate-500'}`}
        >
          在庫研報期間 {period}
          {staleDays !== null && staleDays > 3
            ? ` · 最新距分析日 ${staleDays} 天，尚不足以確認今天的市場共識。`
            : ' · 研報共識候選，非即時市場訊號。'}
        </p>
        <p className="mt-2 text-xs leading-relaxed text-slate-500">
          同一期間、各地區並排比較；不跨國平均，也不把四個議題合成一個多空訊號。點選風向球查看下方策略與證據。
        </p>
      </div>
      <div
        className="grid min-w-0 gap-3 md:grid-cols-3"
        data-testid="regional-consensus-leaders"
      >
        {ranked.length ? (
          ranked.map((region) => (
            <div
              key={region.id}
              className="min-w-0 rounded-lg bg-cyan-50/70 p-3"
            >
              <p className="flex flex-wrap items-center justify-between gap-2 text-sm font-bold">
                <span>{region.label}</span>
                <span className="text-xs text-cyan-800">
                  {region.consensusTopics} 個共識候選議題
                </span>
              </p>
              <p className="mt-1 text-xs text-slate-500">
                候選支持券商 {region.supportingHouses} 家（去重）· 已有原文{' '}
                {region.coveredTopics}/4 議題
              </p>
              <div className="mt-3 space-y-2">
                {region.candidates.map(
                  (cell) =>
                    cell.row &&
                    cell.wind && (
                      <button
                        key={cell.topic.id}
                        type="button"
                        onClick={() => onSelect(cell.row!)}
                        className="block w-full text-left text-xs leading-relaxed text-cyan-900 underline decoration-cyan-200 underline-offset-4"
                      >
                        {cell.topic.label}：{cell.wind.reading} · 同向{' '}
                        {Math.max(cell.wind.left, cell.wind.right)}/
                        {cell.wind.classified} 家
                      </button>
                    ),
                )}
              </div>
            </div>
          ))
        ) : (
          <p className="text-sm text-slate-600 md:col-span-3">
            本期各地區尚未找到符合門檻的共識候選；請看下方分歧與原文覆蓋，不強行選出領先市場。
          </p>
        )}
      </div>
      <p className="text-xs leading-relaxed text-slate-500">
        候選門檻：至少兩家同向、占方向可辨識券商至少
        2/3，且無同家混合觀點。上方按候選議題數、不同支持券商數排列；不是投資優先順序。同向比例不含方向未明者，請一併看提及家數。
      </p>
      <div
        className="min-w-0 space-y-3"
        data-testid="regional-consensus-matrix"
      >
        <div className="hidden grid-cols-[90px_repeat(4,minmax(0,1fr))] gap-2 border-b pb-3 text-center text-xs font-semibold text-slate-500 lg:grid">
          <span className="text-left">地區／議題</span>
          {regionalTopics.map((topic) => (
            <span key={topic.id}>{topic.label}</span>
          ))}
        </div>
        {regions.map((region) => (
          <div
            key={region.id}
            data-market={region.id}
            className="grid min-w-0 grid-cols-2 gap-2 border-b pb-3 last:border-b-0 last:pb-0 lg:grid-cols-[90px_repeat(4,minmax(0,1fr))]"
          >
            <div className="col-span-2 flex items-center justify-between gap-2 py-2 lg:col-span-1 lg:block lg:self-center">
              <p className="text-sm font-bold">{region.label}</p>
              <p className="mt-1 text-xs text-slate-500">
                {region.consensusTopics
                  ? `${region.consensusTopics} 議題偏一致`
                  : '尚無共識候選'}
              </p>
            </div>
            {region.cells.map((cell) => {
              const row = cell.row,
                wind = cell.wind;
              if (!row || !wind)
                return (
                  <div
                    key={cell.topic.id}
                    className="flex min-h-32 flex-col items-center justify-center rounded-lg bg-slate-50 p-2 text-xs text-slate-400"
                  >
                    <p className="mb-2 font-medium text-slate-600 lg:hidden">
                      {cell.topic.label}
                    </p>
                    <span>— 無可用原文</span>
                  </div>
                );
              return (
                <button
                  key={cell.topic.id}
                  type="button"
                  data-testid="regional-wind"
                  data-row-id={row.id}
                  data-candidate={cell.candidate}
                  aria-label={`查看${region.label}${cell.topic.label}共識證據`}
                  onClick={() => onSelect(row)}
                  className={`min-w-0 rounded-lg p-2 text-center transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cyan-700 ${cell.candidate ? 'bg-cyan-50 hover:bg-cyan-100' : row.status === '存在分歧' ? 'bg-amber-50/70 hover:bg-amber-100' : 'bg-slate-50 hover:bg-slate-100'}`}
                >
                  <p className="mb-1 text-xs font-medium text-slate-600 lg:hidden">
                    {cell.topic.label}
                  </p>
                  <svg
                    viewBox="0 0 80 74"
                    aria-hidden="true"
                    className="mx-auto h-16 w-20"
                  >
                    <circle
                      cx="40"
                      cy="38"
                      r="31"
                      fill="none"
                      stroke="currentColor"
                      className="text-slate-300"
                    />
                    <ellipse
                      cx="40"
                      cy="38"
                      rx="15"
                      ry="31"
                      fill="none"
                      stroke="currentColor"
                      className="text-slate-200"
                    />
                    <ellipse
                      cx="40"
                      cy="38"
                      rx="31"
                      ry="11"
                      fill="none"
                      stroke="currentColor"
                      className="text-slate-200"
                    />
                    <path
                      d="M 40 7 V 14 M 11 27 L 17 30 M 69 27 L 63 30"
                      stroke="currentColor"
                      className="text-slate-400"
                    />
                    {wind.showNeedle && (
                      <g
                        transform={`rotate(${wind.angle} 40 38)`}
                        className={
                          cell.candidate ? 'text-cyan-700' : 'text-amber-700'
                        }
                      >
                        <path
                          d="M 40 12 L 35 39 L 40 36 L 45 39 Z"
                          fill="currentColor"
                        />
                        <path
                          d="M 40 54 L 36 39 L 40 42 L 44 39 Z"
                          fill="currentColor"
                          opacity="0.35"
                        />
                      </g>
                    )}
                    <circle
                      cx="40"
                      cy="38"
                      r={wind.showNeedle ? 3 : 10}
                      fill={wind.showNeedle ? 'currentColor' : 'none'}
                      stroke="currentColor"
                      strokeDasharray={wind.showNeedle ? undefined : '2 3'}
                      className={
                        cell.candidate ? 'text-cyan-700' : 'text-slate-400'
                      }
                    />
                  </svg>
                  <p className="break-words text-xs font-semibold text-slate-900">
                    {wind.reading}
                  </p>
                  {!!row.today_update_count && (
                    <p className="mt-1 text-[11px] font-medium text-cyan-800">
                      今日入庫／內容更新 {row.today_update_count} 篇
                    </p>
                  )}
                  <p
                    className={`mt-1 text-xs ${cell.candidate ? 'text-cyan-800' : row.status === '存在分歧' ? 'text-amber-800' : 'text-slate-500'}`}
                  >
                    {cell.candidate
                      ? '偏一致'
                      : row.status === '存在分歧'
                        ? '存在分歧'
                        : '證據不足'}
                  </p>
                  <p className="mt-1 text-[11px] leading-relaxed text-slate-500">
                    {wind.classified
                      ? `同向 ${Math.max(wind.left, wind.right)}/${wind.classified} 家`
                      : '方向未明'}{' '}
                    · 提及 {row.broker_count} 家
                  </p>
                </button>
              );
            })}
          </div>
        ))}
      </div>
      <p className="text-xs text-slate-500">
        —
        代表缺少可用原文，不代表中性。跨市場／地區未明的段落不參與地區排名，仍保留在下方詳情。
      </p>
    </section>
  );
}
