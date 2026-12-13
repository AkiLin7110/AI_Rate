import {
  ArrowLeftRight,
  BookOpenText,
  CalendarDays,
  ChartNoAxesCombined,
  Database,
  EqualApproximately,
  FileText,
  Gauge,
  Landmark,
  LayoutDashboard,
  Newspaper,
  Percent,
  ShieldAlert,
  UsersRound,
  WalletCards,
} from 'lucide-react';
import type { CrawlerResult } from './api-client';

export function crawlerMessage(data: CrawlerResult) {
  const labels: Record<string, string> = {
    running: '執行中',
    busy: '更新進行中',
    success: '完成',
    no_results: '檢查完成，沒有新報告',
    partial: '部分完成',
    needs_login: '需要登入',
    needs_configuration: '需要設定',
    needs_dependency: '缺少套件',
    timeout: '逾時',
    error: '失敗',
    interrupted: '已中斷',
  };
  return `${labels[data.status] || data.status}: ${data.message || ''}（新增 ${data.total_added ?? data.added ?? 0} 篇，更新 ${data.total_updated ?? data.updated ?? 0} 篇）`;
}

export function reportFrequency(report: Record<string, unknown>) {
  const cadence = textValue(
    report.report_cadence || report.cadence || '',
  ).toLowerCase();
  return cadence === 'weekly'
    ? '週報'
    : cadence === 'daily'
      ? '日報'
      : '研究報告';
}

export function textValue(value: unknown, fallback = ''): string {
  if (typeof value === 'string') return value;
  if (typeof value === 'number' || typeof value === 'boolean')
    return String(value);
  return fallback;
}

export const navSections = [
  {
    title: null,
    items: [
      ['overview', LayoutDashboard, '總覽'],
      ['market-brief', Newspaper, '每日市場快訊'],
    ],
  },
  {
    title: 'Market Info',
    tone: 'market',
    items: [
      ['international', ShieldAlert, '國際政治與互動'],
      ['market', Landmark, '國家市場地圖'],
      ['reports', BookOpenText, '報告與 Commentary'],
      ['products', ChartNoAxesCombined, '商品反應'],
      ['pricing', Percent, 'Central Bank Pricing'],
      ['surprise', EqualApproximately, 'Economic Surprise'],
      ['positioning', UsersRound, 'Market Positioning'],
      ['term-premium', Gauge, 'Term Premium'],
      ['daily-anomalies', ChartNoAxesCombined, '每日異常掃描'],
      ['backtest', ChartNoAxesCombined, '回測與機會'],
    ],
  },
  {
    title: 'Funding Market',
    tone: 'funding',
    items: [
      ['fx-liquidity', ArrowLeftRight, 'FX Swap 流動性'],
      ['funding', WalletCards, 'Funding Dashboard'],
    ],
  },
  {
    title: 'Trader Daily',
    tone: 'trader',
    items: [
      ['positions', WalletCards, '績效表現'],
      ['trades', FileText, 'Trade Sheet'],
      ['review', CalendarDays, '每日複盤'],
    ],
  },
  {
    title: null,
    items: [['data', Database, '資料管理']],
  },
] as const;

export const navItems = navSections.map(({ items }) => items).flat();

export const signed = (value: number, digits = 1) =>
  `${value > 0 ? '+' : ''}${Number(value || 0).toFixed(digits)}`;

export function Field({
  label,
  children,
  className = '',
}: {
  label: string;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <label className={`grid gap-1.5 text-sm ${className}`}>
      <span className="text-xs font-medium text-slate-600">{label}</span>
      {children}
    </label>
  );
}

export function NativeSelect({
  name,
  options,
  labels,
}: {
  name: string;
  options: string[];
  labels?: string[];
}) {
  return (
    <select
      name={name}
      className="h-8 w-full rounded-lg border border-input bg-transparent px-2.5 text-sm outline-none focus:border-ring focus:ring-3 focus:ring-ring/50"
    >
      {options.map((o, i) => (
        <option value={o} key={o}>
          {labels?.[i] ?? o}
        </option>
      ))}
    </select>
  );
}

export function Empty({
  title,
  description,
}: {
  title: string;
  description: string;
}) {
  return (
    <div className="grid min-h-40 place-items-center rounded-xl border border-dashed border-slate-300 p-6 text-center">
      <div>
        <Database className="mx-auto size-7 text-slate-400" />
        <p className="mt-2 text-sm font-medium">{title}</p>
        <p className="mt-1 text-xs text-muted-foreground">{description}</p>
      </div>
    </div>
  );
}
