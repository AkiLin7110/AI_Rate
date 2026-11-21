import { Menu } from '@base-ui/react/menu';
import {
  ArrowLeft,
  Download,
  ExternalLink,
  MoreHorizontal,
} from 'lucide-react';
import {
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type CSSProperties,
  type ReactNode,
} from 'react';
import { Button } from '@/shared/ui/button-control';
import { API } from '@/shared/api-client';
import { reportFrequency, textValue } from '@/shared/dashboard-helpers';
import { MAX_READER_EXTRA_HEIGHT, useReaderLayout } from './reader-layout';
import {
  reportAssetLabel,
  isBofaReport,
  isCitiReport,
  isBnpReport,
  isScReport,
  officialLabels,
  isWebOriginal,
} from './report-classification';

export const READER_WIDTH_KEY = 'rates.report-reader.list-ratio';
export const cleanReportTitle = (title: unknown) =>
  textValue(title).replace(/\s*\(opens in a new tab\)\s*$/i, '');

export function readerWidthBounds(width: number) {
  const available = Math.max(1, width - 12);
  return {
    min: Math.max(32, (360 / available) * 100),
    max: Math.min(50, ((available - 480) / available) * 100),
  };
}

export function reportSource(report: Record<string, unknown>) {
  if (isBnpReport(report)) return { key: 'bnp', label: 'BNP Paribas' };
  if (isScReport(report)) return { key: 'sc', label: 'Standard Chartered' };
  if (isCitiReport(report)) return { key: 'citi', label: 'Citi' };
  if (isBofaReport(report)) return { key: 'bofa', label: 'BofA' };
  const source =
    `${textValue(report.source_name)} ${textValue(report.source_url)} ${textValue(report.id)}`.toLowerCase();
  if (/barclays|barcap/.test(source))
    return { key: 'barclays', label: 'Barclays Live' };
  if (/hsbc/.test(source)) return { key: 'hsbc', label: 'HSBC Research' };
  if (/j\.p\. morgan|jpm/.test(source))
    return { key: 'jpm', label: 'J.P. Morgan' };
  if (/morgan stanley|matrix\.ms|ms-/.test(source))
    return { key: 'ms', label: 'Morgan Stanley' };
  if (/nomura/.test(source)) return { key: 'nomura', label: 'Nomura' };
  if (/anz/.test(source)) return { key: 'anz', label: 'ANZ Research' };
  return { key: 'all', label: textValue(report.source_name, '未填寫來源') };
}

export type ReaderMenuAction = {
  label: string;
  onClick?: () => void;
  href?: string;
  disabled?: boolean;
  destructive?: boolean;
};

export function ReaderMenu({
  label = '更多',
  actions,
  compact = false,
}: {
  label?: string;
  actions: ReaderMenuAction[];
  compact?: boolean;
}) {
  return (
    <Menu.Root>
      <Menu.Trigger
        aria-label={label}
        className={`reader-menu-trigger ${compact ? 'reader-menu-compact' : ''}`}
      >
        <MoreHorizontal size={18} aria-hidden="true" />
        {!compact && <span>{label}</span>}
      </Menu.Trigger>
      <Menu.Portal>
        <Menu.Positioner sideOffset={6} align="end" className="z-50">
          <Menu.Popup className="reader-menu-popup">
            {actions.map((action) =>
              action.href ? (
                <Menu.LinkItem
                  key={action.label}
                  href={action.href}
                  closeOnClick
                  className="reader-menu-item"
                >
                  {action.label}
                </Menu.LinkItem>
              ) : (
                <Menu.Item
                  key={action.label}
                  disabled={action.disabled}
                  onClick={action.onClick}
                  className={`reader-menu-item ${action.destructive ? 'reader-menu-danger' : ''}`}
                >
                  {action.label}
                </Menu.Item>
              ),
            )}
          </Menu.Popup>
        </Menu.Positioner>
      </Menu.Portal>
    </Menu.Root>
  );
}

