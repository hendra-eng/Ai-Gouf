'use client';

// Jurnal di file mirip jurnal yang sudah ada tetapi isinya berubah. Keduanya ditampilkan berdampingan sebelum pengguna memilih,
// supaya "buat juga" tidak ditekan karena tidak tahu apa yang berbeda. Backend: journal_versions.py, POST rows/review.

import React, { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { Loader2, X } from 'lucide-react';
import { getJeSourceRowDetail, type BackendJeSourceRow, type JeSourceRowDetail, type JeVersionOf } from '@/lib/journalEntryStore';
import { formatTanggalSingkat } from '@/lib/salesStore';

const angka = (n?: number) => (n ? n.toLocaleString('id-ID', { minimumFractionDigits: Number.isInteger(n) ? 0 : 2, maximumFractionDigits: 2 }) : '');
type Baris = JeSourceRowDetail['lines'];
const tanda = (l: Baris[number]) => [l.account_code, Number(l.debit) || 0, Number(l.credit) || 0, (l.description ?? '').trim().toLowerCase()].join('|');

function Sisi({ judul, sub, tanggal, uraian, lines, lain, tanggalLain }: { judul: string; sub: string; tanggal: string | null; uraian: string | null; lines: Baris; lain: Baris; tanggalLain: string | null }) {
  const ada = new Set(lain.map(tanda));
  const beda = tanggal?.slice(0, 10) !== tanggalLain?.slice(0, 10);
  return (
    <section className="min-w-0 rounded-lg border border-neutral-300">
      <div className="border-b border-neutral-300 bg-neutral-50 px-3 py-2">
        <p className="text-sm font-semibold text-neutral-900">{judul}</p><p className="text-xs text-neutral-600">{sub}</p>
      </div>
      <div className="p-3 text-xs">
        <p className="text-neutral-900"><span className={beda ? 'rounded bg-amber-100 px-1 font-semibold' : ''}>{tanggal ? formatTanggalSingkat(tanggal) : 'No date'}</span></p>
        <p className="mt-1 break-words text-neutral-700">{uraian || '-'}</p>
        <div className="mt-2 overflow-x-auto"><table className="w-full"><thead><tr className="border-b border-neutral-300 text-left text-neutral-500"><th className="py-1 font-medium">Account</th><th className="py-1 text-right font-medium">Debit</th><th className="py-1 pl-3 text-right font-medium">Credit</th></tr></thead>
          <tbody>{lines.map((l, i) => (
            <tr key={i} className={`border-b border-neutral-200 align-top ${ada.has(tanda(l)) ? '' : 'bg-amber-50'}`}>
              <td className="py-1.5 pr-2"><span className="font-medium text-neutral-900">{l.account_code || 'No account'}</span> {l.account_name}<span className="block break-words text-neutral-500">{l.description}</span></td>
              <td className="whitespace-nowrap py-1.5 text-right tabular-nums">{angka(Number(l.debit))}</td><td className="whitespace-nowrap py-1.5 pl-3 text-right tabular-nums">{angka(Number(l.credit))}</td>
            </tr>))}</tbody></table></div>
      </div>
    </section>
  );
}

export default function VersionDecisionModal({ fileId, row, busy, onClose, onDecide }: {
  fileId: string; row: BackendJeSourceRow; busy: boolean; onClose: () => void; onDecide: (action: 'include' | 'leave_out' | 'replace') => void;
}) {
  const [d, setD] = useState<JeSourceRowDetail | null>(null);
  const [error, setError] = useState('');
  const [yakin, setYakin] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    let batal = false;
    getJeSourceRowDetail(fileId, row.id).then(x => { if (!batal) setD(x); }).catch(e => { if (!batal) setError(e instanceof Error ? e.message : 'The journal could not be opened'); });
    return () => { batal = true; };
  }, [fileId, row.id]);
  useEffect(() => {
    ref.current?.focus();
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape' && !busy) onClose(); };
    document.addEventListener('keydown', esc);
    return () => document.removeEventListener('keydown', esc);
  }, [busy, onClose]);
  const v: JeVersionOf | null = d?.version_of ?? null;
  const status = (v?.status ?? '').toLowerCase();
  const bisaGanti = ['draft', 'pending', 'exception', 'rejected', 'not created', 'left out', ''].includes(status);
  const btn = 'rounded-lg border px-3 py-2 text-xs font-semibold disabled:cursor-not-allowed disabled:opacity-50';
  return createPortal(
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4" onMouseDown={e => { if (e.target === e.currentTarget && !busy) onClose(); }}>
      <div ref={ref} tabIndex={-1} role="dialog" aria-modal="true" aria-label="Compare the two versions" className="flex max-h-[90vh] w-full max-w-4xl flex-col overflow-hidden rounded-xl border border-neutral-300 bg-white shadow-xl outline-none">
        <div className="flex items-center justify-between gap-3 border-b border-neutral-300 bg-neutral-50 px-5 py-3">
          <h3 className="text-base font-semibold text-neutral-900">Compare the two versions</h3>
          <button type="button" aria-label="Close" disabled={busy} onClick={onClose} className="rounded p-1 text-neutral-500 hover:bg-neutral-200"><X size={16} /></button>
        </div>
        <div className="space-y-4 overflow-y-auto p-5">
          {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
          {!d && !error && <div className="h-40 animate-pulse rounded-lg bg-neutral-100" />}
          {d && v && <>
            <p className="text-sm text-neutral-700">What changed: <span className="font-semibold text-neutral-900">{v.changes || 'not recorded'}</span></p>
            <div className="grid gap-4 md:grid-cols-2">
              <Sisi judul={v.number || 'In the app'} sub={`In the app, ${status || 'not created'}`} tanggal={v.date} uraian={v.description} lines={v.lines} lain={d.lines} tanggalLain={d.tanggal} />
              <Sisi judul="In this file" sub="Not created yet" tanggal={d.tanggal} uraian={d.description} lines={d.lines} lain={v.lines} tanggalLain={v.date} />
            </div>
            {!bisaGanti && <p className="text-xs text-neutral-600">{v.number} is already {status}, so an upload never changes it. If the file is right, leave this one out and correct {v.number} in the app.</p>}
            <label className="flex items-start gap-2 border-t border-neutral-200 pt-3 text-xs text-neutral-700">
              <input type="checkbox" className="mt-0.5" checked={yakin} disabled={busy} onChange={e => setYakin(e.target.checked)} />
              <span>These are two different transactions. Both must be recorded.</span>
            </label>
          </>}
        </div>
        <div className="flex flex-wrap justify-end gap-2 border-t border-neutral-300 bg-neutral-50 px-5 py-3">
          {busy && <Loader2 size={16} className="mr-auto animate-spin self-center text-neutral-500" />}
          <button type="button" className={`${btn} border-neutral-300 bg-white text-neutral-800 hover:border-neutral-700`} disabled={busy || !d || !yakin} onClick={() => onDecide('include')}>Record both</button>
          {bisaGanti && <button type="button" className={`${btn} border-neutral-300 bg-white text-neutral-800 hover:border-neutral-700`} disabled={busy || !d || yakin} onClick={() => onDecide('replace')}>Use the version in this file</button>}
          <button type="button" className={`${btn} border-blue-600 bg-blue-600 text-white hover:bg-blue-700`} disabled={busy || !d || yakin} onClick={() => onDecide('leave_out')}>Keep {v?.number || 'the one in the app'}</button>
        </div>
      </div>
    </div>, document.body);
}
