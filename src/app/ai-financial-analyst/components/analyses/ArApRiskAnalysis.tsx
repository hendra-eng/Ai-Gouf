'use client';

// Risiko piutang (AR) & utang (AP) dari data asli: invoice / bill dan jurnal yang sama dengan halaman AR / AP, jadi angkanya
// sama dengan halaman itu dan dengan Trial Balance. Tingkat risikonya aturan tetap dari umur keterlambatan, bukan tebakan.

import React, { useState } from 'react';
import Link from 'next/link';
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { AlertTriangle, CalendarClock, CircleDashed, Clock, FileText, PieChart, Timer, Wallet } from 'lucide-react';
import { useActiveClient } from '@/lib/activeClient';
import {
  BUCKET_COLOR, BUCKET_LABEL, BUCKETS, fetchArApAging, fetchArApOverview, fetchLedgerCheck, fmtDate, rupiah, SIDE_CONFIG, todayIso, useArApData,
  type AgingReport, type ArApDoc, type ArApOverview, type ArApSide, type LedgerCheck,
} from '@/lib/receivablesPayablesStore';
import InteractiveDonutChart from '@/components/shared/InteractiveDonutChart';
import SimpleKpiCard, { kpiGridClass } from '@/components/shared/SimpleKpiCard';

const WARNA = ['#262626', '#0F7D4E', '#5B8DEF', '#D97706', '#94A3B8', '#D4D4D4'];
type Risiko = 'Critical' | 'High' | 'Medium' | 'Low';
const GAYA: Record<Risiko, string> = { Critical: 'bg-rose-100 text-rose-800', High: 'bg-orange-100 text-orange-800', Medium: 'bg-amber-100 text-amber-800', Low: 'bg-emerald-100 text-emerald-800' };
export const tingkatRisiko = (hariTelat: number): Risiko => (hariTelat > 90 ? 'Critical' : hariTelat > 60 ? 'High' : hariTelat > 30 ? 'Medium' : 'Low');
const persen = (v: number, dari: number) => (dari > 0 ? `${((v / dari) * 100).toFixed(1).replace('.', ',')}%` : '0%');
const jamak = (n: number, s: string) => `${n.toLocaleString('id-ID')} ${s}${n === 1 ? '' : 's'}`;
const kartu = 'relative rounded-lg border border-neutral-300 bg-white p-5 shadow-sm panel-top-line';
const judul = 'mb-3 text-sm font-semibold text-neutral-900';
const th = 'border-y border-neutral-800 px-3 py-2 text-left font-bold text-black';
const Pil = ({ r }: { r: Risiko }) => <span className={`inline-flex rounded-md px-2 py-0.5 text-[11px] font-semibold ${GAYA[r]}`}>{r}</span>;

