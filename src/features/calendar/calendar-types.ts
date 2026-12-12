export const calendarCountries = [
  'US',
  'UK',
  'EA',
  'DE',
  'FR',
  'IT',
  'ES',
] as const;
export type CalendarCountry = (typeof calendarCountries)[number];
export const calendarTypes = {
  economic: '經濟數據發布',
  'central-bank': '央行會議',
  fiscal: '財政',
  auction: '標售',
  election: '選舉',
  wages: '調薪協商與協約到期',
} as const;
export type CalendarType = keyof typeof calendarTypes;
export type CalendarSource = { name: string; url: string };
export type CalendarCandidate = {
  id: string;
  country: CalendarCountry;
  appliesTo?: CalendarCountry[];
  type: CalendarType;
  title: string;
  detail: string;
  date?: string;
  endDate?: string;
  precision: 'day' | 'month';
  status: 'published' | 'tentative' | 'unverified' | 'cancelled' | 'superseded';
  dateVerification: 'verified' | 'pending';
  checkedAt: string;
  sources: CalendarSource[];
  dateEvidence: string;
};
export type CalendarEvent = CalendarCandidate & { date: string };
