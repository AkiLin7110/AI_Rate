import { useState } from 'react';
import {
  button,
  countryNames,
  Panel,
  SourceLinks,
} from '../../shared/workspace-helpers';
import type { VerifiedInternational } from '../workspace/workspace-types';

export function InternationalWorkspace({
  data,
}: {
  data: VerifiedInternational;
}) {
  const [tab, setTab] = useState('themes');
  const [climateCountry, setClimateCountry] = useState('US');
  const tabs = [
    ['themes', '跨境風險'],
    ['iran', '伊朗與荷莫茲'],
    ['climate', 'El Niño'],
    ['calendar', '全球行事曆'],
    ['reserves', '存底與干預'],
  ];
  const climate =
    data.climate.markets.find((row) => row.code === climateCountry) ??
    data.climate.markets[0];
  return (
    <div className="space-y-5">
      <div className="desk-panel rounded-xl border bg-white p-4 shadow-sm md:p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="text-xl font-semibold text-slate-900">
              國際政治與互動
            </h2>
            <p className="mt-1 max-w-3xl text-sm leading-6 text-slate-600">
              {data.methodology}
            </p>
          </div>
          <span className="rounded-full border border-emerald-200 bg-emerald-50 px-3 py-1 text-xs font-medium text-emerald-800">
            逐項核對完成 · {data.verified_at}
          </span>
        </div>
        <div
          className="mt-4 flex flex-wrap gap-2"
          role="tablist"
          aria-label="國際政治與互動分頁"
        >
          {tabs.map(([key, label]) => (
            <button
              key={key}
              role="tab"
              aria-selected={tab === key}
              className={`${button} ${tab === key ? 'border-slate-900 bg-slate-900 text-white hover:bg-slate-800' : ''}`}
              onClick={() => setTab(key)}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      {tab === 'themes' && (
        <div className="grid gap-4 xl:grid-cols-2">
          {data.themes.map((theme) => (
            <article
              key={theme.id}
              className="desk-panel rounded-xl border bg-white p-4 shadow-sm"
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0 basis-full sm:basis-auto sm:flex-1">
                  <p className="text-xs font-medium text-slate-500">
                    {theme.parties}
                  </p>
                  <h3 className="mt-1 font-semibold text-slate-900">
                    {theme.title}
                  </h3>
                </div>
                <div className="flex shrink-0 flex-wrap gap-1">
                  <span className="rounded-full bg-slate-100 px-2 py-1 text-xs text-slate-700">
                    {theme.status}
                  </span>
                  <span className="rounded-full bg-emerald-50 px-2 py-1 text-xs text-emerald-800">
                    來源已核對
                  </span>
                </div>
              </div>
              <p className="mt-3 text-sm leading-6 text-slate-700">
                {theme.summary}
              </p>
              <div className="mt-4 grid gap-3 md:grid-cols-2">
                <div className="rounded-lg border border-blue-100 bg-blue-50 p-3">
                  <p className="text-xs font-semibold text-blue-900">
                    Desk 分析 · 第一反應
                  </p>
                  <ul className="mt-2 list-disc space-y-1 pl-4 text-xs leading-5 text-slate-700">
                    {theme.first_move.map((x) => (
                      <li key={x}>{x}</li>
                    ))}
                  </ul>
                </div>
                <div className="rounded-lg border border-violet-100 bg-violet-50 p-3">
                  <p className="text-xs font-semibold text-violet-900">
                    Desk 分析 · Rates 傳導
                  </p>
                  <ul className="mt-2 list-disc space-y-1 pl-4 text-xs leading-5 text-slate-700">
                    {theme.rates_transmission.map((x) => (
                      <li key={x}>{x}</li>
                    ))}
                  </ul>
                </div>
              </div>
              <p className="mt-3 text-xs text-slate-600">
                <span className="font-semibold">下一個催化：</span>
                {theme.next_catalyst}
              </p>
              <p className="mt-1 text-xs text-slate-500">
                {theme.verification_scope} · {theme.verified_at}
              </p>
              <SourceLinks sources={theme.sources} />
            </article>
          ))}
        </div>
      )}

      {tab === 'iran' && (
        <div className="space-y-4">
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
            {data.iran.facts.map((fact) => (
              <article
                key={fact.label}
                className="desk-panel rounded-xl border bg-white p-4 shadow-sm"
              >
                <div className="flex items-center justify-between gap-2">
                  <p className="text-xs text-slate-500">{fact.label}</p>
                  <span className="rounded-full bg-emerald-50 px-2 py-1 text-xs text-emerald-800">
                    已核對
                  </span>
                </div>
                <p className="mt-1 text-lg font-semibold">{fact.value}</p>
                <p className="mt-2 text-xs leading-5 text-slate-600">
                  {fact.detail}
                </p>
                <a
                  href={fact.source_url}
                  target="_blank"
                  rel="noreferrer"
                  className="mt-3 inline-block text-xs text-blue-700"
                >
                  {fact.source_name} ↗
                </a>
              </article>
            ))}
          </div>
          <Panel title="Desk 監測順序">
            <ol className="grid gap-3 md:grid-cols-2">
              {data.iran.watchpoints.map((x, i) => (
                <li key={x} className="rounded-lg border p-3 text-sm">
                  <span className="mr-2 font-mono text-slate-400">
                    0{i + 1}
                  </span>
                  {x}
                </li>
              ))}
            </ol>
          </Panel>
        </div>
      )}

      {tab === 'climate' && (
        <div className="space-y-4">
          <Panel title="NOAA 官方狀態">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <p className="font-semibold text-amber-700">
                  {data.climate.official_status}
                </p>
                <p className="mt-2 max-w-3xl text-sm leading-6 text-slate-700">
                  {data.climate.headline}
                </p>
              </div>
              <div className="text-right text-xs text-slate-500">
                <p className="text-emerald-700">
                  已核對 · {data.climate.verified_at}
                </p>
                <p>發布 {data.climate.period}</p>
                <p>下次更新 {data.climate.next_update}</p>
              </div>
            </div>
            <a
              href={data.climate.source_url}
              target="_blank"
              rel="noreferrer"
              className="mt-3 inline-block text-xs text-blue-700"
            >
              {data.climate.source_name} ↗
            </a>
          </Panel>
          <Panel title="Desk 情境壓力測試（不是官方預測）">
            <div className="mb-4 flex flex-wrap gap-2">
              {data.climate.markets.map((row) => (
                <button
                  key={row.code}
                  className={`${button} ${row.code === climateCountry ? 'border-slate-900 bg-slate-900 text-white' : ''}`}
                  onClick={() => setClimateCountry(row.code)}
                >
                  {countryNames[row.code]}
                </button>
              ))}
            </div>
            {climate && (
              <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
                {[
                  ['實體渠道', climate.physical],
                  ['通膨渠道', climate.inflation],
                  ['成長渠道', climate.growth],
                  ['Rates 判讀', climate.rates],
                ].map(([label, value]) => (
                  <div
                    key={label}
                    className="rounded-lg border bg-slate-50 p-3"
                  >
                    <p className="text-xs font-semibold text-slate-500">
                      {label}
                    </p>
                    <p className="mt-2 text-sm leading-6">{value}</p>
                  </div>
                ))}
              </div>
            )}
          </Panel>
        </div>
      )}

      {tab === 'calendar' && (
        <Panel title="已核對全球行事曆">
          <div className="space-y-3">
            {data.calendar.map((event) => (
              <div
                key={event.title}
                className="grid gap-2 rounded-lg border p-3 md:grid-cols-[180px_1fr_auto] md:items-center"
              >
                <div className="font-mono text-xs text-slate-600">
                  {event.date}
                </div>
                <div>
                  <p className="text-sm font-semibold">{event.title}</p>
                  <p className="text-xs text-slate-500">
                    {event.host} · {event.market_channel}
                  </p>
                </div>
                <div className="flex flex-wrap items-center justify-end gap-2">
                  <span className="rounded-full bg-slate-100 px-2 py-1 text-xs">
                    {event.status}
                  </span>
                  <span className="rounded-full bg-emerald-50 px-2 py-1 text-xs text-emerald-800">
                    已核對
                  </span>
                  <a
                    href={event.source_url}
                    target="_blank"
                    rel="noreferrer"
                    className="text-xs text-blue-700"
                  >
                    官方來源 ↗
                  </a>
                </div>
              </div>
            ))}
          </div>
        </Panel>
      )}

      {tab === 'reserves' && (
        <div className="space-y-5">
          <Panel title="官方外匯存底／準備資產">
            <div className="grid gap-3 lg:grid-cols-2">
              {data.reserves.map((row) => (
                <article key={row.code} className="rounded-lg border p-3">
                  <div className="flex items-start justify-between gap-3">
                    <div>
                      <p className="text-xs text-slate-500">
                        {row.name} · {row.period}
                      </p>
                      <p className="mt-1 font-semibold">{row.display}</p>
                    </div>
                    <span className="rounded-full bg-emerald-50 px-2 py-1 text-xs text-emerald-800">
                      已核對
                    </span>
                  </div>
                  <p className="mt-2 text-xs leading-5 text-slate-600">
                    {row.detail}
                  </p>
                  <a
                    href={row.source_url}
                    target="_blank"
                    rel="noreferrer"
                    className="mt-2 inline-block text-xs text-blue-700"
                  >
                    {row.source_name} ↗
                  </a>
                </article>
              ))}
            </div>
          </Panel>
          <Panel title="市場干預制度">
            <div className="grid gap-4 xl:grid-cols-2">
              {data.interventions.map((row) => (
                <article key={row.code} className="rounded-lg border p-4">
                  <div className="flex items-start justify-between gap-3">
                    <div>
                      <p className="font-semibold">{row.name}</p>
                      <p className="text-xs text-slate-500">{row.regime}</p>
                    </div>
                    <span className="rounded-full bg-emerald-50 px-2 py-1 text-xs text-emerald-800">
                      已核對 · {row.verified_at}
                    </span>
                  </div>
                  <dl className="mt-3 space-y-2 text-sm">
                    <div>
                      <dt className="font-semibold">股票</dt>
                      <dd className="text-slate-600">{row.equity}</dd>
                    </div>
                    <div>
                      <dt className="font-semibold">外匯</dt>
                      <dd className="text-slate-600">{row.fx}</dd>
                    </div>
                    <div>
                      <dt className="font-semibold">債券</dt>
                      <dd className="text-slate-600">{row.bond}</dd>
                    </div>
                  </dl>
                  <SourceLinks sources={row.sources} />
                </article>
              ))}
            </div>
          </Panel>
        </div>
      )}
    </div>
  );
}
