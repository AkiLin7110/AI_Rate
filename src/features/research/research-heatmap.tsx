import { fetchWithTimeout, readJson } from '@/shared/api-client';
import { CrawlerResults } from './crawler-results';
import { Badge } from '@/shared/ui/badge-control';
import { Button } from '@/shared/ui/button-control';
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/shared/ui/card-control';
import {
  Activity,
  AlertCircle,
  BarChart3,
  BookOpenText,
  Building2,
  CalendarDays,
  Check,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock,
  Copy,
  Database,
  Download,
  ExternalLink,
  FileText,
  Filter,
  Flame,
  Globe,
  History,
  Landmark,
  Layers,
  LoaderCircle,
  MapPinned,
  Pause,
  Play,
  Quote,
  RefreshCw,
  Scale,
  Search,
  ShieldAlert,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  Target,
  TrendingDown,
  TrendingUp,
  Users,
  Zap,
} from 'lucide-react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  API,
  awaitCrawlerResult,
  pollCrawlerJob,
  type CrawlerResult,
  type CrawlerStatus,
} from '../../shared/api-client';
import { reportFrequency, signed } from '../../shared/dashboard-helpers';
import type {
  ReportHeatmapData,
  SovereignTradingTheme,
  ThematicTimelineItem,
} from '../../shared/types/dashboard-types';
import { RatesStatisticsTableWidget } from './report-statistics';

const renderComparisonCell = (viewText?: string) => {
  const val = (viewText || '').trim();
  if (
    !val ||
    val === '—' ||
    val === '-' ||
    val.includes('未提及') ||
    val.includes('尚未收錄') ||
    val.includes('未專題論述') ||
    val.includes('暫無在庫研報')
  ) {
    return (
      <div className="flex items-center justify-center py-2 text-slate-400">
        <span className="font-normal text-xs tracking-wider select-none">
          —
        </span>
      </div>
    );
  }
  return (
    <p className="font-medium text-[11.5px] leading-relaxed text-slate-800">
      {val}
    </p>
  );
};

type BrokerSource =
  | 'ALL'
  | 'BARCLAYS'
  | 'HSBC'
  | 'JPM'
  | 'MS'
  | 'NOMURA'
  | 'ANZ'
  | 'SC'
  | 'BNP'
  | 'CITI'
  | 'COMMENTARY';
