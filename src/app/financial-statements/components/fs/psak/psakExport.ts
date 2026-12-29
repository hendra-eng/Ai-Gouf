import type { PrintReport } from '@/lib/printExport';
import { ledgerRender, ledgerTable, type Model } from '@/lib/ledgerStyleExport';
import { L, type CashLine, type Lang, type MonthRow, type Presentation, type Psak118, type StatementRow } from '@/lib/psak118Store';
import { Builder, ledgerSubtitle } from '../statementExport';
import { fmtDate } from '../fsFormat';
import { BASE_LABEL, monthLabel, tx } from './psakUi';

// Unduhan halaman PSAK 118, bergaya General Ledger seperti laporan lain. Subtotal dan total ditulis sebagai rumus.

export interface PsakExport { d: Psak118; lang: Lang; show: Presentation; printedBy?: string }
const range = (p: { start: string; end: string }) => `${fmtDate(p.start)} - ${fmtDate(p.end)}`;

function report(model: Model, title: string, file: string, note: string, { d, printedBy }: PsakExport): PrintReport {
  const r: PrintReport = { title, fileBase: `${file}-${d.period.start}_to_${d.period.end}`, companyName: d.client.company_name ?? '', subtitle: ledgerSubtitle(d.period, note), orientation: 'landscape', printedBy, table: ledgerTable(model) };
  r.render = ledgerRender(model, r);
  return r;
}
const sheet = (o: PsakExport, name: string, cmp: boolean) => new Builder({
  sheet: name, idx: cmp ? [0, 1] : [0], headers: cmp ? [range(o.d.period), range(o.d.compare_period)] : [range(o.d.period)], compare: cmp ? { a: 0, b: 1, header: tx('change', o.lang) } : null,
});

type AnyRow = StatementRow | MonthRow;
/** Baris laba rugi; `v` menentukan kolomnya (periode + pembanding, atau per bulan). */
function statementRows<R extends AnyRow>(b: Builder, rows: R[], lang: Lang, v: (x: { amount: number; compare?: number | null; months?: number[] }) => number[]) {
  let since: string[] = [], before: string | null = null;
  (rows as AnyRow[]).forEach(r => {
    if (r.type === 'category') b.section(L(r, lang));
    else if (r.type === 'line') { b.line(L(r, lang), v(r), r.accounts.map(a => ({ code: a.code, name: a.name, v: v(a) })), r.key); since.push(r.key); }
    else if (r.type === 'sum') b.derived(L(r, lang), v(r), r.key, Object.fromEntries(r.of.map(k => [k, 1 as const])), 'total');
    else {
      b.derived(L(r, lang), v(r), r.key, Object.fromEntries([...(before ? [before] : []), ...since].map(k => [k, 1 as const])), r.required ? 'grand' : 'total');
      before = r.key; since = [];
    }
  });
}

export function psakStatementReport(o: PsakExport): PrintReport {
  const { d, lang, show } = o, b = sheet(o, 'PSAK 118', d.has_compare), v = (x: { amount: number; compare?: number | null }) => [x.amount, x.compare ?? 0];
  const st = show === 'nature' ? d.statement_nature : d.statement, c = d.comprehensive;
  statementRows(b, st.rows, lang, v);
  b.section(tx('oci', lang));
  c.groups.forEach(g => b.line(L(g, lang), v(g), g.accounts.map(a => ({ code: a.code, name: a.name, v: v(a) })), `oci:${g.key}`));
  if (c.groups.length) b.derived(tx('totalOci', lang), v(c.oci), 'oci', Object.fromEntries(c.groups.map(g => [`oci:${g.key}`, 1 as const])), 'total');
  else b.plain(tx('noOci', lang), [0, 0], 'oci', 'auto');
  b.derived(tx('comprehensive', lang), v(c.total), 'comprehensive', { profit: 1, oci: 1 });
  b.plain(tx('opdai', lang), v(st.summary.opdai), 'opdai', 'auto');
  return report(b.build(), tx('statement', lang), 'PSAK-118-Profit-or-Loss', 'negative = reduces the profit', o);
}

