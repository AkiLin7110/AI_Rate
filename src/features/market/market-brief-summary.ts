import type { BriefItem, BriefRegion } from './market-brief-types';

export const BRIEF_REGIONS: BriefRegion[] = ['Global', 'UK', 'EUR', 'Asia'];

export function inBriefRegion(item: BriefItem, region: BriefRegion) {
  return (
    region === 'Global' || (item.regions || [item.region]).includes(region)
  );
}

const normalize = (text: string) => text.replace(/\s+/g, ' ').trim();

export function briefSummaryText(item: BriefItem): string | null {
  const text = normalize(item.summary);
  if (
    item.delivery === 'google_news' ||
    !text ||
    text === normalize(item.title)
  )
    return null;
  // Keep complete source sentences, including decimals and abbreviations.
  const segments = new Intl.Segmenter('en', { granularity: 'sentence' });
  return [...segments.segment(text)]
    .slice(0, 2)
    .map((part) => part.segment)
    .join('')
    .trim();
}

export function summarizeBriefMarket(items: BriefItem[], region: BriefRegion) {
  const news = items.filter((item) => inBriefRegion(item, region));
  const dated = [...news].sort((a, b) => {
    const date = (value: string) => {
      const time = Date.parse(value);
      return Number.isFinite(time) ? time : 0;
    };
    return (
      date(b.published_at) - date(a.published_at) || a.id.localeCompare(b.id)
    );
  });
  const extracts = dated.map((item) => ({
    item,
    text: briefSummaryText(item),
  }));
  const withSummary = extracts.filter((entry) => entry.text !== null);
  const titleOnly = extracts.filter((entry) => entry.text === null);
  return {
    region,
    count: news.length,
    sourceCount: new Set(news.map((item) => item.source_name)).size,
    summaryCount: withSummary.length,
    latestAt: dated[0]?.published_at ?? null,
    highlights: [...withSummary, ...titleOnly].slice(0, 3),
  };
}
