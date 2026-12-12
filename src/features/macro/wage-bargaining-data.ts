export const wageBargainingCheckedAt = '2026-12-12';
type Evidence = { name: string; url: string };
export type WageSchedule = {
  when: string;
  kind: '協約到期' | '協商程序' | '法定工資底線' | '統計發布' | '依協約安排';
  status: '已公布' | '制度慣例' | '依個別協約' | '日期待核實';
  title: string;
  detail: string;
  source: Evidence;
  confirmed_date?: {
    value: string;
    precision: 'day' | 'month';
    checked_at: string;
  };
};
export type WageBargainingMarket = {
  system: string;
  actors: string;
  cycle: string;
  watch: string;
  sources: Evidence[];
  schedule: WageSchedule[];
};
const nlrb = {
  name: 'NLRB · 集體協商與合約通知',
  url: 'https://www.nlrb.gov/about-nlrb/rights-we-protect/the-law/collective-bargaining-section-8d-8b3',
};
const acas = {
  name: 'Acas · Pay rises',
  url: 'https://www.acas.org.uk/pay-rises',
};
const nhs = {
  name: 'DHSC · NHS 2027/28 remit（2026-07-15）',
  url: 'https://www.gov.uk/government/publications/nhs-pay-review-body-remit-letter-2027-to-2028/nhs-pay-review-body-remit-letter-2027-to-2028',
};
const ukFloor = {
  name: 'GOV.UK · 最低工資年度調整',
  url: 'https://www.gov.uk/national-minimum-wage-rates',
};
const ecb = {
  name: 'ECB · Wage tracker（2026-11-04）',
  url: 'https://www.ecb.europa.eu/press/pr/date/2026/html/ecb.pr261104~caf181d7ac.en.html',
};
const bmas = {
  name: 'BMAS · Tarifregister',
  url: 'https://www.bmas.de/DE/Arbeit/Arbeitsrecht/Tarifvertraege/Tarifregister/tarifregister-art.html',
};
const wsi = {
  name: 'WSI · 2027 協約到期日曆（2026-10-29）',
  url: 'https://www.boeckler.de/de/pressemitteilungen-2675-tarifrunde-2027-79912.htm',
};
const frNegotiation = {
  name: '法國勞動部 · 強制協商週期',
  url: 'https://code.travail.gouv.fr/fiche-ministere-travail/les-negociations-obligatoires-dans-lentreprise-theme-periodicite-et-deroulement',
};
const smic = {
  name: 'Service Public · SMIC',
  url: 'https://www.service-public.gouv.fr/particuliers/vosdroits/F2300',
};
const cnel = {
  name: 'CNEL · CCNL 官方協約檔案',
  url: 'https://www.cnel.it/archivio-contratti/entra-nell-archivio',
};
const istat = {
  name: 'Istat · 契約薪資（2026-10-30）',
  url: 'https://www.istat.it/en/press-release/contractual-wages-and-salaries-july-september-2026/',
};
const boe = {
  name: 'BOE · 勞工法第 27、86 條',
  url: 'https://www.boe.es/buscar/act.php?id=BOE-A-2015-11430',
};
const regcon = {
  name: 'MITES · REGCON 協約公開查詢',
  url: 'https://expinterweb.mites.gob.es/regcon/pub/consultaPublicaEstat?language=es',
};
const cct = {
  name: 'MITES · 集體協約月度統計',
  url: 'https://www.mites.gob.es/es/estadisticas/condiciones_trabajo_relac_laborales/CCT/welcome.htm',
};
const ford = {
  name: 'UAW · Ford 2023 協約修訂（Article XI）',
  url: 'https://uaw.org/wp-content/uploads/2023/11/Ford-Changed-Pages-2023.pdf',
};
const ups = {
  name: 'Teamsters · UPS 現行協約（2026-04）',
  url: 'https://teamster.org/2026/04/teamsters-reach-strong-settlement-with-ups-on-driver-severance-packages/',
};
const metal = {
  name: 'FIM-CISL · 金屬工業 CCNL 2025–2028（第 39 頁）',
  url: 'https://www.fim-cisl.it/wp-content/uploads/2026/09/CCNL-FedermeccanicaAssistal-2025_28.pdf',
};

