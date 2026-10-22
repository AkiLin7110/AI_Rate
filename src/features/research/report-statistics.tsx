import {
  BarChart3,
  Check,
  ChevronDown,
  ChevronUp,
  Copy,
  TrendingUp,
} from 'lucide-react';
import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { RatesTableData } from '../../shared/types/dashboard-types';

export function RatesStatisticsTableWidget({
  tables,
}: {
  tables: RatesTableData[];
}) {
  const [selectedTableId, setSelectedTableId] = useState<string>(
    tables[0]?.id || '',
  );
  const [categoryFilter, setCategoryFilter] = useState<string>('ALL');
  const [viewMode, setViewMode] = useState<'table' | 'chart'>('table');
  const [copiedTable, setCopiedTable] = useState<boolean>(false);
  const [isExpanded, setIsExpanded] = useState<boolean>(true);

  useEffect(() => {
    if (tables.length > 0 && !tables.some((t) => t.id === selectedTableId)) {
      queueMicrotask(() => {
        setSelectedTableId(tables[0].id);
      });
      queueMicrotask(() => {
        setCategoryFilter('ALL');
      });
      queueMicrotask(() => {
        setViewMode('table');
      });
    }
  }, [tables, selectedTableId]);

  const activeTable = useMemo(() => {
    return tables.find((t) => t.id === selectedTableId) || tables[0];
  }, [tables, selectedTableId]);

  const availableCategories = useMemo(() => {
    if (!activeTable?.rows) return [];
    const cats = new Set<string>();
    activeTable.rows.forEach((r) => {
      if (r.category) cats.add(String(r.category));
    });
    return Array.from(cats);
  }, [activeTable]);

  const filteredRows = useMemo(() => {
    if (!activeTable?.rows) return [];
    if (categoryFilter === 'ALL') return activeTable.rows;
    return activeTable.rows.filter((r) => r.category === categoryFilter);
  }, [activeTable, categoryFilter]);

  const hasChartData = useMemo(() => {
    return Boolean(
      activeTable?.chart_data && activeTable.chart_data.length > 0,
    );
  }, [activeTable]);

  const [copyError, setCopyError] = useState('');
  const handleCopyTable = useCallback(() => {
    if (!activeTable) return;
    const headerLine = activeTable.columns.map((c) => c.label).join('\t');
    const dataLines = filteredRows
      .map((row) =>
        activeTable.columns.map((col) => row[col.key] ?? '').join('\t'),
      )
      .join('\n');
    void navigator.clipboard
      .writeText(`${headerLine}\n${dataLines}`)
      .then(() => {
        setCopiedTable(true);
        setTimeout(() => setCopiedTable(false), 2000);
      })
      .catch(() => setCopyError('複製失敗，請檢查瀏覽器剪貼簿權限。'));
  }, [activeTable, filteredRows]);

  if (!activeTable) return null;

  return (
    <div className="mt-3 rounded-xl border border-cyan-300/80 bg-gradient-to-b from-cyan-50/40 via-white to-slate-50/60 p-3 shadow-2xs space-y-2.5">
      {copyError && (
        <output className="block text-sm text-red-700">{copyError}</output>
      )}
      {/* 標頭列：表格標題、多表格切換、檢視模式與複製 */}
      <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-cyan-100">
        <div className="flex items-center gap-2 flex-wrap">
          {tables.length > 1 ? (
            <div className="flex items-center rounded-lg bg-cyan-100/70 p-0.5 border border-cyan-200">
              {tables.map((tbl) => (
                <button
                  key={tbl.id}
                  type="button"
                  onClick={() => {
                    setSelectedTableId(tbl.id);
                    setCategoryFilter('ALL');
                    setViewMode('table');
                  }}
                  className={`px-2.5 py-1 text-[11px] font-bold rounded-md transition-all cursor-pointer ${
                    activeTable.id === tbl.id
                      ? 'bg-cyan-700 text-white shadow-xs'
                      : 'text-cyan-900 hover:bg-white/60'
                  }`}
                >
                  {tbl.type === 'rates_statistics'
                    ? '📊 美債利率/利差統計'
                    : '🏛️ 10Y 美債標售統計'}
                </button>
              ))}
            </div>
          ) : (
            <div className="flex items-center gap-1.5 text-cyan-950 font-bold text-xs">
              <span className="flex items-center justify-center p-1 rounded-md bg-cyan-600 text-white shadow-2xs">
                <BarChart3 className="size-3.5" />
              </span>
              <span>{activeTable.title}</span>
            </div>
          )}
          {activeTable.subtitle && (
            <span className="text-[10px] text-slate-500 hidden sm:inline-block font-mono">
              ({activeTable.subtitle})
            </span>
          )}
        </div>

        <div className="flex items-center gap-1.5">
          {hasChartData && (
            <div className="flex items-center rounded-lg bg-slate-100 p-0.5 border border-slate-200">
              <button
                type="button"
                onClick={() => setViewMode('table')}
                className={`px-2 py-0.5 text-[10px] font-bold rounded cursor-pointer transition-all ${
                  viewMode === 'table'
                    ? 'bg-white text-cyan-800 shadow-2xs font-bold'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                表格檢視
              </button>
              <button
                type="button"
                onClick={() => setViewMode('chart')}
                className={`px-2 py-0.5 text-[10px] font-bold rounded cursor-pointer transition-all ${
                  viewMode === 'chart'
                    ? 'bg-cyan-700 text-white shadow-2xs font-bold'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                📈 殖利率曲線
              </button>
            </div>
          )}

          <button
            type="button"
            onClick={handleCopyTable}
            className="flex items-center gap-1 text-[10px] font-medium text-slate-600 hover:text-cyan-700 bg-white hover:bg-cyan-50 border border-slate-200 hover:border-cyan-300 px-2 py-1 rounded-md shadow-2xs cursor-pointer transition-all"
            title="複製此表格至剪貼簿 (TSV 格式，可直接貼入 Excel / Bloomberg)"
          >
            {copiedTable ? (
              <Check className="size-3 text-emerald-600" />
            ) : (
              <Copy className="size-3" />
            )}
            <span>{copiedTable ? '已複製 Excel' : '複製表格'}</span>
          </button>

          <button
            type="button"
            onClick={() => setIsExpanded(!isExpanded)}
            className="text-slate-400 hover:text-slate-700 p-1 rounded hover:bg-slate-100 cursor-pointer"
            title={isExpanded ? '收合表格' : '展開表格'}
          >
            {isExpanded ? (
              <ChevronUp className="size-3.5" />
            ) : (
              <ChevronDown className="size-3.5" />
            )}
          </button>
        </div>
      </div>

      {isExpanded && (
        <>
          {/* 類別篩選標籤 (Yields %, Curves bp, TIPS B/E) */}
          {availableCategories.length > 1 && viewMode === 'table' && (
            <div className="flex items-center gap-1.5 flex-wrap">
              <span className="text-[10px] font-bold text-slate-500 mr-1">
                類別切換:
              </span>
              <button
                type="button"
                onClick={() => setCategoryFilter('ALL')}
                className={`px-2 py-0.5 rounded text-[10px] font-bold transition-all cursor-pointer ${
                  categoryFilter === 'ALL'
                    ? 'bg-slate-800 text-white shadow-2xs'
                    : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
                }`}
              >
                全部 ({activeTable.rows.length})
              </button>
              {availableCategories.map((cat) => (
                <button
                  key={cat}
                  type="button"
                  onClick={() => setCategoryFilter(cat)}
                  className={`px-2 py-0.5 rounded text-[10px] font-bold transition-all cursor-pointer ${
                    categoryFilter === cat
                      ? cat.includes('Yields')
                        ? 'bg-sky-700 text-white shadow-2xs'
                        : cat.includes('Curves')
                          ? 'bg-purple-700 text-white shadow-2xs'
                          : 'bg-amber-700 text-white shadow-2xs'
                      : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
                  }`}
                >
                  {cat === 'Yields (%)'
                    ? '📈 公債殖利率 (%)'
                    : cat === 'Curves (bp)'
                      ? '📐 曲線利差 (bp)'
                      : '🛡️ TIPS 實質通膨 (bp)'}
                </button>
              ))}
            </div>
          )}

          {/* 1. 表格檢視模式 */}
          {viewMode === 'table' && (
            <div className="overflow-x-auto rounded-lg border border-slate-200/90 bg-white shadow-2xs max-h-72">
              <table className="min-w-full divide-y divide-slate-200 text-[11px] text-left">
                <thead className="bg-slate-50/90 sticky top-0 z-10">
                  <tr>
                    {activeTable.columns.map((col) => (
                      <th
                        key={col.key}
                        className={`px-2.5 py-1.5 text-[10px] font-bold text-slate-600 uppercase tracking-wider ${
                          col.type === 'number' ||
                          col.type === 'change' ||
                          col.type === 'percentile'
                            ? 'text-right'
                            : 'text-left'
                        }`}
                      >
                        {col.label}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 bg-white font-mono">
                  {filteredRows.map((row, rIdx) => (
                    <tr
                      key={rIdx}
                      className="hover:bg-cyan-50/40 transition-colors"
                    >
                      {activeTable.columns.map((col) => {
                        const val = row[col.key];
                        if (col.key === 'tenor') {
                          const isYield = row.category === 'Yields (%)';
                          const isCurve = row.category === 'Curves (bp)';
                          const isTips = row.category === 'TIPS B/E (bp)';
                          return (
                            <td
                              key={col.key}
                              className="px-2.5 py-1 whitespace-nowrap font-bold"
                            >
                              <span
                                className={`px-1.5 py-0.5 rounded text-[10px] font-bold border ${
                                  isYield
                                    ? 'bg-sky-50 text-sky-800 border-sky-200'
                                    : isCurve
                                      ? 'bg-purple-50 text-purple-800 border-purple-200'
                                      : isTips
                                        ? 'bg-amber-50 text-amber-800 border-amber-200'
                                        : 'bg-slate-100 text-slate-800 border-slate-200'
                                }`}
                              >
                                {val}
                              </span>
                            </td>
                          );
                        }
                        if (col.key === 'category') {
                          return (
                            <td
                              key={col.key}
                              className="px-2.5 py-1 whitespace-nowrap text-[10px]"
                            >
                              <span className="text-slate-500 font-sans">
                                {val}
                              </span>
                            </td>
                          );
                        }
                        if (col.key === 'close' || col.key === 'yield') {
                          return (
                            <td
                              key={col.key}
                              className="px-2.5 py-1 whitespace-nowrap text-right font-bold text-slate-900"
                            >
                              {val}
                            </td>
                          );
                        }
                        if (
                          col.type === 'change' ||
                          col.key === 'd1' ||
                          col.key === 'wtd' ||
                          col.key === 'qtd' ||
                          col.key === 'ytd' ||
                          col.key === 'tail'
                        ) {
                          const num = parseFloat(String(val ?? ''));
                          const isPos = !isNaN(num) && num > 0;
                          const isNeg = !isNaN(num) && num < 0;
                          return (
                            <td
                              key={col.key}
                              className={`px-2.5 py-1 whitespace-nowrap text-right font-bold ${
                                isPos
                                  ? 'text-rose-600'
                                  : isNeg
                                    ? 'text-emerald-600'
                                    : 'text-slate-400'
                              }`}
                            >
                              {isPos ? `+${val}` : val}
                            </td>
                          );
                        }
                        if (col.type === 'percentile' || col.key === 'pctl3m') {
                          const num = parseInt(
                            String(val).replace('%', ''),
                            10,
                          );
                          const isHigh = !isNaN(num) && num >= 80;
                          const isLow = !isNaN(num) && num <= 20;
                          return (
                            <td
                              key={col.key}
                              className="px-2.5 py-1 whitespace-nowrap text-right font-bold"
                            >
                              <span
                                className={`px-1.5 py-0.5 rounded text-[10px] border ${
                                  isHigh
                                    ? 'bg-rose-100 text-rose-800 border-rose-300'
                                    : isLow
                                      ? 'bg-emerald-100 text-emerald-800 border-emerald-300'
                                      : 'bg-slate-100 text-slate-700 border-slate-200'
                                }`}
                              >
                                {val}
                              </span>
                            </td>
                          );
                        }
                        return (
                          <td
                            key={col.key}
                            className="px-2.5 py-1 whitespace-nowrap text-right text-slate-700"
                          >
                            {val ?? '-'}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {/* 2. 殖利率曲線圖檢視模式 */}
          {viewMode === 'chart' && activeTable.chart_data && (
            <div className="bg-white rounded-lg border border-slate-200 p-3 shadow-2xs space-y-2">
              <div className="flex items-center justify-between text-xs">
                <div className="font-bold text-slate-800 flex items-center gap-1.5">
                  <TrendingUp className="size-3.5 text-sky-600" />
                  <span>
                    美國公債殖利率曲線 (US Treasury Yield Curve: 4WK ~ 30Y)
                  </span>
                </div>
                <div className="flex items-center gap-3 text-[11px] font-medium">
                  <span className="flex items-center gap-1 text-sky-700">
                    <span className="inline-block w-3 h-1 bg-sky-600 rounded"></span>
                    最新收盤 (%)
                  </span>
                  <span className="flex items-center gap-1 text-slate-500">
                    <span className="inline-block w-3 h-0.5 border-t-2 border-dashed border-slate-400"></span>
                    3M 均值 (%)
                  </span>
                </div>
              </div>
              <div className="h-56 w-full pt-2">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart
                    data={activeTable.chart_data}
                    margin={{ top: 10, right: 15, left: -20, bottom: 5 }}
                  >
                    <CartesianGrid
                      strokeDasharray="3 3"
                      stroke="#f1f5f9"
                      vertical={false}
                    />
                    <XAxis
                      dataKey="tenor"
                      tick={{ fontSize: 11, fill: '#475569', fontWeight: 600 }}
                      tickLine={false}
                      axisLine={{ stroke: '#cbd5e1' }}
                    />
                    <YAxis
                      domain={['auto', 'auto']}
                      unit="%"
                      tick={{ fontSize: 10, fill: '#64748b' }}
                      tickLine={false}
                      axisLine={{ stroke: '#cbd5e1' }}
                    />
                    <Tooltip
                      content={({ active, payload, label }) => {
                        if (active && payload && payload.length) {
                          const d = payload[0].payload;
                          return (
                            <div className="bg-slate-900 text-white rounded-lg p-2 text-xs shadow-lg space-y-1 font-mono">
                              <div className="font-bold border-b border-slate-700 pb-1 flex justify-between gap-3 text-sky-300">
                                <span>天期: {label}</span>
                                <span>收盤: {d.close}%</span>
                              </div>
                              <div className="text-[11px] space-y-0.5 text-slate-300">
                                {d.avg3m != null && (
                                  <div>3M 均值: {d.avg3m}%</div>
                                )}
                                {d.low3m != null && d.high3m != null && (
                                  <div>
                                    3M 區間: {d.low3m}% ~ {d.high3m}%
                                  </div>
                                )}
                                {d.d1 != null && (
                                  <div
                                    className={
                                      d.d1 > 0
                                        ? 'text-rose-400'
                                        : d.d1 < 0
                                          ? 'text-emerald-400'
                                          : 'text-slate-400'
                                    }
                                  >
                                    1D 變動: {d.d1 > 0 ? `+${d.d1}` : d.d1} bp
                                  </div>
                                )}
                              </div>
                            </div>
                          );
                        }
                        return null;
                      }}
                    />
                    <Line
                      type="monotone"
                      dataKey="close"
                      stroke="#0284c7"
                      strokeWidth={2.5}
                      dot={{
                        r: 4,
                        fill: '#0284c7',
                        strokeWidth: 1,
                        stroke: '#ffffff',
                      }}
                      activeDot={{ r: 6, fill: '#0369a1' }}
                      name="收盤殖利率 (%)"
                    />
                    <Line
                      type="monotone"
                      dataKey="avg3m"
                      stroke="#94a3b8"
                      strokeWidth={1.5}
                      strokeDasharray="4 4"
                      dot={{ r: 2.5, fill: '#94a3b8' }}
                      name="3M 平均 (%)"
                    />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
}
