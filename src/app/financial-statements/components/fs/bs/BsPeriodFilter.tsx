'use client';

import { useEffect, useState } from 'react';
import { iso, monthEnd } from './bsData';
import { useActivePeriod } from '@/lib/activePeriod';

// State filter periode bersama (Period + Start Date + End Date), tersambung ke periode
// aktif di Topbar. Tampilannya ada di ../ui/PeriodFilter.tsx.

export type BsPeriodId = 'ytd' | 'this_month' | 'last_month' | 'this_quarter' | 'last_quarter' | 'this_year' | 'last_year' | 'custom';

export const PERIODS: { id: BsPeriodId; label: string }[] = [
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
    /** Pilihan di form belum sama dengan yang sedang ditampilkan. */
    dirty: startDate !== applied.start || endDate !== applied.end,
    choosePeriod, apply, reset,
    editStart: (v: string) => { setStartDate(v); setPeriod('custom'); },
    editEnd: (v: string) => { setEndDate(v); setPeriod('custom'); },
  };
}
