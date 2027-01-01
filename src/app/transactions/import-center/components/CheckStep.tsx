'use client';

// Langkah 2 & 3: cocokkan akun, lihat masalah, pilih dokumen, buat draft, lalu buka halamannya.

import { GREEN } from '@/lib/buttonStyles';
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import Link from 'next/link';
import { AlertTriangle, ArrowRight, Ban, CheckCircle2, ChevronDown, CopyCheck, Download, ExternalLink, Loader2, RefreshCw, Wallet, X } from 'lucide-react';
import SimpleKpiCard, { kpiGridClass } from '@/components/shared/SimpleKpiCard';
import ZafebSelect from '@/components/shared/ZafebSelect';
import FilterSelect from '@/app/transactions/purchase/components/FilterSelect';
import JeTablePagination from '@/app/transactions/journal-entry/components/JeTablePagination';
import { Drawer, Field } from '@/components/arap/arapSalesUi';
import { useClientCoa } from '@/lib/coaStore';
import { fmtDate, rupiah } from '@/lib/receivablesPayablesStore';
import { getImportDoc, MODULE_HREF, MODULE_LABEL, type DocState, type FileAccount, type ImportDoc, type ImportDocDetail, type ImportModule, type ImportPackage } from '@/lib/importPackages';
import { btn, btnMain, DOC_STATUS, docNo, EmptyLine, errorText, inputCls, ListHead, n, plural, SearchBox, selectCls, StatusPill, table, textBtn, total } from './importUi';

export const docKey = (d: ImportDoc) => `${d.batch_id}:${d.key}`;
const tanpaBaris = (s: string) => s.replace(/^Row \d+:? /, '').replace(/^./, c => c.toUpperCase());
const AKUN = /^Account .+ is not in the Chart of Accounts\.$|^Account .+ is inactive\.$/;
const tanggal = (d: string | null) => (d && /^\d{4}-\d{2}-\d{2}$/.test(d) ? fmtDate(d) : d || '—');

export function Summary({ pkg }: { pkg: ImportPackage }) {
  const jadi = pkg.status === 'committed', warn = total(pkg, 'warning'), masalah = total(pkg, 'blocked');
  const periode = pkg.period ? `${fmtDate(pkg.period[0])} – ${fmtDate(pkg.period[1])}` : pkg.filename;
  return (
    <div className={kpiGridClass(4)}>
      <SimpleKpiCard label={jadi ? 'Drafts created' : 'Ready'} value={jadi ? total(pkg, 'created') : total(pkg, 'ready')} icon={CheckCircle2} note={!jadi && warn ? `${n(warn)} with a note to check` : `of ${plural(total(pkg, 'documents'), 'document')}`} />
      <SimpleKpiCard label={jadi ? 'Value of drafts' : 'Value ready'} value={rupiah(pkg.modules.reduce((t, m) => t + Number(m.amount), 0))} icon={Wallet} note={periode} title={periode} />
      <SimpleKpiCard label="With a problem" value={masalah} icon={Ban} danger={masalah > 0} note={jadi ? 'Not created' : masalah ? (pkg.unmatched.length ? 'Match the accounts first' : 'Fix them or leave them out') : 'Nothing to fix'} />
      <SimpleKpiCard label="Already in the app" value={total(pkg, 'existing')} icon={CopyCheck} danger={false} note="Skipped, so nothing is doubled" />
    </div>
  );
}

