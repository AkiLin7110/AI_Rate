export type MacroGuideHistoryPoint = {
  period: string;
  value: number | null;
  status?: string;
  unit?: string;
  source_url?: string;
  source_flags?: string;
  release_vintage?: string;
  calculation?: { cutoff_period?: string } | null;
};

export type MacroGuideSeries = {
  country?: string;
  category: string;
  seriesId: string;
  label: string;
  value: number | null;
  unit: string;
  period: string;
  cutoffPeriod?: string;
  sourceUrl?: string;
  status?: string;
  sourceFlags?: string;
  releaseVintage?: string;
  history: MacroGuideHistoryPoint[];
};

type Direction = 'up' | 'down' | 'flat' | 'unknown';
export type PolicySignal =
  | 'tightening'
  | 'easing'
  | 'balanced'
  | 'mixed'
  | 'unavailable';
export type RegimeEvidence = {
  label: string;
  value: string;
  reading: string;
  indicator: string;
  period: string;
  sourceUrl?: string;
  signal: 'hot' | 'cool' | 'neutral' | 'warning';
  policySignal: PolicySignal;
  valueAvailable?: boolean;
  unavailableReason?: string;
  statusNote?: string;
  releaseVintage?: string;
};
type CurrentRegime = {
  id:
    | 'insufficient'
    | 'mixed'
    | 'reflation'
    | 'disinflation'
    | 'slowdown'
    | 'stagflation'
    | 'soft-landing';
  name: string;
  shortName: string;
  confidence: '高' | '中等' | '低';
  summary: string;
  policyRead: string;
  invalidation: string;
  tone: string;
  evidence: RegimeEvidence[];
  limitations: string[];
};

const usable = (value: number | null): value is number =>
  typeof value === 'number' && Number.isFinite(value);
const verified = (status?: string) => status === 'verified';
const epsilon = 1e-8;

export function taipeiSnapshotDate(asOf?: string): string | undefined {
  if (!asOf) return undefined;
  const date = new Date(asOf);
  return Number.isNaN(date.getTime())
    ? undefined
    : new Intl.DateTimeFormat('en-CA', {
        timeZone: 'Asia/Taipei',
        year: 'numeric',
        month: '2-digit',
        day: '2-digit',
      }).format(date);
}

// Period dates represent observation ends, not release dates. YTD requires its actual cutoff.
export function periodMonth(period: string): number | null {
  if (/YTD/i.test(period)) return null;
  const quarter = /^(\d{4})-?Q([1-4])$/.exec(period);
  if (quarter) return Number(quarter[1]) * 12 + Number(quarter[2]) * 3 - 1;
  const month = /^(\d{4})-(\d{2})(?:\/(\d{2}))?(?:-\d{2})?$/.exec(period);
  if (!month) return null;
  const m = Number(month[3] ?? month[2]);
  return m >= 1 && m <= 12 ? Number(month[1]) * 12 + m - 1 : null;
}

const isYtd = (series?: MacroGuideSeries) =>
  Boolean(
    series &&
    (/YTD/i.test(series.period) || series.seriesId.startsWith('MACRO_')),
  );
