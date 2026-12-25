'use client';

// Bagian tampilan Import Center. Ukuran, warna, dan tombol disamakan dengan Sales Transaction / Source Data (tema elegant).

import React from 'react';
import { Check, Search } from 'lucide-react';
import type { DocState, ImportHead, ImportStatus } from '@/lib/importPackages';

const BTN = 'inline-flex items-center justify-center gap-1.5 whitespace-nowrap rounded-lg border font-semibold shadow-sm transition-colors disabled:cursor-not-allowed disabled:opacity-50';
const PUTIH = 'border-neutral-300 bg-white text-neutral-800 hover:border-neutral-700 hover:bg-neutral-50';
const UTAMA = 'border-blue-600 bg-blue-600 text-white hover:bg-blue-700'; // hijau brand (blue-600 dipetakan ke hijau di tema)
export const headerBtn = `${BTN} ${PUTIH} px-3 py-2 text-sm`;
export const headerBtnPrimary = `${BTN} ${UTAMA} px-3 py-2 text-sm`;
export const btn = `${BTN} ${PUTIH} px-3 py-1.5 text-xs`;
export const btnMain = `${BTN} ${UTAMA} px-3 py-1.5 text-xs`;
export const textBtn = 'text-xs font-semibold text-neutral-700 hover:text-neutral-900 hover:underline disabled:cursor-not-allowed disabled:opacity-50';
export const inputCls = 'w-full rounded-lg border border-neutral-300 bg-card px-3 py-1.5 text-xs text-neutral-900 placeholder:text-neutral-400 focus:border-neutral-700 focus:outline-none focus:ring-2 focus:ring-neutral-300';
export const selectCls = 'w-full rounded-[6px] border border-neutral-300 bg-white px-3 py-1.5 text-xs text-neutral-900 focus:border-neutral-700 focus:outline-none focus:ring-2 focus:ring-neutral-300';
export const table = 'w-full text-xs';
export const docNo = 'font-medium text-blue-700';

export const n = (v: number) => v.toLocaleString('id-ID');
export const plural = (v: number, s: string, p = `${s}s`) => `${n(v)} ${v === 1 ? s : p}`;
export const errorText = (e: unknown) => (e instanceof Error ? e.message : 'The request failed. Try again.');
export const total = (p: ImportHead, k: 'documents' | 'ready' | 'warning' | 'blocked' | 'existing' | 'created') => p.modules.reduce((t, m) => t + m[k], 0);

const HIJAU = { pill: 'bg-emerald-100 text-emerald-800 border-emerald-300', dot: 'bg-emerald-600' };
const KUNING = { pill: 'bg-amber-100 text-amber-900 border-amber-300', dot: 'bg-amber-600' };
const MERAH = { pill: 'bg-red-100 text-red-800 border-red-300', dot: 'bg-red-600' };
const ABU = { pill: 'bg-neutral-100 text-neutral-600 border-neutral-300', dot: 'bg-neutral-400' };
const SLATE = { pill: 'bg-slate-200 text-slate-800 border-slate-400', dot: 'bg-slate-500' };
type Pill = { label: string; pill: string; dot: string };
export const DOC_STATUS: Record<DocState, Pill> = {
  ready: { label: 'Ready', ...HIJAU }, warning: { label: 'Check', ...KUNING }, blocked: { label: 'Problem', ...MERAH },
  existing: { label: 'Already in app', ...ABU }, created: { label: 'Draft', ...SLATE }, left_out: { label: 'Left out', ...ABU },
};
export const FILE_STATUS: Record<ImportStatus, Pill> = { staged: { label: 'Not finished', ...KUNING }, committed: { label: 'Drafts created', ...HIJAU }, cancelled: { label: 'Cancelled', ...ABU } };

export function StatusPill({ s }: { s: Pill }) {
  return <span className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border px-2 py-0.5 text-[11px] font-medium ${s.pill}`}><span className={`h-1.5 w-1.5 rounded-full ${s.dot}`} />{s.label}</span>;
}

/** Judul daftar seperti "Sales Transaction List": tanpa kotak, tombol di kanan. */
export function ListHead({ title, note, children }: { title: string; note?: React.ReactNode; children?: React.ReactNode }) {
  return (
    <div className="mb-3 flex flex-wrap items-end justify-between gap-3">
      <div className="min-w-0 flex-1 basis-80"><h2 data-zafeb-type="section-heading" className="text-lg font-semibold tracking-tight text-neutral-900">{title}</h2>{note && <p className="mt-0.5 text-xs text-neutral-500">{note}</p>}</div>
      {children && <div className="flex flex-wrap items-center gap-2">{children}</div>}
    </div>
  );
}

export function SearchBox({ value, onChange, placeholder }: { value: string; onChange: (v: string) => void; placeholder: string }) {
  return (
    <div className="relative ml-auto w-full sm:w-[320px]"><Search size={14} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-neutral-500" />
      <input type="text" className={`${inputCls} pl-9`} value={value} onChange={e => onChange(e.target.value)} placeholder={placeholder} aria-label={placeholder} /></div>
  );
}

const STEPS = [['Upload', 'Choose the file'], ['Check', 'Fix and confirm'], ['Drafts', 'Open each page']];
export function Steps({ now }: { now: number }) {
  return (
    <ol className="flex items-center gap-3" aria-label="Import progress">
      {STEPS.map(([judul, ket], i) => (
        <React.Fragment key={judul}>
          {i > 0 && <li aria-hidden className={`h-px max-w-24 flex-1 ${i <= now ? 'bg-neutral-800' : 'bg-neutral-300'}`} />}
          <li aria-current={i === now ? 'step' : undefined} className="flex items-center gap-2.5">
            <span className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full border text-xs font-semibold ${i < now ? 'border-neutral-800 bg-white text-neutral-900' : i === now ? 'border-neutral-800 bg-neutral-800 text-white' : 'border-neutral-300 bg-white text-neutral-400'}`}>{i < now ? <Check size={14} /> : i + 1}</span>
            <span className={i === now ? '' : 'hidden sm:block'}><span className={`block text-sm leading-tight ${i === now ? 'font-semibold text-neutral-900' : 'font-medium text-neutral-500'}`}>{judul}</span><span className="hidden text-[11px] text-neutral-500 md:block">{ket}</span></span>
          </li>
        </React.Fragment>
      ))}
    </ol>
  );
}

export const TableSkeleton = ({ cols }: { cols: number }) => (<>{[0, 1, 2].map(i => <tr key={i}><td colSpan={cols} className="px-2 py-2"><div className="h-5 animate-pulse rounded bg-neutral-100" /></td></tr>)}</>);
export const EmptyLine = ({ cols, text }: { cols: number; text: string }) => <tr><td colSpan={cols} className="px-3 py-10 text-center text-xs text-neutral-500">{text}</td></tr>;
