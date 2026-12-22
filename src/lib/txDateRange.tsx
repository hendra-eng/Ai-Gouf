'use client';

// Filter tanggal header untuk halaman transaksi. Satu rentang per modul, bertahan saat pindah tab.
// Default "All time" supaya tidak ada data yang tersembunyi tanpa disadari.
import React, { createContext, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { CalendarDays, ChevronDown } from 'lucide-react';

export type TxModule = 'journal' | 'sales' | 'purchase' | 'cashbank' | 'other';
export interface TxDateRange { from: string; to: string } // YYYY-MM-DD, '' = tanpa batas

const EVENT = 'gouf-tx-date-range-changed';
const ALL: TxDateRange = { from: '', to: '' };
const store: Partial<Record<TxModule, TxDateRange>> = {};

export function setTxDateRange(mod: TxModule, r: TxDateRange) {
  store[mod] = r;
  if (typeof window !== 'undefined') window.dispatchEvent(new Event(EVENT));
}

export function useTxDateRange(mod: TxModule | null): TxDateRange {
  const [, bump] = useState(0);
  useEffect(() => {
    const sync = () => bump(n => n + 1);
    sync();
    window.addEventListener(EVENT, sync);
    return () => window.removeEventListener(EVENT, sync);
  }, []);
  return (mod && store[mod]) || ALL;
}

export function inTxDateRange(date: string | null | undefined, r: TxDateRange): boolean {
  const d = (date || '').slice(0, 10);
  if (!d) return true; // tanpa tanggal: jangan disembunyikan
  return (!r.from || d >= r.from) && (!r.to || d <= r.to);
}

const Scope = createContext<TxModule | null>(null);

export function DateScope({ module, children }: { module: TxModule; children: React.ReactNode }) {
  return <Scope.Provider value={module}>{children}</Scope.Provider>;
}

/** Saring daftar sesuai rentang modul tempat komponen berada. Di luar DateScope: tidak disaring. */
export function useInDateScope<T>(rows: T[], getDate: (row: T) => string | null | undefined): T[] {
  const range = useTxDateRange(useContext(Scope));
  return useMemo(
    () => (range.from || range.to ? rows.filter(r => inTxDateRange(getDate(r), range)) : rows),
    // getDate sengaja tidak masuk dependency (fungsi inline)
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [rows, range],
  );
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const label = (s: string) => {
  const [y, m, d] = s.split('-').map(Number);
  return `${String(d).padStart(2, '0')} ${MONTHS[m - 1]} ${y}`;
};

export function DateRangeButton({ module, disabled = false }: { module: TxModule; disabled?: boolean }) {
  const range = useTxDateRange(module);
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener('mousedown', onDown);
    return () => document.removeEventListener('mousedown', onDown);
  }, [open]);

  const now = new Date();
  const y = now.getFullYear();
  const mm = String(now.getMonth() + 1).padStart(2, '0');
  const last = new Date(y, now.getMonth() + 1, 0).getDate();
  const presets: [string, TxDateRange][] = [
    ['This month', { from: `${y}-${mm}-01`, to: `${y}-${mm}-${last}` }],
    ['This year', { from: `${y}-01-01`, to: `${y}-12-31` }],
    ['Last year', { from: `${y - 1}-01-01`, to: `${y - 1}-12-31` }],
    ['All time', ALL],
  ];
  const active = !disabled && !!(range.from || range.to);
  const text = !active ? 'All time'
    : `${range.from ? label(range.from) : 'Start'} – ${range.to ? label(range.to) : 'Now'}`;
  const input = 'mt-1 w-full rounded-md border border-neutral-300 px-2 py-1.5 text-xs text-neutral-900';
  const chip = 'rounded-md border border-neutral-300 px-2 py-1 text-xs text-neutral-800 hover:bg-neutral-100';

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        disabled={disabled}
        title={disabled ? 'The date filter does not apply to this tab' : 'Filter by transaction date'}
        onClick={() => setOpen(o => !o)}
        className={`flex items-center gap-2 whitespace-nowrap rounded-lg border px-3 py-2 text-sm shadow-sm transition-colors disabled:cursor-default disabled:opacity-50 ${active ? 'border-blue-600 bg-blue-50' : 'border-neutral-300 bg-white'}`}
      >
        <CalendarDays size={14} className="text-neutral-500" />
        <span className="font-medium text-neutral-900">{text}</span>
        <ChevronDown size={14} className="text-neutral-500" />
      </button>
      {open && !disabled && (
        <div className="absolute right-0 top-full z-30 mt-2 w-72 space-y-3 rounded-lg border border-neutral-300 bg-white p-3 shadow-lg">
          <div className="grid grid-cols-2 gap-2">
            <label className="text-xs text-neutral-500">From
              <input type="date" className={input} value={range.from} max={range.to || undefined} onChange={e => setTxDateRange(module, { ...range, from: e.target.value })} />
            </label>
            <label className="text-xs text-neutral-500">To
              <input type="date" className={input} value={range.to} min={range.from || undefined} onChange={e => setTxDateRange(module, { ...range, to: e.target.value })} />
            </label>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {presets.map(([name, r]) => (
              <button key={name} type="button" className={chip} onClick={() => { setTxDateRange(module, r); setOpen(false); }}>{name}</button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
