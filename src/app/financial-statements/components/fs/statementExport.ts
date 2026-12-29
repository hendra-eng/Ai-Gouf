import { HEADER_ROW, columnLetters, ledgerRender, ledgerTable, type Cell, type Column, type Kind, type Model, type Row } from '@/lib/ledgerStyleExport';
import type { PrintReport } from '@/lib/printExport';
import type { ChangesInEquity } from '@/lib/fsStore';
import { kodeAkun } from '@/lib/accountCode';
import { ASSET_SECTIONS, LIAB_SECTIONS, type Merged, type MSection } from './bs/bsData';
import type { PlMerged } from './pl/plData';
import type { CfMerged, Method } from './cf/cfData';
import { fmtDate } from './fsFormat';

// Isi unduhan Excel & CSV Balance Sheet, Profit & Loss, Cash Flow, dan Changes in Equity. Gayanya General Ledger
// (lib/ledgerStyleExport.ts). Aturan yang sama di keempatnya:
//   - baris laporan (tebal) diikuti rincian akunnya, bisa dilipat;
//   - baris laporan = jumlah akunnya, total = jumlah baris laporan, laba / kas akhir dihitung dari total: semuanya rumus;
//   - baris yang nol di semua kolom yang ditampilkan tidak ditulis;
//   - angkanya persis yang tampil di halaman (biaya dan beban bernilai positif).

/** Kolom perubahan: nilai kolom `a` dikurangi kolom `b` (index data). */
export interface Compare { a: number; b: number; header?: string }

const nol = (v: number | null | undefined) => Math.abs(v ?? 0) < 0.005;
const round2 = (v: number) => Math.round(v * 100) / 100 + 0;

interface Spec {
  sheet: string; idx: number[]; headers: string[];
  /** Kolom jumlah semua kolom `idx` (tampilan bulanan P&L). */
  sum?: string;
  /** Kolom data yang ditaruh sesudah `idx` dan tidak ikut dijumlah (Total Cash Flow). */
  compare?: Compare | null;
  /** Persen dari baris total ini (Total Revenue). */
  share?: { header: string; of: string };
}

/** Penyusun tabel bersama: menerima nilai per index data, menulis kolom tampil, selisih, persen, dan rumusnya. */
export class Builder {
  readonly rows: Row[] = [];
  readonly columns: Column[];
  readonly L: Record<string, string>;
  private readonly keys: string[];
  private readonly byKey: Record<string, number> = {}; // kunci baris -> nomor baris Excel
  private lineRows: number[] = [];

  constructor(private readonly spec: Spec) {
    this.keys = spec.idx.map((_, i) => `c${i}`);
    this.columns = [
      { key: 'account_code', header: 'Account Code', type: 'code', width: 16 }, { key: 'name', header: 'Description', type: 'text', width: 44 },
      ...spec.headers.map((h, i) => ({ key: `c${i}`, header: h, type: 'money', width: 20 }) as Column),
      ...(spec.sum ? [{ key: 'sum', header: spec.sum, type: 'money', width: 20 } as Column] : []),
      ...(spec.compare ? [{ key: 'change', header: spec.compare.header ?? 'Change', type: 'money', width: 20 } as Column, { key: 'change_pct', header: 'Change %', type: 'percent', width: 14 } as Column] : []),
      ...(spec.share ? [{ key: 'share', header: spec.share.header, type: 'percent', width: 16 } as Column] : []),
    ];
    this.L = columnLetters(this.columns);
  }

  private next() { return HEADER_ROW + this.rows.length + 1; }
  /** Kolom yang nilainya dijumlah ke bawah. */
  private get money() { return [...this.keys, ...(this.spec.sum ? ['sum'] : [])]; }
  shown(v: number[]) { return this.spec.idx.some(i => !nol(v[i])); }

