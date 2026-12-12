import { useEffect, useRef, useState, type ReactNode } from 'react';
import { Database, FileUp, Plus, RefreshCw, X } from 'lucide-react';
import { errorMessage, request } from '@/shared/api-client';
import type { DeskRecords } from './desk-types';

type Kind = keyof DeskRecords;
type Row = DeskRecords[Kind];
type Snapshot<T> = { rows: T[]; revision: string };
type Preview = { rows: Row[]; replaced: number[] };
type Mode = 'single' | 'csv' | 'manage';
type Field<T> = [
  keyof T & string,
  string,
  ('text' | 'date' | 'datetime-local' | string[])?,
];

const pricing: Field<DeskRecords['pricing']>[] = [
  ['bank', '央行', ['US', 'UK', 'EA']],
  ['asOf', '報價日', 'date'],
  ['meeting', '決議日', 'date'],
  ['rate', '會後隱含政策利率 (%)'],
  ['base', '當前政策利率 (%)'],
  ['broker', '券商中位數 (%)'],
  ['desk', '交易台預測 (%)'],
  ['source', '行情及預測來源', 'text'],
];
const surprise: Field<DeskRecords['surprise']>[] = [
  ['market', '市場', ['US', 'UK', 'EA', 'DE', 'FR', 'IT', 'ES']],
  ['indicator', '指標與口徑', 'text'],
  ['period', '統計期', 'text'],
  ['unit', '單位', 'text'],
  ['releaseAt', '公布時間（台北）', 'datetime-local'],
  ['consensusAt', '共識時間（台北）', 'datetime-local'],
  ['previous', '原前值'],
  ['revised', '修正後前值'],
  ['actual', '公布初值'],
  ['consensus', '公布前共識'],
  ['low', '調查最低'],
  ['high', '調查最高'],
  ['sd', '調查標準差'],
  ['direction', '指數方向', ['1', '-1']],
  ['source', '公布及調查來源', 'text'],
  ['policyLabel', '政策參照會議或期限', 'text'],
];
for (const [prefix, label] of [
  ['two', '2Y'],
  ['ten', '10Y'],
  ['policy', '政策'],
] as const)
  for (const minutes of ['5', '30', '120', 'Close'] as const)
    surprise.push([
      `${prefix}${minutes}`,
      `${label} · ${minutes === 'Close' ? '收盤' : minutes + ' 分鐘'}`,
    ]);
const schema = { pricing, surprise };
const required = new Set([
  'bank',
  'asOf',
  'meeting',
  'rate',
  'market',
  'releaseAt',
  'unit',
  'indicator',
  'period',
  'source',
]);
const optionLabels: Record<string, string> = {
  '1': '高於共識為正',
  '-1': '低於共識為正',
};
const summary = (row: Row) =>
  'bank' in row
    ? `${row.bank} · ${row.asOf} → ${row.meeting} · ${row.rate}%`
    : `${row.market} · ${row.indicator} · ${row.period} · ${row.releaseAt.replace('T', ' ')}`;

function Fields({ kind, seed }: { kind: Kind; seed: Partial<Row> }) {
  const values: Record<string, string | number | null | undefined> = seed;
  const fields = schema[kind].map(([name, label, options]) => (
    <label
      className={`desk-label ${name === 'source' ? 'sm:col-span-2' : ''}`}
      key={name}
    >
      <span>
        {label}
        {required.has(name) && ' *'}
      </span>
      {Array.isArray(options) ? (
        <select
          className="desk-input"
          name={name}
          defaultValue={String(values[name] ?? options[0])}
        >
          {options.map((o) => (
            <option value={o} key={o}>
              {optionLabels[o] ?? o}
            </option>
          ))}
        </select>
      ) : (
        <input
          className="desk-input"
          name={name}
          type={options ?? 'number'}
          step={options ? undefined : 'any'}
          required={required.has(name)}
          defaultValue={String(values[name] ?? '')}
        />
      )}
    </label>
  ));
  return (
    <>
      <p className="text-xs leading-5 text-slate-600">
        {kind === 'pricing'
          ? '填寫已換算的政策利率，4.25 代表 4.25%。Fed 使用目標區間中點，BoE 使用 Bank Rate，ECB 使用存款利率。同日決議只登錄決議前報價。'
          : '請固定使用相同的指標名稱、口徑和單位。調查值須有公布前的時間與來源，可先保存共識，再補上初值及行情。'}{' '}
        * 為必填。
      </p>
      <div className="grid gap-3 sm:grid-cols-2 md:grid-cols-3">
        {fields.slice(0, 15)}
      </div>
      {kind === 'surprise' && (
        <details
          open={Object.keys(seed).some(
            (key) => /^(two|ten|policy)/.test(key) && values[key] != null,
          )}
        >
          <summary className="cursor-pointer text-sm font-semibold">
            事件窗行情（選填）
          </summary>
          <p className="my-2 text-xs text-slate-600">
            相對公布前 5 分鐘的變動，單位
            bp。收盤請在當地市場收盤後填寫，缺值留空。
          </p>
          <div className="grid gap-3 sm:grid-cols-2 md:grid-cols-4">
            {fields.slice(15)}
          </div>
        </details>
      )}
    </>
  );
}

