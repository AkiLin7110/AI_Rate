export const investorLabels = {
  funds: '槓桿基金',
  managers: '資產管理人',
  dealers: '交易商',
  other: '其他申報者',
  nonreportable: '非申報者',
};
export type Investor = keyof typeof investorLabels;
export const investors = Object.keys(investorLabels) as Investor[];
export type WindowSize = 52 | 156;

export type WeeklyPositions = {
  date: string;
  oi: number;
  long4: number | null;
  short4: number | null;
  positions: Record<Investor, [number, number]>;
};

export type TreasuryContract = {
  code: string;
  name: string;
  history: WeeklyPositions[];
};

export type PositioningData = { asOf: string; contracts: TreasuryContract[] };

function breakdown(week: WeeklyPositions, investor: Investor) {
  const [long, short] = week.positions[investor];
  const net = long - short;
  return { date: week.date, long, short, net, share: (net / week.oi) * 100 };
}

// Compare within one contract and group. Exclude the latest observation,
// and split ties equally so a flat series always ranks at the midpoint.
function percentile(current: number, prior: number[]) {
  let rank = 0;
  for (const value of prior)
    rank += value < current ? 1 : value === current ? 0.5 : 0;
  return (rank / prior.length) * 100;
}

function crowding(rank: number | null, net: number) {
  if (rank == null) return '樣本不足';
  if (rank <= 10) return net < 0 ? '空方擁擠' : '相對低位';
  if (rank >= 90) return net > 0 ? '多方擁擠' : '相對高位';
  return '區間內';
}

export function summarizePosition(
  contract: TreasuryContract,
  investor: Investor,
  size: WindowSize,
) {
  const history = contract.history.slice(-size - 1);
  const current = history.at(-1)!;
  const weeks = history.map((week) => breakdown(week, investor));
  const point = weeks.at(-1)!;
  const previous = weeks.at(-2);
  const gap = previous
    ? (Date.parse(point.date) - Date.parse(previous.date)) / 86_400_000
    : NaN;
  const change =
    previous && gap >= 5 && gap <= 9 ? point.net - previous.net : null;
  const prior = weeks.slice(0, -1).map((week) => week.share);
  const rank = prior.length === size ? percentile(point.share, prior) : null;
  return {
    ...point,
    current,
    contract,
    investor,
    change,
    rank,
    signal: crowding(rank, point.net),
    weeks,
  };
}

export type PositionSummary = ReturnType<typeof summarizePosition>;