/** Manually reviewed calendars. No implied national bargaining date or automatic future roll-forward. */
export const wageBargainingMarkets: Record<string, WageBargainingMarket> = {
  US: {
    system: '企業或談判單位各自協商；沒有全國統一調薪月份。',
    actors: '雇主、代表工會；公部門及不適用 NLRA 的行業另依各自制度。',
    cycle: '依各協約到期、續約與分期加薪條款安排，不能用單一年度月份概括。',
    watch:
      '分開追蹤協約到期、提出要求、續約結果、一次性獎金、分期生效與罷工；再核對 ECI／平均時薪的反映。',
    sources: [nlrb, ford, ups],
    schedule: [
      {
        when: '依協約到期日倒推',
        kind: '協商程序',
        status: '制度慣例',
        title: '合約修訂／終止通知',
        detail:
          'NLRA 適用情形通常須至少提前 60 日通知對方，醫療機構為 90 日；這是通知期限，並非固定談判開始日。',
        source: nlrb,
      },
      {
        when: '2028-04-30',
        kind: '協約到期',
        status: '已公布',
        title: 'UAW–Ford 協約到期',
        detail:
          'Ford 協約 Article XI 列明到期日；只代表該協約，不能推定當天罷工或所有美國汽車協約均到期。',
        source: ford,
        confirmed_date: {
          value: '2028-04-30',
          precision: 'day',
          checked_at: '2026-12-12',
        },
      },
      {
        when: '2028-07-31',
        kind: '協約到期',
        status: '已公布',
        title: 'UPS–Teamsters 全國主協約到期',
        detail:
          '工會 2026 年公告確認現行主協約到期日；不代表已公布下一輪談判開始或罷工日期。',
        source: ups,
        confirmed_date: {
          value: '2028-07-31',
          precision: 'day',
          checked_at: '2026-12-12',
        },
      },
      {
        when: '依企業／談判單位協約',
        kind: '依協約安排',
        status: '依個別協約',
        title: '續約與調薪生效',
        detail:
          '逐份回查到期日、分期加薪與追溯條款；本頁不推定未公告的企業談判日期。',
        source: nlrb,
      },
    ],
  },
  UK: {
    system:
      '私部門依契約及集體協商；公共部門另有 Pay Review Bodies 薪酬審議程序。',
    actors: '雇主、工會、薪酬審議機構與主管部門；權力下放政府分別決定。',
    cycle:
      '年度薪酬審查不保證年度加薪；公共薪酬依 remit、證據、建議及政府回應推進。',
    watch:
      '區分公共部門獎酬、私部門薪酬協議及法定最低工資；核對分期與追溯款，再看 AWE 的實際反映。',
    sources: [acas, nhs, ukFloor],
    schedule: [
      {
        when: '2026-07-15 啟動；2026 年秋季安排交證據',
        kind: '協商程序',
        status: '已公布',
        title: 'NHS 2027/28 薪酬程序',
        confirmed_date: {
          value: '2026-07-15',
          precision: 'day',
          checked_at: '2026-12-12',
        },
        detail:
          'remit 信函已啟動新一輪程序，要求儘早提交報告；未列固定報告截止日，提交及完成狀態須回查後續公告。各政府自行決定做法。',
        source: nhs,
      },
      {
        when: '每年 4 月 1 日',
        kind: '法定工資底線',
        status: '制度慣例',
        title: 'National Minimum／Living Wage',
        detail: '法定最低工資年度調整節點，與一般企業或公共部門薪資談判分開。',
        source: ukFloor,
      },
    ],
  },
  EA: {
    system: '協商制度由各成員國與產業決定，沒有全歐元區共同談判日。',
    actors: '各國工會、雇主及政府；ECB 彙整協約薪資資訊。',
    cycle:
      '依各國協約及到期日曆；ECB wage tracker 提供已簽協約的前瞻資訊，並非薪資預測。',
    watch:
      '觀察協約覆蓋率、新簽與舊約組成、一次性付款與經常性加薪；不要把 tracker 的前瞻涵蓋期當成談判排程。',
    sources: [ecb],
    schedule: [
      {
        when: '2026 年 12 月版（確切日期待核實）',
        kind: '統計發布',
        status: '日期待核實',
        title: 'ECB wage tracker 更新預告',
        detail:
          '2026-11-04 公告預告 12 月版將前瞻涵蓋期延至 2027 全年；本頁未核實確切發布日與完成狀態，不列為協商日。',
        source: ecb,
      },
      {
        when: '各國、產業及企業協約到期時',
        kind: '依協約安排',
        status: '依個別協約',
        title: '國別協商排程',
        detail: '德國、法國、義大利與西班牙的制度及已收錄時程可切換市場查看。',
        source: ecb,
      },
    ],
  },
  DE: {
    system:
      '工會與雇主／雇主協會依產業、地區及企業協約談判（Tarifautonomie）。',
    actors: '工會、雇主協會及個別企業；協約範圍與期限各異。',
    cycle: '依薪酬協約到期輪次；多年期協約可能跨年分段加薪，並非每年同月重談。',
    watch:
      '以下是 WSI 公布的協約到期月份，不是完成談判或加薪生效日；後續須核對各工會與雇主公告的協議結果。',
    sources: [bmas, wsi],
    schedule: [
      {
        when: '2026-12',
        confirmed_date: {
          value: '2026-12',
          precision: 'month',
          checked_at: '2026-12-12',
        },
        kind: '協約到期',
        status: '已公布',
        title: '清潔、Deutsche Post、VW、鋼鐵與連鎖餐飲等',
        detail: 'WSI 所列薪酬協約到期月份；不是本頁已確認的新約或加薪結果。',
        source: wsi,
      },
      {
        when: '2027-01',
        kind: '協約到期',
        status: '已公布',
        title: '公營銀行',
        detail: 'WSI 列明 Öffentliche Banken 協約到期月份；未公布確切日。',
        source: wsi,
        confirmed_date: {
          value: '2027-01',
          precision: 'month',
          checked_at: '2026-12-12',
        },
      },
      {
        when: '2027-02',
        kind: '協約到期',
        status: '已公布',
        title: 'Nordrhein-Westfalen 民營運輸／物流',
        detail:
          'WSI 列明 Speditionen und Logistik 協約到期月份；未公布確切日。',
        source: wsi,
        confirmed_date: {
          value: '2027-02',
          precision: 'month',
          checked_at: '2026-12-12',
        },
      },
      {
        when: '2027-03',
        confirmed_date: {
          value: '2027-03',
          precision: 'month',
          checked_at: '2026-12-12',
        },
        kind: '協約到期',
        status: '已公布',
        title: '聯邦與地方公部門等、建築業',
        detail: '含 Bund／Gemeinden 及相關公共機構；各範圍以原日曆為準。',
        source: wsi,
      },
      {
        when: '2027-04',
        kind: '協約到期',
        status: '已公布',
        title: '紙、紙板與塑膠加工業',
        detail: 'WSI 所列產業協約到期月份；未公布確切日。',
        source: wsi,
        confirmed_date: {
          value: '2027-04',
          precision: 'month',
          checked_at: '2026-12-12',
        },
      },
      {
        when: '2027-05',
        confirmed_date: {
          value: '2027-05',
          precision: 'month',
          checked_at: '2026-12-12',
        },
        kind: '協約到期',
        status: '已公布',
        title: '汽車手工業、保險、油漆業',
        detail: '地區適用範圍各異；協約到期不代表當月必然達成協議。',
        source: wsi,
      },
      {
        when: '2027-06',
        kind: '協約到期',
        status: '已公布',
        title: 'Berlin 旅宿餐飲業',
        detail: 'WSI 列明 Gastgewerbe Berlin 到期月份；未公布確切日。',
        source: wsi,
        confirmed_date: {
          value: '2027-06',
          precision: 'month',
          checked_at: '2026-12-12',
        },
      },
      {
        when: '2027-09',
        confirmed_date: {
          value: '2027-09',
          precision: 'month',
          checked_at: '2026-12-12',
        },
        kind: '協約到期',
        status: '已公布',
        title: '派遣等行業',
        detail: 'WSI 所列 Leiharbeit（GVP）等協約到期月份。',
        source: wsi,
      },
    ],
  },
  FR: {
    system: '產業協約與適用企業的強制薪酬協商並行；協商義務不等於一定調薪。',
    actors: '適用企業的雇主與代表工會；產業社會夥伴；SMIC 另依法定機制調整。',
    cycle:
      '無週期協議時原則每年協商；方法協議可調整週期，但最長 4 年。沒有全國統一公司協商月份。',
    watch:
      '核對企業方法協議、產業最低薪級與 SMIC 變動，分開看協商結果、法定底線與實際薪酬。',
    sources: [frNegotiation, smic],
    schedule: [
      {
        when: '依企業方法協議；無協議原則每年',
        kind: '依協約安排',
        status: '制度慣例',
        title: '企業薪酬協商',
        detail:
          '限適用強制協商的企業；方法協議訂出日曆與週期，不能一律寫為每年固定月份調薪。',
        source: frNegotiation,
      },
      {
        when: '原則每年 1 月 1 日；另有年內觸發機制',
        kind: '法定工資底線',
        status: '制度慣例',
        title: 'SMIC 調整',
        detail:
          '最低工資重估與企業薪酬協商分開；具體適用金額及生效日以正式公告為準。',
        source: smic,
      },
    ],
  },
  IT: {
    system: '依產業 CCNL 設定契約薪級，企業層級可另談生產力及補充條款。',
    actors: '產業工會、雇主組織及企業；CNEL 保存官方協約檔案。',
    cycle: '各 CCNL 到期、續約及分期加薪日期不同，沒有全國統一年度加薪月份。',
    watch:
      '用 CNEL 協約代碼核對期限、新約、分期生效與補發款；再看 Istat 契約薪資及待續約覆蓋情況。',
    sources: [cnel, istat, metal],
    schedule: [
      {
        when: '依各 CCNL 到期及分期條款',
        kind: '依協約安排',
        status: '依個別協約',
        title: '產業協約續約',
        detail:
          '以 CNEL 官方文本逐份查到期與續約；未核實的產業日期不填入固定月份。',
        source: cnel,
      },
      {
        when: '2028-06-30',
        kind: '協約到期',
        status: '已公布',
        title: '金屬工業／設備安裝 CCNL 到期',
        detail:
          'Federmeccanica／Assistal 與 FIM、FIOM、UILM 協約第 39 頁列明有效至當日；不推定談判完成或調薪生效。',
        source: metal,
        confirmed_date: {
          value: '2028-06-30',
          precision: 'day',
          checked_at: '2026-12-12',
        },
      },
      {
        when: '2027-01-28',
        kind: '統計發布',
        status: '已公布',
        title: 'Istat 契約薪資下次發布',
        detail:
          '2026-10-30 發布頁列出的 next release；這是統計日，不是協商或調薪生效日。',
        source: istat,
      },
    ],
  },
  ES: {
    system: '產業、省級與企業協約並行；另有政府諮詢社會夥伴後設定的 SMI。',
    actors: '工會、雇主協會、企業與政府；REGCON 登記各協約。',
    cycle:
      '期限由談判雙方約定；無相反約定且未明示終止時可逐年延展。薪資修訂按各協約條款處理。',
    watch:
      '核對 REGCON 的有效期、工資表與修訂條款，並以 MITES 月度統計觀察登記協約；SMI 與協約加薪分開。',
    sources: [boe, regcon, cct],
    schedule: [
      {
        when: '依個別協約及工資修訂條款',
        kind: '依協約安排',
        status: '依個別協約',
        title: '集體協約續約及薪資修訂',
        detail:
          '依《勞工法》第 86 條與 REGCON 文本核對，不設全國統一談判月份。',
        source: boe,
      },
      {
        when: '每年依法諮詢後訂定；公布日須另查',
        kind: '法定工資底線',
        status: '制度慣例',
        title: 'SMI 年度訂定',
        detail:
          '依第 27 條辦理；不能保證每年 1 月 1 日實際公布，也不等同全體勞工協約調薪。',
        source: boe,
      },
    ],
  },
};
