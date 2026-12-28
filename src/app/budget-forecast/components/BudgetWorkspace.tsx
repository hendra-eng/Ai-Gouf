'use client';

// Budget & Forecast. Tiga pertanyaan: berapa rencananya, sudah sampai mana, dan akan berakhir di mana.

import { GREEN } from '@/lib/buttonStyles';
import React, { useEffect, useMemo, useState } from 'react';
import { Banknote, BarChart3, Plus, ReceiptText, Trash2, TrendingUp } from 'lucide-react';
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { toast } from 'sonner';
import ExportMenu from '@/components/shared/ExportMenu';
import PageHeading from '@/components/shared/PageHeading';
import SimpleKpiCard, { KpiDelta } from '@/components/shared/SimpleKpiCard';
import { btnOutline, btnPrimary, btnSmall, Card, inputCls } from '@/components/arap/arapSalesUi';
import { fmtDateTime, LEVEL_INPUT, roleLevel, rupiah as rupiahSen, rupiahShort } from '@/lib/receivablesPayablesStore';
import { useAuth } from '@/lib/auth';
import type { ExportSpec } from '@/lib/tableExport';
import { BULAN, defaultsFrom, isCost, LINE_KEYS, LINE_LABEL, planOf, useBudget, type BudgetAssumption, type LineKey } from '../lib/budgetBridge';

/** Rencana dan perkiraan cukup dalam rupiah bulat. */
const rupiah = (n: number) => rupiahSen(Math.round(n));
const pct = (a: number, b: number) => (b ? (a - b) / Math.abs(b) * 100 : null);
const tulisPct = (v: number | null) => (v === null ? '—' : `${v > 0 ? '+' : ''}${v.toFixed(1)}%`);
const warna = (k: LineKey, selisih: number) => (Math.abs(selisih) < 1 ? 'text-neutral-500' : (isCost(k) ? selisih < 0 : selisih > 0) ? 'text-emerald-700' : 'text-red-700');
const th = 'whitespace-nowrap border-y border-neutral-800 bg-neutral-300 px-3 py-2 text-xs font-bold text-black';

type Isian = { [K in keyof Omit<BudgetAssumption, 'updated_at' | 'updated_by'>]: string };
const KOLOM: { k: keyof Isian; label: string; hint: string; unit: 'Rp' | '%' }[] = [
  { k: 'base_revenue', label: 'Base revenue for a year', hint: 'The starting point before growth.', unit: 'Rp' },
  { k: 'revenue_growth_pct', label: 'Revenue growth', hint: 'Added to the base revenue.', unit: '%' },
  { k: 'cogs_pct', label: 'Cost of sales', hint: 'Share of revenue.', unit: '%' },
  { k: 'base_opex', label: 'Base operating expenses for a year', hint: 'The starting point before growth.', unit: 'Rp' },
  { k: 'opex_growth_pct', label: 'Operating expense growth', hint: 'Added to the base expenses.', unit: '%' },
  { k: 'interest_expense', label: 'Interest expense for a year', hint: 'Taken off before tax.', unit: 'Rp' },
  { k: 'tax_rate_pct', label: 'Income tax rate', hint: 'Applied to profit before tax.', unit: '%' },
  { k: 'collection_rate_pct', label: 'Collection rate', hint: 'Share of revenue you expect to be paid.', unit: '%' },
  { k: 'capex', label: 'Asset purchases (CapEx)', hint: 'Planned for the year.', unit: 'Rp' },
];
const keIsian = (a: BudgetAssumption): Isian => Object.fromEntries(KOLOM.map(c => [c.k, String(a[c.k])])) as Isian;
const keAngka = (i: Isian): BudgetAssumption => Object.fromEntries(KOLOM.map(c => [c.k, Number(i[c.k]) || 0])) as unknown as BudgetAssumption;
const ribuan = (s: string) => (s === '' ? '' : Number(s).toLocaleString('id-ID'));