export function ReportReader({
  list,
  children,
  reportId,
  showDetail,
  onBack,
  highlight,
  error,
  focused = false,
  onExitFocus,
}: {
  list: ReactNode;
  children: ReactNode;
  reportId: string;
  showDetail: boolean;
  onBack: () => void;
  highlight: string | null;
  error: string | null;
  focused?: boolean;
  onExitFocus?: () => void;
}) {
  const frame = useRef<HTMLDivElement>(null);
  const detail = useRef<HTMLDivElement>(null);
  const { anchor, width, height, extraHeight, changeExtraHeight } =
    useReaderLayout();
  const heightDrag = useRef<{ pageY: number; extra: number } | null>(null);
  const normalScroll = useRef(0);
  const normalListScroll = useRef(0);
  const exitFocus = useRef(onExitFocus);
  useLayoutEffect(() => {
    exitFocus.current = onExitFocus;
  }, [onExitFocus]);
  const [ratio, setRatio] = useState(() => {
    try {
      const saved = Number(localStorage.getItem(READER_WIDTH_KEY));
      return Number.isFinite(saved) && saved >= 32 && saved <= 50 ? saved : 38;
    } catch {
      return 38;
    }
  });
  const wide = width >= 960;
  const split = wide && !focused;
  const bounds = readerWidthBounds(width);
  const effectiveRatio = Math.min(bounds.max, Math.max(bounds.min, ratio));
  const changeRatio = (next: number) => {
    const value = Math.min(bounds.max, Math.max(bounds.min, next));
    setRatio(value);
    try {
      localStorage.setItem(READER_WIDTH_KEY, String(value));
    } catch {
      /* Layout still works without storage. */
    }
  };
  useLayoutEffect(() => {
    const element = frame.current;
    if (!focused || !element) return;
    const panel = detail.current;
    const previousFocus = document.activeElement as HTMLElement | null;
    const pagePosition = { x: window.scrollX, y: window.scrollY };
    const panelPosition = normalScroll.current;
    const list = element.querySelector<HTMLElement>('.reader-list-scroll');
    const listPosition = normalListScroll.current;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    const siblings: { element: HTMLElement; inert: boolean }[] = [];
    for (
      let node: HTMLElement | null = element;
      node?.parentElement;
      node = node.parentElement
    ) {
      for (const sibling of node.parentElement.children) {
        if (sibling === node || !(sibling instanceof HTMLElement)) continue;
        siblings.push({ element: sibling, inert: sibling.inert });
        sibling.inert = true;
      }
      if (node.parentElement === document.body) break;
    }
    const controls = () =>
      [
        ...element.querySelectorAll<HTMLElement>(
          'button:not([disabled]), a[href], iframe, [tabindex]:not([tabindex="-1"])',
        ),
      ].filter((control) => control.getClientRects().length > 0);
    element
      .querySelector<HTMLElement>('.original-focus-toggle')
      ?.focus({ preventScroll: true });
    const keydown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        exitFocus.current?.();
      } else if (event.key === 'Tab') {
        const items = controls();
        const target = event.shiftKey ? items.at(-1) : items[0];
        if (
          document.activeElement === (event.shiftKey ? items[0] : items.at(-1))
        ) {
          event.preventDefault();
          target?.focus();
        }
      }
    };
    window.addEventListener('keydown', keydown);
    return () => {
      window.removeEventListener('keydown', keydown);
      document.body.style.overflow = previousOverflow;
      siblings.forEach((sibling) => {
        sibling.element.inert = sibling.inert;
      });
      // Restore after the resized document viewer has completed its alignment.
      requestAnimationFrame(() =>
        requestAnimationFrame(() => {
          if (!element.isConnected) return;
          if (panel) panel.scrollTop = panelPosition;
          if (list) list.scrollTop = listPosition;
          window.scrollTo(pagePosition.x, pagePosition.y);
          previousFocus?.focus({ preventScroll: true });
        }),
      );
    };
  }, [focused]);
  useLayoutEffect(() => {
    if (detail.current) detail.current.scrollTop = 0;
  }, [reportId]);
  useEffect(() => {
    if (!wide && showDetail) {
      detail.current
        ?.querySelector<HTMLElement>('.reader-heading h2')
        ?.focus({ preventScroll: true });
    }
  }, [wide, showDetail, reportId]);
  useEffect(() => {
    if (!highlight) return;
    const id = requestAnimationFrame(() => {
      const target = detail.current?.querySelector<HTMLElement>(
        '[data-highlighted-theme="true"]',
      );
      if (target && detail.current)
        detail.current.scrollTop =
          target.getBoundingClientRect().top -
          detail.current.getBoundingClientRect().top +
          detail.current.scrollTop -
          70;
    });
    return () => cancelAnimationFrame(id);
  }, [reportId, highlight, showDetail]);
  return (
    <div
      ref={anchor}
      className="report-reader-shell"
      style={{ height: height + (wide ? extraHeight : 0) }}
    >
      <div
        ref={frame}
        className="report-reader"
        data-wide={wide}
        data-detail={showDetail}
        data-focused={focused}
        role={focused ? 'dialog' : undefined}
        aria-modal={focused ? true : undefined}
        aria-label={focused ? '專注研報閱讀' : undefined}
        style={
          split
            ? ({
                gridTemplateColumns: `${(effectiveRatio / 100) * (width - 12)}px 12px minmax(0, 1fr)`,
              } as CSSProperties)
            : undefined
        }
      >
        <section
          className="reader-list-panel"
          aria-label="研報清單"
          onScrollCapture={(event) => {
            if (
              !focused &&
              event.target instanceof HTMLElement &&
              event.target.classList.contains('reader-list-scroll')
            )
              normalListScroll.current = event.target.scrollTop;
          }}
        >
          {error && !wide && !showDetail && (
            <p role="alert" className="reader-error">
              {error}
            </p>
          )}
          {list}
        </section>
        {split && (
          // A focusable ARIA window splitter is interactive; a native hr is not.
          <div
            // oxlint-disable-next-line jsx-a11y/prefer-tag-over-role -- A focusable window splitter needs an interactive ARIA separator.
            role="separator"
            aria-label="調整研報清單寬度"
            aria-orientation="vertical"
            aria-valuemin={bounds.min}
            aria-valuemax={bounds.max}
            aria-valuenow={effectiveRatio}
            aria-valuetext={`${Math.round(effectiveRatio)}%`}
            tabIndex={0}
            className="reader-divider"
            title="拖曳或使用方向鍵調整寬度；雙擊恢復預設"
            onDoubleClick={() => changeRatio(38)}
            onKeyDown={(event) => {
              if (!['ArrowLeft', 'ArrowRight', 'Home'].includes(event.key))
                return;
              event.preventDefault();
              changeRatio(
                event.key === 'Home'
                  ? 38
                  : effectiveRatio + (event.key === 'ArrowLeft' ? -1 : 1),
              );
            }}
            onPointerDown={(event) => {
              event.currentTarget.setPointerCapture(event.pointerId);
              event.preventDefault();
            }}
            onPointerMove={(event) => {
              if (
                !event.currentTarget.hasPointerCapture(event.pointerId) ||
                !frame.current
              )
                return;
              changeRatio(
                ((event.clientX - frame.current.getBoundingClientRect().left) /
                  (width - 12)) *
                  100,
              );
            }}
            onPointerUp={(event) => {
              if (event.currentTarget.hasPointerCapture(event.pointerId))
                event.currentTarget.releasePointerCapture(event.pointerId);
            }}
          />
        )}
        <section
          ref={detail}
          className="reader-detail-panel"
          aria-label="研報閱讀區"
          onScroll={() => {
            if (!focused && detail.current)
              normalScroll.current = detail.current.scrollTop;
          }}
        >
          {!wide && (
            <Button
              variant="ghost"
              className="reader-back"
              onClick={() => {
                onBack();
                requestAnimationFrame(() =>
                  frame.current
                    ?.querySelector<HTMLElement>(
                      '.reader-row-title button[aria-current="true"]',
                    )
                    ?.focus({ preventScroll: true }),
                );
              }}
            >
              <ArrowLeft size={16} />
              返回清單
            </Button>
          )}
          {error && (
            <p role="alert" className="reader-error">
              {error}
            </p>
          )}
          {children}
        </section>
        {split && (
          <div
            // oxlint-disable-next-line jsx-a11y/prefer-tag-over-role -- This focusable separator adjusts both panels' height.
            role="separator"
            aria-label="調整研報區高度"
            aria-orientation="horizontal"
            aria-valuemin={height}
            aria-valuemax={height + MAX_READER_EXTRA_HEIGHT}
            aria-valuenow={height + extraHeight}
            aria-valuetext={
              extraHeight
                ? `${Math.round(height + extraHeight)} 像素`
                : '自動填滿視窗'
            }
            tabIndex={0}
            className="reader-height-handle"
            title="向下拖曳或使用上下鍵增加高度；雙擊或 Home 恢復自動高度"
            onDoubleClick={() => changeExtraHeight(0)}
            onKeyDown={(event) => {
              if (!['ArrowUp', 'ArrowDown', 'Home'].includes(event.key)) return;
              event.preventDefault();
              changeExtraHeight(
                event.key === 'Home'
                  ? 0
                  : extraHeight + (event.key === 'ArrowDown' ? 40 : -40),
              );
            }}
            onPointerDown={(event) => {
              heightDrag.current = { pageY: event.pageY, extra: extraHeight };
              event.currentTarget.setPointerCapture(event.pointerId);
              event.preventDefault();
            }}
            onPointerMove={(event) => {
              if (
                event.currentTarget.hasPointerCapture(event.pointerId) &&
                heightDrag.current
              )
                changeExtraHeight(
                  heightDrag.current.extra +
                    event.pageY -
                    heightDrag.current.pageY,
                );
            }}
            onPointerUp={(event) => {
              if (event.currentTarget.hasPointerCapture(event.pointerId))
                event.currentTarget.releasePointerCapture(event.pointerId);
            }}
            onLostPointerCapture={() => {
              heightDrag.current = null;
            }}
          >
            <span aria-hidden="true" />
          </div>
        )}
      </div>
    </div>
  );
}

