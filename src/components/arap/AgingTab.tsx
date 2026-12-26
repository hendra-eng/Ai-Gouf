'use client';

import React, { useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import InteractiveDonutChart, { type DonutLivePreview } from '@/components/shared/InteractiveDonutChart';
import { ArrowDown, ArrowUp, ChevronDown, ChevronRight, Clock, FileText, Filter, Search, Timer } from 'lucide-react';
import {
  BUCKET_COLOR, BUCKET_LABEL, BUCKETS, fetchArApAging, fmtDate, rupiah, useArApData,
  type AgingBucket, type AgingReport, type ArApOverview, type SideConfig,
} from '@/lib/receivablesPayablesStore';
import { btnPrimary, btnSmall, Card, EmptyRow, Menu } from './arapSalesUi';
import type { TabId } from './ArApWorkspace';

// Tab Aging (dataset/picture/Template UI/Account Receivable/7.jpeg): saldo per
// customer / vendor dipecah per umur (berdasarkan jatuh tempo), baris bisa
// dibuka untuk melihat invoice penyusunnya; di bawahnya distribusi umur,
// ringkasan aging (overdue + rata-rata hari tagih), dan top 5 overdue.

const SEL: Record<AgingBucket, string> = {
  current: 'bg-emerald-50 text-emerald-700',
  '1_30': 'bg-amber-50 text-amber-700',
  '31_60': 'bg-orange-50 text-orange-700',
  '61_90': 'bg-orange-100/70 text-orange-800',
  '91_plus': 'bg-rose-50 text-rose-700',
};

export default function AgingTab({ cfg, clientId, asOf, ov, goTab }: {
  cfg: SideConfig; clientId: string; asOf: string; ov: ArApOverview | null; goTab: (t: TabId, extra?: Record<string, string>) => void;
}) {
  const [nol, setNol] = useState(false);
  const [q, setQ] = useState('');
  const [ember, setEmber] = useState<'all' | 'overdue' | AgingBucket>('all');
  const [buka, setBuka] = useState<Set<string>>(new Set());
  const { data, loading, error } = useArApData<AgingReport | null>(
    `aging:${cfg.side}:${clientId}:${asOf}:${nol}`,
    s => fetchArApAging(cfg.side, clientId, { as_of: asOf, include_zero: nol, include_details: true }, s), null,
  );
  const baris = useMemo(() => {
    const kata = q.trim().toLowerCase();
    return (data?.rows ?? []).filter(r => (!kata || r.party.toLowerCase().includes(kata) || r.invoices.some(d => d.no.toLowerCase().includes(kata)))
      && (ember === 'all' || (ember === 'overdue' ? BUCKETS.some(b => b !== 'current' && r.buckets[b] > 0) : r.buckets[ember] > 0)));
  }, [data, q, ember]);
  const tot = data?.totals;
  const lepas = (data?.rows ?? []).some(r => r.unapplied);       // pembayaran jurnal tanpa tagihan: kolom sendiri, hanya bila ada
  const total = tot?.total ?? 0;
  const telat = tot ? BUCKETS.filter(b => b !== 'current').reduce((n, b) => n + tot.buckets[b], 0) : 0;
  const toggle = (p: string) => setBuka(s => {
    const n = new Set(s);
    if (n.has(p)) n.delete(p); else n.add(p);
    return n;
  });
  const dso = ov?.kpi.avg_days_to_settle ?? null;
  const dsoLalu = ov?.kpi.avg_days_to_settle_prev ?? null;
  const pie = BUCKETS.map(b => ({ bucket: b, name: BUCKET_LABEL[b], value: tot?.buckets[b] ?? 0, color: BUCKET_COLOR[b] })).filter(x => x.value > 0);

  // Interaksi donut sama seperti "Cash Flow Composition": klik segmen / baris legenda -> segmen membesar,
  // segmen lain memudar, dan callout (nama, persen, nilai) tampil di tengah; klik lagi untuk melepas.
  // `live` terisi saat garis pemisah putih ditarik (simulasi what-if).
  const [aktif, setAktif] = useState<number | null>(null);
  const [live, setLive] = useState<DonutLivePreview[] | null>(null);
  useEffect(() => { setAktif(null); }, [pie.length, asOf]);
  const pilihBucket = (b: AgingBucket) => {
    const pi = pie.findIndex(x => x.bucket === b);
    if (pi < 0) return;
    setAktif(prev => (prev === pi ? null : pi));
  };
  const bucketAktif = aktif !== null ? pie[aktif]?.bucket ?? null : null;
  const labelEmber: Record<string, string> = { all: 'All balances', overdue: 'Overdue only', ...BUCKET_LABEL };

  return (
    <div className="space-y-5">
      <Card
        title={`Aging Analysis per ${cfg.party}`}
        subtitle={`Outstanding balance per ${cfg.party.toLowerCase()} as of ${fmtDate(asOf)}, grouped by days past the due date.`}
        action={<>
          <label className="flex w-full items-center gap-2 rounded-lg border border-neutral-300 bg-white px-3 py-2 sm:w-72">
            <Search size={14} className="text-neutral-500" />
            <input value={q} onChange={e => setQ(e.target.value)} placeholder={`Search ${cfg.party.toLowerCase()}, ${cfg.doc.toLowerCase()} number...`}
              className="w-full bg-transparent text-sm placeholder:text-neutral-400 focus:outline-none" />
          </label>
          <Menu width="w-60" button={open => (
            <button type="button" className={`${btnSmall} py-2 ${ember !== 'all' || nol ? 'border-neutral-800 text-neutral-900' : ''}`}>
              <Filter size={13} /> {ember === 'all' ? 'Filter' : labelEmber[ember]} <ChevronDown size={13} className={open ? 'rotate-180 transition' : 'transition'} />
            </button>
          )}>
            {close => (
              <div className="p-1 text-xs">
                <p className="px-2 pb-1 pt-1 font-semibold text-neutral-500">Show {cfg.parties.toLowerCase()} with</p>
                {(['all', 'overdue', ...BUCKETS] as const).map(b => (
                  <button key={b} type="button" onClick={() => { setEmber(b); close(); }}
                    className={`flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left hover:bg-neutral-50 ${ember === b ? 'font-semibold text-neutral-900' : 'text-neutral-900'}`}>
                    {b !== 'all' && b !== 'overdue' && <span className="h-2 w-2 rounded-full" style={{ background: BUCKET_COLOR[b] }} />}
                    {labelEmber[b]}
                  </button>
                ))}
                <label className="mt-1 flex items-center gap-2 border-t border-neutral-300 px-2 pb-1 pt-2 text-neutral-500">
                  <input type="checkbox" checked={nol} onChange={e => setNol(e.target.checked)} className="accent-neutral-800" />
                  Include zero balance
                </label>
              </div>
            )}
          </Menu>
          <Link href={`${cfg.basePath}/export?as_of=${asOf}`} className={`${btnPrimary} px-3 py-2 text-xs`}><FileText size={14} /> View Aging Report</Link>
        </>}
      >
        {error && <p className="mx-5 mb-3 rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-700">{error}</p>}
        <div className="overflow-x-auto px-5 pb-5">
          <table className="w-full min-w-[1080px] text-xs">
            <thead>
              <tr className="bg-neutral-300 text-left text-xs text-black [&>th]:border-y [&>th]:border-neutral-800 [&>th]:py-2 [&>th]:font-bold">
                <th className="w-8 px-2 py-2.5" />
                <th className="px-3 py-2.5 text-left font-medium">{cfg.party}</th>
                <th className="px-3 py-2.5 text-right font-medium">Total {cfg.side === 'ar' ? 'Receivable' : 'Payable'}</th>
                {BUCKETS.map(b => (
                  <th key={b} className="px-2 py-2.5 text-center font-medium">
                    {BUCKET_LABEL[b]}
                  </th>
                ))}
                {lepas && <th className="px-2 py-2.5 text-center font-medium" title={`${cfg.settle}s from journals that have no ${cfg.doc.toLowerCase()} yet`}>{cfg.settle}s not matched</th>}
                <th className="px-3 py-2.5" />
              </tr>
            </thead>
            <tbody>
              {(loading && !data) || baris.length === 0 ? (
                <EmptyRow cols={lepas ? 10 : 9} loading={loading && !data} text={data?.rows.length ? 'No matching items.' : `No outstanding ${cfg.docs.toLowerCase()} as of ${fmtDate(asOf)}.`} />
              ) : baris.map(r => (
                <React.Fragment key={r.party}>
                  <tr className="border-b border-neutral-300 hover:bg-neutral-200">
                    <td className="px-2 py-2">
                      {r.invoices.length > 0 && (
                        <button type="button" onClick={() => toggle(r.party)} className="rounded p-0.5 text-neutral-500 hover:bg-neutral-100" aria-label="Toggle details">
                          {buka.has(r.party) ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                        </button>
                      )}
                    </td>
                    <td className="max-w-[260px] truncate px-3 py-2 font-medium text-neutral-900" title={r.party}>
                      {r.party}
                      <span className="block text-[11px] font-normal text-neutral-500">{r.open_count} open {r.open_count === 1 ? cfg.doc.toLowerCase() : cfg.docs.toLowerCase()}{r.party_tax_id ? ` · ${r.party_tax_id}` : ''}</span>
                    </td>
                    <td className="px-3 py-2 text-right font-semibold text-neutral-900">{rupiah(r.total)}</td>
                    {BUCKETS.map(b => (
                      <td key={b} className="px-1.5 py-1.5">
                        <div className={`rounded-lg px-2 py-1.5 text-center text-xs font-medium ${r.buckets[b] ? SEL[b] : 'text-neutral-300'}`}>
                          {r.buckets[b] ? rupiah(r.buckets[b]) : '—'}
                        </div>
                      </td>
                    ))}
                    {lepas && <td className="whitespace-nowrap px-2 py-2 text-center text-xs font-medium text-amber-700">{r.unapplied ? rupiah(r.unapplied) : <span className="text-neutral-300">—</span>}</td>}
                    <td className="px-3 py-2 text-right">
                      <button type="button" onClick={() => goTab('statements', { party: r.party })} className="text-xs font-medium text-blue-700 hover:underline">Statement</button>
                    </td>
                  </tr>
                  {buka.has(r.party) && r.invoices.map(d => (
                    <tr key={d.id} className="border-b border-neutral-300 bg-neutral-50/50 text-xs text-neutral-500">
                      <td />
                      <td className="px-3 py-1.5 pl-6">{d.no}{d.journal_voucher_no && <span className="ml-1 text-blue-700">· Journal: {d.journal_voucher_no}</span>} <span className="ml-1">{d.status === 'unapplied' ? `${cfg.settle}, ${fmtDate(d.date)}` : d.no_due_date ? `${fmtDate(d.date)}, no due date` : `· due ${fmtDate(d.due_date)}${d.days_overdue ? ` (${d.days_overdue} days)` : ''}`}</span></td>
                      <td className="px-3 py-1.5 text-right">{rupiah(d.outstanding)}</td>
                      {BUCKETS.map(b => <td key={b} className="px-3 py-1.5 text-center">{d.bucket === b ? rupiah(d.outstanding) : ''}</td>)}
                      {lepas && <td className="px-2 py-1.5 text-center">{d.status === 'unapplied' ? rupiah(d.outstanding) : ''}</td>}
                      <td />
                    </tr>
                  ))}
                </React.Fragment>
              ))}
            </tbody>
            {tot && baris.length > 0 && (
              <tfoot>
                <tr className="bg-neutral-100 text-sm font-semibold text-neutral-900">
                  <td />
                  <td className="px-3 py-3">Total{baris.length !== (data?.rows.length ?? 0) ? ` (${baris.length} shown)` : ''}</td>
                  <td className="px-3 py-3 text-right">{rupiah(baris.reduce((n, r) => n + r.total, 0))}</td>
                  {BUCKETS.map(b => <td key={b} className="px-2 py-3 text-center">{rupiah(baris.reduce((n, r) => n + r.buckets[b], 0))}</td>)}
                  {lepas && <td className="px-2 py-3 text-center">{rupiah(baris.reduce((n, r) => n + (r.unapplied ?? 0), 0))}</td>}
                  <td />
                </tr>
              </tfoot>
            )}
          </table>
        </div>
      </Card>

      <div className="grid grid-cols-1 gap-5 xl:grid-cols-[1.35fr_1fr_1.2fr]">
        <Card title={`${cfg.side === 'ar' ? 'Receivable' : 'Payable'} Age Distribution`} subtitle="Share of the total balance by aging bucket.">
          <div className="flex flex-col items-center gap-3 px-5 pb-5 sm:flex-row">
            <div className="relative h-48 w-48 shrink-0">
              {pie.length ? (
                <InteractiveDonutChart
                  data={pie}
                  height={192}
                  activeIndex={aktif}
                  onActiveChange={setAktif}
                  onLiveChange={setLive}
                  rawValue
                  formatValue={v => rupiah(v)}
                />
              ) : <div className="h-full w-full rounded-full border-[18px] border-neutral-100" />}
              {aktif === null && live === null && (
                <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center text-center">
                  <span className="whitespace-nowrap text-[11px] font-semibold text-neutral-900">{rupiah(total)}</span>
                  <span className="whitespace-nowrap text-[9px] text-neutral-500">Total {cfg.side === 'ar' ? 'Receivable' : 'Payable'}</span>
                </div>
              )}
            </div>
            <ul className="w-full min-w-0 space-y-2 text-[11px]">
              {BUCKETS.map(b => {
                const v = tot?.buckets[b] ?? 0;
                return (
                  <li key={b} onClick={() => pilihBucket(b)}
                    className={`-mx-2 grid cursor-pointer grid-cols-[minmax(0,1fr)_auto_30px] items-center gap-2 whitespace-nowrap rounded-md px-2 py-1 transition-colors ${bucketAktif === b ? 'bg-neutral-100' : 'hover:bg-neutral-50'}`}>
                    <span className={`flex items-center gap-1.5 ${bucketAktif === b ? 'font-bold text-neutral-900' : 'text-neutral-500'}`}><span className="h-2 w-2 shrink-0 rounded-full" style={{ background: BUCKET_COLOR[b] }} />{BUCKET_LABEL[b]}</span>
                    <span className="text-right font-semibold text-neutral-900">{rupiah(v)}</span>
                    <span className="text-right text-neutral-500">{total ? Math.round((v / total) * 100) : 0}%</span>
                  </li>
                );
              })}
            </ul>
          </div>
        </Card>

        <Card title="Aging Summary" subtitle={`Total overdue exposure and average days to ${cfg.side === 'ar' ? 'collect' : 'pay'}.`}>
          <div className="space-y-3 px-5 pb-5">
            <div className="flex items-start gap-3 rounded-lg border border-rose-100 bg-rose-50/50 p-4">
              <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-white text-rose-600"><Timer size={18} /></span>
              <div>
                <p className="text-xs text-neutral-500">Total Overdue Exposure</p>
                <p className="text-lg font-semibold text-rose-600">{rupiah(telat)}</p>
                <p className="text-[11px] text-neutral-500">{total ? Math.round((telat / total) * 100) : 0}% of total {cfg.side === 'ar' ? 'receivables' : 'payables'}</p>
              </div>
            </div>
            <div className="flex items-start gap-3 rounded-lg border border-amber-100 bg-amber-50/50 p-4">
              <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-white text-amber-600"><Clock size={18} /></span>
              <div>
                <p className="text-xs text-neutral-500">Average {cfg.side === 'ar' ? 'Collection' : 'Payment'} Days{cfg.side === 'ar' ? ' (DSO)' : ''}</p>
                <p className="text-lg font-semibold text-neutral-900">{dso !== null ? `${Math.round(dso)} days` : '—'}</p>
                {dso !== null && dsoLalu !== null && Math.round(dso - dsoLalu) !== 0 ? (
                  <p className="inline-flex items-center gap-1 text-[11px]">
                    <span className={`inline-flex items-center gap-0.5 font-semibold ${(dso < dsoLalu) === (cfg.side === 'ar') ? 'text-emerald-600' : 'text-rose-600'}`}>
                      {dso < dsoLalu ? <ArrowDown size={11} /> : <ArrowUp size={11} />} {Math.abs(Math.round(dso - dsoLalu))} days
                    </span>
                    <span className="text-neutral-500">vs last month</span>
                  </p>
                ) : <p className="text-[11px] text-neutral-500">{dso === null ? `No ${cfg.settle.toLowerCase()}s this month` : 'No change vs last month'}</p>}
              </div>
            </div>
          </div>
        </Card>

        <Card title={`Top 5 Overdue ${cfg.parties}`} subtitle={`${cfg.parties} with the largest overdue balance.`}>
          <div className="px-5 pb-5">
            {(ov?.top_overdue ?? []).length === 0 ? (
              <p className="rounded-lg border border-dashed border-neutral-300 px-4 py-10 text-center text-xs text-neutral-500">Nothing overdue as of {fmtDate(asOf)}.</p>
            ) : (
              <table className="w-full text-xs">
                <thead>
                  <tr className="bg-neutral-300 text-left text-xs text-black [&>th]:border-y [&>th]:border-neutral-800 [&>th]:py-2 [&>th]:font-bold">
                    <th className="px-2 py-2 text-left font-medium">#</th>
                    <th className="px-2 py-2 text-left font-medium">{cfg.party}</th>
                    <th className="px-2 py-2 text-right font-medium">Total Overdue</th>
                    <th className="px-2 py-2 text-right font-medium">% of Total</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-neutral-300">
                  {ov!.top_overdue.map((t, i) => (
                    <tr key={t.party}>
                      <td className="px-2 py-2"><span className="flex h-5 w-5 items-center justify-center rounded-full bg-neutral-100 text-[10px] font-semibold text-neutral-600">{i + 1}</span></td>
                      <td className="max-w-[160px] truncate px-2 py-2">
                        <button type="button" onClick={() => goTab('statements', { party: t.party })} className="truncate text-left text-neutral-900 hover:underline" title={t.party}>{t.party}</button>
                      </td>
                      <td className="px-2 py-2 text-right font-semibold text-rose-600">{rupiah(t.amount)}</td>
                      <td className="px-2 py-2 text-right text-neutral-500">{total ? Math.round((t.amount / total) * 100) : 0}%</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </Card>
      </div>
    </div>
  );
}