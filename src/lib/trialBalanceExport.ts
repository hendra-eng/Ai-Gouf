import { HEADER_ROW, columnLetters, ledgerRender, ledgerTable, type Cell, type Column, type Model, type Row } from './ledgerStyleExport';
import type { PrintReport } from './printExport';
import type { TbAccount, TbGoesTo, TbGroup, TrialBalance } from './trialBalanceStore';

// Isi & unduhan Trial Balance. Kolom di sini juga dipakai tabel di layar, jadi angka di layar dan di file selalu sama.
// Tampilan Excel & PDF memakai gaya General Ledger: lihat ledgerStyleExport.ts. Total dan saldo akhir di Excel berupa rumus, sehingga bisa ditelusuri dan dihitung ulang.

export type TbView = 'summary' | 'monthly' | 'adjustments';

export const GROUP_LABEL: Record<string, string> = {
  ASSET: 'Assets', LIABILITY: 'Liabilities', EQUITY: 'Equity', REVENUE: 'Revenue', 'COST OF SALES': 'Cost of sales', EXPENSE: 'Operating expenses',
  'OTHER INCOME': 'Other income', 'OTHER EXPENSE': 'Other expenses', 'INCOME TAX': 'Income tax',
};
export const groupLabel = (g: TbGroup) => GROUP_LABEL[g.key] ?? g.label;
export const goesTo = (g: TbGoesTo) => `${g.statement}, ${g.line}`;
export const hasAdj = (a: TbAccount) => Math.abs(a.range.adj_debit) >= 0.005 || Math.abs(a.range.adj_kredit) >= 0.005;
export const PRIOR_LABEL = 'Profit from earlier years, not closed';
export const PROFIT_LABEL = 'Profit or loss this year';

const YTD = 'Year to date';

/** Satu kolom angka. */
export interface TbCol {
  key: string; head: string; group?: string; month?: number;
  /** Saldo (bukan mutasi): tampil di sisi normal KELOMPOK, jadi akun kontra seperti akumulasi penyusutan bernilai minus. */
  balance?: boolean;
  account: (a: TbAccount) => number;
  total: (g: TbGroup) => number;
  /** Laba berjalan, baris hitungan di Equity. */
  profit?: (tb: TrialBalance) => number;
  /** Laba tahun lalu yang belum ditutup ikut di kolom ini. */
  prior?: boolean;
}

/** `full` = kolom bulan selalu mulai Januari, walau periode yang dipilih mulai di tengah tahun. */
export function tbColumns(tb: TrialBalance, view: TbView, detail: boolean, full = false): TbCol[] {
  if (view === 'summary') return [
    { key: 'opening', head: 'Opening', balance: true, account: a => a.range.opening, total: g => g.total.range.opening, profit: t => t.range.profit_opening, prior: true },
    { key: 'debit', head: 'Debit', account: a => a.range.debit, total: g => g.total.range.debit },
    { key: 'credit', head: 'Credit', account: a => a.range.kredit, total: g => g.total.range.kredit },
    { key: 'closing', head: 'Closing', balance: true, account: a => a.range.ending, total: g => g.total.range.ending, profit: t => t.range.profit_ending, prior: true },
  ];
  if (view === 'adjustments') return [
    { key: 'before', head: 'Before adjustments', balance: true, account: a => a.range.before_adjustment, total: g => g.total.range.before_adjustment },
    { key: 'adj_debit', head: 'Adjustment debit', account: a => a.range.adj_debit, total: g => g.total.range.adj_debit },
    { key: 'adj_credit', head: 'Adjustment credit', account: a => a.range.adj_kredit, total: g => g.total.range.adj_kredit },
    { key: 'after', head: 'After adjustments', balance: true, account: a => a.range.ending, total: g => g.total.range.ending },
  ];
  const first = full ? 1 : Number(tb.periode.range_start.slice(5, 7));
  const cols: TbCol[] = [{ key: 'opening', head: first > 1 ? 'Opening (1 Jan)' : 'Opening', balance: true, account: a => a.opening_balance, total: g => g.total.opening_balance, prior: true }];
  tb.periode.months.forEach((m, i) => {
    if (i + 1 < first) return;
    if (detail) {
      cols.push({ key: `d${i}`, head: 'Debit', group: m, month: i, account: a => a.months[i].debit, total: g => g.total.months[i].debit });
      cols.push({ key: `k${i}`, head: 'Credit', group: m, month: i, account: a => a.months[i].kredit, total: g => g.total.months[i].kredit });
    }
    cols.push({ key: `b${i}`, head: detail ? 'Balance' : m, group: detail ? m : undefined, month: i, balance: true, account: a => a.months[i].balance, total: g => g.total.months[i].balance,
      profit: t => t.current_year_profit.cumulative[i], prior: true });
  });
  if (detail) {
    cols.push({ key: 'ytd_d', head: 'Debit', group: YTD, account: a => a.total_debit, total: g => g.accounts.reduce((s, a) => s + a.total_debit, 0) });
    cols.push({ key: 'ytd_k', head: 'Credit', group: YTD, account: a => a.total_kredit, total: g => g.accounts.reduce((s, a) => s + a.total_kredit, 0) });
  }
  cols.push({ key: 'ytd', head: detail ? 'Balance' : YTD, group: detail ? YTD : undefined, balance: true, account: a => a.ytd, total: g => g.total.ytd, profit: t => t.current_year_profit.ytd, prior: true });
  return cols;
}

