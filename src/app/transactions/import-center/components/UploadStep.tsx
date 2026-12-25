'use client';

// Langkah 1: pilih file, lalu pastikan tujuan tiap sheet.

import React, { useMemo, useState } from 'react';
import { ArrowRight, BookOpen, CheckCircle2, ChevronDown, FileSpreadsheet, FileText, Landmark, Loader2, Receipt, Upload } from 'lucide-react';
import ZafebSelect from '@/components/shared/ZafebSelect';
import FilterSelect from '@/app/transactions/purchase/components/FilterSelect';
import { useClientCoa } from '@/lib/coaStore';
import { fmtDate } from '@/lib/receivablesPayablesStore';
import { fieldLabel, missingColumns, MODULE_LABEL, MODULES, type ImportModule, type Inspection, type Reading, type Section } from '@/lib/importPackages';
import { btn, btnMain, inputCls, ListHead, n, plural, selectCls, table } from './importUi';

export type Choice = { module: ImportModule | null; mapping: Record<string, string> };

const CARA = [
  { icon: Receipt, judul: 'Sales and purchases', isi: 'Invoice lists, cashier (POS) reports, daily sales recaps, rent and guest lists, expense and petty cash books.' },
  { icon: Landmark, judul: 'Bank statements', isi: 'PDF, Excel or CSV from BCA, BRI, BNI, Mandiri, Permata, OCBC and others. The balance is checked line by line.' },
  { icon: BookOpen, judul: 'Journals and ledgers', isi: 'Journal lists with or without voucher numbers, and general ledgers grouped by account.' },
  { icon: FileText, judul: 'Financial reports', isi: 'Trial balance, balance sheet and profit and loss. Balances become one journal per period.' },
];