function CsvInput({ kind }: { kind: Kind }) {
  const header = schema[kind].map(([name]) => name).join(',');
  return (
    <>
      <div className="text-sm leading-6">
        <a
          className="font-semibold text-cyan-800 underline"
          href={
            'data:text/csv;charset=utf-8,' +
            encodeURIComponent('\ufeff' + header + '\r\n')
          }
          download={kind + '-template.csv'}
        >
          下載 CSV 範本
        </a>
        <p>
          UTF-8、逗號分隔，每批最多 1,000
          筆。可省略選填欄，請保留英文欄名。相同鍵值會整筆取代，未提供的選填值會清空。
        </p>
        <p>
          {kind === 'pricing'
            ? '銀行與日期使用 US／UK／EA 及 YYYY-MM-DD。利率使用百分比數字。報價日、央行、決議日為唯一鍵。'
            : '時間使用台北 YYYY-MM-DDTHH:mm。市場、指標、統計期、公布時間為唯一鍵。調查值須有共識時間，行情為相對公布前 5 分鐘的變化（bp）。'}
        </p>
      </div>
      <input
        className="w-full text-sm file:mr-3 file:rounded-lg file:border file:bg-white file:px-3 file:py-2"
        type="file"
        name="file"
        accept=".csv,text/csv"
        aria-label="選擇 CSV"
        required
      />
      <details>
        <summary className="cursor-pointer text-sm">欄位對照</summary>
        <div className="mt-2 grid gap-1 text-xs sm:grid-cols-2">
          {schema[kind].map(([key, label, options]) => (
            <span key={key}>
              <b>{key}</b>　{label}
              {required.has(key) ? ' *' : ''}
              {Array.isArray(options) ? ' · ' + options.join(' / ') : ''}
            </span>
          ))}
        </div>
      </details>
    </>
  );
}