export default function BudgetWorkspace() {
  const b = useBudget();
  const { user } = useAuth();
  const bolehUbah = roleLevel(user?.role) >= LEVEL_INPUT;
  const [isian, setIsian] = useState<Isian | null>(null);
  const [simpan, setSimpan] = useState(false);
  const [garis, setGaris] = useState<LineKey>('revenue');

  // Ganti perusahaan atau anggaran tersimpan berubah: formulir kembali ke nilai tersimpan.
  const awal = useMemo(() => b.assumption ?? defaultsFrom(b.data), [b.assumption, b.data]);
  useEffect(() => { setIsian(null); }, [b.clientId, b.assumption]);
  const form = isian ?? keIsian(awal);
  const rencanaForm = planOf(keAngka(form));
  const berubah = !b.assumption || KOLOM.some(c => Number(form[c.k]) !== Number(b.assumption![c.k]));

  const { actual, plan, planToDate, forecast, n } = b;
  const grafik = BULAN.map((m, i) => ({ month: m, Actual: b.data?.months[i]?.[garis] ?? null, Budget: plan ? plan[garis] / 12 : null }));

  const kirim = async () => {
    setSimpan(true);
    try { await b.save(keAngka(form)); toast.success('Budget saved'); } catch (e) { toast.error(e instanceof Error ? e.message : 'The budget could not be saved.'); } finally { setSimpan(false); }
  };
  const spec = (): ExportSpec<LineKey> | null => (!actual || !b.data ? null : {
    title: 'Budget and Forecast', subtitle: `${b.data.periodLabel}, rupiah`, clientName: b.companyName, fileName: `Budget-${b.year}`, orientation: 'landscape',
    columns: [
      { header: 'Line', value: k => LINE_LABEL[k], width: 26 },
      { header: 'Actual to date', type: 'money', value: k => actual[k] },
      { header: 'Budget to date', type: 'money', value: k => planToDate?.[k] ?? null },
      { header: 'Difference', type: 'money', value: k => (planToDate ? actual[k] - planToDate[k] : null) },
      { header: 'Full-year forecast', type: 'money', value: k => forecast![k] },
      { header: 'Full-year budget', type: 'money', value: k => plan?.[k] ?? null },
    ],
    rows: LINE_KEYS,
  });

  return (
    <div className="mx-auto max-w-screen-2xl space-y-4 px-6 py-5 pb-24 lg:px-8 xl:px-10">
      <PageHeading title="Budget & Forecast" description={`${b.companyName}${b.data ? `, ${b.data.periodLabel}` : ''}`}
        actions={actual && <ExportMenu spec={spec} />} />

      {b.error && <p role="alert" className="rounded-lg border border-red-300 bg-red-50 px-4 py-3 text-sm text-red-700">{b.error}</p>}
      {b.loading && <div className="h-48 animate-pulse rounded-lg bg-neutral-100" />}

      {!b.loading && !b.error && (
        <>
          {!plan && (
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-900">
              <span>{b.companyName} has no budget for {b.year} yet. {actual ? 'The form below starts from your average month so far.' : 'Fill in the form below to start.'}</span>
              <a href="#budget-form" className="font-semibold underline underline-offset-2">Set the budget</a>
            </div>
          )}
          {!actual && <p className="rounded-lg border border-neutral-300 bg-white px-4 py-6 text-center text-sm text-neutral-600">No journal has been posted in {b.year}, so there is nothing to compare yet.</p>}

          {actual && forecast && (
            <>
              <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2 xl:grid-cols-4">
                {([['revenue', Banknote], ['opex', ReceiptText], ['ebitda', BarChart3], ['netProfit', TrendingUp]] as const).map(([k, Icon]) => (
                  <SimpleKpiCard key={k} label={`${LINE_LABEL[k]} to date`} value={rupiah(actual[k])} icon={Icon}
                    note={planToDate ? <KpiDelta value={pct(actual[k], planToDate[k])} good={isCost(k) ? actual[k] <= planToDate[k] : actual[k] >= planToDate[k]} suffix={`vs budget ${rupiahShort(planToDate[k])}`} /> : 'No budget to compare'} />
                ))}
              </div>

              <Card title="Actual, budget, and forecast" subtitle={`Budget to date is ${n} of 12 months. The forecast repeats the average month so far for the rest of the year.`}>
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[860px] text-sm">
                    <thead><tr>{['', 'Actual to date', 'Budget to date', 'Difference', 'Full-year forecast', 'Full-year budget', 'Forecast vs budget'].map((h, i) => <th key={h || 'baris'} className={`${th} ${i ? 'text-right' : 'text-left'}`}>{h || 'Line'}</th>)}</tr></thead>
                    <tbody>
                      {LINE_KEYS.map(k => {
                        const beda = planToDate ? actual[k] - planToDate[k] : 0;
                        const tebal = k === 'grossProfit' || k === 'ebitda' || k === 'netProfit';
                        return (
                          <tr key={k} className={`border-b border-neutral-300 tabular-nums ${tebal ? 'font-semibold' : ''}`}>
                            <td className="px-3 py-2.5 text-neutral-900">{LINE_LABEL[k]}</td>
                            <td className="whitespace-nowrap px-3 py-2.5 text-right">{rupiah(actual[k])}</td>
                            <td className="whitespace-nowrap px-3 py-2.5 text-right text-neutral-600">{planToDate ? rupiah(planToDate[k]) : '—'}</td>
                            <td className={`whitespace-nowrap px-3 py-2.5 text-right ${planToDate ? warna(k, beda) : 'text-neutral-500'}`}>{planToDate ? <>{rupiah(beda)} <span className="text-xs">({tulisPct(pct(actual[k], planToDate[k]))})</span></> : '—'}</td>
                            <td className="whitespace-nowrap px-3 py-2.5 text-right">{rupiah(forecast[k])}</td>
                            <td className="whitespace-nowrap px-3 py-2.5 text-right text-neutral-600">{plan ? rupiah(plan[k]) : '—'}</td>
                            <td className={`whitespace-nowrap px-3 py-2.5 text-right ${plan ? warna(k, forecast[k] - plan[k]) : 'text-neutral-500'}`}>{plan ? tulisPct(pct(forecast[k], plan[k])) : '—'}</td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
                {b.assumption && plan && (
                  <p className="border-t border-neutral-200 px-5 py-3 text-xs text-neutral-600">
                    Expected to be collected this year: <b className="font-semibold text-neutral-900">{rupiah(plan.revenue * b.assumption.collection_rate_pct / 100)}</b>. Planned asset purchases: <b className="font-semibold text-neutral-900">{rupiah(b.assumption.capex)}</b>.
                  </p>
                )}
              </Card>

              <Card title="Month by month" subtitle={plan ? 'The yearly budget divided over 12 months.' : 'Set a budget to see it next to the actual figures.'}
                action={<select aria-label="Line to show" value={garis} onChange={e => setGaris(e.target.value as LineKey)} className={`${inputCls} w-auto`}>{LINE_KEYS.map(k => <option key={k} value={k}>{LINE_LABEL[k]}</option>)}</select>}>
                <div className="px-3 py-4">
                  <ResponsiveContainer width="100%" height={260}>
                    <BarChart data={grafik} margin={{ left: 12, right: 12 }} barGap={2}>
                      <CartesianGrid vertical={false} stroke="#e5e5e5" />
                      <XAxis dataKey="month" tickLine={false} axisLine={{ stroke: '#a3a3a3' }} tick={{ fontSize: 11, fill: '#525252' }} />
                      <YAxis width={78} tickLine={false} axisLine={false} tick={{ fontSize: 11, fill: '#525252' }} tickFormatter={(v: number) => rupiahShort(v)} />
                      <Tooltip cursor={{ fill: '#f5f5f5' }} formatter={(v: number) => rupiah(v)} contentStyle={{ borderRadius: 8, border: '1px solid #d4d4d4', fontSize: 12 }} />
                      <Legend iconType="square" wrapperStyle={{ fontSize: 12 }} />
                      <Bar dataKey="Actual" fill="#0f7d4e" radius={[4, 4, 0, 0]} maxBarSize={24} isAnimationActive={false} />
                      {plan && <Bar dataKey="Budget" fill="#a3a3a3" radius={[4, 4, 0, 0]} maxBarSize={24} isAnimationActive={false} />}
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </Card>
            </>
          )}

          <div id="budget-form" className="scroll-mt-24">
            <Card title={`Budget for ${b.year}`} subtitle={b.assumption ? `Saved${b.assumption.updated_by ? ` by ${b.assumption.updated_by}` : ''}${b.assumption.updated_at ? ` on ${fmtDateTime(b.assumption.updated_at)}` : ''}.` : 'Not saved yet. The figures come from your average month so far.'}
              action={bolehUbah && <>
                {isian && <button type="button" onClick={() => setIsian(null)} className={btnOutline}>Undo changes</button>}
                <button type="button" onClick={kirim} disabled={simpan || !berubah} className={btnPrimary}>{simpan ? 'Saving…' : 'Save budget'}</button>
              </>}>
              <div className="grid grid-cols-1 gap-x-5 gap-y-4 p-5 sm:grid-cols-2 xl:grid-cols-3">
                {KOLOM.map(c => (
                  <label key={c.k} className="block text-xs font-medium text-neutral-800">{c.label}
                    <span className="relative mt-1 block">
                      {c.unit === 'Rp' && <span className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-xs text-neutral-500">Rp</span>}
                      <input disabled={!bolehUbah} inputMode="decimal" className={`${inputCls} ${c.unit === 'Rp' ? 'pl-9' : 'pr-8'}`}
                        value={c.unit === 'Rp' ? ribuan(form[c.k]) : form[c.k]}
                        onChange={e => {
                          const v = c.unit === 'Rp' ? e.target.value.replace(/\D/g, '') : e.target.value.replace(',', '.').replace(/[^\d.-]/g, '');
                          setIsian({ ...form, [c.k]: v });
                        }} />
                      {c.unit === '%' && <span className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 text-xs text-neutral-500">%</span>}
                    </span>
                    <span className="mt-1 block text-[11px] font-normal text-neutral-500">{c.hint}</span>
                  </label>
                ))}
              </div>
              <p className="border-t border-neutral-200 px-5 py-3 text-xs text-neutral-600">
                This plans revenue of <b className="font-semibold text-neutral-900">{rupiah(rencanaForm.revenue)}</b> and net profit of <b className="font-semibold text-neutral-900">{rupiah(rencanaForm.netProfit)}</b> for the year.
              </p>
            </Card>
          </div>

          <Skenario b={b} dasar={b.assumption ?? awal} bolehUbah={bolehUbah} />
        </>
      )}
    </div>
  );
}

function Skenario({ b, dasar, bolehUbah }: { b: ReturnType<typeof useBudget>; dasar: BudgetAssumption; bolehUbah: boolean }) {
  const [buka, setBuka] = useState(false);
  const [sibuk, setSibuk] = useState(false);
  const kosong = { nama: '', revenue_growth_pct: '', cogs_pct: '', opex_growth_pct: '', tax_rate_pct: '' };
  const [f, setF] = useState(kosong);
  const kolom = [
    { nama: b.assumption ? 'Budget' : 'Average month so far', id: null as string | null, l: planOf(dasar) },
    ...b.scenarios.map(s => ({
      nama: s.nama_skenario, id: s.id,
      l: planOf({ ...dasar, revenue_growth_pct: s.revenue_growth_pct ?? dasar.revenue_growth_pct, cogs_pct: s.cogs_pct ?? dasar.cogs_pct, opex_growth_pct: s.opex_growth_pct ?? dasar.opex_growth_pct, tax_rate_pct: s.tax_rate_pct ?? dasar.tax_rate_pct }),
    })),
  ];
  const jalankan = async (fn: () => Promise<void>, pesan: string) => {
    setSibuk(true);
    try { await fn(); toast.success(pesan); return true; } catch (e) { toast.error(e instanceof Error ? e.message : 'The change could not be saved.'); return false; } finally { setSibuk(false); }
  };
  const tambah = async () => {
    const v = Object.fromEntries((['revenue_growth_pct', 'cogs_pct', 'opex_growth_pct', 'tax_rate_pct'] as const).filter(k => f[k] !== '' && Number.isFinite(Number(f[k]))).map(k => [k, Number(f[k])]));
    if (await jalankan(() => b.addScenario(f.nama.trim(), v), 'Scenario saved')) { setF(kosong); setBuka(false); }
  };
  return (
    <Card title="Scenarios" subtitle="What the year looks like if growth, costs, or tax turn out differently."
      action={bolehUbah && <button type="button" onClick={() => setBuka(v => !v)} className={`${btnSmall} ${GREEN}`}><Plus size={13} /> New scenario</button>}>
      {buka && (
        <form onSubmit={e => { e.preventDefault(); void tambah(); }} className="grid grid-cols-2 items-end gap-3 border-b border-neutral-200 bg-neutral-50 p-4 lg:grid-cols-6">
          <label className="col-span-2 text-xs font-medium text-neutral-800">Name<input required maxLength={120} value={f.nama} onChange={e => setF({ ...f, nama: e.target.value })} className={`${inputCls} mt-1`} placeholder="Slow season" /></label>
          {([['revenue_growth_pct', 'Revenue growth %'], ['cogs_pct', 'Cost of sales %'], ['opex_growth_pct', 'Expense growth %'], ['tax_rate_pct', 'Tax rate %']] as const).map(([k, l]) => (
            <label key={k} className="text-xs font-medium text-neutral-800">{l}<input type="number" step="any" value={f[k]} onChange={e => setF({ ...f, [k]: e.target.value })} placeholder={String(dasar[k])} className={`${inputCls} mt-1`} /></label>
          ))}
          <div className="col-span-2 flex gap-2 lg:col-span-6"><button type="submit" disabled={sibuk || !f.nama.trim()} className={btnPrimary}>Save scenario</button><button type="button" onClick={() => setBuka(false)} className={btnOutline}>Cancel</button></div>
        </form>
      )}
      <div className="overflow-x-auto">
        <table className="w-full min-w-[560px] text-sm">
          <thead><tr><th className={`${th} text-left`}>Full year</th>{kolom.map(k => (
            <th key={k.id ?? 'dasar'} className={`${th} text-right`}><span className="inline-flex items-center gap-1.5">{k.nama}
              {k.id && bolehUbah && <button type="button" disabled={sibuk} aria-label={`Delete ${k.nama}`} onClick={() => { if (window.confirm(`Delete the scenario "${k.nama}"?`)) void jalankan(() => b.removeScenario(k.id!), 'Scenario deleted'); }} className="rounded p-0.5 text-neutral-600 hover:bg-neutral-200 hover:text-red-700"><Trash2 size={12} /></button>}</span></th>
          ))}</tr></thead>
          <tbody>{(['revenue', 'opex', 'ebitda', 'netProfit'] as LineKey[]).map(k => (
            <tr key={k} className="border-b border-neutral-300 tabular-nums"><td className="px-3 py-2.5">{LINE_LABEL[k]}</td>{kolom.map(c => <td key={c.id ?? 'dasar'} className="whitespace-nowrap px-3 py-2.5 text-right">{rupiah(c.l[k])}</td>)}</tr>
          ))}</tbody>
        </table>
      </div>
    </Card>
  );
}
