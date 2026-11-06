import { WorkspaceDataStatus } from '@/features/data/workspace-status';
import { BacktestView } from '@/features/backtest/backtest-page';
import { TraderWorkspaceView } from '@/features/workspace/workspace-page';
import type {
  TradingTarget,
  Workspace,
} from '@/features/workspace/workspace-types';
import { Alert, AlertDescription, AlertTitle } from '@/shared/ui/alert-control';
import { CheckCircle2, XCircle } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { API, request, runDailyRefresh } from '../../shared/api-client';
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
  const navigate = (next: ViewKey) => {
    setTradingTarget(null);
    setView(next);
  };
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [sectionErrors, setSectionErrors] = useState<string[]>([]);
  const [isSidebarCollapsed, setIsSidebarCollapsed] = useState(false);
  const [overview, setOverview] = useState<Overview | null>(null);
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
        return true;
      },
      () => false,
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
        request<Overview>('/overview').catch(() => null),
        reportsLoaded,
      ]);
      setOverview(overviewResult);
      setQualityRevision((revision) => revision + 1);

      setSectionErrors(
        [overviewResult ? '' : '連線摘要', reportsOk ? '' : '券報'].filter(
          Boolean,
        ),
      );
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : '本機 API 尚未啟動');
      setWorkspace(null);
      setOverview(null);
      setDataQuality(null);
      setSectionErrors((await reportsLoaded) ? [] : ['券報']);
    } finally {
      setLoading(false);
    }
  }, []);
  useEffect(() => {
    queueMicrotask(() => void load());
  }, [load]);
  useEffect(() => {
    if (!overview?.connection.checking) return;
    let active = true;
    let attempts = 0;
    let timer: ReturnType<typeof setTimeout>;
    const controller = new AbortController();
    const poll = async () => {
      try {
        const result = await request<{ connection: Overview['connection'] }>(
          '/health',
          {
            signal: AbortSignal.any([
              controller.signal,
              AbortSignal.timeout(5000),
            ]),
          },
        );
        if (!active) return;
        if (result.connection.checking && ++attempts < 45) {
          timer = setTimeout(() => void poll(), 2000);
          return;
        }
        setOverview((current) =>
          current
            ? {
                ...current,
                connection: result.connection.checking
                  ? {
                      ...result.connection,
                      checking: false,
                      connected: false,
                      message:
                        '連線檢查逾時；請確認 Windows 與 Bloomberg 後刷新',
                    }
                  : result.connection,
              }
            : current,
        );
      } catch {
        if (active)
          setOverview((current) =>
            current
              ? {
                  ...current,
                  connection: {
                    ...current.connection,
                    checking: false,
                    connected: false,
                    message: '無法取得連線狀態，請重新載入',
                  },
                }
              : current,
          );
      }
    };
    timer = setTimeout(() => void poll(), 2000);
    return () => {
      active = false;
      clearTimeout(timer);
      controller.abort();
    };
  }, [overview?.connection.checking]);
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
              current.filter((item) => item !== '完整品質清單'),
            );
          }
        })
        .catch(() => {
          if (active)
            setSectionErrors((current) => [
              ...new Set([...current, '完整品質清單']),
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
          connected={Boolean(overview?.connection.connected)}
          connectionMessage={overview?.connection.message}
          connectionTransport={overview?.connection.transport}
          connectionChecking={overview?.connection.checking}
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
                  {sectionErrors.join('、')} 讀取失敗；其他已核實內容仍可使用。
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
            {view !== 'data' && view !== 'reports' && view !== 'backtest' && (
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
              />
            )}
            {view === 'data' && (
              <>
                <WorkspaceDataStatus api={API} />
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
