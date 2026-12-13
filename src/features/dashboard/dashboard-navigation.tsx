import { cn } from '@/shared/class-names';
import { Badge } from '@/shared/ui/badge-control';
import { Activity, CircleGauge, PanelLeft, PanelLeftClose } from 'lucide-react';
import { navSections } from '../../shared/dashboard-helpers';
import type { ViewKey } from '../../shared/types/dashboard-types';

type NavigationProps = {
  view: ViewKey;
  setView: (v: ViewKey) => void;
};

const sidebarStyles = {
  standard: {
    active: 'bg-white/10 font-medium text-white shadow-[inset_3px_0_0_#22d3ee]',
    idle: 'text-slate-400 hover:bg-white/5 hover:text-slate-100',
    group: '',
    label: '',
    icon: '',
  },
  funding: {
    active:
      'bg-violet-400/20 font-medium text-white shadow-[inset_3px_0_0_#c4b4ff]',
    idle: 'text-slate-200 hover:bg-violet-400/10 hover:text-white',
    group: 'bg-violet-400/8 ring-violet-300/20',
    label: 'text-violet-300 after:bg-violet-300/20',
    icon: 'text-violet-300',
  },
  market: {
    active:
      'bg-teal-400/20 font-medium text-white shadow-[inset_3px_0_0_#5eead4]',
    idle: 'text-slate-200 hover:bg-teal-400/10 hover:text-white',
    group: 'bg-teal-400/9 ring-teal-300/25',
    label: 'text-teal-200 after:bg-teal-300/25',
    icon: 'text-teal-300',
  },
  trader: {
    active:
      'bg-amber-400/20 font-medium text-white shadow-[inset_3px_0_0_#fcd34d]',
    idle: 'text-slate-200 hover:bg-amber-400/10 hover:text-white',
    group: 'bg-amber-400/9 ring-amber-300/25',
    label: 'text-amber-200 after:bg-amber-300/25',
    icon: 'text-amber-300',
  },
};

const mobileStyles = {
  standard: {
    active: 'bg-slate-900 text-white shadow-sm',
    idle: 'bg-slate-100 text-slate-600 hover:bg-slate-200',
    group: '',
    label: '',
  },
  funding: {
    active: 'bg-violet-800 text-white shadow-sm',
    idle: 'text-violet-900 hover:bg-violet-200',
    group: 'bg-violet-50 ring-violet-200',
    label: 'border-violet-200 text-violet-800',
  },
  market: {
    active: 'bg-teal-800 text-white shadow-sm',
    idle: 'text-teal-900 hover:bg-teal-100',
    group: 'bg-teal-50 ring-teal-200',
    label: 'border-teal-200 text-teal-800',
  },
  trader: {
    active: 'bg-amber-800 text-white shadow-sm',
    idle: 'text-amber-900 hover:bg-amber-100',
    group: 'bg-amber-50 ring-amber-200',
    label: 'border-amber-200 text-amber-800',
  },
};

