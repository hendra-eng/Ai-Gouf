import ExcelJS from 'exceljs';
import jsPDF from 'jspdf';
import autoTable, { type CellInput, type Styles } from 'jspdf-autotable';
import type { PrintColumn, PrintReport, PrintRow } from './printExport';
import { GL_COLORS, GL_FONT, GL_GRAND_TOTAL_MONEY_FORMAT, GL_MONEY_FORMAT } from './glDetailExcel';
import { GL_PDF, glPdfMoney } from './glByAccountPdf';
import { formatAuditTime } from './transactionTime';
import type { TbAccount, TbGoesTo, TbGroup, TrialBalance } from './trialBalanceStore';

// Isi & unduhan Trial Balance. Kolom di sini juga dipakai tabel di layar, jadi angka di layar dan di file selalu sama.
// Tampilan Excel & PDF memakai gaya General Ledger (warna, font, format angka, posisi teks): lihat glDetailExcel.ts dan
// glByAccountPdf.ts. Total dan saldo akhir di Excel berupa rumus, sehingga bisa ditelusuri dan dihitung ulang.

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

export function tbColumns(tb: TrialBalance, view: TbView, detail: boolean): TbCol[] {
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
  const first = Number(tb.periode.range_start.slice(5, 7));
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
  cols.push({ key: 'ytd', head: 'Year to date', balance: true, account: a => a.ytd, total: g => g.total.ytd, profit: t => t.current_year_profit.ytd, prior: true });
  return cols;
}

/** Nilai akun untuk ditampilkan; saldo akun kontra dibalik supaya kolomnya bisa dijumlah menjadi total kelompok. */
export const accountValue = (c: TbCol, a: TbAccount, g: TbGroup) => { const v = c.account(a); return c.balance && a.normal_balance !== g.normal_balance && v !== 0 ? -v : v; };

/** Total kelompok seperti di laporan: ekuitas termasuk laba yang belum ditutup lewat jurnal. */
export const groupTotal = (tb: TrialBalance, g: TbGroup, c: TbCol) =>
  c.total(g) + (g.key === 'EQUITY' ? (c.prior ? tb.carry_forward.prior_year_profit : 0) + (c.profit?.(tb) ?? 0) : 0);

// ── Isi file ─────────────────────────────────────────────────────────

type Kind = 'section' | 'account' | 'auto' | 'total' | 'grand';
interface Cell { v: number | string | null; /** Rumus Excel; {r} = nomor baris sendiri. */ f?: string }
interface Row { kind: Kind; cells: Record<string, Cell>; flagged?: boolean }
interface Column { key: string; header: string; type: 'code' | 'text' | 'money'; width: number; /** Tidak ikut di PDF. */ fileOnly?: boolean }
interface Model { columns: Column[]; rows: Row[]; headerRow: number }

const HEADER_ROW = 6; // sama dengan file General Ledger: 4 baris judul + 1 baris kosong
const letter = (i: number): string => (i >= 26 ? letter(Math.floor(i / 26) - 1) : '') + String.fromCharCode(65 + (i % 26));
const NOTE = 'Balance is on the opposite side';

function buildModel(tb: TrialBalance, view: TbView, displayCode: (c: string) => string): Model {
  const cols = tbColumns(tb, view, view === 'monthly');
  const summary = view === 'summary', adj = view === 'adjustments';
  const HEAD: Record<string, string> = { opening: 'Opening Balance', closing: 'Closing Balance', before: 'Before Adjustments', adj_debit: 'Adjustment Debit', adj_credit: 'Adjustment Credit', after: 'After Adjustments', ytd: 'Year to Date' };
  const flagged = summary && tb.groups.some(g => g.accounts.some(a => a.unusual));
  const columns: Column[] = [
    { key: 'account_code', header: 'Account Code', type: 'code', width: 16 }, { key: 'name', header: 'Account Name', type: 'text', width: 38 },
    ...(summary || adj ? [{ key: 'place', header: 'Goes To', type: 'text', width: 46 } as Column] : []),
    ...cols.map(c => ({ key: c.key, header: c.group ? `${c.group} ${c.head}` : HEAD[c.key] ?? c.head, type: 'money', width: 20, fileOnly: view === 'monthly' && !c.balance } as Column)),
    ...(summary ? [{ key: 'closing_debit', header: 'Closing Debit', type: 'money', width: 20 } as Column, { key: 'closing_credit', header: 'Closing Credit', type: 'money', width: 20 } as Column] : []),
    ...(flagged ? [{ key: 'note', header: 'Note', type: 'text', width: 32, fileOnly: true } as Column] : []),
  ];
  const L = Object.fromEntries(columns.map((c, i) => [c.key, letter(i)]));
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
  return { columns, rows, headerRow: HEADER_ROW };
}