  private push(kind: Kind, name: string, v: number[] | null, opts: { code?: string | null; key?: string; detail?: boolean; f?: (letter: string) => string } = {}) {
    const cells: Record<string, Cell> = { account_code: { v: opts.code ?? null }, name: { v: name } };
    if (v) {
      const { idx, sum, compare } = this.spec;
      idx.forEach((d, i) => { cells[`c${i}`] = { v: round2(v[d]), f: opts.f?.(this.L[`c${i}`]) }; });
      if (sum) cells.sum = { v: round2(idx.reduce((t, d) => t + v[d], 0)), f: `SUM(${this.L.c0}{r}:${this.L[`c${idx.length - 1}`]}{r})` };
      if (compare) {
        const A = this.L[`c${idx.indexOf(compare.a)}`], B = this.L[`c${idx.indexOf(compare.b)}`];
        const change = round2(v[compare.a]) - round2(v[compare.b]);
        cells.change = { v: round2(change), f: `${A}{r}-${B}{r}` };
        cells.change_pct = nol(v[compare.b]) ? { v: '-' } : { v: change / Math.abs(round2(v[compare.b])), f: `${this.L.change}{r}/ABS(${B}{r})` };
      }
    }
    if (opts.key) this.byKey[opts.key] = this.next();
    this.rows.push({ kind, cells, detail: opts.detail });
  }

  section(label: string) { this.rows.push({ kind: 'section', cells: { account_code: { v: label } } }); this.lineRows = []; }
  sub(label: string) { this.push('sub', label, null); }

  /** Baris laporan + rincian akunnya. */
  line(label: string, v: number[], accounts: { code: string | null; name: string; v: number[] }[] = [], key?: string) {
    const list = accounts.filter(a => this.shown(a.v));
    if (!list.length && !this.shown(v) && !key) return;
    const at = this.next();
    this.lineRows.push(at);
    this.push('line', label, v, { key, f: list.length ? l => `SUM(${l}${at + 1}:${l}${at + list.length})` : undefined });
    list.forEach(a => this.push(a.code ? 'account' : 'auto', a.name, a.v, { code: a.code ? kodeAkun(a.code) : null, detail: true }));
  }

  /** Jumlah semua baris laporan sejak judul kelompok terakhir. */
  total(label: string, v: number[], key: string, kind: Kind = 'total') {
    const rows = [...this.lineRows];
    this.push(kind, label, v, { key, f: rows.length ? l => rows.map(r => `${l}${r}`).join('+') : undefined });
  }

  /** Baris dari baris lain, mis. { gross: 1, opex: -1 }. */
  derived(label: string, v: number[], key: string, of: Record<string, 1 | -1>, kind: Kind = 'grand') {
    const parts = Object.entries(of).filter(([k]) => this.byKey[k]);
    this.push(kind, label, v, { key, f: parts.length ? l => parts.map(([k, s]) => `${s < 0 ? '-' : '+'}${l}${this.byKey[k]}`).join('').replace(/^\+/, '') : undefined });
  }

  plain(label: string, v: number[], key?: string, kind: Kind = 'line') { this.push(kind, label, v, { key }); }

  /** Rasio di bagian Key Figures: pembilang / penyebut per kolom. */
  ratio(label: string, num: number[], den: number[], numKey: string, denKey: string, fmt: 'percent' | 'ratio') {
    const { idx, sum } = this.spec;
    const cells: Record<string, Cell> = { account_code: { v: null }, name: { v: label } };
    const put = (k: string, a: number, b: number) => { cells[k] = nol(b) ? { v: null } : { v: round2(a) / round2(b), fmt, f: `${this.L[k]}${this.byKey[numKey]}/${this.L[k]}${this.byKey[denKey]}` }; };
    idx.forEach((d, i) => put(`c${i}`, num[d], den[d]));
    if (sum) put('sum', idx.reduce((t, d) => t + num[d], 0), idx.reduce((t, d) => t + den[d], 0));
    this.rows.push({ kind: 'auto', cells });
  }

