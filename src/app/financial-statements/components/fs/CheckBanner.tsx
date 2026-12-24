'use client';

import React, { useState } from 'react';
import { AlertTriangle, ChevronDown, ChevronRight } from 'lucide-react';
import Link from 'next/link';
import type { FsWarning, UnbalancedJournal } from '@/lib/fsStore';
import { fmtAmount, fmtDate } from './fsFormat';
import { kodeAkun, useKodeAkun } from '@/lib/accountCode';

// Status pengecekan laporan (seimbang / terekonsiliasi) + daftar jurnal
// tidak seimbang & peringatan mapping akun.

/** Hanya tampil kalau ADA masalah; status "seimbang" sudah ada di StatementSummary. */
export function CheckBanner({ ok, failText, journals }: {
  ok: boolean;
  failText: string;
  journals?: UnbalancedJournal[];
}) {
  const [open, setOpen] = useState(false);
  if (ok) return null;
  return (
    <div role="alert" className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-800">
      <div className="flex items-center gap-2">
        <AlertTriangle size={16} /> <span className="font-medium">{failText}</span>
        {journals && journals.length > 0 && (
          <button type="button" onClick={() => setOpen(o => !o)} className="ml-auto inline-flex items-center gap-1 text-xs font-semibold hover:underline">
            {open ? <ChevronDown size={14} /> : <ChevronRight size={14} />} {journals.length} unbalanced journal{journals.length > 1 ? 's' : ''}
          </button>
        )}
      </div>
      {open && journals && (
        <table className="w-full mt-2 text-xs">
          <thead>
            <tr className="text-left text-rose-700">
              <th className="py-1 font-semibold">Date</th><th className="font-semibold">Source</th><th className="font-semibold">Number</th>
              <th className="text-right font-semibold">Debit</th><th className="text-right font-semibold">Credit</th><th className="text-right font-semibold">Difference</th>
            </tr>
          </thead>
          <tbody>
            {journals.map(j => (
              <tr key={`${j.number}-${j.date}`} className="border-t border-rose-200">
                <td className="py-1">{fmtDate(j.date)}</td><td>{j.source}</td><td className="font-mono">{j.number}</td>
                <td className="text-right tabular-nums">{fmtAmount(j.debit)}</td><td className="text-right tabular-nums">{fmtAmount(j.credit)}</td>
                <td className="text-right tabular-nums font-semibold">{fmtAmount(j.difference)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

export function WarningsPanel({ warnings }: { warnings: FsWarning[] }) {
  useKodeAkun(); // re-render saat peta kode akun (Source Account Code) dimuat
  const [open, setOpen] = useState(false);
  if (!warnings.length) return null;
  return (
    <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-2.5 text-xs text-amber-900">
      <button type="button" aria-expanded={open} onClick={() => setOpen(o => !o)} className="flex w-full items-center gap-2 text-left">
        <AlertTriangle size={15} className="text-amber-600" />
        <span className="font-medium">{warnings.length} account mapping warning{warnings.length > 1 ? 's' : ''}</span>
        <span className="hidden text-amber-700 sm:inline">Some figures may sit on the wrong line until this is fixed.</span>
        <span className="ml-auto">{open ? <ChevronDown size={14} /> : <ChevronRight size={14} />}</span>
      </button>
      {open && (
        <ul className="mt-2 space-y-1 text-xs">
          {warnings.map((w, i) => (
            <li key={`${w.account_code}-${w.code}-${i}`}><span className="font-mono">{kodeAkun(w.account_code)}</span> {w.account_name} — {w.message}</li>
          ))}
          <li className="pt-1"><Link href="/financial-statements/mapping" className="font-semibold underline">Open Mapping</Link></li>
        </ul>
      )}
    </div>
  );
}