export type ReportDetailTab =
  | 'zero_inference'
  | 'themes'
  | 'child_reports'
  | 'full_text'
  | 'all';

export function ReportHeading({
  report,
  syncing,
  downloading,
  onSync,
  onDownloadLocal,
  onDelete,
  onShowAll,
}: {
  report: Record<string, unknown>;
  syncing: boolean;
  downloading: boolean;
  onSync: (broker: string) => void;
  onDownloadLocal: () => void;
  onDelete: () => void;
  onShowAll: () => void;
}) {
  const [infoOpen, setInfoOpen] = useState(false);
  const source = reportSource(report);
  const webOriginal = isWebOriginal(report);
  const hasPdf =
    !webOriginal &&
    (typeof report.pdf_available === 'boolean'
      ? report.pdf_available
      : Number(report.pdf_size) > 0);
  const info = useRef<HTMLDetailsElement>(null);
  const actions: ReaderMenuAction[] = [
    {
      label: syncing ? '正在更新券商報告…' : '更新券商報告',
      disabled: syncing,
      onClick: () => onSync(source.key),
    },
    ...(source.key === 'barclays'
      ? [
          {
            label: downloading ? '正在取得 PDF…' : '將原版 PDF 存入本機',
            disabled: downloading,
            onClick: onDownloadLocal,
          },
        ]
      : []),
    { label: '列印／另存 PDF', onClick: () => window.print() },
    {
      label: '文件資訊',
      onClick: () => {
        setInfoOpen(true);
        requestAnimationFrame(() =>
          info.current?.querySelector('summary')?.focus(),
        );
      },
    },
    { label: '全部展開', onClick: onShowAll },
    { label: '刪除此篇研報', destructive: true, onClick: onDelete },
  ];
  return (
    <header className="reader-heading">
      <div className="reader-eyebrow">
        <span>{source.label}</span>
        <span>{reportFrequency(report)}</span>
      </div>
      <h2 tabIndex={-1}>{cleanReportTitle(report.title)}</h2>
      <p className="reader-date">
        發布日期：
        {textValue(report.published_date, textValue(report.report_date))}
      </p>
      <div className="reader-actions">
        {Boolean(report.source_url) && (
          <a
            className="reader-action-link reader-primary"
            href={textValue(report.source_url)}
            target="_blank"
            rel="noopener noreferrer"
            aria-label="開啟原文（另開新分頁）"
          >
            <ExternalLink size={16} />
            開啟原文
          </a>
        )}
        {hasPdf ? (
          <a
            className="reader-action-link"
            href={`${API}/reports/${String(report.id)}/pdf?download=1`}
            download={textValue(
              report.pdf_filename,
              `${String(report.id)}.pdf`,
            )}
            aria-label="下載 PDF"
          >
            <Download size={16} />
            下載 PDF
          </a>
        ) : webOriginal ? (
          <span className="text-sm text-slate-500">網頁原文已保存</span>
        ) : (
          <Button variant="outline" disabled>
            PDF 尚未取得
          </Button>
        )}
        <ReaderMenu actions={actions} />
      </div>
      {(syncing || downloading) && (
        <output className="reader-progress">
          {downloading ? '正在將原版 PDF 存入本機…' : '正在更新券商報告…'}
        </output>
      )}
      <details
        ref={info}
        open={infoOpen}
        onToggle={(event) => setInfoOpen(event.currentTarget.open)}
        className="reader-document-info"
      >
        <summary>文件資訊</summary>
        <dl>
          {[
            ['收錄日期', textValue(report.report_date)],
            ['版本', `v${textValue(report.version)}`],
            ['分析師', textValue(report.author, '未填寫')],
            ...(webOriginal
              ? [['原文格式', '官方網頁全文']]
              : [
                  ['PDF 檔名', textValue(report.pdf_filename, '尚未取得')],
                  [
                    'PDF 大小',
                    hasPdf
                      ? `${Math.round(Number(report.pdf_size) / 1024)} KB`
                      : '尚未取得',
                  ],
                ]),
            ['資產類別', reportAssetLabel(report.asset_class)],
            ...(officialLabels(report, 'source_asset_classes').length
              ? [
                  [
                    '官方 Asset Class',
                    officialLabels(report, 'source_asset_classes').join('、'),
                  ],
                ]
              : []),
            ...(officialLabels(report, 'source_publication_types').length
              ? [
                  [
                    'Publication Type',
                    officialLabels(report, 'source_publication_types').join(
                      '、',
                    ),
                  ],
                ]
              : []),
            ['標籤', textValue(report.tags, '無')],
          ].map(([label, value]) => (
            <div key={label}>
              <dt>{label}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
      </details>
    </header>
  );
}

export function ReportTabs({
  active,
  onChange,
  themeCount,
  childCount,
}: {
  active: ReportDetailTab;
  onChange: (tab: ReportDetailTab) => void;
  themeCount: number;
  childCount: number;
}) {
  const tabs: [ReportDetailTab, string][] = [
    ['zero_inference', '摘要'],
    ['themes', `交易主題 ${themeCount}`],
    ['full_text', '研報原文'],
  ];
  if (childCount) tabs.push(['child_reports', `關聯專題 ${childCount}`]);
  return (
    <nav aria-label="研報內容" className="reader-tabs">
      {tabs.map(([key, label]) => (
        <button
          key={key}
          type="button"
          aria-pressed={active === key}
          onClick={() => onChange(key)}
        >
          {label}
        </button>
      ))}
      {active === 'all' && (
        <button
          type="button"
          aria-pressed="true"
          onClick={() => onChange('zero_inference')}
        >
          全部展開 ×
        </button>
      )}
    </nav>
  );
}

export function ReportSummary({
  conclusion,
  arguments: args,
  strategy,
  evidence,
  tables,
}: {
  conclusion: string | null;
  arguments: string[] | null;
  strategy: string | null;
  evidence: string | null;
  tables: ReactNode;
}) {
  return (
    <div className="reader-summary">
      <details className="reader-extraction-note">
        <summary>依原文明確陳述摘錄 · 零推論原則</summary>
        <p>
          只摘錄原文中明確陳述的觀點、數值與策略，保留原文數值與依據；未提及的內容不補寫。
        </p>
      </details>
      <section>
        <h3>核心結論</h3>
        <p>{conclusion || '原文未提及'}</p>
      </section>
      <section>
        <h3>關鍵數據</h3>
        {args?.length ? (
          <ul>
            {args.map((arg, i) => (
              <li key={i}>{arg}</li>
            ))}
          </ul>
        ) : (
          <p className="reader-empty">原文未提及</p>
        )}
        {tables}
      </section>
      <section>
        <h3>策略建議</h3>
        <p>{strategy || '無策略建議'}</p>
      </section>
      <section>
        <h3>原文依據</h3>
        <blockquote>{evidence || '原文未提及'}</blockquote>
      </section>
    </div>
  );
}