/** Nilai akun untuk ditampilkan; saldo akun kontra dibalik supaya kolomnya bisa dijumlah menjadi total kelompok. */
export const accountValue = (c: TbCol, a: TbAccount, g: TbGroup) => { const v = c.account(a); return c.balance && a.normal_balance !== g.normal_balance && v !== 0 ? -v : v; };

/** Total kelompok seperti di laporan: ekuitas termasuk laba yang belum ditutup lewat jurnal. */
export const groupTotal = (tb: TrialBalance, g: TbGroup, c: TbCol) =>
  c.total(g) + (g.key === 'EQUITY' ? (c.prior ? tb.carry_forward.prior_year_profit : 0) + (c.profit?.(tb) ?? 0) : 0);

// ── Isi file ─────────────────────────────────────────────────────────

const NOTE = 'Balance is on the opposite side';

function buildModel(tb: TrialBalance, view: TbView, displayCode: (c: string) => string, full: boolean): Model {
  const monthly = view === 'monthly';
  const cols = tbColumns(tb, view, monthly, full);
  const months = cols.filter(c => c.balance && c.month !== undefined).map(c => c.month!);
  const fromJan = months[0] === 0; // semua bulan ada di file, jadi saldo bisa dihitung berantai
  const summary = view === 'summary', adj = view === 'adjustments';
  const HEAD: Record<string, string> = { opening: 'Opening Balance', closing: 'Closing Balance', before: 'Before Adjustments', adj_debit: 'Adjustment Debit', adj_credit: 'Adjustment Credit', after: 'After Adjustments', ytd: 'Year to Date' };
  const flagged = summary && tb.groups.some(g => g.accounts.some(a => a.unusual));
  const columns: Column[] = [
    { key: 'account_code', header: 'Account Code', type: 'code', width: 16 }, { key: 'name', header: 'Account Name', type: 'text', width: 38 },
    ...(summary || adj ? [{ key: 'place', header: 'Goes To', type: 'text', width: 46 } as Column] : []),
    ...cols.map(c => ({ key: c.key, header: c.group ? `${c.group} ${c.head}` : HEAD[c.key] ?? c.head, type: 'money', width: monthly ? 17 : 20, fileOnly: monthly && !c.balance,
      ...(c.group ? { band: c.month === undefined ? c.group : `${c.group} ${tb.periode.year}`, short: c.head } : {}) } as Column)),
    ...(summary ? [{ key: 'closing_debit', header: 'Closing Debit', type: 'money', width: 20 } as Column, { key: 'closing_credit', header: 'Closing Credit', type: 'money', width: 20 } as Column] : []),
    ...(flagged ? [{ key: 'note', header: 'Note', type: 'text', width: 32, fileOnly: true } as Column] : []),
  ];
  const L = columnLetters(columns);
  const rows: Row[] = [];
  const at = () => HEADER_ROW + rows.length + 1; // nomor baris Excel berikutnya
  const totalRow: Record<string, number> = {};
  const prior = tb.carry_forward.prior_year_profit;
  const groups = tb.groups.map(g => ({ g, list: adj ? g.accounts.filter(hasAdj) : g.accounts })).filter(x => x.list.length || (!adj && x.g.key === 'EQUITY'));
  const money = cols.map(c => c.key).concat(summary ? ['closing_debit', 'closing_credit'] : []);
  const sideCells = (closing: number, debitNormal: boolean): Record<string, Cell> => {
    const d = debitNormal ? closing : -closing, s = debitNormal ? '' : '-';
    return { closing_debit: { v: Math.max(d, 0), f: `MAX(${s}${L.closing}{r},0)` }, closing_credit: { v: Math.max(-d, 0), f: `MAX(${debitNormal ? '-' : ''}${L.closing}{r},0)` } };
  };

  groups.forEach(({ g, list }) => {
    const debitNormal = g.normal_balance === 'DEBIT';
    rows.push({ kind: 'section', cells: { account_code: { v: groupLabel(g) } } });
    const first = at();
    list.forEach(a => {
      const cells: Record<string, Cell> = { account_code: { v: displayCode(a.account_code) }, name: { v: a.account_name + (a.in_coa ? '' : ' (not in COA)') }, place: { v: a.goes_to ? goesTo(a.goes_to) : null } };
      cols.forEach(c => { cells[c.key] = { v: accountValue(c, a, g) }; });
      const move = (o: string, d: string, k: string) => `ROUND(${L[o]}{r}${debitNormal ? '+' : '-'}${L[d]}{r}${debitNormal ? '-' : '+'}${L[k]}{r},2)`;
      if (summary) { cells.closing.f = move('opening', 'debit', 'credit'); Object.assign(cells, sideCells(cells.closing.v as number, debitNormal)); }
      if (adj) cells.after.f = move('before', 'adj_debit', 'adj_credit');
      if (monthly) {
        // Neraca: saldo bulan lalu + mutasi. Laba rugi: angka bulan itu saja, dijumlah di Year to date.
        const pnl = g.tipe === 'pnl', net = (d: string, k: string) => (debitNormal ? `${L[d]}{r}-${L[k]}{r}` : `${L[k]}{r}-${L[d]}{r}`);
        const sum = (p: string) => `ROUND(${months.map(i => `${L[p + i]}{r}`).join('+')},2)`;
        months.forEach((i, x) => {
          if (pnl) cells[`b${i}`].f = `ROUND(${net(`d${i}`, `k${i}`)},2)`;
          else if (x || fromJan) cells[`b${i}`].f = move(x ? `b${i - 1}` : 'opening', `d${i}`, `k${i}`);
        });
        if (fromJan) { cells.ytd_d.f = sum('d'); cells.ytd_k.f = sum('k'); }
        if (!pnl) cells.ytd.f = `${L[`b${months[months.length - 1]}`]}{r}`;
        else if (fromJan) cells.ytd.f = sum('b');
      }
      if (a.unusual) cells.note = { v: NOTE };
      rows.push({ kind: 'account', cells, flagged: a.unusual });
    });
    if (g.key === 'EQUITY' && !adj) {
      if (Math.abs(prior) >= 0.005) {
        const cells: Record<string, Cell> = { name: { v: PRIOR_LABEL } };
        cols.forEach(c => { if (c.prior) cells[c.key] = { v: prior }; });
        if (summary) Object.assign(cells, sideCells(prior, false));
        rows.push({ kind: 'auto', cells });
      }
      const cells: Record<string, Cell> = { name: { v: PROFIT_LABEL } };
      cols.forEach(c => { if (c.profit) cells[c.key] = { v: c.profit(tb) }; });
      rows.push({ kind: 'auto', cells });
    }
    if (adj) return;
    const last = at() - 1;
    const cells: Record<string, Cell> = { name: { v: `Total ${groupLabel(g).toLowerCase()}` } };
    cols.forEach(c => { cells[c.key] = { v: groupTotal(tb, g, c) }; });
    if (summary) ['closing_debit', 'closing_credit'].forEach(k => { cells[k] = { v: rows.slice(first - HEADER_ROW - 1).reduce((s, r) => s + Number(r.cells[k]?.v ?? 0), 0) }; });
    if (last >= first) money.forEach(k => { cells[k].f = `SUM(${L[k]}${first}:${L[k]}${last})`; });
    totalRow[g.key] = at();
    rows.push({ kind: 'total', cells });
  });

  // Laba berjalan (Summary) dihitung dari total kelompok laba rugi, yang letaknya di bawah Equity.
  const profitRow = rows.find(r => r.kind === 'auto' && r.cells.name.v === PROFIT_LABEL);
  if (summary && profitRow) (['opening', 'closing'] as const).forEach(k => {
    const parts = tb.groups.filter(g => g.tipe === 'pnl' && totalRow[g.key]).map(g => `${g.normal_balance === 'CREDIT' ? '+' : '-'}${L[k]}${totalRow[g.key]}`).join('');
    if (parts) profitRow.cells[k].f = parts.replace(/^\+/, '');
  });

  if (monthly && profitRow && fromJan) {
    const pnl = tb.groups.filter(g => g.tipe === 'pnl' && totalRow[g.key]);
    months.forEach((i, x) => {
      const parts = pnl.map(g => `${g.normal_balance === 'CREDIT' ? '+' : '-'}${L[`b${i}`]}${totalRow[g.key]}`).join('');
      if (parts) profitRow.cells[`b${i}`].f = `ROUND(${x ? `${L[`b${i - 1}`]}{r}` : '0'}${parts},2)`;
    });
    profitRow.cells.ytd.f = `${L[`b${months[months.length - 1]}`]}{r}`;
  }

  const sumRows = (keys: string[], label: string) => {
    const cells: Record<string, Cell> = { name: { v: label } };
    const src = adj ? rows.filter(r => r.kind === 'account') : rows.filter(r => r.kind === 'total');
    keys.forEach(k => {
      cells[k] = { v: Math.round(src.reduce((s, r) => s + Number(r.cells[k]?.v ?? 0), 0) * 100) / 100,
        f: adj ? `SUM(${L[k]}${HEADER_ROW + 1}:${L[k]}${HEADER_ROW + rows.length})` : Object.values(totalRow).map(n => `${L[k]}${n}`).join('+') };
    });
    return cells;
  };
  if (adj) rows.push({ kind: 'grand', cells: sumRows(['adj_debit', 'adj_credit'], 'Total adjustments') });
  else {
    if (summary) rows.push({ kind: 'grand', cells: sumRows(['debit', 'credit', 'closing_debit', 'closing_credit'], 'Total debit and credit') });
    if (monthly) rows.push({ kind: 'grand', fileOnly: true, cells: sumRows(cols.filter(c => !c.balance).map(c => c.key), 'Total debit and credit') });
    const get = (key: string, c: TbCol) => { const g = tb.groups.find(x => x.key === key); return g ? groupTotal(tb, g, c) : 0; };
    const line = (label: string, keys: string[]) => {
      const cells: Record<string, Cell> = { name: { v: label } };
      cols.filter(c => c.prior).forEach(c => { cells[c.key] = { v: keys.reduce((s, k) => s + get(k, c), 0), f: keys.filter(k => totalRow[k]).map(k => `${L[c.key]}${totalRow[k]}`).join('+') || '0' }; });
      rows.push({ kind: 'grand', cells });
      return HEADER_ROW + rows.length;
    };
    line('Total assets', ['ASSET']);
    line('Total liabilities and equity', ['LIABILITY', 'EQUITY']);
  }
  return {
    sheet: NAME(view), columns, rows, redKeys: ['closing', 'note'],
    // Per bulan: 3 bulan tiap halaman cetak, kode & nama akun diulang.
    ...(view === 'monthly' ? { freezeColumns: 2, pagesWide: Math.max(1, Math.ceil((columns.length - 2) / 9)) } : {}),
    pdfWidths: view === 'monthly' ? { account_code: 14, name: 36 } : view === 'summary' ? { account_code: 24, name: 45, place: 56 } : { account_code: 22, name: 60, place: 70 },
  };
}

