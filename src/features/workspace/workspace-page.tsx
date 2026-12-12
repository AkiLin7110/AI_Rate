import { CentralBankForecastPaths } from '@/features/central-banks/forecast-paths';
import { MacroIntegrationGuide } from '@/features/macro/market-integration-guide';
import { MacroPolicyHeatmap } from '@/features/macro/policy-heatmap';
import { WageBargainingPanel } from '@/features/macro/wage-bargaining-panel';
import { CalendarPanel } from '@/features/calendar/calendar-panel';
import { PoliticalRiskMap } from '@/features/politics/risk-map';
import { ProductReactions } from '@/features/products/product-reactions';
import { useState } from 'react';
import {
  button,
  countryNames,
  Missing,
  Panel,
  scopes,
  Source,
} from '../../shared/workspace-helpers';
import { Communications } from '../central-banks/policy-analysis-panel';
import { EnergyRiskWorkspace } from '../energy/energy-risk-panel';
import { CountryRatesFiscal } from '../fiscal/country-ledger-panel';
import {
  EuroAreaHicpBreadthPanel,
  GdpAnnualHistory,
} from '../macro/gdp-and-inflation-panels';
import { PointCard } from '../macro/observation-card';
import { InternationalWorkspace } from '../politics/international-panel';
import { RegionalIndustryWorkspace } from '../regions/regional-industry-panel';
import { ManualWorkspace } from '../trading/manual-records-panel';
import { Today } from './today-updates';
import { CountryOverview } from './country-overview';
import type {
  RecordData,
  RefreshScope,
  TradingTarget,
  Workspace,
} from './workspace-types';

