import { button } from '@/shared/workspace-helpers';
import { researchPairFor, researchPairs } from './fx-liquidity-research';
import { pairResearchUpdates } from './fx-xccy-research';

/**
 * Five-pair research card beside forward points, with separately cited XCCY
 * updates. Pairs outside the five-pair note (USD/JPY) get no card.
 */
export function FxDeskNote({
  pair,
  onSelectPair,
  available,
  onOpenLiquidity,
}: {
  pair: string;
  onSelectPair: (pair: string) => void;
  available: string[];
  onOpenLiquidity?: (pair: string) => void;
}) {
  const choices = researchPairs.filter((item) => available.includes(item.pair));
  const note = researchPairFor(pair);
  if (!choices.length) return null;
  return (
    <aside
      aria-label="FX Swap 研究重點"
      className="self-start rounded-xl border bg-slate-50 p-4 text-sm 2xl:sticky 2xl:top-24"
    >
      <h3 className="font-semibold">研究重點 · Desk 判讀</h3>
      <fieldset className="mt-2 flex flex-wrap gap-1.5">
        <legend className="sr-only">研究重點幣對</legend>
        {choices.map((item) => (
          <button
            key={item.pair}
            type="button"
            aria-pressed={item.pair === pair}
            onClick={() => onSelectPair(item.pair)}
            className={`rounded-md border px-2 py-1 text-xs ${item.pair === pair ? 'border-cyan-500 bg-cyan-100 font-medium' : 'bg-white hover:bg-slate-100'}`}
          >
            {item.pair}
          </button>
        ))}
      </fieldset>
      {note ? (
        <div className="mt-3 grid gap-2.5 md:grid-cols-2 2xl:grid-cols-1">
          <p className="text-xs text-slate-500 md:col-span-2 2xl:col-span-1">
            {note.localFront ? '本幣在前' : '本幣在後 · 反向解讀 points'} ·
            原報告 {note.page}
          </p>
          <div>
            <p className="text-xs text-slate-500">資金基準與結構</p>
            <p>{note.base}</p>
          </div>
          <div>
            <p className="text-xs text-slate-500">交易台第一優先</p>
            <p>{note.priority}</p>
          </div>
          <p className="rounded-r-lg border-l-4 border-cyan-500 bg-cyan-50 p-2.5 leading-relaxed md:col-span-2 2xl:col-span-1">
            <b className="mr-1">{note.local} Desk 快速判讀</b>
            {note.desk}
          </p>
          <div>
            <p className="text-xs text-slate-500">優先排查的錯誤</p>
            <p className="text-rose-700">{note.pitfall}</p>
          </div>
          <div className="md:col-span-2 2xl:col-span-1">
            <p className="text-xs text-slate-500">XCCY／資金機制補充</p>
            <p>{pairResearchUpdates[note.pair]?.focus}</p>
            <p className="mt-1 text-xs text-slate-500">
              來源：{pairResearchUpdates[note.pair]?.source}
            </p>
          </div>
          {onOpenLiquidity && (
            <button
              type="button"
              className={`${button} w-full self-end bg-slate-900 text-white hover:bg-slate-700`}
              onClick={() => onOpenLiquidity(note.pair)}
            >
              開啟 FX Swap 流動性 ›
            </button>
          )}
        </div>
      ) : (
        <p className="mt-3 text-xs text-slate-500">五幣對研究未涵蓋此幣對。</p>
      )}
    </aside>
  );
}