function Editor({
  kind,
  snapshot,
  mode,
  seed,
  onClose,
  onSaved,
}: {
  kind: Kind;
  snapshot: Snapshot<Row>;
  mode: Mode;
  seed: Partial<Row>;
  onClose: () => void;
  onSaved: (snapshot: Snapshot<Row>) => void;
}) {
  const modal = useRef<HTMLDialogElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [draft, setDraft] = useState<Partial<Row> | null>(
    mode === 'manage' ? null : seed,
  );
  const [preview, setPreview] = useState<Preview | null>(null);
  const [remove, setRemove] = useState<Row | null>(null);
  const [query, setQuery] = useState('');
  const [limit, setLimit] = useState(20);
  const [index, setIndex] = useState(0);
  useEffect(() => {
    modal.current?.showModal();
  }, []);
  const selected = preview?.rows[index];
  const data: Record<string, string | number | null> = selected ?? {};
  const matches = draft
    ? []
    : snapshot.rows.filter((r) =>
        summary(r).toLowerCase().includes(query.trim().toLowerCase()),
      );
  async function send(action: 'preview' | 'save' | 'delete', form?: FormData) {
    if (busy) return;
    setBusy(true);
    setError('');
    try {
      const file = form?.get('file');
      if (file instanceof File && file.size > 2_000_000)
        throw new Error('CSV 檔案須小於 2 MB。');
      const body = JSON.stringify({
        action,
        revision: snapshot.revision,
        ...(file instanceof File
          ? { csv: await file.text() }
          : {
              rows: form
                ? [Object.fromEntries(form)]
                : remove
                  ? [remove]
                  : preview?.rows,
            }),
      });
      const options = { method: 'POST', body };
      if (action === 'preview') {
        setIndex(0);
        setPreview(await request<Preview>('/desk/' + kind, options));
      } else {
        onSaved(await request<Snapshot<Row>>('/desk/' + kind, options));
      }
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <dialog
      ref={modal}
      aria-label="管理交易台資料"
      className="m-auto max-h-[90dvh] w-[min(880px,94vw)] rounded-2xl bg-white p-0 text-slate-900 shadow-2xl backdrop:bg-slate-950/40"
      onCancel={(event) => {
        event.preventDefault();
        if (!busy) onClose();
      }}
    >
      <div className="sticky top-0 z-10 flex items-center justify-between border-b bg-white px-5 py-3">
        <h2 className="font-semibold">
          {kind === 'pricing' ? '央行定價' : '經濟數據'} ·{' '}
          {preview
            ? '確認預覽'
            : remove
              ? '確認刪除'
              : !draft
                ? '已保存紀錄'
                : mode === 'csv'
                  ? 'CSV 匯入'
                  : '單筆登錄'}
        </h2>
        <button
          type="button"
          aria-label="關閉"
          disabled={busy}
          onClick={onClose}
          className="rounded p-1 hover:bg-slate-100"
        >
          <X className="size-5" />
        </button>
      </div>
      <div className="grid gap-4 p-5">
        {remove ? (
          <>
            <p>確定要刪除「{summary(remove)}」？</p>
            <div className="flex gap-2">
              <button
                type="button"
                className="desk-button"
                disabled={busy}
                onClick={() => {
                  setError('');
                  setRemove(null);
                }}
              >
                取消
              </button>
              <button
                type="button"
                className="desk-primary"
                disabled={busy}
                onClick={() => void send('delete')}
              >
                確認刪除
              </button>
            </div>
          </>
        ) : draft ? (
          <>
            <form
              className="grid gap-4"
              style={preview ? { display: 'none' } : undefined}
              onSubmit={(event) => {
                event.preventDefault();
                void send('preview', new FormData(event.currentTarget));
              }}
            >
              {mode === 'csv' ? (
                <CsvInput kind={kind} />
              ) : (
                <Fields kind={kind} seed={draft} />
              )}
              <button
                type="submit"
                className="desk-primary justify-self-start"
                disabled={busy}
              >
                檢查並預覽
              </button>
            </form>
            {preview && selected && (
              <>
                <p className="text-sm">
                  共 {preview.rows.length} 筆，新增{' '}
                  {preview.rows.length - preview.replaced.length} 筆，取代{' '}
                  {preview.replaced.length} 筆。
                  {preview.replaced.length > 0 && (
                    <strong className="text-amber-800">
                      取代整筆舊資料，空白欄位也會覆寫。
                    </strong>
                  )}
                </p>
                <select
                  aria-label="選擇預覽列"
                  className="desk-input"
                  value={index}
                  onChange={(e) => setIndex(Number(e.target.value))}
                >
                  {preview.rows.map((r, i) => (
                    <option key={i} value={i}>
                      {i + 1} · {preview.replaced.includes(i) ? '取代' : '新增'}{' '}
                      · {summary(r)}
                    </option>
                  ))}
                </select>
                <dl className="grid gap-3 rounded-lg bg-slate-50 p-4 text-sm sm:grid-cols-3">
                  {schema[kind].map(([key, label]) => (
                    <div key={key} className="min-w-0">
                      <dt className="text-xs text-slate-500">{label}</dt>
                      <dd className="break-words font-medium">
                        {String(data[key] ?? '—')}
                      </dd>
                    </div>
                  ))}
                </dl>
                <div className="flex gap-2">
                  <button
                    className="desk-button"
                    disabled={busy}
                    onClick={() => {
                      setPreview(null);
                      setError('');
                    }}
                  >
                    返回修改
                  </button>
                  <button
                    className="desk-primary"
                    disabled={busy}
                    onClick={() => void send('save')}
                  >
                    確認保存 {preview.rows.length} 筆
                  </button>
                </div>
              </>
            )}
          </>
        ) : (
          <>
            <input
              className="desk-input"
              aria-label="搜尋紀錄"
              placeholder="搜尋市場、日期或指標"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
            {matches.slice(0, limit).map((row, i) => (
              <div
                className="flex flex-wrap items-center gap-2 border-b pb-3"
                key={i}
              >
                <div className="min-w-0 flex-1 break-words text-sm">
                  {summary(row)}
                  <p className="text-xs text-slate-500">{row.source}</p>
                </div>
                <button className="desk-button" onClick={() => setDraft(row)}>
                  編輯
                </button>
                <button className="desk-button" onClick={() => setRemove(row)}>
                  刪除
                </button>
              </div>
            ))}
            {!matches.length && <p>沒有相符紀錄</p>}
            {matches.length > limit && (
              <button
                className="desk-button"
                onClick={() => setLimit(limit + 20)}
              >
                顯示更多
              </button>
            )}
          </>
        )}
        {error && (
          <p role="alert" className="text-sm text-rose-700">
            {error}
          </p>
        )}
        {busy && <output className="text-sm">處理中…</output>}
      </div>
    </dialog>
  );
}

export function useDeskRecords<K extends Kind>(
  kind: K,
  initial: Partial<DeskRecords[K]>,
  history: { rows: DeskRecords[K][]; sources: ReactNode },
) {
  type Item = DeskRecords[K];
  const [snapshot, setSnapshot] = useState<Snapshot<Item> | null>(null);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [showHistory, setShowHistory] = useState<boolean | null>(null);
  const [dialog, setDialog] = useState<{
    mode: Mode;
    seed: Partial<Item>;
  } | null>(null);
  const [version, setVersion] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    void request<Snapshot<Item>>('/desk/' + kind, { signal })
      .then(
        (next) => {
          if (!signal.aborted) setSnapshot(next);
        },
        (e) => {
          if (!signal.aborted) {
            setSnapshot(null);
            setError(errorMessage(e));
          }
        },
      )
      .finally(() => {
        if (!signal.aborted) setBusy(false);
      });
    return () => controller.abort();
  }, [kind, version]);
  const rows = snapshot?.rows ?? [];
  const historical = Boolean(snapshot) && (showHistory ?? !rows.length);
  const edit = (seed: Partial<Item>) => {
    if (!busy && snapshot) setDialog({ mode: 'single', seed });
  };
  const editor = (
    <div className="flex flex-wrap items-center gap-2 rounded-xl border bg-white px-4 py-3 text-sm">
      <Database className="size-4 text-cyan-700" />
      <div className="mr-auto">
        <select
          aria-label="分析資料來源"
          className="desk-input"
          value={historical ? 'history' : 'desk'}
          disabled={busy || !snapshot}
          onChange={(e) => {
            setMessage('');
            setShowHistory(e.target.value === 'history');
          }}
        >
          <option value="desk">
            {busy
              ? '讀取中…'
              : snapshot
                ? `交易台登錄 · ${rows.length} 筆`
                : '讀取失敗'}
          </option>
          <option value="history">公開歷史快照</option>
        </select>
        {message && <output className="ml-2 text-teal-700">{message}</output>}
      </div>
      <button
        type="button"
        className="desk-button"
        disabled={busy}
        onClick={() => {
          setBusy(true);
          setError('');
          setMessage('');
          setVersion((v) => v + 1);
        }}
        aria-label="重新讀取紀錄"
        title="重新讀取紀錄"
      >
        <RefreshCw className="size-4" />
      </button>
      <button
        type="button"
        className="desk-button"
        disabled={!rows.length || busy}
        onClick={() => setDialog({ mode: 'manage', seed: {} })}
      >
        管理紀錄
      </button>
      <button
        type="button"
        className="desk-button"
        disabled={!snapshot || busy}
        onClick={() => setDialog({ mode: 'csv', seed: {} })}
      >
        <FileUp className="size-4" />
        匯入 CSV
      </button>
      <button
        type="button"
        className="desk-primary"
        disabled={!snapshot || busy}
        onClick={() => edit(initial)}
      >
        <Plus className="size-4" />
        單筆登錄
      </button>
      {error && (
        <p role="alert" className="w-full text-rose-700">
          {error}
        </p>
      )}
      {snapshot &&
        (historical ? (
          <div className="w-full border-t pt-2 text-xs leading-5 text-slate-600">
            <strong className="text-amber-800">歷史快照 · 無自動更新　</strong>
            {history.sources} 保存時僅寫入交易台，與快照分開計算。
          </div>
        ) : (
          <div className="w-full text-xs text-slate-500">
            交易台自行登錄，未經官方核實。分析不混入公開快照。
          </div>
        ))}
      {snapshot && dialog && (
        <Editor
          kind={kind}
          snapshot={snapshot}
          mode={dialog.mode}
          seed={dialog.seed}
          onClose={() => setDialog(null)}
          onSaved={(next) => {
            setSnapshot(next as Snapshot<Item>);
            setShowHistory(false);
            setDialog(null);
            setMessage('已更新');
          }}
        />
      )}
    </div>
  );
  return {
    rows: historical ? history.rows : rows,
    editor,
    edit,
    historical,
    ready: !busy && Boolean(snapshot),
  };
}
