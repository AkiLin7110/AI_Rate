import {
  bloombergBadge,
  isMichiganMedian,
} from '@/shared/bloomberg-observations';
import { textValue } from '@/shared/dashboard-helpers';
import { Button } from '@/shared/ui/button-control';
import {
  Card,
  CardAction,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/shared/ui/card-control';
import { useState } from 'react';
import { API } from '../../shared/api-client';
import type { DataQualityReport } from '../../shared/types/dashboard-types';

export function VerifiedDataView({
  dataQuality,
  onReload,
}: {
  dataQuality: DataQualityReport | null;
  onReload: () => Promise<void>;
}) {
  const [country, setCountry] = useState('ALL');
  const [page, setPage] = useState(0);
  const [filter, setFilter] = useState<'all' | 'pending' | 'bloomberg'>('all');
  const [speaker, setSpeaker] = useState('');
  const [speechBank, setSpeechBank] = useState('ALL');
  const [speechPage, setSpeechPage] = useState(0);
  const inventory = (dataQuality?.observation_inventory ?? []).filter(
    (item) =>
      (country === 'ALL' || item.country === country) &&
      (filter === 'all' ||
        (filter === 'bloomberg' && Boolean(item.bloomberg_url)) ||
        (filter === 'pending' &&
          (item.status === 'unverified' || item.status === 'mismatch'))),
  );
  const speeches = (dataQuality?.speech_inventory ?? []).filter(
    (item) =>
      (speechBank === 'ALL' || item.bank === speechBank) &&
      item.speaker.toLowerCase().includes(speaker.trim().toLowerCase()),
  );
  const pageSize = 40;
  const downloadChecklist = (kind: 'observations' | 'speeches') => {
    if (!dataQuality) return;
    const rows =
      kind === 'observations'
        ? dataQuality.observation_inventory
        : dataQuality.speech_inventory;
    const columns = Array.from(
      new Set(rows.flatMap((row) => Object.keys(row))),
    );
    const csv = [
      columns,
      ...rows.map((row) =>
        columns.map((key) =>
          textValue((row as unknown as Record<string, unknown>)[key] ?? ''),
        ),
      ),
    ]
      .map((row) =>
        row.map((cell) => '"' + cell.replaceAll('"', '""') + '"').join(','),
      )
      .join('\r\n');
    const url = URL.createObjectURL(
      new Blob(['\uFEFF' + csv], { type: 'text/csv;charset=utf-8' }),
    );
    const link = document.createElement('a');
    link.href = url;
    link.download = `RatesDesk_${kind}_verification.csv`;
    link.click();
    URL.revokeObjectURL(url);
  };
  return (
    <Card>
      <CardHeader>
        <CardTitle>資料品質稽核</CardTitle>
        <CardDescription>
          按期別、口徑及版本比對來源。Bloomberg
          資料另列，舊快照保留供追溯，未核實值不列入行情。
        </CardDescription>
        <CardAction>
          <Button variant="outline" onClick={() => void onReload()}>
            重新檢查
          </Button>
        </CardAction>
      </CardHeader>
      <CardContent className="space-y-3">
        {!dataQuality && <p>尚未取得稽核結果。</p>}
        {dataQuality && (
          <>
            <p className="text-sm">
              檢查時間：{dataQuality.generated_at} · 錯誤{' '}
              {dataQuality.summary.errors} · 警告 {dataQuality.summary.warnings}{' '}
              · 總經待核 {dataQuality.summary.unverified_observations} ·
              央行待核 {dataQuality.summary.unverified_communications} ·
              數值已核實 {dataQuality.summary.verified_observations} /{' '}
              {dataQuality.summary.database_rows_checked} （其中系統計算{' '}
              {dataQuality.summary.verified_calculated_observations ?? 0}{' '}
              筆、Bloomberg{' '}
              {dataQuality.summary.verified_bloomberg_observations ?? 0} 筆） ·
              已取代快照 {dataQuality.summary.superseded_observations ?? 0} 筆 ·
              官方確認缺值{' '}
              {dataQuality.summary.official_missing_observations ?? 0} 筆 ·
              央行發言與官員資料已核對{' '}
              {dataQuality.summary.verified_communications} /{' '}
              {dataQuality.summary.communications_checked} · 核心序列待核或缺漏{' '}
              {dataQuality.summary.core_series_expected -
                dataQuality.summary.core_series_available}
            </p>
            <p className="text-sm text-muted-foreground">
              核對範圍：發言正文節錄{' '}
              {dataQuality.summary.verified_body_excerpts ?? 0} 筆 ·
              官方頁面介紹 {dataQuality.summary.verified_page_descriptions ?? 0}{' '}
              筆 · PDF 封面身分{' '}
              {dataQuality.summary.verified_pdf_identities ?? 0}{' '}
              筆。頁面介紹與封面身分均不能證明發言正文或官員立場。
            </p>
            <div className="flex flex-wrap gap-2">
              <Button
                size="sm"
                variant="outline"
                onClick={() => downloadChecklist('observations')}
              >
                下載完整觀測核實清單 CSV
              </Button>
              <Button
                size="sm"
                variant="outline"
                onClick={() => downloadChecklist('speeches')}
              >
                下載完整發言與官員訊號清單 CSV
              </Button>
              <a
                href={`${API}/data-quality/original-lineage`}
                target="_blank"
                rel="noreferrer"
                className="rounded-md border px-3 py-2 text-sm underline"
              >
                原始 894 筆修正對照
              </a>
            </div>
            <details className="rounded-md border p-3" open>
              <summary className="cursor-pointer font-medium">
                核心序列待核與缺漏（
                {
                  dataQuality.coverage.filter(
                    (item) => item.status !== 'verified',
                  ).length
                }{' '}
                項）
              </summary>
              <div className="mt-3 space-y-2">
                {dataQuality.coverage
                  .filter((item) => item.status !== 'verified')
                  .map((item) => (
                    <div
                      key={item.series_id}
                      className="rounded-md border p-3 text-sm"
                    >
                      <strong>
                        {item.country} · {item.label} ·{' '}
                        {item.status === 'missing' ? '缺漏' : '已入庫待核'}
                      </strong>
                      <p>
                        原因：
                        {item.reason ?? '尚無對照官方原始發布值的核實證據'}
                      </p>
                      <p>
                        待處理：
                        {item.next_action ??
                          '取得官方相同期別、定義及發布版本的數值並逐筆比對'}
                      </p>
                      <p>
                        目前來源：
                        {item.source_url ? (
                          <a
                            href={item.source_url}
                            target="_blank"
                            rel="noreferrer"
                            className="text-cyan-700 underline"
                          >
                            官方原始公告
                          </a>
                        ) : (
                          '資料庫尚無可核實原始值'
                        )}
                      </p>
                    </div>
                  ))}
              </div>
            </details>
            <details className="rounded-md border p-3">
              <summary className="cursor-pointer font-medium">
                來源與結構問題（{dataQuality.findings.length} 項）
              </summary>
              <div className="mt-3 space-y-2">
                {dataQuality.findings.map((finding, index) => (
                  <div
                    key={`${finding.code}-${finding.country}-${finding.series_id || ''}-${index}`}
                    className="rounded-md border p-3 text-sm"
                  >
                    <strong>
                      {finding.severity === 'error' ? '錯誤' : '待核'} ·{' '}
                      {finding.country} · {finding.code}
                    </strong>
                    <p>{finding.message}</p>
                    {finding.source_url && (
                      <a
                        href={finding.source_url}
                        target="_blank"
                        rel="noreferrer"
                        className="text-cyan-700 underline"
                      >
                        來源連結
                      </a>
                    )}
                  </div>
                ))}
              </div>
            </details>
            <div className="border-t pt-4">
              <h3 className="font-semibold">
                逐筆觀測核實清單（{inventory.length} 筆）
              </h3>
              <p className="mt-1 text-sm text-muted-foreground">
                列出目前數值、來源及尚無法核實的原因；來源連結本身不代表數值正確。
              </p>
              <div className="mt-2 flex flex-wrap gap-2">
                <Button
                  size="sm"
                  variant={filter === 'pending' ? 'default' : 'outline'}
                  aria-pressed={filter === 'pending'}
                  onClick={() => {
                    setFilter(filter === 'pending' ? 'all' : 'pending');
                    setPage(0);
                  }}
                >
                  只看待核對
                </Button>
                <Button
                  size="sm"
                  variant={filter === 'bloomberg' ? 'default' : 'outline'}
                  aria-pressed={filter === 'bloomberg'}
                  onClick={() => {
                    setFilter(filter === 'bloomberg' ? 'all' : 'bloomberg');
                    setPage(0);
                  }}
                >
                  Bloomberg 對照
                </Button>
                {[
                  'ALL',
                  ...new Set(
                    (dataQuality.observation_inventory ?? []).map(
                      (item) => item.country,
                    ),
                  ),
                ].map((code) => (
                  <Button
                    key={code}
                    size="sm"
                    variant={country === code ? 'default' : 'outline'}
                    onClick={() => {
                      setCountry(code);
                      setPage(0);
                    }}
                  >
                    {code}
                  </Button>
                ))}
              </div>
              <div className="mt-3 space-y-2">
                {!inventory.length && (
                  <p className="text-sm">此篩選條件下沒有觀測資料。</p>
                )}
                {inventory
                  .slice(page * pageSize, (page + 1) * pageSize)
                  .map((item, index) => (
                    <div
                      key={`${item.country}-${item.series_id}-${item.period}-${index}`}
                      className="rounded-md border p-3 text-sm"
                    >
                      <p className="font-medium">
                        {item.country} · {item.series_id} · {item.period} ·{' '}
                        {item.value ?? '缺值'} {item.unit}
                        {item.source_flags &&
                        item.verification_kind === 'bloomberg'
                          ? ' · ' + item.source_flags
                          : ''}{' '}
                        <span
                          className={
                            item.status === 'verified'
                              ? 'text-emerald-700'
                              : item.status === 'mismatch'
                                ? 'text-red-700'
                                : 'text-amber-700'
                          }
                        >
                          {item.status === 'verified'
                            ? item.verification_kind === 'bloomberg'
                              ? bloombergBadge(item.series_id)
                              : item.verification_kind === 'calculated'
                                ? '官方輸入已核對／計算已驗算'
                                : '官方已核實'
                            : item.status === 'superseded'
                              ? '舊快照已取代'
                              : item.status === 'official_missing'
                                ? '官方確認缺值'
                                : item.status === 'mismatch'
                                  ? '與來源不符'
                                  : '未核實'}
                        </span>
                      </p>
                      <p>原因：{item.reason}</p>
                      {item.verified_at && <p>核對日期：{item.verified_at}</p>}
                      {(item.status === 'unverified' ||
                        item.status === 'mismatch') && (
                        <p>待處理：{item.next_action}</p>
                      )}
                      <p>{item.observation_notes}</p>
                      <p>
                        目前來源：{item.current_source || '未提供'}
                        {item.release_vintage
                          ? ` · ${item.version_label || '發布版本'} ${item.release_vintage}`
                          : ''}
                      </p>
                      {item.bloomberg_url && (
                        <a
                          href={item.bloomberg_url}
                          target="_blank"
                          rel="noreferrer"
                          className="text-cyan-700 underline"
                        >
                          {item.series_id === 'US_SUPERCORE_CPI'
                            ? 'Bloomberg CSXHSPCY'
                            : 'Bloomberg CONSPXMD（月資料）'}
                        </a>
                      )}
                      {item.reference_url && (
                        <a
                          href={item.reference_url}
                          target="_blank"
                          rel="noreferrer"
                          className="ml-3 text-cyan-700 underline"
                        >
                          {isMichiganMedian(item.series_id)
                            ? '密西根大學調查'
                            : item.period === '2025-10'
                              ? 'BLS 缺值說明'
                              : 'BLS 當月公告'}
                        </a>
                      )}
                      {item.source_url &&
                        item.source_url !== item.bloomberg_url &&
                        (!item.reviewed_at || !item.official_source_url) && (
                          <a
                            href={item.source_url}
                            target="_blank"
                            rel="noreferrer"
                            className="text-cyan-700 underline"
                          >
                            查看目前來源
                          </a>
                        )}
                      {item.official_source_url &&
                        (item.reviewed_at ||
                          item.official_source_url !== item.source_url) && (
                          <a
                            href={item.official_source_url}
                            target="_blank"
                            rel="noreferrer"
                            className="ml-3 text-cyan-700 underline"
                          >
                            {item.reviewed_at
                              ? '查看官方查核資料'
                              : '查看官方核對來源'}
                          </a>
                        )}
                    </div>
                  ))}
              </div>
              <div className="mt-3 flex items-center gap-3 text-sm">
                <Button
                  size="sm"
                  variant="outline"
                  disabled={page === 0}
                  onClick={() => setPage(page - 1)}
                >
                  上一頁
                </Button>
                <span>
                  {page + 1} /{' '}
                  {Math.max(1, Math.ceil(inventory.length / pageSize))}
                </span>
                <Button
                  size="sm"
                  variant="outline"
                  disabled={(page + 1) * pageSize >= inventory.length}
                  onClick={() => setPage(page + 1)}
                >
                  下一頁
                </Button>
              </div>
            </div>
            <div className="border-t pt-4">
              <h3 className="font-semibold">
                官方發言與官員訊號核實清單（{speeches.length} 筆）
              </h3>
              <p className="mt-1 text-sm text-muted-foreground">
                講者、日期、摘要與立場須逐一對照原文；「neutral」等既有分類不視為官方立場。
              </p>
              <div className="mt-2 flex flex-wrap gap-2">
                <input
                  className="rounded-md border px-3 py-1 text-sm"
                  aria-label="搜尋官員姓名"
                  placeholder="搜尋官員姓名"
                  value={speaker}
                  onChange={(event) => {
                    setSpeaker(event.target.value);
                    setSpeechPage(0);
                  }}
                />
                {['ALL', 'FED', 'BOE', 'ECB'].map((bank) => (
                  <Button
                    key={bank}
                    size="sm"
                    variant={speechBank === bank ? 'default' : 'outline'}
                    onClick={() => {
                      setSpeechBank(bank);
                      setSpeechPage(0);
                    }}
                  >
                    {bank}
                  </Button>
                ))}
              </div>
              <div className="mt-3 space-y-2">
                {speeches
                  .slice(speechPage * 30, (speechPage + 1) * 30)
                  .map((item, index) => (
                    <div
                      key={`${item.bank}-${item.date}-${item.speaker}-${index}`}
                      className="rounded-md border p-3 text-sm"
                    >
                      <p className="font-medium">
                        {item.bank} · {item.date || '未提供發言日期'} ·{' '}
                        {item.speaker}{' '}
                        <span
                          className={
                            item.status === 'verified'
                              ? 'text-emerald-700'
                              : 'text-amber-700'
                          }
                        >
                          {item.status === 'verified'
                            ? item.verification_scope ===
                              'identity_and_cover_excerpt_only'
                              ? '官方文件身分已核對'
                              : item.verification_scope ===
                                  'official_page_description_only'
                                ? '官方頁面介紹已核對'
                                : item.verification_scope ===
                                    'reviewed_profile_summary_only'
                                  ? '原文摘要已核對'
                                  : item.verification_scope ===
                                      'explicit_meeting_vote_only'
                                    ? '指定會議投票已核對'
                                    : item.verification_scope ===
                                        'reviewed_decision_facts'
                                      ? '官方決議事實已核對'
                                      : '展示內容已核對'
                            : '未核實'}
                        </span>
                      </p>
                      <p>{item.title}</p>
                      {item.identity_status === 'verified' &&
                        item.status !== 'verified' && (
                          <p className="text-cyan-700">
                            姓名與職稱已核對 · {item.identity_verified_at}
                            ；個人政策訊號仍未核實
                          </p>
                        )}
                      <p className="text-muted-foreground">{item.summary}</p>
                      {item.signal_review && (
                        <details className="my-2 rounded border border-amber-200 p-2">
                          <summary className="cursor-pointer text-amber-800">
                            原有摘要與立場：查核與修正紀錄
                          </summary>
                          <p>{item.signal_review}</p>
                          <p>原標籤：{item.original_stance}</p>
                          <p>原摘要：{item.original_claim}</p>
                          {item.original_speaker && (
                            <p>原講者：{item.original_speaker}</p>
                          )}
                          {item.original_date && (
                            <p>原日期：{item.original_date}</p>
                          )}
                          {item.original_source_url && (
                            <a
                              href={item.original_source_url}
                              target="_blank"
                              rel="noreferrer"
                              className="text-cyan-700 underline"
                            >
                              原記錄來源
                            </a>
                          )}
                        </details>
                      )}
                      <p>原因：{item.reason}</p>
                      {item.status !== 'verified' && (
                        <p>待處理：{item.next_action}</p>
                      )}
                      {item.date_scope && (
                        <p>日期核對範圍：{item.date_scope}</p>
                      )}
                      {item.event_date && (
                        <p>文件明示活動日期：{item.event_date}</p>
                      )}
                      <p>目前來源：{item.current_source || '未提供'}</p>
                      {item.identity_source_url && (
                        <a
                          href={item.identity_source_url}
                          target="_blank"
                          rel="noreferrer"
                          className="mr-3 text-cyan-700 underline"
                        >
                          官方核對資料
                        </a>
                      )}
                      {item.source_url && (
                        <a
                          href={item.source_url}
                          target="_blank"
                          rel="noreferrer"
                          className="text-cyan-700 underline"
                        >
                          查看原始連結
                        </a>
                      )}
                    </div>
                  ))}
              </div>
              <div className="mt-3 flex items-center gap-3 text-sm">
                <Button
                  size="sm"
                  variant="outline"
                  disabled={speechPage === 0}
                  onClick={() => setSpeechPage(speechPage - 1)}
                >
                  上一頁
                </Button>
                <span>
                  {speechPage + 1} /{' '}
                  {Math.max(1, Math.ceil(speeches.length / 30))}
                </span>
                <Button
                  size="sm"
                  variant="outline"
                  disabled={(speechPage + 1) * 30 >= speeches.length}
                  onClick={() => setSpeechPage(speechPage + 1)}
                >
                  下一頁
                </Button>
              </div>
            </div>
          </>
        )}
      </CardContent>
    </Card>
  );
}
