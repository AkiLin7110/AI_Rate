import { apiRequest } from '@/shared/api-client';
import { textValue } from '@/shared/dashboard-helpers';
import { useCallback, useEffect, useState, type SyntheticEvent } from 'react';
import { button, input, Panel, Source } from '../../shared/workspace-helpers';
import { Today } from '../workspace/today-updates';
import type {
  ManualLeg,
  RecordData,
  Workspace,
} from '../workspace/workspace-types';

const recordFields: Record<string, Array<[string, string]>> = {
  positions: [
    ['external_position_id', '外部部位編號'],
    ['book', '交易簿'],
    ['country', '國家代碼'],
    ['currency', '幣別'],
    ['ticker', '商品名稱／代碼'],
    ['asset_class', '商品類別（bond／irs／future／fx_swap）'],
    ['tenor_bucket', '天期'],
    ['trade_date', '交易日期'],
    ['direction', '方向（1／-1）'],
    ['quantity', '數量'],
    ['notional', '名目本金'],
    ['entry_price', '成交價格／利率'],
    ['combo_notes', '部位紀錄'],
  ],
  trades: [
    ['title', '交易名稱'],
    ['country', '國家代碼'],
    ['asset_class', '商品類別'],
    ['tenor', '天期'],
    ['market_pricing', '人工記錄的市場觀察'],
    ['view_difference', '交易假說'],
    ['catalyst', '催化事件'],
    ['rationale', '交易理由'],
    ['invalidation', '失效條件'],
    ['holding_period', '持有期間'],
    ['liquidity_exit', '退出計畫'],
  ],
  review: [
    ['review_date', '複盤日期'],
    ['pnl_attribution', '人工 P&L 歸因'],
    ['judgment', '判斷與市場反應'],
    ['execution', '執行與部位管理'],
    ['learning', '學習'],
    ['tomorrow_plan', '明日計畫'],
  ],
};

const taipeiToday = () =>
  new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Asia/Taipei',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).format(new Date());

