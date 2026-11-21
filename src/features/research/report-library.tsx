import { ResearchConsensus } from '@/features/research/broker-consensus';
import { Alert, AlertDescription } from '@/shared/ui/alert-control';
import { Badge } from '@/shared/ui/badge-control';
import { Button } from '@/shared/ui/button-control';
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/shared/ui/card-control';
import { Checkbox } from '@/shared/ui/checkbox-control';
import { Input } from '@/shared/ui/input-control';
import { Textarea } from '@/shared/ui/textarea-control';
import {
  Activity,
  AlertCircle,
  BookOpenText,
  CheckCircle2,
  Compass,
  ExternalLink,
  FileText,
  Flame,
  Layers,
  LoaderCircle,
  Plus,
  Quote,
  RefreshCw,
  Save,
  Sparkles,
} from 'lucide-react';
import {
  SyntheticEvent,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from 'react';
import {
  API,
  createMutationClient,
  errorMessage,
  fetchWithTimeout,
  readJson,
  awaitCrawlerResult,
  pollCrawlerJob,
  request,
  type CrawlerResult,
  type CrawlerStatus,
} from '../../shared/api-client';
import { CrawlerResults } from './crawler-results';
import {
  Empty,
  Field,
  NativeSelect,
  crawlerMessage,
  reportFrequency,
  textValue,
} from '../../shared/dashboard-helpers';
import type {
  RatesTableData,
  ReportHeatmapData,
  SovereignTradingTheme,
} from '../../shared/types/dashboard-types';
import { RatesStatisticsTableWidget } from './report-statistics';
import { ReportThemesHeatmapCard } from './research-heatmap';
import { ReportList } from './report-list';
import {
  isBofaReport,
  isCitiReport,
  isBnpReport,
  isScReport,
  officialLabels,
  matchesOfficial,
  toggleOfficial,
  matchesReportAsset,
  reportAssetLabel,
} from './report-classification';
import { OriginalReport } from './original-report';
import {
  ReportReader,
  ReportHeading,
  ReportTabs,
  ReportSummary,
  type ReportDetailTab,
  cleanReportTitle,
} from './report-reader';

export function ReportsView({
  reports,
  reloadAfter,
  onImportThemes,
}: {
  reports: Record<string, unknown>[];
  reloadAfter: (t: string) => Promise<void>;
  onImportThemes: (themes: SovereignTradingTheme[]) => void;
}) {
  const mutate = useMemo(() => createMutationClient(API), []);
  const [saving, setSaving] = useState(false);
  const [extracting, setExtracting] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [extractionInfo, setExtractionInfo] = useState<string | null>(null);
  const [pdfPayload, setPdfPayload] = useState<{
    name: string;
    base64: string;
  } | null>(null);
  const [keyPoints, setKeyPoints] = useState('');
  const [inference, setInference] = useState('');
  const [outcome, setOutcome] = useState('');
  const [zhKeyPoints, setZhKeyPoints] = useState('');
  const [zhInference, setZhInference] = useState('');
  const [zhOutcome, setZhOutcome] = useState('');
  const [tierFilter, setTierFilter] = useState<
    'ALL' | 'DAILY' | 'WEEKLY' | 'DEEP_DIVE'
  >('ALL');
  const [selectedAssets, setSelectedAssets] = useState<string[]>(['ALL']);
  const [selectedSources, setSelectedSources] = useState<string[]>(['ALL']);
  const [officialAssets, setOfficialAssets] = useState<string[]>(['ALL']);
  const [officialTypes, setOfficialTypes] = useState<string[]>(['ALL']);
  const officialAssetOptions = useMemo(
    () =>
      [
        ...new Set(
          reports.flatMap((r) => officialLabels(r, 'source_asset_classes')),
        ),
      ].sort(),
    [reports],
  );
  const officialTypeOptions = useMemo(
    () =>
      [
        ...new Set(
          reports.flatMap((r) => officialLabels(r, 'source_publication_types')),
        ),
      ].sort(),
    [reports],
  );
  const [heatmapTimeframe, setHeatmapTimeframe] = useState<'1w' | 'all'>('1w');
  const [activeSubTab, setActiveSubTab] = useState<
    'consensus' | 'themes' | 'database' | 'create' | 'crawler'
  >('consensus');
  const [reportSearchQuery, setReportSearchQuery] = useState('');
  const [selectedReportId, setSelectedReportId] = useState<string | null>(null);
  const [reportDetailTab, setReportDetailTab] =
    useState<ReportDetailTab>('zero_inference');
  const [showReportDetail, setShowReportDetail] = useState(false);
  const [focusedReportId, setFocusedReportId] = useState<string | null>(null);
  const openReport = (id: string) => {
    setSelectedReportId(id);
    setShowReportDetail(true);
    setHighlightThemeTitle(null);
    setFocusedReportId(null);
    setCopiedSection(null);
  };
  const [highlightThemeTitle, setHighlightThemeTitle] = useState<string | null>(
    null,
  );
  const [copiedSection, setCopiedSection] = useState<string | null>(null);

  const handleCopyText = (text: string, sectionId: string) => {
    void navigator.clipboard
      .writeText(text)
      .then(() => {
        setCopiedSection(sectionId);
        setTimeout(() => setCopiedSection(null), 2000);
      })
      .catch(() => setUploadError('複製失敗，請檢查瀏覽器剪貼簿權限。'));
  };

  const toggleAssetFilter = (val: string) => {
    if (val === 'ALL') {
      setSelectedAssets(['ALL']);
      return;
    }
    setSelectedAssets((prev) => {
      const withoutAll = prev.filter((x) => x !== 'ALL');
      if (withoutAll.includes(val)) {
        const next = withoutAll.filter((x) => x !== val);
        return next.length === 0 ? ['ALL'] : next;
      } else {
        return [...withoutAll, val];
      }
    });
  };

  const toggleSourceFilter = (val: string) => {
    if (val === 'ALL') {
      setSelectedSources(['ALL']);
      return;
    }
    setSelectedSources((prev) => {
      const withoutAll = prev.filter((x) => x !== 'ALL');
      if (withoutAll.includes(val)) {
        const next = withoutAll.filter((x) => x !== val);
        return next.length === 0 ? ['ALL'] : next;
      } else {
        return [...withoutAll, val];
      }
    });
  };

  const navigateToReportDetailWithTheme = (
    reportId: string,
    themeTitle?: string,
  ) => {
    openReport(reportId);
    if (themeTitle) setHighlightThemeTitle(themeTitle);
    setTierFilter('ALL');
    setReportDetailTab('themes');
    setActiveSubTab('database');
  };
  const [syncingBrokers, setSyncingBrokers] = useState(false);
  const [dailyCrawlerNotice, setDailyCrawlerNotice] = useState<string | null>(
    null,
  );
  const [crawlerStatusRevision, setCrawlerStatusRevision] = useState(0);
  const [dailyCrawlerRunning, setDailyCrawlerRunning] = useState(false);
  const [crawlerOutcome, setCrawlerOutcome] = useState<CrawlerResult | null>(
    null,
  );
  useEffect(() => {
    let cancelled = false;
    const controller = new AbortController();
    void fetchWithTimeout(`${API}/crawler/status`, {
      signal: controller.signal,
    })
      .then(async (response) => {
        const status = await readJson<CrawlerStatus>(response);
        if (!status.last_job || cancelled) return;
        setCrawlerOutcome(status.last_job);
        if (status.last_job.state === 'running') {
          setDailyCrawlerRunning(true);
          await pollCrawlerJob(
            status.last_job,
            (progress) => {
              if (!cancelled) setCrawlerOutcome(progress);
            },
            { signal: controller.signal },
          );
        }
      })
      .catch((error) => {
        if (!cancelled) setDailyCrawlerNotice(errorMessage(error));
      })
      .finally(() => {
        if (!cancelled) setDailyCrawlerRunning(false);
      });
    return () => {
      cancelled = true;
      controller.abort();
    };
  }, [crawlerStatusRevision]);
  const [downloadingPdfId, setDownloadingPdfId] = useState<string | null>(null);
  const [themesError, setThemesError] = useState('');
  const [allThemes, setAllThemes] = useState<SovereignTradingTheme[]>([]);
  const [themesCountryFilter, setThemesCountryFilter] = useState<string>('ALL');
  const [selectedThemeMap, setSelectedThemeMap] = useState<
    Record<string, SovereignTradingTheme>
  >({});
  const [heatmapData, setHeatmapData] = useState<ReportHeatmapData | null>(
    null,
  );
  const [loadingHeatmap, setLoadingHeatmap] = useState(false);
  const [heatmapError, setHeatmapError] = useState<string | null>(null);
  const heatmapRequest = useRef<AbortController | null>(null);
  const [heatmapFilter, setHeatmapFilter] = useState<{
    type: 'macro' | 'strategy' | 'broker';
    id: string;
    label: string;
    themeIds: string[];
  } | null>(null);

  const themeKey = (theme: SovereignTradingTheme, fallback: string) =>
    String(
      theme.id ||
        `${theme.report_id || 'report'}-${theme.country || 'US'}-${fallback}`,
    );
  const toggleTheme = (
    key: string,
    theme: SovereignTradingTheme,
    checked: boolean,
  ) => {
    setSelectedThemeMap((current) => {
      const next = { ...current };
      if (checked) next[key] = theme;
      else delete next[key];
      return next;
    });
  };
  const selectedThemes = Object.values(selectedThemeMap);
  const sendSelectedThemes = () => {
    if (!selectedThemes.length) return;
    onImportThemes(selectedThemes);
    setSelectedThemeMap({});
  };

  const loadThemes = async () => {
    try {
      const res = await fetchWithTimeout(`${API}/trading-themes`);
      {
        const data = await readJson<{ items?: SovereignTradingTheme[] }>(res);
        setThemesError('');
        if (Array.isArray(data.items)) {
          setAllThemes(data.items);
        }
      }
    } catch (error) {
      setThemesError(errorMessage(error));
    }
  };

  const loadHeatmap = useCallback(
    async (tf?: '1w' | 'all') => {
      const targetTf = tf || heatmapTimeframe;
      heatmapRequest.current?.abort();
      const controller = new AbortController();
      heatmapRequest.current = controller;
      setLoadingHeatmap(true);
      setHeatmapError(null);
      try {
        const res = await fetchWithTimeout(
          `${API}/reports/heatmap?timeframe=${targetTf}`,
          {
            signal: AbortSignal.any([
              controller.signal,
              AbortSignal.timeout(15000),
            ]),
          },
        );
        const data = await readJson<ReportHeatmapData & { error?: string }>(
          res,
        );
        if (!res.ok)
          throw new Error(
            data.error || `HeatMap 請求失敗（HTTP ${res.status}）`,
          );
        if (!controller.signal.aborted) setHeatmapData(data);
      } catch (error) {
        if (controller.signal.aborted) return;
        setHeatmapData(null);
        setHeatmapError(
          error instanceof DOMException && error.name === 'TimeoutError'
            ? 'HeatMap 載入超過 15 秒，請確認本機 API 後再重試。'
            : error instanceof Error
              ? error.message
              : 'HeatMap 載入失敗。',
        );
      } finally {
        if (!controller.signal.aborted) setLoadingHeatmap(false);
      }
    },
    [heatmapTimeframe],
  );

  const handleTimeframeChange = (tf: '1w' | 'all') => {
    setHeatmapTimeframe(tf);
  };

  useEffect(() => {
    if (activeSubTab !== 'themes') return;
    queueMicrotask(() => void loadHeatmap());
    return () => heatmapRequest.current?.abort();
  }, [loadHeatmap, reports, activeSubTab]);

  useEffect(() => {
    const controller = new AbortController();
    void fetchWithTimeout(`${API}/trading-themes`, {
      signal: controller.signal,
    })
      .then((res) => readJson<{ items?: SovereignTradingTheme[] }>(res))
      .then((data) => {
        if (Array.isArray(data?.items)) {
          setAllThemes(data.items);
          setThemesError('');
        }
      })
      .catch((error) => {
        if (!controller.signal.aborted) {
          setAllThemes([]);
          setThemesError(errorMessage(error));
        }
      });
    return () => controller.abort();
  }, [reports]);

  const [clearingReports, setClearingReports] = useState(false);
  const [selectedReportIds, setSelectedReportIds] = useState<Set<string>>(
    new Set(),
  );
  const [deletingBatch, setDeletingBatch] = useState(false);

  const toggleSelectReport = (id: string) => {
    setSelectedReportIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const handleClearSelectedReports = async () => {
    if (selectedReportIds.size === 0) return;
    const count = selectedReportIds.size;
    if (
      !window.confirm(
        `確定要清除已勾選的 ${count} 篇研報及其對應之交易主題嗎？\n\n此操作將自資料庫中移除所選研報。`,
      )
    ) {
      return;
    }
    setDeletingBatch(true);
    setUploadError(null);
    try {
      const res = await fetchWithTimeout(`${API}/reports/clear`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ report_ids: Array.from(selectedReportIds) }),
      });
      await readJson(res);
      if (selectedReportId && selectedReportIds.has(selectedReportId)) {
        setSelectedReportId(null);
      }
      setSelectedReportIds(new Set());
      await reloadAfter(`已成功清除選取的 ${count} 篇研報與各國交易主題`);
      await Promise.all([loadThemes(), loadHeatmap()]);
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : '批次清除研報失敗');
    } finally {
      setDeletingBatch(false);
    }
  };

  const handleClearAllReports = async () => {
    if (
      !window.confirm(
        `確定要清除資料庫中所有研報（共 ${reports.length} 篇）及對應之交易主題嗎？\n\n此操作將清空研報清單與提煉的各國交易主題。`,
      )
    ) {
      return;
    }
    setClearingReports(true);
    setUploadError(null);
    try {
      const res = await fetchWithTimeout(`${API}/reports/clear`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
      });
      await readJson(res);
      setSelectedReportId(null);
      await reloadAfter('已成功清除所有研報與各國交易主題');
      await Promise.all([loadThemes(), loadHeatmap()]);
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : '清除研報失敗');
    } finally {
      setClearingReports(false);
    }
  };

  const handleDeleteSingleReport = async (id: string, title?: string) => {
    if (
      !window.confirm(
        `確定要刪除研報「${title || id}」嗎？\n\n該篇研報提煉之交易主題也將一併移除。`,
      )
    ) {
      return;
    }
    setUploadError(null);
    try {
      const res = await fetchWithTimeout(`${API}/reports/${id}`, {
        method: 'DELETE',
      });
      await readJson(res);
      if (selectedReportId === id) setSelectedReportId(null);
      await reloadAfter('已成功刪除研報');
      await Promise.all([loadThemes(), loadHeatmap()]);
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : '刪除研報失敗');
    }
  };

  const handleDownloadSingleBarclaysPdfToLocal = async (
    id: string,
    title?: string,
  ) => {
    setDownloadingPdfId(id);
    setUploadError(null);
    try {
      const res = await fetchWithTimeout(
        `${API}/reports/download-barclays-pdf`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ report_id: id }),
        },
      );
      const data = await readJson<{
        status?: string;
        message?: string;
        path?: string;
      }>(res);
      if (!res.ok || data.status === 'error') {
        throw new Error(data.message || '下載/同步 PDF 失敗');
      }
      await reloadAfter(
        data.message || `已成功將「${title || id}」之原版 PDF 存入本機 Local！`,
      );
      if (data.path) {
        window.open(`${API}/reports/${id}/pdf?download=1`, '_blank');
      }
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : '下載/同步 PDF 失敗');
    } finally {
      setDownloadingPdfId(null);
    }
  };

  const handleSyncSingleBroker = async (brokerKey: string) => {
    setSyncingBrokers(true);
    setUploadError(null);
    try {
      const targetId = brokerKey.toLowerCase();
      const res = await fetchWithTimeout(`${API}/brokers/sync`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ broker_id: targetId, force: true }),
      });
      if (!res.ok) {
        const data = (await res.json().catch(() => ({}))) as { error?: string };
        throw new Error(data.error || `${brokerKey} 研報同步失敗`);
      }
      const data = await awaitCrawlerResult(res, setCrawlerOutcome);
      setCrawlerOutcome(data);
      await reloadAfter(crawlerMessage(data));
      await Promise.all([loadThemes(), loadHeatmap()]);
      if (data.latest_report_id) {
        openReport(String(data.latest_report_id));
      }
    } catch (err) {
      setUploadError(
        err instanceof Error ? err.message : `${brokerKey} 研報同步失敗`,
      );
    } finally {
      setSyncingBrokers(false);
    }
  };

  const handleDailyCrawlerUpdate = async () => {
    setDailyCrawlerRunning(true);
    setDailyCrawlerNotice(null);
    setUploadError(null);
    try {
      const res = await fetchWithTimeout(`${API}/crawler/run`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          broker_id: 'all',
          mode: 'live',
          keyword: '',
          target_date: '',
        }),
      });
      if (!res.ok) {
        const body = (await res.json().catch(() => ({}))) as {
          error?: string;
          message?: string;
        };
        throw new Error(
          body.error || body.message || `每日更新失敗（HTTP ${res.status}）`,
        );
      }
      const result = await awaitCrawlerResult(res, setCrawlerOutcome);
      setCrawlerOutcome(result);
      const message = crawlerMessage(result);
      setDailyCrawlerNotice(message);
      await reloadAfter(message);
      await Promise.all([loadThemes(), loadHeatmap(heatmapTimeframe)]);
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : '每日更新研報失敗');
    } finally {
      setDailyCrawlerRunning(false);
    }
  };

  const handleCrawlerAction = async (
    broker: string,
    mode: 'live' | 'login',
  ) => {
    setDailyCrawlerRunning(true);
    setUploadError(null);
    try {
      const response = await fetchWithTimeout(`${API}/crawler/run`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ broker_id: broker, mode }),
      });
      const result = await awaitCrawlerResult(response, setCrawlerOutcome);
      setCrawlerOutcome(result);
      if (mode === 'live') await reloadAfter(crawlerMessage(result));
    } catch (error) {
      setUploadError(error instanceof Error ? error.message : '券商更新失敗');
    } finally {
      setDailyCrawlerRunning(false);
    }
  };

  const filteredReports = useMemo(() => {
    return reports.filter((r) => {
      const tier = textValue(r.report_tier || 'weekly').toLowerCase();
      if (tierFilter === 'DAILY' && reportFrequency(r) !== '日報') return false;
      if (tierFilter === 'WEEKLY' && reportFrequency(r) !== '週報')
        return false;
      if (tierFilter === 'DEEP_DIVE' && tier !== 'deep_dive') return false;

      // 資產類別複選
      if (!selectedAssets.includes('ALL')) {
        const matchesAsset = selectedAssets.some((asset) =>
          matchesReportAsset(asset, r.asset_class, r),
        );
        if (!matchesAsset) return false;
      }

      if (
        !matchesOfficial(r, 'source_asset_classes', officialAssets) ||
        !matchesOfficial(r, 'source_publication_types', officialTypes)
      )
        return false;
      // 券商來源複選
      const text =
        `${textValue(r.title)} ${textValue(r.tags)} ${textValue(r.source_name)} ${textValue(r.body)} ${officialLabels(r, 'source_asset_classes').join(' ')} ${officialLabels(r, 'source_publication_types').join(' ')}`.toLowerCase();
      const sourceText =
        `${textValue(r.source_name)} ${textValue(r.source_url)} ${textValue(r.id)}`.toLowerCase();
      if (!selectedSources.includes('ALL')) {
        const matchesSource = selectedSources.some((src) => {
          if (
            src === 'BARCLAYS' &&
            (sourceText.includes('barclays') || sourceText.includes('barcap'))
          )
            return true;
          if (src === 'HSBC' && sourceText.includes('hsbc')) return true;
          if (
            src === 'JPM' &&
            (sourceText.includes('j.p. morgan') || sourceText.includes('jpm'))
          )
            return true;
          if (
            src === 'MS' &&
            (sourceText.includes('morgan stanley') ||
              sourceText.includes('ms-') ||
              sourceText.includes('matrix.ms'))
          )
            return true;
          if (src === 'NOMURA' && sourceText.includes('nomura')) return true;
          if (src === 'ANZ' && sourceText.includes('anz')) return true;
          if (src === 'BOFA' && isBofaReport(r)) return true;
          if (src === 'CITI' && isCitiReport(r)) return true;
          if (src === 'BNP' && isBnpReport(r)) return true;
          if (src === 'SC' && isScReport(r)) return true;
          if (
            src === 'COMMENTARY' &&
            (textValue(r.report_type).toLowerCase().includes('commentary') ||
              text.includes('follow-market'))
          )
            return true;
          return false;
        });
        if (!matchesSource) return false;
      }

      if (
        reportSearchQuery.trim() &&
        !text.includes(reportSearchQuery.trim().toLowerCase())
      )
        return false;
      return true;
    });
  }, [
    reports,
    tierFilter,
    selectedAssets,
    selectedSources,
    officialAssets,
    officialTypes,
    reportSearchQuery,
  ]);

  const allFilteredSelected =
    filteredReports.length > 0 &&
    filteredReports.every((r) => selectedReportIds.has(String(r.id)));

  const toggleSelectAllFiltered = () => {
    if (allFilteredSelected) {
      setSelectedReportIds(new Set());
    } else {
      setSelectedReportIds(new Set(filteredReports.map((r) => String(r.id))));
    }
  };

  const selectedReport = useMemo(() => {
    if (selectedReportId) {
      const foundInFiltered = filteredReports.find(
        (r) => String(r.id) === String(selectedReportId),
      );
      if (foundInFiltered) return foundInFiltered;
      const foundInAll = reports.find(
        (r) => String(r.id) === String(selectedReportId),
      );
      if (foundInAll) return foundInAll;
    }
    return filteredReports[0] || null;
  }, [filteredReports, reports, selectedReportId]);

  const readerFocused =
    focusedReportId === textValue(selectedReport?.id, '') &&
    (reportDetailTab === 'full_text' || reportDetailTab === 'all');
  useEffect(() => {
    if (
      focusedReportId &&
      focusedReportId !== textValue(selectedReport?.id, '')
    ) {
      queueMicrotask(() => setFocusedReportId(null));
    }
  }, [selectedReport?.id, focusedReportId]);

  const childReports = useMemo(() => {
    if (!selectedReport) return [];
    try {
      if (selectedReport.child_reports_json) {
        const parsed =
          typeof selectedReport.child_reports_json === 'string'
            ? JSON.parse(selectedReport.child_reports_json)
            : selectedReport.child_reports_json;
        if (Array.isArray(parsed) && parsed.length > 0) return parsed;
      }
    } catch {}
    return reports
      .filter(
        (item) => String(item.parent_report_id) === String(selectedReport.id),
      )
      .map((item) => ({
        id: item.id,
        title: item.title,
        asset_class: item.asset_class,
        focus: item.key_points || item.body,
        source_url: item.source_url,
        pdf_filename: item.pdf_filename,
      }));
  }, [selectedReport, reports]);

  useEffect(() => {
    if (reportDetailTab === 'child_reports' && childReports.length === 0) {
      queueMicrotask(() => setReportDetailTab('zero_inference'));
    }
  }, [reportDetailTab, childReports.length]);

  const parentReport = useMemo(() => {
    if (!selectedReport || !selectedReport.parent_report_id) return null;
    return (
      reports.find(
        (item) => String(item.id) === String(selectedReport.parent_report_id),
      ) || null
    );
  }, [selectedReport, reports]);

  const readPdf = async (pdf: File) => {
    if (
      !pdf.name.toLowerCase().endsWith('.pdf') ||
      (pdf.type && pdf.type !== 'application/pdf')
    ) {
      throw new Error('附件必須是 PDF 格式');
    }
    if (pdf.size > 20 * 1024 * 1024) throw new Error('PDF 不可超過 20 MB');
    const base64 = await new Promise<string>((resolve, reject) => {
      const reader = new FileReader();
      reader.onerror = () => reject(new Error('無法讀取 PDF'));
      reader.onload = () => {
        if (typeof reader.result !== 'string') {
          reject(new Error('PDF 讀取格式錯誤'));
          return;
        }
        resolve(reader.result.split(',', 2)[1] ?? '');
      };
      reader.readAsDataURL(pdf);
    });
    return { name: pdf.name, base64 };
  };

  const extractPdf = async (event: SyntheticEvent<HTMLInputElement>) => {
    const pdf = event.currentTarget.files?.[0];
    const form = event.currentTarget.form;
    setUploadError(null);
    setExtractionInfo(null);
    if (!pdf) {
      setPdfPayload(null);
      return;
    }
    setExtracting(true);
    try {
      const encoded = await readPdf(pdf);
      setPdfPayload(encoded);
      const result = await request<{
        page_count: number;
        character_count: number;
        key_points: string;
        inference: string;
        outcome: string;
        zh_key_points: string;
        zh_inference: string;
        zh_outcome: string;
        method: string;
        body: string;
      }>('/reports/extract', {
        method: 'POST',
        body: JSON.stringify({
          pdf_filename: encoded.name,
          pdf_base64: encoded.base64,
        }),
      });
      setKeyPoints(result.key_points);
      const bodyInput = form?.elements.namedItem(
        'body',
      ) as HTMLTextAreaElement | null;
      if (bodyInput && !bodyInput.value.trim()) bodyInput.value = result.body;
      setExtractionInfo(
        `已擷取 ${result.page_count} 頁、${result.character_count.toLocaleString('en-US')} 字元；請確認後再保存。`,
      );
    } catch (error) {
      setPdfPayload(null);
      setUploadError(error instanceof Error ? error.message : 'PDF 分析失敗');
    } finally {
      setExtracting(false);
    }
  };

  const save = async (e: SyntheticEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = e.currentTarget;
    const formData = new FormData(form);
    const pdf = formData.get('pdf_file');
    formData.delete('pdf_file');
    setUploadError(null);
    setSaving(true);
    try {
      const body: Record<string, unknown> = Object.fromEntries(
        formData.entries(),
      );
      if (pdf instanceof File && pdf.size) {
        const encoded =
          pdfPayload?.name === pdf.name ? pdfPayload : await readPdf(pdf);
        body.pdf_filename = encoded.name;
        body.pdf_base64 = encoded.base64;
      }
      await mutate('/reports', body);
      await reloadAfter('報告與 PDF 已保存');
      form.reset();
      setPdfPayload(null);
      setKeyPoints('');
      setInference('');
      setOutcome('');
      setZhKeyPoints('');
      setZhInference('');
      setZhOutcome('');
      setExtractionInfo(null);
      setActiveSubTab('database');
    } catch (error) {
      setUploadError(error instanceof Error ? error.message : '報告保存失敗');
    } finally {
      setSaving(false);
    }
  };
  return (
    <div className="space-y-4">
      {themesError && (
        <div role="alert" className="text-sm text-red-700">
          報告交易主題：{themesError}
          <Button variant="outline" onClick={() => void loadThemes()}>
            重新讀取主題
          </Button>
        </div>
      )}
      <Button
        variant="outline"
        disabled={dailyCrawlerRunning}
        onClick={() => setCrawlerStatusRevision((value) => value + 1)}
      >
        重新讀取爬蟲狀態
      </Button>
      {crawlerOutcome?.state === 'running' && !dailyCrawlerRunning && (
        <Button
          onClick={() => {
            setDailyCrawlerRunning(true);
            void pollCrawlerJob(crawlerOutcome, setCrawlerOutcome)
              .then(async (result) => {
                const message = crawlerMessage(result);
                setDailyCrawlerNotice(message);
                setUploadError(null);
                await reloadAfter(message);
                await Promise.all([
                  loadThemes(),
                  loadHeatmap(heatmapTimeframe),
                ]);
              })
              .catch((error) => setDailyCrawlerNotice(errorMessage(error)))
              .finally(() => setDailyCrawlerRunning(false));
          }}
        >
          重新取得爬蟲進度
        </Button>
      )}
      {/* 頂部子分頁導覽列 (Sub-navigation tabs) */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200/90 bg-white p-3 shadow-xs">
        <div className="flex flex-wrap items-center gap-2">
          <Button
            size="sm"
            variant={activeSubTab === 'consensus' ? 'default' : 'ghost'}
            className="h-10 gap-2 rounded-lg px-4 text-sm font-bold"
            onClick={() => setActiveSubTab('consensus')}
          >
            <Compass className="size-4" aria-hidden="true" />
            市場共識與策略
          </Button>
          <Button
            size="sm"
            variant={activeSubTab === 'themes' ? 'default' : 'ghost'}
            className={`h-10 px-4 text-sm font-bold gap-2 rounded-lg transition-all ${
              activeSubTab === 'themes'
                ? 'bg-slate-900 text-white shadow-xs'
                : 'text-slate-600 hover:text-slate-900 hover:bg-slate-100'
            }`}
            onClick={() => setActiveSubTab('themes')}
          >
            <Flame className="size-4 text-amber-500 fill-amber-500" />
            <span>報告交易主題</span>
            <Badge
              variant="secondary"
              className="ml-1 text-[10px] px-1.5 py-0 bg-slate-100 text-slate-700"
            >
              {allThemes.length}
            </Badge>
          </Button>

          <Button
            size="sm"
            variant={activeSubTab === 'database' ? 'default' : 'ghost'}
            className={`h-10 px-4 text-sm font-bold gap-2 rounded-lg transition-all ${
              activeSubTab === 'database'
                ? 'bg-slate-900 text-white shadow-xs'
                : 'text-slate-600 hover:text-slate-900 hover:bg-slate-100'
            }`}
            onClick={() => setActiveSubTab('database')}
          >
            <BookOpenText className="size-4 text-sky-600" />
            <span>研報資料庫</span>
            <Badge
              variant="secondary"
              className="ml-1 text-[10px] px-1.5 py-0 bg-slate-100 text-slate-700"
            >
              {reports.length}
            </Badge>
          </Button>

          <Button
            size="sm"
            variant={activeSubTab === 'create' ? 'default' : 'ghost'}
            className={`h-10 px-4 text-sm font-bold gap-2 rounded-lg transition-all ${
              activeSubTab === 'create'
                ? 'bg-slate-900 text-white shadow-xs'
                : 'text-slate-600 hover:text-slate-900 hover:bg-slate-100'
            }`}
            onClick={() => setActiveSubTab('create')}
          >
            <Plus className="size-4 text-cyan-600" />
            <span>新增研報</span>
          </Button>
        </div>

        {/* 右側快捷動作區 */}
        <div className="flex flex-wrap items-center gap-2">
          <Button
            size="sm"
            className="h-10 gap-2 bg-indigo-700 px-4 text-sm font-bold text-white shadow-xs hover:bg-indigo-800"
            disabled={dailyCrawlerRunning}
            onClick={handleDailyCrawlerUpdate}
            title="執行全部券商的每日研報更新並重新整理交易主題"
          >
            {dailyCrawlerRunning ? (
              <LoaderCircle className="size-4 animate-spin" />
            ) : (
              <RefreshCw className="size-4" />
            )}
            {dailyCrawlerRunning ? '每日更新執行中…' : '每日更新研報'}
          </Button>
          <Button
            size="sm"
            variant="ghost"
            className={`h-10 gap-2 rounded-lg px-4 text-sm font-bold ${
              activeSubTab === 'crawler'
                ? 'bg-slate-900 text-white shadow-xs hover:bg-slate-900 hover:text-white'
                : 'border border-slate-200 text-slate-700 hover:bg-slate-100'
            }`}
            onClick={() => setActiveSubTab('crawler')}
            title="查看各券商最近一次更新的涵蓋與錯誤明細"
          >
            {dailyCrawlerRunning || syncingBrokers ? (
              <LoaderCircle className="size-4 animate-spin" />
            ) : (
              <Activity className="size-4" />
            )}
            爬蟲狀態
            {crawlerOutcome &&
              crawlerOutcome.state !== 'running' &&
              !['success', 'no_results'].includes(crawlerOutcome.status) && (
                <span
                  className="size-2 rounded-full bg-amber-500"
                  aria-hidden="true"
                />
              )}
          </Button>
          {selectedThemes.length > 0 && (
            <Button
              size="sm"
              className="h-8 gap-1.5 bg-cyan-700 hover:bg-cyan-800 text-white text-xs font-semibold shadow-xs"
              onClick={sendSelectedThemes}
            >
              <FileText className="size-3.5" />
              送出 {selectedThemes.length} 個主題至 Trade Sheet
            </Button>
          )}
        </div>
      </div>

      {uploadError && activeSubTab !== 'database' && (
        <Alert variant="destructive">
          <AlertCircle className="size-4" />
          <AlertDescription>{uploadError}</AlertDescription>
        </Alert>
      )}

      {activeSubTab === 'crawler' && (
        <div className="space-y-3">
          <CrawlerResults
            result={crawlerOutcome}
            busy={dailyCrawlerRunning || syncingBrokers}
            onAction={(broker, mode) => {
              void handleCrawlerAction(broker, mode);
            }}
          />
          {dailyCrawlerNotice && !crawlerOutcome && (
            <output className="block flex items-start justify-between gap-3 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-950">
              <span className="flex items-start gap-2">
                <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-emerald-700" />
                <span>
                  <strong>研報更新結果：</strong>
                  {dailyCrawlerNotice}
                </span>
              </span>
              <button
                type="button"
                className="font-bold text-emerald-800"
                onClick={() => setDailyCrawlerNotice(null)}
                aria-label="關閉更新訊息"
              >
                ×
              </button>
            </output>
          )}
          {!crawlerOutcome && !dailyCrawlerNotice && (
            <p className="rounded-xl border border-slate-200 bg-white p-4 text-sm text-slate-600">
              尚無爬蟲更新紀錄。點選「每日更新研報」開始更新。
            </p>
          )}
        </div>
      )}

      {activeSubTab === 'consensus' && (
        <ResearchConsensus
          api={API}
          onOpenReport={(id) => {
            openReport(id);
            setTierFilter('ALL');
            setSelectedSources(['ALL']);
            setSelectedAssets(['ALL']);
            setReportSearchQuery('');
            setReportDetailTab('full_text');
            setActiveSubTab('database');
          }}
        />
      )}

      {/* ────────────────────────────────────────────────────────── */}
      {/* 分頁 1: 市場焦點與交易主題 (HeatMap + Themes) */}
      {/* ────────────────────────────────────────────────────────── */}
      {activeSubTab === 'themes' && (
        <div className="space-y-5">
          {/* 頂部視角快速切換：熱力圖 vs 各國交易主題 vs 全景 (免一直往下拉) */}

          {
            <ReportThemesHeatmapCard
              data={heatmapData}
              loading={loadingHeatmap}
              error={heatmapError}
              onRefresh={() => loadHeatmap(heatmapTimeframe)}
              timeframe={heatmapTimeframe}
              onChangeTimeframe={handleTimeframeChange}
              activeFilter={heatmapFilter}
              onSelectFilter={setHeatmapFilter}
              onClearFilter={() => setHeatmapFilter(null)}
              onImportThemes={onImportThemes}
              allThemes={allThemes}
              onSelectCountry={(c) => setThemesCountryFilter(c)}
              selectedCountry={themesCountryFilter}
              onNavigateToBroker={(broker) => {
                setActiveSubTab('database');
                setSelectedSources(broker === 'ALL' ? ['ALL'] : [broker]);
              }}
              onNavigateToReport={navigateToReportDetailWithTheme}
            />
          }
        </div>
      )}

      {/* ────────────────────────────────────────────────────────── */}
      {/* 分頁 2: 研報與短評資料庫 (Master-Detail 雙欄閱讀器) */}
      {/* ────────────────────────────────────────────────────────── */}
      {activeSubTab === 'database' && (
        <ReportReader
          focused={readerFocused}
          onExitFocus={() => setFocusedReportId(null)}
          error={uploadError}
          reportId={textValue(selectedReport?.id, '')}
          showDetail={showReportDetail}
          onBack={() => {
            setFocusedReportId(null);
            setShowReportDetail(false);
          }}
          highlight={
            reportDetailTab === 'themes' || reportDetailTab === 'all'
              ? highlightThemeTitle
              : null
          }
          list={
            <ReportList
              reports={filteredReports}
              total={reports.length}
              onClearAll={() => void handleClearAllReports()}
              clearing={clearingReports}
              selectedId={textValue(selectedReport?.id, '')}
              onOpen={openReport}
              filters={{
                query: reportSearchQuery,
                onQuery: setReportSearchQuery,
                tier: tierFilter,
                onTier: setTierFilter,
                assets: selectedAssets,
                sources: selectedSources,
                onAsset: toggleAssetFilter,
                onSource: toggleSourceFilter,
                officialAssets,
                officialTypes,
                officialAssetOptions,
                officialTypeOptions,
                onOfficialAsset: (value) =>
                  setOfficialAssets((previous) =>
                    toggleOfficial(previous, value),
                  ),
                onOfficialType: (value) =>
                  setOfficialTypes((previous) =>
                    toggleOfficial(previous, value),
                  ),
              }}
              selection={{
                ids: selectedReportIds,
                all: allFilteredSelected,
                onToggle: toggleSelectReport,
                onAll: toggleSelectAllFiltered,
                onClear: () => setSelectedReportIds(new Set()),
                onDelete: () => void handleClearSelectedReports(),
                deleting: deletingBatch,
              }}
              onDelete={(report) =>
                void handleDeleteSingleReport(
                  String(report.id),
                  String(report.title),
                )
              }
            />
          }
        >
          {selectedReport ? (
            (() => {
              const r = selectedReport;
              let reportThemes: SovereignTradingTheme[] = [];
              try {
                if (r.trading_themes_json) {
                  reportThemes =
                    typeof r.trading_themes_json === 'string'
                      ? JSON.parse(r.trading_themes_json)
                      : (r.trading_themes_json as SovereignTradingTheme[]);
                }
              } catch {
                reportThemes = [];
              }

              return (
                <div className="space-y-5">
                  {/* 若為深層專題報告，顯示所屬上層週報導航 (Breadcrumb) */}
                  {Boolean(parentReport || r.parent_report_id) && (
                    <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl bg-gradient-to-r from-sky-50 via-indigo-50 to-slate-50 border border-sky-200/90 p-3.5 shadow-2xs">
                      <div className="flex items-center gap-2 text-xs">
                        <span className="font-bold text-sky-900 shrink-0">
                          ⬅️ 所屬上層旗艦週報：
                        </span>
                        <span className="font-bold text-slate-900 line-clamp-1">
                          {parentReport
                            ? cleanReportTitle(parentReport.title)
                            : String(r.parent_report_id)}
                        </span>
                      </div>
                      <Button
                        size="sm"
                        variant="outline"
                        className="h-7 text-xs bg-white text-indigo-900 border-indigo-300 hover:bg-indigo-50 font-bold shrink-0 gap-1 cursor-pointer"
                        onClick={() => {
                          if (parentReport) {
                            openReport(String(parentReport.id));
                            if (tierFilter === 'DEEP_DIVE') {
                              setTierFilter('WEEKLY');
                            }
                          }
                        }}
                      >
                        返回上層週報總覽 ↗
                      </Button>
                    </div>
                  )}

                  <ReportHeading
                    key={String(r.id)}
                    report={r}
                    syncing={syncingBrokers}
                    downloading={downloadingPdfId === String(r.id)}
                    onSync={(broker) => void handleSyncSingleBroker(broker)}
                    onDownloadLocal={() =>
                      void handleDownloadSingleBarclaysPdfToLocal(
                        String(r.id),
                        String(r.title),
                      )
                    }
                    onDelete={() =>
                      void handleDeleteSingleReport(
                        String(r.id),
                        String(r.title),
                      )
                    }
                    onShowAll={() => setReportDetailTab('all')}
                  />
                  <ReportTabs
                    active={reportDetailTab}
                    onChange={(tab) => {
                      setShowReportDetail(true);
                      setReportDetailTab(tab);
                      if (tab !== 'full_text' && tab !== 'all')
                        setFocusedReportId(null);
                    }}
                    themeCount={reportThemes.length}
                    childCount={childReports.length}
                  />

                  {/* 1. 零推論原則 (Zero Inference) 純文字結論與摘要擷取 */}
                  {(reportDetailTab === 'zero_inference' ||
                    reportDetailTab === 'all') &&
                    (() => {
                      let zeroInf: {
                        core_conclusion?: string;
                        key_arguments_and_data?: string[];
                        strategy_recommendations?: string;
                        quote_evidence?: string;
                        tables?: RatesTableData[];
                      } | null = null;
                      try {
                        if (
                          typeof r.zero_inference_json === 'string' &&
                          r.zero_inference_json &&
                          r.zero_inference_json !== '{}'
                        ) {
                          zeroInf = JSON.parse(r.zero_inference_json);
                        }
                      } catch {}

                      const coreConc =
                        zeroInf?.core_conclusion ||
                        (typeof r.zh_key_points === 'string' && r.zh_key_points
                          ? r.zh_key_points.replace(/^【研報核心結論】\s*/, '')
                          : null);
                      const keyArgs =
                        zeroInf?.key_arguments_and_data ||
                        (typeof r.zh_inference === 'string' && r.zh_inference
                          ? r.zh_inference
                              .replace(/^【關鍵論據與數值摘要】\s*/, '')
                              .split('\n')
                              .filter(Boolean)
                              .map((s) => s.replace(/^[•*-]\s*/, ''))
                          : null);
                      const stratRec =
                        zeroInf?.strategy_recommendations ||
                        (typeof r.zh_outcome === 'string' && r.zh_outcome
                          ? r.zh_outcome
                              .split('【原文關鍵依據】')[0]
                              .replace(/^【交易或策略建議】\s*/, '')
                              .trim()
                          : null);
                      const quoteEvid =
                        zeroInf?.quote_evidence ||
                        (typeof r.zh_outcome === 'string' &&
                        r.zh_outcome.includes('【原文關鍵依據】')
                          ? r.zh_outcome.split('【原文關鍵依據】')[1].trim()
                          : null);

                      return (
                        <ReportSummary
                          conclusion={coreConc}
                          arguments={keyArgs}
                          strategy={stratRec}
                          evidence={quoteEvid}
                          tables={
                            zeroInf?.tables?.length ? (
                              <RatesStatisticsTableWidget
                                tables={zeroInf.tables}
                              />
                            ) : null
                          }
                        />
                      );
                    })()}

                  {/* 2. 該研報提煉之交易主題 (Trading Themes) */}
                  {(reportDetailTab === 'themes' ||
                    reportDetailTab === 'all') &&
                    (reportThemes.length > 0 ? (
                      <div className="reader-theme-content rounded-xl border border-amber-200/80 bg-gradient-to-br from-amber-50/40 to-orange-50/20 p-4">
                        <div className="flex items-center justify-between mb-3">
                          <div className="flex items-center gap-2">
                            <Sparkles className="size-4 text-amber-600" />
                            <span className="text-xs font-bold text-amber-950">
                              交易主題
                            </span>
                            <Badge
                              variant="outline"
                              className="text-[10px] bg-white text-amber-800 border-amber-300"
                            >
                              {reportThemes.length} 個主題
                            </Badge>
                          </div>
                          {selectedThemes.length > 0 && (
                            <Button
                              size="sm"
                              className="h-7 text-xs bg-cyan-700 hover:bg-cyan-800 text-white"
                              onClick={sendSelectedThemes}
                            >
                              送至 Trade Sheet ({selectedThemes.length})
                            </Button>
                          )}
                        </div>
                        <div className="grid gap-2.5 md:grid-cols-2">
                          {reportThemes.map((t, idx) => {
                            const country = (t.country || 'US').toUpperCase();
                            const enrichedTheme: SovereignTradingTheme = {
                              ...t,
                              id:
                                t.id ||
                                `${textValue(r.id, 'report')}-${country}-${idx}`,
                              report_id: textValue(r.id),
                              source: textValue(r.source_name, t.source || ''),
                              source_name: textValue(
                                r.source_name,
                                t.source_name || t.source || '',
                              ),
                              source_url: textValue(
                                r.source_url,
                                t.source_url || '',
                              ),
                              published_date: textValue(
                                r.published_date,
                                textValue(r.report_date),
                              ),
                            };
                            const key = themeKey(
                              enrichedTheme,
                              `${textValue(r.id, 'report')}-${idx}`,
                            );
                            const selected = Boolean(selectedThemeMap[key]);
                            const isHighlighted =
                              highlightThemeTitle === t.title;
                            const countryBadge =
                              country === 'US'
                                ? '🇺🇸 US'
                                : country === 'UK'
                                  ? '🇬🇧 UK'
                                  : country === 'EA'
                                    ? '🇪🇺 EA'
                                    : country === 'FR'
                                      ? '🇫🇷 FR'
                                      : country === 'DE'
                                        ? '🇩🇪 DE'
                                        : country === 'IT'
                                          ? '🇮🇹 IT'
                                          : country;
                            return (
                              <div
                                key={idx}
                                data-highlighted-theme={isHighlighted}
                                className={`flex flex-col justify-between rounded-lg border bg-white p-3.5 shadow-2xs transition-all ${
                                  isHighlighted
                                    ? 'border-amber-500 ring-4 ring-amber-300/80 bg-amber-50/30 shadow-md'
                                    : selected
                                      ? 'border-cyan-400 ring-2 ring-cyan-100'
                                      : 'border-amber-200/70'
                                }`}
                              >
                                <div className="space-y-2">
                                  <div className="flex items-center justify-between gap-1 flex-wrap">
                                    <div className="flex items-center gap-2">
                                      <Checkbox
                                        checked={selected}
                                        onCheckedChange={(checked) =>
                                          toggleTheme(
                                            key,
                                            enrichedTheme,
                                            checked,
                                          )
                                        }
                                        aria-label={`選取交易主題 ${t.title || ''}`}
                                      />
                                      <span className="inline-flex items-center rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] font-bold text-slate-800">
                                        {countryBadge}
                                      </span>
                                      {isHighlighted && (
                                        <span className="inline-flex items-center rounded bg-amber-500 text-white px-1.5 py-0.5 text-[9.5px] font-bold animate-pulse shadow-xs">
                                          📍 當前聚焦主題
                                        </span>
                                      )}
                                    </div>
                                    {t.horizon && (
                                      <Badge
                                        variant="outline"
                                        className="text-[9px] bg-amber-50 text-amber-800 border-amber-200"
                                      >
                                        {t.horizon}
                                      </Badge>
                                    )}
                                  </div>
                                  <h4 className="text-xs font-bold text-slate-900 leading-snug">
                                    {t.title}
                                  </h4>

                                  {/* 核心驅動：中文展示 */}
                                  {(t.driver_zh || t.driver) && (
                                    <p className="text-[11.5px] text-slate-700 leading-relaxed font-medium">
                                      <span className="font-bold text-slate-900">
                                        💡 核心驅動：
                                      </span>
                                      {t.driver_zh || t.driver}
                                    </p>
                                  )}

                                  {/* 核心驅動：英文原文（有中文說明時才另列） */}
                                  {t.driver_zh && t.driver && (
                                    <div className="rounded bg-slate-50 p-2 text-[11px] text-slate-700 border border-slate-200/80">
                                      <span className="font-bold text-slate-800 block mb-0.5">
                                        🌐 核心驅動 (英文原文 Macro Driver)：
                                      </span>
                                      <p className="italic leading-relaxed text-slate-600 font-serif">
                                        {t.driver}
                                      </p>
                                    </div>
                                  )}
                                </div>

                                <div className="mt-2.5 space-y-2 border-t border-slate-100 pt-2.5">
                                  {/* 主要建議：研究報告建議建置部位 */}
                                  <div className="rounded-lg bg-amber-50/90 p-2.5 text-[11px] text-amber-950 border border-amber-300 shadow-2xs">
                                    <div className="flex items-center justify-between gap-1 mb-1">
                                      <span className="font-bold text-amber-900 flex items-center gap-1">
                                        🏛️ 研究報告建議建置部位
                                      </span>
                                      <span className="text-[9px] font-bold px-1.5 py-0.2 rounded bg-amber-200/80 text-amber-950 border border-amber-300">
                                        主要建議 Primary
                                      </span>
                                    </div>
                                    <span className="font-semibold leading-relaxed block text-amber-950">
                                      {t.research_recommendation ||
                                        t.recommended_expression}
                                    </span>
                                  </div>

                                  {/* 原文段落出處 */}
                                  <div className="rounded-lg bg-indigo-50/70 p-2.5 text-[11px] text-indigo-950 border border-indigo-200 space-y-1.5 shadow-2xs">
                                    <div className="flex items-center justify-between gap-1 flex-wrap border-b border-indigo-100 pb-1">
                                      <span className="font-bold text-indigo-950 flex items-center gap-1">
                                        <Quote className="size-3 text-indigo-700" />
                                        <span>研報建議部位原文段落出處：</span>
                                      </span>
                                      <div className="flex items-center gap-1">
                                        {t.original_page && (
                                          <Badge
                                            variant="outline"
                                            className="text-[9.5px] font-bold bg-white text-indigo-800 border-indigo-300"
                                          >
                                            📄 {t.original_page}
                                          </Badge>
                                        )}
                                        {t.original_section && (
                                          <Badge
                                            variant="outline"
                                            className="text-[9.5px] font-medium bg-white text-slate-700 border-slate-300"
                                          >
                                            📑 {t.original_section}
                                          </Badge>
                                        )}
                                      </div>
                                    </div>
                                    <div className="font-mono text-[10.5px] leading-relaxed text-slate-800 bg-white/95 p-2 rounded border border-indigo-200/80 whitespace-pre-wrap">
                                      &quot;
                                      {t.original_paragraph ||
                                        '參見原版研報對應章節'}
                                      &quot;
                                    </div>
                                  </div>

                                  {/* 實務選項：交易台據此建構選項 */}
                                  <div className="rounded bg-cyan-50 p-2 text-[11px] text-cyan-950 border border-cyan-100">
                                    <div className="flex items-center justify-between gap-1 mb-0.5">
                                      <span className="font-semibold text-cyan-900 text-[10px]">
                                        🎯 交易台據此建構選項
                                      </span>
                                      <span className="text-[9px] text-cyan-700">
                                        實務選項
                                      </span>
                                    </div>
                                    <span className="font-mono text-[10.5px] block">
                                      {t.recommended_expression}
                                    </span>
                                  </div>

                                  {t.risk_catalyst && (
                                    <p className="text-[10px] text-slate-500">
                                      <span className="font-semibold text-slate-600">
                                        風險／催化劑：
                                      </span>
                                      {t.risk_catalyst}
                                    </p>
                                  )}
                                </div>
                              </div>
                            );
                          })}
                        </div>
                      </div>
                    ) : (
                      <div className="rounded-xl border border-dashed border-slate-200 bg-slate-50/70 p-6 text-center text-xs text-slate-500 space-y-2">
                        <Sparkles className="size-6 text-slate-400 mx-auto" />
                        <p className="font-bold text-slate-700 text-sm">
                          此篇研報未提煉特定主權債交易主題
                        </p>
                        <p className="text-slate-500 max-w-md mx-auto leading-relaxed">
                          本篇研報多屬宏觀總覽、非利率資產或活動通知；依據零硬寫原則，不強行湊數。請點選「
                          摘要」或「研報原文」查閱完整分析。
                        </p>
                        <Button
                          size="sm"
                          variant="outline"
                          className="h-7 text-xs font-semibold text-indigo-700 hover:bg-indigo-50 mt-1 cursor-pointer"
                          onClick={() => setReportDetailTab('zero_inference')}
                        >
                          查看摘要
                        </Button>
                      </div>
                    ))}

                  {/* 3. 關聯深層細節專題報告 (Deep Dive Sub-Reports) */}
                  {(reportDetailTab === 'child_reports' ||
                    reportDetailTab === 'all') &&
                    childReports.length > 0 && (
                      <div className="reader-child-content rounded-xl border border-indigo-200/90 bg-gradient-to-br from-indigo-50/70 via-sky-50/50 to-slate-50/70 p-4 space-y-3 shadow-2xs">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex items-center gap-2">
                            <div className="p-1.5 rounded-lg bg-indigo-600 text-white shadow-2xs">
                              <Layers className="size-4" />
                            </div>
                            <div>
                              <h3 className="text-xs font-bold text-indigo-950 uppercase tracking-wider flex items-center gap-1.5">
                                📑 關聯深層細節專題報告 (Deep Dive Sub-Reports)
                                <Badge className="bg-indigo-700 text-white text-[10px] px-1.5 py-0 font-semibold">
                                  {childReports.length} 篇專題
                                </Badge>
                              </h3>
                              <p className="text-[11px] text-indigo-900/80">
                                此週報為整體跨資產總覽。各章節涉及的具體股、匯、債深入論點，已拆解為獨立深層專題：
                              </p>
                            </div>
                          </div>
                          <span className="text-[10px] text-slate-500 bg-white/80 border border-slate-200 px-2 py-0.5 rounded font-mono">
                            先總覽 ➔ 點擊下鑽專題
                          </span>
                        </div>

                        <div className="grid gap-3 md:grid-cols-2">
                          {childReports.map(
                            (child: Record<string, unknown>, cIdx: number) => {
                              const childId = textValue(child.id || '');
                              const childTitle = cleanReportTitle(child.title);
                              const childAsset = textValue(
                                child.asset_class || '',
                              ).toLowerCase();
                              const childFocus = textValue(
                                child.focus ||
                                  child.body ||
                                  child.key_points ||
                                  '',
                              );
                              const childUrl = textValue(
                                child.source_url || '',
                              );
                              const childPdf = textValue(
                                child.pdf_filename || '',
                              );
                              const cAssetBadge =
                                childAsset === 'fx_swap' ||
                                childAsset === 'forex'
                                  ? reportAssetLabel(childAsset)
                                  : childAsset === 'bond'
                                    ? '🏛️ 債券利率'
                                    : childAsset === 'fx'
                                      ? '💱 外匯/EM'
                                      : childAsset === 'equity'
                                        ? '📈 股票'
                                        : childAsset === 'macro'
                                          ? '🌐 總經'
                                          : childAsset === 'multi_asset'
                                            ? '📊 跨資產'
                                            : '專題研報';

                              return (
                                <div
                                  key={childId || cIdx}
                                  className="flex flex-col justify-between rounded-xl border border-indigo-200/80 bg-white p-3.5 shadow-2xs hover:border-indigo-400 hover:shadow-xs transition-all space-y-2.5"
                                >
                                  <div className="space-y-1.5">
                                    <div className="flex items-center justify-between gap-2">
                                      <Badge className="bg-indigo-50 text-indigo-800 border border-indigo-200 text-[10px] font-bold">
                                        {cAssetBadge}
                                      </Badge>
                                      <span className="text-[10px] font-mono text-slate-400">
                                        專題 #{cIdx + 1}
                                      </span>
                                    </div>
                                    <h4 className="text-xs font-bold text-slate-900 leading-snug">
                                      {childTitle}
                                    </h4>
                                    {childFocus && (
                                      <p className="text-[11px] text-slate-600 leading-relaxed bg-slate-50 p-2 rounded border border-slate-100">
                                        <span className="font-semibold text-slate-700">
                                          細節核心：
                                        </span>
                                        {childFocus}
                                      </p>
                                    )}
                                  </div>

                                  <div className="pt-2 border-t border-slate-100 flex flex-wrap items-center justify-between gap-2">
                                    <div className="flex items-center gap-1.5 flex-wrap">
                                      {childUrl && (
                                        <a
                                          href={childUrl}
                                          target="_blank"
                                          rel="noreferrer"
                                          className="inline-flex items-center gap-1 text-[11px] font-bold text-sky-700 hover:text-sky-900 hover:underline bg-sky-50 px-2 py-1 rounded border border-sky-200"
                                          title="點擊直達該篇 Barclays 線上報告本人 (Publication Viewer)"
                                        >
                                          🔗 直達線上報告
                                          <ExternalLink className="size-3" />
                                        </a>
                                      )}
                                      {childPdf && (
                                        <a
                                          href={`${API}/reports/${childId}/pdf?download=1`}
                                          target="_blank"
                                          rel="noreferrer"
                                          download={childPdf}
                                          className="inline-flex items-center gap-1 text-[11px] font-bold text-rose-700 hover:text-rose-900 hover:underline bg-rose-50 px-2 py-0.5 rounded border border-rose-200 shadow-2xs"
                                          title="下載該篇專題之本地實體 PDF (離線秒開)"
                                        >
                                          <FileText className="size-3 text-rose-600" />
                                          📄 下載本地 PDF
                                        </a>
                                      )}
                                    </div>

                                    <Button
                                      size="sm"
                                      className="h-7 text-xs bg-indigo-600 hover:bg-indigo-700 text-white font-bold gap-1 px-2.5 shadow-2xs cursor-pointer"
                                      onClick={() => {
                                        openReport(childId);
                                        if (tierFilter === 'WEEKLY') {
                                          setTierFilter('ALL');
                                        }
                                      }}
                                      title="下鑽切換至此篇深層細節專題研報"
                                    >
                                      👉 點開此篇深層細節
                                    </Button>
                                  </div>
                                </div>
                              );
                            },
                          )}
                        </div>
                      </div>
                    )}

                  {/* 4. 原文內容 (Markdown / Text) */}
                  {(reportDetailTab === 'full_text' ||
                    reportDetailTab === 'all') && (
                    <OriginalReport
                      key={`${String(r.id)}:${String(r.pdf_available)}:${String(r.pdf_filename)}:${String(r.pdf_size)}`}
                      report={r}
                      focused={readerFocused}
                      scrollToViewer={reportDetailTab === 'full_text'}
                      onToggleFocus={() =>
                        setFocusedReportId(
                          readerFocused ? null : textValue(r.id),
                        )
                      }
                      onCopy={() =>
                        handleCopyText(
                          typeof r.body === 'string' ? r.body : '',
                          'full_body',
                        )
                      }
                      copied={copiedSection === 'full_body'}
                    />
                  )}
                </div>
              );
            })()
          ) : (
            <Empty
              title="請從左側選擇研報"
              description="選擇一份研報，即可閱讀摘要、原文與交易主題。"
            />
          )}
        </ReportReader>
      )}

      {/* ────────────────────────────────────────────────────────── */}
      {/* 分頁 3: 錄入研報／PDF 分析 (Dedicated Create & Upload Workspace) */}
      {/* ────────────────────────────────────────────────────────── */}
      {activeSubTab === 'create' && (
        <div className="max-w-4xl mx-auto">
          <Card className="border-0 ring-1 ring-slate-200/80 shadow-sm">
            <CardHeader className="bg-slate-50/50 border-b border-slate-100">
              <CardTitle className="flex items-center gap-2">
                <Plus className="size-5 text-cyan-700" />
                建立報告／Commentary & PDF 智慧解析
              </CardTitle>
              <CardDescription>
                上傳研究 PDF，擷取附頁碼的原文；可自行填寫摘要、Commentary
                與後續驗證筆記。
              </CardDescription>
            </CardHeader>
            <CardContent className="p-6">
              <form onSubmit={save} className="space-y-4">
                <div className="grid gap-3 sm:grid-cols-3">
                  <Field label="收錄日期">
                    <Input
                      name="report_date"
                      type="date"
                      defaultValue={new Date().toISOString().slice(0, 10)}
                    />
                  </Field>
                  <Field label="發布日期">
                    <Input
                      name="published_date"
                      type="date"
                      defaultValue={new Date().toISOString().slice(0, 10)}
                      required
                    />
                  </Field>
                  <Field label="類型">
                    <NativeSelect
                      name="report_type"
                      options={[
                        'Morning',
                        'Event',
                        'Weekly',
                        'Position Risk',
                        'Commentary',
                      ]}
                    />
                  </Field>
                </div>
                <div className="grid gap-3 sm:grid-cols-2">
                  <Field label="報告來源網站">
                    <Input
                      name="source_name"
                      required
                      placeholder="例：Barclays Live、J.P. Morgan Research"
                    />
                  </Field>
                  <Field label="來源網址">
                    <Input
                      name="source_url"
                      type="url"
                      required
                      placeholder="https://…"
                    />
                  </Field>
                </div>
                <Field label="標題">
                  <Input name="title" required />
                </Field>
                <Field label="標籤">
                  <Input name="tags" placeholder="UK, BoE, curve" />
                </Field>
                <Field label="研究報告 PDF（上限 20 MB）">
                  <Input
                    name="pdf_file"
                    type="file"
                    accept="application/pdf,.pdf"
                    onChange={(event) => void extractPdf(event)}
                    disabled={extracting || saving}
                  />
                </Field>
                {(extracting || extractionInfo) && (
                  <div
                    className={`flex items-center gap-2 rounded-lg border px-3 py-2 text-xs ${extracting ? 'border-cyan-200 bg-cyan-50 text-cyan-800' : 'border-emerald-200 bg-emerald-50 text-emerald-800'}`}
                  >
                    {extracting ? (
                      <LoaderCircle className="size-4 animate-spin" />
                    ) : (
                      <CheckCircle2 className="size-4" />
                    )}
                    {extracting ? '正在擷取 PDF 逐頁原文…' : extractionInfo}
                  </div>
                )}
                <div className="grid gap-3 lg:grid-cols-3">
                  <Field label="Key points">
                    <Textarea
                      name="key_points"
                      required
                      className="min-h-32"
                      placeholder="作者的核心事實、預測與主張"
                      value={keyPoints}
                      onChange={(event) => setKeyPoints(event.target.value)}
                    />
                  </Field>
                  <Field label="推論">
                    <Textarea
                      name="inference"
                      className="min-h-32"
                      placeholder="對政策路徑、曲線與跨市場的含意"
                      value={inference}
                      onChange={(event) => setInference(event.target.value)}
                    />
                  </Field>
                  <Field label="結果／驗證">
                    <Textarea
                      name="outcome"
                      className="min-h-32"
                      placeholder="後續結果、可驗證條件與需要更新之處"
                      value={outcome}
                      onChange={(event) => setOutcome(event.target.value)}
                    />
                  </Field>
                </div>
                <div className="rounded-xl border border-cyan-200 bg-cyan-50/60 p-4">
                  <div className="mb-3 flex items-center justify-between gap-3">
                    <div>
                      <p className="text-sm font-semibold text-cyan-950">
                        中文交易員摘要
                      </p>
                      <p className="mt-0.5 text-[10px] text-cyan-700">
                        保留原文證據並只翻譯可確定的主題、方向、數值與期間；保存前仍請確認。
                      </p>
                    </div>
                    <Badge
                      variant="outline"
                      className="border-cyan-200 bg-white text-cyan-700"
                    >
                      LOCAL
                    </Badge>
                  </div>
                  <div className="grid gap-3 lg:grid-cols-3">
                    <Field label="中文重點">
                      <Textarea
                        name="zh_key_points"
                        className="min-h-32 bg-white"
                        value={zhKeyPoints}
                        onChange={(event) => setZhKeyPoints(event.target.value)}
                      />
                    </Field>
                    <Field label="中文推論">
                      <Textarea
                        name="zh_inference"
                        className="min-h-32 bg-white"
                        value={zhInference}
                        onChange={(event) => setZhInference(event.target.value)}
                      />
                    </Field>
                    <Field label="中文結果／驗證">
                      <Textarea
                        name="zh_outcome"
                        className="min-h-32 bg-white"
                        value={zhOutcome}
                        onChange={(event) => setZhOutcome(event.target.value)}
                      />
                    </Field>
                  </div>
                </div>
                <Field label="Markdown內容">
                  <Textarea
                    name="body"
                    required
                    className="min-h-60 font-mono"
                  />
                </Field>
                <div className="flex justify-end pt-2">
                  <Button
                    type="submit"
                    disabled={saving}
                    className="bg-slate-900 hover:bg-slate-800 text-white"
                  >
                    {saving ? (
                      <LoaderCircle className="animate-spin size-4" />
                    ) : (
                      <Save className="size-4" />
                    )}
                    {saving ? '保存中…' : '保存報告'}
                  </Button>
                </div>
              </form>
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  );
}