  build(): Model {
    const { share } = this.spec;
    if (share && this.byKey[share.of]) {
      const base = this.byKey[share.of], from = this.spec.sum ? 'sum' : `c${this.spec.compare ? this.spec.idx.indexOf(this.spec.compare.a) : 0}`;
      const den = Number(this.rows[base - HEADER_ROW - 1].cells[from]?.v ?? 0);
      this.rows.forEach(r => {
        const c = r.cells[from];
        if (!nol(den) && typeof c?.v === 'number' && !c.fmt) r.cells.share = { v: c.v / den, f: `${this.L[from]}{r}/${this.L[from]}$${base}` };
      });
    }
    const wide = this.money.length > 8;
    return { sheet: this.spec.sheet, columns: this.columns, rows: this.rows, pdfWidths: wide ? { account_code: 14, name: 48 } : { account_code: 22, name: 74 },
      ...(wide ? { freezeColumns: 2, pagesWide: Math.ceil(this.columns.length / 9) } : {}) };
  }
}

// ── Balance Sheet ────────────────────────────────────────────────────

export function bsModel(m: Merged, idx: number[], headers: string[], compare?: Compare | null): Model {
  const b = new Builder({ sheet: 'Balance Sheet', idx, headers, compare });
  const block = (s: MSection, label: string, key: string) => {
    b.section(label);
    s.lines.forEach(l => b.line(l.label, l.v, l.accounts));
    b.total(`Total ${label.toLowerCase()}`, s.v, key);
  };
  const LABEL: Record<string, string> = { current_assets: 'Current assets', non_current_assets: 'Non-current assets', current_liabilities: 'Current liabilities', non_current_liabilities: 'Non-current liabilities' };
  ASSET_SECTIONS.forEach(k => block(m.sec(k), LABEL[k], k));
  b.derived('Total assets', m.assets, 'assets', Object.fromEntries(ASSET_SECTIONS.map(k => [k, 1])) as Record<string, 1>);
  LIAB_SECTIONS.forEach(k => block(m.sec(k), LABEL[k], k));
  b.derived('Total liabilities', m.liabilities, 'liabilities', Object.fromEntries(LIAB_SECTIONS.map(k => [k, 1])) as Record<string, 1>);
  block(m.sec('equity'), 'Equity', 'equity');
  b.derived('Total liabilities and equity', m.le, 'le', { liabilities: 1, equity: 1 });
  b.derived('Difference (should be zero)', m.assets.map((v, i) => v - m.le[i]), 'diff', { assets: 1, le: -1 }, 'auto');
  b.section('Key figures');
  b.derived('Working capital (current assets minus current liabilities)', m.workingCapital, 'wc', { current_assets: 1, current_liabilities: -1 }, 'auto');
  b.ratio('Current ratio (current assets ÷ current liabilities)', m.sec('current_assets').v, m.sec('current_liabilities').v, 'current_assets', 'current_liabilities', 'ratio');
  b.ratio('Debt to equity (total liabilities ÷ total equity)', m.liabilities, m.equity, 'liabilities', 'equity', 'ratio');
  return b.build();
}

// ── Profit & Loss ────────────────────────────────────────────────────

