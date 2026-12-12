import type { RegionalReviewMarket } from '../workspace/workspace-types';
type PoliticalRow = RegionalReviewMarket['politics'][number];
export function verifiedPersonalParty(row: PoliticalRow) {
  return Boolean(
    row.party &&
    row.party_source_url &&
    ![
      'parliamentary_group',
      'coalition',
      'election_party',
      'political_movement',
    ].includes(row.party_basis || 'party'),
  );
}
export function partyEvidenceLabel(row: PoliticalRow) {
  if (!row.party) return '個人黨籍待核實';
  return (
    {
      party: '已核實個人黨籍',
      independent: '已核實無黨籍',
      joint_holders: '聯任首長各自黨籍',
      parliamentary_group: '已核實議會組別；個人黨籍待核實',
      coalition: '已核實政治聯盟；不等同個人黨籍',
      election_party: '已核實本任選舉黨別；不等同現時黨員名冊',
      political_movement: '已核實政治運動；非正式黨籍證據',
    } as const
  )[row.party_basis || 'party'];
}
export function partyValueLabel(row: PoliticalRow) {
  return row.party_basis === 'parliamentary_group'
    ? '議會組別'
    : row.party_basis === 'coalition'
      ? '政治聯盟'
      : row.party_basis === 'election_party'
        ? '本任選舉黨別'
        : row.party_basis === 'political_movement'
          ? '政治運動'
          : '黨籍';
}