function DailyCheckinCalendar({
  rows,
  selectedDate,
  onSelect,
}: {
  rows: RecordData[];
  selectedDate: string;
  onSelect: (date: string) => void;
}) {
  const today = taipeiToday();
  const initialDate = /^\d{4}-\d{2}-\d{2}$/.test(selectedDate)
    ? selectedDate
    : today;
  const [visibleMonth, setVisibleMonth] = useState(initialDate.slice(0, 7));

  const [year, month] = visibleMonth.split('-').map(Number);
  const firstDay = new Date(year, month - 1, 1);
  const leadingDays = (firstDay.getDay() + 6) % 7;
  const daysInMonth = new Date(year, month, 0).getDate();
  const totalCells = Math.ceil((leadingDays + daysInMonth) / 7) * 7;
  const reviewByDate = new Map(
    rows.map((row) => [String(row.review_date), row]),
  );

  const moveMonth = (offset: number) => {
    const next = new Date(year, month - 1 + offset, 1);
    setVisibleMonth(
      `${next.getFullYear()}-${String(next.getMonth() + 1).padStart(2, '0')}`,
    );
  };

  const monthDays = Array.from({ length: daysInMonth }, (_, index) => {
    const day = index + 1;
    const date = `${year}-${String(month).padStart(2, '0')}-${String(day).padStart(2, '0')}`;
    const row = reviewByDate.get(date);
    const morning = Boolean(row?.morning_checkin_at);
    const evening = Boolean(row?.evening_checkout_at);
    const dayOfWeek = new Date(year, month - 1, day).getDay();
    const weekend = dayOfWeek === 0 || dayOfWeek === 6;
    const future = date > today;
    const status =
      morning && evening
        ? 'complete'
        : morning || evening
          ? 'partial'
          : future
            ? 'upcoming'
            : weekend
              ? 'weekend'
              : 'missed';
    return { date, day, morning, evening, status };
  });
  const completed = monthDays.filter((day) => day.status === 'complete').length;
  const partial = monthDays.filter((day) => day.status === 'partial').length;
  const missed = monthDays.filter((day) => day.status === 'missed').length;
  const statusStyle: Record<string, string> = {
    complete: 'border-emerald-300 bg-emerald-50 text-emerald-950',
    partial: 'border-amber-300 bg-amber-50 text-amber-950',
    missed: 'border-rose-200 bg-rose-50/70 text-rose-900',
    weekend: 'border-slate-100 bg-slate-50 text-slate-400',
    upcoming: 'border-slate-100 bg-white text-slate-400',
  };
  const statusLabel: Record<string, string> = {
    complete: '完成',
    partial: '部分',
    missed: '未打卡',
    weekend: '休市',
    upcoming: '尚未到',
  };

  return (
    <section className="mb-5 overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 bg-slate-50/70 px-4 py-3">
        <div>
          <h3 className="font-semibold text-slate-900">每日打卡盤</h3>
          <p className="mt-0.5 text-xs text-slate-500">
            綠色為盤前、盤後均完成；點選日期可載入當日複盤。
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            className="grid size-9 place-items-center rounded-lg border border-slate-200 bg-white text-lg text-slate-600 hover:border-cyan-300 hover:bg-cyan-50"
            aria-label="上一個月"
            onClick={() => moveMonth(-1)}
          >
            ‹
          </button>
          <span className="min-w-24 text-center text-sm font-semibold text-slate-800">
            {year} 年 {month} 月
          </span>
          <button
            type="button"
            className="grid size-9 place-items-center rounded-lg border border-slate-200 bg-white text-lg text-slate-600 hover:border-cyan-300 hover:bg-cyan-50"
            aria-label="下一個月"
            onClick={() => moveMonth(1)}
          >
            ›
          </button>
          {visibleMonth !== today.slice(0, 7) && (
            <button
              type="button"
              className="h-9 rounded-lg border border-cyan-200 bg-cyan-50 px-3 text-xs font-semibold text-cyan-800 hover:bg-cyan-100"
              onClick={() => setVisibleMonth(today.slice(0, 7))}
            >
              回到本月
            </button>
          )}
        </div>
      </div>

      <div className="p-3 sm:p-4">
        <div className="mb-2 grid grid-cols-7 gap-1 text-center text-[11px] font-semibold text-slate-400 sm:gap-2">
          {['一', '二', '三', '四', '五', '六', '日'].map((day) => (
            <span key={day}>{day}</span>
          ))}
        </div>
        <div className="grid grid-cols-7 gap-1 sm:gap-2">
          {Array.from({ length: totalCells }, (_, cellIndex) => {
            const dayIndex = cellIndex - leadingDays;
            if (dayIndex < 0 || dayIndex >= monthDays.length) {
              return (
                <span
                  key={`empty-${cellIndex}`}
                  className="min-h-16 sm:min-h-20"
                />
              );
            }
            const day = monthDays[dayIndex];
            const selected = day.date === selectedDate;
            const isToday = day.date === today;
            return (
              <button
                key={day.date}
                type="button"
                aria-pressed={selected}
                aria-label={`${day.date}，${statusLabel[day.status]}，盤前${day.morning ? '已' : '未'}打卡，盤後${day.evening ? '已' : '未'}打卡`}
                title={`${day.date} · ${statusLabel[day.status]}`}
                onClick={() => onSelect(day.date)}
                className={`relative min-h-16 rounded-xl border p-1.5 text-left transition hover:-translate-y-0.5 hover:shadow-sm sm:min-h-20 sm:p-2 ${statusStyle[day.status]} ${selected ? 'ring-2 ring-cyan-500 ring-offset-1' : ''}`}
              >
                <span
                  className={`inline-grid size-6 place-items-center rounded-full text-xs font-semibold ${isToday ? 'bg-cyan-700 text-white' : ''}`}
                >
                  {day.day}
                </span>
                <span className="mt-1 hidden text-[10px] font-semibold sm:block">
                  {statusLabel[day.status]}
                </span>
                <span className="absolute bottom-1.5 left-1.5 flex gap-1 sm:bottom-2 sm:left-2">
                  <span
                    className={`size-1.5 rounded-full ${day.morning ? 'bg-emerald-600' : 'bg-slate-300'}`}
                  />
                  <span
                    className={`size-1.5 rounded-full ${day.evening ? 'bg-emerald-600' : 'bg-slate-300'}`}
                  />
                </span>
              </button>
            );
          })}
        </div>

        <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-3 text-xs">
          <div className="flex flex-wrap gap-x-4 gap-y-2 text-slate-600">
            <span>
              <i className="mr-1.5 inline-block size-2 rounded-full bg-emerald-500" />
              完成 {completed} 天
            </span>
            <span>
              <i className="mr-1.5 inline-block size-2 rounded-full bg-amber-400" />
              部分 {partial} 天
            </span>
            <span>
              <i className="mr-1.5 inline-block size-2 rounded-full bg-rose-400" />
              未打卡 {missed} 天
            </span>
          </div>
          <span className="text-slate-400">
            日期內兩個小點依序代表盤前／盤後
          </span>
        </div>
      </div>
    </section>
  );
}