// ── Excel (gaya General Ledger) ──────────────────────────────────────

const NAME = (view: TbView) => (view === 'summary' ? 'Trial Balance' : view === 'monthly' ? 'Trial Balance by Month' : 'Trial Balance Adjustments');
const amount = new Intl.NumberFormat('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const solid = (argb: string): ExcelJS.Fill => ({ type: 'pattern', pattern: 'solid', fgColor: { argb } });

async function buildExcel(m: Model, r: PrintReport, view: TbView, printedAt: string): Promise<Blob> {
  const wb = new ExcelJS.Workbook();
  wb.calcProperties.fullCalcOnLoad = true;
  const ws = wb.addWorksheet(NAME(view));
  const n = m.columns.length;
  ws.columns = m.columns.map(c => ({ key: c.key, width: Math.max(Math.ceil(c.header.length * 1.05) + 5, c.type === 'money'
    ? Math.min(30, m.rows.reduce((w, x) => { const v = x.cells[c.key]?.v; return typeof v === 'number' ? Math.max(w, amount.format(v).length + 2) : w; }, view === 'monthly' ? 16 : c.width))
    : Math.min(60, m.rows.reduce((w, x) => (x.kind === 'section' ? w : Math.max(w, String(x.cells[c.key]?.v ?? '').length + 3)), c.type === 'code' ? c.width : 24))) }));
  const text = (value: string, size: number, height: number, bold = false, italic = false, muted = false) => {
    const row = ws.addRow([value]);
    ws.mergeCells(row.number, 1, row.number, n);
    row.height = height;
    row.getCell(1).font = { name: GL_FONT, size, bold, italic, color: { argb: muted ? GL_COLORS.muted : GL_COLORS.text } };
    row.getCell(1).alignment = { horizontal: 'left', vertical: 'middle', wrapText: false, shrinkToFit: false };
  };
  text(r.companyName || r.title, 14, 21, true);
  text(r.title, 12, 17, true);
  text(r.subtitle || '', 10, 15, false, false, true);
  text(`Printed: ${printedAt}${r.printedBy ? ` by ${r.printedBy}` : ''}`, 9, 13, false, true, true);
  ws.addRow([]).height = 6;

  const header = ws.addRow(m.columns.map(c => c.header));
  header.height = 28;
  header.eachCell(cell => {
    cell.font = { name: GL_FONT, size: 11, bold: true, color: { argb: GL_COLORS.white } };
    cell.fill = solid(GL_COLORS.header);
    cell.alignment = { horizontal: 'center', vertical: 'middle', wrapText: false, shrinkToFit: false };
  });

  let stripe = 0;
  m.rows.forEach(x => {
    const row = ws.addRow([]);
    if (x.kind === 'section') {
      row.height = 18;
      ws.mergeCells(row.number, 1, row.number, n);
      const cell = row.getCell(1);
      cell.value = x.cells.account_code.v;
      cell.font = { name: GL_FONT, size: 11, bold: true, color: { argb: GL_COLORS.text } };
      cell.alignment = { horizontal: 'left', vertical: 'middle', wrapText: false, shrinkToFit: false };
      for (let c = 1; c <= n; c++) row.getCell(c).fill = solid(GL_COLORS.section);
      stripe = 0;
      return;
    }
    const strong = x.kind === 'total' || x.kind === 'grand';
    row.height = strong ? 18 : 15;
    const fill = strong ? GL_COLORS.total : stripe++ % 2 === 0 ? GL_COLORS.white : GL_COLORS.stripe;
    m.columns.forEach((c, i) => {
      const cell = row.getCell(i + 1), d = x.cells[c.key];
      const value = d?.v ?? null;
      if (d?.f && typeof value === 'number') cell.value = { formula: d.f.replaceAll('{r}', String(row.number)), result: value };
      // Sel kosong pada baris akun ditulis "-" seperti di General Ledger.
      else cell.value = value === null && x.kind === 'account' && c.key !== 'note' ? '-' : value;
      const red = x.flagged && ['closing', 'note'].includes(c.key);
      cell.font = { name: GL_FONT, size: 11, bold: strong, italic: x.kind === 'auto', color: { argb: red ? RED : GL_COLORS.text } };
      cell.fill = solid(fill);
      cell.alignment = { horizontal: c.type === 'money' ? 'right' : c.type === 'code' ? 'center' : 'left', vertical: 'middle', wrapText: false, shrinkToFit: false, ...(c.key === 'note' ? { indent: 1 } : {}) };
      if (c.type === 'money') cell.numFmt = x.kind === 'grand' ? GL_GRAND_TOTAL_MONEY_FORMAT : GL_MONEY_FORMAT;
      if (x.kind === 'grand') cell.border = { top: { style: 'thin', color: { argb: GL_COLORS.border } } };
    });
  });
  const end = m.headerRow + m.rows.filter(x => x.kind !== 'grand').length;
  ws.autoFilter = { from: { row: m.headerRow, column: 1 }, to: { row: end, column: n } };
  ws.views = [{ state: 'frozen', ySplit: m.headerRow, ...(view === 'monthly' ? { xSplit: 2 } : {}), showGridLines: false, zoomScale: 100 }];
  ws.properties.defaultRowHeight = 15;
  ws.pageSetup = { orientation: 'landscape', paperSize: 9, fitToPage: true, fitToWidth: view === 'monthly' ? Math.max(1, Math.ceil((n - 2) / 9)) : 1, fitToHeight: 0, printTitlesRow: `${m.headerRow}:${m.headerRow}`,
    ...(view === 'monthly' ? { printTitlesColumn: 'A:B' } : {}) }; // per bulan: 3 bulan tiap halaman, kode & nama akun diulang
  const buffer = await wb.xlsx.writeBuffer();
  return new Blob([buffer], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' });
}
const RED = 'FFB91C1C';

// ── PDF (gaya General Ledger) ────────────────────────────────────────

function buildPdf(m: Model, r: PrintReport, view: TbView, printedAt: string): jsPDF {
  const { HEADER, WHITE, STRIPE, SECTION, TOTAL, BORDER, TEXT, MUTED, MARGIN } = GL_PDF;
  const doc = new jsPDF({ orientation: 'landscape', unit: 'mm', format: 'a4' });
  const W = doc.internal.pageSize.getWidth(), H = doc.internal.pageSize.getHeight();
  const cols = m.columns.filter(c => !c.fileOnly);
  const line = (t: string, size: number, y: number, style = 'normal', color = TEXT) => {
    doc.setFont('helvetica', style); doc.setFontSize(size); doc.setTextColor(...color); doc.text(t, MARGIN, y);
  };
  line(r.companyName || r.title, 14, 13, 'bold');
  line(r.title, 12, 19, 'bold');
  line(r.subtitle || '', 9, 24, 'normal', MUTED);
  line(`Printed: ${printedAt}${r.printedBy ? ` by ${r.printedBy}` : ''}`, 8, 28.5, 'italic', MUTED);

  // Per bulan: 14 kolom angka dalam satu halaman, jadi tanpa sen dan huruf lebih kecil.
  const dense = view === 'monthly' && cols.length > 10;
  const nMoney = cols.filter(c => c.type === 'money').length;
  const fixed: Record<string, number> = dense ? { account_code: 14, name: 36 } : view === 'summary' ? { account_code: 24, name: 45, place: 56 } : { account_code: 22, name: 60, place: 70 };
  const rest = (W - 2 * MARGIN - cols.reduce((s, c) => s + (fixed[c.key] ?? 0), 0)) / nMoney;
  const money = (v: number) => (dense ? (Math.abs(v) < 0.5 ? '-' : Math.round(v).toLocaleString('id-ID')) : glPdfMoney(v));
  let stripe = 0;
  const body: CellInput[][] = m.rows.map(x => {
    if (x.kind === 'section') { stripe = 0; return [{ content: String(x.cells.account_code.v), colSpan: cols.length, styles: { fontStyle: 'bold', fillColor: SECTION, halign: 'left' } }]; }
    const strong = x.kind === 'total' || x.kind === 'grand';
    const fill = strong ? TOTAL : stripe++ % 2 === 0 ? WHITE : STRIPE;
    return cols.map(c => {
      const v = x.cells[c.key]?.v ?? null;
      const styles: Partial<Styles> = { fillColor: fill, fontStyle: strong ? 'bold' : x.kind === 'auto' ? 'italic' : 'normal' };
      if (x.flagged && c.key === 'closing') styles.textColor = [185, 28, 28];
      return { content: v === null ? (x.kind === 'account' ? '-' : '') : typeof v === 'number' ? money(v) : v, styles };
    });
  });
  autoTable(doc, {
    startY: 32, margin: { left: MARGIN, right: MARGIN, top: MARGIN, bottom: 14 }, head: [cols.map(c => c.header)], body, theme: 'plain', rowPageBreak: 'avoid',
    styles: { font: 'helvetica', fontSize: dense ? 5.4 : 7.5, cellPadding: { top: 0.9, bottom: 0.9, left: dense ? 0.5 : 1.4, right: dense ? 0.5 : 1.4 }, textColor: TEXT, overflow: 'linebreak', valign: 'middle' },
    headStyles: { fillColor: HEADER, textColor: WHITE, fontStyle: 'bold', halign: 'center', minCellHeight: 9 },
    columnStyles: Object.fromEntries(cols.map((c, i) => [i, { cellWidth: fixed[c.key] ?? rest, halign: c.type === 'money' ? 'right' : c.type === 'code' ? 'center' : 'left' }])),
    didDrawCell: hook => {
      if (hook.section !== 'body' || m.rows[hook.row.index]?.kind !== 'grand') return;
      doc.setDrawColor(...BORDER); doc.setLineWidth(0.2);
      doc.line(hook.cell.x, hook.cell.y, hook.cell.x + hook.cell.width, hook.cell.y);
    },
  });
  const pages = doc.getNumberOfPages();
  for (let p = 1; p <= pages; p++) {
    doc.setPage(p); doc.setFont('helvetica', 'normal'); doc.setFontSize(7.5); doc.setTextColor(...MUTED);
    doc.text(`Page ${p} of ${pages}`, W - MARGIN, H - 7, { align: 'right' });
  }
  return doc;
}

/** Laporan untuk tombol Download: Excel & PDF bergaya General Ledger, CSV berisi baris yang sama. */
export function buildTrialBalanceReport(tb: TrialBalance, view: TbView, companyName: string, printedBy: string | undefined, displayCode: (c: string) => string): PrintReport {
  const m = buildModel(tb, view, displayCode);
  const { range_start: s, end_date: e } = tb.periode;
  const rows: PrintRow[] = m.rows.map(x => Object.fromEntries(m.columns.map(c => [c.key, x.cells[c.key]?.v ?? null])));
  const report: PrintReport = {
    title: NAME(view), companyName, printedBy, orientation: 'landscape', fileBase: `${NAME(view).replace(/ /g, '-')}-${s}_to_${e}`,
    subtitle: `Period ${s} – ${e} · ${tb.filter.status_filter === 'all' ? 'Working (includes unposted)' : 'Actual (posted only)'} · IDR · Contra accounts such as accumulated depreciation are negative`,
    table: { columns: m.columns.map(c => ({ key: c.key, header: c.header, type: c.type === 'money' ? 'money' : 'text' }) as PrintColumn), rows },
  };
  const now = formatAuditTime(new Date().toISOString());
  report.render = { excel: () => buildExcel(m, report, view, now), pdf: () => buildPdf(m, report, view, now) };
  return report;
}
