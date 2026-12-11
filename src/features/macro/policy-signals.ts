import type { classifyCurrentRegime, PolicySignal } from './regime-classifier';

export const policySignalStyles: Record<
  PolicySignal,
  { label: string; tone: string }
> = {
  tightening: {
    label: '偏緊縮',
    tone: 'border-rose-200 bg-rose-100 text-rose-950',
  },
  easing: {
    label: '偏寬鬆',
    tone: 'border-emerald-200 bg-emerald-100 text-emerald-950',
  },
  balanced: {
    label: '中性觀察',
    tone: 'border-slate-200 bg-slate-50 text-slate-700',
  },
  mixed: {
    label: '訊號分歧',
    tone: 'border-amber-200 bg-amber-100 text-amber-950',
  },
  unavailable: {
    label: '資料不足',
    tone: 'border-slate-200 bg-slate-100 text-slate-500',
  },
};

export function policyOutlook(
  regime: ReturnType<typeof classifyCurrentRegime>,
): PolicySignal {
  if (
    !regime ||
    regime.id === 'insufficient' ||
    regime.evidence
      .slice(0, 2)
      .some((item) => item.policySignal === 'unavailable')
  )
    return 'unavailable';
  if (regime.id === 'reflation') return 'tightening';
  if (['disinflation', 'slowdown', 'soft-landing'].includes(regime.id))
    return 'easing';
  return 'mixed';
}