export function psakMonthsReport(o: PsakExport): PrintReport {
  const { d, lang, show } = o, m = (show === 'nature' ? d.months_nature : d.months)!, v = (x: { months?: number[] }) => x.months ?? [];
  const b = new Builder({ sheet: 'PSAK 118 Per Month', idx: m.columns.map((_, i) => i), headers: m.columns.map(c => monthLabel(c, lang)), sum: tx('total', lang), compare: null });
  statementRows(b, m.rows, lang, v);
  b.plain(tx('opdai', lang), v(m.opdai), 'opdai', 'auto');
  return report(b.build(), tx('statement', lang), 'PSAK-118-Profit-or-Loss-per-Month', 'negative = reduces the profit', o);
}

export function psakPositionReport(o: PsakExport): PrintReport {
  const { d, lang } = o, p = d.position, cmp = p.has_compare, v = (x: { amount: number; compare: number }) => [x.amount, x.compare];
  const b = new Builder({ sheet: 'PSAK 118 Position', idx: cmp ? [0, 1] : [0], headers: cmp ? [fmtDate(p.as_of), fmtDate(p.compare_as_of)] : [fmtDate(p.as_of)], compare: cmp ? { a: 0, b: 1, header: tx('change', lang) } : null });
  p.sections.forEach(s => {
    b.section(tx(s.key, lang));
    s.lines.forEach(l => b.line(L(l, lang), v(l), l.accounts.map(a => ({ code: a.code, name: a.name, v: v(a) })), l.key));
    b.total(`${tx('total', lang)} ${tx(s.key, lang).toLowerCase()}`, v(s), s.key);
    if (s.key === 'non_current_assets') b.derived(tx('assets', lang), v(p.totals.assets), 'assets', { current_assets: 1, non_current_assets: 1 });
    if (s.key === 'non_current_liabilities') b.derived(tx('liabilities', lang), v(p.totals.liabilities), 'liabilities', { current_liabilities: 1, non_current_liabilities: 1 });
  });
  b.derived(tx('liabilities_and_equity', lang), v(p.totals.liabilities_and_equity), 'le', { liabilities: 1, equity: 1 });
  return report(b.build(), tx('position', lang), 'PSAK-118-Financial-Position', `as of ${fmtDate(p.as_of)}`, o);
}

export function psakCashReport(o: PsakExport): PrintReport {
  const { d, lang } = o, c = d.cash_flow, y = c.compare, b = sheet(o, 'PSAK 118 Cash Flow', !!y);
  const lines = (list: CashLine[]) => list.map(l => { b.line(L(l, lang), [l.amount, l.compare ?? 0], l.accounts.map(a => ({ code: a.code, name: a.name, v: [a.amount, a.compare ?? 0] })), l.key); return l.key; });
  const sum = (keys: string[]) => Object.fromEntries(keys.map(k => [k, 1 as const]));
  b.section(tx('opCash', lang));
  b.plain(tx('op', lang), [c.operating_profit, y?.operating_profit ?? 0], 'op');
  const ops = ['op', ...lines(c.adjustments), ...lines(c.working_capital)];
  if (c.tax.length) { b.derived(tx('fromOps', lang), [c.cash_from_operations, y?.cash_from_operations ?? 0], 'fromOps', sum(ops), 'total'); b.derived(tx('netOp', lang), [c.operating_total, y?.operating_total ?? 0], 'netOp', sum(['fromOps', ...lines(c.tax)])); }
  else b.derived(tx('netOp', lang), [c.operating_total, y?.operating_total ?? 0], 'netOp', sum(ops));
  b.section(tx('invCash', lang)); b.derived(tx('netInv', lang), [c.investing_total, y?.investing_total ?? 0], 'netInv', sum(lines(c.investing)));
  b.section(tx('finCash', lang)); b.derived(tx('netFin', lang), [c.financing_total, y?.financing_total ?? 0], 'netFin', sum(lines(c.financing)));
  b.section(tx('net', lang));
  if (c.fx_on_cash || y?.fx_on_cash) { b.derived(tx('beforeFx', lang), [c.net_before_fx, y?.net_before_fx ?? 0], 'beforeFx', { netOp: 1, netInv: 1, netFin: 1 }, 'total'); b.plain(tx('fxCash', lang), [c.fx_on_cash, y?.fx_on_cash ?? 0], 'fx'); b.derived(tx('net', lang), [c.net_change, y?.net_change ?? 0], 'net', { beforeFx: 1, fx: 1 }, 'total'); }
  else b.derived(tx('net', lang), [c.net_change, y?.net_change ?? 0], 'net', { netOp: 1, netInv: 1, netFin: 1 }, 'total');
  b.plain(tx('open', lang), [c.opening_cash, y?.opening_cash ?? 0], 'open'); b.derived(tx('end', lang), [c.ending_cash, y?.ending_cash ?? 0], 'end', { open: 1, net: 1 });
  return report(b.build(), tx('cash', lang), 'PSAK-118-Cash-Flow', 'positive = cash in, negative = cash out', o);
}

