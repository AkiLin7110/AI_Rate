import { consensusWind } from '@/features/research/consensus-gauge-model';

export function ConsensusWind({
  row,
}: {
  row: Parameters<typeof consensusWind>[0];
}) {
  const wind = consensusWind(row);
  const summary = `${wind.leftLabel} ${wind.left} 家；${wind.rightLabel} ${wind.right} 家；混合 ${wind.mixed} 家；方向未明 ${wind.unknown} 家。${wind.reading}。`;
  const point = (angle: number, radius: number) => {
    const radians = (angle * Math.PI) / 180;
    return {
      x: 120 + Math.sin(radians) * radius,
      y: 110 - Math.cos(radians) * radius,
    };
  };
  return (
    <figure
      data-testid="consensus-wind"
      data-reading={wind.reading}
      data-angle={wind.angle}
      data-needle={wind.showNeedle}
      className="min-w-0"
    >
      {/* An inline chart needs its SVG image role; an img cannot contain live vector marks. */}
      <svg
        viewBox="0 0 240 206"
        aria-label={`${wind.reading}：研報風向球`}
        className="mx-auto w-full max-w-[240px]"
      >
        <title>研報風向球</title>
        <desc>
          {summary}
          指針偏移是左右方向票數淨差除以可辨識方向及混合票數，不是預測或勝率。
        </desc>
        <circle
          cx="120"
          cy="110"
          r="86"
          fill="currentColor"
          className="text-slate-50"
        />
        <circle
          cx="120"
          cy="110"
          r="86"
          fill="none"
          stroke="currentColor"
          className="text-slate-200"
        />
        <path
          d="M 39 139 A 86 86 0 0 1 120 24 A 86 86 0 0 1 201 139"
          fill="none"
          stroke="currentColor"
          strokeWidth="7"
          className="text-cyan-100"
        />
        <path
          d="M 34 110 H 206 M 120 24 V 196"
          stroke="currentColor"
          strokeWidth="1"
          strokeDasharray="3 5"
          className="text-slate-200"
        />
        <ellipse
          cx="120"
          cy="110"
          rx="42"
          ry="86"
          fill="none"
          stroke="currentColor"
          className="text-slate-200"
        />
        <ellipse
          cx="120"
          cy="110"
          rx="86"
          ry="30"
          fill="none"
          stroke="currentColor"
          className="text-slate-200"
        />
        {[-70, -35, 0, 35, 70].map((angle) => {
          const start = point(angle, 73),
            end = point(angle, 83);
          return (
            <line
              key={angle}
              x1={start.x}
              y1={start.y}
              x2={end.x}
              y2={end.y}
              stroke="currentColor"
              strokeWidth="2"
              className="text-slate-400"
            />
          );
        })}
        {wind.showNeedle ? (
          <g
            transform={`rotate(${wind.angle} 120 110)`}
            className="text-cyan-700"
          >
            <path
              d="M 120 38 L 111 111 L 120 103 L 129 111 Z"
              fill="currentColor"
            />
            <path
              d="M 120 150 L 113 111 L 120 116 L 127 111 Z"
              fill="currentColor"
              opacity="0.3"
            />
          </g>
        ) : (
          <circle
            cx="120"
            cy="110"
            r="18"
            fill="none"
            stroke="currentColor"
            strokeDasharray="3 4"
            className="text-slate-400"
          />
        )}
        <circle
          cx="120"
          cy="110"
          r="5"
          fill="currentColor"
          className={wind.showNeedle ? 'text-cyan-700' : 'text-slate-400'}
        />
        <rect
          x="60"
          y="153"
          width="120"
          height="27"
          rx="13"
          fill="currentColor"
          className="text-slate-50"
        />
        <text
          x="120"
          y="172"
          textAnchor="middle"
          fill="currentColor"
          fontSize="13"
          fontWeight="600"
          className="text-slate-800"
        >
          {wind.reading}
        </text>
      </svg>
      <figcaption className="space-y-2 text-xs">
        <div className="grid grid-cols-2 gap-2 text-slate-600">
          <p>
            ← {wind.leftLabel}
            <span className="ml-1 font-semibold text-slate-900">
              {wind.left} 家
            </span>
          </p>
          <p className="text-right">
            {wind.rightLabel} →
            <span className="ml-1 font-semibold text-slate-900">
              {wind.right} 家
            </span>
          </p>
        </div>
        <p className="text-center text-slate-500">
          混合 {wind.mixed} 家 · 方向未明 {wind.unknown} 家
        </p>
      </figcaption>
    </figure>
  );
}
