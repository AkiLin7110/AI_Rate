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

export function matchesReportAsset(asset: string, value: unknown) {
  const code = textValue(value, 'bond').toLowerCase();
  return (
    asset === 'ALL' ||
    REPORT_ASSETS.some(([key, ac]) => key === asset && ac === code)
  );
}

export function reportAssetLabel(value: unknown) {
  const code = textValue(value).toLowerCase();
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
