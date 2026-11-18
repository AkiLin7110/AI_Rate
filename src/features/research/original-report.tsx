import { fetchWithTimeout } from '@/shared/api-client';
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import {
  Copy,
  ExternalLink,
  Maximize2,
  Minimize2,
  RefreshCw,
} from 'lucide-react';
import { Button } from '@/shared/ui/button-control';
import { API } from '@/shared/api-client';
import { textValue } from '@/shared/dashboard-helpers';
import { cleanReportTitle } from './report-reader';
import { isWebOriginal } from './report-classification';

export function hasReportPdf(report: Record<string, unknown>) {
  if (isWebOriginal(report)) return false;
  return typeof report.pdf_available === 'boolean'
    ? report.pdf_available
    : Boolean(report.pdf_filename) || Number(report.pdf_size) > 0;
}

export function splitOriginalPages(body: string) {
  // Retain every character between page markers; only the marker becomes a label.
  const markers = [...body.matchAll(/^\[Page (\d+)\][ \t]*\r?$/gm)];
  if (!markers.length) return [{ page: null, text: body }];
  const pages: { page: number | null; text: string }[] = [];
  if (markers[0].index! > 0)
    pages.push({ page: null, text: body.slice(0, markers[0].index) });
  markers.forEach((marker, i) =>
    pages.push({
      page: Number(marker[1]),
      text: body.slice(
        marker.index! + marker[0].length,
        markers[i + 1]?.index ?? body.length,
      ),
    }),
  );
  return pages;
}

export function isNumericText(text: string) {
  const lines = text.split('\n').filter((line) => line.trim());
  return (
    lines.length >= 2 &&
    lines.filter((line) => (line.match(/[-+]?\d[\d.,%]*/g) || []).length >= 3)
      .length >=
      lines.length / 2
  );
}

export async function fetchOriginalPdf(
  url: string,
  signal: AbortSignal,
  fetcher: typeof fetch = fetchWithTimeout,
): Promise<Blob> {
  const response = await fetcher(url, { signal });
  if (!response.ok) {
    const error = (await response.json().catch(() => null)) as {
      error?: string;
    } | null;
    throw new Error(
      typeof error?.error === 'string'
        ? error.error
        : `PDF 載入失敗（HTTP ${response.status}）`,
    );
  }
  if (
    response.headers.get('content-type')?.split(';')[0].trim().toLowerCase() !==
    'application/pdf'
  )
    throw new Error('伺服器未回傳 PDF 文件。');
  const blob = await response.blob();
  const header = await blob.slice(0, 8).text();
  const tail = await blob.slice(Math.max(0, blob.size - 4096)).text();
  if (!header.startsWith('%PDF-') || !/startxref\s+\d+\s+%%EOF/.test(tail))
    throw new Error('PDF 文件不完整或格式損壞，請重新取得原版文件。');
  return blob;
}

type PdfResource = {
  status: 'loading' | 'ready' | 'error' | 'missing' | 'unsupported';
  url?: string;
  reason?: string;
};

