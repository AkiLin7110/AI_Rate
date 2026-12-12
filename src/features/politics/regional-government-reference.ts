import type { OfficialSource } from '../workspace/workspace-types';

type Government = {
  value: string;
  kind?:
    | '多數派組別'
    | '市長當選黨別'
    | '權力分享政府'
    | '看守政府'
    | '少數政府';
  date: string;
  source: OfficialSource;
  statusSource?: OfficialSource;
  note?: string;
};

const germanCabinets = {
  name: 'Regierungen und Ministerien in Bund und Ländern',
  url: 'https://www.wasstehtdrin.de/regierungen',
};
const spanishGovernments = {
  name: 'Política Electoral · Gobiernos autonómicos',
  url: 'https://www.politicaelectoral.com/es/espana/gobiernos-autonomicos',
};
const cidob = {
  name: 'CIDOB · Gobiernos de la Unión Europea',
  url: 'https://www.cidob.org/sites/default/files/2026-11/Gobiernos_16_11_26.pdf#page=2',
};
const regionalCabinets = (
  rows: Record<string, string>,
  date: string,
  source: OfficialSource,
) =>
  Object.fromEntries(
    Object.entries(rows).map(([code, value]) => [
      code,
      { value, date, source },
    ]),
  );

export const regionalGovernments: Record<string, Record<string, Government>> = {
  DE: {
    ...regionalCabinets(
      {
        DE1: 'Grüne + CDU',
        DE2: 'CSU + Freie Wähler',
        DE4: 'SPD + CDU',
        DE5: 'SPD + Grüne + Die Linke',
        DE6: 'SPD + Grüne',
        DE7: 'CDU + SPD',
        DE8: 'SPD + Die Linke + Grüne',
        DE9: 'SPD + Grüne',
        DEA: 'CDU + Grüne',
        DEB: 'CDU + SPD',
        DEC: 'SPD',
        DED: 'CDU + SPD',
        DEF: 'CDU + Grüne',
        DEG: 'CDU + SPD + Thüringen.Gerecht',
      },
      '2026-12-11',
      germanCabinets,
    ),
    DE3: {
      value: 'CDU + SPD',
      kind: '看守政府',
      date: '2026-12-11',
      source: germanCabinets,
      note: '柏林改選後仍在組閣，由原參議院續任。',
    },
    DEE: {
      value: 'AfD',
      kind: '少數政府',
      date: '2026-12-11',
      source: germanCabinets,
      statusSource: {
        name: '薩克森－安哈特邦議會 · 新內閣宣誓',
        url: 'https://www.landtag.sachsen-anhalt.de/artikel/landesregierung',
      },
    },
  },
  ES: regionalCabinets(
    {
      ES11: 'PP',
      ES12: 'PSOE + IU–Convocatoria por Asturies',
      ES13: 'PP',
      ES21: 'PNV + PSE-EE',
      ES22: 'PSN-PSOE + Geroa Bai + Contigo Navarra',
      ES23: 'PP',
      ES24: 'PP + Vox',
      ES30: 'PP',
      ES41: 'PP + Vox',
      ES42: 'PSOE',
      ES43: 'PP + Vox',
      ES51: 'PSC',
      ES52: 'PP',
      ES53: 'PP',
      ES61: 'PP + Vox',
      ES62: 'PP',
      ES63: 'PP',
      ES64: 'PP',
      ES70: 'CC + PP',
    },
    '2026-12-12',
    spanishGovernments,
  ),
  EA: {
    ...regionalCabinets(
      {
        AT: 'ÖVP + SPÖ + NEOS',
        BG: 'Progressive Bulgaria (PB)',
        CY: 'DIKO',
        DE: 'CDU/CSU + SPD',
        EE: 'Reformierakond + Eesti 200',
        EL: 'ND',
        FI: 'KOK + PS + SFP/RKP + KD',
        FR: 'Renaissance + MoDem + Horizons',
        HR: 'HDZ + DP',
        IE: 'Fianna Fáil + Fine Gael',
        IT: 'FdI + Lega + Forza Italia + Noi Moderati',
        LT: 'LSDP + DSVL + LVZS + LLRA-KSS',
        LU: 'CSV + DP',
        LV: 'JV + ZZS + AS + NA',
        MT: 'Labour Party (PL)',
        NL: 'D66 + VVD + CDA',
        PT: 'PSD + CDS-PP',
        SI: 'SDS + NSi + SLS + Fokus + Demokrati',
        SK: 'Smer-SD + Hlas-SD + SNS',
      },
      '2026-11',
      cidob,
    ),
    BE: {
      value: 'N-VA + MR + Les Engagés + Vooruit + CD&V',
      kind: '看守政府',
      date: '2026-12-12',
      source: cidob,
      statusSource: {
        name: 'AP · 國王接受辭呈並要求原內閣看守',
        url: 'https://apnews.com/article/7387c2c0395712eb8b83150719cc2684',
      },
    },
    ES: {
      value: 'PSOE + Sumar（含 IU、CatComú、Más Madrid）',
      kind: '看守政府',
      date: '2026-12-10',
      source: cidob,
      statusSource: {
        name: 'AP · Sánchez 看守政府',
        url: 'https://apnews.com/article/10cc183073b4dff182dce3fb116ba872',
      },
    },
  },
  UK: {
    UKI: {
      value: 'Labour Party',
      kind: '市長當選黨別',
      date: '2026-12-12',
      source: {
        name: 'London Elects · 2024 年市長選舉結果',
        url: 'https://www.londonelects.org.uk/sites/default/files/2024-06/Results%20Factsheet%202024.pdf#page=3',
      },
      statusSource: {
        name: 'London City Hall · 現任市長 Sadiq Khan',
        url: 'https://www.london.gov.uk/who-we-are/what-mayor-does/mayor-and-his-team/sadiq-khan',
      },
    },
    UKL: {
      value: 'Plaid Cymru',
      kind: '少數政府',
      date: '2026-12-12',
      source: {
        name: 'Institute for Government · 威爾斯少數政府',
        url: 'https://www.instituteforgovernment.org.uk/explainer/senedd-cymru-welsh-parliament',
      },
    },
    UKM: {
      value: 'Scottish National Party (SNP)',
      kind: '少數政府',
      date: '2026-12-12',
      source: {
        name: 'UK Parliament · 蘇格蘭少數政府',
        url: 'https://commonslibrary.parliament.uk/research-briefings/CBP-10649/',
      },
    },
    UKN: {
      value: 'Sinn Féin + DUP + Alliance + UUP',
      kind: '權力分享政府',
      date: '2026-12-12',
      source: {
        name: '北愛爾蘭議會 · 行政委員會與部長黨籍',
        url: 'https://education.niassembly.gov.uk/years-11-12/assembly-executive',
      },
    },
  },
  FR: {
    FR1: {
      value: 'Île-de-France Rassemblée + UDI + Majorité présidentielle',
      kind: '多數派組別',
      date: '2026-06-25',
      source: {
        name: 'Île-de-France · 區域議會會議紀錄',
        url: 'https://www.iledefrance.fr/actes/proces-verbaux/PV-CR-2026-06-25.pdf#page=5',
      },
    },
    FRM: {
      value: 'Fà Populu Inseme',
      kind: '多數派組別',
      date: '2025-02-16',
      source: {
        name: '科西嘉議會 · 多數派執委名單決議',
        url: 'https://www.isula.corsica/assemblea/file/243507/#page=2',
      },
    },
    FRF: {
      value: 'Les Républicains, centristes et indépendants',
      kind: '多數派組別',
      date: '2026-12-12',
      source: {
        name: 'Grand Est · 區域議會各政治組別',
        url: 'https://www.grandest.fr/le-conseil-regional/expression-des-groupes-politiques-du-conseil-regional-grand-est/',
      },
    },
    FRL: {
      value: 'Notre Région d’abord',
      kind: '多數派組別',
      date: '2026-12-12',
      source: {
        name: 'Région Sud · 區域議會政治組別',
        url: 'https://www.maregionsud.fr/fileadmin/user_upload/1-FICHIERS/2-DOCUMENTS/Institution/EMTN/DI_30sept25_signe_vise.pdf#page=75',
      },
      statusSource: {
        name: 'Région Sud · François de Canson 就任',
        url: 'https://www.maregionsud.fr/actualites/detail/francois-de-canson-elu-president',
      },
    },
  },
  IT: {
    ITH5: {
      value: 'PD + AVS + Civici + M5S',
      kind: '多數派組別',
      date: '2026-11-18',
      source: {
        name: 'Emilia-Romagna 議會 · 支持區域政府的黨團',
        url: 'https://www.assemblea.emr.it/primo-piano/emilia-romagna-lassemblea-legislativa-approva-la-manovra-straordinaria-per-sanita-e-trasposto-pubblico-30-milioni-per-far-fronte-a-inflazione-e-caro-energia',
      },
    },
  },
};

export const englandStatisticalRegionsSource = {
  name: 'ONS · 英格蘭行政及統計地理',
  url: 'https://www.ons.gov.uk/methodology/geography/ukgeographies/administrativegeography/england',
};
