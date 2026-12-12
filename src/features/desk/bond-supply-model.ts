export type Auction = {
  auction: string;
  announcement: string;
  close: string | null;
  issue: string;
  cusip: string;
  kind: 'Nominal' | 'Bill' | 'CMB' | 'TIPS' | 'FRN';
  tenor: string;
  reopening: boolean | null;
  offer: number;
  result: boolean;
  rate: number | null;
  cover: number | null;
  dealer: number | null;
  direct: number | null;
  indirect: number | null;
};

export type BondSupplyData = {
  asOf: string;
  observedOn: string;
  rows: Auction[];
};

export function seriesName(row: Auction) {
  return row.kind === 'Nominal' ? row.tenor : row.kind + ' ' + row.tenor;
}

export function yieldName(kind: Auction['kind']) {
  if (kind === 'Bill' || kind === 'CMB') return '得標貼現率';
  if (kind === 'FRN') return '得標折現利差';
  if (kind === 'TIPS') return '得標實質殖利率';
  return '得標殖利率';
}

export function supplyTotals(data: BondSupplyData) {
  const results = data.rows.filter((row) => row.result);
  const announced = data.rows
    .filter((row) => !row.result)
    .sort((a, b) => a.auction.localeCompare(b.auction) || a.offer - b.offer);
  const today = Date.parse(data.observedOn);
  const sum = (rows: Auction[]) => rows.reduce((n, r) => n + r.offer, 0);
  const past = (from: number, to: number) =>
    sum(
      results.filter((r) => {
        const age = (today - Date.parse(r.auction)) / 86_400_000;
        return age >= from && age < to;
      }),
    );
  const series = Array.from(new Set(results.map(seriesName))).sort((a, b) =>
    a.localeCompare(b, 'en', { numeric: true }),
  );
  return {
    announced,
    awaiting: sum(announced),
    last30: past(0, 30),
    prior30: past(30, 60),
    series,
  };
}

export function demandHistory(rows: Auction[], series: string) {
  const history = rows
    .filter((row) => row.result && seriesName(row) === series)
    .sort((a, b) => b.auction.localeCompare(a.auction));
  const latest = history[0];
  const prior = history.slice(1, 7);
  function compare(metric: 'cover' | 'indirect' | 'dealer') {
    const values = prior.map((p) => p[metric]).filter((n) => n != null);
    const value = latest?.[metric];
    if (value == null || values.length !== 6) return null;
    return value - values.reduce((a, b) => a + b, 0) / 6;
  }
  return {
    latest,
    history,
    rateBp:
      latest?.rate != null && prior[0]?.rate != null
        ? (latest.rate - prior[0].rate) * 100
        : null,
    cover: compare('cover'),
    dealer: compare('dealer'),
    indirect: compare('indirect'),
  };
}