// ------------------------------------------------------------------ akun
const PER = 10;
export function MatchAccounts({ cid, pkg, busy, editable, onSave, onRecheck }: {
  cid: string; pkg: ImportPackage; busy: string; editable: boolean; onSave: (a: { code: string; acc_no: string }[]) => void; onRecheck: () => void;
}) {
  const { accounts } = useClientCoa(cid, { activeOnly: true });
  const [pilih, setPilih] = useState<Record<string, string>>({});
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(PER);
  const [lihat, setLihat] = useState(false);
  const belum = pkg.unmatched, sudah = pkg.matched;
  useEffect(() => {
    setPilih(Object.fromEntries([...belum.map(a => [a.code, a.sure ? a.suggestions?.[0] ?? '' : '']), ...sudah.map(a => [a.code, a.acc_no ?? ''])])); setPage(1); setLihat(false);
  }, [belum, sudah]);
  const opsi = useMemo(() => [...accounts].filter(a => a.acc_no).sort((a, b) => (a.source_acc_no || a.acc_no).localeCompare(b.source_acc_no || b.acc_no, undefined, { numeric: true })), [accounts]);
  if (pkg.status !== 'staged' || (!belum.length && !sudah.length)) return null;

  const awal = Object.fromEntries(sudah.map(a => [a.code, a.acc_no ?? '']));
  const kirim = [...belum.filter(a => pilih[a.code]), ...sudah.filter(a => pilih[a.code] !== awal[a.code])].map(a => ({ code: a.code, acc_no: pilih[a.code] ?? '' }));
  const saran = belum.filter(a => a.sure && pilih[a.code] === a.suggestions?.[0]).length;
  const nama = (acc: string) => { const o = opsi.find(x => x.acc_no === acc); return o ? `${o.source_acc_no || o.acc_no} ${o.account_name}` : acc; };
  const baris = (daftar: FileAccount[], cocok: boolean) => daftar.map(a => (
    <tr key={a.code}>
      <td className="whitespace-nowrap font-medium text-neutral-900">{a.code}</td><td className="min-w-40">{a.name || '—'}</td>
      <td className="text-right tabular-nums">{n(a.documents)}</td><td className="whitespace-nowrap text-right tabular-nums">{rupiah(Number(a.amount))}</td>
      <td className="min-w-72">
        <ZafebSelect className={selectCls} value={pilih[a.code] ?? ''} disabled={!!busy || !editable} aria-label={`Account for ${a.code}`} onChange={e => setPilih(o => ({ ...o, [a.code]: e.target.value }))}>
          <option value="">{cocok ? 'Remove this match' : 'Choose an account'}</option>{opsi.map(o => <option key={o.acc_no} value={o.acc_no}>{o.source_acc_no || o.acc_no} · {o.account_name}</option>)}
        </ZafebSelect>
        {!cocok && a.sure && pilih[a.code] === a.suggestions?.[0] && <span className="mt-0.5 block text-[11px] text-neutral-500">Same name as in the file</span>}
        {!cocok && !pilih[a.code] && !!a.suggestions?.length && <span className="mt-1 block text-[11px] text-neutral-500">Similar name: <button type="button" className="font-semibold text-neutral-800 underline-offset-2 hover:underline" disabled={!!busy || !editable} onClick={() => setPilih(o => ({ ...o, [a.code]: a.suggestions![0] }))}>{nama(a.suggestions[0])}</button></span>}
      </td>
    </tr>));
  const kepala = <thead><tr><th>Code in the file</th><th>Name in the file</th><th>Documents</th><th>Amount</th><th>Account in this company</th></tr></thead>;
  const simpan = editable && <button type="button" className={btnMain} disabled={!!busy || !kirim.length} onClick={() => onSave(kirim)}>
    {busy === 'match' ? <><Loader2 size={14} className="animate-spin" /> Checking again…</> : kirim.length ? `Save ${plural(kirim.length, 'match', 'matches')} and check again` : 'Save matches'}</button>;

  if (!belum.length) {
    return (
      <section>
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-neutral-300 bg-neutral-50 px-4 py-2.5 text-xs text-neutral-700">
          <span className="flex items-center gap-2"><CheckCircle2 size={15} className="text-emerald-600" /> {plural(sudah.length, 'account code')} in this file {sudah.length === 1 ? 'uses' : 'use'} a match you saved.</span>
          <button type="button" className={textBtn} aria-expanded={lihat} onClick={() => setLihat(v => !v)}>{lihat ? 'Hide matches' : 'Review matches'}</button>
        </div>
        {lihat && <div className="mt-3 space-y-3"><div className="relative overflow-x-auto"><table className={table}>{kepala}<tbody>{baris(sudah, true)}</tbody></table></div><div className="flex justify-end">{simpan}</div></div>}
      </section>
    );
  }
  return (
    <section>
      <ListHead title="Match the accounts" note={`${plural(belum.length, 'account code')} in this file ${belum.length === 1 ? 'is' : 'are'} not in the Chart of Accounts. Choose once, and the next file is matched for you.`}>
        <a href="/coa" target="_blank" rel="noreferrer" className={btn}><ExternalLink size={13} /> Chart of Accounts</a>
        <button type="button" className={btn} disabled={!!busy || !editable} onClick={onRecheck} title="Use after adding accounts to the Chart of Accounts"><RefreshCw size={13} className={busy === 'recheck' ? 'animate-spin' : ''} /> Check again</button>
        {simpan}
      </ListHead>
      <div className="relative overflow-x-auto"><table className={table}>{kepala}<tbody>{baris(belum.slice((page - 1) * size, page * size), false)}</tbody></table></div>
      {belum.length > PER && <JeTablePagination page={page} pageSize={size} total={belum.length} onPageChange={setPage} onPageSizeChange={v => { setSize(v); setPage(1); }} itemLabel="account codes" />}
      {saran > 0 && <p className="mt-2 text-xs text-neutral-500">{plural(saran, 'account')} with the same name {saran === 1 ? 'was' : 'were'} filled in for you. Check {saran === 1 ? 'it' : 'them'} before saving.</p>}
    </section>
  );
}

