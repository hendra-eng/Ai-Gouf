'use client';

import React from 'react';
import { Loader2, RotateCcw } from 'lucide-react';
import { BsDropdown } from '../bs/BsMono';
import { PERIODS, type BsPeriodId, type useBsPeriod } from '../bs/BsPeriodFilter';
import { btnIcon, btnPrimary, cardCls, controlCls, fieldLabelCls } from './tokens';

/** Baris filter yang sama di P&L, Balance Sheet, Cash Flow, Changes in Equity & Notes. */
export function PeriodFilter({ p, loading, children }: {
  p: ReturnType<typeof useBsPeriod>;
  loading?: boolean;
  /** Filter tambahan halaman (pembanding, segment, granularity ...), langsung berlaku tanpa Apply. */
  children?: React.ReactNode;
}) {
  return (
    <form onSubmit={e => { e.preventDefault(); p.apply(); }} className={`${cardCls} px-4 py-3 print:hidden`}>
      <div className="flex flex-wrap items-end gap-3">
        <div>
          <span className={fieldLabelCls}>Period</span>
          <BsDropdown className="!w-36" fullWidth value={p.period} onChange={v => p.choosePeriod(v as BsPeriodId)} options={PERIODS.map(x => ({ value: x.id, label: x.label }))} />
        </div>
        <label className="block w-36">
          <span className={fieldLabelCls}>Start date</span>
          <input type="date" value={p.startDate} max={p.endDate || undefined} onChange={e => p.editStart(e.target.value)} className={controlCls} required />
        </label>
        <label className="block w-36">
          <span className={fieldLabelCls}>End date</span>
          <input type="date" value={p.endDate} min={p.startDate || undefined} onChange={e => p.editEnd(e.target.value)} className={controlCls} required />
        </label>
        <div className="flex items-center gap-2">
          <button type="submit" disabled={!!p.validation || loading || !p.dirty} className={btnPrimary}>
            {loading && <Loader2 size={14} className="animate-spin" />} Apply
          </button>
          <button type="button" onClick={p.reset} className={btnIcon} title="Reset to year to date" aria-label="Reset to year to date"><RotateCcw size={14} /></button>
        </div>
        {children && <div className="flex flex-wrap items-end gap-3 xl:ml-auto">{children}</div>}
      </div>
      {p.validation && <p role="alert" className="mt-2 text-xs font-medium text-red-700">{p.validation}</p>}
    </form>
  );
}
