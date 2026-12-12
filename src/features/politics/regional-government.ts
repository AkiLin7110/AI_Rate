import type { OfficialSource } from '../workspace/workspace-types';
import {
  partyValueLabel,
  verifiedPersonalParty,
} from '../regions/regional-party-data';
import { regionalPartyColor } from '../regions/regional-map-colors';
import {
  englandStatisticalRegionsSource,
  regionalGovernments,
} from './regional-government-reference';
import type { RegionalReviewMarket } from '../workspace/workspace-types';

export type GovernmentEntry = {
  code: string;
  name: string;
  value: string;
  kind: string;
  status: 'value' | 'executive' | 'missing' | 'not-applicable';
  sources: OfficialSource[];
  date?: string;
  note?: string;
};

export type GovernmentRegion = {
  id: string;
  name: string;
  entries: GovernmentEntry[];
};

type PartyRow = RegionalReviewMarket['politics'][number];

export function governmentEntry(
  country: string,
  code: string,
  name: string,
  row?: PartyRow,
): GovernmentEntry {
  const government = regionalGovernments[country]?.[code];
  if (government)
    return {
      code,
      name,
      value: government.value,
      kind: government.kind ?? '執政黨／聯盟',
      status: government.kind === '市長當選黨別' ? 'executive' : 'value',
      date: government.date,
      note: government.note,
      sources: government.statusSource
        ? [government.source, government.statusSource]
        : [government.source],
    };

  if (country === 'UK' && /^UK[C-K]$/.test(code))
    return {
      code,
      name,
      value: '無同層級單一地方政府',
      kind: '統計區',
      status: 'not-applicable',
      sources: [englandStatisticalRegionsSource],
    };

  if (row && verifiedPersonalParty(row)) {
    const isGovernor = country === 'US' && row.office === 'Governor';
    return {
      code,
      name,
      value: row.party === 'Democrat' ? 'Democratic' : row.party!,
      kind: isGovernor
        ? '州長黨籍'
        : country === 'EA'
          ? '僅核實成員國代表黨籍'
          : '僅核實首長黨籍',
      status: isGovernor ? 'value' : 'executive',
      date: row.checked_at,
      sources: row.party_sources?.length
        ? row.party_sources
        : [{ name: '首長黨籍來源', url: row.party_source_url! }],
    };
  }

  if (
    country === 'US' &&
    code === '11' &&
    row?.party_basis === 'election_party' &&
    row.party &&
    row.party_source_url
  )
    return {
      code,
      name,
      value: row.party,
      kind: '市長當選黨別',
      status: 'executive',
      date: row.checked_at,
      sources: [{ name: '現任市長當選黨別來源', url: row.party_source_url }],
    };

  if (row?.party && row.party_source_url)
    return {
      code,
      name,
      value: row.party,
      kind: `僅核實${partyValueLabel(row)}`,
      status: 'executive',
      date: row.checked_at,
      sources: [{ name: '政治身分來源', url: row.party_source_url }],
    };

  return {
    code,
    name,
    value: '執政黨待核實',
    kind: '',
    status: 'missing',
    sources: row ? [{ name: row.source_name, url: row.source_url }] : [],
  };
}

const unknown = { fill: '#cbd5e1', label: '待核實／無同層級政府' };
const multiple = { fill: '#fbbf24', label: '多行政單位，分列查閱' };
const onlyExecutive = { fill: '#9caec2', label: '僅列首長黨籍或其他政治身分' };

export function governmentMapColors(regions: GovernmentRegion[]) {
  const parties = [
    ...new Set(
      regions.flatMap(({ entries }) =>
        entries.length === 1 && entries[0].status === 'value'
          ? [entries[0].value]
          : [],
      ),
    ),
  ].sort();
  const palette = new Map(
    parties.map((party, i) => [
      party,
      { label: party, fill: regionalPartyColor(party, i) },
    ]),
  );
  const counts = new Map<
    string,
    { label: string; fill: string; count: number }
  >();
  const paints = new Map(
    regions.map(({ id, entries }) => {
      const [single] = entries;
      const color =
        entries.length > 1
          ? multiple
          : single.status === 'value'
            ? palette.get(single.value)!
            : single.status === 'executive'
              ? onlyExecutive
              : unknown;
      const count = counts.get(color.label)?.count ?? 0;
      counts.set(color.label, { ...color, count: count + 1 });
      return [id, color.fill];
    }),
  );
  return {
    paints,
    legend: [...counts.values()].sort(
      (a, b) => b.count - a.count || a.label.localeCompare(b.label),
    ),
  };
}
