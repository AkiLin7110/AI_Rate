import type { SurpriseRecord } from './desk-types';

const releases = {
  '2026-11-10': ['20:10', 'cpi_11102026'],
  '2026-12-04': ['19:50', 'empsit_12042026'],
  '2026-12-10': ['20:30', 'cpi_12102026'],
};

function observation(
  day: keyof typeof releases,
  indicator: string,
  previous: number,
  consensus: number,
  actual: number,
  extra: Partial<SurpriseRecord> = {},
): SurpriseRecord {
  return {
    market: 'US',
    indicator,
    period: day === '2026-11-10' ? '2026-10' : '2026-11',
    unit: '%',
    releaseAt: day + 'T21:30',
    consensusAt: day + 'T' + releases[day][0],
    source:
      'Scotiabank Daily Points ' + day + ' · BLS 首發 ' + releases[day][1],
    previous,
    consensus,
    actual,
    revised: null,
    high: null,
    low: null,
    sd: null,
    direction: 1,
    policyLabel: null,
    two5: null,
    two30: null,
    two120: null,
    twoClose: null,
    ten5: null,
    ten30: null,
    ten120: null,
    tenClose: null,
    policy5: null,
    policy30: null,
    policy120: null,
    policyClose: null,
    ...extra,
  };
}
export const surpriseHistory = [
  observation('2026-11-10', 'CPI-U 季調月增率', 0.6, 0.3, 0.4),
  observation('2026-11-10', '核心 CPI 季調月增率', 0.3, 0.2, 0.3),
  observation('2026-12-04', '失業率（季調）', 4.1, 4.1, 4.0, { direction: -1 }),
  observation('2026-12-04', '非農就業季調月增', 165, 90, -6, {
    unit: '千人',
    revised: 144,
    low: 39,
    high: 210,
  }),
  observation('2026-12-10', 'CPI-U 季調月增率', 0.4, -0.1, -0.1),
  observation('2026-12-10', '核心 CPI 季調月增率', 0.3, 0.2, 0.2),
];
export const surpriseSources = (
  <span className="[&_a]:underline">
    2026 年美國六筆公布。共識時間採 Scotiabank
    報告時間，調查截止時間、標準差及事件窗行情未核實。
    {Object.entries(releases).map(([day, [, id]]) => (
      <span className="inline-block mr-2" key={day}>
        {day.slice(5)}{' '}
        <a
          href={
            'https://www.scotiabank.com/content/dam/scotiabank/sub-brands/scotiabank-economics/english/documents/daily-points/dailypoints' +
            day.replaceAll('-', '') +
            '.pdf#page=1'
          }
          target="_blank"
          rel="noreferrer"
        >
          共識
        </a>{' '}
        ／
        <a
          href={'https://www.bls.gov/news.release/archives/' + id + '.htm'}
          target="_blank"
          rel="noreferrer"
        >
          BLS 初值
        </a>
      </span>
    ))}
  </span>
);