// ------------------------------------------------------------------ masalah
export function Problems({ pkg, onPick }: { pkg: ImportPackage; onPick: (teks: string) => void }) {
  const [semua, setSemua] = useState(false);
  const daftar = useMemo(() => {
    const m = new Map<string, { dok: number; contoh: string[]; module: Set<ImportModule> }>();
    for (const d of pkg.documents) if (d.state === 'blocked') for (const e of new Set(d.errors.map(tanpaBaris))) {
      if (AKUN.test(e) && pkg.unmatched.length) continue; // sudah ada di "Match the accounts"
      const x = m.get(e) ?? { dok: 0, contoh: [], module: new Set<ImportModule>() };
      x.dok += 1; x.module.add(d.module); if (x.contoh.length < 3) x.contoh.push(d.reference || `row ${d.rows[0] ?? ''}`);
      m.set(e, x);
    }
    return [...m.entries()].sort((a, b) => b[1].dok - a[1].dok);
  }, [pkg.documents, pkg.unmatched]);
  if (!daftar.length) return null;
  return (
    <section>
      <ListHead title="What to fix" note={pkg.status === 'staged' ? 'Fix these in the file and upload it again, or continue without them.' : 'These documents were not created. Fix them in the file and upload it again.'} />
      <div className="relative overflow-x-auto"><table className={table}><thead><tr><th>Problem</th><th>Page</th><th>Documents</th><th>For example</th><th><span className="sr-only">Actions</span></th></tr></thead>
        <tbody>{(semua ? daftar : daftar.slice(0, 6)).map(([teks, x]) => <tr key={teks}><td className="min-w-64 font-medium text-neutral-900">{teks}</td><td className="whitespace-nowrap">{[...x.module].map(m => MODULE_LABEL[m]).join(', ')}</td><td className="text-right tabular-nums">{n(x.dok)}</td><td className="text-neutral-600">{x.contoh.join(', ')}</td><td className="whitespace-nowrap text-right"><button type="button" className={textBtn} onClick={() => onPick(teks)}>Show</button></td></tr>)}</tbody></table></div>
      {daftar.length > 6 && <div className="mt-2 text-right"><button type="button" className={textBtn} onClick={() => setSemua(v => !v)}>{semua ? 'Show fewer' : `Show all ${n(daftar.length)} problems`}</button></div>}
    </section>
  );
}