function NavigationItems({
  view,
  setView,
  layout,
}: NavigationProps & { layout: 'expanded' | 'collapsed' | 'mobile' }) {
  const mobile = layout === 'mobile';
  const collapsed = layout === 'collapsed';
  const styles = mobile ? mobileStyles : sidebarStyles;

  return navSections.map((section) => {
    const { title, items } = section;
    const tone = 'tone' in section ? section.tone : 'standard';
    const funding = tone === 'funding';
    const colors = styles[tone];
    const buttons = items.map(([key, Icon, label]) => {
      const active = view === key;
      return (
        <button
          key={key}
          type="button"
          onClick={(event) => {
            if (mobile && funding) {
              event.currentTarget.closest('fieldset')?.scrollIntoView({
                block: 'nearest',
                inline: 'center',
              });
            } else if (mobile && title) {
              event.currentTarget.scrollIntoView({
                block: 'nearest',
                inline: 'nearest',
              });
            }
            setView(key);
          }}
          aria-current={active ? 'page' : undefined}
          title={collapsed ? label : undefined}
          className={cn(
            'flex items-center rounded-lg transition',
            mobile
              ? 'shrink-0 gap-1.5 px-3 py-2 text-xs font-medium whitespace-nowrap'
              : 'w-full gap-3 px-3 py-2.5 text-left text-sm',
            collapsed && 'justify-center p-2.5',
            title && 'p-2',
            mobile && funding && 'px-1.5',
            active ? colors.active : colors.idle,
          )}
        >
          <Icon
            className={cn(
              'shrink-0',
              mobile ? 'size-3.5' : 'size-4',
              !mobile &&
                (sidebarStyles[tone].icon || (active && 'text-cyan-300')),
            )}
          />
          {!collapsed && <span className="truncate">{label}</span>}
        </button>
      );
    });
    if (!title) return buttons;

    return (
      <fieldset
        key={title}
        aria-label={title}
        className={cn(
          'flex min-w-0 gap-1 rounded-xl ring-1 ring-inset',
          mobile
            ? 'mx-1 shrink-0 items-center gap-0.5 p-0.5'
            : 'my-1 flex-col p-1',
          colors.group,
        )}
      >
        {!collapsed && (
          <span
            className={cn(
              mobile
                ? 'shrink-0 border-r px-1.5 text-[11px] font-semibold whitespace-nowrap'
                : 'flex items-center gap-3 px-2 pt-1.5 text-xs font-semibold tracking-wider after:h-px after:flex-1',
              mobile && funding && 'px-1',
              colors.label,
            )}
          >
            {title}
          </span>
        )}
        {buttons}
      </fieldset>
    );
  });
}

export function Sidebar({
  view,
  setView,
  connected,
  connectionMessage,
  connectionTarget,
  connectionChecking,
  collapsed,
  onToggleCollapse,
}: NavigationProps & {
  connected: boolean;
  connectionMessage?: string;
  connectionTarget?: string;
  connectionChecking?: boolean;
  collapsed: boolean;
  onToggleCollapse: () => void;
}) {
  return (
    <aside
      className={`no-scrollbar hidden border-r border-white/8 bg-sidebar text-sidebar-foreground transition-all duration-300 lg:sticky lg:top-0 lg:flex lg:h-screen lg:flex-col lg:overflow-y-auto lg:self-start ${collapsed ? 'w-[72px]' : 'w-[248px]'}`}
    >
      <div
        className={`flex h-18 items-center border-b border-white/8 ${collapsed ? 'justify-center px-2' : 'justify-between px-4'}`}
      >
        <div className="flex items-center gap-2.5 min-w-0">
          <div className="grid size-9 shrink-0 place-items-center rounded-lg bg-cyan-400 text-slate-950 shadow-[0_0_24px_rgba(34,211,238,.22)]">
            <Activity className="size-5" />
          </div>
          {!collapsed && (
            <div className="min-w-0">
              <p className="text-[11px] font-semibold uppercase tracking-[.18em] text-cyan-300">
                Rates Desk
              </p>
              <p className="truncate text-xs font-semibold text-white">
                市場與風險工作台
              </p>
            </div>
          )}
        </div>
        <button
          type="button"
          onClick={onToggleCollapse}
          className="rounded-lg p-1.5 text-slate-400 hover:bg-white/10 hover:text-white transition"
          title={collapsed ? '展開側邊選單' : '收合側邊選單'}
          aria-label={collapsed ? '展開側邊選單' : '收合側邊選單'}
        >
          {collapsed ? (
            <PanelLeft className="size-4 text-cyan-300" />
          ) : (
            <PanelLeftClose className="size-4" />
          )}
        </button>
      </div>
      <nav
        className="flex flex-1 flex-col gap-1 px-2.5 py-4"
        aria-label="主要功能"
      >
        <NavigationItems
          view={view}
          setView={setView}
          layout={collapsed ? 'collapsed' : 'expanded'}
        />
      </nav>
      <div
        className={`m-2.5 rounded-xl border p-2.5 transition ${
          connected
            ? 'border-emerald-400/15 bg-emerald-400/8'
            : 'border-amber-400/20 bg-amber-400/8'
        }`}
      >
        <div
          className={`flex items-center gap-2 text-xs font-medium ${
            collapsed ? 'justify-center' : ''
          } ${connected ? 'text-emerald-300' : 'text-amber-300'}`}
          title={
            connected
              ? connectionTarget
              : connectionMessage || 'Bloomberg 未連線'
          }
        >
          <span
            className={`size-2 shrink-0 rounded-full ${
              connected
                ? 'bg-emerald-400 shadow-[0_0_8px_#34d399]'
                : 'bg-amber-400'
            }`}
          />
          {!collapsed && (
            <span className="min-w-0 break-words">
              {connected
                ? (connectionTarget ?? 'Bloomberg Desktop')
                : connectionChecking
                  ? 'Bloomberg 連線檢查中'
                  : 'Bloomberg 未連線'}
            </span>
          )}
        </div>
        {!collapsed && (
          <p className="mt-1 text-[10px] leading-relaxed text-slate-400">
            {connectionMessage || '開啟並登入 Windows Bloomberg 後刷新'}
          </p>
        )}
      </div>
    </aside>
  );
}