export function plModel(m: PlMerged, idx: number[], headers: string[], opts: { compare?: Compare | null; sum?: string }): Model {
  const b = new Builder({ sheet: 'Profit and Loss', idx, headers, compare: opts.compare, sum: opts.sum, share: { header: '% of Revenue', of: 'revenue' } });
  const block = (key: string, label: string, always = false) => {
    const s = m.sec(key);
    if (!always && !b.shown(s.v) && !s.lines.some(l => b.shown(l.v))) return;
    b.section(label);
    s.lines.forEach(l => b.line(l.label, l.v, l.accounts));
    b.total(`Total ${label.toLowerCase()}`, s.v, key);
  };
  block('revenue', 'Revenue', true);
  block('cost_of_sales', 'Cost of sales');
  b.derived('Gross profit', m.grossProfit, 'gross', { revenue: 1, cost_of_sales: -1 });
  block('operating_expenses', 'Operating expenses');
  b.derived('Operating profit', m.operatingProfit, 'operating', { gross: 1, operating_expenses: -1 });
  block('other_income', 'Other income');
  block('other_expense', 'Other expenses');
  b.derived('Profit before tax', m.pbt, 'pbt', { operating: 1, other_income: 1, other_expense: -1 });
  block('income_tax', 'Income tax');
  b.derived('Net profit', m.netProfit, 'net', { pbt: 1, income_tax: -1 });
  b.section('Key figures');
  b.ratio('Gross profit margin', m.grossProfit, m.revenue, 'gross', 'revenue', 'percent');
  b.ratio('Operating profit margin', m.operatingProfit, m.revenue, 'operating', 'revenue', 'percent');
  b.ratio('Net profit margin', m.netProfit, m.revenue, 'net', 'revenue', 'percent');
  return b.build();
}

// ── Cash Flow ────────────────────────────────────────────────────────

export function cfReport(m: CfMerged, method: Method, labels: string[], totalLabel: string, opts: {
  companyName: string; period: { start: string; end: string }; fileBase: string; printedBy?: string; compare: { label: string; index: number };
}): PrintReport {
  // Satu kolom periode = sama dengan totalnya, jadi kolom total saja yang ditulis.
  const single = labels.length <= 1;
  const idx = [...(single ? [] : labels.map((_, i) => i)), m.TOTAL, opts.compare.index];
  const b = new Builder({ sheet: 'Cash Flow', idx, headers: [...(single ? [] : labels), totalLabel, opts.compare.label], compare: { a: m.TOTAL, b: opts.compare.index } });
  const rows = m.rows[method];
  let group = 'op';
  rows.forEach(r => {
    if (r.kind === 'heading') { b.section(r.label.replace(/^Cash Flows from (\w+) Activities$/, '$1 activities')); group = r.key.slice(2); }
    else if (r.kind === 'sub') b.sub(r.label);
    else if (r.kind === 'line') b.line(r.label, r.v, r.accounts);
    else if (r.kind === 'total') b.total(sentence(r.label), r.v, group);
    else if (r.key === 'net') { b.section('Cash and cash equivalents'); b.derived('Net increase (decrease) in cash', r.v, 'net', { op: 1, inv: 1, fin: 1 }, 'total'); }
    else if (r.key === 'open') b.plain('Cash at the beginning of the period', r.v, 'open');
    else if (r.key === 'end') b.derived('Cash at the end of the period', r.v, 'end', { open: 1, net: 1 });
  });
  const end = rows.find(r => r.key === 'end')!.v;
  b.plain('Cash on the Balance Sheet', m.balanceSheetCash, 'bs', 'auto');
  b.derived('Difference (should be zero)', end.map((v, i) => v - m.balanceSheetCash[i]), 'diff', { end: 1, bs: -1 }, 'auto');
  const model = b.build();
  const report: PrintReport = {
    title: `Cash Flow Statement (${method === 'direct' ? 'Direct' : 'Indirect'} Method)`, fileBase: opts.fileBase, companyName: opts.companyName,
    subtitle: ledgerSubtitle(opts.period, 'positive = cash in, negative = cash out'), orientation: 'landscape', printedBy: opts.printedBy, table: ledgerTable(model),
  };
  report.render = ledgerRender(model, report);
  return report;
}

const sentence = (s: string) => s.charAt(0) + s.slice(1).toLowerCase();

export const ledgerSubtitle = (p: { start?: string; end: string }, note?: string) =>
  `${p.start ? `Period ${p.start} – ${p.end}` : `As of ${p.end}`} · Actual (posted only) · IDR${note ? ` · ${note}` : ''}`;

// ── Changes in Equity ────────────────────────────────────────────────