// ------------------------------------------------------------------ per halaman
export function ByPage({ pkg, aktif, onPick, children }: { pkg: ImportPackage; aktif: ImportModule | 'all'; onPick: (m: ImportModule | 'all') => void; children?: React.ReactNode }) {
  const [buka, setBuka] = useState(false);
  const jadi = pkg.status === 'committed';
  return (
    <section>
      <ListHead title={jadi ? 'Drafts by page' : 'Transactions by page'} note={jadi ? 'Open each page to review, approve and post the drafts. Reports change after posting.' : pkg.status === 'cancelled' ? `This import was cancelled. ${pkg.cancel_reason ?? ''}` : pkg.filename}>{children}</ListHead>
      <div className="relative overflow-x-auto"><table className={table}><thead><tr><th>Page</th><th>In the file</th><th>{jadi ? 'Drafts created' : 'Ready'}</th><th>Problem</th><th>Already in the app</th><th>Value</th><th><span className="sr-only">Actions</span></th></tr></thead>
        <tbody>{pkg.modules.map(m => (
          <tr key={m.module} className="[&>td]:whitespace-nowrap">
            <td className="font-semibold text-neutral-900">{MODULE_LABEL[m.module]}</td><td className="text-right tabular-nums">{n(m.documents)}</td><td className="text-right font-semibold tabular-nums">{n(jadi ? m.created : m.ready)}</td>
            <td className={`text-right tabular-nums ${m.blocked ? 'font-semibold text-rose-600' : ''}`}>{n(m.blocked)}</td><td className="text-right tabular-nums">{n(m.existing)}</td><td className="text-right font-medium tabular-nums">{rupiah(Number(m.amount))}</td>
            <td className="text-right">{jadi && m.created > 0 ? <Link href={MODULE_HREF[m.module]} className={btn}>Open {MODULE_LABEL[m.module]} <ArrowRight size={13} /></Link>
              : <button type="button" className={textBtn} aria-pressed={aktif === m.module} onClick={() => onPick(aktif === m.module ? 'all' : m.module)}>{aktif === m.module ? 'Show all' : 'Show documents'}</button>}</td>
          </tr>))}</tbody></table></div>
      {pkg.skipped.length > 0 && <div className="mt-2 text-xs text-neutral-600">
        <button type="button" className={`${textBtn} inline-flex items-center gap-1`} aria-expanded={buka} onClick={() => setBuka(v => !v)}>Rows and sheets that were skipped <ChevronDown size={13} className={buka ? 'rotate-180' : ''} /></button>
        {buka && <ul className="mt-2 space-y-1">{pkg.skipped.map((x, i) => <li key={i}><b className="font-medium text-neutral-900">{x.sheet}{x.split ? `, ${x.split}` : ''}:</b> {x.reason}{x.rows.length > 0 && ` Rows ${x.rows.slice(0, 20).join(', ')}${x.rows.length > 20 ? ` and ${n(x.rows.length - 20)} more` : ''}.`}</li>)}</ul>}</div>}
    </section>
  );
}

