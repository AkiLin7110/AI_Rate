import { WorkspaceDataStatus } from '@/features/data/workspace-status';
import { BacktestView } from '@/features/backtest/backtest-page';
import { CarryView } from '@/features/desk/carry';
import { DeskIndicatorView } from '@/features/desk/desk-indicators';
import { PricingView } from '@/features/desk/pricing';
import { SurpriseView } from '@/features/desk/surprise';
import { DailyAnomalyView } from '@/features/market/daily-anomaly-view';
import { MarketBriefView } from '@/features/market/market-brief-page';
import { FxLiquidityView } from '@/features/fx-liquidity/fx-liquidity-page';
import { FundingDashboardView } from '@/features/funding/funding-page';
import { TraderWorkspaceView } from '@/features/workspace/workspace-page';
import type {
  TradingTarget,
  Workspace,
} from '@/features/workspace/workspace-types';
import { Alert, AlertDescription, AlertTitle } from '@/shared/ui/alert-control';
import { CheckCircle2, XCircle } from 'lucide-react';
import { useCallback, useEffect, useState, useRef } from 'react';
import {
  API,
  errorMessage,
  request,
  runDailyRefresh,
} from '../../shared/api-client';
import { navItems } from '../../shared/dashboard-helpers';
import type {
  DailyRefreshScope,
  DataQualityReport,
  Overview,
  SovereignTradingTheme,
  ViewKey,
} from '../../shared/types/dashboard-types';
import { VerifiedDataView } from '../data/data-quality-panel';
import { ReportsView } from '../research/report-library';
import { Header, MobileNav, Sidebar } from './dashboard-navigation';