export function DropZone({ onFile, onPick, busy }: { onFile: (f: File) => void; onPick: () => void; busy: boolean }) {
  const [over, setOver] = useState(false);
  return (
    <section className="space-y-5">
      <div onDragOver={e => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
        onDrop={e => { e.preventDefault(); setOver(false); const f = e.dataTransfer.files[0]; if (f && !busy) onFile(f); }}
        className={`panel-top-line relative flex flex-col items-center gap-4 rounded-[10px] border bg-white px-4 py-14 text-center shadow-sm transition-colors ${over ? 'border-neutral-800 bg-neutral-50' : 'border-neutral-300'}`}>
        <span className="flex h-12 w-12 items-center justify-center rounded-xl bg-neutral-100 text-neutral-700 ring-1 ring-neutral-200">{busy ? <Loader2 size={22} className="animate-spin" /> : <FileSpreadsheet size={22} />}</span>
        <div><p className="text-base font-semibold tracking-tight text-neutral-900">{busy ? 'Reading the file, large files take a few minutes' : over ? 'Drop the file to read it' : 'Drop your financial file here'}</p>
          <p className="mt-1 text-xs text-neutral-500">Excel, CSV, text or PDF, up to 20 MB.</p></div>
        <button type="button" className={btnMain} disabled={busy} onClick={onPick}><Upload size={14} /> Choose file</button>
      </div>
      <div>
        <h2 data-zafeb-type="section-heading" className="text-sm font-semibold text-neutral-900">Files the app can read</h2>
        <div className="mt-3 grid gap-x-8 gap-y-4 sm:grid-cols-2 xl:grid-cols-4">{CARA.map(({ icon: Icon, judul, isi }) => (
          <div key={judul} className="flex gap-3"><span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-neutral-100 text-neutral-700 ring-1 ring-neutral-200"><Icon size={16} strokeWidth={1.5} /></span>
            <p className="text-xs leading-relaxed text-neutral-500"><b className="block text-sm font-semibold text-neutral-900">{judul}</b>{isi}</p></div>))}</div>
        <p className="mt-4 text-xs text-neutral-500">One file can hold several of these on separate sheets. If a file has both transactions and reports, only the transactions are used, so nothing is counted twice.</p>
      </div>
    </section>
  );
}

type Akun = { acc_no: string; label: string };
const TETAP = '=';
/** Kolom untuk satu isian: dari file, atau satu nilai yang sama untuk semua baris (disimpan sebagai "=nilai"). */
function ColumnPicker({ k, value, headers, used, required, akun, busy, onChange }: {
  k: string; value: string; headers: string[]; used: Set<string>; required: boolean; akun: Akun[]; busy: boolean; onChange: (v: string) => void;
}) {
  const tetap = value.startsWith(TETAP), isi = value.slice(1);
  return (
    <div className="text-xs font-medium text-neutral-800">
      <label>{fieldLabel(k)}{required && <span className="ml-0.5 text-rose-600" title="Required">*</span>}
        <ZafebSelect className={`${selectCls} mt-1`} value={tetap ? TETAP : value} disabled={busy} onChange={e => onChange(e.target.value)}>
          <option value="">Not in this file</option><option value={TETAP}>Same value for every row</option>
          {headers.map(h => <option key={h} value={h} disabled={used.has(h) && value !== h}>{h}</option>)}
        </ZafebSelect></label>
      {tetap && (/account$/.test(k) || k === 'account' ? (
        <ZafebSelect className={`${selectCls} mt-1.5`} value={isi} disabled={busy} aria-label={`${fieldLabel(k)} for every row`} onChange={e => onChange(TETAP + e.target.value)}>
          <option value="">Choose an account</option>{akun.map(a => <option key={a.acc_no} value={a.acc_no}>{a.label}</option>)}
        </ZafebSelect>
      ) : <input className={`${inputCls} mt-1.5`} type={/date$/.test(k) ? 'date' : 'text'} value={isi} disabled={busy} aria-label={`${fieldLabel(k)} for every row`} placeholder="Type the value" onChange={e => onChange(TETAP + e.target.value)} />)}
    </div>
  );
}

function Preview({ s }: { s: Section }) {
  const isi = s.headers.map((_, i) => i).filter(i => s.kind === 'table' || s.sample.some(r => r.cells[i] && r.cells[i] !== '0'));
  return (
    <div className="relative w-0 min-w-full overflow-x-auto bg-white"><table className={`${table} whitespace-nowrap`}><thead><tr>{s.kind === 'table' && <th>Row</th>}{isi.map(i => <th key={i}>{s.headers[i]}</th>)}</tr></thead>
      <tbody>{s.sample.map(r => <tr key={r.row}>{s.kind === 'table' && <td className="text-neutral-500">{r.row}</td>}{isi.map(i => <td key={i} className="max-w-56 truncate" title={r.cells[i]}>{r.cells[i]}</td>)}</tr>)}</tbody></table></div>
  );
}

function SheetRow({ s, c, info, akun, busy, onChange }: { s: Section; c: Choice; info: Inspection; akun: Akun[]; busy: boolean; onChange: (c: Choice) => void }) {
  const [open, setOpen] = useState(false);
  const f = c.module && s.kind === 'table' ? info.fields[c.module] : null;
  const kurang = missing(s, c, info);
  const terpakai = new Set(Object.values(c.mapping));
  const buka = !!c.module && (open || (!!f && kurang.length > 0));
  const terisi = (k: string) => !!c.mapping[k];
  const utama = f ? [...f.required, ...f.optional.filter(terisi)] : [], lain = f ? f.optional.filter(k => !terisi(k)) : [];
  const [semua, setSemua] = useState(false);
  const pilih = (k: string) => <ColumnPicker key={k} k={k} value={c.mapping[k] ?? ''} headers={s.headers} used={terpakai} required={!!f?.required.includes(k)} akun={akun} busy={busy}
    onChange={v => { const m = { ...c.mapping }; if (v) m[k] = v; else delete m[k]; onChange({ ...c, mapping: m }); }} />;
  return (
    <>
      <tr>
        <td className="font-medium text-neutral-900">{s.sheet}{s.split && <span className="block text-[11px] font-normal text-neutral-500">{s.header_row ? `Rows marked ${s.split}` : `Read as ${s.split.toLowerCase()}`}</span>}</td>
        <td className="whitespace-nowrap text-right tabular-nums">{s.row_count ? n(s.row_count) : '—'}</td>
        <td className="min-w-48">{!s.row_count ? <span className="text-neutral-500">Left out</span> : (
          <ZafebSelect className={selectCls} value={c.module ?? ''} disabled={busy} aria-label={`Destination for ${s.sheet}`}
            onChange={e => { const m = (e.target.value || null) as ImportModule | null; onChange({ module: m, mapping: s.kind === 'statement' ? c.mapping : m ? { ...(s.mappings[m] ?? {}) } : {} }); }}>
            <option value="">Leave out</option>{(s.kind === 'table' ? MODULES : MODULES_OF(s)).map(m => <option key={m} value={m}>{MODULE_LABEL[m]}</option>)}
          </ZafebSelect>)}</td>
        <td className="min-w-64">{!c.module ? <span className="text-neutral-500">{s.reason ?? 'Left out.'}</span>
          : s.kind === 'statement' ? (
            <ZafebSelect className={selectCls} value={c.mapping.bank_account ?? ''} disabled={busy} aria-label={`Bank account of ${s.sheet}`} onChange={e => onChange({ ...c, mapping: { bank_account: e.target.value } })}>
              <option value="">Choose the bank or cash account</option>{info.cash_accounts.map(a => <option key={a.acc_no} value={a.acc_no}>{a.acc_no} · {a.name}</option>)}
            </ZafebSelect>)
          : kurang.length ? <span className="font-medium text-rose-600">Choose a column for {kurang.map(fieldLabel).join(', ')}</span>
          : <span className="inline-flex items-start gap-1.5 text-emerald-700"><CheckCircle2 size={14} className="mt-px shrink-0" /> {s.kind === 'entries' || s.note ? s.note ?? 'Read by a known format' : s.remembered && c.module === s.module ? 'Same choices as your last file' : 'All required columns found'}</span>}
          {c.module && s.kind === 'statement' && s.note && <span className="mt-1 block text-[11px] text-neutral-500">{s.note}</span>}</td>
        <td className="text-right">{c.module && <button type="button" className={btn} aria-expanded={buka} disabled={!!f && kurang.length > 0} onClick={() => setOpen(o => !o)}>{f ? 'Columns' : 'Preview'} <ChevronDown size={13} className={`transition-transform ${buka ? 'rotate-180' : ''}`} /></button>}</td>
      </tr>
      {buka && (
        <tr><td colSpan={5} className="bg-neutral-50 px-4 py-4">
          {f && <>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">{(semua ? [...utama, ...lain] : utama).map(pilih)}</div>
            {lain.length > 0 && <button type="button" className="mt-3 text-xs font-semibold text-neutral-700 hover:underline" onClick={() => setSemua(v => !v)}>{semua ? 'Hide unused columns' : `Add another column (${n(lain.length)})`}</button>}
          </>}
          <p className={`mb-1.5 text-xs font-semibold text-neutral-900 ${f ? 'mt-4' : ''}`}>{f ? 'First rows of this sheet' : 'First entries the app read'}</p>
          <Preview s={s} />
        </td></tr>
      )}
    </>
  );
}
const MODULES_OF = (s: Section): ImportModule[] => (s.module ? [s.module] : MODULES);
const missing = (s: Section, c: Choice, info: Inspection) => !c.module ? [] : s.kind === 'statement' ? (c.mapping.bank_account ? [] : ['bank_account']) : missingColumns(c.module, c.mapping, info.fields[c.module]?.required ?? []);

export function SheetList({ cid, info, reading, pilih, sortir, periode, busy, onReading, onChoice, onSortir, onPeriode, onCheck, onReplace }: {
  cid: string; info: Inspection; reading: Reading; pilih: Record<string, Choice>; sortir: boolean; periode: { from: string; to: string }; busy: string; onReading: (id: string) => void;
  onChoice: (id: string, c: Choice) => void; onSortir: (v: boolean) => void; onPeriode: (p: { from: string; to: string }) => void; onCheck: () => void; onReplace: () => void;
}) {
  const { accounts } = useClientCoa(cid, { activeOnly: true });
  const akun = useMemo(() => accounts.filter(a => a.acc_no).map(a => ({ acc_no: a.acc_no, label: `${a.source_acc_no || a.acc_no} · ${a.account_name}` })).sort((a, b) => a.label.localeCompare(b.label, undefined, { numeric: true })), [accounts]);
  const dipakai = reading.sections.filter(s => pilih[s.id]?.module);
  const lengkap = dipakai.length > 0 && dipakai.every(s => !missing(s, pilih[s.id], info).length);
  const terbalik = !!periode.from && !!periode.to && periode.from > periode.to;
  const hanyaBank = dipakai.length > 0 && dipakai.every(s => s.kind === 'statement');
  return (
    <section>
      <ListHead title="Where the data goes" note={<>{info.filename}. Nothing is saved to the pages yet.</>}>
        <button type="button" className={btn} disabled={!!busy} onClick={onReplace}><Upload size={13} /> Choose another file</button>
      </ListHead>
      <div className="mb-3 flex flex-wrap items-center gap-x-5 gap-y-2 text-xs text-neutral-600">
        <div className="flex items-center gap-2"><span>Read as</span>{info.readings.length > 1 ? (
          <FilterSelect ariaLabel="Read this file as" value={reading.id} disabled={!!busy} onChange={onReading} options={info.readings.map(r => ({ value: r.id, label: r.label }))} />
        ) : <b className="font-semibold text-neutral-900">{reading.label}</b>}</div>
        {!hanyaBank && <div className="flex flex-wrap items-center gap-2"><span>Import dates</span>
          <input type="date" className={`${inputCls} !w-36`} value={periode.from} max={periode.to || undefined} disabled={!!busy} aria-label="From date" onChange={e => onPeriode({ ...periode, from: e.target.value })} />
          <span>to</span><input type="date" className={`${inputCls} !w-36`} value={periode.to} min={periode.from || undefined} disabled={!!busy} aria-label="To date" onChange={e => onPeriode({ ...periode, to: e.target.value })} />
          {terbalik ? <span className="font-medium text-rose-600">The start date is after the end date.</span> : reading.period && <span className="text-neutral-500">The file covers {fmtDate(reading.period[0])} to {fmtDate(reading.period[1])}. Empty means all.</span>}</div>}
      </div>
      <div className="relative overflow-x-auto"><table className={table}><thead><tr><th>{reading.sections.some(s => s.kind === 'table') ? 'Sheet' : 'Found in the file'}</th><th>{reading.sections.some(s => s.kind === 'table') ? 'Rows' : 'Entries'}</th><th>Goes to</th><th>Details</th><th><span className="sr-only">Actions</span></th></tr></thead>
        <tbody>{reading.sections.map(s => <SheetRow key={s.id} s={s} c={pilih[s.id]} info={info} akun={akun} busy={!!busy} onChange={c => onChoice(s.id, c)} />)}</tbody></table></div>
      <div className="mt-4 flex flex-wrap items-start justify-between gap-4">
        {dipakai.some(s => pilih[s.id].module === 'journal-entry') ? (
          <label className="flex max-w-2xl items-start gap-2 text-xs text-neutral-600"><input type="checkbox" className="mt-0.5" checked={sortir} disabled={!!busy} onChange={e => onSortir(e.target.checked)} />
            <span><b className="font-semibold text-neutral-900">Sort journals to the right page.</b> Cash, sales and purchase journals move to their own page when the accounts and amounts stay exactly the same. The rest stay in Journal Entry.</span></label>) : <span />}
        <button type="button" className={btnMain} disabled={!!busy || !lengkap || terbalik} onClick={onCheck}>{busy === 'stage' ? <><Loader2 size={14} className="animate-spin" /> Checking, large files take a minute</> : <>Check transactions <ArrowRight size={14} /></>}</button>
      </div>
    </section>
  );
}