export function MobileNav(props: NavigationProps) {
  return (
    <nav
      className="sticky top-18 z-30 border-b bg-background/95 px-3 py-2 backdrop-blur lg:hidden"
      aria-label="主要功能行動版"
    >
      <div className="no-scrollbar flex gap-1 overflow-x-auto pb-0.5">
        <NavigationItems {...props} layout="mobile" />
      </div>
    </nav>
  );
}

export function Header({
  title,
  loading,
  quality,
  failed,
  asOf,
}: {
  title: string;
  loading: boolean;
  quality?: Record<string, number>;
  failed: boolean;
  asOf?: string;
}) {
  // The communications inventory already includes official profiles.
  const pendingVerification = quality
    ? (quality.unverified_observations ?? 0) +
      (quality.unverified_communications ??
        quality.unverified_official_profiles ??
        0)
    : 0;
  const verificationFailed = failed || (quality?.errors ?? 0) > 0;
  const verificationComplete =
    !loading &&
    !verificationFailed &&
    quality?.errors === 0 &&
    Number.isFinite(quality.unverified_observations) &&
    Number.isFinite(quality.unverified_communications) &&
    pendingVerification === 0;
  const verificationLabel = verificationFailed
    ? '來源核對異常'
    : verificationComplete
      ? '來源核對完成'
      : '來源核對中';
  const verificationTitle = verificationFailed
    ? '無法取得完整的來源核對狀態'
    : verificationComplete
      ? '所有來源核對項目皆已完成'
      : quality
        ? `尚有 ${pendingVerification} 項來源待核對`
        : '正在載入來源核對狀態';
  return (
    <header className="sticky top-0 z-30 flex h-18 items-center justify-between border-b bg-background/92 px-4 backdrop-blur md:px-7">
      <div>
        <div className="flex items-center gap-2 text-xs text-muted-foreground">
          <CircleGauge className="size-3.5" />
          <span>
            頁面日期{' '}
            {asOf ??
              new Date().toLocaleDateString('sv-SE', {
                timeZone: 'Asia/Taipei',
              })}{' '}
            · Asia/Taipei
          </span>
        </div>
        <h1 className="mt-1 text-lg font-semibold tracking-tight">{title}</h1>
      </div>
      <div className="flex items-center gap-2">
        <Badge
          variant="outline"
          title={verificationTitle}
          className={
            verificationFailed
              ? 'border-red-300 bg-red-50 text-red-700'
              : verificationComplete
                ? 'border-emerald-300 bg-emerald-50 text-emerald-700'
                : 'border-amber-300 bg-amber-50 text-amber-700'
          }
        >
          {verificationLabel}
        </Badge>
      </div>
    </header>
  );
}
