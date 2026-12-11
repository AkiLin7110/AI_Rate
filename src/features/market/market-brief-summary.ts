import type { BriefItem, BriefRegion } from './market-brief-types';

export const BRIEF_REGIONS: BriefRegion[] = ['Global', 'UK', 'EUR', 'Asia'];

export function inBriefRegion(item: BriefItem, region: BriefRegion) {
  return (
    region === 'Global' || (item.regions || [item.region]).includes(region)
  );
}