// ------------------------------------------------------------------ dokumen
export function DocDrawer({ cid, pkg, doc, onClose }: { cid: string; pkg: ImportPackage; doc: ImportDoc | null; onClose: () => void }) {
  const [d, setD] = useState<ImportDocDetail | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    setD(null); setError('');
    if (!doc) return;
    const c = new AbortController();
    getImportDoc(cid, pkg.id, doc, c.signal).then(setD).catch(e => { if (!c.signal.aborted) setError(errorText(e)); });
    return () => c.abort();
  }, [cid, pkg.id, doc]);
  if (!doc) return null;
  const jml = (k: 'debit' | 'credit') => (d?.lines ?? []).reduce((t, l) => t + Number(l[k]), 0);
  return (
    <Drawer open onClose={onClose} title={doc.reference || 'No document number'} subtitle={`${MODULE_LABEL[doc.module]}, sheet ${doc.sheet ?? '—'}`}
      footer={doc.id ? <Link href={doc.module === 'bank-feed' ? MODULE_HREF['bank-feed'] : `/transactions/workbench?${new URLSearchParams({ module: doc.module, id: doc.id, q: doc.number ?? '' })}`} className={btnMain}>{doc.module === 'bank-feed' ? 'Open Source Data' : 'Open draft'} <ArrowRight size={14} /></Link> : undefined}>
      <StatusPill s={DOC_STATUS[doc.state]} />
      {doc.errors.map(e => <p key={e} className="flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-red-800"><Ban size={14} className="mt-px shrink-0" />{e}</p>)}
      {doc.warnings.map(e => <p key={e} className="flex items-start gap-2 rounded-lg border border-amber-300 bg-amber-50 p-3 text-xs text-amber-900"><AlertTriangle size={14} className="mt-px shrink-0" />{e}</p>)}
      <div className="grid grid-cols-2 gap-4">
        <Field label="Date">{tanggal(doc.date)}</Field><Field label="Customer / Vendor">{doc.party || '—'}</Field>
        <Field label="Amount">{doc.amount ? rupiah(Number(doc.amount)) : '—'}</Field>{doc.rows.length > 0 && <Field label={doc.entries ? 'Entry in the file' : 'Rows in the file'}>{doc.rows.length > 12 ? `${doc.rows.slice(0, 12).join(', ')} and ${n(doc.rows.length - 12)} more` : doc.rows.join(', ')}</Field>}
        {doc.module === 'bank-feed' && d && <>
          <Field label="Bank account">{String(d.details.bank_account ?? '—')}</Field><Field label="Lines">{n(Number(d.details.lines ?? 0))}</Field>
          <Field label="Money in">{rupiah(Number(d.details.money_in ?? 0))}</Field><Field label="Money out">{rupiah(Number(d.details.money_out ?? 0))}</Field>
          <Field label="Opening balance">{d.details.opening == null ? '—' : rupiah(Number(d.details.opening))}</Field><Field label="Closing balance">{d.details.closing == null ? '—' : rupiah(Number(d.details.closing))}</Field></>}
        {doc.number && <Field label="Draft number">{doc.number}</Field>}
      </div>
      {error && <p role="alert" className="text-xs text-rose-600">{error}</p>}
      {!d && !error && <div className="h-24 animate-pulse rounded-lg bg-neutral-100" />}
      {!!d?.lines.length && <div><h4 className="mb-2 text-sm font-semibold text-neutral-900">Journal</h4>
        <table className={table}><thead><tr><th>Account</th><th>Debit</th><th>Credit</th></tr></thead>
          <tbody>{d.lines.map((l, i) => <tr key={i}><td><span className="font-medium">{l.account}</span> {l.account_name}</td><td className="whitespace-nowrap text-right tabular-nums">{Number(l.debit) ? rupiah(Number(l.debit)) : ''}</td><td className="whitespace-nowrap text-right tabular-nums">{Number(l.credit) ? rupiah(Number(l.credit)) : ''}</td></tr>)}
            <tr className="font-semibold"><td>Total</td><td className="whitespace-nowrap text-right tabular-nums">{rupiah(jml('debit'))}</td><td className="whitespace-nowrap text-right tabular-nums">{rupiah(jml('credit'))}</td></tr></tbody></table></div>}
      {!!d?.details?.notes?.length && <div><h4 className="mb-1 text-sm font-semibold text-neutral-900">What the app filled in</h4><ul className="list-disc space-y-1 pl-4 text-xs text-neutral-600">{d.details.notes.map(x => <li key={x}>{x}</li>)}</ul></div>}
    </Drawer>
  );
}

const URUT: Record<DocState, number> = { blocked: 0, warning: 1, ready: 2, left_out: 3, created: 4, existing: 5 };
export type Filter = { module: ImportModule | 'all'; state: DocState | 'all'; q: string };
export const FILTER_AWAL: Filter = { module: 'all', state: 'all', q: '' };

