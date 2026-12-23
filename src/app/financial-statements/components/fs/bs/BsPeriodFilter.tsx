'use client';

import React, { useEffect, useRef, useState } from 'react';
import { Check, ChevronDown, Filter, Loader2, RotateCcw } from 'lucide-react';
import { KpiSectionLabel } from '@/app/transactions/purchase/components/PurchaseKpiTile';
import { iso, monthEnd } from './bsData';
import { useActivePeriod } from '@/lib/activePeriod';

// Filter Balance Sheet dengan desain yang sama seperti General Ledger / Trial Balance:
// Period (dropdown) + Start Date + End Date (kalender) + tombol Reset / Apply Filter.
// Neraca = posisi per tanggal: Start Date -> saldo awal (sehari sebelum Start Date),
// End Date -> posisi akhir.

export type BsPeriodId = 'ytd' | 'this_month' | 'last_month' | 'this_quarter' | 'last_quarter' | 'this_year' | 'last_year' | 'custom';

const PERIODS: { id: BsPeriodId; label: string }[] = [
  { id: 'ytd', label: 'Year to Date' },
  { id: 'this_month', label: 'This Month' },
  { id: 'last_month', label: 'Last Month' },
  { id: 'this_quarter', label: 'This Quarter' },
  { id: 'last_quarter', label: 'Last Quarter' },
  { id: 'this_year', label: 'This Year' },
  { id: 'last_year', label: 'Last Year' },
  { id: 'custom', label: 'Custom' },
];

function presetRange(p: BsPeriodId, today: string): { start: string; end: string } | null {
  const [y, m] = today.split('-').map(Number);
  const q = Math.floor((m - 1) / 3);
  const span = (yy: number, from: number, to: number) => ({ start: iso(yy, from, 1), end: monthEnd(yy, to) });
  switch (p) {
    case 'ytd': return { start: iso(y, 1, 1), end: today };
    case 'this_month': return span(y, m, m);
    case 'last_month': return m === 1 ? span(y - 1, 12, 12) : span(y, m - 1, m - 1);
    case 'this_quarter': return span(y, q * 3 + 1, q * 3 + 3);
    case 'last_quarter': return q === 0 ? span(y - 1, 10, 12) : span(y, (q - 1) * 3 + 1, q * 3);
    case 'this_year': return span(y, 1, 12);
    case 'last_year': return span(y - 1, 1, 12);
    default: return null;
  }
}

export function useBsPeriod(today: string) {
  const { period: globalPeriod, setPreset, setCustom } = useActivePeriod();
  const init = { start: globalPeriod.start, end: globalPeriod.end };
  const globalPreset = (PERIODS.some(p => p.id === globalPeriod.preset) ? globalPeriod.preset : 'custom') as BsPeriodId;
  const [period, setPeriod] = useState<BsPeriodId>(globalPreset);
  const [startDate, setStartDate] = useState(init.start);
  const [endDate, setEndDate] = useState(init.end);
  const applied = init;
  useEffect(() => { setPeriod(globalPreset); setStartDate(globalPeriod.start); setEndDate(globalPeriod.end); }, [globalPreset, globalPeriod.start, globalPeriod.end]);

  const validation = !startDate || !endDate
    ? 'Start date and end date are required.'
    : startDate > endDate ? 'Start date must be on or before end date.' : null;

  const choosePeriod = (p: BsPeriodId) => {
    setPeriod(p);
    const r = presetRange(p, today);
    if (r) { setStartDate(r.start); setEndDate(r.end); }
  };
  const apply = () => { if (!validation) { if (period === "custom") setCustom(startDate, endDate); else setPreset(period); } };
  const reset = () => {
    const r = presetRange('ytd', today)!;
    setPeriod('ytd'); setStartDate(r.start); setEndDate(r.end); setPreset("ytd");
  };

  return {
    period, startDate, endDate, validation,
    from: applied.start, to: applied.end, valid: applied.start <= applied.end,
    choosePeriod, apply, reset,
    editStart: (v: string) => { setStartDate(v); setPeriod('custom'); },
    editEnd: (v: string) => { setEndDate(v); setPeriod('custom'); },
  };
}

export const inputClass = 'w-full rounded-lg border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 shadow-sm transition-colors focus:outline-none focus:border-neutral-700 focus:ring-2 focus:ring-neutral-300';
export const labelCls = 'block text-xs font-semibold text-neutral-500 uppercase tracking-wide mb-1.5';

