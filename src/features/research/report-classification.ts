import { textValue } from '../../shared/dashboard-helpers';

export const REPORT_ASSETS = [
  ['BOND', 'bond', '債券利率'],
  ['FX', 'fx', '外匯／EM'],
  ['FX_SWAP', 'fx_swap', 'FX Swap'],
  ['FOREX', 'forex', 'FOREX'],
  ['EQUITY', 'equity', '股票'],
  ['MACRO', 'macro', '總經'],
  ['MULTI', 'multi_asset', '跨資產'],
] as const;

export function matchesReportAsset(
  asset: string,
  value: unknown,
  report?: Record<string, unknown>,
) {
  if (report && isScReport(report)) {
    const labels = officialLabels(report, 'source_asset_classes');
    if (asset === 'FX' && labels.includes('FX')) return true;
    if (asset === 'BOND' && labels.some((v) => v === 'Rate' || v === 'Rates'))
      return true;
  }
  const code = textValue(value, 'bond').toLowerCase();
  return (
    asset === 'ALL' ||
    REPORT_ASSETS.some(([key, ac]) => key === asset && ac === code)
  );
}

export function reportAssetLabel(value: unknown) {
  const code = textValue(value).toLowerCase();
  if (code === 'unclassified') return '未分類';
  return (
    REPORT_ASSETS.find(([, ac]) => ac === code)?.[2] ||
    textValue(value, '未分類')
  );
}

export function isBofaReport(report: Record<string, unknown>) {
  if (/\bbofa\b|\bbaml\b|bank of america/i.test(textValue(report.source_name)))
    return true;
  if (textValue(report.id).startsWith('download-bofa-')) return true;
  try {
    return ['rsch.baml.com', 'research1.ml.com', 'markets.ml.com'].includes(
      new URL(textValue(report.source_url)).hostname,
    );
  } catch {
    return false;
  }
}

export function isCitiReport(report: Record<string, unknown>) {
  if (/\bciti\b|\bcitigroup\b/i.test(textValue(report.source_name)))
    return true;
  if (textValue(report.id).startsWith('download-citi-')) return true;
  try {
    return [
      'citivelocity.com',
      'www.citivelocity.com',
      'content.citivelocity.com',
    ].includes(new URL(textValue(report.source_url)).hostname);
  } catch {
    return false;
  }
}

export function isWebOriginal(report: Record<string, unknown>) {
  return report.original_format === 'html';
}

export function isBnpReport(report: Record<string, unknown>) {
  if (/\bbnp(?:p| paribas)?\b/i.test(textValue(report.source_name)))
    return true;
  if (textValue(report.id).startsWith('download-bnp-')) return true;
  try {
    return (
      new URL(textValue(report.source_url)).hostname ===
      'markets360.bnpparibas.com'
    );
  } catch {
    return false;
  }
}

export type OfficialClassification =
  | 'source_asset_classes'
  | 'source_publication_types';
export function officialLabels(
  report: Record<string, unknown>,
  field: OfficialClassification,
) {
  let value = report[field] ?? report[field + '_json'];
  if (typeof value === 'string') {
    try {
      value = JSON.parse(value);
    } catch {
      return [];
    }
  }
  if (!Array.isArray(value)) return [];
  return [
    ...new Set(
      value
        .map((v) =>
          typeof v === 'string' ? v : v && typeof v === 'object' ? v.label : '',
        )
        .filter(
          (v): v is string =>
            typeof v === 'string' &&
            Boolean(v.trim()) &&
            v.toUpperCase() !== 'ALL',
        )
        .map((v) => v.trim()),
    ),
  ].sort((a, b) => a.localeCompare(b));
}
export function matchesOfficial(
  report: Record<string, unknown>,
  field: OfficialClassification,
  selected: string[],
) {
  const labels = officialLabels(report, field);
  return selected.includes('ALL') || selected.some((v) => labels.includes(v));
}
export function toggleOfficial(selected: string[], value: string) {
  if (value === 'ALL') return ['ALL'];
  const next = selected.filter((v) => v !== 'ALL' && v !== value);
  if (!selected.includes(value)) next.push(value);
  return next.length ? next : ['ALL'];
}

export function isScReport(report: Record<string, unknown>) {
  if (/\bstandard\s+chartered\b|渣打/i.test(textValue(report.source_name)))
    return true;
  if (textValue(report.id).startsWith('download-sc-')) return true;
  try {
    return new URL(textValue(report.source_url)).hostname === 'research.sc.com';
  } catch {
    return false;
  }
}
