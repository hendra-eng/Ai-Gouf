'use client';

// Analisis laba, biaya, kas, dan perbandingan kuartal. Semua angka dari jurnal yang sudah diposting (monthlyFigures,
// ledgerLines); kalimatnya disusun dari angka itu, tidak ada data contoh.

import React, { useMemo } from 'react';
import Link from 'next/link';
import { Banknote, CalendarClock, ReceiptText, TrendingUp, Wallet } from 'lucide-react';
import { Bar, BarChart, CartesianGrid, Cell, Legend, Line, ComposedChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import SimpleKpiCard, { KpiDelta } from '@/components/shared/SimpleKpiCard';
import { Card } from '@/components/arap/arapSalesUi';
import { useLedgerLines, type LedgerLine } from '@/lib/ledgerLines';
import { BULAN, totalOf, type MonthFigures, type MonthlyFigures, type PlAccount } from '@/lib/monthlyFigures';
import { fmtDate, rupiah as rupiahSen, rupiahShort } from '@/lib/receivablesPayablesStore';
import type { ExportSpec } from '@/lib/tableExport';

const HIJAU = '#0f7d4e'; const MERAH = '#b91c1c'; const ABU = '#a3a3a3';
const th = 'whitespace-nowrap border-y border-neutral-800 bg-neutral-300 px-3 py-2 text-xs font-bold text-black';
const td = 'whitespace-nowrap px-3 py-2.5 text-right tabular-nums';
/** Analisis cukup dalam rupiah bulat; angka sen ada di laporan keuangan dan file export. */
const rupiah = (n: number) => rupiahSen(Math.round(n));
const pct = (a: number, b: number) => (b ? (a - b) / Math.abs(b) * 100 : null);
const tooltip = { borderRadius: 8, border: '1px solid #d4d4d4', fontSize: 12 };
const sumbu = { fontSize: 11, fill: '#525252' };
const B = ({ children }: { children: React.ReactNode }) => <b className="font-semibold text-neutral-900">{children}</b>;
const naik = (v: number) => (v >= 0 ? 'rose' : 'fell');

export type FigureKind = 'profit' | 'expenses' | 'cash' | 'quarters';

export function Ringkasan({ children }: { children: React.ReactNode }) {
  return <Card title="Summary"><p className="max-w-[80ch] px-5 py-4 text-sm leading-relaxed text-neutral-700">{children}</p></Card>;
}

interface Driver { code: string; name: string; before: number; after: number; effect: number }
/** Pengaruh tiap akun ke laba: pendapatan naik = positif, biaya naik = negatif. */
export function drivers(accounts: PlAccount[], nilai: (a: PlAccount) => [number, number]): Driver[] {
  return accounts.map(a => { const [before, after] = nilai(a); return { code: a.code, name: a.name, before, after, effect: (after - before) * (a.kind === 'revenue' ? 1 : -1) }; })
    .filter(d => Math.abs(d.effect) >= 1).sort((x, y) => Math.abs(y.effect) - Math.abs(x.effect));
}
export const quarters = (f: MonthlyFigures) => {
  const q = Math.floor((f.months.length - 1) / 3);
  const potong = (i: number) => (i < 0 ? [] : f.months.slice(i * 3, i * 3 + 3));
  return { no: q + 1, now: potong(q), before: potong(q - 1) };
};
/** Biaya satu baris yang jauh di atas biasanya: lebih dari 3x median akunnya (minimal 5 catatan) dan cukup besar untuk
 *  berarti, minimal 1% dari seluruh biaya. */
export function unusual(lines: LedgerLine[]): (LedgerLine & { usual: number })[] {
  const berarti = lines.reduce((t, l) => t + l.debit - l.credit, 0) / 100;
  const per = new Map<string, LedgerLine[]>();
  lines.filter(l => l.debit > 0).forEach(l => per.set(l.account_code, [...(per.get(l.account_code) ?? []), l]));
  return [...per.values()].flatMap(grup => {
    if (grup.length < 5) return [];
    const urut = grup.map(l => l.debit).sort((a, b) => a - b);
    const m = urut.length >> 1;
    const usual = urut.length % 2 ? urut[m] : (urut[m - 1] + urut[m]) / 2;
    return grup.filter(l => l.debit > usual * 3 && l.debit >= berarti).map(l => ({ ...l, usual }));
  }).sort((a, b) => (b.debit - b.usual) - (a.debit - a.usual));
}

function TabelPengaruh({ judul, sub, data, kiri, kanan }: { judul: string; sub: string; data: Driver[]; kiri: string; kanan: string }) {
  return (
    <Card title={judul} subtitle={sub}>
      <div className="overflow-x-auto"><table className="w-full min-w-[560px] text-sm">
        <thead><tr><th className={`${th} text-left`}>Account</th><th className={`${th} text-right`}>{kiri}</th><th className={`${th} text-right`}>{kanan}</th><th className={`${th} text-right`}>Effect on profit</th></tr></thead>
        <tbody>
          {data.slice(0, 10).map(d => (
            <tr key={d.code} className="border-b border-neutral-300"><td className="px-3 py-2.5">{d.name}</td><td className={`${td} text-neutral-600`}>{rupiah(d.before)}</td><td className={td}>{rupiah(d.after)}</td>
              <td className={`${td} font-semibold ${d.effect > 0 ? 'text-emerald-700' : 'text-red-700'}`}>{d.effect > 0 ? '+' : ''}{rupiah(d.effect)}</td></tr>
          ))}
          {data.length === 0 && <tr><td colSpan={4} className="px-3 py-8 text-center text-xs text-neutral-500">Nothing changed between the two periods.</td></tr>}
        </tbody>
      </table></div>
      {data.length > 10 && <p className="px-5 py-3 text-xs text-neutral-500">Showing the 10 largest of {data.length} accounts.</p>}
    </Card>
  );
}

function Profit({ f }: { f: MonthlyFigures }) {
  const i = f.months.length - 1;
  const kini = f.months[i]; const lalu: MonthFigures | undefined = f.months[i - 1];
  const d = drivers(f.accounts, a => [a.byMonth[i - 1] ?? 0, a.byMonth[i]]);
  const beda = kini.netProfit - (lalu?.netProfit ?? 0);
  const [plus, minus] = [d.find(x => x.effect > 0), d.find(x => x.effect < 0)];
  return (
    <div className="space-y-4">
      <Ringkasan>
        {kini.month} closed with net profit of <B>{rupiah(kini.netProfit)}</B>{lalu && <>, which {naik(beda)} by <B>{rupiah(Math.abs(beda))}</B> from {lalu.month}</>}. Revenue was {rupiah(kini.revenue)}.
        {lalu && plus && <> The biggest help came from <B>{plus.name}</B> ({rupiah(plus.effect)}).</>}{lalu && minus && <> The biggest drag was <B>{minus.name}</B> ({rupiah(minus.effect)}).</>}
        {' '}For the year so far, profit is <B>{rupiah(totalOf(f.months, 'netProfit'))}</B>.
      </Ringkasan>
      <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2 xl:grid-cols-4">
        {([['Net profit', 'netProfit', TrendingUp], ['Revenue', 'revenue', Banknote], ['Operating expenses', 'opex', ReceiptText], ['EBITDA', 'ebitda', Wallet]] as const).map(([l, k, Icon]) => (
          <SimpleKpiCard key={k} label={`${l}, ${kini.month}`} value={rupiah(kini[k])} icon={Icon} note={lalu ? <KpiDelta value={pct(kini[k], lalu[k])} good={k === 'opex' ? kini[k] <= lalu[k] : kini[k] >= lalu[k]} suffix={`vs ${lalu.month}`} /> : 'First month with data'} />
        ))}
      </div>
      <Card title="Net profit each month" subtitle={f.periodLabel}>
        <div className="px-3 py-4"><ResponsiveContainer width="100%" height={240}>
          <BarChart data={f.months} margin={{ left: 12, right: 12 }}><CartesianGrid vertical={false} stroke="#e5e5e5" /><XAxis dataKey="month" tickLine={false} tick={sumbu} /><YAxis width={78} tickLine={false} axisLine={false} tick={sumbu} tickFormatter={(v: number) => rupiahShort(v)} />
            <Tooltip cursor={{ fill: '#f5f5f5' }} formatter={(v: number) => rupiah(v)} contentStyle={tooltip} /><ReferenceLine y={0} stroke="#525252" />
            <Bar dataKey="netProfit" name="Net profit" radius={[4, 4, 0, 0]} maxBarSize={36} isAnimationActive={false}>{f.months.map(m => <Cell key={m.month} fill={m.netProfit >= 0 ? HIJAU : MERAH} />)}</Bar></BarChart>
        </ResponsiveContainer></div>
      </Card>
      {lalu && <TabelPengaruh judul="What changed profit" sub={`${kini.month} compared with ${lalu.month}, by account`} data={d} kiri={lalu.month} kanan={kini.month} />}
    </div>
  );
}

function Expenses({ f }: { f: MonthlyFigures }) {
  const i = f.months.length - 1;
  const { lines, total, loading, error } = useLedgerLines('expense', 5000);
  const aneh = useMemo(() => unusual(lines), [lines]);
  const biaya = f.accounts.filter(a => a.kind === 'cost' && a.total > 0).sort((a, b) => b.total - a.total);
  const jumlah = biaya.reduce((t, a) => t + a.total, 0);
  if (!biaya.length) return <Ringkasan>No expense has been posted in {f.periodLabel}.</Ringkasan>;
  const tiga = biaya.slice(0, 3);
  return (
    <div className="space-y-4">
      <Ringkasan>
        Costs total <B>{rupiah(jumlah)}</B> for {f.periodLabel}. <B>{tiga.map(a => a.name).join(', ')}</B> make up {Math.round(tiga.reduce((t, a) => t + a.total, 0) / jumlah * 100)}% of it.
        {!loading && !error && (aneh.length ? <> {aneh.length} large {aneh.length === 1 ? 'entry stands' : 'entries stand'} out from the usual amounts and {aneh.length === 1 ? 'is' : 'are'} worth a second look.</> : <> No single entry stands out from the usual amounts.</>)}
      </Ringkasan>
      <Card title="Largest costs" subtitle={`${f.periodLabel}, and how ${BULAN[i]} compares with the average month before it`}>
        <div className="overflow-x-auto"><table className="w-full min-w-[640px] text-sm">
          <thead><tr>{['Account', 'Year to date', 'Share', BULAN[i], 'Average before', 'Change'].map((h, x) => <th key={h} className={`${th} ${x ? 'text-right' : 'text-left'}`}>{h}</th>)}</tr></thead>
          <tbody>{biaya.slice(0, 12).map(a => {
            const rata = i ? a.byMonth.slice(0, i).reduce((t, v) => t + v, 0) / i : 0; const p = pct(a.byMonth[i], rata);
            return <tr key={a.code} className="border-b border-neutral-300"><td className="px-3 py-2.5">{a.name}</td><td className={td}>{rupiah(a.total)}</td><td className={`${td} text-neutral-600`}>{(a.total / jumlah * 100).toFixed(1)}%</td><td className={td}>{rupiah(a.byMonth[i])}</td><td className={`${td} text-neutral-600`}>{rupiah(rata)}</td>
              <td className={`${td} ${p === null || Math.abs(p) < 1 ? 'text-neutral-500' : p > 0 ? 'text-red-700' : 'text-emerald-700'}`}>{p === null ? '—' : `${p > 0 ? '+' : ''}${p.toFixed(0)}%`}</td></tr>;
          })}</tbody>
        </table></div>
      </Card>
      <Card title="Entries to check" subtitle="At least 1% of all costs and more than three times the usual amount for the same account. This does not mean they are wrong.">
        {error ? <p role="alert" className="px-5 py-6 text-sm text-red-700">{error}</p> : loading ? <div className="m-5 h-24 animate-pulse rounded bg-neutral-100" /> : (
          <div className="overflow-x-auto"><table className="w-full min-w-[720px] text-sm">
            <thead><tr>{['Date', 'Journal', 'Account', 'Description', 'Amount', 'Usual amount'].map((h, x) => <th key={h} className={`${th} ${x > 3 ? 'text-right' : 'text-left'}`}>{h}</th>)}</tr></thead>
            <tbody>
              {aneh.slice(0, 15).map(l => <tr key={l.id} className="border-b border-neutral-300"><td className="whitespace-nowrap px-3 py-2.5 text-neutral-600">{fmtDate(l.date)}</td><td className="whitespace-nowrap px-3 py-2.5 font-medium">{l.number}</td><td className="whitespace-nowrap px-3 py-2.5">{l.account_name}</td><td className="max-w-[180px] truncate px-3 py-2.5 text-neutral-600" title={l.description ?? ''}>{l.description || '—'}</td><td className={`${td} font-semibold`}>{rupiah(l.debit)}</td><td className={`${td} text-neutral-600`}>{rupiah(l.usual)}</td></tr>)}
              {!aneh.length && <tr><td colSpan={6} className="px-3 py-8 text-center text-xs text-neutral-500">Nothing stands out.</td></tr>}
            </tbody>
          </table>
          {(aneh.length > 15 || total > lines.length) && <p className="px-5 py-3 text-xs text-neutral-500">{aneh.length > 15 && `Showing the 15 largest of ${aneh.length}. `}{total > lines.length && `Checked the latest ${lines.length.toLocaleString('id-ID')} of ${total.toLocaleString('id-ID')} entries.`}</p>}</div>
        )}
      </Card>
    </div>
  );
}

function Cash({ f }: { f: MonthlyFigures }) {
  if (!f.cashMapped) return <Ringkasan>No account is marked as cash or bank for this company, so cash cannot be analyzed. <Link href="/financial-statements/mapping" className="font-semibold text-neutral-900 underline underline-offset-2">Choose the cash accounts</Link></Ringkasan>;
  const awal = f.months[0].openingCash; const akhir = f.months[f.months.length - 1].endingCash;
  const [op, inv, fin] = [totalOf(f.months, 'operatingCash'), totalOf(f.months, 'investingCash'), totalOf(f.months, 'financingCash')];
  const bebanBulanan = f.accounts.filter(a => a.kind === 'cost').reduce((t, a) => t + a.total, 0) / f.months.length;
  const tahan = bebanBulanan > 0 && akhir > 0 ? akhir / bebanBulanan : null;
  return (
    <div className="space-y-4">
      <Ringkasan>
        Cash and bank went from {rupiah(awal)} to <B>{rupiah(akhir)}</B> in {f.periodLabel}. Daily business {op >= 0 ? 'brought in' : 'used'} <B>{rupiah(Math.abs(op))}</B>{fin !== 0 && <>, while owners and lenders {fin > 0 ? 'put in' : 'took out'} {rupiah(Math.abs(fin))}</>}.
        {tahan !== null && <> At the average monthly cost of {rupiah(bebanBulanan)}, the balance covers <B>{tahan < 1 ? `about ${Math.max(1, Math.round(tahan * 30))} days` : `${tahan.toFixed(1).replace(/\.0$/, '')} months`}</B> without new income.</>}
      </Ringkasan>
      <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2 xl:grid-cols-4">
        <SimpleKpiCard label="Cash and bank" value={rupiah(akhir)} icon={Wallet} note={`End of ${f.months[f.months.length - 1].month}`} danger={akhir < 0} />
        <SimpleKpiCard label="Operating" value={rupiah(op)} icon={Banknote} note="Customers, suppliers, expenses" danger={op < 0} />
        <SimpleKpiCard label="Investing" value={rupiah(inv)} icon={ReceiptText} note="Assets bought or sold" />
        <SimpleKpiCard label="Financing" value={rupiah(fin)} icon={CalendarClock} note="Owners and loans" />
      </div>
      <Card title="Cash each month" subtitle="Net change, and the balance at the end of the month">
        <div className="px-3 py-4"><ResponsiveContainer width="100%" height={260}>
          <ComposedChart data={f.months.map(m => ({ ...m, change: m.endingCash - m.openingCash }))} margin={{ left: 12, right: 12 }}><CartesianGrid vertical={false} stroke="#e5e5e5" /><XAxis dataKey="month" tickLine={false} tick={sumbu} /><YAxis width={78} tickLine={false} axisLine={false} tick={sumbu} tickFormatter={(v: number) => rupiahShort(v)} />
            <Tooltip cursor={{ fill: '#f5f5f5' }} formatter={(v: number) => rupiah(v)} contentStyle={tooltip} /><Legend wrapperStyle={{ fontSize: 12 }} /><ReferenceLine y={0} stroke="#525252" />
            <Bar dataKey="change" name="Net change" fill={ABU} radius={[4, 4, 0, 0]} maxBarSize={32} isAnimationActive={false} /><Line dataKey="endingCash" name="Balance" stroke={HIJAU} strokeWidth={2} dot={{ r: 3 }} isAnimationActive={false} /></ComposedChart>
        </ResponsiveContainer></div>
      </Card>
    </div>
  );
}

function Quarters({ f }: { f: MonthlyFigures }) {
  const { no, now, before } = quarters(f);
  if (!before.length) return <Ringkasan>Only the first quarter has data in {f.year}, so there is no earlier quarter to compare it with yet.</Ringkasan>;
  // Kuartal berjalan belum penuh: dibandingkan per bulan supaya adil.
  const [a, b] = [now.length, before.length]; const parsial = a < 3;
  const v = (rows: MonthFigures[], k: 'revenue' | 'opex' | 'cogs' | 'ebitda' | 'netProfit', n: number) => totalOf(rows, k) / (parsial ? n : 1);
  const mulai = (no - 1) * 3;
  const rata = (akun: PlAccount, dari: number, n: number) => akun.byMonth.slice(dari, dari + n).reduce((t, x) => t + x, 0) / (parsial ? n : 1);
  const d = drivers(f.accounts, x => [rata(x, mulai - 3, 3), rata(x, mulai, a)]);
  const laba = [v(before, 'netProfit', b), v(now, 'netProfit', a)];
  const satuan = parsial ? 'average per month' : 'total';
  return (
    <div className="space-y-4">
      <Ringkasan>
        Net profit {naik(laba[1] - laba[0])} from <B>{rupiah(laba[0])}</B> in Q{no - 1} to <B>{rupiah(laba[1])}</B> in Q{no}{parsial && <>, measured as an average per month because Q{no} has only {a} {a === 1 ? 'month' : 'months'} of data</>}.
        {d[0] && <> The largest effect came from <B>{d[0].name}</B> ({d[0].effect > 0 ? '+' : ''}{rupiah(d[0].effect)}).</>}
      </Ringkasan>
      <Card title={`Q${no} compared with Q${no - 1}`} subtitle={`Rupiah, ${satuan}`}>
        <div className="overflow-x-auto"><table className="w-full min-w-[520px] text-sm">
          <thead><tr>{['', `Q${no - 1}`, `Q${no}`, 'Difference', 'Change'].map((h, x) => <th key={h || 'l'} className={`${th} ${x ? 'text-right' : 'text-left'}`}>{h || 'Line'}</th>)}</tr></thead>
          <tbody>{([['Revenue', 'revenue'], ['Cost of sales', 'cogs'], ['Operating expenses', 'opex'], ['EBITDA', 'ebitda'], ['Net profit', 'netProfit']] as const).map(([l, k]) => {
            const [x, y] = [v(before, k, b), v(now, k, a)]; const p = pct(y, x); const baik = k === 'cogs' || k === 'opex' ? y <= x : y >= x;
            return <tr key={k} className="border-b border-neutral-300"><td className="px-3 py-2.5">{l}</td><td className={`${td} text-neutral-600`}>{rupiah(x)}</td><td className={td}>{rupiah(y)}</td><td className={`${td} font-semibold ${Math.abs(y - x) < 1 ? 'text-neutral-500' : baik ? 'text-emerald-700' : 'text-red-700'}`}>{rupiah(y - x)}</td><td className={`${td} text-neutral-600`}>{p === null ? '—' : `${p > 0 ? '+' : ''}${p.toFixed(1)}%`}</td></tr>;
          })}</tbody>
        </table></div>
      </Card>
      <TabelPengaruh judul="What changed profit" sub={`By account, ${satuan}`} data={d} kiri={`Q${no - 1}`} kanan={`Q${no}`} />
    </div>
  );
}

export default function FigureAnalysis({ kind, f }: { kind: FigureKind; f: MonthlyFigures }) {
  if (kind === 'profit') return <Profit f={f} />;
  if (kind === 'expenses') return <Expenses f={f} />;
  if (kind === 'cash') return <Cash f={f} />;
  return <Quarters f={f} />;
}

/** Data mentah di balik analisis, untuk tombol Export. */
export function figureExport(kind: FigureKind, f: MonthlyFigures, clientName: string): ExportSpec<MonthFigures | PlAccount> {
  if (kind === 'expenses') return {
    title: 'Expense analysis', subtitle: `${f.periodLabel}, rupiah`, clientName, fileName: `Expense-analysis-${f.year}`, orientation: 'landscape',
    columns: [{ header: 'Account', value: r => (r as PlAccount).name, width: 32 }, ...f.months.map((m, i) => ({ header: m.month, type: 'money' as const, value: (r: MonthFigures | PlAccount) => (r as PlAccount).byMonth[i] })), { header: 'Total', type: 'money', value: r => (r as PlAccount).total }],
    rows: f.accounts.filter(a => a.kind === 'cost' && Math.abs(a.total) >= 1).sort((a, b) => b.total - a.total),
  };
  const kolom: [string, keyof Omit<MonthFigures, 'month'>][] = kind === 'cash'
    ? [['Opening cash', 'openingCash'], ['Operating', 'operatingCash'], ['Investing', 'investingCash'], ['Financing', 'financingCash'], ['Closing cash', 'endingCash']]
    : [['Revenue', 'revenue'], ['Cost of sales', 'cogs'], ['Gross profit', 'grossProfit'], ['Operating expenses', 'opex'], ['EBITDA', 'ebitda'], ['Net profit', 'netProfit']];
  return {
    title: kind === 'cash' ? 'Cash analysis' : 'Profit analysis', subtitle: `${f.periodLabel}, rupiah`, clientName, fileName: `${kind === 'cash' ? 'Cash' : 'Profit'}-analysis-${f.year}`, orientation: 'landscape',
    columns: [{ header: 'Month', value: r => (r as MonthFigures).month, width: 10 }, ...kolom.map(([header, k]) => ({ header, type: 'money' as const, value: (r: MonthFigures | PlAccount) => (r as MonthFigures)[k] }))],
    rows: f.months,
  };
}
