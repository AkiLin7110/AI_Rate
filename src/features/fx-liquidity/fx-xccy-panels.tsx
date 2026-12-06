import { useState } from 'react';
import { input, Panel } from '@/shared/workspace-helpers';
import {
  fundingPillars,
  pairResearchUpdates,
  seasonalViewFor,
  seasonalViews,
  tenorBoundaries,
  transmissionChannels,
  xccyProfiles,
  xccySources,
  type SeasonalDirection,
} from './fx-xccy-research';

export function PairResearchUpdate({ pair }: { pair: string }) {
  const update = pairResearchUpdates[pair];
  if (!update) return null;
  return (
    <div className="mt-4 rounded-xl border p-3 text-sm leading-relaxed">
      <h3 className="font-semibold">參考資料補充 · {pair}</h3>
      <p className="mt-1">{update.focus}</p>
      <dl className="mt-3 grid gap-3 md:grid-cols-2">
        <div>
          <dt className="text-xs text-slate-500">觀察與交叉驗證</dt>
          <dd>{update.checks}</dd>
        </div>
        <div>
          <dt className="text-xs text-slate-500">口徑與限制</dt>
          <dd>{update.caution}</dd>
        </div>
      </dl>
      <p className="mt-2 text-xs text-slate-500">來源：{update.source}</p>
    </div>
  );
}

export function XccyFramework() {
  return (
    <>
      <Panel title="三支柱：美元需求如何進入 FX Swap？">
        <p className="mb-3 text-xs text-slate-500">
          Wells Fargo · {xccySources.thematic.date} · XCCY_2 p.1–3／Figure 1 ·
          以下為報告觀點整理
        </p>
        <div className="grid gap-3 lg:grid-cols-3">
          {fundingPillars.map(([step, title, text]) => (
            <article key={step} className="rounded-xl border p-4">
              <p className="text-xs font-medium text-cyan-700">{step}</p>
              <h3 className="my-2 font-semibold">{title}</h3>
              <p className="text-sm leading-relaxed">{text}</p>
            </article>
          ))}
        </div>
        <p className="mt-3 rounded-lg border-l-4 border-cyan-500 bg-cyan-50 p-3 text-sm leading-relaxed">
          判讀順序：美元需求是否增加 → 本幣是否也需要穩定資金 →
          銀行最終採用哪個融資管道 → 檢查相同日期的 OIS-adjusted basis
          與可成交深度。 準備金下降本身不足以證明 funding squeeze。
        </p>
      </Panel>
      <Panel title="四幣別：資金管道與曲線傳導">
        <p className="mb-3 text-xs text-slate-500">
          XCCY_2 p.1–3／Figure 1 · 2027 報告預測，非即時訊號
        </p>
        <div className="grid gap-3 md:grid-cols-2">
          {xccyProfiles.map((profile) => (
            <article
              key={profile.currency}
              className="rounded-xl border p-4 text-sm leading-relaxed"
            >
              <h3 className="font-semibold">
                {profile.currency} · {profile.avenue}
              </h3>
              <dl className="mt-3 space-y-3">
                <div>
                  <dt className="text-xs text-slate-500">前端</dt>
                  <dd>{profile.front}</dd>
                </div>
                <div>
                  <dt className="text-xs text-slate-500">中長端</dt>
                  <dd>{profile.long}</dd>
                </div>
              </dl>
            </article>
          ))}
        </div>
      </Panel>
      <Panel title="長端 CCS 如何傳到短端 FX Swap">
        <p className="mb-3 text-xs text-slate-500">
          12/07 討論摘要 §1–2、§6 · 機制整理
        </p>
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
          {transmissionChannels.map(([title, text]) => (
            <article
              key={title}
              className="rounded-xl border p-3 text-sm leading-relaxed"
            >
              <h3 className="mb-2 font-semibold">{title}</h3>
              <p>{text}</p>
            </article>
          ))}
        </div>
        <dl className="mt-4 grid gap-3 lg:grid-cols-3">
          {tenorBoundaries.map(([tenor, text]) => (
            <div key={tenor} className="border-t pt-3 text-sm leading-relaxed">
              <dt className="font-semibold">{tenor}</dt>
              <dd className="mt-1">{text}</dd>
            </div>
          ))}
        </dl>
        <p className="mt-3 text-sm leading-relaxed">
          比價須對齊 CSA／抵押幣別、near／far dates、spot、ACT/360 或 ACT/365F。
          Local Funding Basis 是自訂的「FX-implied 本幣利率 − 本幣 OIS」； 市場
          CCS basis、tenor basis 與 AUD BoB 各有合約口徑，不能直接互換正負號。
        </p>
      </Panel>
      <Panel title="美元資金鏈：現金、期限與容量">
        <p className="text-sm leading-relaxed">
          公債交割／繳稅 → 銀行準備金與 TGA 變化 → Repo 現金及 dealer 容量 →
          SOFR–IORB 與 FX Swap。政府型 MMF 提供 Repo 現金；Prime MMF 的銀行
          CP／CD 額度變化則可能把銀行美元需求推向 FX Swap。
        </p>
        <p className="mt-2 text-sm leading-relaxed">
          先扣同日期 SOFR／本幣 OIS，再看 Repo 的成交量與持續性，最後以多家
          dealer 的 Bid/Ask、RFQ size、hit rate、slippage、信用額度與 quote
          validity 驗證。 Basis
          變動、深度正常時先視為價格重估；兩者同步惡化才支持資金與造市壓力並存。
        </p>
        <p className="mt-2 text-xs text-slate-500">
          來源：12/07 討論摘要 §4–5；XCCY_2 p.3
        </p>
      </Panel>
      <Panel title="參考資料與適用範圍">
        <div className="space-y-3">
          {Object.values(xccySources).map((source) => (
            <article
              key={source.title}
              className="min-w-0 border-b pb-3 text-sm last:border-0"
            >
              <h3 className="font-semibold">{source.title}</h3>
              <p className="mt-1">
                {source.date} · {source.scope}
              </p>
              <p className="mt-1 break-all text-xs text-slate-500">
                {source.file}
              </p>
            </article>
          ))}
        </div>
      </Panel>
    </>
  );
}

