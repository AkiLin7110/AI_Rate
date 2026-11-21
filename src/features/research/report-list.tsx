import { useState } from 'react';
import { BookOpenText, Search, SlidersHorizontal } from 'lucide-react';
import { Button } from '@/shared/ui/button-control';
import { Checkbox } from '@/shared/ui/checkbox-control';
import { Input } from '@/shared/ui/input-control';
import { API } from '@/shared/api-client';
import { reportFrequency, textValue } from '@/shared/dashboard-helpers';
import { cleanReportTitle, ReaderMenu, reportSource } from './report-reader';
import { REPORT_ASSETS, officialLabels } from './report-classification';

type Tier = 'ALL' | 'DAILY' | 'WEEKLY' | 'DEEP_DIVE';
export function ReportList({
  reports,
  total,
  selectedId,
  onOpen,
  filters,
  selection,
  onDelete,
  onClearAll,
  clearing,
}: {
  reports: Record<string, unknown>[];
  total: number;
  selectedId: string;
  onOpen: (id: string) => void;
  filters: {
    query: string;
    onQuery: (query: string) => void;
    tier: Tier;
    onTier: (tier: Tier) => void;
    assets: string[];
    sources: string[];
    onAsset: (value: string) => void;
    onSource: (value: string) => void;
    officialAssets: string[];
    officialTypes: string[];
    officialAssetOptions: string[];
    officialTypeOptions: string[];
    onOfficialAsset: (value: string) => void;
    onOfficialType: (value: string) => void;
  };
  selection: {
    ids: Set<string>;
    all: boolean;
    onToggle: (id: string) => void;
    onAll: () => void;
    onClear: () => void;
    onDelete: () => void;
    deleting: boolean;
  };
  onClearAll: () => void;
  clearing: boolean;
  onDelete: (report: Record<string, unknown>) => void;
}) {
  const [filtersOpen, setFiltersOpen] = useState(false);
  const count =
    filters.assets.filter((value) => value !== 'ALL').length +
    filters.sources.filter((value) => value !== 'ALL').length +
    filters.officialAssets.filter((v) => v !== 'ALL').length +
    filters.officialTypes.filter((v) => v !== 'ALL').length;
  return (
    <>
      <div className="reader-list-tools">
        <div className="reader-list-title">
          <span className="flex items-center gap-2">
            <BookOpenText size={18} className="text-sky-700" />
            研報清單{' '}
            <span className="text-slate-500 font-normal">{reports.length}</span>
          </span>
          <ReaderMenu
            label="清單工具"
            compact
            actions={[
              {
                label: '匯出 Markdown',
                href: `${API}/reports/export?format=markdown`,
              },
              { label: '匯出 CSV', href: `${API}/reports/export?format=csv` },
              {
                label: clearing ? '清除中…' : '清除所有研報',
                onClick: onClearAll,
                disabled: clearing || total === 0,
                destructive: true,
              },
            ]}
          />
        </div>
        <div className="relative">
          <Search
            size={16}
            className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400"
          />
          <Input
            aria-label="搜尋研報"
            placeholder="搜尋標題、內文、標籤…"
            value={filters.query}
            onChange={(event) => filters.onQuery(event.target.value)}
            className="h-9 pl-9 text-sm"
          />
        </div>
        <div className="reader-list-types" aria-label="報告類型">
          {(
            [
              ['ALL', '全部'],
              ['DAILY', '日報'],
              ['WEEKLY', '週報'],
              ['DEEP_DIVE', '專題'],
            ] as [Tier, string][]
          ).map(([key, label]) => (
            <Button
              key={key}
              variant="outline"
              aria-pressed={filters.tier === key}
              onClick={() => filters.onTier(key)}
            >
              {label}
            </Button>
          ))}
        </div>
        <div className="reader-filter-toggle">
          <Button
            variant="ghost"
            aria-expanded={filtersOpen}
            aria-controls="report-advanced-filters"
            onClick={() => setFiltersOpen((open) => !open)}
          >
            <SlidersHorizontal size={15} />
            篩選{count > 0 && <span>（{count}）</span>}
          </Button>
          {count > 0 ? (
            <button
              type="button"
              className="text-sky-700 cursor-pointer"
              onClick={() => {
                filters.onAsset('ALL');
                filters.onSource('ALL');
                filters.onOfficialAsset('ALL');
                filters.onOfficialType('ALL');
              }}
            >
              清除篩選
            </button>
          ) : (
            <span className="text-slate-500">資產與券商</span>
          )}
        </div>
      </div>
      {filtersOpen && (
        <div id="report-advanced-filters" className="reader-filters">
          {[
            {
              label: '資產類別（可複選）',
              values: filters.assets,
              toggle: filters.onAsset,
              options: [
                ['ALL', '全部資產'],
                ...REPORT_ASSETS.map(([key, , label]) => [key, label]),
              ],
            },
            {
              label: '券商來源（可複選）',
              values: filters.sources,
              toggle: filters.onSource,
              options: [
                ['ALL', `全部來源 (${total})`],
                ['BARCLAYS', 'Barclays Live'],
                ['HSBC', 'HSBC Research'],
                ['JPM', 'J.P. Morgan'],
                ['MS', 'Morgan Stanley'],
                ['NOMURA', 'Nomura'],
                ['ANZ', 'ANZ Research'],
                ['BOFA', 'BofA'],
                ['CITI', 'Citi'],
                ['BNP', 'BNP Paribas'],
                ['SC', '渣打'],
                ['COMMENTARY', '即時短評'],
              ],
            },
            ...(filters.officialAssetOptions.length
              ? [
                  {
                    label: '官方 Asset Class（可複選）',
                    values: filters.officialAssets,
                    toggle: filters.onOfficialAsset,
                    options: [
                      ['ALL', '全部官方資產'],
                      ...filters.officialAssetOptions.map((v) => [v, v]),
                    ],
                  },
                ]
              : []),
            ...(filters.officialTypeOptions.length
              ? [
                  {
                    label: 'Publication Type（可複選）',
                    values: filters.officialTypes,
                    toggle: filters.onOfficialType,
                    options: [
                      ['ALL', '全部出版類型'],
                      ...filters.officialTypeOptions.map((v) => [v, v]),
                    ],
                  },
                ]
              : []),
          ].map((group) => (
            <fieldset key={group.label}>
              <legend>{group.label}</legend>
              <div className="reader-filter-options">
                {group.options.map(([key, label]) => (
                  <Button
                    key={key}
                    variant="outline"
                    aria-pressed={group.values.includes(key)}
                    onClick={() => group.toggle(key)}
                  >
                    {label}
                  </Button>
                ))}
              </div>
            </fieldset>
          ))}
        </div>
      )}
      <div className="reader-batch">
        <label htmlFor="reader-select-all">
          <Checkbox
            id="reader-select-all"
            checked={selection.all}
            onCheckedChange={selection.onAll}
            aria-label="全選目前篩選研報"
          />
          全選清單
        </label>
        {selection.ids.size > 0 && (
          <div className="flex items-center gap-2 flex-wrap">
            <span>已選 {selection.ids.size} 篇</span>
            <Button
              variant="destructive"
              disabled={selection.deleting}
              onClick={selection.onDelete}
            >
              {selection.deleting ? '刪除中…' : '刪除選取'}
            </Button>
            <Button variant="ghost" onClick={selection.onClear}>
              取消
            </Button>
          </div>
        )}
      </div>
      <div className="reader-list-scroll">
        {reports.length === 0 && (
          <div className="p-8 text-sm text-slate-500 text-center">
            無符合條件之研報
          </div>
        )}
        {reports.map((report) => {
          const id = String(report.id);
          const title = cleanReportTitle(report.title);
          return (
            <article
              key={id}
              className="reader-report-row"
              data-selected={id === selectedId}
            >
              <Checkbox
                className="reader-row-control reader-row-checkbox"
                checked={selection.ids.has(id)}
                onCheckedChange={() => selection.onToggle(id)}
                aria-label={`勾選研報 ${title}`}
              />
              <h3 className="reader-row-title">
                <button
                  type="button"
                  aria-current={id === selectedId ? 'true' : undefined}
                  onClick={() => onOpen(id)}
                  title={title}
                >
                  {title}
                </button>
              </h3>
              <div className="reader-row-control reader-row-menu">
                <ReaderMenu
                  label={`研報操作：${title}`}
                  compact
                  actions={[
                    {
                      label: '刪除此篇研報',
                      destructive: true,
                      onClick: () => onDelete(report),
                    },
                  ]}
                />
              </div>
              <div className="reader-row-foot">
                <span>{reportSource(report).label}</span>
                <span>
                  {textValue(
                    report.published_date,
                    textValue(report.report_date),
                  )}
                </span>
                <span>{reportFrequency(report)}</span>
                {officialLabels(report, 'source_asset_classes').map((v) => (
                  <span key={'asset-' + v}>{v}</span>
                ))}
                {officialLabels(report, 'source_publication_types').map((v) => (
                  <span key={'type-' + v}>{v}</span>
                ))}
                {Boolean(report.parent_report_id) && <span>關聯專題</span>}
                {(typeof report.pdf_available === 'boolean'
                  ? report.pdf_available
                  : Number(report.pdf_size) > 0) && <span>PDF</span>}
              </div>
            </article>
          );
        })}
      </div>
    </>
  );
}
