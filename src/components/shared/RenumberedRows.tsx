'use client';

// Baris Sales / Purchase yang isinya sama dengan transaksi lama tetapi nomornya diganti (backend newer_version.CATATAN_NOMOR).
// Ditahan supaya tidak tercatat dua kali; pengguna bisa tetap membuatnya kalau memang transaksi lain.

import React, { useState } from 'react';
import { toast } from 'sonner';

export interface RenumberedRow { id: string; no_invoice: string | null; total: number; nama: string | null; validation_notes: string | null }
export const isRenumbered = (notes: string | null | undefined) => (notes ?? '').startsWith('Same transaction as');

export default function RenumberedRows({ rows, canEdit, onKeep }: { rows: RenumberedRow[]; canEdit: boolean; onKeep: (ids: string[]) => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  if (!rows.length) return null;
  const simpan = async (r: RenumberedRow) => {
    if (!window.confirm(`Create ${r.no_invoice} as well?\n\n${r.validation_notes}\n\nChoose OK only if these are two different transactions.`)) return;
    setBusy(true);
    try { await onKeep([r.id]); toast.success(`${r.no_invoice} will be created`); } catch (e) { toast.error(e instanceof Error ? e.message : 'The change could not be saved'); } finally { setBusy(false); }
  };
  return (
    <div className="mb-3 rounded-xl border border-amber-300 bg-amber-50 p-3 text-xs text-amber-900">
      <p className="font-semibold">{rows.length.toLocaleString('id-ID')} {rows.length === 1 ? 'transaction has' : 'transactions have'} a new number only</p>
      <p className="mt-0.5">The date, name and amount match one already in the app, so they are not created.</p>
      <ul className="mt-2 max-h-60 select-text divide-y divide-amber-200 overflow-y-auto border-t border-amber-200">
        {rows.map(r => (
          <li key={r.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
            <span className="min-w-0 flex-1"><span className="font-semibold">{r.no_invoice}</span>, {r.nama || 'no name'}, <span className="tabular-nums">{(r.total || 0).toLocaleString('id-ID')}</span><span className="block">{r.validation_notes}</span></span>
            {canEdit && <button type="button" disabled={busy} onClick={() => void simpan(r)} className="rounded-md border border-neutral-300 bg-white px-2.5 py-1 text-[11px] font-semibold text-neutral-800 hover:border-neutral-700 disabled:opacity-50">Create it too</button>}
          </li>
        ))}
      </ul>
    </div>
  );
}