export default function ArApRiskAnalysis({ side }: { side: ArApSide }) {
  const cfg = SIDE_CONFIG[side];
  const { activeClientId } = useActiveClient();
  const kid = activeClientId ? String(activeClientId) : null;
  const hari = todayIso();
  const ov = useArApData<ArApOverview | null>(kid ? `risk-ov:${side}:${kid}:${hari}` : null, s => fetchArApOverview(side, kid!, hari, 6, s), null);
  const ag = useArApData<AgingReport | null>(kid ? `risk-ag:${side}:${kid}:${hari}` : null, s => fetchArApAging(side, kid!, { as_of: hari, include_details: true }, s), null);
  const lc = useArApData<LedgerCheck | null>(kid ? `risk-lc:${side}:${kid}:${hari}` : null, s => fetchLedgerCheck(side, kid!, hari, false, s), null);
  const [aktif, setAktif] = useState<number | null>(null);

  if (!kid) return <p className={kartu}>Select a company first.</p>;
  const error = ov.error || ag.error;
  if (error) return <p role="alert" className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</p>;
  if (!ov.data || !ag.data) return <div className="h-64 animate-pulse rounded-lg bg-neutral-100" />;

  const k = ov.data.kpi, total = k.total_outstanding, lepas = k.unapplied ?? 0;
  const baris = ag.data.rows, terbuka = baris.filter(r => r.total > 0);
  const dok: ArApDoc[] = baris.flatMap(r => r.invoices).filter(d => d.outstanding > 0);
  const bruto = dok.reduce((n, d) => n + d.outstanding, 0);
  const lama = ov.data.aging.find(a => a.bucket === '91_plus')?.amount ?? 0;
  const batas = new Date(`${hari}T00:00:00`); batas.setDate(batas.getDate() + 7);
  const minggu = dok.filter(d => !d.no_due_date && d.due_date >= hari && new Date(`${d.due_date}T00:00:00`) <= batas).reduce((n, d) => n + d.outstanding, 0);
  const tanpaTempo = k.no_due_date_count ?? 0;
  const telat = dok.filter(d => d.days_overdue > 0).sort((a, b) => b.days_overdue - a.days_overdue || b.outstanding - a.outstanding);
  const pihak = terbuka.map(r => ({ nama: r.party, total: r.total, telat: r.invoices.reduce((n, d) => n + (d.days_overdue > 0 ? d.outstanding : 0), 0), hari: Math.max(0, ...r.invoices.map(d => d.days_overdue)) }))
    .sort((a, b) => b.telat - a.telat || b.total - a.total);
  const besar = [...pihak].sort((a, b) => b.total - a.total), sumPihak = besar.reduce((n, p) => n + p.total, 0);
  const donat = [...besar.slice(0, 5).map((p, i) => ({ name: p.nama, value: p.total, color: WARNA[i] })), ...(besar.length > 5 ? [{ name: 'Others', value: besar.slice(5).reduce((n, p) => n + p.total, 0), color: WARNA[5] }] : [])];
  const satu = cfg.doc.toLowerCase(), banyak = cfg.docs.toLowerCase(), orang = cfg.party.toLowerCase();
  const tiga = besar.slice(0, 3).reduce((n, p) => n + p.total, 0);

  const saran: { key: string; r: Risiko; judul: string; isi: string; href: string; aksi: string }[] = [];
  if (telat.length) {
    const p = pihak[0];
    saran.push({ key: 'p', r: tingkatRisiko(p.hari), judul: `${side === 'ar' ? 'Collect from' : 'Pay'} ${p.nama} first`, isi: `${rupiah(p.telat)} is overdue, the oldest by ${jamak(p.hari, 'day')}.`, href: `${cfg.basePath}?tab=statements&party=${encodeURIComponent(p.nama)}`, aksi: 'Open statement' });
    const lain = telat.find(d => d.party !== p.nama);
    if (lain) saran.push({ key: 'd', r: tingkatRisiko(lain.days_overdue), judul: `Follow up ${satu} ${lain.no}`, isi: `${rupiah(lain.outstanding)} ${side === 'ar' ? 'from' : 'to'} ${lain.party} is ${jamak(lain.days_overdue, 'day')} overdue.`, href: `${cfg.basePath}?tab=invoices&party=${encodeURIComponent(lain.party)}`, aksi: `Open ${banyak}` });
  }
  if (tanpaTempo) saran.push({ key: 't', r: 'Medium', judul: `Set due dates for ${jamak(tanpaTempo, satu)}`, isi: `They come from journals and have no due date, so late ${side === 'ar' ? 'collections' : 'payments'} cannot be seen yet.`, href: cfg.basePath, aksi: `Open ${cfg.title}` });
  if (lc.data && (lc.data.status === 'difference' || lc.data.status === 'no_details')) saran.push({ key: 'l', r: 'High', judul: lc.data.status === 'difference' ? 'Resolve the difference with the Trial Balance' : `Add the ${orang} details`, isi: lc.data.status === 'difference' ? `The Trial Balance shows ${rupiah(lc.data.ledger)}, which differs by ${rupiah(Math.abs(lc.data.difference))} from the ${banyak}.` : `The Trial Balance shows ${rupiah(lc.data.ledger)}, but the ${orang} is not known yet.`, href: cfg.basePath, aksi: `Open ${cfg.title}` });
  if (sumPihak > 0 && besar.length > 3 && tiga / sumPihak > 0.6) saran.push({ key: 'c', r: 'Medium', judul: `Watch the three largest ${cfg.parties.toLowerCase()}`, isi: `${besar.slice(0, 3).map(p => p.nama).join(', ')} hold ${persen(tiga, sumPihak)} of the total.`, href: `${cfg.basePath}?tab=aging`, aksi: 'Open aging' });

  const metrik: { label: string; value: string; icon: React.ElementType; danger?: boolean; note?: string }[] = [
    { label: cfg.kpi.total, value: rupiah(total), icon: Wallet, note: lepas ? `After ${rupiah(-lepas)} not matched` : jamak(k.open_count, `open ${satu}`) },
    { label: 'Overdue', value: rupiah(k.overdue), icon: Timer, danger: k.overdue > 0, note: persen(k.overdue, bruto) + ' of open ' + banyak },
    { label: 'Over 90 days late', value: rupiah(lama), icon: AlertTriangle, danger: lama > 0 },
    { label: cfg.kpi.avgDays, value: k.avg_days_to_settle != null ? `${Math.round(k.avg_days_to_settle)} days` : '—', icon: Clock, note: 'This month' },
    { label: 'Due within 7 days', value: rupiah(minggu), icon: CalendarClock },
    { label: 'No due date', value: String(tanpaTempo), icon: CircleDashed, note: tanpaTempo ? 'Age not known' : 'Every due date is known' },
    { label: 'Not due yet', value: rupiah(bruto - k.overdue), icon: FileText },
    { label: 'Largest three', value: persen(tiga, sumPihak), icon: PieChart, note: `Share of ${cfg.parties.toLowerCase()}` },
  ];

  if (!dok.length && !lepas) {
    return (
      <section className={kartu}>
        <h3 className={judul}>Nothing to analyze yet</h3>
        <p className="text-sm text-neutral-600">{lc.data?.status === 'no_details' ? `The Trial Balance shows ${rupiah(lc.data.ledger)}, but its details are not available yet.` : `There are no open ${banyak} as of ${fmtDate(hari)}.`} <Link href={cfg.basePath} className="font-semibold text-neutral-900 underline underline-offset-2">Open {cfg.title}</Link></p>
      </section>
    );
  }
  return (
    <div className="space-y-5">
      <section className={kartu}>
        <h3 data-zafeb-type="section-heading" className={judul}>Summary</h3>
        <p className="max-w-[80ch] text-sm leading-relaxed text-neutral-700">
          {cfg.kpi.total} are <b className="font-semibold text-neutral-900">{rupiah(total)}</b> as of {fmtDate(hari)}, {k.overdue > 0 ? <><b className="font-semibold text-neutral-900">{rupiah(k.overdue)}</b> of it overdue</> : 'none of it known to be overdue'}.
          {telat.length > 0 && <> The largest overdue balance is {pihak[0].nama}, {rupiah(pihak[0].telat)}.</>}
          {tanpaTempo > 0 && <> {jamak(tanpaTempo, satu)} from journals {tanpaTempo === 1 ? 'has' : 'have'} no due date, so {tanpaTempo === 1 ? 'it is' : 'they are'} not counted as overdue.</>}
        </p>
      </section>

      <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2 2xl:grid-cols-4">{metrik.map(m => <SimpleKpiCard key={m.label} label={m.label} value={m.value} icon={m.icon} danger={!!m.danger} note={m.note} />)}</div>

      <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
        <section className={kartu}>
          <h3 data-zafeb-type="section-heading" className={judul}>By days overdue</h3>
          <ResponsiveContainer width="100%" height={220}>
            <BarChart data={ov.data.aging.map(a => ({ ...a, name: a.bucket === 'current' ? 'Not due' : BUCKET_LABEL[a.bucket] }))} margin={{ top: 4, right: 4, left: 0, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#E5E5E5" vertical={false} />
              <XAxis dataKey="name" tick={{ fontSize: 11, fill: '#737373' }} axisLine={false} tickLine={false} />
              <YAxis tickFormatter={(v: number) => `${Math.round(v / 1e6).toLocaleString('id-ID')} jt`} tick={{ fontSize: 11, fill: '#737373' }} axisLine={false} tickLine={false} width={56} />
              <Tooltip cursor={{ fill: '#F5F5F5' }} formatter={(v: number) => [rupiah(v), 'Outstanding']} contentStyle={{ fontSize: 12, borderRadius: 8, borderColor: '#D4D4D4' }} />
              <Bar dataKey="amount" radius={[4, 4, 0, 0]} maxBarSize={48}>{BUCKETS.map(b => <Cell key={b} fill={BUCKET_COLOR[b]} />)}</Bar>
            </BarChart>
          </ResponsiveContainer>
        </section>
        <section className={kartu}>
          <h3 data-zafeb-type="section-heading" className={judul}>Largest {cfg.parties.toLowerCase()}</h3>
          <div className="flex flex-col items-center gap-4 sm:flex-row">
            <div className="h-44 w-44 shrink-0"><InteractiveDonutChart data={donat} height={176} rawValue activeIndex={aktif} onActiveChange={setAktif} formatValue={(v: number) => rupiah(v)} /></div>
            <ul className="w-full min-w-0 space-y-1.5 text-xs">{donat.map((d, i) => (
              <li key={d.name}><button type="button" onClick={() => setAktif(p => (p === i ? null : i))} className={`flex w-full items-center gap-2 rounded-md px-2 py-1 text-left ${aktif === i ? 'bg-neutral-200' : 'hover:bg-neutral-100'}`}>
                <span className="h-2 w-2 shrink-0 rounded-full" style={{ background: d.color }} /><span className="min-w-0 flex-1 truncate text-neutral-700" title={d.name}>{d.name}</span><span className="font-semibold tabular-nums text-neutral-900">{rupiah(d.value)}</span><span className="w-12 text-right tabular-nums text-neutral-500">{persen(d.value, sumPihak)}</span></button></li>
            ))}</ul>
          </div>
        </section>
      </div>

      <section className={kartu}>
        <div className="mb-3 flex items-center justify-between gap-3"><h3 data-zafeb-type="section-heading" className="text-sm font-semibold text-neutral-900">Overdue {banyak}</h3>
          <Link href={`${cfg.basePath}?tab=invoices`} className="text-xs font-semibold text-neutral-900 underline underline-offset-2">All {banyak}</Link></div>
        {telat.length === 0 ? <p className="text-xs text-neutral-500">No {satu} is known to be overdue.</p> : (
          <div className="overflow-x-auto"><table className="w-full min-w-[560px] text-xs">
            <thead><tr className="bg-neutral-300"><th className={th}>{cfg.doc}</th><th className={th}>{cfg.party}</th><th className={th}>Due date</th><th className={`${th} text-right`}>Outstanding</th><th className={`${th} text-right`}>Days late</th><th className={th}>Risk</th></tr></thead>
            <tbody>{telat.slice(0, 10).map(d => (
              <tr key={d.id} className="border-b border-neutral-200"><td className="px-3 py-2 font-medium text-neutral-900">{d.no}</td><td className="px-3 py-2">{d.party}</td><td className="whitespace-nowrap px-3 py-2 text-neutral-500">{fmtDate(d.due_date)}</td><td className="whitespace-nowrap px-3 py-2 text-right font-semibold tabular-nums">{rupiah(d.outstanding)}</td><td className="px-3 py-2 text-right tabular-nums">{d.days_overdue}</td><td className="px-3 py-2"><Pil r={tingkatRisiko(d.days_overdue)} /></td></tr>
            ))}</tbody>
          </table></div>
        )}
        <p className="mt-3 text-[11px] text-neutral-500">Risk follows the days late: Critical over 90, High over 60, Medium over 30.</p>
      </section>

      {saran.length > 0 && (
        <section className={kartu}>
          <h3 data-zafeb-type="section-heading" className={judul}>What to do next</h3>
          <ul className="divide-y divide-neutral-200">{saran.map(s => (
            <li key={s.key} className="flex flex-wrap items-center gap-x-4 gap-y-2 py-3 text-xs">
              <Pil r={s.r} /><div className="min-w-0 flex-1 basis-60"><p className="font-semibold text-neutral-900">{s.judul}</p><p className="mt-0.5 text-neutral-600">{s.isi}</p></div>
              <Link href={s.href} className="rounded-lg border border-neutral-300 px-2.5 py-1 font-semibold text-neutral-800 hover:border-neutral-700 hover:bg-neutral-50">{s.aksi}</Link>
            </li>
          ))}</ul>
        </section>
      )}
    </div>
  );
}