export function RatesDashboard() {
  const [view, setView] = useState<ViewKey>('overview');
  const [tradingTarget, setTradingTarget] = useState<TradingTarget | null>(
    null,
  );
  const [fxLiquidityPair, setFxLiquidityPair] = useState('EUR/USD');
  const navigate = (next: ViewKey) => {
    setTradingTarget(null);
    setView(next);
  };
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [sectionErrors, setSectionErrors] = useState<string[]>([]);
  const [isSidebarCollapsed, setIsSidebarCollapsed] = useState(false);
  const [connection, setConnection] = useState<Overview['connection'] | null>(
    null,
  );
  const connectionTarget =
    connection?.transport === 'ssh'
      ? `Bloomberg · SSH · 內網 Windows ${connection.host ?? ''}`.trimEnd()
      : connection?.transport === 'parallels'
        ? `Bloomberg · Parallels · ${connection.vm ?? 'Windows 虛擬機'}`
        : 'Bloomberg Desktop · 本機 Windows';
  const [reconnecting, setReconnecting] = useState(false);
  const reconnectingRef = useRef(false);
  const [reports, setReports] = useState<Record<string, unknown>[]>([]);
  const [dataQuality, setDataQuality] = useState<DataQualityReport | null>(
    null,
  );
  const [qualityLoading, setQualityLoading] = useState(false);
  const [qualityRevision, setQualityRevision] = useState(0);
  const [loading, setLoading] = useState(true);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pendingTradeThemes, setPendingTradeThemes] = useState<
    SovereignTradingTheme[]
  >([]);

  const load = useCallback(async () => {
    setLoading(true);
    // The library does not depend on market data. Start it now so a slow
    // workspace projection neither delays nor clears the report list; a failed
    // request keeps the last loaded list and the section banner reports it.
    const reportsLoaded = request<{ items: Record<string, unknown>[] }>(
      '/reports?mode=library',
      { signal: AbortSignal.timeout(15000) },
    ).then(
      ({ items }) => {
        setReports(items);
        return null;
      },
      (error) => errorMessage(error),
    );
    try {
      let w: Workspace;
      try {
        w = await request<Workspace>('/trader-workspace', {
          signal: AbortSignal.timeout(12000),
        });
      } catch {
        // Local API restart or an overloaded browser tab can interrupt one GET.
        // Retry once before clearing market data; the old values are never reused.
        await new Promise((resolve) => window.setTimeout(resolve, 500));
        w = await request<Workspace>('/trader-workspace', {
          signal: AbortSignal.timeout(12000),
        });
      }
      setWorkspace(w);
      const [overviewResult, reportsOk] = await Promise.all([
        request<Overview>('/overview').then(
          (data) => ({ data, error: null }),
          (error) => ({ data: null, error: errorMessage(error) }),
        ),
        reportsLoaded,
      ]);
      if (overviewResult.data) {
        const nextConnection = overviewResult.data.connection;
        setConnection((current) =>
          reconnectingRef.current ? current : nextConnection,
        );
      }
      setQualityRevision((revision) => revision + 1);

      setSectionErrors(
        [
          overviewResult.error ? `連線摘要：${overviewResult.error}` : '',
          reportsOk ? `券報：${reportsOk}` : '',
        ].filter(Boolean),
      );
      setError(null);
    } catch (err) {
      const reason = errorMessage(err);
      setError(reason);
      setConnection({
        connected: false,
        checking: false,
        checked_at: new Date().toISOString(),
        message: `本機服務無法讀取，Bloomberg 狀態尚未確認：${reason}`,
      });
      reconnectingRef.current = false;
      setReconnecting(false);
      setWorkspace(null);
      setDataQuality(null);
      const reportsError = await reportsLoaded;
      setSectionErrors(reportsError ? [`券報：${reportsError}`] : []);
    } finally {
      setLoading(false);
    }
  }, []);
  useEffect(() => {
    queueMicrotask(() => void load());
  }, [load]);
  const updateConnection = useCallback((next: Overview['connection']) => {
    if (!reconnectingRef.current) setConnection(next);
  }, []);
  const reconnect = async (source: 'auto' | 'ssh') => {
    if (reconnectingRef.current) return;
    reconnectingRef.current = true;
    setReconnecting(true);
    try {
      const result = await request<{ connection: Overview['connection'] }>(
        '/connection/reconnect',
        { method: 'POST', body: JSON.stringify({ source }) },
      );
      setConnection(result.connection);
      if (!result.connection.checking) {
        reconnectingRef.current = false;
        setReconnecting(false);
      }
    } catch (error) {
      setConnection((current) => ({
        ...current,
        connected: false,
        checking: false,
        message: errorMessage(error),
        checked_at: new Date().toISOString(),
      }));
      reconnectingRef.current = false;
      setReconnecting(false);
    }
  };
  useEffect(() => {
    if (!connection?.checking) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    let attempts = 0;
    const poll = async () => {
      try {
        const result = await request<{ connection: Overview['connection'] }>(
          '/health',
          { signal: controller.signal, timeoutMs: 5000 },
        );
        if (controller.signal.aborted) return;
        if (result.connection.checking && ++attempts < 45) {
          timer = setTimeout(() => void poll(), 2000);
          return;
        }
        setConnection(
          result.connection.checking
            ? {
                ...result.connection,
                checking: false,
                connected: false,
                message:
                  '連線檢查逾時，請確認 Windows 與 Bloomberg 後再次重連。',
              }
            : result.connection,
        );
      } catch (error) {
        if (controller.signal.aborted) return;
        setConnection((current) => ({
          ...current,
          checking: false,
          connected: false,
          checked_at: new Date().toISOString(),
          message: errorMessage(error),
        }));
      }
      reconnectingRef.current = false;
      setReconnecting(false);
    };
    timer = setTimeout(() => void poll(), 1000);
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [connection?.checking]);
  useEffect(() => {
    if (view !== 'data' || !workspace) return;
    let active = true;
    queueMicrotask(() => {
      if (!active) return;
      setQualityLoading(true);
      setDataQuality(null);
      void request<DataQualityReport>('/data-quality', {
        signal: AbortSignal.timeout(30000),
      })
        .then((report) => {
          if (active) {
            setDataQuality(report);
            setSectionErrors((current) =>
              current.filter((item) => !item.startsWith('完整品質清單')),
            );
          }
        })
        .catch((error) => {
          if (active)
            setSectionErrors((current) => [
              ...current.filter((item) => !item.startsWith('完整品質清單')),
              `完整品質清單：${errorMessage(error)}`,
            ]);
        })
        .finally(() => {
          if (active) setQualityLoading(false);
        });
    });
    return () => {
      active = false;
    };
  }, [view, qualityRevision, workspace]);

  const notify = (text: string) => {
    setMessage(text);
    window.setTimeout(() => setMessage(null), 3500);
  };
  const reloadAfter = async (text: string) => {
    notify(text);
    await load();
  };
  const refreshVerifiedWorkspace = async (
    scope: DailyRefreshScope,
    onProgress?: (message: string) => void,
  ) => {
    const job = await runDailyRefresh(
      'incremental',
      (progress) => {
        onProgress?.(progress.message || '正在處理刷新工作');
      },
      scope,
    );
    await load();
    if (job.status === 'failed' || job.status === 'blocked')
      throw new Error(job.message || '刷新失敗');
    if (job.status !== 'success')
      throw new Error(
        job.message || `刷新狀態：${job.status}；合格資料已重載。`,
      );
  };
  const title = navItems.find(([key]) => key === view)?.[2] ?? '總覽';
  return (
    <main className="rates-workspace min-h-screen bg-background text-foreground">
      <div
        className={`grid min-h-screen transition-all duration-300 ${isSidebarCollapsed ? 'lg:grid-cols-[72px_minmax(0,1fr)]' : 'lg:grid-cols-[248px_minmax(0,1fr)]'}`}
      >
        <Sidebar
          view={view}
          setView={navigate}
          connected={Boolean(connection?.connected)}
          connectionMessage={connection?.message}
          connectionTarget={connectionTarget}
          connectionChecking={connection?.checking}
          collapsed={isSidebarCollapsed}
          onToggleCollapse={() => setIsSidebarCollapsed((prev) => !prev)}
        />
        <section className="min-w-0">
          <Header
            title={title}
            loading={loading}
            quality={workspace?.quality}
            failed={Boolean(error)}
            asOf={workspace?.updates.day}
          />
          <MobileNav view={view} setView={navigate} />
          <div className="space-y-5 p-4 md:p-7">
            <div
              className="flex flex-wrap items-center gap-3 rounded-xl border bg-white p-3 text-sm"
              aria-label="連線控制"
            >
              <button
                disabled={loading}
                onClick={() => void load()}
                className="rounded border px-3 py-2 disabled:opacity-50"
              >
                {loading ? '正在讀取服務…' : '重新連線本機服務'}
              </button>
              <button
                disabled={reconnecting || Boolean(connection?.checking)}
                onClick={() => void reconnect('auto')}
                title="優先連線本機 Parallels，失敗時自動改用已設定的內網 Windows"
                className="rounded border px-3 py-2 disabled:opacity-50"
              >
                {reconnecting || connection?.checking
                  ? 'Bloomberg 重新連線中…'
                  : '重新連線 Bloomberg'}
              </button>
              {connection?.ssh_available && (
                <button
                  disabled={reconnecting || Boolean(connection.checking)}
                  onClick={() => void reconnect('ssh')}
                  className="rounded border px-3 py-2 disabled:opacity-50"
                >
                  連線內網 Windows BBG
                </button>
              )}
              <output className="min-w-0">
                {connection?.connected && (
                  <span className="mr-2 font-medium text-emerald-700">
                    {connectionTarget}
                  </span>
                )}
                {connection?.message}
              </output>
            </div>
            {error && (
              <Alert variant="destructive">
                <XCircle />
                <AlertTitle>資料介面暫時無法使用</AlertTitle>
                <AlertDescription>
                  {error}。為避免展示過期資料，畫面已清除；請確認本機 API
                  已啟動。
                </AlertDescription>
              </Alert>
            )}
            {sectionErrors.length > 0 && (
              <Alert variant="destructive">
                <AlertTitle>部分資料介面無法使用</AlertTitle>
                <AlertDescription>
                  {sectionErrors.map((reason) => (
                    <p key={reason}>{reason}</p>
                  ))}
                  其他已核實內容仍可使用。
                </AlertDescription>
              </Alert>
            )}
            {message && (
              <Alert className="border-emerald-200 bg-emerald-50 text-emerald-900">
                <CheckCircle2 />
                <AlertTitle>完成</AlertTitle>
                <AlertDescription>{message}</AlertDescription>
              </Alert>
            )}
            {view === 'reports' && (
              <ReportsView
                reports={reports}
                reloadAfter={reloadAfter}
                onImportThemes={(themes) => {
                  setPendingTradeThemes(themes);
                  navigate('trades');
                }}
              />
            )}
            {view === 'backtest' && <BacktestView />}
            {view === 'pricing' && <PricingView workspace={workspace} />}
            {view === 'surprise' && <SurpriseView />}
            {view === 'carry' && <CarryView />}
            {(view === 'positioning' ||
              view === 'term-premium' ||
              view === 'bond-supply') && (
              <DeskIndicatorView key={view} page={view} />
            )}
            {view === 'daily-anomalies' && <DailyAnomalyView />}
            {view === 'funding' && <FundingDashboardView />}
            {view === 'market-brief' && (
              <MarketBriefView onOpenProducts={() => navigate('products')} />
            )}
            {view === 'fx-liquidity' && (
              <FxLiquidityView
                key={fxLiquidityPair}
                api={API}
                initialPair={fxLiquidityPair}
              />
            )}
            {view !== 'data' &&
              view !== 'pricing' &&
              view !== 'surprise' &&
              view !== 'carry' &&
              view !== 'positioning' &&
              view !== 'term-premium' &&
              view !== 'bond-supply' &&
              view !== 'reports' &&
              view !== 'backtest' &&
              view !== 'daily-anomalies' &&
              view !== 'market-brief' &&
              view !== 'funding' &&
              view !== 'fx-liquidity' && (
                <TraderWorkspaceView
                  view={view}
                  data={workspace}
                  loading={loading}
                  api={API}
                  reports={reports}
                  onReload={load}
                  onRefresh={refreshVerifiedWorkspace}
                  importedReportThemes={pendingTradeThemes}
                  onReportThemesConsumed={() => setPendingTradeThemes([])}
                  tradingTarget={tradingTarget}
                  onNavigateTrade={(target) => {
                    setTradingTarget(target);
                    setView(target.view);
                  }}
                  onOpenFxLiquidity={(pair) => {
                    setFxLiquidityPair(pair);
                    navigate('fx-liquidity');
                  }}
                />
              )}
            {view === 'data' && (
              <>
                <WorkspaceDataStatus
                  api={API}
                  connection={connection}
                  onConnectionChange={updateConnection}
                />
                {qualityLoading && (
                  <output className="block rounded-xl border bg-white p-4 text-sm">
                    正在載入完整查核清單…
                  </output>
                )}
                <VerifiedDataView dataQuality={dataQuality} onReload={load} />
              </>
            )}
          </div>
        </section>
      </div>
    </main>
  );
}