export function ManualWorkspace({
  view,
  api,
  data,
  onReload,
  importedReportThemes = [],
  onReportThemesConsumed,
}: {
  view: string;
  api: string;
  data: Workspace | null;
  onReload: () => Promise<void>;
  importedReportThemes?: RecordData[];
  onReportThemesConsumed?: () => void;
}) {
  const path =
    view === 'positions'
      ? '/positions?status=all'
      : view === 'trades'
        ? '/trade-sheets'
        : '/daily-reviews';
  const [rows, setRows] = useState<RecordData[]>([]);
  const [form, setForm] = useState<RecordData>({});
  const [notice, setNotice] = useState('');
  const [loadError, setLoadError] = useState('');
  const [busy, setBusy] = useState(false);
  const [references, setReferences] = useState<string[]>([]);
  const [legs, setLegs] = useState<ManualLeg[]>([]);
  const [csv, setCsv] = useState('');
  const [importPreview, setImportPreview] = useState<{
    items?: RecordData[];
    errors?: string[];
    valid_count?: number;
    committed?: boolean;
  } | null>(null);
  const load = useCallback(async () => {
    try {
      const d = await apiRequest<{ items: RecordData[] }>(api, path);
      setRows(d.items);
      setLoadError('');
    } catch (e) {
      setRows([]);
      setLoadError(String(e));
    }
  }, [api, path]);
  useEffect(() => {
    queueMicrotask(() => {
      void load();
    });
  }, [load]);
  useEffect(() => {
    if (view !== 'trades' || !importedReportThemes.length) return;
    const themes = importedReportThemes;
    queueMicrotask(() => {
      setForm({
        title: themes.map((theme) => theme.title || '未命名主題').join(' / '),
        country: themes[0].country || 'US',
        asset_class: themes[0].asset_class || 'bond',
        rationale: themes
          .map((theme) => `[${theme.country || 'US'}] ${theme.driver || ''}`)
          .join('\n'),
        market_pricing: themes
          .map((theme) => theme.recommended_expression || '')
          .join('\n'),
        catalyst: themes
          .map((theme) => theme.risk_catalyst || '')
          .filter(Boolean)
          .join('\n'),
        holding_period: themes[0].horizon || '',
        source_theme_ids: themes.flatMap((theme) =>
          theme.id ? [theme.id] : [],
        ),
        source_theme_titles: themes.flatMap((theme) =>
          theme.title ? [theme.title] : [],
        ),
      });
    });
    queueMicrotask(() => {
      setNotice(
        `已帶入 ${themes.length} 個研報主題，請檢視並補上人工交易假說。`,
      );
    });
    onReportThemesConsumed?.();
  }, [view, importedReportThemes, onReportThemesConsumed]);
  const reset = () => {
    setForm({});
    setReferences([]);
    setLegs([]);
    setNotice('');
  };
  const edit = (r: RecordData) => {
    setForm(r);
    setReferences(r.reference_ids || []);
    setLegs(r.manual_legs || []);
    setNotice('正在編輯人工紀錄');
  };
  const selectReviewDate = (reviewDate: string) => {
    const existing = rows.find((row) => row.review_date === reviewDate);
    if (existing) {
      edit(existing);
      setNotice(`已載入 ${reviewDate} 的複盤紀錄`);
      return;
    }
    setForm({ review_date: reviewDate });
    setReferences([]);
    setLegs([]);
    setNotice(`已選擇 ${reviewDate}，當日尚無打卡紀錄`);
  };
  const save = async (e: SyntheticEvent<HTMLFormElement>) => {
    e.preventDefault();
    setBusy(true);
    try {
      const target =
        view === 'positions'
          ? '/positions'
          : view === 'trades'
            ? '/trade-sheets'
            : '/daily-reviews';
      await apiRequest(
        api,
        view === 'positions' && form.id
          ? `/positions/${encodeURIComponent(form.id)}`
          : target,
        {
          ...form,
          reference_ids: references,
          manual_legs: legs,
          input_mode: 'manual_record',
        },
        view === 'positions' && form.id ? 'PATCH' : 'POST',
      );
      await load();
      await onReload();
      reset();
      setNotice('人工紀錄已保存；未產生行情估值。');
    } catch (e) {
      setNotice(String(e));
    } finally {
      setBusy(false);
    }
  };
  const checkin = async (action: string) => {
    setBusy(true);
    try {
      await apiRequest(api, '/daily-reviews', {
        review_date:
          form.review_date ||
          new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Taipei' }),
        check_action: action,
      });
      await load();
      setNotice(action === 'morning' ? '盤前打卡完成' : '盤後打卡完成');
    } catch (e) {
      setNotice(String(e));
    } finally {
      setBusy(false);
    }
  };
  const close = async (r: RecordData) => {
    try {
      await apiRequest(
        api,
        `/positions/${encodeURIComponent(r.id || '')}`,
        { status: 'closed' },
        'PATCH',
      );
      await load();
      setNotice('部位已關閉；未生成損益。');
    } catch (e) {
      setNotice(String(e));
    }
  };
  const importCsv = async (commit = false) => {
    setBusy(true);
    try {
      const r = await apiRequest<{
        items?: RecordData[];
        errors?: string[];
        valid_count?: number;
        committed?: boolean;
      }>(api, '/positions/import', {
        csv_text: csv,
        commit,
      });
      setImportPreview(r);
      if (commit) {
        await load();
        setNotice('CSV 人工部位已匯入。');
      }
    } catch (e) {
      setNotice(String(e));
    } finally {
      setBusy(false);
    }
  };
  const convert = async (r: RecordData) => {
    setBusy(true);
    try {
      const result = await apiRequest<{ items: RecordData[] }>(
        api,
        `/trade-sheets/${encodeURIComponent(r.id || '')}/positions`,
        {},
      );
      setNotice(
        `已按 ${result.items.length} 腿建立人工部位，可至目前部位查看。`,
      );
    } catch (e) {
      setNotice(String(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="space-y-5">
      <Panel
        title={
          view === 'positions'
            ? '目前部位'
            : view === 'trades'
              ? 'Trade Sheet'
              : '每日複盤'
        }
      >
        <p className="mb-3 text-sm text-slate-600">
          人工紀錄標示「使用者輸入」；舊紀錄保留並標示待確認。行情尚未核實，P&L、即時
          DV01、估值及情境風險不可計算。
        </p>
        {loadError && (
          <p role="alert" className="text-red-700">
            此紀錄介面讀取失敗：{loadError}
          </p>
        )}
        {notice && (
          <output className="block mb-3 whitespace-pre-wrap rounded border p-3 text-sm">
            {notice}
          </output>
        )}
        {view === 'review' && (
          <DailyCheckinCalendar
            rows={rows}
            selectedDate={String(form.review_date || '')}
            onSelect={selectReviewDate}
          />
        )}
        <form onSubmit={save} className="space-y-4">
          <div className="grid gap-3 md:grid-cols-2">
            {recordFields[view].map(([k, label]) => (
              <label key={k} className="block text-sm">
                {label}
                {[
                  'view_difference',
                  'rationale',
                  'judgment',
                  'execution',
                  'learning',
                  'tomorrow_plan',
                  'pnl_attribution',
                  'combo_notes',
                ].includes(k) ? (
                  <textarea
                    className={input}
                    value={
                      typeof form[k] === 'number'
                        ? form[k]
                        : textValue(form[k] ?? '')
                    }
                    onChange={(e) => setForm({ ...form, [k]: e.target.value })}
                  />
                ) : (
                  <input
                    className={input}
                    type={k.endsWith('date') ? 'date' : 'text'}
                    required={[
                      'book',
                      'country',
                      'ticker',
                      'asset_class',
                      'title',
                      'review_date',
                      'entry_price',
                    ].includes(k)}
                    value={
                      typeof form[k] === 'number'
                        ? form[k]
                        : textValue(form[k] ?? '')
                    }
                    onChange={(e) => setForm({ ...form, [k]: e.target.value })}
                  />
                )}
              </label>
            ))}
          </div>
          {view !== 'positions' && (
            <label className="block text-sm">
              引用已核實觀測（可多選）
              <select
                multiple
                aria-label="引用已核實觀測"
                className={`${input} h-28`}
                value={references}
                onChange={(e) =>
                  setReferences(
                    Array.from(e.target.selectedOptions).map((o) => o.value),
                  )
                }
              >
                {(data?.series || [])
                  .filter((s) => s.latest.status === 'verified')
                  .map((s) => (
                    <option key={s.latest.id} value={s.latest.id}>
                      {s.country} · {s.label} · {s.latest.period} ·{' '}
                      {s.latest.value} {s.latest.unit}
                    </option>
                  ))}
              </select>
            </label>
          )}
          {view === 'trades' && (
            <div className="rounded border p-3">
              <h3 className="mb-2 text-sm font-semibold">多腿人工參數</h3>
              {legs.map((leg, i) => (
                <div
                  key={i}
                  className="mb-3 grid gap-2 rounded border p-2 sm:grid-cols-3"
                >
                  {[
                    ['country', '國家'],
                    ['asset_class', '商品類別'],
                    ['ticker', '商品代碼'],
                    ['currency', '幣別'],
                    ['tenor', '天期'],
                    ['direction', '方向'],
                    ['notional', '本金'],
                    ['quantity', '數量'],
                    ['entry_price', '成交價格'],
                  ].map(([k, label]) => (
                    <label key={k} className="text-xs">
                      第{i + 1}腿 {label}
                      <input
                        className={input}
                        value={leg[k] ?? ''}
                        onChange={(e) =>
                          setLegs(
                            legs.map((l, j) =>
                              j === i ? { ...l, [k]: e.target.value } : l,
                            ),
                          )
                        }
                      />
                    </label>
                  ))}
                  <button
                    type="button"
                    className={button}
                    onClick={() => setLegs(legs.filter((_, j) => i !== j))}
                  >
                    移除此腿
                  </button>
                </div>
              ))}
              <button
                type="button"
                className={button}
                onClick={() => setLegs([...legs, {}])}
              >
                新增交易腿
              </button>
            </div>
          )}
          <div className="flex flex-wrap gap-2">
            <button className={button} disabled={busy} type="submit">
              保存人工紀錄
            </button>
            <button className={button} type="button" onClick={reset}>
              新增／清空表單
            </button>
            {view === 'review' && (
              <>
                <button
                  className={button}
                  type="button"
                  disabled={busy}
                  onClick={() => void checkin('morning')}
                >
                  盤前打卡
                </button>
                <button
                  className={button}
                  type="button"
                  disabled={busy}
                  onClick={() => void checkin('evening')}
                >
                  盤後打卡
                </button>
              </>
            )}
          </div>
        </form>
      </Panel>
      {view === 'positions' && (
        <Panel title="CSV 匯入">
          <p className="mb-2 text-xs">
            使用
            external_position_id、book、country、currency、ticker、asset_class、entry_price、quantity、notional
            等欄位；先檢查再匯入。
          </p>
          <label className="text-sm">
            CSV 內容
            <textarea
              aria-label="CSV 內容"
              className={`${input} h-32`}
              value={csv}
              onChange={(e) => {
                setCsv(e.target.value);
                setImportPreview(null);
              }}
            />
          </label>
          <div className="mt-2 flex gap-2">
            <button
              className={button}
              disabled={busy || !csv}
              onClick={() => void importCsv()}
            >
              檢查 CSV
            </button>
            <button
              className={button}
              disabled={
                busy || !importPreview || !!importPreview.errors?.length
              }
              onClick={() => void importCsv(true)}
            >
              確認匯入
            </button>
          </div>
          {importPreview && (
            <pre className="mt-3 overflow-x-auto whitespace-pre-wrap text-xs">
              {JSON.stringify(
                {
                  valid:
                    importPreview.items?.length || importPreview.valid_count,
                  errors: importPreview.errors,
                  committed: importPreview.committed,
                },
                null,
                2,
              )}
            </pre>
          )}
        </Panel>
      )}
      <Panel title="已保存紀錄">
        <p className="mb-3 text-xs">{rows.length} 筆紀錄</p>
        {rows.map((r) => (
          <article key={r.id} className="mb-3 rounded-lg border p-3 text-sm">
            <div className="flex flex-wrap justify-between gap-2">
              <strong>
                {r.title || r.ticker || r.review_date} · {r.status || ''}
              </strong>
              <span className="text-xs text-slate-500">
                {r.record_source === 'user_input'
                  ? '使用者輸入'
                  : '舊紀錄／來源待確認'}
              </span>
            </div>
            <p className="my-2 text-xs">
              {r.country} {r.currency} {r.tenor_bucket || r.tenor} ·{' '}
              {r.trade_date || r.review_date || r.updated_at}
            </p>
            {view === 'positions' && (
              <p>
                數量 {r.quantity} · 本金 {r.notional} · 成交 {r.entry_price}
                （交易輸入）
              </p>
            )}
            {view === 'trades' && (
              <p className="whitespace-pre-wrap">
                {r.view_difference} · {r.rationale} ·{' '}
                {r.manual_legs?.length || 0} 腿
              </p>
            )}
            {view === 'review' && (
              <>
                <p className="whitespace-pre-wrap">判斷：{r.judgment}</p>
                <p className="whitespace-pre-wrap">明日：{r.tomorrow_plan}</p>
                <p className="text-xs">
                  盤前 {r.morning_checkin_at || '未打卡'} · 盤後{' '}
                  {r.evening_checkout_at || '未打卡'}
                </p>
              </>
            )}
            {!!r.reference_ids?.length && (
              <details className="mt-3 text-xs">
                <summary className="cursor-pointer">
                  引用資料（{r.reference_ids?.length} 筆）
                </summary>
                {r.reference_ids?.map((id: string) => {
                  const point = data?.series
                    .flatMap((s) => s.history)
                    .find((p) => p.id === id);
                  return point ? (
                    <div key={id} className="mt-2 rounded border p-2">
                      <p>
                        {point.country} · {point.label} · {point.period} ·{' '}
                        {point.value} {point.unit}
                      </p>
                      <p>
                        版本 {point.release_vintage} · 核對 {point.verified_at}{' '}
                        ·{' '}
                        {point.verification_kind === 'calculated'
                          ? '官方輸入／計算已驗算'
                          : '官方已核實'}
                      </p>
                      <Source url={point.source_url} />
                    </div>
                  ) : (
                    <p key={id} className="mt-2 break-all text-amber-800">
                      {id}
                      ：引用舊版本目前未展示；請至資料管理查詢，不沿用為現行核實資料。
                    </p>
                  );
                })}
              </details>
            )}
            <div className="mt-3 flex flex-wrap gap-2">
              <button className={button} onClick={() => edit(r)}>
                編輯紀錄
              </button>
              {view === 'positions' && r.status !== 'closed' && (
                <button className={button} onClick={() => void close(r)}>
                  關閉部位
                </button>
              )}
              {view === 'trades' && (
                <button
                  className={button}
                  disabled={busy}
                  onClick={() => void convert(r)}
                >
                  按人工交易腿轉為部位
                </button>
              )}
            </div>
          </article>
        ))}
      </Panel>
      {view === 'review' && data && <Today data={data} api={api} />}
    </div>
  );
}