export const Documents = React.forwardRef<HTMLElement, {
  cid: string; pkg: ImportPackage; filter: Filter; onFilter: (f: Filter) => void; buang: Set<string>; onBuang: (s: Set<string>) => void; pilihBoleh: boolean;
}>(function Documents({ cid, pkg, filter, onFilter, buang, onBuang, pilihBoleh }, ref) {
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(10);
  const [doc, setDoc] = useState<ImportDoc | null>(null);
  const rows = useMemo(() => {
    const t = filter.q.trim().toLowerCase();
    return pkg.documents.filter(d => (filter.module === 'all' || d.module === filter.module) && (filter.state === 'all' || d.state === filter.state)
      && (!t || [d.reference, d.party, d.description, d.number, d.sheet, ...d.errors, ...d.warnings].some(x => x?.toLowerCase().includes(t)))).sort((a, b) => URUT[a.state] - URUT[b.state]);
  }, [pkg.documents, filter]);
  useEffect(() => setPage(1), [filter, size, pkg.id]);
  const bisa = (d: ImportDoc) => d.state === 'ready' || d.state === 'warning';
  const kandidat = rows.filter(bisa), masuk = kandidat.filter(d => !buang.has(docKey(d))).length;
  const mirip = pkg.documents.filter(d => bisa(d) && d.version_of && buang.has(docKey(d))).length;
  const ubah = (ds: ImportDoc[], ikut: boolean) => { const s = new Set(buang); ds.forEach(d => (ikut ? s.delete(docKey(d)) : s.add(docKey(d)))); onBuang(s); };
  const adaState = [...new Set(pkg.documents.map(d => d.state))].sort((a, b) => URUT[a] - URUT[b]);
  const berubah = filter.module !== 'all' || filter.state !== 'all' || !!filter.q;
  return (
    <section ref={ref} className="scroll-mt-4">
      <ListHead title="Documents" note={pilihBoleh ? 'Untick a document to leave it out. Click a number to see its journal.' : 'Click a number to see its journal.'}><button type="button" className={textBtn} disabled={!berubah} onClick={() => onFilter(FILTER_AWAL)}>Reset</button></ListHead>
      {pilihBoleh && mirip > 0 && <p className="mb-3 flex items-start gap-2 rounded-lg border border-amber-300 bg-amber-50 p-3 text-xs text-amber-900"><AlertTriangle size={14} className="mt-px shrink-0" /><span>{plural(mirip, 'document')} {mirip === 1 ? 'looks' : 'look'} like one already in the app and {mirip === 1 ? 'is' : 'are'} left out. Tick {mirip === 1 ? 'it' : 'one'} only if it is a different transaction. <button type="button" className="font-semibold underline" onClick={() => onFilter({ ...FILTER_AWAL, state: 'warning' })}>Show {mirip === 1 ? 'it' : 'them'}</button></span></p>}
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <FilterSelect ariaLabel="Page" value={filter.module} onChange={v => onFilter({ ...filter, module: v as Filter['module'] })} options={[{ value: 'all', label: 'All Pages' }, ...pkg.modules.map(m => ({ value: m.module, label: MODULE_LABEL[m.module] }))]} />
        <FilterSelect ariaLabel="Status" value={filter.state} onChange={v => onFilter({ ...filter, state: v as Filter['state'] })} options={[{ value: 'all', label: 'All Statuses' }, ...adaState.map(s => ({ value: s, label: DOC_STATUS[s].label }))]} />
        <SearchBox value={filter.q} onChange={q => onFilter({ ...filter, q })} placeholder="Search number, name or problem..." />
      </div>
      <div className="relative overflow-x-auto"><table className={table}>
        <thead><tr>{pilihBoleh && <th className="w-8"><input type="checkbox" aria-label="Include all listed documents" checked={kandidat.length > 0 && masuk === kandidat.length} ref={el => { if (el) el.indeterminate = masuk > 0 && masuk < kandidat.length; }} disabled={!kandidat.length} onChange={e => ubah(e.target.checked ? kandidat.filter(d => !d.version_of) : kandidat, e.target.checked)} /></th>}
          <th>Date</th><th>Document</th><th>Goes to</th><th>Customer / Vendor</th><th>Description</th><th>Amount</th><th>Status</th><th>Note</th></tr></thead>
        <tbody>
          {rows.slice((page - 1) * size, page * size).map(d => { const k = docKey(d), pesan = d.errors.length ? d.errors : d.warnings; return (
            <tr key={k} className={pilihBoleh && buang.has(k) ? 'opacity-50' : ''}>
              {pilihBoleh && <td className="text-center">{bisa(d) && <input type="checkbox" aria-label={`Include ${d.reference}`} checked={!buang.has(k)} onChange={e => ubah([d], e.target.checked)} />}</td>}
              <td className="whitespace-nowrap text-neutral-600">{tanggal(d.date)}</td>
              <td><button type="button" onClick={() => setDoc(d)} title={d.reference} className={`${docNo} block max-w-44 truncate text-left hover:underline`}>{d.reference || 'No number'}</button></td>
              <td className="whitespace-nowrap">{MODULE_LABEL[d.module]}{d.sorted_from_journal && <span className="block text-[11px] text-neutral-500">Sorted by the app</span>}</td>
              <td className="max-w-44 truncate font-medium text-neutral-900" title={d.party}>{d.party || '—'}</td><td className="max-w-56 truncate text-neutral-600" title={d.description}>{d.description || '—'}</td>
              <td className="whitespace-nowrap text-right font-semibold tabular-nums">{d.amount ? rupiah(Number(d.amount)) : '—'}</td><td className="text-center"><StatusPill s={DOC_STATUS[d.state]} /></td>
              <td className={`min-w-52 ${d.errors.length ? 'text-rose-700' : 'text-neutral-600'}`}>{pesan[0] ?? ''}{pesan.length > 1 && <span className="text-neutral-500"> +{pesan.length - 1} more</span>}</td>
            </tr>); })}
          {!rows.length && <EmptyLine cols={pilihBoleh ? 9 : 8} text="No documents match this filter." />}
        </tbody></table></div>
      <JeTablePagination page={page} pageSize={size} total={rows.length} onPageChange={setPage} onPageSizeChange={setSize} pageSizeOptions={[10, 25, 50, 100]} itemLabel="documents" />
      <DocDrawer cid={cid} pkg={pkg} doc={doc} onClose={() => setDoc(null)} />
    </section>
  );
});