export function psakNotesReport(o: PsakExport): PrintReport {
  const { d, lang } = o, b = sheet(o, 'PSAK 118 Notes', d.has_compare), n = d.natures;
  n.rows.forEach(r => {
    b.section(L(r, lang));
    n.columns.forEach(c => { const x = [r.columns[c.key] ?? 0, r.compare_columns[c.key] ?? 0]; if (Math.abs(x[0]) >= 0.005 || Math.abs(x[1]) >= 0.005) b.line(L(c, lang), x, []); });
    b.plain(`${tx('total', lang)}: ${L(r, lang)}`, [r.amount, r.compare ?? 0], `n-${r.key}`, 'total');
  });
  d.measures.forEach(m => {
    b.section(m.name);
    b.plain(BASE_LABEL[m.base][lang], [m.base_amount, m.base_compare ?? 0], `${m.id}-base`);
    const keys = [`${m.id}-base`];
    m.adjustments.forEach((a, i) => {
      b.plain(a.label, [a.amount, a.compare ?? 0], `${m.id}-${i}`); keys.push(`${m.id}-${i}`);
      if (a.tax_rate > 0) { b.plain(`${lang === 'id' ? 'Dampak pajak' : 'Tax effect'} ${a.tax_rate}%${m.after_tax ? '' : lang === 'id' ? ' (hanya diungkapkan)' : ' (disclosed only)'}`, [a.tax_effect, a.compare_tax_effect ?? 0], `${m.id}-${i}t`, 'auto'); if (m.after_tax) keys.push(`${m.id}-${i}t`); }
    });
    b.derived(m.name, [m.amount, m.compare ?? 0], `${m.id}-total`, Object.fromEntries(keys.map(k => [k, 1 as const])));
  });
  return report(b.build(), d.measures.length ? `${tx('nature', lang)}, ${tx('measures', lang)}` : tx('nature', lang), 'PSAK-118-Notes', 'expenses by nature are positive', o);
}

/** Baris lama dan baris barunya untuk tahun pembanding (par. C3), atau periode ini kalau tahun lalu belum ada. */
export function psakTransitionReport(o: PsakExport): PrintReport {
  const { d, lang } = o, t = d.transition, period = t.period === 'compare' ? d.compare_period : d.period;
  const cat = new Map(d.categories.map(c => [c.key, L(c, lang)]));
  const b = new Builder({ sheet: 'PSAK 118 Reconciliation', idx: [0, 1], headers: lang === 'id' ? ['Penyajian sebelumnya', 'PSAK 118'] : ['Previous presentation', 'PSAK 118'], compare: null });
  const olds: Record<string, 1> = {}, news: number[] = [];
  let section = '';
  t.rows.forEach((r, i) => {
    if (r.section !== section) { section = r.section; b.section(lang === 'id' ? r.section_label_id : r.section_label); }
    b.plain(L(r, lang), [r.amount, 0], `o${i}`, 'sub'); olds[`o${i}`] = 1;
    r.to.forEach((x, k) => { b.line(`${cat.get(x.category)}: ${L(x, lang)}`, [0, x.amount], [], `n${i}-${k}`); olds[`n${i}-${k}`] = 1; news.push(x.amount); });
  });
  b.derived(BASE_LABEL.profit[lang], [t.rows.reduce((a, r) => a + r.amount, 0), news.reduce((a, v) => a + v, 0)], 'total', olds);
  return report(b.build(), tx('transition', lang), 'PSAK-118-Reconciliation', 'negative = reduces the profit', { ...o, d: { ...d, period } });
}
