'use client';

// Bagian yang sama untuk upload daftar (aset, stok, invoice / bill saldo awal): pilih file, riwayat upload, dan baris yang ditolak.

import { GREEN } from '@/lib/buttonStyles';
import React, { useRef, useState } from 'react';
import { Download, FileSpreadsheet, Loader2, Trash2 } from 'lucide-react';
import { btnOutline, btnSmall } from '@/components/arap/arapSalesUi';
import { fmtDate } from '@/lib/receivablesPayablesStore';

export const jamak = (n: number, s: string) => `${n.toLocaleString('id-ID')} ${s}${n === 1 ? '' : 's'}`;
export const listThCls = 'border-y border-neutral-800 bg-neutral-300 px-3 py-2 font-bold text-black';
export const peringatanCls = 'rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-amber-900';

/** Input file tersembunyi + pembuka dialog pilih file. */
export function useFilePicker(onFile: (f: File) => void, label: string) {
  const ref = useRef<HTMLInputElement>(null);
  const input = (
    <input ref={ref} type="file" accept=".xlsx,.xlsm" className="hidden" aria-label={label}
      onChange={e => { const f = e.target.files?.[0]; e.target.value = ''; if (f) onFile(f); }} />
  );
  return { input, open: () => ref.current?.click() };
}

export function UploadDrop({ busy, reading, onOpen, onFile, hint, templateUrl }: {
  busy: boolean; /** Nama file yang sedang dibaca. */ reading: string | null; onOpen: () => void; onFile: (f: File) => void; hint: string; templateUrl?: string;
}) {
  return (
    <div className="space-y-3">
      <button type="button" disabled={busy} onClick={onOpen} onDragOver={e => e.preventDefault()}
        onDrop={e => { e.preventDefault(); const f = e.dataTransfer.files?.[0]; if (f && !busy) onFile(f); }}
        className="flex w-full flex-col items-center gap-2 rounded-lg border-2 border-dashed border-neutral-400 px-4 py-9 text-center transition-colors hover:border-neutral-800 hover:bg-neutral-50">
        {reading ? <Loader2 size={24} className="animate-spin text-neutral-700" /> : <FileSpreadsheet size={24} className="text-neutral-700" />}
        <span className="text-sm font-semibold text-neutral-900">{reading ? `Reading ${reading}…` : 'Choose the Excel file, or drop it here'}</span>
        <span className="max-w-[60ch] text-neutral-600">{hint}</span>
      </button>
      {templateUrl && (
        <div className="flex flex-wrap items-center justify-between gap-3">
          <span className="text-neutral-600">No list yet? Send this template to the client.</span>
          <a href={templateUrl} download className={`${btnOutline} ${GREEN}`}><Download size={14} /> Download template</a>
        </div>
      )}
    </div>
  );
}

export function UploadHistory({ items, busyId, disabled, onRemove }: {
  items: { id: string; name: string; detail: string; created_at: string; created_by_name: string | null }[]; busyId: string | null; disabled: boolean; onRemove: (id: string) => void;
}) {
  if (!items.length) return null;
  return (
    <div>
      <h4 className="mb-1 text-xs font-semibold text-neutral-900">Earlier uploads</h4>
      <ul className="divide-y divide-neutral-200 border-y border-neutral-200">
        {items.map(u => (
          <li key={u.id} className="flex flex-wrap items-center justify-between gap-3 py-2">
            <span className="min-w-0"><span className="font-medium text-neutral-900">{u.name}</span>
              <span className="block text-neutral-500">{u.detail}, uploaded {fmtDate(u.created_at.slice(0, 10))}{u.created_by_name ? ` by ${u.created_by_name}` : ''}</span></span>
            <button type="button" disabled={disabled} onClick={() => onRemove(u.id)} className={`${btnSmall} text-rose-700`}>
              {busyId === u.id ? <Loader2 size={13} className="animate-spin" /> : <Trash2 size={13} />} Remove</button>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function UploadProblems({ problems, count, children }: { problems: { row: number; name: string; reason: string }[]; count: number; children: React.ReactNode }) {
  const [buka, setBuka] = useState(false);
  if (!count) return null;
  return (
    <div className="text-rose-800">
      <p><b>{jamak(count, 'row')} will not be saved.</b> {children} <button type="button" aria-expanded={buka} onClick={() => setBuka(x => !x)} className="font-semibold underline">{buka ? 'Hide them' : 'Show them'}</button></p>
      {buka && <ul className="mt-1 max-h-36 space-y-0.5 overflow-y-auto pl-4">{problems.map(p => <li key={p.row}>Row {p.row}, {p.name || 'no name'}: {p.reason}</li>)}</ul>}
    </div>
  );
}

/** Aturan yang sama di semua upload: data kosong diterima, yang lebih lengkap menggantikan. */
export function UploadRule({ children }: { children?: React.ReactNode }) {
  return (
    <p className="max-w-[75ch] text-neutral-600">Empty cells are fine: they are shown as (-) until a later file fills them in. When you upload the same data again, the more complete version is kept. {children}</p>
  );
}

/** Angka besar berjajar: isi file, Trial Balance, selisih. */
export function UploadFigures({ items }: { items: { label: string; value: string; tone?: string }[] }) {
  return (
    <dl className="grid grid-cols-1 gap-x-8 gap-y-3 border-y border-neutral-300 py-3 sm:grid-cols-3">
      {items.map(i => <div key={i.label}><dt className="text-neutral-600">{i.label}</dt><dd className={`text-sm font-semibold tabular-nums ${i.tone ?? 'text-neutral-900'}`}>{i.value}</dd></div>)}
    </dl>
  );
}
export const toneSelisih = (v: number) => (Math.abs(v) >= 1 ? 'text-rose-600' : 'text-emerald-700');