export function TraderWorkspaceView({
  view,
  data,
  loading,
  api,
  onRefresh,
  onReload,
  reports,
  importedReportThemes = [],
  onReportThemesConsumed,
  tradingTarget,
  onNavigateTrade,
  onOpenFxLiquidity,
}: {
  view: string;
  data: Workspace | null;
  loading: boolean;
  api: string;
  onRefresh: (
    scope: RefreshScope,
    onProgress?: (message: string) => void,
  ) => Promise<void>;
  onReload: () => Promise<void>;
  reports: RecordData[];
  importedReportThemes?: RecordData[];
  onReportThemesConsumed?: () => void;
  tradingTarget?: TradingTarget | null;
  onNavigateTrade?: (target: TradingTarget) => void;
  onOpenFxLiquidity?: (pair: string) => void;
}) {
  const [country, setCountry] = useState('US');
  const [tab, setTab] = useState('overview');
  const [politicalRegion, setPoliticalRegion] = useState<{
    country: string;
    id: string;
  } | null>(null);
  const [category, setCategory] = useState('inflation');
  const [overviewCountry, setOverviewCountry] = useState<string | null>(null);
  const [macroView, setMacroView] = useState<
    'indicators' | 'integration-guide' | 'wage-bargaining'
  >('indicators');
  const [runningScope, setRunningScope] = useState<RefreshScope | null>(null);
  const [notice, setNotice] = useState('');
  const [refreshProgress, setRefreshProgress] = useState('');
  const refresh = async (scope: RefreshScope) => {
    setRunningScope(scope);
    setNotice('');
    setRefreshProgress(
      scope === 'data' ? '正在建立數據更新工作' : '正在建立券報更新工作',
    );
    try {
      await onRefresh(scope, (message) => {
        setRefreshProgress(message);
        setNotice(`正在更新：${message}`);
      });
      setNotice(
        scope === 'data'
          ? '數據更新已完成，資料已重載。'
          : '券報更新已完成，報告已重載。',
      );
    } catch (e) {
      setNotice(
        e instanceof Error
          ? e.message
          : `${scope === 'data' ? '數據' : '券報'}更新失敗`,
      );
    } finally {
      setRunningScope(null);
      setRefreshProgress('');
    }
  };
  if (['positions', 'trades', 'review'].includes(view))
    return (
      <ManualWorkspace
        key={`${view}:${tradingTarget?.tradeSheetId || ''}`}
        view={view}
        api={api}
        data={data}
        onReload={onReload}
        importedReportThemes={importedReportThemes}
        onReportThemesConsumed={onReportThemesConsumed}
        tradingTarget={tradingTarget}
        onNavigateTrade={onNavigateTrade}
      />
    );

  if (view === 'products')
    return <ProductReactions api={api} onOpenFxLiquidity={onOpenFxLiquidity} />;
  if (!data)
    return loading ? (
      <output className="block desk-panel rounded-xl border bg-white p-6 text-sm text-slate-600">
        正在載入已核實資料…
      </output>
    ) : (
      <Panel title="已核實資料暫時無法載入">
        <Missing reason="本機 API 未能完成資料請求。畫面不會顯示過期數值。" />
        <button className={`${button} mt-4`} onClick={() => void onReload()}>
          重新連線
        </button>
      </Panel>
    );
  if (view === 'international')
    return <InternationalWorkspace data={data.international_events} />;
  const matching = data.series.filter((s) => s.country === country);
  const macroSeries = data.series.map((series) => ({
    country: series.country,
    category: series.category,
    seriesId: series.series_id,
    label: series.label,
    value: series.latest.value,
    unit: series.latest.unit,
    period: series.latest.period,
    cutoffPeriod: series.latest.calculation?.cutoff_period,
    sourceUrl: series.latest.source_url,
    status: series.latest.status,
    sourceFlags: series.latest.source_flags,
    releaseVintage: series.latest.release_vintage,
    history: series.history,
  }));
  const isCountryMacro = view !== 'overview';
  const schedulesOpen = isCountryMacro && macroView === 'wage-bargaining';
  const categoryTabs = (
    <nav aria-label="經濟數據分類" className="mb-4 flex flex-wrap gap-2">
      {[['heatmap', 'Heatmap'], ...Object.entries(data.categories)].map(
        ([key, label]) => {
          const selected = category === key && !schedulesOpen;
          const categoryButton = (
            <button
              key={key}
              type="button"
              className={`${button} ${selected ? 'bg-cyan-100' : ''}`}
              aria-pressed={selected}
              onClick={() => {
                setCategory(key);
                setOverviewCountry(null);
                if (isCountryMacro) setMacroView('indicators');
              }}
            >
              {label}
            </button>
          );
          if (!isCountryMacro || key !== 'surveys') return categoryButton;
          return (
            <div key={key} className="flex max-w-full flex-wrap gap-2">
              {categoryButton}
              <button
                type="button"
                className={`${button} ${schedulesOpen ? 'bg-cyan-100' : ''}`}
                aria-pressed={schedulesOpen}
                onClick={() => setMacroView('wage-bargaining')}
              >
                調薪協商排程與慣例
              </button>
            </div>
          );
        },
      )}
    </nav>
  );
  const heatmap = (
    <MacroPolicyHeatmap
      countries={view === 'overview' ? data.countries : [country]}
      series={macroSeries}
      categories={data.categories}
      asOf={data.generated_at}
      onOpenCategory={(code, selectedCategory) => {
        setCategory(selectedCategory);
        if (view === 'overview') setOverviewCountry(code);
      }}
    />
  );
  const tabs = [
    ['overview', '總覽'],
    ['macro', 'Macro'],
    ['central-bank', '央行'],
    ['forecast-paths', '央行預測路徑'],
    ['rates-fiscal', '財政'],
    ['regional', '區域與產業'],
    ['political-risk', '政治風險地圖'],
    ['energy', '能源風險'],
    ['calendar', 'Calendar'],
  ];
  return (
    <div className="space-y-5">
      <div className="desk-toolbar flex flex-wrap items-center justify-between gap-3">
        <p className="text-xs text-slate-500">
          已核實的發布資料 · 非即時行情 · 更新{' '}
          {new Date(data.generated_at).toLocaleString('zh-TW')}
        </p>
        <div className="flex flex-wrap gap-2">
          <button
            className={button}
            disabled={runningScope !== null}
            onClick={() => void refresh('data')}
          >
            {runningScope === 'data' ? '更新數據中…' : '更新數據'}
          </button>
          <button
            className={button}
            disabled={runningScope !== null}
            onClick={() => void refresh('reports')}
          >
            {runningScope === 'reports' ? '更新券報中…' : '更新券報'}
          </button>
        </div>
      </div>
      {notice && (
        <output className="block whitespace-pre-wrap rounded-lg border p-3 text-sm">
          {notice}
        </output>
      )}
      {view === 'overview' ? (
        <>
          <Today
            data={data}
            api={api}
            liveRefreshMessage={runningScope === 'data' ? refreshProgress : ''}
          />
          <Panel title="最新已核實經濟數據">
            {categoryTabs}
            {category === 'heatmap' ? (
              heatmap
            ) : (
              <>
                {overviewCountry && (
                  <div className="mb-3 flex flex-wrap items-center gap-3 text-sm text-slate-600">
                    <span>
                      {countryNames[overviewCountry]} ·{' '}
                      {data.categories[category]}
                    </span>
                    <button
                      type="button"
                      className={button}
                      onClick={() => setOverviewCountry(null)}
                    >
                      顯示所有國家
                    </button>
                  </div>
                )}
                <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
                  {data.series
                    .filter(
                      (s) =>
                        s.category === category &&
                        (!overviewCountry || s.country === overviewCountry),
                    )
                    .map((s) => (
                      <PointCard
                        key={s.country + s.series_id}
                        point={s.latest}
                        history={s.history}
                      />
                    ))}
                </div>
              </>
            )}
          </Panel>
          <Panel title="最新已核對央行決議">
            <div className="grid gap-3 md:grid-cols-3">
              {['US', 'UK', 'EA'].map((c) => {
                const r = data.decisions.find(
                  (r) =>
                    r.country === c &&
                    [
                      'reviewed_decision_facts',
                      'reviewed_summary_or_decision',
                    ].includes(r.verification_scope),
                );
                return r ? (
                  <article key={c} className="rounded-lg border p-3 text-sm">
                    <h3 className="font-semibold">
                      {countryNames[c]} · {r.date}
                    </h3>
                    <p className="my-2">{r.summary}</p>
                    <p className="text-xs">
                      {scopes[r.verification_scope]} · 核對 {r.verified_at}
                    </p>
                    <Source url={r.source_url} />
                  </article>
                ) : (
                  <Missing
                    key={c}
                    reason={`${countryNames[c]} 尚無決議證據。`}
                  />
                );
              })}
            </div>
          </Panel>
          <Panel title="研報與資料品質">
            <p className="text-sm">
              可追溯原版研報{' '}
              {reports.filter((r) => r.pdf_available && r.source_url).length}{' '}
              篇；券商原文不代表官方數據核實。
            </p>
            <details className="mt-3 text-sm">
              <summary>查看品質摘要</summary>
              <p className="mt-2">
                {data.quality.verified_observations} 筆數值已核實（含計算{' '}
                {data.quality.verified_calculated_observations} 筆）；官方缺值{' '}
                {data.quality.official_missing_observations} 筆；待核{' '}
                {data.quality.unverified_observations}{' '}
                筆。完整原因位於資料管理。
              </p>
            </details>
          </Panel>
        </>
      ) : (
        <>
          <nav
            aria-label="國家選擇"
            className="desk-country-nav flex flex-wrap gap-2"
          >
            {data.countries.map((c) => (
              <button
                key={c}
                className={`${button} ${country === c ? 'bg-cyan-100' : ''}`}
                onClick={() => {
                  setPoliticalRegion(null);
                  setCountry(c);
                }}
              >
                {countryNames[c]} {c}
              </button>
            ))}
          </nav>
          <nav
            aria-label="國家工作區"
            className="desk-tabs flex flex-wrap gap-2"
          >
            {tabs.map(([k, v]) => (
              <button
                key={k}
                className={`${button} ${tab === k ? 'bg-cyan-100' : ''}`}
                aria-pressed={tab === k}
                onClick={() => {
                  setPoliticalRegion(null);
                  setTab(k);
                }}
              >
                {v}
              </button>
            ))}
          </nav>
          {tab === 'overview' && (
            <CountryOverview
              key={country}
              country={country}
              data={data}
              series={macroSeries}
              onOpenMacro={(selectedCategory) => {
                setCategory(selectedCategory);
                setMacroView('indicators');
                setTab('macro');
              }}
              onOpenTab={setTab}
            />
          )}
          {tab === 'macro' && (
            <>
              <div className="flex flex-wrap gap-2 rounded-xl border border-slate-200 bg-slate-100 p-1.5">
                <button
                  className={`${button} ${macroView !== 'integration-guide' ? 'bg-white text-cyan-800 shadow-sm' : 'border-transparent bg-transparent text-slate-600'}`}
                  onClick={() => setMacroView('indicators')}
                  aria-pressed={macroView !== 'integration-guide'}
                >
                  指標資料
                </button>
                <button
                  className={`${button} ${macroView === 'integration-guide' ? 'border-emerald-700 bg-emerald-700 text-white shadow-sm hover:bg-emerald-800' : 'border-transparent bg-transparent font-semibold text-emerald-800'}`}
                  onClick={() => setMacroView('integration-guide')}
                  aria-pressed={macroView === 'integration-guide'}
                >
                  如何將這些指標結合起來看
                </button>
              </div>
              {macroView !== 'integration-guide' && categoryTabs}
              {macroView === 'wage-bargaining' ? (
                <WageBargainingPanel country={country} onCountry={setCountry} />
              ) : macroView === 'integration-guide' ? (
                <MacroIntegrationGuide
                  currentCode={country}
                  asOf={data.generated_at}
                  currentSeries={macroSeries.filter(
                    (series) => series.country === country,
                  )}
                />
              ) : (
                <>
                  {country === 'EA' && category !== 'heatmap' && (
                    <EuroAreaHicpBreadthPanel data={data.hicp_breadth} />
                  )}
                  {category === 'heatmap' ? (
                    heatmap
                  ) : (
                    <>
                      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
                        {matching
                          .filter((s) => s.category === category)
                          .map((s) => (
                            <PointCard
                              key={s.series_id}
                              point={s.latest}
                              history={s.history}
                            />
                          ))}
                        {country === 'US' && category === 'growth' && (
                          <GdpAnnualHistory
                            analysis={data.sovereign_context?.US?.gdp_analysis}
                          />
                        )}
                      </div>
                      {!matching.some((s) => s.category === category) && (
                        <Missing reason="此分類尚無已核實觀測。" />
                      )}
                    </>
                  )}
                </>
              )}
            </>
          )}
          {tab === 'forecast-paths' && (
            <CentralBankForecastPaths
              key={country}
              data={data.central_bank_forecasts}
              country={country}
            />
          )}
          {tab === 'central-bank' && (
            <Communications data={data} country={country} />
          )}
          {tab === 'rates-fiscal' && (
            <CountryRatesFiscal
              country={country}
              ledger={data.country_ledger}
              reviewed={data.fiscal_review}
              unavailable={data.unavailable[tab]}
              sovereignContext={data.sovereign_context?.[country]}
              taxSystem={data.tax_system?.[country]}
              playbook={data.fiscal_playbook?.[country]}
            />
          )}
          {tab === 'regional' && (
            <RegionalIndustryWorkspace
              key={country}
              data={data.regional_industry}
              snapshotData={data.regional_structure}
              country={country}
              onOpenPolitics={(id) => {
                setPoliticalRegion(id ? { country, id } : null);
                setTab('political-risk');
              }}
              review={data.regional_review?.markets[country]}
            />
          )}
          {tab === 'political-risk' && (
            <PoliticalRiskMap
              key={country}
              country={country}
              map={data.regional_industry.markets[country]?.map}
              snapshot={data.regional_structure.markets[country]}
              review={data.regional_review?.markets[country]}
              initialRegion={
                politicalRegion?.country === country
                  ? politicalRegion.id
                  : undefined
              }
            />
          )}
          {tab === 'energy' && (
            <EnergyRiskWorkspace
              monitor={data.energy_monitor}
              verifiedIran={data.international_events.iran}
              country={country}
              onCountryChange={setCountry}
            />
          )}
          {tab === 'calendar' && (
            <CalendarPanel key={country} country={country} />
          )}
          {![
            'overview',
            'macro',
            'central-bank',
            'forecast-paths',
            'rates-fiscal',
            'regional',
            'political-risk',
            'energy',
            'calendar',
          ].includes(tab) && (
            <Panel title={tabs.find(([k]) => k === tab)?.[1] ?? tab}>
              <Missing reason={data.unavailable[tab]} />
            </Panel>
          )}
        </>
      )}
    </div>
  );
}
