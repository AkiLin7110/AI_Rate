import { useCallback, useEffect, useRef, useState } from 'react';
import { request } from '@/shared/api-client';
import { Field } from '@/shared/dashboard-helpers';
import { Button } from '@/shared/ui/button-control';
import { Input } from '@/shared/ui/input-control';
import { Textarea } from '@/shared/ui/textarea-control';
import type {
  BacktestResponse,
  BacktestResult,
  BpDefaults,
  CapitalResult,
  DeviationReasons,
} from './backtest-types';
import { isReturn, levelLabel } from './normal-level-panel';

const money = (n: number) =>
  n.toLocaleString('zh-TW', { maximumFractionDigits: 2 });
const suggestedValue = (profile: BpDefaults | null | undefined) =>
  profile?.status === 'ok' && Number.isFinite(profile.suggested_bp)
    ? String(profile.suggested_bp)
    : '';
const exitLabels = {
  stop_loss: 'bp 停損',
  thesis_expired: '原因判斷到期',
  holding_period: '持有期結束',
  end_of_data: '期末持倉評價',
};

export function ReasonCapitalPanel({
  result,
  parameters,
}: {
  result: BacktestResult;
  parameters: BacktestResponse['parameters'];
}) {
  const [reasons, setReasons] = useState<DeviationReasons | null>(null);
  const [capital, setCapital] = useState<CapitalResult | null>(null);
  const [busy, setBusy] = useState<'reasons' | 'capital' | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [source, setSource] = useState({ url: '', date: '' });
  const [persistence, setPersistence] = useState('uncertain');
  const [acknowledged, setAcknowledged] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const asOf = result.normal?.as_of ?? result.last_date ?? parameters.end_date;
  const [confirmedOn, setConfirmedOn] = useState(asOf);
  const initialProfile =
    result.bp_defaults?.as_of === asOf ? result.bp_defaults : null;
  const [profile, setProfile] = useState<BpDefaults | null>(initialProfile);
  const [defaultsLoading, setDefaultsLoading] = useState(!initialProfile);
  const defaultsController = useRef<AbortController | null>(null);
  const [defaultsError, setDefaultsError] = useState<string | null>(null);
  const [thresholds, setThresholds] = useState({
    add: suggestedValue(initialProfile),
    stop: suggestedValue(initialProfile),
    manualAdd: false,
    manualStop: false,
  });
  const fetchDefaults = useCallback(
    (day: string) => {
      defaultsController.current?.abort();
      const abort = new AbortController();
      defaultsController.current = abort;
      void request<BpDefaults>('/backtests/bp-defaults', {
        method: 'POST',
        timeoutMs: 180000,
        signal: abort.signal,
        body: JSON.stringify({
          country: result.instrument.country,
          series_id: result.instrument.series_id,
          as_of: day,
        }),
      })
        .then((next) => {
          if (!abort.signal.aborted) {
            setProfile(next);
            setThresholds((previous) => ({
              ...previous,
              add: previous.manualAdd ? previous.add : suggestedValue(next),
              stop: previous.manualStop ? previous.stop : suggestedValue(next),
            }));
          }
        })
        .catch((err) => {
          if (!abort.signal.aborted)
            setDefaultsError(
              err instanceof Error ? err.message : '無法計算 20 天預設',
            );
        })
        .finally(() => {
          if (!abort.signal.aborted) setDefaultsLoading(false);
        });
    },
    [result.instrument.country, result.instrument.series_id],
  );
  useEffect(() => {
    if (!initialProfile) fetchDefaults(asOf);
    return () => defaultsController.current?.abort();
  }, [initialProfile, asOf, fetchDefaults]);
  const changeConfirmedOn = (day: string) => {
    defaultsController.current?.abort();
    setConfirmedOn(day);
    setDefaultsError(null);
    setCapital(null);
    setAcknowledged(false);
    const next = day === asOf ? initialProfile : null;
    setProfile(next);
    setThresholds((previous) => ({
      ...previous,
      add: previous.manualAdd ? previous.add : suggestedValue(next),
      stop: previous.manualStop ? previous.stop : suggestedValue(next),
    }));
    const needsFetch = !next && /^\d{4}-\d{2}-\d{2}$/.test(day);
    setDefaultsLoading(needsFetch);
    if (needsFetch) fetchDefaults(day);
  };
  const run = async (extra: Record<string, unknown>) => {
    const response = await request<BacktestResponse>('/backtests/run', {
      timeoutMs: 180000,
      method: 'POST',
      body: JSON.stringify({
        ...parameters,
        country: result.instrument.country,
        kind: 'all',
        series_id: result.instrument.series_id,
        ...extra,
      }),
    });
    return response.results.find(
      (r) =>
        r.instrument.country === result.instrument.country &&
        r.instrument.series_id === result.instrument.series_id,
    );
  };
  return (
    <section
      className="space-y-4 rounded-xl border p-4"
      aria-label="原因與本金風控"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-semibold">偏離原因、持續性與部位規劃</h3>
        <span className="rounded-full bg-rose-50 px-3 py-1 text-xs font-medium text-rose-800">
          同筆交易含加碼 · 依獲利／損失方向 bp 觸發
        </span>
      </div>
      <p className="text-xs leading-relaxed text-muted-foreground">
        先核對上方數值分解，再查找經濟原因與反證，確認有效期間後模擬本金與加碼。所有結果僅供模擬與手動決策。
      </p>
      <div className="rounded-lg bg-slate-50 p-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h4 className="text-sm font-semibold">01 · 原因與持續性證據</h4>
            <p className="mt-1 text-xs text-muted-foreground">
              截至行情日 {asOf}，搜尋前 90 天已存入且未於該日後修改的原始研報。
            </p>
          </div>
          <Button
            type="button"
            variant="outline"
            disabled={busy !== null || !result.last_date}
            onClick={async () => {
              setBusy('reasons');
              setError(null);
              try {
                const r = await run({ review_reasons: true });
                if (!r?.reasons)
                  throw new Error('服務未回傳原因檢核，請重新啟動工作台。');
                setReasons(r.reasons);
              } catch (err) {
                setError(err instanceof Error ? err.message : '原因查找失敗');
              } finally {
                setBusy(null);
              }
            }}
          >
            {busy === 'reasons' ? '正在核對原始研報…' : '查找原因與持續性證據'}
          </Button>
        </div>
        {reasons && (
          <div className="mt-4 space-y-3">
            <p className="text-xs text-muted-foreground">
              最多核對 500 筆主題、20 份原文各前 50
              頁。研究摘錄是可能原因；共現與反覆提及不構成因果證明。持續性仍需核對原文條件與反證；同日資料未保證早於收盤。
            </p>
            {!reasons.evidence.length && (
              <p className="rounded-lg border bg-white p-3 text-sm">
                {reasons.status === 'unavailable'
                  ? '研究資料目前無法讀取。'
                  : '當時可核對的原因證據不足。'}{' '}
                可補充官方事件或研報來源，並在下方記錄你的判斷。
              </p>
            )}
            {reasons.evidence.map((e) => (
              <article
                key={`${e.report_id}:${e.page}:${e.quote}`}
                className="space-y-2 rounded-lg border bg-white p-3"
              >
                <p className="text-xs font-medium text-cyan-800">
                  {e.market} · {e.factors.join('／')}
                </p>
                <h5 className="text-sm font-semibold">{e.report_title}</h5>
                <p className="text-xs text-muted-foreground">
                  {e.source_name} · {e.published_date} · 原文第 {e.page} 頁
                </p>
                <blockquote className="border-l-2 border-cyan-200 pl-3 text-sm leading-relaxed">
                  {e.quote}
                </blockquote>
                <p className="text-xs">
                  <span className="font-medium">持續性線索：</span>
                  {e.duration_quotes.length
                    ? e.duration_quotes.join(' ')
                    : '原文未明確說明期間或消退條件。'}
                </p>
                <div className="flex flex-wrap items-center gap-3 text-xs">
                  <a
                    className="text-cyan-800 underline"
                    href={e.source_url}
                    target="_blank"
                    rel="noreferrer"
                  >
                    查看資料來源
                  </a>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={busy !== null}
                    onClick={() => {
                      setSource({ url: e.source_url, date: e.published_date });
                      setCapital(null);
                      setConfirmed(false);
                      setAcknowledged(false);
                    }}
                  >
                    帶入判斷來源
                  </Button>
                </div>
              </article>
            ))}
          </div>
        )}
      </div>
      <details className="rounded-lg border p-3">
        <summary className="cursor-pointer text-sm font-semibold">
          02 · 設定原因判斷與本金模擬
        </summary>
        <form
          className="mt-4 space-y-4"
          aria-label="原因與本金模擬設定"
          onChange={() => {
            setCapital(null);
            setAcknowledged(false);
          }}
          onSubmit={async (event) => {
            event.preventDefault();
            if (busy || defaultsLoading) return;
            const values = Object.fromEntries(
              new FormData(event.currentTarget).entries(),
            );
            setBusy('capital');
            setError(null);
            setCapital(null);
            setAcknowledged(false);
            try {
              const r = await run({
                capital: {
                  ...values,
                  persistence,
                  source_url: source.url,
                  evidence_date: source.date,
                  confirmed,
                },
              });
              if (!r?.capital)
                throw new Error('服務未回傳本金模擬，請重新啟動工作台。');
              if (
                !Number.isFinite(r.capital.parameters.add_profit_bp) ||
                !Number.isFinite(r.capital.parameters.stop_loss_bp)
              )
                throw new Error(
                  '服務尚未支援 bp 加碼與停損，請重新啟動工作台。',
                );
              setCapital(r.capital);
            } catch (err) {
              setError(err instanceof Error ? err.message : '本金模擬失敗');
            } finally {
              setBusy(null);
            }
          }}
        >
          <fieldset disabled={busy !== null} className="space-y-4">
            <legend className="text-sm font-medium">
              原因、反證與有效期間
            </legend>
            <p className="text-xs text-muted-foreground">
              {parameters.strategy === 'momentum'
                ? '目前為動能策略：原因持續時才允許模擬。'
                : '目前為均值回歸策略：需先確認造成偏離的原因消退。'}{' '}
              歷史日期與判斷由你確認，不會自動回填至更早交易。
            </p>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="原因與持續性判斷">
                <Textarea
                  name="rationale"
                  required
                  maxLength={2000}
                  placeholder="什麼因素造成偏離？哪些證據支持它持續或消退？"
                />
              </Field>
              <Field label="原因失效條件">
                <Textarea
                  name="invalidation"
                  required
                  maxLength={2000}
                  placeholder="什麼數據、事件或反證出現時，這個判斷就不成立？"
                />
              </Field>
              <label className="text-xs">
                持續性結論
                <select
                  aria-label="持續性結論"
                  className="mt-1 h-9 w-full rounded-lg border bg-white px-2 text-sm"
                  value={persistence}
                  onChange={(e) => setPersistence(e.target.value)}
                >
                  <option value="uncertain">不確定 · 暫不模擬加碼</option>
                  <option value="continuing">原因持續</option>
                  <option value="fading">原因消退</option>
                </select>
              </label>
              <Field label="原因資料來源">
                <Input
                  type="url"
                  required
                  value={source.url}
                  onChange={(e) =>
                    setSource({ ...source, url: e.target.value })
                  }
                  placeholder="https://…"
                />
              </Field>
              <Field label="原因資料日期">
                <Input
                  type="date"
                  required
                  value={source.date}
                  max={asOf}
                  onChange={(e) =>
                    setSource({ ...source, date: e.target.value })
                  }
                />
              </Field>
              <Field label="原因確認日">
                <Input
                  name="confirmed_on"
                  type="date"
                  required
                  value={confirmedOn}
                  onChange={(event) => changeConfirmedOn(event.target.value)}
                  max={parameters.end_date}
                />
              </Field>
              <Field label="判斷有效至">
                <Input
                  name="valid_until"
                  type="date"
                  required
                  defaultValue={parameters.end_date}
                />
              </Field>
            </div>
            <p className="text-xs text-muted-foreground">
              到期後停止新進場與加碼，既有部位於下一筆行情退出。文字失效條件供你檢核；事件發生時需手動縮短有效期間後重跑。
            </p>
            <div className="grid gap-3 border-t pt-4 sm:grid-cols-2 xl:grid-cols-3">
              <Field label="初始投入本金">
                <Input
                  name="initial_capital"
                  type="number"
                  min="1"
                  max="1000000000000"
                  step="any"
                  defaultValue="1000000"
                  required
                />
              </Field>
              <Field label="每次加碼／初始本金倍數">
                <Input
                  name="add_fraction"
                  type="number"
                  min="0.01"
                  max="5"
                  step="0.01"
                  defaultValue="1"
                  required
                />
              </Field>
              <Field label="總本金上限／初始倍數">
                <Input
                  name="max_multiple"
                  type="number"
                  min="1"
                  max="5"
                  step="0.01"
                  defaultValue="2"
                  required
                />
              </Field>
              <Field label="加碼最低 bp 變動（獲利方向）">
                <Input
                  name="add_profit_bp"
                  type="number"
                  min="0.01"
                  max="100000"
                  step="0.01"
                  value={thresholds.add}
                  onChange={(event) =>
                    setThresholds((previous) => ({
                      ...previous,
                      add: event.target.value,
                      manualAdd: true,
                    }))
                  }
                  required
                />
              </Field>
              {!isReturn(result.instrument) && (
                <Field label="每100萬本金的每bp損益敏感度">
                  <Input
                    name="dv01_per_million"
                    type="number"
                    min="0.000001"
                    max="10000000"
                    step="any"
                    required
                    placeholder="填入 DV01／CS01"
                  />
                </Field>
              )}
              <Field label="單筆含加碼 bp 停損（損失方向）">
                <Input
                  name="stop_loss_bp"
                  type="number"
                  min="0.01"
                  max="100000"
                  step="0.01"
                  value={thresholds.stop}
                  onChange={(event) =>
                    setThresholds((previous) => ({
                      ...previous,
                      stop: event.target.value,
                      manualStop: true,
                    }))
                  }
                  required
                />
              </Field>
            </div>
            <div
              className="space-y-2 rounded-lg bg-slate-50 p-3 text-xs"
              aria-label="20 天正常變動預設"
            >
              <p>
                預設採原因確認日之前 20 個交易日的每日 bp 變動之 1
                個樣本標準差，需 21 筆行情；向上取至 0.01
                bp。加碼與停損採相同預設，均可手動調整。
              </p>
              {defaultsLoading ? (
                <output>正在計算 20 天正常變動…</output>
              ) : defaultsError ? (
                <p role="alert">{defaultsError}；可手動填寫兩個 bp 門檻。</p>
              ) : profile?.status === 'ok' ? (
                <p>
                  {profile.first_date} ～ {profile.last_date} ·{' '}
                  {profile.sample_count} 筆日變動 · 1σ ={' '}
                  {profile.std_bp?.toFixed(4)}{' '}
                  {profile.unit === 'return_bp' ? '報酬 bp' : 'bp'} · 預填{' '}
                  {profile.suggested_bp} bp。
                </p>
              ) : (
                <p>
                  {profile?.status === 'zero_volatility'
                    ? '每日變動為零波動，無法產生正的預設門檻。'
                    : profile?.status === 'stale_data'
                      ? '參考行情距確認日超過七天。'
                      : profile?.status === 'out_of_range'
                        ? '正常變動超出可設定範圍。'
                        : `有效日變動不足（${profile?.sample_count ?? 0}/20）；行情間隔超過七天不列入。`}
                  請手動填寫加碼與停損 bp。
                </p>
              )}
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={defaultsLoading || !suggestedValue(profile)}
                onClick={() => {
                  const value = suggestedValue(profile);
                  setThresholds({
                    add: value,
                    stop: value,
                    manualAdd: false,
                    manualStop: false,
                  });
                  setCapital(null);
                  setAcknowledged(false);
                }}
              >
                重新套用 20 天預設
              </Button>
              <p>
                修改原因確認日時，自動重算尚未手動修改的欄位；已手動填寫的值會保留。
              </p>
            </div>
            <p className="text-xs leading-relaxed text-muted-foreground">
              本金與損益採同一幣別。利率／利差採你輸入的線性每 bp
              敏感度；雙腿為每腿相同敏感度，本金包含整組交易。股匯／指數以投入本金作固定名目曝險。以上初始規模與加碼數值為可調整的模擬假設。
            </p>
            <p className="rounded-lg bg-white p-3 text-xs leading-relaxed">
              以全部批次按本金／敏感度加權的獲利方向變動判斷，正值為獲利方向、負值為損失方向。
              {isReturn(result.instrument)
                ? '股匯／指數使用報酬 bp，2 bp = 0.02% 報酬。'
                : '利率／利差使用行情 bp，2 bp = 0.02 個百分點。'}
              成本另扣金額損益，不計入 bp 變動。先檢查 bp
              停損，再判斷加碼；同向訊號與原因仍有效，且下一筆行情仍達加碼門檻才執行。加碼不延長持有期，跳空時損失可能超過停損
              bp。
            </p>
            <label className="flex items-start gap-2 text-sm">
              <input
                className="mt-1"
                type="checkbox"
                checked={confirmed}
                onChange={(e) => setConfirmed(e.target.checked)}
              />
              我已核對當時的原因、方向與有效期間，確認僅執行模擬
            </label>
            <Button
              type="submit"
              disabled={
                !confirmed ||
                persistence === 'uncertain' ||
                busy !== null ||
                defaultsLoading ||
                result.status !== 'ok'
              }
            >
              {busy === 'capital' ? '本金模擬中…' : '模擬加碼與 bp 停損'}
            </Button>
          </fieldset>
        </form>
      </details>
      {error && (
        <p
          role="alert"
          className="rounded-lg bg-rose-50 p-3 text-sm text-rose-800"
        >
          {error}
        </p>
      )}
      {capital &&
        (capital.status === 'needs_sensitivity' ? (
          <p role="alert" className="text-sm text-amber-800">
            {capital.message}
          </p>
        ) : (
          <div className="space-y-4" aria-label="本金加碼模擬結果">
            <h4 className="font-semibold">
              本金模擬結果 · 與上方固定單位回測分開呈現
            </h4>
            <p className="text-xs text-muted-foreground">
              本次門檻：獲利方向 {capital.parameters.add_profit_bp} bp
              加碼；損失方向 {capital.parameters.stop_loss_bp} bp
              停損。各批次加權計算，交易成本另扣。
            </p>
            <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
              {[
                ['淨損益（本金幣別）', money(capital.net_pnl ?? 0)],
                ['最大回撤（本金幣別）', money(capital.max_drawdown ?? 0)],
                ['模擬加碼次數', capital.add_count ?? 0],
                ['bp 停損次數', capital.stop_count ?? 0],
              ].map(([label, value]) => (
                <div key={label} className="rounded-lg bg-slate-50 p-3">
                  <p className="text-xs text-muted-foreground">{label}</p>
                  <p className="mt-1 font-semibold tabular-nums">{value}</p>
                </div>
              ))}
            </div>
            {capital.recommendation && (
              <div className="space-y-2 rounded-lg border border-cyan-200 bg-cyan-50 p-3 text-sm">
                <p>
                  下一筆行情加碼建議：{money(capital.recommendation.capital)}
                  ，總投入上限 {money(capital.recommendation.total_after)}。
                </p>
                <p className="text-xs">
                  須先重新核對行情、原因與停損；此建議不會建立持倉或送單。
                </p>
                <Button
                  type="button"
                  variant="outline"
                  disabled={acknowledged}
                  onClick={() => setAcknowledged(true)}
                >
                  {acknowledged
                    ? '已確認此模擬建議 · 尚未成交'
                    : '手動確認此模擬加碼建議'}
                </Button>
              </div>
            )}
            {!capital.trades?.length ? (
              <p className="text-sm text-muted-foreground">
                原因確認後的有效期間內，沒有可執行的交易。
              </p>
            ) : (
              <div className="max-h-96 overflow-auto">
                <table className="w-full whitespace-nowrap text-left text-xs">
                  <thead className="sticky top-0 bg-slate-50">
                    <tr>
                      {[
                        '進場／評價日',
                        '累計投入本金',
                        '淨損益',
                        '本金報酬',
                        '獲利方向變動（bp）',
                        '狀態／退出原因',
                        '分批投入明細',
                      ].map((label) => (
                        <th className="p-3" key={label}>
                          {label}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {capital.trades.map((t) => (
                      <tr key={t.entry_date} className="border-b">
                        <td className="p-3">
                          {t.entry_date}
                          <span className="block text-muted-foreground">
                            {t.mark_date}
                          </span>
                        </td>
                        <td className="p-3 tabular-nums">
                          {money(t.invested_capital)}
                          <span className="block text-muted-foreground">
                            bp 停損對應損失 {money(t.stop_budget)}（未含成本）
                          </span>
                        </td>
                        <td className="p-3 tabular-nums">{money(t.net_pnl)}</td>
                        <td className="p-3 tabular-nums">
                          {t.return_pct.toFixed(2)}%
                        </td>
                        <td className="p-3 tabular-nums">
                          {t.move_bp.toFixed(2)}
                        </td>
                        <td className="p-3">{exitLabels[t.exit_reason]}</td>
                        <td className="p-3">
                          {t.tranches.map((leg, index) => (
                            <p key={leg.date}>
                              {index ? '加碼' : '初始'} {leg.date} ·{' '}
                              {money(leg.capital)} ·{' '}
                              {levelLabel(result.instrument, leg.value)}
                            </p>
                          ))}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        ))}
    </section>
  );
}