export function seriesTrend(series?: MacroGuideSeries, threshold = 0.15) {
  const unknown = {
    direction: 'unknown' as Direction,
    delta: null as number | null,
    description: '短期歷史不足',
    count: 0,
  };
  if (!series || !usable(series.value) || isYtd(series))
    return {
      ...unknown,
      description: isYtd(series)
        ? '年度／YTD：不推算短期動能'
        : unknown.description,
    };
  const end = periodMonth(series.period);
  if (end === null) return unknown;
  const points = new Map<number, number | null>();
  for (const point of series.history) {
    const month = periodMonth(point.period);
    if (month !== null && month <= end)
      points.set(
        month,
        usable(point.value) && verified(point.status) ? point.value : null,
      );
  }
  points.set(end, series.value);
  const sorted = [...points.entries()].sort((a, b) => a[0] - b[0]).slice(-3);
  const quarterly = /^\d{4}-?Q[1-4]$/.test(series.period);
  const spacing = quarterly ? 3 : 1;
  if (
    sorted.length < 2 ||
    sorted.some((p) => p[1] === null) ||
    sorted.some((p, i) => i > 0 && p[0] - sorted[i - 1][0] !== spacing)
  )
    return unknown;
  const delta = series.value - sorted[0][1]!;
  const direction: Direction =
    delta > threshold + epsilon
      ? 'up'
      : delta < -threshold - epsilon
        ? 'down'
        : 'flat';
  return {
    direction,
    delta,
    count: sorted.length,
    description: `${sorted.length}期比較 ${delta > 0 ? '+' : ''}${delta.toFixed(1)}${series.unit.includes('%') ? 'pp' : '點'}（${quarterly ? '季' : '月'}頻）`,
  };
}

function display(series?: MacroGuideSeries) {
  if (!series || !usable(series.value)) return '缺值';
  return `${series.value.toLocaleString('en-US', { maximumFractionDigits: 1 })}${series.unit.includes('%') ? '%' : series.unit.includes('balance') ? ' balance' : ' 點'}`;
}

export function policyDataGapReason(
  series: MacroGuideSeries | undefined,
  asOf?: string,
  needsTrend = false,
): string | undefined {
  if (!series) return '尚無可用主序列';
  if (!usable(series.value))
    return `最新觀測缺值或數值無效（${series.period}）`;
  if (!verified(series.status)) return `資料尚未核實（${series.period}）`;
  const snapshot = taipeiSnapshotDate(asOf);
  const now = snapshot ? periodMonth(snapshot) : null;
  if (now === null) return '缺少有效資料快照日期，無法確認時效';
  if (isYtd(series) || /^\d{4}$/.test(series.period))
    return '僅有年度／YTD資料，無法判斷近期方向';
  const end = periodMonth(series.period);
  if (end === null) return `統計期間無效（${series.period}）`;
  if (end > now) return `統計期間 ${series.period} 晚於資料快照 ${snapshot}`;
  const quarterly = /Q[1-4]$/.test(series.period);
  const tolerance = quarterly ? 6 : 4;
  if (now - end > tolerance)
    return `資料期間過舊（${series.period}；距快照 ${now - end} 個月，${quarterly ? '季' : '月'}資料最多 ${tolerance} 個月）`;
  if (needsTrend && seriesTrend(series).direction === 'unknown')
    return '短期歷史不足或不連續：需至少 2 期連續已核實資料，且最近 3 期不可有缺值或斷期';
  return undefined;
}

// Used for absent anchors and empty regimes, where no selected evidence exists.
export function policyCategoryGapReason(
  category: string,
  input: MacroGuideSeries[],
  asOf?: string,
): string {
  const labels: Record<string, string> = {
    inflation: '通膨',
    growth: '成長',
    employment: '就業',
    wages: '薪資',
    surveys: '調查',
  };
  const candidates = input.filter((s) => s.category === category);
  if (!candidates.length) return `尚無${labels[category] ?? category}資料`;
  if (category === 'surveys') {
    const recognized = candidates.filter((s) =>
      /CBI_|IFO_|PMI|ISM|ECONOMIC_SENTIMENT|UMICH_|NYFED_SCE|SPF_LONG_TERM|DMP_1Y_CPI|DMP_OUTPUT_PRICES/.test(
        s.seriesId,
      ),
    );
    if (!recognized.length) return '缺少可用的景氣或通膨預期調查主序列';
    return (
      [
        ...new Set(
          recognized
            .map((s) =>
              policyDataGapReason(
                s,
                asOf,
                !(s.unit.includes('balance') || /PMI|ISM/.test(s.seriesId)),
              ),
            )
            .filter(Boolean),
        ),
      ].join('；') || '調查缺少可判讀的近期訊號'
    );
  }
  const latest = [...candidates].sort(
    (a, b) =>
      (periodMonth(b.cutoffPeriod ?? b.period) ?? -Infinity) -
      (periodMonth(a.cutoffPeriod ?? a.period) ?? -Infinity),
  )[0];
  return (
    policyDataGapReason(latest, asOf, category !== 'growth') ??
    `缺少可用的${labels[category] ?? category}判讀主序列`
  );
}