export function equityReport(d: ChangesInEquity, companyName: string, printedBy?: string): PrintReport {
  const columns: Column[] = [
    { key: 'account_code', header: 'Account Code', type: 'code', width: 16 }, { key: 'name', header: 'Description', type: 'text', width: 44 },
    ...d.components.map(c => ({ key: c.key, header: c.label, type: 'money', width: 20 }) as Column), { key: 'total', header: 'Total Equity', type: 'money', width: 20 },
  ];
  const L = columnLetters(columns), comps = d.components.map(c => c.key);
  const across = `SUM(${L[comps[0]]}{r}:${L[comps[comps.length - 1]]}{r})`;
  const rows: Row[] = [];
  const at = () => HEADER_ROW + rows.length + 1;
  const summed: number[] = [];
  const section = (label: string) => rows.push({ kind: 'section', cells: { account_code: { v: label } } });
  const row = (kind: Kind, name: string, values: Record<string, number>, total: number, extra: { code?: string | null; detail?: boolean; f?: (k: string) => string | undefined } = {}) => rows.push({ kind, detail: extra.detail, cells: {
    account_code: { v: extra.code ?? null }, name: { v: name }, ...Object.fromEntries(comps.map(k => [k, { v: values[k] ?? 0, f: extra.f?.(k) }])), total: { v: total, f: across },
  } });

  d.rows.forEach(r => {
    if (r.type === 'closing') {
      section('Closing balance');
      row('grand', `Balance at ${fmtDate(d.period.end)}`, r.values, r.total, { f: k => summed.map(n => `${L[k]}${n}`).join('+') });
      return;
    }
    if (r.type === 'opening') section('Opening balance');
    else if (summed.length === 1) section('Changes during the period');
    // Akun yang sama di beberapa komponen menjadi satu baris.
    const accounts = new Map<string, { code: string | null; name: string; v: Record<string, number> }>();
    comps.forEach(k => (r.accounts[k] ?? []).forEach(a => {
      const id = a.code ?? `~${a.name}`, x = accounts.get(id) ?? { code: a.code, name: a.name, v: {} };
      x.v[k] = (x.v[k] ?? 0) + a.amount;
      accounts.set(id, x);
    }));
    const list = [...accounts.values()], start = at();
    summed.push(start);
    const explained = (k: string) => Math.abs(list.reduce((t, a) => t + (a.v[k] ?? 0), 0) - (r.values[k] ?? 0)) < 0.011;
    const last = start + list.length;
    row('line', r.type === 'opening' ? 'Balance at the start of the period' : r.label, r.values, r.total, { f: k => (list.length && explained(k) ? `SUM(${L[k]}${start + 1}:${L[k]}${last})` : undefined) });
    list.forEach(a => row(a.code ? 'account' : 'auto', a.name, a.v, round2(comps.reduce((t, k) => t + (a.v[k] ?? 0), 0)), { code: a.code ? kodeAkun(a.code) : null, detail: true }));
  });
  const closing = at() - 1;
  rows.push({ kind: 'auto', cells: { name: { v: 'Equity on the Balance Sheet' }, total: { v: d.check.balance_sheet_equity } } });
  rows.push({ kind: 'auto', cells: { name: { v: 'Difference (should be zero)' }, total: { v: d.check.difference, f: `${L.total}${closing}-${L.total}${closing + 1}` } } });

  const model: Model = { sheet: 'Changes in Equity', columns, rows, pdfWidths: { account_code: 22, name: 62 } };
  const report: PrintReport = {
    title: 'Statement of Changes in Equity', fileBase: `Changes-in-Equity-${d.period.start}_${d.period.end}`, companyName,
    subtitle: ledgerSubtitle(d.period, 'positive = adds to equity, negative = reduces equity'), orientation: 'landscape', printedBy, table: ledgerTable(model),
  };
  report.render = ledgerRender(model, report);
  return report;
}