function brokerSource(value: string): BrokerSource {
  const source = value.toUpperCase();
  return [
    'ALL',
    'BARCLAYS',
    'HSBC',
    'JPM',
    'MS',
    'NOMURA',
    'ANZ',
    'SC',
    'BNP',
    'CITI',
    'COMMENTARY',
  ].includes(source)
    ? (source as BrokerSource)
    : 'ALL';
}
export function ReportThemesHeatmapCard({
  data,
  loading,
  error,
  onRefresh,
  timeframe = '1w',
  onChangeTimeframe,
  activeFilter,
  onSelectFilter,
  onClearFilter,
  onImportThemes,
  allThemes,
  onSelectCountry,
  selectedCountry,
  onNavigateToBroker,
  onNavigateToReport,
}: {
  data: ReportHeatmapData | null;
  loading: boolean;
  error?: string | null;
  onRefresh: () => Promise<void>;
  timeframe?: '1w' | 'all';
  onChangeTimeframe?: (tf: '1w' | 'all') => void;
  activeFilter: {
    type: 'macro' | 'strategy' | 'broker';
    id: string;
    label: string;
    themeIds: string[];
  } | null;
  onSelectFilter: (filter: {
    type: 'macro' | 'strategy' | 'broker';
    id: string;
    label: string;
    themeIds: string[];
  }) => void;
  onClearFilter: () => void;
  onImportThemes: (themes: SovereignTradingTheme[]) => void;
  allThemes: SovereignTradingTheme[];
  onSelectCountry: (country: string) => void;
  selectedCountry: string;
  onNavigateToBroker?: (
    source:
      | 'ALL'
      | 'BARCLAYS'
      | 'HSBC'
      | 'JPM'
      | 'MS'
      | 'NOMURA'
      | 'ANZ'
      | 'SC'
      | 'BNP'
      | 'CITI'
      | 'COMMENTARY',
  ) => void;
  onNavigateToReport?: (reportId: string, themeTitle?: string) => void;
}) {
  const [activeTab, setActiveTab] = useState<
    'macro' | 'strategy' | 'broker' | 'timeline' | 'radar' | 'crawler'
  >('macro');
  // Real Scraper Crawler Console state (Strictly Zero-Generator Architecture)
  const [crawlerBroker, setCrawlerBroker] = useState<string>('all');
  const [crawlerMode, setCrawlerMode] = useState<'live' | 'scan' | 'login'>(
    'live',
  );
  const [crawlerKeyword, setCrawlerKeyword] = useState<string>('');
  const [crawlerDate, setCrawlerDate] = useState<string>('');
  const [crawlerRunning, setCrawlerRunning] = useState<boolean>(false);
  const [crawlerLogs, setCrawlerLogs] = useState<string[]>([
    `[${new Date().toLocaleTimeString()}] [SYSTEM] 實時爬蟲引擎已就緒（Zero-Generator Mode 嚴禁偽造或生成假檔）。`,
    `[${new Date().toLocaleTimeString()}] [READY] 支援 Barclays (Playwright/CDP)、JPM (Selenium)、MS (Playwright)、Nomura (Playwright)、ANZ (StorageState)、HSBC (Reach)。`,
    `[${new Date().toLocaleTimeString()}] [PROMPT] 請選擇目標券商並點擊「🚀 啟動爬蟲抓取」開始執行...`,
  ]);
  const [crawlerResult, setCrawlerResult] = useState<CrawlerResult | null>(
    null,
  );
  const [crawlerStatus, setCrawlerStatus] = useState<CrawlerStatus | null>(
    null,
  );
  // Timeline & Reaction Function state (Central Bank-style Reaction Function Architecture)
  const [timelineGranularity, setTimelineGranularity] = useState<
    'daily' | 'weekly' | 'monthly'
  >('weekly');
  const [timelineWeeklyFilter, setTimelineWeeklyFilter] =
    useState<string>('ALL');
  const [timelineDailyFilter, setTimelineDailyFilter] = useState<string>('ALL');
  const [timelineMonthlyFilter, setTimelineMonthlyFilter] =
    useState<string>('ALL');
  const [timelineCountryFilter, setTimelineCountryFilter] =
    useState<string>('ALL');
  const [selectedReactionBroker, setSelectedReactionBroker] =
    useState<string>('ALL');
  const [timelineCursor, setTimelineCursor] = useState<number>(0);
  const [timelinePlaying, setTimelinePlaying] = useState<boolean>(false);
  const timelineTrackScrollRef = useRef<HTMLDivElement>(null);
  const [timelineSortOrder, setTimelineSortOrder] = useState<'desc' | 'asc'>(
    'asc',
  );
  const [selectedTimelineThemeIds, setSelectedTimelineThemeIds] = useState<
    string[]
  >([]);
  const [showParadigmTable, setShowParadigmTable] = useState<boolean>(true);
  const [comparisonBrokerView, setComparisonBrokerView] = useState<
    'ALL' | 'US' | 'EU' | 'APAC'
  >('ALL');
  const [selectedBrokerFocus, setSelectedBrokerFocus] = useState<string>('ALL');
  const [selectedReportId, setSelectedReportId] = useState<string | null>(null);
  const [copiedSection, setCopiedSection] = useState<string | null>(null);
  const [updateNotice, setUpdateNotice] = useState<string | null>(null);
  const [syncingCardBrokerId, setSyncingCardBrokerId] = useState<string | null>(
    null,
  );

  const brokerQuickOptions = [
    { id: 'ALL', label: '🌟 全市場焦點', nameZh: '各大投行總覽' },
    { id: 'barclays', label: '🏛️ 巴克萊', nameZh: 'Barclays Live' },
    { id: 'hsbc', label: '🔴 滙豐', nameZh: 'HSBC Research' },
    { id: 'jpm', label: '💼 摩根大通', nameZh: 'J.P. Morgan' },
    { id: 'ms', label: '📈 摩根士丹利', nameZh: 'Morgan Stanley' },
    { id: 'nomura', label: '⛩️ 野村', nameZh: 'Nomura Markets' },
    { id: 'anz', label: '🌏 澳紐', nameZh: 'ANZ Research' },
  ];

  const handleCopyText = useCallback((text: string, label: string) => {
    if (!text) return;
    void navigator.clipboard
      .writeText(text)
      .then(() => {
        setCopiedSection(label);
        setTimeout(() => setCopiedSection(null), 2000);
      })
      .catch(() => setUpdateNotice('複製失敗，請檢查瀏覽器剪貼簿權限。'));
  }, []);

  const currentBrokerReports = (() => {
    if (selectedBrokerFocus === 'ALL') return [];
    const bKey = selectedBrokerFocus.toLowerCase();
    return data?.market_takeaways?.broker_reports_catalog?.[bKey] || [];
  })();

  const activeZeroInf = useMemo(() => {
    if ((data?.summary?.total_reports ?? 0) === 0) return null;
    if (selectedBrokerFocus !== 'ALL') {
      const bKey = selectedBrokerFocus.toLowerCase();
      const catalog = data?.market_takeaways?.broker_reports_catalog?.[bKey];
      if (selectedReportId && catalog) {
        const found = catalog.find((r) => r.id === selectedReportId);
        if (found?.zero_inference) return found.zero_inference;
      }
      if (data?.market_takeaways?.broker_zero_inference?.[bKey]) {
        return data.market_takeaways.broker_zero_inference[bKey];
      }
      return null;
    }
    return data?.market_takeaways?.zero_inference || null;
  }, [data, selectedBrokerFocus, selectedReportId]);

  const renderHighlightedText = useCallback((text: string) => {
    if (!text) return null;
    const numRegex =
      /(\d+(?:\.\d+)?(?:\s*%(?:\/\w+)?|\s*bps?|\s*bn|\s*tn|\s*億|\s*兆|\s*m-o-m|\s*y-o-y|\s*q-o-q|\s*k\b|\s*USD|\$|\b\d{1,2}Y\b))/gi;
    const tokens = text.split(numRegex);
    return tokens.map((tok, idx) => {
      if (idx % 2 === 1) {
        return (
          <span
            key={idx}
            className="font-mono font-bold text-sky-950 bg-sky-100/90 px-1 py-0.5 rounded border border-sky-300/60 shadow-2xs text-[11px]"
          >
            {tok}
          </span>
        );
      }
      return tok;
    });
  }, []);

  const getActionBadge = useCallback((strat: string) => {
    const s = (strat || '').toLowerCase();
    if (
      s.includes('profit') ||
      s.includes('take profit') ||
      s.includes('獲利')
    ) {
      return (
        <span className="rounded bg-emerald-600 px-2 py-0.5 text-[10px] font-bold text-white tracking-wider flex items-center gap-1 shadow-2xs">
          <CheckCircle2 className="size-3" /> TAKE PROFIT 獲利了結
        </span>
      );
    }
    if (
      s.includes('short') ||
      s.includes('pay') ||
      s.includes('bear flatten')
    ) {
      return (
        <span className="rounded bg-rose-600 px-2 py-0.5 text-[10px] font-bold text-white tracking-wider flex items-center gap-1 shadow-2xs">
          <TrendingDown className="size-3" /> SHORT / PAY 偏空久期
        </span>
      );
    }
    if (
      s.includes('long') ||
      s.includes('receive') ||
      s.includes('bull steepen')
    ) {
      return (
        <span className="rounded bg-emerald-600 px-2 py-0.5 text-[10px] font-bold text-white tracking-wider flex items-center gap-1 shadow-2xs">
          <TrendingUp className="size-3" /> LONG / RECEIVE 做多天期
        </span>
      );
    }
    if (s.includes('steepener') || s.includes('steepen')) {
      return (
        <span className="rounded bg-blue-600 px-2 py-0.5 text-[10px] font-bold text-white tracking-wider shadow-2xs">
          📐 STEEPENER 曲線走陡
        </span>
      );
    }
    if (s.includes('flattener') || s.includes('flatten')) {
      return (
        <span className="rounded bg-amber-600 px-2 py-0.5 text-[10px] font-bold text-white tracking-wider shadow-2xs">
          📏 FLATTENER 曲線趨平
        </span>
      );
    }
    if (s.includes('butterfly')) {
      return (
        <span className="rounded bg-purple-600 px-2 py-0.5 text-[10px] font-bold text-white tracking-wider shadow-2xs">
          🦋 BUTTERFLY 蝶式策略
        </span>
      );
    }
    return (
      <span className="rounded bg-slate-600 px-2 py-0.5 text-[10px] font-bold text-white tracking-wider shadow-2xs">
        🛡️ MACRO THEMATIC 宏觀防禦
      </span>
    );
  }, []);

  const loadCrawlerStatus = useCallback(async () => {
    try {
      const res = await fetchWithTimeout(`${API}/crawler/status`);
      {
        const d = await readJson<CrawlerStatus>(res);
        setCrawlerStatus(d);
        if (d.last_job) setCrawlerResult(d.last_job);
      }
    } catch (e) {
      setCrawlerLogs((previous) => [
        ...previous,
        `狀態讀取失敗：${e instanceof Error ? e.message : '未知錯誤'}`,
      ]);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void fetchWithTimeout(`${API}/crawler/status`, {
      signal: controller.signal,
    })
      .then(async (res) => {
        if (res.ok) {
          const state = (await res.json()) as CrawlerStatus;
          setCrawlerStatus(state);
          if (state.last_job) {
            setCrawlerResult(state.last_job);
            if (state.last_job.state === 'running') {
              setCrawlerRunning(true);
              try {
                await pollCrawlerJob(
                  state.last_job,
                  (progress) => {
                    if (!controller.signal.aborted) setCrawlerResult(progress);
                  },
                  { signal: controller.signal },
                );
              } finally {
                if (!controller.signal.aborted) setCrawlerRunning(false);
              }
            }
          }
        }
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted)
          setCrawlerLogs([
            error instanceof Error ? error.message : '無法讀取爬蟲狀態',
          ]);
      });
    return () => controller.abort();
  }, []);

  const handleRunCrawler = async (
    overrideBroker?: string,
    overrideMode?: 'live' | 'login',
  ) => {
    const target = overrideBroker || crawlerBroker;
    const mode = overrideMode || crawlerMode;
    setCrawlerRunning(true);
    setCrawlerResult(null);
    setCrawlerLogs([
      `[${new Date().toLocaleTimeString()}] [INIT] 正在啟動爬蟲任務: broker=${target}, mode=${crawlerMode}...`,
      `[${new Date().toLocaleTimeString()}] [INFO] 嚴格執行真實爬蟲腳本（No Generator Architecture 零虛構模式）...`,
    ]);
    try {
      const res = await fetchWithTimeout(`${API}/crawler/run`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          broker_id: target,
          mode,
          keyword: crawlerKeyword,
          target_date: crawlerDate,
        }),
      });
      const data = await awaitCrawlerResult(res, (progress) => {
        setCrawlerLogs(progress.logs || []);
        setCrawlerResult(progress);
      });
      setCrawlerResult(data);
      if (data.logs && Array.isArray(data.logs)) setCrawlerLogs(data.logs);
      await loadCrawlerStatus();
      if (onRefresh) await onRefresh();
    } catch (err) {
      setCrawlerLogs((prev) => [
        ...prev,
        `[${new Date().toLocaleTimeString()}] [ERROR] 連線異常: ${err instanceof Error ? err.message : '未知連線錯誤'}`,
      ]);
    } finally {
      setCrawlerRunning(false);
    }
  };

  const countryFlag: Record<string, string> = {
    US: '🇺🇸 美國',
    EA: '🇪🇺 歐元區',
    UK: '🇬🇧 英國',
    FR: '🇫🇷 法國',
    DE: '🇩🇪 德國',
    IT: '🇮🇹 義大利',
    ES: '🇪🇸 西班牙',
    JP: '🇯🇵 日本',
    AU: '🇦🇺 澳洲',
    NZ: '🇳🇿 紐西蘭',
  };

  const getHeatBarColor = (score: number) => {
    if (score >= 90) return 'bg-gradient-to-r from-rose-500 to-amber-500';
    if (score >= 80) return 'bg-gradient-to-r from-amber-500 to-amber-400';
    return 'bg-gradient-to-r from-sky-500 to-cyan-400';
  };

  const handleImportByThemeIds = (themeIds: string[]) => {
    const matched = allThemes.filter((t) => t.id && themeIds.includes(t.id));
    if (matched.length > 0) {
      onImportThemes(matched);
    }
  };

  const handleImportTimelineItem = (item: ThematicTimelineItem) => {
    const matched = allThemes.find((t) => t.id === item.id);
    if (matched) {
      onImportThemes([matched]);
    } else {
      onImportThemes([
        {
          id: item.id,
          report_id: item.report_id,
          country: item.country,
          title: item.title,
          driver: item.driver,
          driver_zh: item.driver_zh,
          research_recommendation: item.research_recommendation,
          recommended_expression: item.recommended_expression,
          original_section: item.original_section,
          original_page: item.original_page,
          original_paragraph: item.original_paragraph,
          horizon: item.horizon,
          risk_catalyst: item.risk_catalyst,
          source: item.broker_name,
          created_at: item.date,
          updated_at: item.date,
          asset_class: 'bond',
        },
      ]);
    }
  };

  const handleBatchImportTimelineItems = (items: ThematicTimelineItem[]) => {
    const toImport: SovereignTradingTheme[] = [];
    for (const item of items) {
      const matched = allThemes.find((t) => t.id === item.id);
      if (matched) {
        toImport.push(matched);
      } else {
        toImport.push({
          id: item.id,
          report_id: item.report_id,
          country: item.country,
          title: item.title,
          driver: item.driver,
          driver_zh: item.driver_zh,
          research_recommendation: item.research_recommendation,
          recommended_expression: item.recommended_expression,
          original_section: item.original_section,
          original_page: item.original_page,
          original_paragraph: item.original_paragraph,
          horizon: item.horizon,
          risk_catalyst: item.risk_catalyst,
          source: item.broker_name,
          created_at: item.date,
          updated_at: item.date,
          asset_class: 'bond',
        });
      }
    }
    if (toImport.length > 0) {
      onImportThemes(toImport);
    }
  };

  const availableBrokers = useMemo(() => {
    const defaultBrokers = [
      { id: 'barclays', name: 'Barclays Live' },
      { id: 'jpm', name: 'J.P. Morgan' },
      { id: 'hsbc', name: 'HSBC Research' },
      { id: 'ms', name: 'Morgan Stanley' },
      { id: 'nomura', name: '野村 Nomura' },
      { id: 'anz', name: '澳盛 ANZ' },
    ];
    if (data?.broker_views && data.broker_views.length > 0) {
      return data.broker_views.map((b) => ({
        id: b.id,
        name: b.name_zh || b.broker_name,
      }));
    }
    return defaultBrokers;
  }, [data]);

  const timelineFilteredEvents = useMemo(() => {
    const all = data?.thematic_timeline?.timeline_items || [];
    let list = [...all];
    list.sort((a, b) => {
      const cmp = (a.date || '').localeCompare(b.date || '');
      if (cmp !== 0) return timelineSortOrder === 'desc' ? -cmp : cmp;
      return (a.id || '').localeCompare(b.id || '');
    });
    if (selectedReactionBroker !== 'ALL') {
      list = list.filter((i) => i.broker_id === selectedReactionBroker);
    }
    if (timelineCountryFilter !== 'ALL') {
      list = list.filter((i) => i.country === timelineCountryFilter);
    }
    if (timelineGranularity === 'weekly' && timelineWeeklyFilter !== 'ALL') {
      list = list.filter((i) => i.week_id === timelineWeeklyFilter);
    }
    if (timelineGranularity === 'daily' && timelineDailyFilter !== 'ALL') {
      list = list.filter((i) => i.date === timelineDailyFilter);
    }
    if (timelineGranularity === 'monthly' && timelineMonthlyFilter !== 'ALL') {
      list = list.filter((i) => i.month_id === timelineMonthlyFilter);
    }
    return list;
  }, [
    data?.thematic_timeline?.timeline_items,
    timelineSortOrder,
    selectedReactionBroker,
    timelineCountryFilter,
    timelineGranularity,
    timelineWeeklyFilter,
    timelineDailyFilter,
    timelineMonthlyFilter,
  ]);

  useEffect(() => {
    if (!timelinePlaying || timelineFilteredEvents.length < 2) return;
    const timer = window.setInterval(() => {
      setTimelineCursor(
        (current) => (current + 1) % timelineFilteredEvents.length,
      );
    }, 2200);
    return () => window.clearInterval(timer);
  }, [timelinePlaying, timelineFilteredEvents.length]);

  const handleStepTimeline = (direction: -1 | 1) => {
    setTimelinePlaying(false);
    setTimelineCursor((prev) => {
      const total = timelineFilteredEvents.length;
      if (total <= 1) return 0;
      return (prev + direction + total) % total;
    });
  };

  const handleToggleTimelinePlay = () => {
    if (timelineFilteredEvents.length < 2) return;
    if (!timelinePlaying) {
      if (timelineCursor >= timelineFilteredEvents.length - 1) {
        setTimelineCursor(0);
      }
      setTimelinePlaying(true);
    } else {
      setTimelinePlaying(false);
    }
  };

  useEffect(() => {
    if (timelineTrackScrollRef.current && timelineCursor > 0) {
      const activeEl = timelineTrackScrollRef.current.children[
        timelineCursor
      ] as HTMLElement | undefined;
      if (activeEl) {
        const container = timelineTrackScrollRef.current;
        const targetLeft =
          activeEl.offsetLeft -
          container.clientWidth / 2 +
          activeEl.offsetWidth / 2;
        container.scrollTo({
          left: Math.max(0, targetLeft),
          behavior: 'smooth',
        });
      }
    } else if (timelineTrackScrollRef.current && timelineCursor === 0) {
      timelineTrackScrollRef.current.scrollLeft = 0;
    }
  }, [timelineCursor]);

  useEffect(() => {
    queueMicrotask(() => {
      setTimelineCursor(0);
    });
    queueMicrotask(() => {
      setTimelinePlaying(false);
    });
  }, [
    selectedReactionBroker,
    timelineCountryFilter,
    timelineGranularity,
    timelineWeeklyFilter,
    timelineDailyFilter,
    timelineMonthlyFilter,
    timelineSortOrder,
  ]);

  const timelineDateRange = useMemo(() => {
    if (!timelineFilteredEvents.length)
      return { start: '2026-09-08', end: '2026-09-11' };
    const dates = timelineFilteredEvents
      .map((e) => e.date)
      .filter(Boolean)
      .sort();
    return {
      start: dates[0] || '2026-09-08',
      end: dates[dates.length - 1] || '2026-09-11',
    };
  }, [timelineFilteredEvents]);

  const activeReactionEvent =
    timelineFilteredEvents[
      Math.min(timelineCursor, Math.max(timelineFilteredEvents.length - 1, 0))
    ] || null;

  const defaultReactionWeights = {
    employment: 25,
    fiscal_supply: 20,
    inflation: 20,
    growth: 20,
    policy_rates: 15,
  };

  const activeReactionWeights =
    activeReactionEvent?.reaction_weights || defaultReactionWeights;
  const dominantDimKey =
    activeReactionEvent?.dominant_dimension || 'policy_rates';

  const brokerReactionDimensions: Record<
    string,
    { label: string; en: string; color: string; bg: string; border: string }
  > = {
    employment: {
      label: '勞動市場與就業防禦',
      en: 'Labor & Employment Defense',
      color: 'bg-blue-600 text-blue-900',
      bg: 'bg-blue-50',
      border: 'border-blue-200',
    },
    fiscal_supply: {
      label: '財政赤字與發債期限溢價',
      en: 'Fiscal Deficit & Term Premium',
      color: 'bg-amber-600 text-amber-900',
      bg: 'bg-amber-50',
      border: 'border-amber-200',
    },
    inflation: {
      label: '通膨黏性與打平率',
      en: 'Inflation & Breakeven',
      color: 'bg-rose-600 text-rose-900',
      bg: 'bg-rose-50',
      border: 'border-rose-200',
    },
    growth: {
      label: '實質成長與衰退避險',
      en: 'Real Growth & Growth Scare',
      color: 'bg-emerald-600 text-emerald-900',
      bg: 'bg-emerald-50',
      border: 'border-emerald-200',
    },
    policy_rates: {
      label: '政策降息與中性利率定錨',
      en: 'Policy Rates & Neutral Path',
      color: 'bg-indigo-600 text-indigo-900',
      bg: 'bg-indigo-50',
      border: 'border-indigo-200',
    },
  };

  if (!data && loading) {
    return (
      <Card className="border-0 ring-1 ring-slate-200/80 bg-white shadow-xs">
        <CardContent className="flex items-center justify-center p-8 text-slate-500 text-xs gap-2">
          <LoaderCircle className="size-4 animate-spin text-sky-600" />
          正在載入報告交易主題 HeatMap…
        </CardContent>
      </Card>
    );
  }

  if (!data) {
    return (
      <Card className="border-0 ring-1 ring-rose-200 bg-white shadow-xs">
        <CardContent className="flex flex-col items-center justify-center gap-3 p-8 text-center text-sm text-slate-600">
          <AlertCircle className="size-5 text-rose-600" />
          <p>{error || '報告交易主題暫時無法載入。'}</p>
          <Button
            type="button"
            size="sm"
            variant="outline"
            onClick={() => void onRefresh()}
          >
            <RefreshCw className="size-3.5" />
            重新載入
          </Button>
        </CardContent>
      </Card>
    );
  }

  return (
    <Card className="border-0 ring-1 ring-slate-200/80 bg-gradient-to-b from-white to-slate-50/50 shadow-sm overflow-hidden">
      <CardHeader className="border-b border-slate-100/90 pb-4 bg-white">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="space-y-1">
            <div className="flex items-center gap-2">
              <span className="flex size-7 items-center justify-center rounded-lg bg-amber-500/10 text-amber-600">
                <Flame className="size-4 fill-amber-500" />
              </span>
              <CardTitle className="text-base font-bold text-slate-900 flex items-center gap-2">
                報告交易主題
              </CardTitle>
              <Badge
                variant="outline"
                className="border-amber-200 bg-amber-50 text-amber-800 text-[10px] font-semibold px-2 py-0.5"
              >
                即時情報聚合
              </Badge>
            </div>
            <CardDescription className="text-sm text-slate-600">
              從全市場、券商、國家與時間軸四個視角查看最新研報訊號。
            </CardDescription>

            {/* 時間窗選取器：使用過去一週報告 (User Requirement 1) */}
            <div className="mt-2.5 flex flex-wrap items-center gap-2">
              <div className="flex items-center rounded-lg border border-slate-200/90 bg-slate-100/80 p-0.5 text-xs shadow-2xs">
                <button
                  type="button"
                  onClick={() => onChangeTimeframe?.('1w')}
                  className={`flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-bold transition cursor-pointer ${
                    timeframe === '1w'
                      ? 'bg-amber-500 text-white shadow-xs'
                      : 'text-slate-600 hover:text-slate-900 hover:bg-slate-200/60'
                  }`}
                  title="使用資料庫中最新 7 天發布之研報聚焦核心熱度"
                >
                  <Zap className="size-3 fill-white" />
                  <span>
                    ⚡ 過去一週研報 ({data.summary?.total_reports ?? 0} 篇 ·{' '}
                    {data.summary?.total_themes ?? 0} 筆主題)
                  </span>
                  <span className="text-[9.5px] px-1 py-0.2 rounded bg-amber-600/70 text-white font-mono font-bold">
                    預設焦點
                  </span>
                </button>
                <button
                  type="button"
                  onClick={() => onChangeTimeframe?.('all')}
                  className={`flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-medium transition cursor-pointer ${
                    timeframe === 'all'
                      ? 'bg-slate-900 text-white shadow-xs font-bold'
                      : 'text-slate-600 hover:text-slate-900 hover:bg-slate-200/60'
                  }`}
                  title="涵蓋全庫所有歷史研報"
                >
                  <BookOpenText className="size-3" />
                  <span>
                    📚 全部歷史研報 ({data.summary?.all_reports_cnt ?? 0} 篇 ·{' '}
                    {data.summary?.all_themes_cnt ?? 0} 筆主題)
                  </span>
                </button>
              </div>

              <Badge
                variant="outline"
                className="text-[11px] font-semibold text-slate-700 bg-white border-slate-200/90 py-1 shadow-2xs"
              >
                ⏱️ 熱力圖當前涵蓋：
                <span className="font-bold text-amber-900 ml-1">
                  {data.summary?.timeframe_label ||
                    (timeframe === '1w'
                      ? '過去一週 (2026-08-22 ~ 2026-08-29)'
                      : '全部歷史研報')}
                </span>
              </Badge>
            </div>
          </div>
          <div className="flex items-center gap-2">
            {data.summary?.as_of && (
              <span className="text-[11px] text-slate-400 hidden sm:inline">
                更新於 {data.summary.as_of.replace('T', ' ').slice(0, 19)}Z
              </span>
            )}
            <Button
              variant="outline"
              size="sm"
              className="h-8 gap-1.5 text-xs text-slate-700 hover:bg-slate-100"
              disabled={loading}
              onClick={() => void onRefresh()}
            >
              <RefreshCw
                className={`size-3.5 ${loading ? 'animate-spin text-sky-600' : 'text-slate-500'}`}
              />
              重新整理主題
            </Button>
          </div>
        </div>

        {/* 頂部 零推論焦點速覽 (Zero Inference Market Briefing) */}
        {data.market_takeaways && (
          <div className="hidden mt-4 rounded-xl border border-indigo-200/90 bg-gradient-to-br from-slate-50 via-indigo-50/30 to-sky-50/40 p-4 shadow-xs space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-indigo-100/80 pb-2.5">
              <div className="flex items-center gap-2">
                <div className="p-1.5 rounded-lg bg-indigo-600 text-white shadow-xs">
                  <ShieldCheck className="size-4" />
                </div>
                <div>
                  <div className="flex items-center gap-1.5">
                    <h3 className="text-xs font-bold text-slate-900 uppercase tracking-wider">
                      報告交易主題焦點擷取
                    </h3>
                    <Badge className="bg-indigo-600 text-white text-[10px] px-2 py-0.5 font-bold">
                      零推論原則 (Zero Inference)
                    </Badge>
                  </div>
                  <p className="text-[11px] text-slate-600 mt-0.5">
                    嚴格摘錄原文中明確陳述 (Explicitly Stated)
                    之觀點、數值與策略；嚴禁腦補演繹，未知即空白
                  </p>
                </div>
              </div>
              <div className="flex items-center gap-1.5">
                <Badge
                  variant="outline"
                  className="border-emerald-300 bg-emerald-50 text-emerald-800 text-[10px] font-semibold"
                >
                  ✓ 零推論原則
                </Badge>
                <Badge
                  variant="outline"
                  className="border-sky-300 bg-sky-50 text-sky-800 text-[10px] font-semibold"
                >
                  ✓ 數值全保留
                </Badge>
                <Badge
                  variant="outline"
                  className="border-purple-300 bg-purple-50 text-purple-800 text-[10px] font-semibold"
                >
                  ✓ 原文依據確證
                </Badge>
              </div>
            </div>

            {/* 各別券商研報切換工具列 (點選自動即時更新下方零推論結論) */}
            <div className="flex flex-wrap items-center justify-between gap-2 bg-white/90 p-2 rounded-lg border border-indigo-100 shadow-2xs">
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="text-[11px] font-bold text-slate-700 flex items-center gap-1 mr-1">
                  <Building2 className="size-3.5 text-indigo-600" />
                  各別券商報告焦點：
                </span>
                {brokerQuickOptions.map((opt) => {
                  const isAct =
                    selectedBrokerFocus.toLowerCase() === opt.id.toLowerCase();
                  const bView = data?.broker_views?.find(
                    (b) => b.id.toLowerCase() === opt.id.toLowerCase(),
                  );
                  const hasFlagship = bView?.has_flagship;
                  return (
                    <button
                      key={opt.id}
                      type="button"
                      onClick={() => {
                        setSelectedBrokerFocus(opt.id);
                        setSelectedReportId(null);
                      }}
                      className={`h-7 px-2.5 rounded-md text-xs font-bold transition-all cursor-pointer flex items-center gap-1 ${
                        isAct
                          ? 'bg-indigo-600 text-white shadow-xs'
                          : 'bg-slate-100/80 text-slate-700 hover:bg-slate-200 border border-slate-200/80'
                      }`}
                    >
                      <span>{opt.label}</span>
                      {hasFlagship && (
                        <span
                          className="text-[10px] text-amber-300"
                          title="包含 Rate Strategy 旗艦利率策略研報"
                        >
                          ⭐
                        </span>
                      )}
                    </button>
                  );
                })}
              </div>
            </div>

            {/* 該券商在庫研報切換器 (若有多份研報可自由切換) */}
            {currentBrokerReports.length > 1 && (
              <div className="flex items-center gap-2 overflow-x-auto p-2.5 bg-indigo-50/50 rounded-lg border border-indigo-100/80">
                <span className="text-[11px] font-bold text-indigo-900 shrink-0 flex items-center gap-1">
                  <FileText className="size-3.5 text-indigo-600" />
                  該行多篇研報切換：
                </span>
                <div className="flex items-center gap-1.5 flex-wrap">
                  {currentBrokerReports.map((rep) => {
                    const isSel =
                      selectedReportId === rep.id ||
                      (!selectedReportId &&
                        rep.id === currentBrokerReports[0].id);
                    return (
                      <button
                        key={rep.id}
                        type="button"
                        onClick={() => setSelectedReportId(rep.id)}
                        className={`h-6 px-2.5 rounded-md text-[11px] font-medium transition-all shrink-0 cursor-pointer flex items-center gap-1.5 ${
                          isSel
                            ? 'bg-indigo-700 text-white font-bold shadow-xs ring-1 ring-indigo-500'
                            : 'bg-white text-slate-700 hover:bg-indigo-100/60 hover:text-indigo-800 border border-slate-200'
                        }`}
                      >
                        {rep.is_flagship && (
                          <span className="bg-amber-400 text-amber-950 font-bold px-1.5 py-0.2 text-[9px] rounded shadow-2xs flex items-center gap-0.5">
                            ⭐ 旗艦
                          </span>
                        )}
                        <span className="truncate max-w-[260px]">
                          {rep.title}
                        </span>
                        {rep.date && (
                          <span className="opacity-75 font-mono text-[10px]">
                            ({rep.date.slice(5)})
                          </span>
                        )}
                      </button>
                    );
                  })}
                </div>
              </div>
            )}

            {updateNotice && (
              <div className="flex items-center justify-between p-2.5 rounded-lg bg-emerald-50 border border-emerald-200 text-emerald-900 text-xs font-medium animate-in fade-in">
                <span className="flex items-center gap-1.5">
                  <CheckCircle2 className="size-3.5 text-emerald-600 shrink-0" />
                  {updateNotice}
                </span>
                <button
                  type="button"
                  onClick={() => setUpdateNotice(null)}
                  className="text-emerald-700 hover:text-emerald-900 font-bold ml-2 cursor-pointer text-xs"
                >
                  ✕
                </button>
              </div>
            )}

            {(data.summary?.total_reports ?? 0) === 0 ? (
              <div className="py-10 text-center text-xs text-slate-500 bg-white/70 rounded-xl border border-dashed border-indigo-200 space-y-1.5">
                <ShieldCheck className="size-7 text-indigo-400 mx-auto opacity-70" />
                <p className="font-bold text-slate-700 text-sm">
                  目前庫存無研報，依零推論原則焦點擷取空白
                </p>
                <p className="text-[11px] text-slate-400 max-w-md mx-auto">
                  嚴格遵守 Zero-Generator
                  Architecture（零虛構架構），在無真實研報情況下不生成任何預設結論或模擬數據。
                </p>
              </div>
            ) : !activeZeroInf ? (
              <div className="py-10 text-center text-xs text-slate-500 bg-white/70 rounded-xl border border-dashed border-indigo-200 space-y-1.5">
                <Building2 className="size-7 text-indigo-400 mx-auto opacity-70" />
                <p className="font-bold text-slate-700 text-sm">
                  {brokerQuickOptions.find(
                    (o) =>
                      o.id.toLowerCase() === selectedBrokerFocus.toLowerCase(),
                  )?.nameZh || selectedBrokerFocus}{' '}
                  暫無在庫研報
                </p>
                <p className="text-[11px] text-slate-400 max-w-md mx-auto">
                  依零推論原則未知即空白；可至「外資投行研報實時爬蟲控制中心」執行真實爬蟲入庫。
                </p>
              </div>
            ) : (
              <>
                {/* 四大零推論結構卡片 */}
                <div
                  id="zero-inference-panel"
                  className="grid gap-3.5 md:grid-cols-2"
                >
                  {/* 1. 【研報核心結論】 */}
                  <div className="rounded-xl border border-blue-200 bg-white/95 p-4 shadow-2xs flex flex-col justify-between transition-all hover:shadow-xs">
                    <div>
                      <div className="flex items-center justify-between gap-2 mb-2.5 pb-2 border-b border-blue-100/80">
                        <div className="flex items-center gap-2 flex-wrap">
                          <span className="rounded bg-blue-600 px-2 py-0.5 font-mono text-[10px] font-bold tracking-wider text-white flex items-center gap-1">
                            <BookOpenText className="size-3" />
                            【研報核心結論】
                          </span>
                          {activeZeroInf?.is_flagship && (
                            <span className="rounded bg-amber-100 border border-amber-300 text-amber-900 px-2 py-0.5 font-bold text-[10px] flex items-center gap-1 shadow-2xs">
                              <span>⭐</span>
                              <span>旗艦利率策略研報</span>
                            </span>
                          )}
                          {activeZeroInf?.report_title && (
                            <span
                              className="rounded bg-slate-100 text-slate-700 px-1.5 py-0.5 text-[10px] font-medium border border-slate-200 max-w-[220px] truncate"
                              title={activeZeroInf.report_title}
                            >
                              {activeZeroInf.report_title}
                            </span>
                          )}
                        </div>
                        <button
                          type="button"
                          onClick={() =>
                            handleCopyText(
                              activeZeroInf?.core_conclusion || '',
                              'core',
                            )
                          }
                          className="flex items-center gap-1 text-[10px] text-slate-500 hover:text-indigo-600 bg-slate-100 hover:bg-indigo-50 px-1.5 py-0.5 rounded cursor-pointer transition-colors"
                          title="複製核心結論"
                        >
                          {copiedSection === 'core' ? (
                            <Check className="size-3 text-emerald-600" />
                          ) : (
                            <Copy className="size-3" />
                          )}
                          <span>
                            {copiedSection === 'core' ? '已複製' : '複製'}
                          </span>
                        </button>
                      </div>
                      <div className="p-3 rounded-lg bg-blue-50/40 border border-blue-100/60 mb-2">
                        <p className="text-xs leading-relaxed text-slate-900 font-semibold selection:bg-blue-200">
                          {renderHighlightedText(
                            activeZeroInf?.core_conclusion?.replace(
                              /^【(?:⭐\s*旗艦利率策略結論|研報核心結論)】/,
                              '',
                            ) || '研報未提供明確總結',
                          )}
                        </p>
                      </div>
                    </div>
                    <div className="flex items-center justify-between text-[11px] text-slate-400 pt-1">
                      <span className="font-mono text-[10px]">
                        精確結論（不含客套寒暄）
                      </span>
                      <span className="text-blue-600 font-medium text-[10px]">
                        Zero-Generator 提煉
                      </span>
                    </div>
                  </div>

                  {/* 2. 【關鍵論據與數值摘要】 */}
                  <div className="rounded-xl border border-cyan-200 bg-white/95 p-4 shadow-2xs flex flex-col justify-between transition-all hover:shadow-xs">
                    <div>
                      <div className="flex items-center justify-between gap-2 mb-2.5 pb-2 border-b border-cyan-100/80">
                        <span className="rounded bg-cyan-600 px-2 py-0.5 font-mono text-[10px] font-bold tracking-wider text-white flex items-center gap-1">
                          <BarChart3 className="size-3" />
                          【關鍵論據與數值摘要】
                        </span>
                        <button
                          type="button"
                          onClick={() =>
                            handleCopyText(
                              (
                                activeZeroInf?.key_arguments_and_data || []
                              ).join('\n'),
                              'args',
                            )
                          }
                          className="flex items-center gap-1 text-[10px] text-slate-500 hover:text-cyan-600 bg-slate-100 hover:bg-cyan-50 px-1.5 py-0.5 rounded cursor-pointer transition-colors"
                          title="複製論據摘要"
                        >
                          {copiedSection === 'args' ? (
                            <Check className="size-3 text-emerald-600" />
                          ) : (
                            <Copy className="size-3" />
                          )}
                          <span>
                            {copiedSection === 'args' ? '已複製' : '複製'}
                          </span>
                        </button>
                      </div>
                      <div className="text-xs leading-relaxed text-slate-800 font-medium">
                        {activeZeroInf?.key_arguments_and_data &&
                        activeZeroInf.key_arguments_and_data.length > 0 ? (
                          <ul className="space-y-2">
                            {activeZeroInf.key_arguments_and_data.map(
                              (pt, idx) => {
                                const catMatch = pt.match(
                                  /^(【[^】]+】)\s*(.*)$/,
                                );
                                const category = catMatch ? catMatch[1] : '';
                                const content = catMatch ? catMatch[2] : pt;
                                return (
                                  <li
                                    key={idx}
                                    className="flex items-start gap-2 bg-slate-50/60 p-2 rounded-lg border border-slate-100"
                                  >
                                    {category === '【通膨數據】' && (
                                      <span className="shrink-0 px-1.5 py-0.5 rounded text-[10px] font-bold bg-rose-100 text-rose-800 border border-rose-200">
                                        📊 通膨數據
                                      </span>
                                    )}
                                    {category === '【央行政策】' && (
                                      <span className="shrink-0 px-1.5 py-0.5 rounded text-[10px] font-bold bg-indigo-100 text-indigo-800 border border-indigo-200">
                                        🏛️ 央行政策
                                      </span>
                                    )}
                                    {category === '【發債與流動性】' && (
                                      <span className="shrink-0 px-1.5 py-0.5 rounded text-[10px] font-bold bg-amber-100 text-amber-800 border border-amber-200">
                                        💵 發債流動
                                      </span>
                                    )}
                                    {category === '【利差與曲線】' && (
                                      <span className="shrink-0 px-1.5 py-0.5 rounded text-[10px] font-bold bg-purple-100 text-purple-800 border border-purple-200">
                                        📈 利差曲線
                                      </span>
                                    )}
                                    {category === '【總體景氣】' && (
                                      <span className="shrink-0 px-1.5 py-0.5 rounded text-[10px] font-bold bg-emerald-100 text-emerald-800 border border-emerald-200">
                                        🌍 總體景氣
                                      </span>
                                    )}
                                    {(!category ||
                                      category === '【關鍵論據】') && (
                                      <span className="shrink-0 px-1.5 py-0.5 rounded text-[10px] font-bold bg-cyan-100 text-cyan-800 border border-cyan-200">
                                        📌 關鍵數據
                                      </span>
                                    )}
                                    <div className="flex-1 text-slate-800 leading-snug">
                                      {renderHighlightedText(content)}
                                    </div>
                                  </li>
                                );
                              },
                            )}
                          </ul>
                        ) : (
                          <p className="text-slate-500 italic p-3 text-center bg-slate-50 rounded-lg">
                            原文未提供具體量化數值
                          </p>
                        )}
                      </div>

                      {/* 若研報內文包含利率/標售統計表，以專業金融互動圖表與曲線完整保留呈現 */}
                      {activeZeroInf?.tables &&
                        activeZeroInf.tables.length > 0 && (
                          <RatesStatisticsTableWidget
                            tables={activeZeroInf.tables}
                          />
                        )}
                    </div>
                    <div className="flex items-center justify-between text-[11px] text-slate-400 pt-2 border-t border-cyan-50 mt-2">
                      <span className="font-mono text-[10px]">
                        精確數值已高亮識別 (%, bp, $)
                      </span>
                      <span className="text-cyan-700 font-medium text-[10px]">
                        無推論純客觀數據
                      </span>
                    </div>
                  </div>

                  {/* 3. 【交易或策略建議】 */}
                  <div className="rounded-xl border border-amber-200 bg-white/95 p-4 shadow-2xs flex flex-col justify-between transition-all hover:shadow-xs">
                    <div>
                      <div className="flex items-center justify-between gap-2 mb-2.5 pb-2 border-b border-amber-100/80">
                        <div className="flex items-center gap-2 flex-wrap">
                          <span className="rounded bg-amber-600 px-2 py-0.5 font-mono text-[10px] font-bold tracking-wider text-white flex items-center gap-1">
                            <Target className="size-3" />
                            【交易或策略建議】
                          </span>
                          {activeZeroInf?.is_flagship && (
                            <span className="rounded bg-amber-500 text-white px-1.5 py-0.5 font-bold text-[9px] shadow-2xs flex items-center gap-0.5">
                              ⭐ 旗艦策略指令
                            </span>
                          )}
                          {getActionBadge(
                            activeZeroInf?.strategy_recommendations || '',
                          )}
                        </div>
                        <button
                          type="button"
                          onClick={() =>
                            handleCopyText(
                              activeZeroInf?.strategy_recommendations || '',
                              'strat',
                            )
                          }
                          className="flex items-center gap-1 text-[10px] text-slate-500 hover:text-amber-600 bg-slate-100 hover:bg-amber-50 px-1.5 py-0.5 rounded cursor-pointer transition-colors"
                          title="複製交易建議"
                        >
                          {copiedSection === 'strat' ? (
                            <Check className="size-3 text-emerald-600" />
                          ) : (
                            <Copy className="size-3" />
                          )}
                          <span>
                            {copiedSection === 'strat' ? '已複製' : '複製'}
                          </span>
                        </button>
                      </div>
                      <div className="p-3.5 rounded-lg bg-amber-50/70 border border-amber-200/80 mb-2">
                        <p className="whitespace-pre-wrap text-xs leading-relaxed text-amber-950 font-bold selection:bg-amber-200">
                          {renderHighlightedText(
                            activeZeroInf?.strategy_recommendations ||
                              '無明確策略建議',
                          )}
                        </p>
                      </div>
                    </div>
                    <div className="flex items-center justify-between text-[11px] text-slate-400 pt-1">
                      <span className="font-mono text-[10px]">
                        交易指令與結構性配置
                      </span>
                      <span className="text-amber-700 font-medium text-[10px]">
                        真實研報建議（絕不虛構）
                      </span>
                    </div>
                  </div>

                  {/* 4. 【原文關鍵依據】 */}
                  <div className="rounded-xl border border-purple-200 bg-white/95 p-4 shadow-2xs flex flex-col justify-between transition-all hover:shadow-xs">
                    <div>
                      <div className="flex items-center justify-between gap-2 mb-2.5 pb-2 border-b border-purple-100/80">
                        <div className="flex items-center gap-2">
                          <span className="rounded bg-purple-600 px-2 py-0.5 font-mono text-[10px] font-bold tracking-wider text-white flex items-center gap-1">
                            <Quote className="size-3" />
                            【原文關鍵依據】
                          </span>
                          <span className="rounded bg-purple-100 text-purple-800 px-1.5 py-0.5 text-[10px] font-bold border border-purple-200">
                            逐字原文佐證
                          </span>
                        </div>
                        <button
                          type="button"
                          onClick={() =>
                            handleCopyText(
                              activeZeroInf?.quote_evidence || '',
                              'quote',
                            )
                          }
                          className="flex items-center gap-1 text-[10px] text-slate-500 hover:text-purple-600 bg-slate-100 hover:bg-purple-50 px-1.5 py-0.5 rounded cursor-pointer transition-colors"
                          title="複製原文引文"
                        >
                          {copiedSection === 'quote' ? (
                            <Check className="size-3 text-emerald-600" />
                          ) : (
                            <Copy className="size-3" />
                          )}
                          <span>
                            {copiedSection === 'quote' ? '已複製' : '複製'}
                          </span>
                        </button>
                      </div>
                      <div className="p-3.5 rounded-lg bg-slate-900 border border-slate-800 shadow-inner font-mono text-[11px] leading-relaxed text-emerald-400 italic selection:bg-emerald-900 selection:text-white">
                        <div className="flex items-start gap-1.5">
                          <span className="text-emerald-500 select-none">
                            “
                          </span>
                          <p className="flex-1 whitespace-pre-wrap">
                            {activeZeroInf?.quote_evidence
                              ?.replace(/^Quote:\s*"?/, '')
                              .replace(/"?\s*\([^)]*\)$/, '') ||
                              activeZeroInf?.quote_evidence ||
                              '原文未提及'}
                          </p>
                          <span className="text-emerald-500 select-none">
                            ”
                          </span>
                        </div>
                        <div className="text-right text-[10px] text-slate-400 font-sans mt-1.5 not-italic">
                          📍 依據來源頁碼 / 核心段落 (Page 1)
                        </div>
                      </div>
                    </div>
                    <div className="flex items-center justify-between text-[11px] text-slate-400 pt-1">
                      <span className="font-mono text-[10px]">
                        嚴格可追溯與不可竄改
                      </span>
                      <span className="text-purple-600 font-medium text-[10px]">
                        100% 原始內文匹配
                      </span>
                    </div>
                  </div>
                </div>

                {/* 下方 Top 3 細分面向 (附帶原文依據 Quote) */}
                {((data.market_takeaways?.top_macro_drivers?.length ?? 0) > 0 ||
                  (data.market_takeaways?.top_trade_expressions?.length ?? 0) >
                    0) && (
                  <div className="mt-3 grid gap-3 lg:grid-cols-2 pt-2 border-t border-indigo-100">
                    {/* Top 3 總體經濟焦點 */}
                    {(data.market_takeaways?.top_macro_drivers?.length ?? 0) >
                      0 && (
                      <div className="rounded-lg border border-slate-200/80 bg-white p-3 shadow-2xs">
                        <div className="flex items-center gap-1.5 text-xs font-bold text-slate-900 mb-2 border-b border-slate-100 pb-1.5">
                          <Landmark className="size-3.5 text-sky-600" />
                          <span>
                            a.) 總體經濟核心關注 (Explicit Macro Drivers)
                          </span>
                        </div>
                        <div className="space-y-2">
                          {data.market_takeaways.top_macro_drivers.map((d) => (
                            <div
                              key={d.rank}
                              className="flex items-start gap-2 text-xs"
                            >
                              <span className="flex size-4 shrink-0 items-center justify-center rounded-full bg-sky-100 text-[10px] font-bold text-sky-800 mt-0.5">
                                {d.rank}
                              </span>
                              <div className="min-w-0 flex-1 space-y-1">
                                <div className="flex items-center justify-between gap-1 flex-wrap">
                                  <span className="font-semibold text-slate-900">
                                    {d.dimension}
                                  </span>
                                  <span className="text-[10px] px-1.5 py-0.2 rounded bg-amber-50 text-amber-800 border border-amber-200 font-medium">
                                    {d.bias}
                                  </span>
                                </div>
                                <p className="text-[11px] text-slate-600 leading-snug">
                                  {d.detail}
                                </p>
                                {d.quote && (
                                  <p className="text-[10px] font-mono text-slate-500 italic bg-slate-50 p-1 rounded border border-slate-100">
                                    &quot;{d.quote}&quot;
                                  </p>
                                )}
                              </div>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}

                    {/* Top 3 推薦策略表達 */}
                    {(data.market_takeaways?.top_trade_expressions?.length ??
                      0) > 0 && (
                      <div className="rounded-lg border border-slate-200/80 bg-white p-3 shadow-2xs">
                        <div className="flex items-center gap-1.5 text-xs font-bold text-slate-900 mb-2 border-b border-slate-100 pb-1.5">
                          <Target className="size-3.5 text-amber-600" />
                          <span>
                            b.) 交易台主流策略表達 (Explicit Recommended
                            Strategies)
                          </span>
                        </div>
                        <div className="space-y-2">
                          {data.market_takeaways.top_trade_expressions.map(
                            (s) => (
                              <div
                                key={s.rank}
                                className="flex items-start gap-2 text-xs"
                              >
                                <span className="flex size-4 shrink-0 items-center justify-center rounded-full bg-amber-100 text-[10px] font-bold text-amber-900 mt-0.5">
                                  {s.rank}
                                </span>
                                <div className="min-w-0 flex-1 space-y-1">
                                  <div className="flex items-center justify-between gap-1 flex-wrap">
                                    <span className="font-semibold text-slate-900">
                                      {s.strategy}
                                    </span>
                                    <span className="text-[10px] px-1.5 py-0.2 rounded bg-sky-50 text-sky-800 border border-sky-200 font-medium">
                                      {s.horizon}
                                    </span>
                                  </div>
                                  <p className="text-[11px] text-cyan-950 font-mono font-medium leading-snug bg-cyan-50/60 rounded px-1.5 py-0.5 border border-cyan-200/70">
                                    {s.expression}
                                  </p>
                                  {s.quote && (
                                    <p className="text-[10px] font-mono text-slate-500 italic bg-slate-50 p-1 rounded border border-slate-100">
                                      &quot;{s.quote}&quot;
                                    </p>
                                  )}
                                </div>
                              </div>
                            ),
                          )}
                        </div>
                      </div>
                    )}
                  </div>
                )}
              </>
            )}
          </div>
        )}
      </CardHeader>

      {
        <CardContent className="p-4 space-y-4">
          {/* 維度選擇 Tabs & Active Filter */}
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 pb-3">
            <div className="flex flex-wrap items-center gap-2">
              <Button
                size="sm"
                variant={activeTab === 'macro' ? 'default' : 'outline'}
                className={`h-9 px-4 text-sm font-semibold gap-1.5 ${
                  activeTab === 'macro'
                    ? 'bg-slate-900 text-white'
                    : 'bg-white text-slate-700 border-slate-200 hover:bg-slate-100'
                }`}
                onClick={() => setActiveTab('macro')}
              >
                <Globe className="size-4" />
                全市場
              </Button>
              <Button
                size="sm"
                variant={activeTab === 'broker' ? 'default' : 'outline'}
                className={`h-9 px-4 text-sm font-semibold gap-1.5 ${
                  activeTab === 'broker'
                    ? 'bg-slate-900 text-white shadow-2xs'
                    : 'bg-white text-slate-700 border-slate-200 hover:bg-slate-100'
                }`}
                onClick={() => setActiveTab('broker')}
              >
                <Building2 className="size-4" />
                按券商 ({data.broker_views?.length ?? 0})
              </Button>
              <Button
                size="sm"
                variant={activeTab === 'radar' ? 'default' : 'outline'}
                className={`h-9 px-4 text-sm font-semibold gap-1.5 ${
                  activeTab === 'radar'
                    ? 'bg-slate-900 text-white'
                    : 'bg-white text-slate-700 border-slate-200 hover:bg-slate-100'
                }`}
                onClick={() => setActiveTab('radar')}
              >
                <MapPinned className="size-4" />
                按國家 ({Object.keys(data.country_focus_matrix || {}).length})
              </Button>
              <Button
                size="sm"
                variant={activeTab === 'timeline' ? 'default' : 'outline'}
                className={`h-9 px-4 text-sm font-semibold gap-1.5 ${
                  activeTab === 'timeline'
                    ? 'bg-slate-900 text-white shadow-2xs'
                    : 'bg-white text-slate-700 border-slate-200 hover:bg-slate-100'
                }`}
                onClick={() => setActiveTab('timeline')}
              >
                <History className="size-4" />
                主題時間軸 (
                {data.thematic_timeline?.timeline_items?.length ?? 0})
              </Button>
            </div>

            {activeFilter && (
              <div className="flex items-center gap-2 rounded-lg border border-cyan-300 bg-cyan-50 px-3 py-1 text-xs text-cyan-950">
                <Filter className="size-3.5 text-cyan-700" />
                <span>
                  目前篩選：
                  <strong className="text-cyan-900">
                    {activeFilter.label}
                  </strong>{' '}
                  ({activeFilter.themeIds.length} 個主題)
                </span>
                <Button
                  variant="ghost"
                  size="sm"
                  className="h-6 px-1.5 text-xs text-cyan-800 hover:bg-cyan-100 font-semibold"
                  onClick={onClearFilter}
                >
                  清除篩選
                </Button>
              </div>
            )}
          </div>

          {/* Tab a.) 經濟驅動維度 */}
          {activeTab === 'macro' && (
            <div className="grid gap-3.5 md:grid-cols-2 lg:grid-cols-3">
              {!data.macro_themes || data.macro_themes.length === 0 ? (
                <div className="col-span-full py-12 text-center text-xs text-slate-400">
                  目前資料庫無研報，暫無經濟驅動熱度維度
                </div>
              ) : (
                data.macro_themes.map((m) => {
                  const isSelected = activeFilter?.id === m.id;
                  return (
                    <div
                      key={m.id}
                      className={`flex flex-col justify-between rounded-xl border p-4 transition-all ${
                        isSelected
                          ? 'border-sky-500 bg-sky-50/50 ring-2 ring-sky-200 shadow-sm'
                          : 'border-slate-200 bg-white hover:border-sky-300 hover:shadow-xs'
                      }`}
                    >
                      <div className="space-y-2.5">
                        {/* Header */}
                        <div className="flex items-start justify-between gap-2">
                          <div>
                            <div className="flex items-center gap-1.5">
                              <h4 className="text-sm font-bold text-slate-900">
                                {m.name_zh}
                              </h4>
                            </div>
                            <p className="text-[11px] text-slate-500 font-mono">
                              {m.name_en}
                            </p>
                          </div>
                          <div className="text-right">
                            <div className="flex items-center gap-1">
                              <span className="text-sm font-black text-slate-900">
                                {m.heat_score}
                              </span>
                              <span className="text-[10px] text-slate-400 font-semibold">
                                /100
                              </span>
                            </div>
                            <span className="inline-block text-[9px] font-bold px-1.5 py-0.2 rounded bg-slate-100 text-slate-700">
                              {m.heat_level}
                            </span>
                          </div>
                        </div>

                        {/* Progress Bar */}
                        <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-100">
                          <div
                            className={`h-full ${getHeatBarColor(m.heat_score)}`}
                            style={{ width: `${m.heat_score}%` }}
                          />
                        </div>

                        {/* Meta info tags */}
                        <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                          <span className="rounded bg-slate-100 px-2 py-0.5 text-slate-700 font-medium">
                            涉及天期：
                            <strong className="text-slate-900">
                              {m.affected_tenors}
                            </strong>
                          </span>
                          <span className="rounded bg-sky-50 px-2 py-0.5 text-sky-800 border border-sky-100 font-medium">
                            提及 {m.mention_count} 次
                          </span>
                        </div>

                        {/* Affected Countries */}
                        <div className="flex flex-wrap items-center gap-1">
                          <span className="text-[11px] text-slate-500 font-medium mr-1">
                            受影響市場:
                          </span>
                          {m.affected_countries.map((c) => (
                            <Badge
                              key={c}
                              variant="outline"
                              className="text-[10px] bg-slate-50 font-bold px-1.5 py-0 text-slate-700 border-slate-200"
                            >
                              {countryFlag[c] || c}
                            </Badge>
                          ))}
                        </div>

                        {/* Consensus Bias */}
                        <div className="rounded-lg border border-amber-200/70 bg-amber-50/50 p-2.5 text-xs text-amber-950">
                          <span className="font-bold text-amber-900">
                            市場共識觀點：
                          </span>
                          <p className="mt-0.5 leading-relaxed text-amber-900/90">
                            {m.consensus_bias}
                          </p>
                        </div>

                        {/* Key Quotes/Drivers */}
                        {m.key_drivers && m.key_drivers.length > 0 && (
                          <div className="space-y-1 text-[11px] text-slate-600 border-t border-slate-100 pt-2">
                            <span className="font-semibold text-slate-700 block">
                              最新研報論點節錄：
                            </span>
                            {m.key_drivers.map((d, i) => (
                              <p
                                key={i}
                                className="line-clamp-2 leading-relaxed bg-slate-50 p-1.5 rounded border border-slate-100 text-slate-700"
                              >
                                • {d}
                              </p>
                            ))}
                          </div>
                        )}
                      </div>

                      {/* Actions */}
                      <div className="mt-3.5 pt-2.5 border-t border-slate-100 flex items-center justify-between gap-2">
                        <Button
                          size="sm"
                          variant={isSelected ? 'default' : 'outline'}
                          className={`h-7 text-xs flex-1 ${
                            isSelected
                              ? 'bg-sky-700 text-white'
                              : 'border-sky-200 text-sky-800 hover:bg-sky-50'
                          }`}
                          onClick={() => {
                            if (isSelected) onClearFilter();
                            else
                              onSelectFilter({
                                type: 'macro',
                                id: m.id,
                                label: m.name_zh,
                                themeIds: m.theme_ids,
                              });
                          }}
                        >
                          <Filter className="size-3" />
                          {isSelected
                            ? '取消篩選'
                            : `過濾下方主題 (${m.theme_ids.length})`}
                        </Button>
                        {m.theme_ids.length > 0 && (
                          <Button
                            size="sm"
                            variant="ghost"
                            className="h-7 text-xs text-slate-600 hover:text-sky-800 hover:bg-sky-50"
                            title="將此經濟面向關聯主題送往 Trade Sheet"
                            onClick={() => handleImportByThemeIds(m.theme_ids)}
                          >
                            <FileText className="size-3 mr-1" />
                            送 Trade Sheet
                          </Button>
                        )}
                      </div>
                    </div>
                  );
                })
              )}
            </div>
          )}

          {/* Tab b.) 建議策略維度 */}
          {activeTab === 'macro' && (
            <div className="grid gap-3.5 md:grid-cols-2 lg:grid-cols-3">
              {!data.strategy_themes || data.strategy_themes.length === 0 ? (
                <div className="col-span-full py-12 text-center text-xs text-slate-400">
                  目前資料庫無研報，暫無建議策略維度
                </div>
              ) : (
                data.strategy_themes.map((s) => {
                  const isSelected = activeFilter?.id === s.id;
                  return (
                    <div
                      key={s.id}
                      className={`flex flex-col justify-between rounded-xl border p-4 transition-all ${
                        isSelected
                          ? 'border-amber-500 bg-amber-50/50 ring-2 ring-amber-200 shadow-sm'
                          : 'border-slate-200 bg-white hover:border-amber-300 hover:shadow-xs'
                      }`}
                    >
                      <div className="space-y-2.5">
                        {/* Header */}
                        <div className="flex items-start justify-between gap-2">
                          <div>
                            <div className="flex items-center gap-1.5">
                              <h4 className="text-sm font-bold text-slate-900">
                                {s.name_zh}
                              </h4>
                            </div>
                            <p className="text-[11px] text-slate-500 font-mono">
                              {s.name_en}
                            </p>
                          </div>
                          <div className="text-right">
                            <div className="flex items-center gap-1">
                              <span className="text-sm font-black text-slate-900">
                                {s.heat_score}
                              </span>
                              <span className="text-[10px] text-slate-400 font-semibold">
                                /100
                              </span>
                            </div>
                            <span className="inline-block text-[9px] font-bold px-1.5 py-0.2 rounded bg-amber-100 text-amber-900">
                              {s.heat_level}
                            </span>
                          </div>
                        </div>

                        {/* Progress Bar */}
                        <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-100">
                          <div
                            className={`h-full ${getHeatBarColor(s.heat_score)}`}
                            style={{ width: `${s.heat_score}%` }}
                          />
                        </div>

                        {/* Meta info tags */}
                        <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                          <Badge
                            variant="outline"
                            className="text-[10px] bg-slate-50 text-slate-700 font-medium"
                          >
                            分類: {s.category}
                          </Badge>
                          <Badge
                            variant="outline"
                            className="text-[10px] bg-amber-50 text-amber-800 border-amber-200 font-semibold"
                          >
                            建議天期：{s.typical_horizon}
                          </Badge>
                        </div>

                        {/* Countries */}
                        <div className="flex flex-wrap items-center gap-1">
                          <span className="text-[11px] text-slate-500 font-medium mr-1">
                            適用市場:
                          </span>
                          {s.countries.map((c) => (
                            <Badge
                              key={c}
                              variant="outline"
                              className="text-[10px] bg-slate-50 font-bold px-1.5 py-0 text-slate-700 border-slate-200"
                            >
                              {countryFlag[c] || c}
                            </Badge>
                          ))}
                        </div>

                        {/* Dominant Expressions */}
                        <div className="rounded-lg border border-cyan-200 bg-cyan-50/70 p-2.5 text-xs">
                          <span className="font-bold text-cyan-900 block mb-1">
                            交易台主流表達工具 (Expressions)：
                          </span>
                          <div className="space-y-1">
                            {s.dominant_expressions.map((expr, i) => (
                              <div
                                key={i}
                                className="font-mono text-[11px] text-cyan-950 font-medium bg-white/90 p-1.5 rounded border border-cyan-200"
                              >
                                • {expr}
                              </div>
                            ))}
                          </div>
                        </div>
                      </div>

                      {/* Actions */}
                      <div className="mt-3.5 pt-2.5 border-t border-slate-100 flex items-center justify-between gap-2">
                        <Button
                          size="sm"
                          variant={isSelected ? 'default' : 'outline'}
                          className={`h-7 text-xs flex-1 ${
                            isSelected
                              ? 'bg-amber-700 text-white'
                              : 'border-amber-300 text-amber-900 hover:bg-amber-50'
                          }`}
                          onClick={() => {
                            if (isSelected) onClearFilter();
                            else
                              onSelectFilter({
                                type: 'strategy',
                                id: s.id,
                                label: s.name_zh,
                                themeIds: s.theme_ids,
                              });
                          }}
                        >
                          <Filter className="size-3" />
                          {isSelected
                            ? '取消篩選'
                            : `過濾下方主題 (${s.theme_ids.length})`}
                        </Button>
                        {s.theme_ids.length > 0 && (
                          <Button
                            size="sm"
                            className="h-7 text-xs bg-sky-700 text-white hover:bg-sky-800"
                            title="將此策略推薦表達式直接送往 Trade Sheet"
                            onClick={() => handleImportByThemeIds(s.theme_ids)}
                          >
                            <FileText className="size-3 mr-1" />
                            送 Trade Sheet
                          </Button>
                        )}
                      </div>
                    </div>
                  );
                })
              )}
            </div>
          )}

          {/* Tab c.) 券商機構觀點 (Broker Views) */}
          {activeTab === 'broker' && (
            <div className="space-y-6">
              {/* 爬蟲控制台快捷入口 (Zero-Generator Architecture) */}
              <div className="flex flex-wrap items-center justify-between gap-3 bg-gradient-to-r from-purple-950 via-slate-900 to-indigo-950 p-4 rounded-xl border border-purple-800/40 text-white shadow-xs">
                <div className="flex items-center gap-3">
                  <div className="p-2 rounded-lg bg-purple-600/30 text-purple-300 border border-purple-500/30">
                    <Zap className="size-5 text-amber-300 fill-amber-300" />
                  </div>
                  <div>
                    <h4 className="text-sm font-black tracking-wide text-white flex items-center gap-2">
                      外資投行研報實時爬蟲控制台 (Broker Live Crawler)
                      <span className="text-[10px] bg-emerald-500/20 text-emerald-300 border border-emerald-400/30 px-2 py-0.5 rounded-full font-mono font-bold">
                        Zero-Generator Mode
                      </span>
                    </h4>
                    <p className="text-xs text-slate-300">
                      直接呼叫 Playwright / Selenium / CDP
                      實體自動化爬蟲採集最新報告，嚴禁使用 Generator 生成假檔
                    </p>
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <Button
                    size="sm"
                    className="bg-purple-600 hover:bg-purple-500 text-white text-xs font-bold gap-1.5 shadow-sm cursor-pointer"
                    onClick={() => setActiveTab('crawler')}
                  >
                    <ExternalLink className="size-3.5" />
                    開啟完整爬蟲控制台
                  </Button>
                </div>
              </div>

              {/* 投行機構觀點卡片網格 (動態支援 6 大行與任何新加入之機構) */}
              <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
                {!data.broker_views || data.broker_views.length === 0 ? (
                  <div className="col-span-full py-12 text-center text-xs text-slate-400">
                    目前資料庫無券商研報
                  </div>
                ) : (
                  (data.broker_views || []).map((b) => {
                    const isSelected = activeFilter?.id === b.id;
                    const brokerIcon =
                      b.id === 'barclays'
                        ? '🏛️'
                        : b.id === 'hsbc'
                          ? '🔴'
                          : b.id === 'jpm'
                            ? '💼'
                            : b.id === 'ms'
                              ? '📈'
                              : b.id === 'nomura'
                                ? '⛩️'
                                : b.id === 'anz'
                                  ? '🌏'
                                  : '📊';

                    const targetBrokerKey = (
                      b.id === 'barclays'
                        ? 'BARCLAYS'
                        : b.id === 'hsbc'
                          ? 'HSBC'
                          : b.id === 'jpm'
                            ? 'JPM'
                            : b.id === 'ms'
                              ? 'MS'
                              : b.id === 'nomura'
                                ? 'NOMURA'
                                : b.id === 'anz'
                                  ? 'ANZ'
                                  : b.id === 'sc'
                                    ? 'SC'
                                    : b.id === 'bnp'
                                      ? 'BNP'
                                      : b.id === 'citi'
                                        ? 'CITI'
                                        : 'ALL'
                    ) as
                      | 'ALL'
                      | 'BARCLAYS'
                      | 'HSBC'
                      | 'JPM'
                      | 'MS'
                      | 'NOMURA'
                      | 'ANZ'
                      | 'SC'
                      | 'BNP'
                      | 'CITI'
                      | 'COMMENTARY';

                    const borderColor = isSelected
                      ? 'border-indigo-600 ring-2 ring-indigo-200 shadow-sm bg-indigo-50/20'
                      : 'border-slate-200 bg-white hover:border-slate-300 hover:shadow-xs';

                    return (
                      <div
                        key={b.id}
                        className={`flex flex-col justify-between rounded-xl border p-4 bg-white transition-all ${borderColor}`}
                      >
                        <div className="space-y-3">
                          {/* 機構頭部與標識 */}
                          <div className="flex items-start justify-between gap-2 border-b border-slate-100 pb-2.5">
                            <div className="space-y-0.5">
                              <div className="flex items-center gap-1.5">
                                <span className="text-base">{brokerIcon}</span>
                                <h4 className="text-sm font-black text-slate-900">
                                  {b.name_zh}
                                </h4>
                              </div>
                              <p className="text-[11px] text-slate-500 font-mono font-medium">
                                {b.broker_name}
                              </p>
                            </div>
                            <div className="flex flex-col items-end gap-1">
                              <span
                                className={`text-[10px] font-bold px-2 py-0.5 rounded-full ${b.badge_class || 'bg-slate-100 text-slate-800'}`}
                              >
                                {b.flagship_product}
                              </span>
                              <span className="text-[10px] text-slate-500 font-bold">
                                {b.report_count} 篇研報 · {b.theme_count} 個主題
                              </span>
                            </div>
                          </div>

                          {/* 最新發布研報提醒 */}
                          {b.latest_report_date && (
                            <div className="flex items-center gap-1.5 text-[10.5px] text-slate-600 bg-slate-50 px-2 py-1 rounded border border-slate-100">
                              <Clock className="size-3 text-slate-400 shrink-0" />
                              <span className="font-semibold text-slate-700 shrink-0">
                                最新研報 ({b.latest_report_date})：
                              </span>
                              <span
                                className="truncate text-slate-600 font-mono"
                                title={b.latest_report_title}
                              >
                                {b.latest_report_title ||
                                  '最新總體經濟與利率策略'}
                              </span>
                            </div>
                          )}

                          {/* 首席分析師 */}
                          <div className="flex items-center gap-1.5 text-[11px] text-slate-600">
                            <Users className="size-3 text-slate-400 shrink-0" />
                            <span className="font-semibold text-slate-700 shrink-0">
                              研究團隊：
                            </span>
                            <span className="line-clamp-1 text-slate-600">
                              {b.chief_analysts}
                            </span>
                          </div>

                          {/* 核心宏觀立場 */}
                          <div className="rounded-lg p-2.5 text-xs leading-relaxed border bg-slate-50/70 border-slate-200/80 text-slate-900">
                            <div className="flex items-center gap-1 font-bold mb-1 text-indigo-900">
                              <Sparkles className="size-3 text-amber-500" />
                              <span>核心宏觀立場 (Macro Stance)：</span>
                            </div>
                            <p className="text-slate-800 font-medium leading-relaxed">
                              {b.core_macro_stance}
                            </p>
                          </div>

                          {/* 殖利率曲線與久期偏好 */}
                          <div className="rounded-lg bg-slate-50/80 border border-slate-200/80 p-2.5 text-xs">
                            <span className="font-bold text-slate-700 block mb-1">
                              📐 殖利率曲線與久期取向：
                            </span>
                            <p className="text-[11px] text-slate-800 font-medium leading-relaxed">
                              {b.core_curve_bias}
                            </p>
                          </div>

                          {/* 推薦交易表達式 */}
                          <div className="space-y-1">
                            <span className="text-[11px] font-bold text-slate-700 block">
                              🎯 主流推薦表達式 (Top Recommendations)：
                            </span>
                            <div className="space-y-1">
                              {b.top_recommendations.map((expr, i) => (
                                <div
                                  key={i}
                                  className="text-[11px] font-mono font-medium text-slate-900 bg-slate-100/90 rounded px-2 py-1 border border-slate-200/70 leading-snug"
                                >
                                  • {expr}
                                </div>
                              ))}
                            </div>
                          </div>

                          {/* 涵蓋市場 */}
                          <div className="flex flex-wrap items-center gap-1 pt-1">
                            <span className="text-[11px] text-slate-500 font-medium mr-1">
                              涵蓋市場:
                            </span>
                            {b.covered_markets.map((c) => (
                              <Badge
                                key={c}
                                variant="outline"
                                className="text-[10px] bg-white font-bold px-1.5 py-0 text-slate-700 border-slate-200"
                              >
                                {countryFlag[c] || c}
                              </Badge>
                            ))}
                          </div>
                        </div>

                        {/* 操作按鈕 */}
                        <div className="mt-3.5 pt-2.5 border-t border-slate-100 flex items-center justify-between gap-1.5 flex-wrap">
                          <Button
                            size="sm"
                            variant="outline"
                            className="h-7 text-xs border-sky-300 text-sky-800 bg-sky-50 hover:bg-sky-100 font-bold px-2 cursor-pointer shadow-2xs gap-1"
                            disabled={syncingCardBrokerId === b.id}
                            onClick={async () => {
                              setSyncingCardBrokerId(b.id);
                              try {
                                const res = await fetchWithTimeout(
                                  `${API}/brokers/sync`,
                                  {
                                    method: 'POST',
                                    headers: {
                                      'Content-Type': 'application/json',
                                    },
                                    body: JSON.stringify({
                                      broker_id: b.id,
                                      force: true,
                                    }),
                                  },
                                );
                                if (res.ok) {
                                  const syncData =
                                    await awaitCrawlerResult(res);
                                  const repTitle = syncData.latest_report_title
                                    ? `：${syncData.latest_report_title}`
                                    : '';
                                  const repDate = syncData.latest_report_date
                                    ? ` (${syncData.latest_report_date})`
                                    : '';
                                  setSelectedBrokerFocus(targetBrokerKey);
                                  setUpdateNotice(
                                    `✅ 已成功抓取並更新 ${b.name_zh} 研報${repTitle}${repDate}！`,
                                  );
                                  if (onRefresh) await onRefresh();
                                  const elem = document.getElementById(
                                    'zero-inference-panel',
                                  );
                                  if (elem)
                                    elem.scrollIntoView({ behavior: 'smooth' });
                                }
                              } catch (err) {
                                console.error(err);
                              } finally {
                                setSyncingCardBrokerId(null);
                              }
                            }}
                            title={`即刻抓取 ${b.name_zh} 最新研報並同步入庫`}
                          >
                            {syncingCardBrokerId === b.id ? (
                              <LoaderCircle className="size-3 animate-spin text-sky-600" />
                            ) : (
                              <Zap className="size-3 text-amber-500 fill-amber-500" />
                            )}
                            <span>
                              {syncingCardBrokerId === b.id
                                ? '抓取中…'
                                : '抓取最新報告'}
                            </span>
                          </Button>
                          <Button
                            size="sm"
                            variant="outline"
                            className="h-7 text-xs border-indigo-200 text-indigo-800 bg-indigo-50/50 hover:bg-indigo-100 font-semibold px-2 cursor-pointer"
                            onClick={() => {
                              setSelectedBrokerFocus(b.id);
                              const elem = document.getElementById(
                                'zero-inference-panel',
                              );
                              if (elem)
                                elem.scrollIntoView({ behavior: 'smooth' });
                            }}
                            title="將此券商報告之【零推論純文字結論與摘要】載入頂部焦點卡片"
                          >
                            <Sparkles className="size-3 text-amber-500 mr-1" />
                            焦點
                          </Button>
                          <Button
                            size="sm"
                            variant={isSelected ? 'default' : 'outline'}
                            className={`h-7 text-xs flex-1 font-semibold ${
                              isSelected
                                ? 'bg-indigo-700 text-white'
                                : 'border-indigo-200 text-indigo-800 hover:bg-indigo-50'
                            }`}
                            onClick={() => {
                              if (isSelected) onClearFilter();
                              else
                                onSelectFilter({
                                  type: 'broker',
                                  id: b.id,
                                  label: b.name_zh,
                                  themeIds: b.theme_ids,
                                });
                            }}
                          >
                            <Filter className="size-3" />
                            {isSelected
                              ? '取消'
                              : `篩選 (${b.theme_ids.length})`}
                          </Button>
                          {onNavigateToBroker && (
                            <Button
                              size="sm"
                              variant="ghost"
                              className="h-7 text-xs text-slate-600 hover:text-slate-900 hover:bg-slate-100"
                              onClick={() =>
                                onNavigateToBroker(targetBrokerKey)
                              }
                              title="切換至研報資料庫檢視該券商完整研報清單"
                            >
                              <FileText className="size-3 mr-1" />
                              研報庫 ({b.report_count})
                            </Button>
                          )}
                        </div>
                      </div>
                    );
                  })
                )}
              </div>

              {/* 投行機構觀點橫向對比表 (Cross-Broker Comparison Matrix - 支援 6 大行多欄對照) */}
              {data.cross_broker_comparison &&
                data.cross_broker_comparison.length > 0 && (
                  <div className="rounded-xl border border-slate-200 bg-white shadow-2xs overflow-hidden">
                    <div className="bg-gradient-to-r from-slate-900 via-indigo-950 to-slate-900 px-4 py-3 text-white flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <Scale className="size-4 text-amber-400" />
                        <span className="text-xs font-bold tracking-wide">
                          6 大投行機構宏觀與利率觀點橫向對比矩陣 (Cross-Broker
                          Comparison Matrix)
                        </span>
                      </div>
                      <div className="flex items-center gap-1 text-xs">
                        <span className="text-[10px] text-slate-300 font-medium mr-1 hidden sm:inline">
                          對照視角：
                        </span>
                        <Button
                          size="sm"
                          variant={
                            comparisonBrokerView === 'ALL'
                              ? 'default'
                              : 'outline'
                          }
                          className={`h-6 text-[11px] px-2 ${comparisonBrokerView === 'ALL' ? 'bg-amber-500 text-slate-950 font-bold' : 'text-slate-200 border-slate-700 hover:bg-slate-800'}`}
                          onClick={() => setComparisonBrokerView('ALL')}
                        >
                          全景對照 (All)
                        </Button>
                        <Button
                          size="sm"
                          variant={
                            comparisonBrokerView === 'EU'
                              ? 'default'
                              : 'outline'
                          }
                          className={`h-6 text-[11px] px-2 ${comparisonBrokerView === 'EU' ? 'bg-amber-500 text-slate-950 font-bold' : 'text-slate-200 border-slate-700 hover:bg-slate-800'}`}
                          onClick={() => setComparisonBrokerView('EU')}
                        >
                          歐美核心 (Barclays / HSBC)
                        </Button>
                        <Button
                          size="sm"
                          variant={
                            comparisonBrokerView === 'US'
                              ? 'default'
                              : 'outline'
                          }
                          className={`h-6 text-[11px] px-2 ${comparisonBrokerView === 'US' ? 'bg-amber-500 text-slate-950 font-bold' : 'text-slate-200 border-slate-700 hover:bg-slate-800'}`}
                          onClick={() => setComparisonBrokerView('US')}
                        >
                          美系投行 (JPM / MS)
                        </Button>
                        <Button
                          size="sm"
                          variant={
                            comparisonBrokerView === 'APAC'
                              ? 'default'
                              : 'outline'
                          }
                          className={`h-6 text-[11px] px-2 ${comparisonBrokerView === 'APAC' ? 'bg-amber-500 text-slate-950 font-bold' : 'text-slate-200 border-slate-700 hover:bg-slate-800'}`}
                          onClick={() => setComparisonBrokerView('APAC')}
                        >
                          亞太與外匯 (Nomura / ANZ)
                        </Button>
                      </div>
                    </div>

                    <div className="overflow-x-auto">
                      <table className="w-full text-left text-xs border-collapse min-w-[850px]">
                        <thead>
                          <tr className="border-b border-slate-200 bg-slate-50/90 text-slate-700 font-bold">
                            <th className="py-2.5 px-4 w-44">核心議題與維度</th>
                            {(comparisonBrokerView === 'ALL' ||
                              comparisonBrokerView === 'EU') && (
                              <>
                                <th className="py-2.5 px-3 bg-sky-50/60 text-sky-950 border-x border-slate-200 min-w-56">
                                  <span className="inline-flex items-center gap-1 font-extrabold">
                                    🏛️ Barclays Live (巴克萊)
                                  </span>
                                </th>
                                <th className="py-2.5 px-3 bg-red-50/60 text-red-950 border-r border-slate-200 min-w-56">
                                  <span className="inline-flex items-center gap-1 font-extrabold">
                                    🔴 HSBC Global (滙豐)
                                  </span>
                                </th>
                              </>
                            )}
                            {(comparisonBrokerView === 'ALL' ||
                              comparisonBrokerView === 'US') && (
                              <>
                                <th className="py-2.5 px-3 bg-blue-50/60 text-blue-950 border-r border-slate-200 min-w-56">
                                  <span className="inline-flex items-center gap-1 font-extrabold">
                                    💼 J.P. Morgan (小摩)
                                  </span>
                                </th>
                                <th className="py-2.5 px-3 bg-slate-100 text-slate-900 border-r border-slate-200 min-w-56">
                                  <span className="inline-flex items-center gap-1 font-extrabold">
                                    📈 Morgan Stanley (大摩)
                                  </span>
                                </th>
                              </>
                            )}
                            {(comparisonBrokerView === 'ALL' ||
                              comparisonBrokerView === 'APAC') && (
                              <>
                                <th className="py-2.5 px-3 bg-rose-50/60 text-rose-950 border-r border-slate-200 min-w-56">
                                  <span className="inline-flex items-center gap-1 font-extrabold">
                                    ⛩️ Nomura (野村)
                                  </span>
                                </th>
                                <th className="py-2.5 px-3 bg-cyan-50/60 text-cyan-950 border-r border-slate-200 min-w-56">
                                  <span className="inline-flex items-center gap-1 font-extrabold">
                                    🌏 ANZ (澳紐)
                                  </span>
                                </th>
                              </>
                            )}
                            <th className="py-2.5 px-4 bg-amber-50/60 text-amber-950 min-w-64">
                              <span className="inline-flex items-center gap-1 font-extrabold">
                                ⚖️ 市場綜合共識 (Consensus)
                              </span>
                            </th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-200/80">
                          {data.cross_broker_comparison.map((item, idx) => (
                            <tr
                              key={idx}
                              className="hover:bg-slate-50/60 transition-colors"
                            >
                              <td className="py-3 px-4 font-bold text-slate-900 align-top">
                                <span className="text-xs text-indigo-700 block mb-0.5 font-mono">
                                  議題 0{idx + 1}
                                </span>
                                {item.dimension}
                              </td>
                              {(comparisonBrokerView === 'ALL' ||
                                comparisonBrokerView === 'EU') && (
                                <>
                                  <td className="py-3 px-3 text-slate-700 leading-relaxed border-x border-slate-100 bg-sky-50/15 align-top">
                                    {renderComparisonCell(item.barclays_view)}
                                  </td>
                                  <td className="py-3 px-3 text-slate-700 leading-relaxed border-r border-slate-100 bg-red-50/15 align-top">
                                    {renderComparisonCell(item.hsbc_view)}
                                  </td>
                                </>
                              )}
                              {(comparisonBrokerView === 'ALL' ||
                                comparisonBrokerView === 'US') && (
                                <>
                                  <td className="py-3 px-3 text-slate-700 leading-relaxed border-r border-slate-100 bg-blue-50/15 align-top">
                                    {renderComparisonCell(
                                      item.jpm_view || item.broker_views?.jpm,
                                    )}
                                  </td>
                                  <td className="py-3 px-3 text-slate-700 leading-relaxed border-r border-slate-100 bg-slate-50 align-top">
                                    {renderComparisonCell(
                                      item.ms_view || item.broker_views?.ms,
                                    )}
                                  </td>
                                </>
                              )}
                              {(comparisonBrokerView === 'ALL' ||
                                comparisonBrokerView === 'APAC') && (
                                <>
                                  <td className="py-3 px-3 text-slate-700 leading-relaxed border-r border-slate-100 bg-rose-50/15 align-top">
                                    {renderComparisonCell(
                                      item.nomura_view ||
                                        item.broker_views?.nomura,
                                    )}
                                  </td>
                                  <td className="py-3 px-3 text-slate-700 leading-relaxed border-r border-slate-100 bg-cyan-50/15 align-top">
                                    {renderComparisonCell(
                                      item.anz_view || item.broker_views?.anz,
                                    )}
                                  </td>
                                </>
                              )}
                              <td className="py-3 px-4 text-slate-800 leading-relaxed bg-amber-50/20 align-top">
                                <p className="font-medium text-[11.5px] text-amber-950 font-semibold">
                                  {item.consensus}
                                </p>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                )}
            </div>
          )}

          {/* Tab f.) 外資投行研報實時爬蟲控制中心 (Broker Live Crawler Console - Zero-Generator Architecture) */}
          {activeTab === 'crawler' && (
            <div className="space-y-6">
              {/* 頂部 Hero 橫幅 */}
              <div className="rounded-2xl border border-purple-900/40 bg-gradient-to-r from-slate-950 via-purple-950 to-indigo-950 p-5 text-white shadow-md relative overflow-hidden">
                <div className="relative z-10 flex flex-wrap items-center justify-between gap-4">
                  <div className="space-y-1.5">
                    <div className="flex items-center gap-2.5">
                      <span className="flex size-9 items-center justify-center rounded-xl bg-purple-600/30 border border-purple-400/30 text-purple-300 shadow-inner">
                        <Zap className="size-5 text-amber-300 fill-amber-300" />
                      </span>
                      <h3 className="text-lg font-black tracking-wide text-white flex items-center gap-2">
                        外資投行研報實時爬蟲控制台 (Institutional Broker Crawler
                        Console)
                      </h3>
                    </div>
                    <p className="text-xs text-slate-300 max-w-3xl leading-relaxed">
                      直連本機自動化爬蟲進程（Playwright / Selenium / CDP /
                      StorageState）與中繼 Manifest，
                      依交易台標準採集真實官方研報與原版 PDF。嚴格執行{' '}
                      <span className="text-amber-300 font-bold font-mono">
                        Zero-Generator
                      </span>{' '}
                      架構，杜絕任何合成或虛構假檔。
                    </p>
                    <div className="flex flex-wrap items-center gap-2 pt-1">
                      <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-emerald-500/20 text-emerald-300 border border-emerald-500/40">
                        <CheckCircle2 className="size-3" /> 純真實爬取 (No
                        Generator)
                      </span>
                      <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-purple-500/20 text-purple-200 border border-purple-400/30">
                        <Database className="size-3" /> 庫存研報：
                        {crawlerStatus?.database_reports_count ?? 0} 篇
                      </span>
                      <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-indigo-500/20 text-indigo-200 border border-indigo-400/30">
                        <Target className="size-3" /> 交易主題：
                        {crawlerStatus?.database_themes_count ?? 0} 個
                      </span>
                      <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-slate-800 text-slate-300 border border-slate-700 font-mono">
                        <Clock className="size-3 text-slate-400" />{' '}
                        {crawlerStatus?.system_time || '—'}
                      </span>
                    </div>
                  </div>

                  <div className="flex items-center gap-2">
                    <Button
                      size="sm"
                      variant="outline"
                      className="h-8 text-xs border-slate-700 bg-slate-900/80 text-slate-200 hover:bg-slate-800 hover:text-white cursor-pointer gap-1"
                      onClick={() => loadCrawlerStatus()}
                      title="刷新爬蟲引擎與庫存狀態"
                    >
                      <RefreshCw className="size-3 text-slate-400" />
                      刷新狀態
                    </Button>
                    <Button
                      size="sm"
                      className="h-8 text-xs bg-gradient-to-r from-purple-600 to-indigo-600 hover:from-purple-500 hover:to-indigo-500 text-white font-bold cursor-pointer gap-1.5 shadow-sm"
                      disabled={crawlerRunning}
                      onClick={() => handleRunCrawler()}
                    >
                      {crawlerRunning ? (
                        <>
                          <LoaderCircle className="size-3.5 animate-spin" />
                          <span>爬蟲執行中...</span>
                        </>
                      ) : (
                        <>
                          <Play className="size-3.5 fill-current" />
                          <span>
                            啟動爬蟲 (
                            {crawlerBroker === 'all'
                              ? '全部券商'
                              : crawlerBroker.toUpperCase()}
                            )
                          </span>
                        </>
                      )}
                    </Button>
                  </div>
                </div>
              </div>

              {/* 控制面板卡片 (參數與目標配置) */}
              <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-2xs space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
                  <div className="flex items-center gap-2">
                    <SlidersHorizontal className="size-4 text-purple-600" />
                    <h4 className="text-sm font-bold text-slate-900">
                      爬蟲任務參數設定 (Crawler Task Config)
                    </h4>
                  </div>
                  <div className="flex items-center gap-2 text-xs text-slate-500">
                    <span>執行模式：</span>
                    <div className="inline-flex rounded-lg border border-slate-200 bg-slate-100 p-0.5">
                      <button
                        type="button"
                        className={`px-2.5 py-1 rounded-md text-xs font-bold transition cursor-pointer ${
                          crawlerMode === 'live'
                            ? 'bg-purple-700 text-white shadow-xs'
                            : 'text-slate-600 hover:text-slate-900'
                        }`}
                        onClick={() => setCrawlerMode('live')}
                      >
                        🚀 即時進程爬取 (Live Scraper)
                      </button>
                      <button
                        type="button"
                        className={`px-2.5 py-1 rounded-md text-xs font-bold transition cursor-pointer ${
                          crawlerMode === 'scan'
                            ? 'bg-purple-700 text-white shadow-xs'
                            : 'text-slate-600 hover:text-slate-900'
                        }`}
                        onClick={() => setCrawlerMode('scan')}
                      >
                        📂 匯入已驗證下載紀錄
                      </button>
                      <button
                        type="button"
                        className={`px-2.5 py-1 rounded-md text-xs font-bold transition cursor-pointer ${
                          crawlerMode === 'login'
                            ? 'bg-purple-700 text-white shadow-xs'
                            : 'text-slate-600 hover:text-slate-900'
                        }`}
                        onClick={() => {
                          setCrawlerMode('login');
                          if (crawlerBroker === 'all') {
                            setCrawlerBroker('barclays');
                          }
                        }}
                        aria-pressed={crawlerMode === 'login'}
                      >
                        🔑 登入券商 (Login)
                      </button>
                    </div>
                  </div>
                </div>

                <label className="flex items-center gap-2 text-sm">
                  出版日期（留空從上次完整成功後補抓；首次回抓30天）
                  <input
                    type="date"
                    value={crawlerDate}
                    onChange={(e) => setCrawlerDate(e.target.value)}
                    className="border rounded px-2 py-1"
                  />
                </label>
                <CrawlerResults
                  result={crawlerResult}
                  busy={crawlerRunning}
                  onAction={(broker, mode) => {
                    void handleRunCrawler(broker, mode);
                  }}
                />
                {/* 券商選擇按鈕組 */}
                <div className="space-y-2">
                  <label className="text-xs font-bold text-slate-700 flex items-center justify-between">
                    <span>選擇爬取目標券商 (Target Broker)：</span>
                    <span className="text-[11px] font-normal text-slate-500 font-mono">
                      已選擇：{crawlerBroker.toUpperCase()}
                    </span>
                  </label>
                  <div className="grid grid-cols-2 sm:grid-cols-4 md:grid-cols-7 gap-2">
                    {[
                      {
                        id: 'all',
                        label: '🌟 全部券商',
                        sub: 'All registered brokers',
                      },
                      {
                        id: 'barclays',
                        label: '🏛️ 巴克萊',
                        sub: 'Barclays Live',
                      },
                      { id: 'jpm', label: '💼 摩根大通', sub: 'JPM Markets' },
                      { id: 'ms', label: '📈 摩根士丹利', sub: 'MS Matrix' },
                      {
                        id: 'nomura',
                        label: '⛩️ 野村證券',
                        sub: 'Nomura Global',
                      },
                      { id: 'anz', label: '🌏 澳盛銀行', sub: 'ANZ Research' },
                      { id: 'hsbc', label: '🔴 滙豐全球', sub: 'HSBC Reach' },
                      { id: 'citi', label: '🏦 花旗', sub: 'Citi Velocity' },
                      { id: 'bnp', label: '🏦 法巴', sub: 'BNP Markets360' },
                      { id: 'sc', label: '🏦 渣打', sub: 'Standard Chartered' },
                    ].map((b) => {
                      const active = crawlerBroker === b.id;
                      const isDisabled =
                        crawlerMode === 'login' && b.id === 'all';
                      return (
                        <button
                          key={b.id}
                          type="button"
                          disabled={isDisabled}
                          onClick={() => setCrawlerBroker(b.id)}
                          className={`p-2.5 rounded-xl border text-left transition ${
                            isDisabled
                              ? 'opacity-40 cursor-not-allowed bg-slate-50 border-slate-200'
                              : active
                                ? 'bg-purple-50/80 border-purple-600 ring-2 ring-purple-200 shadow-xs cursor-pointer'
                                : 'bg-white border-slate-200 hover:border-slate-300 hover:bg-slate-50/60 cursor-pointer'
                          }`}
                        >
                          <p
                            className={`text-xs font-bold ${active ? 'text-purple-950' : 'text-slate-800'}`}
                          >
                            {b.label}
                          </p>
                          <p className="text-[10px] text-slate-500 font-mono mt-0.5 truncate">
                            {isDisabled ? '登入限單一券商' : b.sub}
                          </p>
                        </button>
                      );
                    })}
                  </div>
                </div>

                {/* 關鍵字輸入與即時觸發列 */}
                <div className="flex flex-wrap items-center gap-3 pt-2">
                  <div className="flex-1 min-w-[240px]">
                    <div className="relative">
                      <Search className="size-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                      <input
                        type="text"
                        className="w-full pl-8 pr-3 py-1.5 text-xs bg-slate-50 border border-slate-200 rounded-lg text-slate-800 placeholder-slate-400 focus:outline-hidden focus:ring-1 focus:ring-purple-500 font-mono"
                        placeholder="檢索關鍵字（例：Rates, Macro, Breakeven, G10）..."
                        value={crawlerKeyword}
                        onChange={(e) => setCrawlerKeyword(e.target.value)}
                      />
                    </div>
                  </div>

                  <Button
                    size="sm"
                    className="h-8 text-xs bg-purple-700 hover:bg-purple-600 text-white font-bold cursor-pointer gap-1.5 shadow-sm px-4"
                    disabled={
                      crawlerRunning ||
                      (crawlerMode === 'login' && crawlerBroker === 'all')
                    }
                    onClick={() => handleRunCrawler()}
                  >
                    {crawlerRunning ? (
                      <>
                        <LoaderCircle className="size-3.5 animate-spin text-purple-200" />
                        <span>
                          {crawlerMode === 'login'
                            ? '正在開啟登入視窗...'
                            : '正在執行爬蟲...'}
                        </span>
                      </>
                    ) : (
                      <>
                        <Zap className="size-3.5 text-amber-300 fill-amber-300" />
                        <span>
                          {crawlerMode === 'login'
                            ? '🔑 開啟瀏覽器登入 (Launch Login)'
                            : '🚀 啟動爬蟲抓取 (Run Crawler)'}
                        </span>
                      </>
                    )}
                  </Button>
                </div>
              </div>

              {/* 即時終端機日誌 (Live Terminal UI) */}
              <div className="rounded-xl border border-slate-800 bg-slate-950 overflow-hidden shadow-md">
                <div className="flex items-center justify-between px-4 py-2.5 bg-slate-900 border-b border-slate-800 text-slate-300">
                  <div className="flex items-center gap-2">
                    <div className="flex items-center gap-1.5">
                      <span className="size-2.5 rounded-full bg-rose-500 inline-block" />
                      <span className="size-2.5 rounded-full bg-amber-500 inline-block" />
                      <span className="size-2.5 rounded-full bg-emerald-500 inline-block" />
                    </div>
                    <span className="text-[11px] font-mono font-bold text-slate-300 ml-1">
                      Terminal: broker-crawler-engine (bash / python / node)
                    </span>
                    <span className="text-[10px] font-mono text-emerald-400 bg-emerald-950/60 border border-emerald-800/40 px-2 py-0.5 rounded">
                      Zero-Generator Mode Active
                    </span>
                  </div>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      className="text-[11px] text-slate-400 hover:text-white font-mono transition cursor-pointer"
                      onClick={() => {
                        handleCopyText(crawlerLogs.join('\n'), '日誌');
                      }}
                    >
                      複製日誌
                    </button>
                    <button
                      type="button"
                      className="text-[11px] text-slate-400 hover:text-white font-mono transition cursor-pointer"
                      onClick={() =>
                        setCrawlerLogs([
                          `[${new Date().toLocaleTimeString()}] [CLEAR] 日誌已清空。`,
                        ])
                      }
                    >
                      清除視窗
                    </button>
                  </div>
                </div>

                <div className="p-4 font-mono text-[11.5px] leading-relaxed text-emerald-400 max-h-72 overflow-y-auto space-y-1 bg-slate-950">
                  {crawlerLogs.map((log, i) => {
                    const isErr =
                      log.includes('[ERROR]') || log.includes('ERR');
                    const isWarn =
                      log.includes('[WARN]') || log.includes('NOTICE');
                    const isSucc =
                      log.includes('[SUCCESS]') || log.includes('成功');
                    const color = isErr
                      ? 'text-rose-400'
                      : isWarn
                        ? 'text-amber-300'
                        : isSucc
                          ? 'text-emerald-300 font-bold'
                          : 'text-slate-300';
                    return (
                      <div
                        key={i}
                        className={`flex items-start gap-2 ${color}`}
                      >
                        <span className="text-slate-600 select-none text-[10px] w-6 shrink-0 text-right">
                          {i + 1}
                        </span>
                        <span className="break-all">{log}</span>
                      </div>
                    );
                  })}
                </div>
              </div>

              {/* 抓取成果明細表 (Crawled Artifacts & Reports) */}
              {crawlerResult &&
                crawlerResult.items &&
                crawlerResult.items.length > 0 && (
                  <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-2xs space-y-3">
                    <div className="flex items-center justify-between border-b border-slate-100 pb-2.5">
                      <div className="flex items-center gap-2">
                        <CheckCircle2 className="size-4 text-emerald-600" />
                        <h4 className="text-sm font-bold text-slate-900">
                          本次更新報告 · {crawlerResult.items.length} 篇
                        </h4>
                      </div>
                      <div className="text-xs text-slate-500 font-mono">
                        新增：{crawlerResult.added ?? 0} 篇 · 更新：
                        {crawlerResult.updated ?? 0} 篇
                      </div>
                    </div>

                    <div className="overflow-x-auto">
                      <table className="w-full text-left text-xs">
                        <thead>
                          <tr className="bg-slate-50 text-slate-600 border-b border-slate-200">
                            <th className="py-2 px-3 font-semibold">日期</th>
                            <th className="py-2 px-3 font-semibold">頻率</th>
                            <th className="py-2 px-3 font-semibold">
                              券商來源
                            </th>
                            <th className="py-2 px-3 font-semibold">
                              研報標題
                            </th>
                            <th className="py-2 px-3 font-semibold">
                              實體 PDF 檔名
                            </th>
                            <th className="py-2 px-3 font-semibold">
                              檔案大小
                            </th>
                            <th className="py-2 px-3 font-semibold text-right">
                              操作
                            </th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-100">
                          {crawlerResult.items.map((it, idx) => (
                            <tr
                              key={idx}
                              className="hover:bg-slate-50/70 transition-colors"
                            >
                              <td className="py-2 px-3 font-mono font-medium text-slate-700 whitespace-nowrap">
                                {it.published_date || '—'}
                              </td>
                              <td className="py-2 px-3 whitespace-nowrap">
                                <span
                                  className={`rounded-full border px-2 py-0.5 text-[10px] font-bold ${reportFrequency(it) === '週報' ? 'border-violet-200 bg-violet-50 text-violet-700' : 'border-sky-200 bg-sky-50 text-sky-700'}`}
                                >
                                  {reportFrequency(it)}
                                </span>
                              </td>
                              <td className="py-2 px-3 font-bold text-slate-800 whitespace-nowrap">
                                {it.source_name || '外資券商'}
                              </td>
                              <td className="py-2 px-3 text-slate-900 font-medium max-w-md">
                                <span className="line-clamp-1" title={it.title}>
                                  {it.title}
                                </span>
                              </td>
                              <td
                                className="py-2 px-3 font-mono text-[11px] text-slate-600 max-w-xs truncate"
                                title={it.pdf_filename}
                              >
                                {it.pdf_filename || '—'}
                              </td>
                              <td className="py-2 px-3 font-mono text-slate-700 whitespace-nowrap">
                                {(it.pdf_size ?? 0) > 0 ? (
                                  <span className="font-semibold text-emerald-700 bg-emerald-50 px-1.5 py-0.5 rounded border border-emerald-200">
                                    {Math.round((it.pdf_size ?? 0) / 1024)} KB
                                  </span>
                                ) : (
                                  <span className="text-slate-400 text-[10px]">
                                    {it.original_format === 'html'
                                      ? '網頁原文已保存'
                                      : '待連線抓取'}
                                  </span>
                                )}
                              </td>
                              <td className="py-2 px-3 text-right whitespace-nowrap">
                                <div className="inline-flex items-center gap-1.5">
                                  {(it.pdf_size ?? 0) > 0 && (
                                    <a
                                      href={`${API}/reports/${it.id}/pdf?download=1`}
                                      className="inline-flex items-center gap-1 px-2 py-1 rounded bg-sky-50 text-sky-700 hover:bg-sky-100 border border-sky-200 text-[11px] font-bold transition"
                                      target="_blank"
                                      rel="noreferrer"
                                    >
                                      <Download className="size-3" /> 下載
                                    </a>
                                  )}
                                  {it.source_url && (
                                    <a
                                      href={it.source_url}
                                      className="inline-flex items-center gap-1 px-2 py-1 rounded bg-slate-100 text-slate-700 hover:bg-slate-200 text-[11px] font-medium transition"
                                      target="_blank"
                                      rel="noreferrer"
                                    >
                                      <ExternalLink className="size-3" /> 官網
                                    </a>
                                  )}
                                </div>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                )}

              {/* 6 大券商底層爬蟲架構清單 */}
              <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-2xs space-y-3">
                <div className="flex items-center justify-between border-b border-slate-100 pb-2.5">
                  <div className="flex items-center gap-2">
                    <Database className="size-4 text-purple-600" />
                    <h4 className="text-sm font-bold text-slate-900">
                      券商實體爬蟲架構註冊表 (Crawler Registry)
                    </h4>
                  </div>
                  <span className="text-xs text-slate-500 font-mono">
                    下載後核對 PDF 內容與券商，再匯入資料庫
                  </span>
                </div>

                <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                  {[
                    {
                      id: 'sc',
                      name: 'Standard Chartered Research',
                      zh: '渣打',
                      icon: '🏦',
                      engine: 'Edge／渣打登入橋接',
                      script: 'backend/crawlers/portal_worker.py --broker sc',
                      desc: '更新渣打 FX 與 Rates 指定來源的原始報告，分別歸入外匯與債券利率；跨來源原檔保留兩個分類，Cookie 僅保存在本機。',
                    },
                    {
                      id: 'bnp',
                      name: 'BNP Markets360',
                      zh: '法國巴黎銀行',
                      icon: '🏦',
                      engine: 'Edge／BNP 登入橋接',
                      script: 'backend/crawlers/portal_worker.py --broker bnp',
                      desc: '更新 Markets360 英文研究原始 PDF，保留官方 Asset Class 與 Publication Type，兩者可獨立篩選。保存 Cookie 後沿用登入。',
                    },
                    {
                      id: 'citi',
                      name: 'Citi Velocity',
                      zh: '花旗',
                      icon: '🏦',
                      engine: 'Edge／Citi 登入橋接',
                      script: 'backend/crawlers/portal_worker.py --broker citi',
                      desc: 'FX Wire／Quants 歸入 FX；僅收利率頁的 Global Desk Strategy 與 Rates Weekly。保存 Cookie 後沿用登入。',
                    },
                    {
                      id: 'bofa',
                      name: 'BofA Global Research',
                      zh: '美國銀行',
                      icon: '🏦',
                      engine: 'Edge／BofA 登入橋接',
                      script: 'backend/crawlers/portal_worker.py --broker bofa',
                      desc: '僅更新 Liquid Insight（FX Swap）及 Global FX Weekly（FOREX）。自動沿用登入；失效時同步 Edge，並嘗試恢復 SSO 後接續抓取。',
                    },
                    {
                      id: 'barclays',
                      name: 'Barclays Live Research',
                      zh: '巴克萊證券',
                      icon: '🏛️',
                      engine: '原始 PDF 下載',
                      script:
                        'backend/crawlers/portal_worker.py --broker barclays',
                      desc: '更新首頁目前訂閱範圍內的所有研究原始 PDF，不限資產類別或報告頻率。',
                    },
                    {
                      id: 'jpm',
                      name: 'J.P. Morgan Research',
                      zh: '摩根大通',
                      icon: '💼',
                      engine: '券商獨立登入',
                      script: 'backend/crawlers/portal_worker.py --broker jpm',
                      desc: '由首頁及研究完整列表發現所有報告，下載帳戶可取得的原始 PDF。',
                    },
                    {
                      id: 'ms',
                      name: 'Morgan Stanley Research',
                      zh: '摩根士丹利',
                      icon: '📈',
                      engine: '首頁完整研究列表',
                      script: 'backend/crawlers/portal_worker.py --broker ms',
                      desc: '更新首頁可見研究與後續頁面，保留所有類別的原始 PDF，略過影音附頁。',
                    },
                    {
                      id: 'nomura',
                      name: 'Nomura Global Markets',
                      zh: '野村證券',
                      icon: '⛩️',
                      engine: '券商獨立登入',
                      script:
                        'backend/crawlers/portal_worker.py --broker nomura',
                      desc: '更新首頁研究完整列表及分頁，不再限制 Daily／Weekly 標題。',
                    },
                    {
                      id: 'anz',
                      name: 'ANZ Research',
                      zh: '澳盛銀行',
                      icon: '🌏',
                      engine: '券商獨立登入',
                      script: 'backend/crawlers/portal_worker.py --broker anz',
                      desc: '更新 All Research 列表及後續頁面，取得帳戶可下載的所有原始研究 PDF。',
                    },
                    {
                      id: 'hsbc',
                      name: 'HSBC Global Research',
                      zh: '滙豐全球研究',
                      icon: '🔴',
                      engine: '原始 PDF 下載',
                      script: 'backend/crawlers/portal_worker.py --broker hsbc',
                      desc: '更新首頁及對應完整列表，不限日報、週報或資產類別。',
                    },
                  ].map((c) => (
                    <div
                      key={c.id}
                      className="rounded-xl border border-slate-200 p-3.5 bg-slate-50/40 hover:bg-white hover:border-slate-300 hover:shadow-xs transition space-y-2"
                    >
                      <div className="flex items-start justify-between">
                        <div className="flex items-center gap-1.5">
                          <span className="text-base">{c.icon}</span>
                          <div>
                            <p className="text-xs font-bold text-slate-900">
                              {c.zh}
                            </p>
                            <p className="text-[10px] text-slate-500 font-mono">
                              {c.name}
                            </p>
                          </div>
                        </div>
                        <span className="text-[9.5px] font-mono font-bold bg-slate-200/70 text-slate-700 px-1.5 py-0.5 rounded">
                          手動執行（未設定排程）
                        </span>
                      </div>
                      <p className="text-[11px] text-slate-600 leading-snug">
                        {c.desc}
                      </p>
                      <p className="text-sm text-slate-700">
                        {crawlerStatus?.crawlers?.find(
                          (entry) => entry.id === c.id,
                        )?.last_run?.message || '尚未執行；請先完成登入'}
                      </p>
                      <div className="pt-1.5 border-t border-slate-200/60 flex items-center justify-between">
                        <span
                          className="text-[10px] text-purple-700 font-mono font-semibold truncate max-w-[170px]"
                          title={c.engine}
                        >
                          ⚙️ {c.engine}
                        </span>
                        <Button
                          size="sm"
                          variant="outline"
                          className="h-6 text-[10.5px] border-purple-200 text-purple-800 bg-purple-50 hover:bg-purple-100 font-bold px-2 cursor-pointer gap-1"
                          disabled={crawlerRunning}
                          onClick={() => handleRunCrawler(c.id)}
                        >
                          <Play className="size-2.5 fill-current" />
                          單獨爬取
                        </Button>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}

          {/* Tab d.) 券報宏觀反應函數與主題演進時間軸 (Broker Reaction Function Timeline - 央行同款反應函數架構) */}
          {activeTab === 'timeline' && data.thematic_timeline && (
            <div className="space-y-6">
              {/* 時間軸頂部標頭與顆粒度切換列 */}
              <div className="flex flex-wrap items-center justify-between gap-3 bg-white p-3.5 rounded-xl border border-slate-200/90 shadow-2xs">
                <div className="flex items-center gap-2">
                  <span className="flex size-7 items-center justify-center rounded-lg bg-indigo-50 text-indigo-700">
                    <Activity className="size-4" />
                  </span>
                  <div>
                    <h3 className="text-sm font-bold text-slate-900 flex items-center gap-1.5">
                      券商研報宏觀反應函數與主題演進時間軸
                      <Badge
                        variant="outline"
                        className="border-indigo-200 bg-indigo-50 text-indigo-800 text-[10px] font-semibold"
                      >
                        央行同款反應函數架構
                      </Badge>
                    </h3>
                    <p className="text-xs text-slate-500">
                      即時聯動各大券商通膨、就業、成長、財政供給與政策利率 5
                      大反應函數權重；支援時間軸動態回放
                    </p>
                  </div>
                </div>

                {/* Daily / Weekly / Monthly 視角切換器 */}
                <div className="flex items-center rounded-lg border border-slate-200 bg-slate-100 p-0.5 text-xs shadow-2xs">
                  <button
                    type="button"
                    onClick={() => setTimelineGranularity('weekly')}
                    className={`flex items-center gap-1 px-3 py-1 rounded-md text-xs font-bold transition cursor-pointer ${
                      timelineGranularity === 'weekly'
                        ? 'bg-indigo-700 text-white shadow-xs'
                        : 'text-slate-600 hover:text-slate-900 hover:bg-slate-200/60'
                    }`}
                    title="週度週期節奏視角 (W35, W34, W33, W32)"
                  >
                    <Layers className="size-3" />
                    <span>週度週期 (Weekly)</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => setTimelineGranularity('daily')}
                    className={`flex items-center gap-1 px-3 py-1 rounded-md text-xs font-bold transition cursor-pointer ${
                      timelineGranularity === 'daily'
                        ? 'bg-indigo-700 text-white shadow-xs'
                        : 'text-slate-600 hover:text-slate-900 hover:bg-slate-200/60'
                    }`}
                    title="日度高頻動態視角 (按交易日逐日追蹤)"
                  >
                    <Clock className="size-3" />
                    <span>日度動態 (Daily)</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => setTimelineGranularity('monthly')}
                    className={`flex items-center gap-1 px-3 py-1 rounded-md text-xs font-bold transition cursor-pointer ${
                      timelineGranularity === 'monthly'
                        ? 'bg-indigo-700 text-white shadow-xs'
                        : 'text-slate-600 hover:text-slate-900 hover:bg-slate-200/60'
                    }`}
                    title="月度宏觀範式大對比 (2026-08 vs 2026-07)"
                  >
                    <History className="size-3" />
                    <span>月度範式 (Monthly)</span>
                  </button>
                </div>
              </div>

              {/* 1. 動態反映函數權重面板 (Dynamic Reaction Function Weights) */}
              <div className="grid gap-3 lg:grid-cols-[1fr_260px]">
                <div className="rounded-xl border border-slate-200 bg-slate-50/90 p-4 shadow-2xs">
                  <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <p className="text-sm font-bold text-slate-900 flex items-center gap-1.5">
                        <Flame className="size-4 text-amber-500 fill-amber-500" />
                        動態反映函數權重 (即時聯動當前研報與交易台主題)
                      </p>
                      <p className="text-xs text-slate-500 font-mono mt-0.5">
                        基準：
                        {activeReactionEvent
                          ? `${activeReactionEvent.broker_name} · ${activeReactionEvent.date}`
                          : '全體券商共識基準'}
                      </p>
                    </div>
                    <Badge
                      variant="outline"
                      className="border-indigo-300 bg-indigo-50 font-semibold text-xs text-indigo-800"
                    >
                      🎯 當期主要定價錨點：
                      {activeReactionEvent?.dominant_label || '政策降息定錨'}
                    </Badge>
                  </div>
                  <div className="space-y-2.5">
                    {(
                      Object.entries(activeReactionWeights) as Array<
                        [
                          (
                            | 'employment'
                            | 'fiscal_supply'
                            | 'inflation'
                            | 'growth'
                            | 'policy_rates'
                          ),
                          number,
                        ]
                      >
                    )
                      .sort((a, b) => b[1] - a[1])
                      .map(([focusKey, weight]) => {
                        const isDominant = focusKey === dominantDimKey;
                        const dimMeta = brokerReactionDimensions[focusKey] || {
                          label: focusKey,
                          color: 'bg-slate-700',
                        };
                        return (
                          <div key={focusKey}>
                            <div className="mb-1 flex items-center justify-between text-xs">
                              <span
                                className={
                                  isDominant
                                    ? 'font-bold text-indigo-950 flex items-center gap-1'
                                    : 'text-slate-600 font-medium'
                                }
                              >
                                {dimMeta.label}
                                {isDominant && (
                                  <span className="ml-1 text-[10px] text-amber-600 font-bold bg-amber-50 px-1 py-0.2 rounded border border-amber-200">
                                    [主要定價錨點]
                                  </span>
                                )}
                              </span>
                              <span className="font-mono font-bold text-slate-800">
                                {weight}%
                              </span>
                            </div>
                            <div className="h-2 overflow-hidden rounded-full bg-slate-200 ring-1 ring-slate-200">
                              <div
                                className={`h-full rounded-full transition-all duration-500 ${
                                  isDominant
                                    ? 'bg-gradient-to-r from-amber-500 to-indigo-600'
                                    : 'bg-slate-400'
                                }`}
                                style={{
                                  width: `${Math.min(Math.max(weight, 0), 100)}%`,
                                }}
                              />
                            </div>
                          </div>
                        );
                      })}
                  </div>
                </div>

                <div className="rounded-xl border border-sky-200/80 bg-sky-50/70 p-4 flex flex-col justify-between shadow-2xs">
                  <div>
                    <div className="flex items-center justify-between">
                      <p className="text-xs font-bold text-sky-950">
                        券商研報時效涵蓋
                      </p>
                      <Badge className="bg-sky-700 text-white text-[10px] font-semibold px-1.5 py-0">
                        {timelineGranularity === 'weekly'
                          ? '週度週期'
                          : timelineGranularity === 'daily'
                            ? '日度動態'
                            : '月度範式'}
                      </Badge>
                    </div>
                    <p className="mt-2 font-mono text-xs font-bold text-sky-950">
                      {timelineDateRange.start} → {timelineDateRange.end}
                    </p>
                    <p className="mt-2 text-xs leading-relaxed text-sky-900">
                      當前篩選涵蓋{' '}
                      <strong>{timelineFilteredEvents.length}</strong>{' '}
                      筆券商交易主題，涵蓋{' '}
                      <strong>{availableBrokers.length}</strong>{' '}
                      家國際大型投行。
                    </p>
                  </div>
                  <div className="mt-3 rounded-lg bg-white/80 border border-sky-100 p-2.5 text-[11px] text-slate-700 space-y-1">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-slate-600">
                        當前券商視角：
                      </span>
                      <span className="font-bold text-sky-950">
                        {selectedReactionBroker === 'ALL'
                          ? '全體券商共識'
                          : availableBrokers.find(
                              (b) => b.id === selectedReactionBroker,
                            )?.name || selectedReactionBroker}
                      </span>
                    </div>
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-slate-600">
                        當前播放進度：
                      </span>
                      <span className="font-mono font-bold text-indigo-700">
                        {timelineFilteredEvents.length > 0
                          ? `${timelineCursor + 1} / ${timelineFilteredEvents.length}`
                          : '0 / 0'}
                      </span>
                    </div>
                  </div>
                </div>
              </div>

              {/* 2. 切換券商研報追蹤 (Broker Selector Pills) */}
              <div className="rounded-xl border border-slate-200 bg-white p-3 shadow-2xs">
                <div className="mb-2 flex flex-wrap items-center justify-between gap-1">
                  <span className="text-xs font-bold text-slate-700 flex items-center gap-1.5">
                    <Building2 className="size-3.5 text-indigo-600" />
                    切換券商研報追蹤：
                  </span>
                  <span className="font-mono text-[11px] text-slate-500">
                    已選：
                    {selectedReactionBroker === 'ALL'
                      ? '全體券商'
                      : selectedReactionBroker.toUpperCase()}{' '}
                    ({timelineFilteredEvents.length} 則主題)
                  </span>
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  <Button
                    type="button"
                    size="sm"
                    variant={
                      selectedReactionBroker === 'ALL' ? 'default' : 'outline'
                    }
                    className={`h-7 px-2.5 text-xs font-semibold cursor-pointer ${
                      selectedReactionBroker === 'ALL'
                        ? 'bg-indigo-700 text-white shadow-2xs'
                        : 'bg-white text-slate-700 border-slate-200 hover:bg-slate-50'
                    }`}
                    onClick={() => {
                      setSelectedReactionBroker('ALL');
                      setTimelineCursor(0);
                      setTimelinePlaying(false);
                    }}
                  >
                    🏛️ 全體券商 (
                    {data.thematic_timeline?.timeline_items?.length || 0})
                  </Button>
                  {availableBrokers.map((b) => {
                    const count = (
                      data.thematic_timeline?.timeline_items || []
                    ).filter((item) => item.broker_id === b.id).length;
                    const isSelected = selectedReactionBroker === b.id;
                    return (
                      <Button
                        key={b.id}
                        type="button"
                        size="sm"
                        variant={isSelected ? 'default' : 'outline'}
                        className={`h-7 px-2 text-xs font-medium cursor-pointer ${
                          isSelected
                            ? 'bg-indigo-700 text-white shadow-2xs font-bold'
                            : 'bg-white text-slate-700 border-slate-200 hover:bg-slate-50'
                        }`}
                        onClick={() => {
                          setSelectedReactionBroker(b.id);
                          setTimelineCursor(0);
                          setTimelinePlaying(false);
                        }}
                      >
                        {b.name}{' '}
                        <span className="ml-1 opacity-70 font-mono text-[10px]">
                          ({count})
                        </span>
                      </Button>
                    );
                  })}
                </div>
              </div>

              {/* 3. 時間軸播放控制器與橫向滾動軌道 (Playback Controls & Track) */}
              <div className="space-y-2.5">
                <div className="flex flex-wrap items-center gap-2.5 bg-slate-50 p-2.5 rounded-xl border border-slate-200">
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={handleToggleTimelinePlay}
                    disabled={timelineFilteredEvents.length < 2}
                    aria-label={
                      timelinePlaying ? '暫停時間軸回放' : '播放主題時間軸'
                    }
                    className={`shrink-0 h-8 gap-1 text-xs font-bold cursor-pointer ${
                      timelinePlaying
                        ? 'bg-amber-100 text-amber-900 border-amber-300'
                        : 'bg-white text-slate-700'
                    } ${timelineFilteredEvents.length < 2 ? 'opacity-50 cursor-not-allowed' : ''}`}
                  >
                    {timelinePlaying ? (
                      <Pause className="size-3.5" />
                    ) : (
                      <Play className="size-3.5 fill-slate-700" />
                    )}
                    {timelinePlaying ? '暫停' : '動態回放'}
                  </Button>
                  <input
                    aria-label="研報時間軸位置"
                    type="range"
                    min={0}
                    max={Math.max(timelineFilteredEvents.length - 1, 0)}
                    value={Math.min(
                      timelineCursor,
                      Math.max(timelineFilteredEvents.length - 1, 0),
                    )}
                    onChange={(e) => {
                      setTimelineCursor(Number(e.target.value));
                      setTimelinePlaying(false);
                    }}
                    className="h-2 min-w-[120px] flex-1 accent-indigo-700 cursor-pointer"
                  />
                  <span className="shrink-0 font-mono text-xs font-bold text-slate-700">
                    {timelineFilteredEvents.length > 0
                      ? `${timelineCursor + 1} / ${timelineFilteredEvents.length}`
                      : '0 / 0'}
                  </span>
                  <div className="flex items-center gap-1 shrink-0">
                    <Button
                      type="button"
                      size="icon"
                      variant="outline"
                      className="size-7 rounded-lg bg-white shadow-2xs hover:bg-slate-100 cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed"
                      disabled={timelineFilteredEvents.length <= 1}
                      onClick={() => handleStepTimeline(-1)}
                      title={
                        timelineFilteredEvents.length <= 1
                          ? '無上一則研報'
                          : `切換至上一則研報 (第 ${timelineCursor === 0 ? timelineFilteredEvents.length : timelineCursor} 筆)`
                      }
                    >
                      <ChevronLeft className="size-4 text-slate-700" />
                    </Button>
                    <Button
                      type="button"
                      size="icon"
                      variant="outline"
                      className="size-7 rounded-lg bg-white shadow-2xs hover:bg-slate-100 cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed"
                      disabled={timelineFilteredEvents.length <= 1}
                      onClick={() => handleStepTimeline(1)}
                      title={
                        timelineFilteredEvents.length <= 1
                          ? '無下一則研報'
                          : `切換至下一則研報 (第 ${timelineCursor + 1 >= timelineFilteredEvents.length ? 1 : timelineCursor + 2} 筆)`
                      }
                    >
                      <ChevronRight className="size-4 text-slate-700" />
                    </Button>
                  </div>
                </div>

                {/* 橫向事件小卡軌道 */}
                <div
                  ref={timelineTrackScrollRef}
                  className="flex gap-2 overflow-x-auto pb-2 pt-1 [&::-webkit-scrollbar]:h-2 [&::-webkit-scrollbar-track]:bg-slate-100 [&::-webkit-scrollbar-track]:rounded-full [&::-webkit-scrollbar-thumb]:bg-slate-300 hover:[&::-webkit-scrollbar-thumb]:bg-slate-400 [&::-webkit-scrollbar-thumb]:rounded-full"
                >
                  {timelineFilteredEvents.map((item, index) => {
                    const isSelected = index === timelineCursor;
                    return (
                      <button
                        key={item.id || index}
                        type="button"
                        onClick={() => {
                          setTimelineCursor(index);
                          setTimelinePlaying(false);
                        }}
                        className={`min-w-[150px] max-w-[170px] shrink-0 rounded-xl border px-3 py-2.5 text-left transition-all cursor-pointer ${
                          isSelected
                            ? 'border-indigo-600 bg-indigo-50/80 ring-2 ring-indigo-400/40 shadow-xs'
                            : 'bg-white border-slate-200 hover:border-slate-300 hover:bg-slate-50/80'
                        }`}
                      >
                        <div className="flex items-center justify-between gap-1 mb-1">
                          <span className="font-mono text-[10px] text-slate-500 font-semibold">
                            {item.date}
                          </span>
                          <span className="text-[9px] px-1 py-0.2 rounded font-mono font-bold bg-slate-100 text-slate-700">
                            {item.country}
                          </span>
                        </div>
                        <span className="block truncate text-xs font-bold text-slate-900 mb-1">
                          {item.broker_name}
                        </span>
                        <div className="flex items-center justify-between text-[10px] gap-1">
                          <span className="truncate text-indigo-700 font-medium">
                            {item.dominant_label || '政策定錨'}
                          </span>
                          <span
                            className={`shrink-0 font-bold px-1 rounded text-[9.5px] ${
                              item.stance === 'steepener'
                                ? 'bg-emerald-100 text-emerald-800'
                                : item.stance === 'dovish'
                                  ? 'bg-blue-100 text-blue-800'
                                  : item.stance === 'hawkish'
                                    ? 'bg-rose-100 text-rose-800'
                                    : 'bg-slate-100 text-slate-700'
                            }`}
                          >
                            {item.stance === 'steepener'
                              ? '牛陡'
                              : item.stance === 'dovish'
                                ? '鴿派'
                                : item.stance === 'hawkish'
                                  ? '鷹派'
                                  : item.stance === 'spread'
                                    ? '利差'
                                    : '中性'}
                          </span>
                        </div>
                      </button>
                    );
                  })}
                </div>
              </div>
              {/* 4. 當前選中研報之「反應函數與交易主題深度剖析」面板 (Selected Thesis Inspector) */}
              {activeReactionEvent && (
                <article className="rounded-xl border border-slate-200 bg-gradient-to-br from-white to-slate-50/60 p-5 shadow-xs space-y-4">
                  <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-100 pb-3">
                    <div>
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className="text-sm font-bold text-slate-950">
                          {activeReactionEvent.broker_name}
                        </span>
                        <Badge
                          variant="outline"
                          className={`text-[10px] font-semibold ${activeReactionEvent.broker_badge_class}`}
                        >
                          {activeReactionEvent.country} 利率策略
                        </Badge>
                        <span className="font-mono text-xs text-slate-500 font-medium">
                          發布日期：
                          {activeReactionEvent.date_label ||
                            activeReactionEvent.date}
                        </span>
                        <span className="font-mono text-xs font-bold text-slate-700 bg-slate-100 px-1.5 py-0.5 rounded">
                          Stance Score:{' '}
                          {signed(activeReactionEvent.stance_score ?? 0, 2)}
                        </span>
                      </div>
                    </div>

                    <div className="flex items-center gap-2 flex-wrap">
                      {activeReactionEvent.turn_label && (
                        <Badge className="bg-amber-100 text-amber-900 border-amber-300 font-bold text-xs">
                          ⚡ {activeReactionEvent.turn_label}
                        </Badge>
                      )}
                      <Badge
                        variant="outline"
                        className="border-indigo-200 bg-indigo-50 text-indigo-900 text-xs font-semibold"
                      >
                        {activeReactionEvent.dominant_label || '政策定錨'}
                      </Badge>
                      <Badge
                        className={`text-xs font-bold ${
                          activeReactionEvent.stance === 'steepener'
                            ? 'bg-emerald-700 text-white'
                            : activeReactionEvent.stance === 'dovish'
                              ? 'bg-blue-700 text-white'
                              : activeReactionEvent.stance === 'hawkish'
                                ? 'bg-rose-700 text-white'
                                : 'bg-slate-800 text-white'
                        }`}
                      >
                        {activeReactionEvent.stance_label || '中性配置'}
                      </Badge>
                    </div>
                  </div>

                  {/* 研報標題 */}
                  <div>
                    <h4
                      className="text-base font-bold text-slate-950 hover:text-sky-700 cursor-pointer flex items-center gap-1.5 transition-colors"
                      title="點擊前往研報資料庫查閱完整母研報"
                    >
                      <button
                        type="button"
                        className="text-left"
                        onClick={() =>
                          onNavigateToBroker?.(
                            brokerSource(activeReactionEvent.broker_id),
                          )
                        }
                      >
                        {activeReactionEvent.title}
                        <ExternalLink className="size-4 text-sky-600 inline-block" />
                      </button>
                    </h4>
                    {activeReactionEvent.report_title &&
                      activeReactionEvent.report_title !==
                        activeReactionEvent.title && (
                        <p className="text-xs text-slate-500 mt-1 font-medium">
                          收錄於旗艦研報：
                          <span className="text-slate-700 font-semibold">
                            {activeReactionEvent.report_title}
                          </span>
                        </p>
                      )}
                  </div>

                  {/* 核心驅動：中文為主，英文並列 */}
                  <div className="rounded-lg bg-slate-50 p-3.5 border border-slate-200/80 space-y-1.5">
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-bold text-slate-800 flex items-center gap-1">
                        <Flame className="size-3.5 text-amber-500" />
                        宏觀核心驅動 (Macro Driver)
                      </span>
                      <span className="text-[10px] text-slate-400 font-mono">
                        中文提煉 · 研報原文對映
                      </span>
                    </div>
                    <p className="text-xs font-bold text-sky-950 leading-relaxed">
                      {activeReactionEvent.driver_zh ||
                        activeReactionEvent.driver}
                    </p>
                    {activeReactionEvent.driver_zh &&
                      activeReactionEvent.driver &&
                      activeReactionEvent.driver_zh !==
                        activeReactionEvent.driver && (
                        <p className="text-[11px] text-slate-500 font-mono italic leading-relaxed border-t border-slate-200/60 pt-1">
                          EN: {activeReactionEvent.driver}
                        </p>
                      )}
                  </div>

                  {/* Trigger 觸發條件方塊 (央行時間軸特色) */}
                  <div className="rounded-lg border border-amber-200 bg-amber-50/80 p-3 text-xs leading-relaxed text-amber-950">
                    <div className="flex items-center gap-1.5 font-bold mb-1">
                      <Target className="size-3.5 text-amber-600" />
                      <span>Trigger (觸發條件與關鍵定價門檻)：</span>
                    </div>
                    <p className="text-amber-900 font-medium">
                      {activeReactionEvent.trigger_reason ||
                        '官方高頻總經數據或央行利率會議決議；需與當期通膨及就業數據一併判讀。'}
                    </p>
                  </div>

                  {/* 宏觀背景數據卡群 (Macro Context Cards - 3 筆) */}
                  {activeReactionEvent.macro_context &&
                    activeReactionEvent.macro_context.length > 0 && (
                      <div className="grid gap-2 sm:grid-cols-3">
                        {activeReactionEvent.macro_context.map((point, idx) => (
                          <div
                            key={idx}
                            className="rounded-lg border border-slate-200 bg-white p-3 shadow-2xs"
                          >
                            <p className="text-[10px] font-bold text-slate-500">
                              {point.label}
                            </p>
                            <p className="mt-1 font-mono text-sm font-extrabold text-slate-950">
                              {point.value}
                            </p>
                            <p className="mt-1 text-[10px] font-mono text-slate-400">
                              {point.period}
                            </p>
                          </div>
                        ))}
                      </div>
                    )}

                  {/* 雙軌部位建議：主要建議 vs 實務選項 */}
                  <div className="grid gap-3 md:grid-cols-2 pt-1">
                    <div className="rounded-lg border border-indigo-200 bg-indigo-50/40 p-3 space-y-1">
                      <div className="flex items-center gap-1.5 text-xs font-bold text-indigo-950">
                        <BookOpenText className="size-3.5 text-indigo-700" />
                        <span>📑 研究報告建議部位 (主要建議)：</span>
                      </div>
                      <p className="text-xs text-indigo-900 font-semibold leading-relaxed">
                        {activeReactionEvent.research_recommendation ||
                          activeReactionEvent.recommended_expression}
                      </p>
                    </div>

                    <div className="rounded-lg border border-cyan-200 bg-cyan-50/40 p-3 space-y-1">
                      <div className="flex items-center gap-1.5 text-xs font-bold text-cyan-950">
                        <Sparkles className="size-3.5 text-cyan-700" />
                        <span>⚡ 交易台建構選項 (實務選項)：</span>
                      </div>
                      <p className="text-xs text-cyan-900 font-semibold leading-relaxed font-mono">
                        {activeReactionEvent.recommended_expression}
                      </p>
                    </div>
                  </div>

                  {/* 底部操作與導航按鈕列 */}
                  <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-100">
                    <div className="flex items-center gap-2">
                      {activeReactionEvent.original_section && (
                        <Badge
                          variant="outline"
                          className="text-[10px] text-slate-600 bg-slate-50 border-slate-200"
                        >
                          出處段落：{activeReactionEvent.original_section}
                          {activeReactionEvent.original_page
                            ? ` · 第 ${activeReactionEvent.original_page} 頁`
                            : ''}
                        </Badge>
                      )}
                    </div>

                    <div className="flex items-center gap-2">
                      <Button
                        size="sm"
                        variant="outline"
                        className="h-8 text-xs text-sky-800 border-sky-300 hover:bg-sky-50 font-semibold cursor-pointer"
                        onClick={() =>
                          onNavigateToBroker?.(
                            brokerSource(activeReactionEvent.broker_id),
                          )
                        }
                      >
                        <FileText className="size-3.5 mr-1 text-sky-600" />
                        查看母研報與段落出處
                      </Button>
                      <Button
                        size="sm"
                        className="h-8 text-xs bg-cyan-700 hover:bg-cyan-800 text-white font-bold cursor-pointer"
                        onClick={() =>
                          handleImportTimelineItem(activeReactionEvent)
                        }
                      >
                        <FileText className="size-3.5 mr-1" />
                        加入 Trade Sheet
                      </Button>
                    </div>
                  </div>
                </article>
              )}

              {/* 5. 顆粒度視角結構卡片流 (Weekly / Daily / Monthly) */}
              {timelineGranularity === 'weekly' && (
                <div className="space-y-3">
                  <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-4">
                    {(data.thematic_timeline.weekly_groups || []).map((w) => {
                      const isSelected = timelineWeeklyFilter === w.week_id;
                      return (
                        <button
                          type="button"
                          key={w.week_id}
                          onClick={() => {
                            setTimelineWeeklyFilter((prev) =>
                              prev === w.week_id ? 'ALL' : w.week_id,
                            );
                          }}
                          className={`cursor-pointer rounded-xl border p-3.5 transition-all ${
                            isSelected
                              ? 'border-indigo-600 bg-indigo-50/70 ring-2 ring-indigo-300 shadow-sm'
                              : 'border-slate-200 bg-white hover:border-indigo-300 hover:shadow-xs'
                          }`}
                        >
                          <div className="flex items-center justify-between border-b border-slate-100 pb-2 mb-2">
                            <span className="font-mono text-xs font-bold text-indigo-700">
                              {w.week_id}
                            </span>
                            <span className="text-[10px] text-slate-500 font-medium">
                              {w.date_range}
                            </span>
                          </div>
                          <h4 className="text-xs font-bold text-slate-900 mb-1">
                            {w.regime_label}
                          </h4>
                          <p className="text-[11px] text-slate-600 line-clamp-2 leading-relaxed mb-2">
                            {w.macro_narrative}
                          </p>
                          <div className="flex items-center justify-between text-[10px] pt-1.5 border-t border-slate-100 text-slate-500">
                            <span className="font-medium">
                              主導：{w.dominant_label || '政策定錨'}
                            </span>
                            <span className="font-bold text-indigo-700 font-mono">
                              {w.theme_count} 筆主題
                            </span>
                          </div>
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}

              {timelineGranularity === 'daily' && (
                <div className="rounded-xl border border-slate-200 bg-white p-3 space-y-2">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-bold text-slate-700">
                      日度動態快選列：
                    </span>
                    <span className="text-slate-400 text-[10px]">
                      點擊鎖定特定交易日
                    </span>
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <Button
                      size="sm"
                      variant={
                        timelineDailyFilter === 'ALL' ? 'default' : 'outline'
                      }
                      className={`h-6 text-xs px-2 ${timelineDailyFilter === 'ALL' ? 'bg-indigo-700 text-white' : 'bg-white text-slate-700'}`}
                      onClick={() => setTimelineDailyFilter('ALL')}
                    >
                      全部日期
                    </Button>
                    {(data.thematic_timeline.daily_groups || []).map((d) => (
                      <Button
                        key={d.date}
                        size="sm"
                        variant={
                          timelineDailyFilter === d.date ? 'default' : 'outline'
                        }
                        className={`h-6 text-xs px-2 font-mono ${
                          timelineDailyFilter === d.date
                            ? 'bg-indigo-700 text-white'
                            : 'bg-white text-slate-600 border-slate-200'
                        }`}
                        onClick={() =>
                          setTimelineDailyFilter((prev) =>
                            prev === d.date ? 'ALL' : d.date,
                          )
                        }
                      >
                        {d.date.slice(5)}{' '}
                        <span className="opacity-70 ml-1 font-sans">
                          ({d.theme_count})
                        </span>
                      </Button>
                    ))}
                  </div>
                </div>
              )}

              {timelineGranularity === 'monthly' && (
                <div className="space-y-2">
                  <div className="grid gap-3.5 md:grid-cols-2">
                    {(data.thematic_timeline.monthly_groups || []).map((m) => {
                      const isSelected = timelineMonthlyFilter === m.month_id;
                      return (
                        <button
                          type="button"
                          key={m.month_id}
                          aria-label={`選擇月份 ${m.month_label}`}
                          onClick={() => {
                            setTimelineMonthlyFilter((prev) =>
                              prev === m.month_id ? 'ALL' : m.month_id,
                            );
                          }}
                          className={`cursor-pointer rounded-xl border p-4 transition-all ${
                            isSelected
                              ? 'border-indigo-600 bg-indigo-50/50 ring-2 ring-indigo-300 shadow-sm'
                              : 'border-slate-200 bg-white hover:border-indigo-300 hover:shadow-xs'
                          }`}
                        >
                          <div className="flex items-start justify-between gap-2 border-b border-slate-100 pb-2.5">
                            <div>
                              <h4 className="text-sm font-bold text-slate-900">
                                {m.month_label}
                              </h4>
                              <span className="text-xs text-slate-500 font-medium">
                                {m.paradigm_summary}
                              </span>
                            </div>
                            <Badge className="text-xs font-bold bg-amber-100 text-amber-900 border-amber-300">
                              {m.regime_label}
                            </Badge>
                          </div>
                          <div className="mt-2.5 space-y-1.5 text-xs text-slate-700">
                            <p className="leading-relaxed">
                              {m.macro_narrative}
                            </p>
                            <div className="rounded bg-slate-50 p-2 text-[11px] border border-slate-200/80">
                              <span className="font-bold text-slate-800">
                                🎯 月度主要基調：
                              </span>
                              <span className="ml-1 text-slate-600">
                                {m.trader_stance}
                              </span>
                            </div>
                            <div className="flex items-center justify-between text-[11px] text-slate-500 pt-1">
                              <span>全月收錄主題數：</span>
                              <span className="font-bold text-indigo-700">
                                {m.theme_count} 筆主題
                              </span>
                            </div>
                          </div>
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}

              {/* 6. 交互控制與多維度篩選欄 (Filter & Batch Operations Toolbar) */}
              <div className="rounded-xl border border-slate-200 bg-white p-3.5 shadow-2xs space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-xs font-bold text-slate-700 flex items-center gap-1.5">
                      <Filter className="size-3.5 text-indigo-600" />
                      篩選與維度：
                    </span>

                    {/* 市場篩選 */}
                    <div className="flex items-center gap-1.5">
                      <span className="text-slate-500 text-xs font-medium">
                        市場：
                      </span>
                      <select
                        value={timelineCountryFilter}
                        onChange={(e) =>
                          setTimelineCountryFilter(e.target.value)
                        }
                        className="rounded border border-slate-200 bg-white px-2 py-1 text-xs font-semibold text-slate-800 cursor-pointer"
                      >
                        <option value="ALL">全部市場 (ALL)</option>
                        <option value="US">🇺🇸 美國 (US)</option>
                        <option value="EA">🇪🇺 歐元區 (EA)</option>
                        <option value="UK">🇬🇧 英國 (UK)</option>
                        <option value="JP">🇯🇵 日本 (JP)</option>
                        <option value="AU">🇦🇺 澳洲 (AU)</option>
                        <option value="DE">🇩🇪 德國 (DE)</option>
                        <option value="IT">🇮🇹 義大利 (IT)</option>
                      </select>
                    </div>
                  </div>

                  <div className="flex items-center gap-2 flex-wrap">
                    <Button
                      size="sm"
                      variant="outline"
                      className="h-7 text-xs text-slate-700 hover:bg-slate-100 font-medium cursor-pointer"
                      onClick={() =>
                        setTimelineSortOrder((prev) =>
                          prev === 'asc' ? 'desc' : 'asc',
                        )
                      }
                      title="切換時間軸排列方向（順序／倒序）"
                    >
                      <Clock className="size-3 mr-1 text-slate-500" />
                      {timelineSortOrder === 'asc'
                        ? '時間順序 (由舊到新) ⬆️'
                        : '時間倒序 (由新到舊) ⬇️'}
                    </Button>
                    <Button
                      size="sm"
                      variant="outline"
                      className="h-7 text-xs text-indigo-700 border-indigo-200 bg-indigo-50/50 hover:bg-indigo-100 font-semibold cursor-pointer"
                      onClick={() => setShowParadigmTable((prev) => !prev)}
                    >
                      {showParadigmTable ? '收合範式對照表' : '展開範式對照表'}
                    </Button>
                  </div>
                </div>

                {/* 批次操作列 */}
                <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-100 text-xs">
                  <span className="text-slate-600 font-medium">
                    當前已勾選：
                    <span className="font-bold text-indigo-700 mx-1">
                      {selectedTimelineThemeIds.length}
                    </span>
                    筆主題
                  </span>
                  <div className="flex items-center gap-2">
                    <Button
                      size="sm"
                      variant="outline"
                      className="h-7 text-xs border-slate-300 text-slate-700 hover:bg-slate-100 cursor-pointer"
                      onClick={() => {
                        const allVisibleIds = timelineFilteredEvents.map(
                          (i) => i.id,
                        );
                        if (
                          selectedTimelineThemeIds.length ===
                          allVisibleIds.length
                        ) {
                          setSelectedTimelineThemeIds([]);
                        } else {
                          setSelectedTimelineThemeIds(allVisibleIds);
                        }
                      }}
                    >
                      {selectedTimelineThemeIds.length > 0
                        ? '取消全選'
                        : '全選目前可見主題'}
                    </Button>
                    {selectedTimelineThemeIds.length > 0 && (
                      <Button
                        size="sm"
                        className="h-7 text-xs bg-indigo-700 hover:bg-indigo-800 text-white font-bold cursor-pointer"
                        onClick={() => {
                          const matched = timelineFilteredEvents.filter((i) =>
                            selectedTimelineThemeIds.includes(i.id),
                          );
                          handleBatchImportTimelineItems(matched);
                        }}
                      >
                        <FileText className="size-3.5 mr-1" />
                        批次送至 Trade Sheet ({selectedTimelineThemeIds.length})
                      </Button>
                    )}
                  </div>
                </div>
              </div>

              {/* 7. 範式轉移跨期對照表 (Thematic Paradigm Shifts Table) */}
              {showParadigmTable && data.thematic_timeline.paradigm_shifts && (
                <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-2xs">
                  <div className="border-b border-slate-100 bg-slate-50/80 px-4 py-2.5 flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <History className="size-4 text-indigo-600" />
                      <span className="text-xs font-bold text-slate-900">
                        宏觀範式演進多維度對照表 (Macro Paradigm Shift
                        Comparison Matrix)
                      </span>
                    </div>
                    <Badge
                      variant="outline"
                      className="text-[10px] text-indigo-700 bg-indigo-50 border-indigo-200"
                    >
                      跨期演進對比
                    </Badge>
                  </div>
                  <div className="overflow-x-auto">
                    <table className="w-full text-left text-xs border-collapse">
                      <thead>
                        <tr className="border-b border-slate-200 bg-slate-50/50 text-slate-700 font-semibold">
                          <th className="py-2.5 px-4 w-44">
                            演進維度 (Dimension)
                          </th>
                          <th className="py-2.5 px-4 bg-amber-50/40 text-amber-950 border-x border-slate-200 w-1/3">
                            <div className="font-bold">
                              Phase 1: 緊縮滯後防禦
                            </div>
                            <div className="text-[10px] font-mono text-amber-800 font-normal">
                              7月 ~ 8月上旬
                            </div>
                          </th>
                          <th className="py-2.5 px-4 bg-rose-50/40 text-rose-950 border-r border-slate-200 w-1/3">
                            <div className="font-bold">
                              Phase 2: 就業放緩與通膨黏性
                            </div>
                            <div className="text-[10px] font-mono text-rose-800 font-normal">
                              8月中下旬
                            </div>
                          </th>
                          <th className="py-2.5 px-4 bg-emerald-50/40 text-emerald-950 w-1/3">
                            <div className="font-bold">
                              Phase 3: 寬鬆確立與結構牛陡
                            </div>
                            <div className="text-[10px] font-mono text-emerald-800 font-normal">
                              8月末 ~ 9月當前
                            </div>
                          </th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100">
                        {data.thematic_timeline.paradigm_shifts.map(
                          (row, idx) => (
                            <tr
                              key={idx}
                              className="hover:bg-slate-50/60 transition-colors"
                            >
                              <td className="py-2.5 px-4 font-bold text-slate-900 bg-slate-50/50">
                                {row.dimension}
                              </td>
                              <td className="py-2.5 px-4 text-slate-700 bg-amber-50/15 border-x border-slate-100 align-top">
                                <p className="font-medium text-[11px]">
                                  {row.phase_1}
                                </p>
                              </td>
                              <td className="py-2.5 px-4 text-slate-700 bg-rose-50/15 border-r border-slate-100 align-top">
                                <p className="font-medium text-[11px]">
                                  {row.phase_2}
                                </p>
                              </td>
                              <td className="py-2.5 px-4 text-slate-800 bg-emerald-50/15 align-top">
                                <p className="font-medium text-[11px] font-semibold text-emerald-950">
                                  {row.phase_3}
                                </p>
                              </td>
                            </tr>
                          ),
                        )}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}

              {/* 5. 歷時交易主題分組卡片流 (Chronological Feed Grouped by Daily / Weekly / Monthly) */}
              <div className="space-y-4">
                <div className="flex items-center justify-between gap-2 border-b border-slate-200 pb-2">
                  <div className="flex items-center gap-2">
                    <CalendarDays className="size-4 text-indigo-600" />
                    <span className="text-sm font-bold text-slate-900">
                      歷時交易主題演進卡片流 (Chronological Thematic Feed)
                    </span>
                    <Badge
                      variant="outline"
                      className="text-[10px] font-semibold text-indigo-800 bg-indigo-50 border-indigo-200"
                    >
                      {timelineGranularity === 'daily'
                        ? '每日逐日動態'
                        : timelineGranularity === 'weekly'
                          ? '每週週期軌道'
                          : '每月大格局'}
                    </Badge>
                  </div>
                </div>

                {/* 卡片列表 */}
                {(() => {
                  let items = [
                    ...(data.thematic_timeline.timeline_items || []),
                  ];
                  if (
                    timelineGranularity === 'weekly' &&
                    timelineWeeklyFilter !== 'ALL'
                  ) {
                    items = items.filter(
                      (i) => i.week_id === timelineWeeklyFilter,
                    );
                  }
                  if (
                    timelineGranularity === 'daily' &&
                    timelineDailyFilter !== 'ALL'
                  ) {
                    items = items.filter((i) => i.date === timelineDailyFilter);
                  }
                  if (
                    timelineGranularity === 'monthly' &&
                    timelineMonthlyFilter !== 'ALL'
                  ) {
                    items = items.filter(
                      (i) => i.month_id === timelineMonthlyFilter,
                    );
                  }
                  if (timelineCountryFilter !== 'ALL') {
                    items = items.filter(
                      (i) => i.country === timelineCountryFilter,
                    );
                  }

                  items.sort((a, b) => {
                    const cmp = (a.date || '').localeCompare(b.date || '');
                    if (cmp !== 0)
                      return timelineSortOrder === 'desc' ? -cmp : cmp;
                    return (a.id || '').localeCompare(b.id || '');
                  });

                  if (items.length === 0) {
                    return (
                      <div className="rounded-xl border border-slate-200 bg-slate-50/50 p-8 text-center text-xs text-slate-500">
                        沒有符合當前篩選條件的主題。請調整日期／週次、市場或券商篩選。
                      </div>
                    );
                  }

                  return (
                    <div className="relative pl-6 space-y-4 before:absolute before:left-2.5 before:top-2 before:bottom-2 before:w-0.5 before:bg-slate-200">
                      {items.map((item) => {
                        const isChecked = selectedTimelineThemeIds.includes(
                          item.id,
                        );
                        return (
                          <div key={item.id} className="relative">
                            {/* 時間軸節點圓點 */}
                            <div
                              className={`absolute -left-[27px] top-4 size-3 rounded-full border-2 bg-white ${
                                item.is_past_week
                                  ? 'border-amber-500 ring-2 ring-amber-200'
                                  : 'border-indigo-500'
                              }`}
                            />

                            {/* 主題卡片 */}
                            <div
                              className={`rounded-xl border p-4 bg-white transition-all ${
                                isChecked
                                  ? 'border-indigo-500 ring-2 ring-indigo-200 bg-indigo-50/20 shadow-xs'
                                  : 'border-slate-200 hover:border-slate-300 hover:shadow-xs'
                              }`}
                            >
                              <div className="space-y-2.5">
                                {/* 標籤列 */}
                                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-2">
                                  <div className="flex flex-wrap items-center gap-1.5">
                                    <input
                                      type="checkbox"
                                      checked={isChecked}
                                      onChange={(e) => {
                                        if (e.target.checked) {
                                          setSelectedTimelineThemeIds(
                                            (prev) => [...prev, item.id],
                                          );
                                        } else {
                                          setSelectedTimelineThemeIds((prev) =>
                                            prev.filter((id) => id !== item.id),
                                          );
                                        }
                                      }}
                                      className="rounded border-slate-300 text-indigo-600 focus:ring-indigo-500 size-3.5 mr-1 cursor-pointer"
                                    />
                                    <span className="font-mono text-xs font-bold text-slate-700 bg-slate-100 px-2 py-0.5 rounded">
                                      📅 {item.date_label || item.date}
                                    </span>
                                    {item.is_past_week && (
                                      <Badge className="text-[9px] bg-amber-500 text-white font-bold px-1.5 py-0">
                                        ⚡ 過去一週研報
                                      </Badge>
                                    )}
                                    {item.week_label && (
                                      <span className="text-[10px] text-slate-500 font-medium bg-slate-50 px-1.5 py-0.5 rounded border border-slate-200">
                                        {item.week_label}
                                      </span>
                                    )}
                                    {item.source_url ? (
                                      <a
                                        href={item.source_url}
                                        target="_blank"
                                        rel="noopener noreferrer"
                                        className={`inline-flex items-center gap-1 text-[10px] font-bold px-2 py-0.5 rounded border hover:underline shadow-2xs ${item.broker_badge_class}`}
                                        title="在新分頁開啟該券商官方網站線上報告本人"
                                      >
                                        <Globe className="size-2.5" />
                                        {item.broker_name}
                                        <ExternalLink className="size-2.5" />
                                      </a>
                                    ) : (
                                      <Badge
                                        variant="outline"
                                        className={`text-[10px] font-bold px-2 py-0.5 ${item.broker_badge_class}`}
                                      >
                                        {item.broker_name}
                                      </Badge>
                                    )}
                                    <Badge
                                      variant="outline"
                                      className="text-[10px] bg-slate-50 font-bold px-1.5 py-0 text-slate-700 border-slate-200"
                                    >
                                      {countryFlag[item.country] ||
                                        item.country}
                                    </Badge>
                                  </div>
                                  <span className="text-[10px] text-slate-400 font-medium font-mono">
                                    {item.horizon}
                                  </span>
                                </div>

                                {/* 主題標題 */}
                                <div>
                                  <h4
                                    className="text-sm font-bold text-slate-900 leading-snug hover:text-indigo-700 cursor-pointer"
                                    title="點擊直達研報庫查看完整出處與分析"
                                  >
                                    <button
                                      type="button"
                                      className="text-left"
                                      onClick={() =>
                                        onNavigateToReport
                                          ? onNavigateToReport(
                                              String(item.report_id || item.id),
                                              item.title,
                                            )
                                          : onNavigateToBroker?.(
                                              brokerSource(item.broker_id),
                                            )
                                      }
                                    >
                                      {item.title}
                                    </button>
                                  </h4>
                                </div>

                                {/* 核心驅動：中文展示 (User Requirement 1) */}
                                <div className="text-xs text-slate-700 bg-slate-50/80 p-2.5 rounded-lg border border-slate-200/80 leading-relaxed font-medium">
                                  <span className="font-bold text-slate-900 mr-1">
                                    💡 核心宏觀驅動：
                                  </span>
                                  {item.driver_zh || item.driver}
                                </div>

                                {/* 核心驅動：英文原文 (User Requirement 3) */}
                                <div className="rounded bg-white/95 p-2 text-[11px] text-slate-700 border border-slate-200">
                                  <span className="font-bold text-slate-800 block mb-0.5">
                                    🌐 核心驅動 (英文原文 Macro Driver)：
                                  </span>
                                  <p className="italic leading-relaxed text-slate-600 font-serif">
                                    {item.driver}
                                  </p>
                                </div>

                                {/* 主要建議：研究報告建議建置部位 */}
                                <div className="rounded-lg bg-amber-50/90 p-2.5 text-xs text-amber-950 border border-amber-300 shadow-2xs">
                                  <div className="flex items-center justify-between gap-1 mb-1">
                                    <span className="font-bold text-amber-900 flex items-center gap-1">
                                      🏛️ 研究報告建議建置部位
                                    </span>
                                    <span className="text-[9.5px] font-bold px-1.5 py-0.2 rounded bg-amber-200 text-amber-950 border border-amber-300">
                                      主要建議 Primary
                                    </span>
                                  </div>
                                  <div className="font-semibold text-amber-950 leading-relaxed">
                                    {item.research_recommendation ||
                                      item.recommended_expression}
                                  </div>
                                </div>

                                {/* 研報原文建議所在段落 (User Requirement 3) */}
                                <div className="rounded-lg bg-indigo-50/70 p-2.5 text-xs text-indigo-950 border border-indigo-200 space-y-1.5 shadow-2xs">
                                  <div className="flex items-center justify-between gap-1 flex-wrap border-b border-indigo-100 pb-1">
                                    <span className="font-bold text-indigo-950 flex items-center gap-1">
                                      <Quote className="size-3 text-indigo-700" />
                                      <span>
                                        研究報告建議部位原文段落出處：
                                      </span>
                                    </span>
                                    <div className="flex items-center gap-1">
                                      {item.original_page && (
                                        <Badge
                                          variant="outline"
                                          className="text-[9.5px] font-bold bg-white text-indigo-800 border-indigo-300"
                                        >
                                          📄 {item.original_page}
                                        </Badge>
                                      )}
                                      {item.original_section && (
                                        <Badge
                                          variant="outline"
                                          className="text-[9.5px] font-medium bg-white text-slate-700 border-slate-300"
                                        >
                                          📑 {item.original_section}
                                        </Badge>
                                      )}
                                    </div>
                                  </div>
                                  <div className="font-mono text-[11px] leading-relaxed text-slate-800 bg-white/95 p-2 rounded border border-indigo-200/80 whitespace-pre-wrap">
                                    &quot;
                                    {item.original_paragraph ||
                                      '參見原版研報對應章節'}
                                    &quot;
                                  </div>
                                </div>

                                {/* 實務選項：交易台據此建構選項 */}
                                <div className="rounded-lg bg-cyan-50/80 p-2 text-xs text-cyan-950 border border-cyan-200">
                                  <div className="flex items-center justify-between gap-1 mb-0.5">
                                    <span className="font-semibold text-cyan-900 text-[11px] flex items-center gap-1">
                                      🎯 交易台據此建構選項
                                    </span>
                                    <span className="text-[9.5px] font-semibold px-1.5 py-0.2 rounded bg-cyan-100 text-cyan-900 border border-cyan-300">
                                      實務選項 Desk Option
                                    </span>
                                  </div>
                                  <div className="font-mono text-[11px] font-medium text-cyan-950 bg-cyan-50/70 p-1.5 rounded border border-cyan-200/80 leading-snug">
                                    {item.recommended_expression}
                                  </div>
                                </div>

                                {/* 風險催化劑 */}
                                {item.risk_catalyst && (
                                  <div className="flex items-start gap-1.5 text-[11px] text-amber-900 bg-amber-50/60 p-2 rounded border border-amber-200/70">
                                    <ShieldAlert className="size-3.5 text-amber-600 shrink-0 mt-0.5" />
                                    <div>
                                      <span className="font-bold">
                                        風險催化劑 / 停損考量：
                                      </span>
                                      <span>{item.risk_catalyst}</span>
                                    </div>
                                  </div>
                                )}
                              </div>

                              {/* 操作按鈕 */}
                              <div className="mt-3 pt-2.5 border-t border-slate-100 flex flex-wrap items-center justify-between gap-2">
                                <div className="flex items-center gap-2 flex-wrap">
                                  <Button
                                    size="sm"
                                    className="h-7 px-2.5 text-xs font-bold text-white bg-indigo-600 hover:bg-indigo-700 gap-1.5 shadow-2xs cursor-pointer"
                                    onClick={() =>
                                      onNavigateToReport
                                        ? onNavigateToReport(
                                            String(item.report_id || item.id),
                                            item.title,
                                          )
                                        : onNavigateToBroker?.(
                                            brokerSource(item.broker_id),
                                          )
                                    }
                                    title="點擊前往「研報與短評資料庫」查閱完整分析、宏觀推論與原文出處"
                                  >
                                    <BookOpenText className="size-3.5 text-indigo-200" />
                                    <span>📖 在研報庫中查看細節 ➔</span>
                                  </Button>
                                  <Button
                                    size="sm"
                                    variant={isChecked ? 'default' : 'outline'}
                                    className={`h-7 text-xs font-semibold cursor-pointer ${
                                      isChecked
                                        ? 'bg-indigo-700 text-white'
                                        : 'border-indigo-200 text-indigo-800 hover:bg-indigo-50'
                                    }`}
                                    onClick={() => {
                                      if (isChecked) {
                                        setSelectedTimelineThemeIds((prev) =>
                                          prev.filter((id) => id !== item.id),
                                        );
                                      } else {
                                        setSelectedTimelineThemeIds((prev) => [
                                          ...prev,
                                          item.id,
                                        ]);
                                      }
                                    }}
                                  >
                                    {isChecked ? '取消勾選' : '勾選此主題'}
                                  </Button>
                                </div>
                                <div className="flex items-center gap-1.5 flex-wrap">
                                  <a
                                    href={`${API}/reports/${item.report_id || item.id}/pdf?download=1`}
                                    target="_blank"
                                    rel="noreferrer"
                                    download={
                                      item.pdf_filename ||
                                      `${item.report_id || 'report'}.pdf`
                                    }
                                    className="inline-flex items-center gap-1 h-7 text-xs font-bold text-rose-700 hover:text-rose-900 bg-rose-50 hover:bg-rose-100 px-2.5 py-1 rounded-md border border-rose-200 shadow-2xs transition-all cursor-pointer"
                                    title="下載此主題對應之本地官方原版研報 PDF"
                                  >
                                    <FileText className="size-3 text-rose-600" />
                                    <span>📄 本地原版 PDF</span>
                                    {Boolean(item.pdf_size) && (
                                      <span className="text-[10px] text-rose-500 font-mono font-normal">
                                        (
                                        {Math.round(
                                          Number(item.pdf_size) / 1024,
                                        )}
                                        KB)
                                      </span>
                                    )}
                                  </a>
                                  {item.source_url && (
                                    <Button
                                      size="sm"
                                      variant="outline"
                                      className="h-7 text-xs font-bold text-emerald-800 border-emerald-300 bg-emerald-50 hover:bg-emerald-100 hover:text-emerald-950 shadow-2xs gap-1 cursor-pointer"
                                      nativeButton={false}
                                      render={
                                        <a
                                          aria-label="開啟原始研報"
                                          href={item.source_url}
                                          target="_blank"
                                          rel="noopener noreferrer"
                                          title="在新分頁直達該券商官方研究報告網站開啟線上報告本人"
                                        />
                                      }
                                    >
                                      <Globe className="size-3 text-emerald-600" />
                                      官網線上報告本人 ↗
                                    </Button>
                                  )}
                                  <Button
                                    size="sm"
                                    className="h-7 text-xs bg-indigo-700 hover:bg-indigo-800 text-white font-semibold cursor-pointer"
                                    onClick={() =>
                                      handleImportTimelineItem(item)
                                    }
                                    title="將此交易主題直接送至 Trade Sheet 定價"
                                  >
                                    <FileText className="size-3 mr-1" />
                                    送 Trade Sheet
                                  </Button>
                                </div>
                              </div>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  );
                })()}
              </div>
            </div>
          )}

          {/* Tab d.) 各國熱點雷達 (Country Matrix) */}
          {activeTab === 'radar' && (
            <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
              <table className="w-full text-left text-xs border-collapse">
                <thead>
                  <tr className="border-b border-slate-200 bg-slate-50 text-slate-700 font-semibold">
                    <th className="py-3 px-4">主權國家 / 貨幣</th>
                    <th className="py-3 px-4">關注熱度</th>
                    <th className="py-3 px-4">a.) 經濟驅動核心焦點</th>
                    <th className="py-3 px-4">b.) 交易台最推薦策略表達式</th>
                    <th className="py-3 px-4 text-right">操作</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {Object.keys(data.country_focus_matrix || {}).length === 0 ? (
                    <tr>
                      <td
                        colSpan={5}
                        className="py-12 text-center text-xs text-slate-400"
                      >
                        目前資料庫無研報，暫無各國熱點數據
                      </td>
                    </tr>
                  ) : (
                    Object.entries(data.country_focus_matrix).map(
                      ([code, m]) => {
                        const isCurrentCountry = selectedCountry === code;
                        return (
                          <tr
                            key={code}
                            className={`hover:bg-slate-50/80 transition-colors ${isCurrentCountry ? 'bg-sky-50/50' : ''}`}
                          >
                            <td className="py-3 px-4 font-bold text-slate-900 whitespace-nowrap">
                              <span className="text-sm mr-2">
                                {code === 'US'
                                  ? '🇺🇸'
                                  : code === 'UK'
                                    ? '🇬🇧'
                                    : code === 'EA'
                                      ? '🇪🇺'
                                      : code === 'FR'
                                        ? '🇫🇷'
                                        : code === 'DE'
                                          ? '🇩🇪'
                                          : code === 'IT'
                                            ? '🇮🇹'
                                            : '🌐'}
                              </span>
                              {countryFlag[code] || code}
                            </td>
                            <td
                              aria-label={`熱度 ${m.heat_score}`}
                              className="py-3 px-4 whitespace-nowrap"
                            >
                              <div className="flex items-center gap-2">
                                <span className="font-bold text-slate-900">
                                  {m.heat_score}
                                </span>
                                <div className="w-16 h-1.5 rounded-full bg-slate-100 overflow-hidden">
                                  <div
                                    className={`h-full ${getHeatBarColor(m.heat_score)}`}
                                    style={{ width: `${m.heat_score}%` }}
                                  />
                                </div>
                              </div>
                            </td>
                            <td className="py-3 px-4 font-medium text-slate-700">
                              {m.macro_focus}
                            </td>
                            <td className="py-3 px-4">
                              <span className="font-mono text-cyan-950 font-medium bg-cyan-50 border border-cyan-200 px-2 py-0.5 rounded text-[11px]">
                                {m.strategy_focus}
                              </span>
                            </td>
                            <td className="py-3 px-4 text-right whitespace-nowrap">
                              <Button
                                size="sm"
                                variant={
                                  isCurrentCountry ? 'default' : 'outline'
                                }
                                className={`h-7 text-xs ${isCurrentCountry ? 'bg-slate-900 text-white' : ''}`}
                                onClick={() => onSelectCountry(code)}
                              >
                                {isCurrentCountry
                                  ? '已選取該國'
                                  : '切換該國主題'}
                              </Button>
                            </td>
                          </tr>
                        );
                      },
                    )
                  )}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      }
    </Card>
  );
}
