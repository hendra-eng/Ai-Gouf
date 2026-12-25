'use client';

// Langkah 1: pilih file, lalu pastikan tujuan tiap sheet.

import React, { useState } from 'react';
import { ArrowRight, BookOpen, CheckCircle2, ChevronDown, FileSpreadsheet, Layers, Loader2, Rows3, Upload } from 'lucide-react';
import ZafebSelect from '@/components/shared/ZafebSelect';
import { fieldLabel, missingColumns, MODULE_LABEL, MODULES, type ImportModule, type Inspection, type Section } from '@/lib/importPackages';
import { btn, btnMain, ListHead, n, plural, selectCls, table } from './importUi';

export type Choice = { module: ImportModule | null; mapping: Record<string, string> };

const CARA = [
  { icon: Layers, judul: 'One sheet per page', isi: 'Name the sheets Sales, Purchase, Cash & Bank, Journal Entry and Other. Indonesian names work too.' },
  { icon: Rows3, judul: 'One mixed sheet', isi: 'Add a column called Module that says where each row goes.' },
  { icon: BookOpen, judul: 'A journal list', isi: 'Date, account, debit and credit. Each journal is sorted to the right page.' },
];

export function DropZone({ onFile, onPick, busy }: { onFile: (f: File) => void; onPick: () => void; busy: boolean }) {
  const [over, setOver] = useState(false);
  return (
    <section className="space-y-5">
      <div onDragOver={e => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
        onDrop={e => { e.preventDefault(); setOver(false); const f = e.dataTransfer.files[0]; if (f && !busy) onFile(f); }}
        className={`panel-top-line relative flex flex-col items-center gap-4 rounded-[10px] border bg-white px-4 py-14 text-center shadow-sm transition-colors ${over ? 'border-neutral-800 bg-neutral-50' : 'border-neutral-300'}`}>
        <span className="flex h-12 w-12 items-center justify-center rounded-xl bg-neutral-100 text-neutral-700 ring-1 ring-neutral-200">{busy ? <Loader2 size={22} className="animate-spin" /> : <FileSpreadsheet size={22} />}</span>
        <div><p className="text-base font-semibold tracking-tight text-neutral-900">{busy ? 'Reading the file…' : over ? 'Drop the file to read it' : 'Drop your financial file here'}</p>
          <p className="mt-1 text-xs text-neutral-500">Excel or CSV, up to 10 MB, 6.000 rows and 2.000 documents.</p></div>
        <button type="button" className={btnMain} disabled={busy} onClick={onPick}><Upload size={14} /> Choose file</button>
      </div>
      <div>
        <h2 data-zafeb-type="section-heading" className="text-sm font-semibold text-neutral-900">What the file can look like</h2>
        <div className="mt-3 grid gap-x-8 gap-y-4 sm:grid-cols-3">{CARA.map(({ icon: Icon, judul, isi }) => (
          <div key={judul} className="flex gap-3"><span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-neutral-100 text-neutral-700 ring-1 ring-neutral-200"><Icon size={16} strokeWidth={1.5} /></span>
            <p className="text-xs leading-relaxed text-neutral-500"><b className="block text-sm font-semibold text-neutral-900">{judul}</b>{isi}</p></div>))}</div>
        <p className="mt-4 text-xs text-neutral-500">Profit &amp; Loss and Balance Sheet pages are skipped. They only hold totals, and the app builds those reports from your transactions.</p>
      </div>
    </section>
  );
}

function SheetRow({ s, c, fields, busy, onChange }: { s: Section; c: Choice; fields: Inspection['fields']; busy: boolean; onChange: (c: Choice) => void }) {
  const [open, setOpen] = useState(false);
  const f = c.module ? fields[c.module] : null;
  const kurang = c.module && f ? missingColumns(c.module, c.mapping, f.required) : [];
  const terpakai = new Set(Object.values(c.mapping));
  const buka = !!f && (open || kurang.length > 0);
  return (
    <>
      <tr>
        <td className="font-medium text-neutral-900">{s.sheet}{s.split && <span className="block text-[11px] font-normal text-neutral-500">Rows marked {s.split}</span>}</td>
        <td className="whitespace-nowrap text-right tabular-nums">{s.row_count ? n(s.row_count) : '—'}</td>
        <td className="min-w-44">{s.row_count > 0 ? (
          <ZafebSelect className={selectCls} value={c.module ?? ''} disabled={busy} aria-label={`Destination for ${s.sheet}`}
            onChange={e => { const m = (e.target.value || null) as ImportModule | null; onChange({ module: m, mapping: m ? { ...(s.mappings[m] ?? {}) } : {} }); }}>
            <option value="">Leave out</option>{MODULES.map(m => <option key={m} value={m}>{MODULE_LABEL[m]}</option>)}
          </ZafebSelect>) : <span className="text-neutral-500">Left out</span>}</td>
        <td className="min-w-60">{!c.module ? <span className="text-neutral-500">{s.reason ?? 'Left out.'}</span>
          : kurang.length ? <span className="font-medium text-rose-600">Choose a column for {kurang.map(fieldLabel).join(', ')}</span>
          : <span className="inline-flex items-center gap-1.5 text-emerald-700"><CheckCircle2 size={14} /> {s.remembered && c.module === s.module ? 'Same columns as your last file' : 'All required columns found'}</span>}</td>
        <td className="text-right">{f && <button type="button" className={btn} aria-expanded={buka} disabled={kurang.length > 0} onClick={() => setOpen(o => !o)}>Columns <ChevronDown size={13} className={`transition-transform ${buka ? 'rotate-180' : ''}`} /></button>}</td>
      </tr>
      {buka && f && (
        <tr><td colSpan={5} className="bg-neutral-50 px-4 py-4">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">{[...f.required, ...f.optional].map(k => (
            <label key={k} className="block text-xs font-medium text-neutral-800">{fieldLabel(k)}{kurang.includes(k) || f.required.includes(k) ? <span className="ml-0.5 text-rose-600" title="Required">*</span> : null}
              <ZafebSelect className={`${selectCls} mt-1`} value={c.mapping[k] ?? ''} disabled={busy}
                onChange={e => { const m = { ...c.mapping }; if (e.target.value) m[k] = e.target.value; else delete m[k]; onChange({ ...c, mapping: m }); }}>
                <option value="">Not in this file</option>{s.headers.map(h => <option key={h} value={h} disabled={terpakai.has(h) && c.mapping[k] !== h}>{h}</option>)}
              </ZafebSelect></label>))}</div>
          <p className="mb-1.5 mt-4 text-xs font-semibold text-neutral-900">First rows of this sheet</p>
          <div className="relative overflow-x-auto bg-white"><table className={`${table} whitespace-nowrap`}><thead><tr><th>Row</th>{s.headers.map(h => <th key={h}>{h}</th>)}</tr></thead>
            <tbody>{s.sample.map(r => <tr key={r.row}><td className="text-neutral-500">{r.row}</td>{r.cells.map((v, i) => <td key={i} className="max-w-48 truncate" title={v}>{v}</td>)}</tr>)}</tbody></table></div>
        </td></tr>
      )}
    </>
  );
}

