'use client';

import React from 'react';
import { kodeAkun } from '@/lib/accountCode';
import type { mapJeDraftLineToUi } from '@/lib/journalEntryStore';

const num = (n: number) => (n > 0 ? n.toLocaleString('id-ID') : '');

/** Baris jurnal bergaya buku besar: akun, kolom Debit & Kredit, dan total. Kredit menjorok ke dalam. */
export default function JeLinesTable({ lines }: { lines: ReturnType<typeof mapJeDraftLineToUi>[] }) {
  if (lines.length === 0) return <p className="py-3 text-center text-xs text-neutral-500">No journal lines.</p>;
  const debit = lines.reduce((s, l) => s + l.debit, 0);
  const credit = lines.reduce((s, l) => s + l.credit, 0);
  return (
    <table className="w-full text-[11px]">
      <thead>
        <tr className="border-b border-neutral-800 text-neutral-500">
          <th className="py-1 text-left font-semibold">Account</th>
          <th className="py-1 pl-2 text-right font-semibold">Debit</th>
          <th className="py-1 pl-2 text-right font-semibold">Credit</th>
        </tr>
      </thead>
      <tbody>
        {lines.map(l => (
          <tr key={l.id} className="border-b border-neutral-200 align-top">
            <td className={`py-1.5 ${l.credit > 0 ? 'pl-3' : ''}`}>
              <span className="block font-medium text-neutral-900">{kodeAkun(l.accountCode)} · {l.accountName}</span>
              {l.description && <span className="block text-neutral-500">{l.description}</span>}
            </td>
            <td className="py-1.5 pl-2 text-right tabular-nums whitespace-nowrap">{num(l.debit)}</td>
            <td className="py-1.5 pl-2 text-right tabular-nums whitespace-nowrap">{num(l.credit)}</td>
          </tr>
        ))}
      </tbody>
      <tfoot>
        <tr className="font-semibold text-neutral-900">
          <td className="py-1.5">Total</td>
          <td className="py-1.5 pl-2 text-right tabular-nums whitespace-nowrap">{num(debit)}</td>
          <td className="py-1.5 pl-2 text-right tabular-nums whitespace-nowrap">{num(credit)}</td>
        </tr>
      </tfoot>
    </table>
  );
}