export function classifyCurrentRegime(
  code: string,
  input: MacroGuideSeries[],
  asOf?: string,
): CurrentRegime | null {
  const series = input.filter(
    (s) =>
      (!s.country || s.country === code) &&
      usable(s.value) &&
      verified(s.status),
  );
  if (!series.length) return null;
  const snapshot = taipeiSnapshotDate(asOf);
  const now = snapshot ? periodMonth(snapshot) : null;
  const stale = (s?: MacroGuideSeries) => {
    if (!s || now === null) return false;
    const end = periodMonth(s.cutoffPeriod ?? s.period);
    const tolerance = isYtd(s) ? 4 : /Q[1-4]$/.test(s.period) ? 6 : 4;
    return end !== null && now - end > tolerance;
  };
  const future = (s?: MacroGuideSeries) => {
    const end = s ? periodMonth(s.cutoffPeriod ?? s.period) : null;
    return now !== null && end !== null && end > now;
  };
  const current = (s?: MacroGuideSeries) => !policyDataGapReason(s, asOf);
  // Availability precedes indicator preference. Never join histories across measures.
  const select = (
    candidates: Array<MacroGuideSeries | undefined>,
    needsTrend = false,
    preferOrder = false,
  ) => {
    const rank = (s: MacroGuideSeries) =>
      current(s)
        ? needsTrend && seriesTrend(s).direction === 'unknown'
          ? 1
          : 0
        : isYtd(s)
          ? 3
          : 2;
    return candidates
      .filter((s): s is MacroGuideSeries => Boolean(s))
      .sort(
        (a, b) =>
          rank(a) - rank(b) ||
          (preferOrder ? candidates.indexOf(a) - candidates.indexOf(b) : 0) ||
          (periodMonth(b.cutoffPeriod ?? b.period) ?? -Infinity) -
            (periodMonth(a.cutoffPeriod ?? a.period) ?? -Infinity) ||
          candidates.indexOf(a) - candidates.indexOf(b),
      )[0];
  };
  const find = (ids: string[], needsTrend = false) =>
    select(
      ids.flatMap((id) => series.filter((s) => s.seriesId === id)),
      needsTrend,
    );
  const fallback = (category: string) =>
    select(series.filter((s) => s.category === category && isYtd(s)));
  const headline =
    code === 'US'
      ? find(['PCE_US_ALL', 'CPI_US_ALL'], true)
      : code === 'UK'
        ? find(['CPI_UK'], true)
        : code === 'EA'
          ? find(['HICP_EA_ALL'], true)
          : find([`HICP_${code}_ALL`, `${code}_HICP`, `CPI_${code}`], true);
  const core =
    code === 'US'
      ? find(['PCE_US_CORE', 'CPI_US_CORE'], true)
      : code === 'UK'
        ? find(['CPI_UK_CORE'], true)
        : code === 'EA'
          ? find(['HICP_EA_CORE'], true)
          : find([`HICP_${code}_CORE`, `CPI_${code}_CORE`], true);
  const inflation = select([core, headline, fallback('inflation')], true, true);
  const gdp = find([`${code}_GDP`, `${code}_GDP_MONTHLY`]);
  const growth = gdp ?? fallback('growth');
  const unemployment = find([`${code}_UNEMPLOYMENT`], true);
  const wages =
    code === 'US'
      ? (find(['ECI_US', 'US_AHE'], true) ?? fallback('wages'))
      : (find([`${code}_WAGES`, `${code}_AWE`, 'ECB_NEGOTIATED_WAGES'], true) ??
        fallback('wages'));
  const inflationTrend = seriesTrend(inflation);
  const headlineTrend = seriesTrend(headline);
  const wageTrend = seriesTrend(wages);
  const laborTrend = seriesTrend(unemployment, 0.1);
  const limitations: string[] = [];
  if (now === null) limitations.push('缺少有效資料快照日期，無法確認時效。');
  if (!inflation) limitations.push('缺少可用消費者通膨主序列。');
  if (!growth) limitations.push('缺少可用 GDP／成長主序列。');
  if (!core) limitations.push('缺少核心通膨；無法確認內生價格持續性。');
  if (core && inflation !== core)
    limitations.push(
      `核心通膨缺少可用近期趨勢，改用${inflation?.label}；內生價格持續性待確認。`,
    );
  if (!unemployment) limitations.push('缺少可用失業率，勞市尚無法確認。');
  if (!wages) limitations.push('缺少可用薪資序列。');
  for (const s of [inflation, growth, unemployment, wages]) {
    if (!s) continue;
    if (isYtd(s)) limitations.push(`${s.label}採年度／YTD口徑，僅作背景水準。`);
    if (stale(s)) limitations.push(`${s.label}統計期間偏舊（${s.period}）。`);
    if (future(s)) limitations.push(`${s.label}期間晚於資料快照。`);
    if (!isYtd(s) && periodMonth(s.period) === null)
      limitations.push(`${s.label}缺少有效統計期間。`);
  }
  if (inflation && inflationTrend.direction === 'unknown')
    limitations.push('通膨缺少連續短期歷史，無法判斷升降方向。');
  if (wages && wageTrend.direction === 'unknown')
    limitations.push('薪資缺少連續短期歷史，無法確認降溫。');
  if (unemployment && laborTrend.direction === 'unknown')
    limitations.push('失業率缺少連續短期歷史，無法確認轉鬆／轉緊。');

  // Compare real GDP quarter-on-quarter; convert US SAAR to an unannualised quarter first.
  const growthIsYtd = isYtd(growth);
  const monthly = growth?.unit.includes('m/m');
  const quarterlyGrowth =
    growth && usable(growth.value) && growth.unit.includes('SAAR')
      ? ((1 + growth.value / 100) ** 0.25 - 1) * 100
      : growth?.value;
  const growthState = !growth
    ? 'unknown'
    : growthIsYtd
      ? growth.value! < 0.5
        ? 'weak'
        : growth.value! >= 1.5
          ? 'strong'
          : 'modest'
      : quarterlyGrowth! <= 0
        ? 'weak'
        : quarterlyGrowth! >= (monthly ? 0.3 : 0.5)
          ? 'strong'
          : 'modest';
  const growthSeries = series.filter(
    (s) =>
      s.category === 'growth' &&
      !isYtd(s) &&
      !stale(s) &&
      !future(s) &&
      /INDUSTRIAL_PRODUCTION|RETAIL_TRADE|RETAIL_SALES/.test(s.seriesId),
  );
  const negative = growthSeries.filter((s) => s.value! < 0).length;
  const breadthWeak =
    growthSeries.length >= 2 && negative === growthSeries.length;
  const nominalRetail = growthSeries.some((s) =>
    s.unit.includes('current-dollar'),
  );
  if (nominalRetail)
    limitations.push('零售含名目金額，不能單獨當成實質需求成長。');
  const activity = series.filter(
    (s) =>
      s.category === 'surveys' &&
      !stale(s) &&
      !future(s) &&
      /CBI_|IFO_|PMI|ISM|ECONOMIC_SENTIMENT/.test(s.seriesId),
  );
  const weakSurveys = activity.filter((s) =>
    s.unit.includes('balance')
      ? s.value! < 0
      : /PMI|ISM/.test(s.seriesId)
        ? s.value! < 50
        : seriesTrend(s, 0.5).direction === 'down',
  );
  const expectations = series.filter(
    (s) =>
      s.category === 'surveys' &&
      /UMICH_|NYFED_SCE|SPF_LONG_TERM|DMP_1Y_CPI|DMP_OUTPUT_PRICES/.test(
        s.seriesId,
      ) &&
      !stale(s) &&
      !future(s),
  );
  const risingExpectations = expectations.filter(
    (s) => seriesTrend(s).direction === 'up',
  );
  const weakActivity =
    activity.length >= 2 && weakSurveys.length > activity.length / 2;
  const surveyReading = activity.length
    ? `${weakSurveys.length}/${activity.length} 項景氣調查偏弱`
    : '缺少景氣調查';
  const expectationReading = expectations.length
    ? `${risingExpectations.length}/${expectations.length} 項價格／通膨預期上行`
    : '缺少通膨預期';
  if (!activity.length)
    limitations.push('缺少景氣調查，無法用領先需求訊號確認。');
  if (risingExpectations.length)
    limitations.push('通膨預期上行，與去通膨／軟著陸判斷存在張力。');
  if (
    headline &&
    core &&
    headlineTrend.direction === 'up' &&
    inflationTrend.direction !== 'up'
  )
    limitations.push('整體通膨上行而核心未同步：衝擊來源仍需分項確認。');
  if (breadthWeak && growthState !== 'weak')
    limitations.push('GDP與高頻需求方向不一致。');
  if (weakActivity && growthState !== 'weak')
    limitations.push('GDP與景氣調查方向不一致。');

  let id: CurrentRegime['id'] = 'mixed';
  let name = '轉折期 / 訊號分歧';
  let summary =
    '通膨與成長尚未形成一致組合，等待核心價格、勞市與調查進一步確認。';
  let policyRead = '政策路徑仍需由下一次通膨與需求資料校準。';
  let invalidation = '核心通膨與成長連續同向，且勞市或薪資提供確認後重判。';
  const elevated = Boolean(inflation && inflation.value! > 2.5);
  const nearTarget = Boolean(inflation && inflation.value! <= 2.5);
  const growthWeak =
    growthState === 'weak' || (breadthWeak && growthState !== 'strong');
  const criticalStale =
    stale(inflation) ||
    stale(growth) ||
    future(inflation) ||
    future(growth) ||
    Boolean(
      inflation && !isYtd(inflation) && periodMonth(inflation.period) === null,
    ) ||
    Boolean(growth && !isYtd(growth) && periodMonth(growth.period) === null);
  if (!inflation || !growth || criticalStale) {
    id = 'insufficient';
    name = '資料不足 / 尚無法判定';
    summary = '通膨或成長主序列缺少可用的近期證據，目前無法可靠分類。';
    policyRead = '先補齊同期間的通膨與實質成長資料，再解讀政策與曲線。';
  } else if (growthWeak && elevated) {
    id = 'stagflation';
    name = '滯脹風險（暫定）';
    summary =
      '價格水準偏高、需求證據偏弱；尚不能僅由此組合確認供給型衝擊或衰退。';
    policyRead = '通膨與成長風險拉扯政策；觀察核心價格與長期預期能否回落。';
    invalidation = '核心通膨持續降溫，或GDP與需求廣度恢復擴張。';
  } else if (growthWeak) {
    id = 'slowdown';
    name = '需求放緩（暫定）';
    summary = 'GDP或需求廣度偏弱，通膨較接近目標；勞市是否跟進是後續確認點。';
    policyRead =
      '若失業率上升、薪資也放緩，可能增加寬鬆壓力；前端降幅較大時曲線趨陡。';
    invalidation = 'GDP、領先調查與實質需求同步回升。';
  } else if (
    inflationTrend.direction === 'down' &&
    !weakActivity &&
    !breadthWeak
  ) {
    id = 'disinflation';
    name = '去通膨 / 軟著陸傾向（暫定）';
    summary =
      '主要消費者價格趨勢下降、實質成長仍正；是否屬良性去通膨仍需薪資與勞市確認。';
    policyRead =
      '若去通膨持續，可增加漸進寬鬆空間；實際反應取決於市場已定價的路徑。';
    invalidation = '核心價格或預期重新加速，或需求與勞市明顯轉弱。';
  } else if (
    elevated &&
    inflationTrend.direction === 'up' &&
    growthState === 'strong' &&
    !breadthWeak &&
    !weakActivity
  ) {
    id = 'reflation';
    name = '再通膨 / No landing 傾向（暫定）';
    summary = '主要消費者價格上行且實質成長仍有韌性；薪資與就業決定持續性。';
    policyRead =
      '可能削弱降息預期、提高前端利率上行壓力；曲線方向仍要看長端反應。';
    invalidation = '核心價格與薪資降溫，或實質成長與需求調查同步轉弱。';
  } else if (
    (headline &&
      core &&
      headlineTrend.direction === 'up' &&
      inflationTrend.direction !== 'up') ||
    breadthWeak ||
    weakActivity
  ) {
    summary = '整體與核心價格、GDP或需求調查出現分歧，目前保留轉折期判斷。';
    policyRead = '等待核心價格與實質需求共同確認，再評估降息時點與速度。';
  } else if (
    nearTarget &&
    inflationTrend.direction !== 'unknown' &&
    inflationTrend.direction !== 'up'
  ) {
    id = 'soft-landing';
    name = '接近軟著陸（暫定）';
    summary = '通膨接近目標且成長維持正值，需持續確認服務價格與勞市。';
    policyRead = '可觀察漸進回到中性的條件是否形成，政策速度仍取決於後續資料。';
    invalidation = '核心價格重新加速，或GDP與勞市轉弱。';
  }
  if (isYtd(inflation) && id !== 'insufficient') {
    id = 'mixed';
    name = '年度背景：訊號待確認';
    summary = `年度／YTD通膨 ${display(inflation)}、成長 ${display(growth)} 提供背景，缺少短期價格方向，尚無法確認目前Regime。`;
    policyRead = '先取得月頻CPI／HICP與核心分項，再判斷當前政策壓力。';
  }
  let confidence: CurrentRegime['confidence'] = limitations.length
    ? '中等'
    : '高';
  if (
    id === 'insufficient' ||
    id === 'mixed' ||
    growthIsYtd ||
    isYtd(inflation) ||
    inflationTrend.direction === 'unknown'
  )
    confidence = '低';
  if ([inflation, growth, wages, unemployment].some(stale)) confidence = '低';
  if (now === null) confidence = '低';
  const tone =
    id === 'reflation'
      ? 'border-rose-300 bg-rose-50 text-rose-950'
      : id === 'disinflation' || id === 'soft-landing'
        ? 'border-emerald-300 bg-emerald-50 text-emerald-950'
        : id === 'stagflation'
          ? 'border-amber-300 bg-amber-50 text-amber-950'
          : id === 'slowdown'
            ? 'border-cyan-300 bg-cyan-50 text-cyan-950'
            : 'border-slate-300 bg-slate-50 text-slate-950';
  const makeEvidence = (
    category: string,
    label: string,
    s: MacroGuideSeries | undefined,
    reading: string,
    signal: RegimeEvidence['signal'],
    policySignal: PolicySignal,
  ): RegimeEvidence => ({
    label,
    value: display(s),
    valueAvailable: current(s),
    reading,
    signal,
    policySignal: current(s) ? policySignal : 'unavailable',
    unavailableReason:
      !current(s) || policySignal === 'unavailable'
        ? s
          ? policyDataGapReason(s, asOf, category !== 'growth')
          : policyCategoryGapReason(
              category,
              input.filter((item) => !item.country || item.country === code),
              asOf,
            )
        : undefined,
    indicator: s?.label ?? '尚無可用主序列',
    period: s
      ? `${s.period}${s.cutoffPeriod ? ` · 截止 ${s.cutoffPeriod}` : ''} · ${s.unit}`
      : '—',
    sourceUrl: s?.sourceUrl,
    releaseVintage: s?.releaseVintage,
    statusNote:
      [
        s?.sourceFlags?.includes('e') ? '官方估計值' : '',
        s?.sourceFlags?.includes('p') ? '官方初值，可能修訂' : '',
      ]
        .filter(Boolean)
        .join('；') || undefined,
  });
  const trendSignal = (direction: Direction, inverse = false): PolicySignal =>
    direction === 'unknown'
      ? 'unavailable'
      : direction === 'flat'
        ? 'balanced'
        : (direction === 'up') !== inverse
          ? 'tightening'
          : 'easing';
  const currentActivity = activity.filter(
    (s) =>
      current(s) &&
      (s.unit.includes('balance') ||
        /PMI|ISM/.test(s.seriesId) ||
        seriesTrend(s, 0.5).direction !== 'unknown'),
  );
  const currentWeak = weakSurveys.filter((s) => currentActivity.includes(s));
  const currentExpectations = expectations.filter(
    (s) => current(s) && seriesTrend(s).direction !== 'unknown',
  );
  const currentRising = risingExpectations.filter(current);
  const surveysWeak = currentWeak.length > currentActivity.length / 2;
  const surveySignal: PolicySignal =
    !currentActivity.length && !currentExpectations.length
      ? 'unavailable'
      : surveysWeak && currentRising.length
        ? 'mixed'
        : currentRising.length
          ? 'tightening'
          : surveysWeak
            ? 'easing'
            : 'balanced';
  return {
    id,
    name,
    shortName: name.split('（')[0],
    confidence,
    summary,
    policyRead,
    invalidation,
    tone,
    limitations,
    evidence: [
      makeEvidence(
        'inflation',
        '通膨',
        inflation,
        `${inflationTrend.description}${headline && core ? `；整體 ${display(headline)}（${headline.period}）` : ''}`,
        elevated ? 'hot' : 'neutral',
        inflationTrend.direction === 'unknown'
          ? 'unavailable'
          : elevated && inflationTrend.direction === 'down'
            ? 'mixed'
            : elevated
              ? 'tightening'
              : trendSignal(inflationTrend.direction),
      ),
      makeEvidence(
        'growth',
        '成長',
        growth,
        `${growthState === 'strong' ? '擴張有韌性' : growthState === 'weak' ? '偏弱' : '溫和擴張'}${growthSeries.length ? `；高頻負值 ${negative}/${growthSeries.length}` : ''}`,
        growthWeak ? 'cool' : 'neutral',
        growthWeak
          ? 'easing'
          : growthState === 'strong'
            ? 'tightening'
            : 'balanced',
      ),
      makeEvidence(
        'employment',
        '勞市',
        unemployment,
        laborTrend.description,
        laborTrend.direction === 'up'
          ? 'cool'
          : laborTrend.direction === 'down'
            ? 'hot'
            : 'neutral',
        trendSignal(laborTrend.direction, true),
      ),
      makeEvidence(
        'wages',
        '薪資',
        wages,
        wageTrend.description,
        wageTrend.direction === 'up'
          ? 'hot'
          : wageTrend.direction === 'down'
            ? 'cool'
            : 'neutral',
        trendSignal(wageTrend.direction),
      ),
      {
        label: '前瞻調查',
        value: `${activity.length + expectations.length} 項`,
        indicator: '景氣與價格預期分開確認',
        period:
          [
            ...new Set([...activity, ...expectations].map((s) => s.period)),
          ].join(' / ') || '—',
        reading: `${surveyReading}；${expectationReading}`,
        signal:
          weakActivity || risingExpectations.length > 0 ? 'warning' : 'neutral',
        policySignal: surveySignal,
        unavailableReason:
          surveySignal === 'unavailable'
            ? policyCategoryGapReason(
                'surveys',
                input.filter((s) => !s.country || s.country === code),
                asOf,
              )
            : undefined,
      },
    ],
  };
}