export function SheetList({ info, pilih, sortir, busy, onChoice, onSortir, onCheck, onReplace }: {
  info: Inspection; pilih: Record<string, Choice>; sortir: boolean; busy: string; onChoice: (id: string, c: Choice) => void; onSortir: (v: boolean) => void; onCheck: () => void; onReplace: () => void;
}) {
  const dipakai = info.sections.filter(s => pilih[s.id]?.module);
  const lengkap = dipakai.length > 0 && dipakai.every(s => { const c = pilih[s.id]; return !missingColumns(c.module!, c.mapping, info.fields[c.module!].required).length; });
  return (
    <section>
      <ListHead title="Where each sheet goes" note={<>{info.filename}, {plural(dipakai.length, 'sheet')} to import. Nothing is saved to the pages yet.</>}>
        <button type="button" className={btn} disabled={!!busy} onClick={onReplace}><Upload size={13} /> Choose another file</button>
      </ListHead>
      <div className="relative overflow-x-auto"><table className={table}><thead><tr><th>Sheet</th><th>Rows</th><th>Goes to</th><th>Columns</th><th><span className="sr-only">Actions</span></th></tr></thead>
        <tbody>{info.sections.map(s => <SheetRow key={s.id} s={s} c={pilih[s.id]} fields={info.fields} busy={!!busy} onChange={c => onChoice(s.id, c)} />)}</tbody></table></div>
      <div className="mt-4 flex flex-wrap items-start justify-between gap-4">
        {dipakai.some(s => pilih[s.id].module === 'journal-entry') ? (
          <label className="flex max-w-2xl items-start gap-2 text-xs text-neutral-600"><input type="checkbox" className="mt-0.5" checked={sortir} disabled={!!busy} onChange={e => onSortir(e.target.checked)} />
            <span><b className="font-semibold text-neutral-900">Sort journals to the right page.</b> Cash, sales and purchase journals move to their own page when the accounts and amounts stay exactly the same. The rest stay in Journal Entry.</span></label>) : <span />}
        <button type="button" className={btnMain} disabled={!!busy || !lengkap} onClick={onCheck}>{busy === 'stage' ? <><Loader2 size={14} className="animate-spin" /> Checking, large files take a minute</> : <>Check transactions <ArrowRight size={14} /></>}</button>
      </div>
    </section>
  );
}