export function NeutralSelect<T extends string>({ value, onChange, options }: { value: T; onChange: (v: T) => void; options: { id: T; label: string }[] }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false); };
    document.addEventListener('mousedown', close);
    document.addEventListener('keydown', esc);
    return () => { document.removeEventListener('mousedown', close); document.removeEventListener('keydown', esc); };
  }, [open]);
  const current = options.find(o => o.id === value);
  return (
    <div className="relative" ref={ref}>
      <button type="button" aria-haspopup="listbox" aria-expanded={open} onClick={() => setOpen(o => !o)}
        className={`${inputClass} flex items-center justify-between gap-2 text-left hover:border-neutral-700`}>
        <span className="truncate">{current?.label ?? ''}</span>
        <ChevronDown size={16} className={`shrink-0 text-neutral-500 transition-transform ${open ? 'rotate-180' : ''}`} />
      </button>
      {open && (
        <div role="listbox" className="absolute left-0 z-30 mt-1 w-full min-w-max overflow-hidden rounded-lg border border-neutral-300 bg-white py-1 shadow-lg">
          {options.map(o => {
            const active = o.id === value;
            return (
              <button key={o.id} type="button" role="option" aria-selected={active} onClick={() => { onChange(o.id); setOpen(false); }}
                className={`flex w-full items-center justify-between gap-3 px-3 py-2 text-left text-sm transition-colors hover:bg-neutral-200 hover:text-neutral-900 ${active ? 'bg-neutral-100 font-semibold text-neutral-900' : 'font-medium text-neutral-700'}`}>
                {o.label}
                {active && <Check size={14} className="shrink-0 text-neutral-800" />}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}

export function BsFilterCard({ p, loading, extra, hint }: {
  p: ReturnType<typeof useBsPeriod>;
  loading?: boolean;
  /** Kolom filter tambahan di kanan End Date (mis. Segment di Profit & Loss). */
  extra?: React.ReactNode;
  /** Mengganti teks keterangan di bawah filter. */
  hint?: string;
}) {
  return (
    <form onSubmit={e => { e.preventDefault(); p.apply(); }}
      className="relative space-y-4 rounded-[10px] border border-neutral-300 bg-white p-5 pt-6 shadow-sm print:hidden">
      <span className="absolute inset-x-0 top-0 h-0.5 rounded-t-[10px] bg-neutral-800" />
      <KpiSectionLabel><Filter size={14} className="text-neutral-700" /> Filters</KpiSectionLabel>
      <div className={`grid grid-cols-1 sm:grid-cols-2 gap-4 ${extra ? 'xl:grid-cols-[12rem_11rem_11rem_auto]' : 'xl:grid-cols-[12rem_11rem_11rem]'}`}>
        <label className="block">
          <span className={labelCls}>Period</span>
          <NeutralSelect value={p.period} onChange={p.choosePeriod} options={PERIODS} />
        </label>
        <label className="block">
          <span className={labelCls}>Start Date</span>
          <input type="date" value={p.startDate} max={p.endDate || undefined} onChange={e => p.editStart(e.target.value)} className={inputClass} required />
        </label>
        <label className="block">
          <span className={labelCls}>End Date</span>
          <input type="date" value={p.endDate} min={p.startDate || undefined} onChange={e => p.editEnd(e.target.value)} className={inputClass} required />
        </label>
        {extra}
      </div>
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-1">
        <p className={`text-xs font-medium ${p.validation ? 'text-amber-700' : 'text-neutral-500'}`}>
          {p.validation ?? hint ?? 'The balance sheet is a position at a date: Start Date gives the opening balance (the day before), End Date gives the closing position. Actual: finalized postings only.'}
        </p>
        <div className="flex items-center gap-2">
          <button type="button" onClick={p.reset} className="inline-flex items-center gap-2 rounded-lg border border-neutral-300 bg-white px-4 py-2 text-sm font-medium text-neutral-900 shadow-sm transition-colors hover:border-neutral-700 hover:bg-neutral-50">
            <RotateCcw size={15} /> Reset
          </button>
          <button type="submit" disabled={!!p.validation || loading}
            className="inline-flex items-center gap-2 rounded-lg border border-neutral-800 bg-neutral-800 px-5 py-2 text-sm font-semibold text-white shadow-sm transition-colors hover:bg-neutral-700 disabled:cursor-not-allowed disabled:opacity-50">
            {loading ? <Loader2 size={15} className="animate-spin" /> : <Filter size={15} />} Apply Filter
          </button>
        </div>
      </div>
    </form>
  );
}