function Direction({ value }: { value: SeasonalDirection }) {
  return (
    <span
      className={`inline-block whitespace-nowrap rounded-md border px-2 py-1 font-medium ${value === 'up' ? 'bg-cyan-50 text-cyan-700' : 'bg-amber-50 text-amber-700'}`}
    >
      {value === 'up' ? '↑ 上行' : '↓ 下行'}
    </span>
  );
}

export function XccySeasonality({
  initialCurrency,
}: {
  initialCurrency: string;
}) {
  const [currency, setCurrency] = useState(initialCurrency);
  const [month, setMonth] = useState('all');
  const view = seasonalViewFor(currency);
  const rows =
    view?.months.filter(
      ([number]) => month === 'all' || number === Number(month),
    ) ?? [];
  return (
    <Panel title="2027 XCCY 季節性 · 月度方向與催化因素">
      <p className="mb-4 text-sm leading-relaxed">
        Wells Fargo · {xccySources.seasonal.date} 發布。方向取自各表「Our
        call」， 表示 forward XCCY basis 的預期月變動；1y1y 為 1 年後起算的 1
        年期， 3y2y、5y5y 同理。這些方向不是即期匯率或短端 FX Swap points
        的漲跌， 也不是旁欄 2022–25 歷史月均值或已驗證回測訊號。
      </p>
      <div className="mb-4 grid gap-3 sm:grid-cols-2">
        <label className="space-y-1 text-xs text-slate-500">
          <span>季節性幣別</span>
          <select
            className={input}
            aria-label="季節性幣別"
            value={currency}
            onChange={(event) => setCurrency(event.target.value)}
          >
            {['EUR', 'JPY', 'GBP', 'CAD', 'CHF', 'AUD', 'NZD', 'SGD'].map(
              (item) => (
                <option key={item} value={item}>
                  {item}
                  {item === 'NZD' || item === 'SGD' ? ' · 原報告未涵蓋' : ''}
                </option>
              ),
            )}
          </select>
        </label>
        <label className="space-y-1 text-xs text-slate-500">
          <span>季節性月份</span>
          <select
            className={input}
            aria-label="季節性月份"
            value={month}
            onChange={(event) => setMonth(event.target.value)}
          >
            <option value="all">全年 12 個月</option>
            {Array.from({ length: 12 }, (_, index) => (
              <option key={index + 1} value={index + 1}>
                2027 年 {index + 1} 月
              </option>
            ))}
          </select>
        </label>
      </div>
      {view ? (
        <>
          <p className="mb-2 text-xs text-slate-500 sm:hidden">
            左右捲動表格可查看全部天期與催化因素。
          </p>
          <section
            className="overflow-x-auto rounded-xl border"
            aria-label={`${currency} 季節性方向表`}
            // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- The overflow viewport must support keyboard scrolling on narrow screens.
            tabIndex={0}
          >
            <table className="w-full min-w-[620px] text-left text-sm">
              <caption className="border-b p-3 text-left text-xs text-slate-500">
                {currency} · Seasonality p.{view.page}–{view.page + 1}／Figure{' '}
                {view.figure} · 上行／下行指報價數值方向
              </caption>
              <thead className="bg-slate-50">
                <tr>
                  {['月份', '1y1y', '3y2y', '5y5y', '觀察催化因素（摘要）'].map(
                    (title) => (
                      <th
                        key={title}
                        scope="col"
                        className="whitespace-nowrap p-3 font-medium"
                      >
                        {title}
                      </th>
                    ),
                  )}
                </tr>
              </thead>
              <tbody>
                {rows.map(([number, one, three, five, note]) => (
                  <tr key={number} className="border-t align-top">
                    <th
                      scope="row"
                      className="whitespace-nowrap p-3 font-medium"
                    >
                      2027/{String(number).padStart(2, '0')}
                    </th>
                    {[one, three, five].map((value, index) => (
                      <td key={index} className="p-3">
                        <Direction value={value} />
                      </td>
                    ))}
                    <td className="min-w-56 p-3 leading-relaxed">{note}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
          <p className="mt-3 text-xs leading-relaxed text-slate-500">
            融資、發債與政策催化因素均按報告發布時的假設整理，須以實際公告、value
            dates 與成交深度更新。 原表與評論對個別 ES
            變化量及發債曲線描述存在差異，本頁保留逐月方向並摘要機制，不將數量差異合成即時訊號。
          </p>
        </>
      ) : (
        <output className="block rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm leading-relaxed">
          {currency}：原報告未提供 2027
          逐月方向。可回五幣對總覽查看本幣資金機制；不沿用其他幣別方向。
        </output>
      )}
      <p className="mt-4 text-xs text-slate-500">
        報告涵蓋：{seasonalViews.map((item) => item.currency).join('、')}
        。來源：{xccySources.seasonal.file}
      </p>
    </Panel>
  );
}