export function OriginalReport({
  report,
  focused,
  onToggleFocus,
  onCopy,
  copied,
  scrollToViewer = true,
}: {
  report: Record<string, unknown>;
  focused: boolean;
  onToggleFocus: () => void;
  onCopy: () => void;
  copied: boolean;
  scrollToViewer?: boolean;
}) {
  const nativeSupported =
    typeof navigator === 'undefined' || navigator.pdfViewerEnabled !== false;
  const available = hasReportPdf(report);
  const webOriginal = isWebOriginal(report);
  const initialStatus = webOriginal
    ? 'missing'
    : !nativeSupported
      ? 'unsupported'
      : available
        ? 'loading'
        : 'missing';
  const [resource, setResource] = useState<PdfResource>({
    status: initialStatus,
  });
  const [mode, setMode] = useState<'pdf' | 'text'>(
    initialStatus === 'loading' ? 'pdf' : 'text',
  );
  const [attempt, setAttempt] = useState(0);
  const root = useRef<HTMLDivElement>(null);
  const viewport = useRef<HTMLDivElement>(null);
  const body = typeof report.body === 'string' ? report.body : '';
  const pages = useMemo(() => splitOriginalPages(body), [body]);
  const pdfUrl = `${API}/reports/${encodeURIComponent(textValue(report.id))}/pdf`;

  useEffect(() => {
    if (webOriginal || !nativeSupported || (!available && attempt === 0))
      return;
    const controller = new AbortController();
    let objectUrl: string | undefined;
    void fetchOriginalPdf(pdfUrl, controller.signal)
      .then((blob) => {
        if (controller.signal.aborted) return;
        objectUrl = URL.createObjectURL(blob);
        setResource({ status: 'ready', url: objectUrl });
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        setResource({
          status: 'error',
          reason:
            error instanceof Error
              ? error.message
              : 'PDF 無法載入，請稍後重試。',
        });
        setMode('text');
      });
    return () => {
      controller.abort();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [pdfUrl, available, nativeSupported, attempt, webOriginal]);

  useLayoutEffect(() => {
    const element = root.current;
    const content = viewport.current;
    const panel = element?.closest<HTMLElement>('.reader-detail-panel');
    if (!element || !content || !panel) return;
    let lastWidth = panel.clientWidth;
    let lastHeight = panel.clientHeight;
    let resizeFrame = 0;
    let measureFrame = 0;
    const outerHeight = (node: Element | null) => {
      if (!node || !node.getClientRects().length) return 0;
      const style = getComputedStyle(node);
      return (
        node.getBoundingClientRect().height +
        parseFloat(style.marginTop) +
        parseFloat(style.marginBottom)
      );
    };
    const readerGap = () =>
      parseFloat(
        getComputedStyle(element).getPropertyValue('--original-reader-gap'),
      );
    const align = () => {
      if (!scrollToViewer && !focused) return;
      panel.scrollTop +=
        element.getBoundingClientRect().top -
        panel.getBoundingClientRect().top -
        (panel.querySelector('.reader-tabs')?.getBoundingClientRect().height ??
          0) -
        (panel.querySelector('.reader-back')?.getBoundingClientRect().height ??
          0) -
        readerGap();
    };
    const measure = () => {
      const tabs = panel.querySelector('.reader-tabs');
      const back = panel.querySelector('.reader-back');
      const tools = element.querySelector('.original-toolbar');
      const notice = element.querySelector('.original-notice');
      const reserved =
        (tabs?.getBoundingClientRect().height ?? 0) +
        (back?.getBoundingClientRect().height ?? 0) +
        outerHeight(tools) +
        outerHeight(notice) +
        parseFloat(getComputedStyle(panel).paddingBottom) +
        readerGap();
      const height =
        scrollToViewer || focused
          ? panel.clientHeight - reserved
          : panel.clientHeight -
            Math.max(
              0,
              content.getBoundingClientRect().top -
                panel.getBoundingClientRect().top +
                panel.scrollTop,
            ) -
            parseFloat(getComputedStyle(panel).paddingBottom);
      const nextHeight = `${Math.max(panel.clientWidth < 600 ? 240 : 360, height)}px`;
      if (
        element.style.getPropertyValue('--original-view-height') !== nextHeight
      )
        element.style.setProperty('--original-view-height', nextHeight);
      if (
        lastWidth !== panel.clientWidth ||
        lastHeight !== panel.clientHeight
      ) {
        lastWidth = panel.clientWidth;
        lastHeight = panel.clientHeight;
        cancelAnimationFrame(resizeFrame);
        resizeFrame = requestAnimationFrame(align);
      }
    };
    const observer = new ResizeObserver(() => {
      cancelAnimationFrame(measureFrame);
      measureFrame = requestAnimationFrame(measure);
    });
    observer.observe(panel);
    observer.observe(element);
    measure();
    const id = requestAnimationFrame(() => {
      align();
      measure();
    });
    return () => {
      observer.disconnect();
      cancelAnimationFrame(id);
      cancelAnimationFrame(resizeFrame);
      cancelAnimationFrame(measureFrame);
    };
  }, [scrollToViewer, focused]);

  const notice = webOriginal
    ? '此篇為官方網頁原文，已保存全文。'
    : resource.status === 'missing'
      ? '此篇尚無可用的原版 PDF，已顯示文字版。'
      : resource.status === 'unsupported'
        ? '此瀏覽器不支援內嵌 PDF，可另開 PDF 或閱讀文字版。'
        : resource.status === 'error'
          ? resource.reason
          : null;
  const retry = () => {
    setResource({ status: 'loading' });
    setMode('pdf');
    setAttempt((current) => current + 1);
  };

  return (
    <div ref={root} className="report-original" aria-label="原文閱讀器">
      <div className="original-toolbar">
        <div className="original-view-switch" aria-label="原文顯示方式">
          {!webOriginal && (
            <Button
              variant="ghost"
              aria-pressed={mode === 'pdf'}
              disabled={resource.status === 'unsupported'}
              onClick={() => {
                if (
                  resource.status === 'error' ||
                  resource.status === 'missing'
                )
                  retry();
                else setMode('pdf');
              }}
            >
              PDF
            </Button>
          )}
          <Button
            variant="ghost"
            aria-pressed={mode === 'text'}
            onClick={() => setMode('text')}
          >
            {webOriginal ? '網頁原文' : '文字'}
          </Button>
        </div>
        <div className="original-tools">
          <a
            className="reader-action-link"
            href={webOriginal ? textValue(report.source_url) : pdfUrl}
            target="_blank"
            rel="noopener noreferrer"
            aria-label={
              webOriginal ? '官方網頁（另開新分頁）' : '另開 PDF（另開新分頁）'
            }
          >
            <ExternalLink size={15} />
            {webOriginal ? '官方網頁' : '另開 PDF'}
          </a>
          <Button
            variant="outline"
            className="original-focus-toggle"
            aria-pressed={focused}
            onClick={onToggleFocus}
          >
            {focused ? <Minimize2 size={15} /> : <Maximize2 size={15} />}
            {focused ? '退出專注' : '專注閱讀'}
          </Button>
          <Button variant="ghost" onClick={onCopy}>
            <Copy size={15} />
            {copied ? '已複製全文' : '複製內文'}
          </Button>
        </div>
      </div>
      {notice && (
        <div
          className="original-notice"
          role={resource.status === 'error' ? 'alert' : 'note'}
        >
          <span>{notice}</span>
          <div>
            {!webOriginal && nativeSupported && (
              <Button variant="ghost" onClick={retry}>
                <RefreshCw size={14} />
                重試 PDF
              </Button>
            )}
            {Boolean(report.source_url) && (
              <a
                href={textValue(report.source_url)}
                target="_blank"
                rel="noopener noreferrer"
                aria-label="查看官方原文（另開新分頁）"
              >
                查看官方原文 ↗
              </a>
            )}
          </div>
        </div>
      )}
      <div ref={viewport} className="original-viewport">
        <div className="original-pdf-view" hidden={mode !== 'pdf'}>
          {resource.status === 'loading' && (
            <output className="original-loading">
              <span className="original-spinner" aria-hidden="true" />
              正在載入原版 PDF…
            </output>
          )}
          {resource.url && (
            <iframe
              key={resource.url}
              src={`${resource.url}#page=1&view=FitH&navpanes=0`}
              title={`原版 PDF：${cleanReportTitle(report.title)}`}
              className="original-pdf-frame"
            />
          )}
        </div>
        <section
          className="original-text-view reader-full-text"
          hidden={mode !== 'text'}
          // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- The text viewport must support keyboard scrolling.
          tabIndex={0}
          aria-label="研報原始文字"
        >
          {body.trim() ? (
            pages.map((page, index) => (
              <section key={index} className="original-text-page">
                {page.page !== null && (
                  <h3 className="original-page-label">第 {page.page} 頁</h3>
                )}
                {page.text.split(/(\r?\n[\t ]*\r?\n)/).map((block, i) =>
                  /^\s*$/.test(block) ? (
                    <span
                      key={i}
                      className="original-text-gap"
                      aria-hidden="true"
                    >
                      {block}
                    </span>
                  ) : isNumericText(block) ? (
                    <pre key={i} className="original-numeric-block">
                      {block}
                    </pre>
                  ) : (
                    <p key={i}>{block}</p>
                  ),
                )}
              </section>
            ))
          ) : (
            <p className="original-empty">
              尚無研報原文，請使用官方原文連結或重新取得附件。
            </p>
          )}
        </section>
      </div>
    </div>
  );
}