// ------------------------------------------------------------------ konfirmasi
export function ConfirmDialog({ title, onClose, busy, children, footer }: { title: string; onClose: () => void; busy: boolean; children: React.ReactNode; footer: React.ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const semula = document.activeElement as HTMLElement | null;
    ref.current?.focus();
    const esc = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !busy) onClose();
      if (e.key !== 'Tab' || !ref.current) return;
      const f = [...ref.current.querySelectorAll<HTMLElement>('button:not(:disabled),input:not(:disabled)')];
      if (!f.length) return;
      if (e.shiftKey && (document.activeElement === f[0] || document.activeElement === ref.current)) { e.preventDefault(); f[f.length - 1].focus(); } else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
    };
    document.addEventListener('keydown', esc);
    return () => { document.removeEventListener('keydown', esc); semula?.focus?.(); };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [busy]);
  return createPortal(
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4" onMouseDown={e => { if (e.target === e.currentTarget && !busy) onClose(); }}>
      <div ref={ref} tabIndex={-1} role="dialog" aria-modal="true" aria-label={title} className="relative flex max-h-[90vh] w-full max-w-lg flex-col overflow-hidden rounded-xl border border-neutral-300 bg-white shadow-xl outline-none">
        <span className="absolute inset-x-0 top-0 h-0.5 bg-neutral-800" />
        <div className="flex items-center justify-between gap-3 border-b border-neutral-300 bg-neutral-50 px-5 pb-3 pt-4"><h3 className="text-base font-semibold text-neutral-900">{title}</h3><button type="button" aria-label="Close" disabled={busy} onClick={onClose} className="rounded p-1 text-neutral-500 hover:bg-neutral-200"><X size={16} /></button></div>
        <div className="space-y-4 overflow-y-auto p-5 text-sm text-neutral-700">{children}</div>
        <div className="flex flex-wrap justify-end gap-2 border-t border-neutral-300 bg-neutral-50 px-5 py-3">{footer}</div>
      </div>
    </div>, document.body);
}