const NAME = (view: TbView) => (view === 'summary' ? 'Trial Balance' : view === 'monthly' ? 'Trial Balance by Month' : 'Trial Balance Adjustments');

/** Laporan untuk tombol Download: Excel & PDF bergaya General Ledger, CSV berisi baris yang sama. `full` = per bulan, Januari sampai akhir periode. */
export function buildTrialBalanceReport(tb: TrialBalance, view: TbView, companyName: string, printedBy: string | undefined, displayCode: (c: string) => string, full = false): PrintReport {
  const m = buildModel(tb, view, displayCode, full);
  const { start_date, range_start, end_date: e } = tb.periode;
  const s = full ? start_date : range_start;
  const report: PrintReport = {
    title: NAME(view), companyName, printedBy, orientation: 'landscape', fileBase: `${NAME(view).replace(/ /g, '-')}-${s}_to_${e}`,
    subtitle: `Period ${s} – ${e} · ${tb.filter.status_filter === 'all' ? 'Working (includes unposted)' : 'Actual (posted only)'} · IDR · ${view === 'monthly' ? 'Contra accounts are negative · Revenue and expenses are for that month only' : 'Contra accounts such as accumulated depreciation are negative'}`,
    table: ledgerTable(m),
  };
  report.render = ledgerRender(m, report);
  return report;
}
