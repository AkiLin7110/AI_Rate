type WindInput = {
  id: string;
  direction: string;
  supporting_brokers: string[];
  opposing_brokers: string[];
  mixed_brokers: string[];
  unclassified_brokers: string[];
};

const axes: Record<
  string,
  { left: string; right: string; leftDirection: string; rightDirection: string }
> = {
  supply: {
    left: '供給壓力緩解',
    right: '供給壓力增加',
    leftDirection: '供給壓力緩解',
    rightDirection: '供給／期限溢價壓力增加',
  },
  growth: {
    left: '成長放緩',
    right: '成長韌性',
    leftDirection: '成長放緩／下行',
    rightDirection: '成長韌性／加速',
  },
  inflation: {
    left: '通膨回落',
    right: '通膨黏性／上行',
    leftDirection: '通膨回落',
    rightDirection: '通膨黏性／上行',
  },
  policy: {
    left: '寬鬆／降息',
    right: '緊縮／升息',
    leftDirection: '寬鬆／降息',
    rightDirection: '緊縮／升息',
  },
};

/** A visual encoding of source-house votes, never a forecast or probability. */
export function consensusWind(row: WindInput) {
  const axis = axes[row.id.split('-').at(-1) || ''];
  const support = row.supporting_brokers.length;
  const opposition = row.opposing_brokers.length;
  const mixed = row.mixed_brokers.length;
  const known =
    axis && [axis.leftDirection, axis.rightDirection].includes(row.direction);
  const rightWins = known && row.direction === axis.rightDirection;
  const left = known ? (rightWins ? opposition : support) : 0;
  const right = known ? (rightWins ? support : opposition) : 0;
  const classified = left + right + mixed;
  const sufficient = Boolean(known && left + right >= 2);
  const tied = sufficient && left === right;
  const showNeedle = sufficient && !tied;
  // Mixed votes dampen the net lean; unclassified votes remain visibly separate.
  const angle = showNeedle ? (70 * (right - left)) / classified : 0;
  return {
    leftLabel: axis?.left || '方向 A',
    rightLabel: axis?.right || '方向 B',
    left,
    right,
    mixed,
    unknown: row.unclassified_brokers.length,
    classified,
    angle,
    showNeedle,
    reading: !sufficient
      ? '待確認'
      : tied
        ? '雙向分歧'
        : right > left
          ? axis.right
          : axis.left,
  };
}