export function CreateBar({ pkg, buang, busy, error, onCreate, onCancel, onShowNotes }: { pkg: ImportPackage; buang: Set<string>; busy: string; error: string; onCreate: () => void; onCancel: (alasan: string) => void; onShowNotes: () => void }) {
  const [dialog, setDialog] = useState<'' | 'create' | 'cancel'>('');
  const [alasan, setAlasan] = useState('');
  const ikut = pkg.documents.filter(d => (d.state === 'ready' || d.state === 'warning') && !buang.has(docKey(d)));
  const nilai = ikut.reduce((t, d) => t + Number(d.amount ?? 0), 0), catatan = ikut.filter(d => d.state === 'warning').length, sisa = pkg.documents.length - ikut.length;
  const gagal = error && !busy && <p role="alert" className="rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-red-800">{error}</p>;
  const per = pkg.modules.map(m => ({ m: m.module, d: ikut.filter(x => x.module === m.module) })).filter(x => x.d.length);
  return (
    <>
      <div className="sticky bottom-0 z-20 -mx-6 flex flex-wrap items-center justify-between gap-3 border-t border-neutral-300 bg-white/95 px-6 py-3 pr-24 backdrop-blur lg:-mx-8 lg:px-8 lg:pr-28 xl:-mx-10 xl:px-10 xl:pr-28">
        <p className="text-xs text-neutral-500"><span className="text-sm font-semibold text-neutral-900">{plural(ikut.length, 'document')} selected</span>{ikut.length > 0 && <span className="ml-2 tabular-nums">{rupiah(nilai)}</span>}</p>
        <div className="flex flex-wrap gap-2"><button type="button" className={btn} disabled={!!busy} onClick={() => { setAlasan(''); setDialog('cancel'); }}>Cancel import</button>
          <button type="button" className={btnMain} disabled={!!busy || !ikut.length} onClick={() => setDialog('create')}>{ikut.length ? `Create ${plural(ikut.length, 'draft')}` : 'Create drafts'}</button></div>
      </div>
      {dialog === 'create' && <ConfirmDialog title={`Create ${plural(ikut.length, 'draft')}?`} busy={busy === 'commit'} onClose={() => setDialog('')} footer={<>
        <button type="button" className={btn} disabled={busy === 'commit'} onClick={() => setDialog('')}>Back</button>
        <button type="button" className={btnMain} disabled={busy === 'commit'} onClick={onCreate}>{busy === 'commit' ? <><Loader2 size={14} className="animate-spin" /> Creating drafts…</> : `Create ${plural(ikut.length, 'draft')}`}</button></>}>
        {gagal}
        <table className={table}><thead><tr><th>Page</th><th>Drafts</th><th>Value</th></tr></thead><tbody>{per.map(x => <tr key={x.m}><td className="font-medium text-neutral-900">{MODULE_LABEL[x.m]}</td><td className="text-right tabular-nums">{n(x.d.length)}</td><td className="text-right tabular-nums">{rupiah(x.d.reduce((t, d) => t + Number(d.amount ?? 0), 0))}</td></tr>)}</tbody></table>
        {catatan > 0 && <p className="flex items-start gap-2 rounded-lg border border-amber-300 bg-amber-50 p-3 text-xs text-amber-900"><AlertTriangle size={14} className="mt-px shrink-0" /><span>{plural(catatan, 'document')} {catatan === 1 ? 'has' : 'have'} a note to check. <button type="button" className="font-semibold underline" disabled={busy === 'commit'} onClick={() => { setDialog(''); onShowNotes(); }}>Show them first</button></span></p>}
        <ul className="list-disc space-y-1 pl-4 text-xs">{sisa > 0 && <li>{plural(sisa, 'document')} will be left out.</li>}<li>Drafts are not approved or posted. Reports do not change yet.</li>{per.some(x => x.m === 'bank-feed') && <li>Bank statements go to Cash &amp; Bank source data, where each line is matched to a transaction.</li>}<li>If one draft fails, none are saved.</li></ul>
      </ConfirmDialog>}
      {dialog === 'cancel' && <ConfirmDialog title="Cancel this import?" busy={busy === 'cancel'} onClose={() => setDialog('')} footer={<>
        <button type="button" className={btn} disabled={busy === 'cancel'} onClick={() => setDialog('')}>Keep it</button>
        <button type="button" className={btnMain} disabled={busy === 'cancel' || alasan.trim().length < 5} onClick={() => onCancel(alasan.trim())}>Cancel import</button></>}>
        {gagal}
        <p>No drafts were created from this file. It stays in Import History for reference.</p>
        <label className="block text-xs font-medium text-neutral-800">Reason<input className={`${inputCls} mt-1`} maxLength={1000} value={alasan} onChange={e => setAlasan(e.target.value)} placeholder="For example: wrong month" /></label>
      </ConfirmDialog>}
    </>
  );
}

export const DownloadBtn = ({ onClick, children }: { onClick: () => void; children: React.ReactNode }) => <button type="button" className={`${btn} ${GREEN}`} onClick={onClick}><Download size={13} /> {children}</button>;
