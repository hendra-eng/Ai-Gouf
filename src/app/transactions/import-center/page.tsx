'use client';

// Import Center: satu file Excel/CSV berisi semua transaksi. Tiap sheet (atau tiap jurnal) diarahkan ke halamannya:
// Sales, Purchase, Cash & Bank, Journal Entry, Other. Tidak ada approval / posting di sini.
//   components/UploadStep : pilih file & tujuan sheet      components/CheckStep : cocokkan akun, masalah, dokumen, buat draft
//   components/importUi   : gaya bersama (tema elegant)    lib/importPackages   : API

import { GREEN } from '@/lib/buttonStyles';
import React, { useCallback, useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { Clock, Download, ExternalLink, RefreshCw, Upload, X } from 'lucide-react';
import { toast } from 'sonner';
import { salesFont } from '@/app/transactions/sales/components/salesFont';
import JeTablePagination from '@/app/transactions/journal-entry/components/JeTablePagination';
import { elegantTabBarCls, elegantTabCls, elegantTabNavCls } from '@/components/shared/moduleUi';
import { useActiveClient } from '@/lib/activeClient';
import { useAuth } from '@/lib/auth';
import { jeRoleLevel } from '@/lib/journalEntryStore';
import { fmtDateTime } from '@/lib/receivablesPayablesStore';
import {
  cancelImport, commitImport, downloadImportFile, getImport, inspectImport, listImports, matchAccounts, MODULE_LABEL, recheckImport, stageImport,
  type ImportHead, type ImportPackage, type Inspection,
} from '@/lib/importPackages';
import { btn, docNo, EmptyLine, errorText, FILE_STATUS, headerBtn, headerBtnPrimary, ListHead, n, plural, StatusPill, Steps, table, TableSkeleton, textBtn, total } from './components/importUi';
import { DropZone, SheetList, type Choice } from './components/UploadStep';
import { ByPage, CreateBar, docKey, Documents, DownloadBtn, FILTER_AWAL, MatchAccounts, Problems, Summary, type Filter } from './components/CheckStep';

const MAX_BYTES = 20 * 1024 * 1024;
type Tab = 'new' | 'history';
const TABS = [{ id: 'new' as Tab, label: 'New Import', icon: Upload }, { id: 'history' as Tab, label: 'Import History', icon: Clock }];

function History({ cid, busy, onOpen }: { cid: string; busy: boolean; onOpen: (id: string) => void }) {
  const [data, setData] = useState<{ rows: ImportHead[]; total: number } | null>(null);
  const [error, setError] = useState('');
  const [page, setPage] = useState(1);
  const [reload, setReload] = useState(0);
  useEffect(() => {
    const c = new AbortController();
    setData(null); setError('');
    listImports(cid, page, c.signal).then(setData).catch(e => { if (!c.signal.aborted) { setError(errorText(e)); setData({ rows: [], total: 0 }); } });
    return () => c.abort();
  }, [cid, page, reload]);
  return (
    <section>
      <ListHead title="Imported Files" note={data ? `${plural(data.total, 'file')} uploaded for this company` : 'Loading files…'}><button type="button" className={btn} onClick={() => setReload(x => x + 1)}><RefreshCw size={13} /> Refresh</button></ListHead>
      <div className="relative overflow-x-auto"><table className={table}><thead><tr><th>Uploaded</th><th>File</th><th>Pages</th><th>Documents</th><th>Drafts Created</th><th>Uploaded By</th><th>Status</th><th><span className="sr-only">Actions</span></th></tr></thead>
        <tbody>
          {!data && <TableSkeleton cols={8} />}
          {data?.rows.map(h => <tr key={h.id}><td className="whitespace-nowrap text-neutral-600">{fmtDateTime(h.created_at)}</td>
            <td className="max-w-72"><button type="button" className={`${docNo} block max-w-full truncate text-left hover:underline`} title={h.filename} disabled={busy} onClick={() => onOpen(h.id)}>{h.filename}</button></td>
            <td className="min-w-40 text-neutral-600">{h.modules.map(m => MODULE_LABEL[m.module]).join(', ')}</td><td className="text-right tabular-nums">{n(total(h, 'documents'))}</td><td className="text-right font-semibold tabular-nums">{n(total(h, 'created'))}</td>
            <td className="whitespace-nowrap">{h.created_by_name || '—'}</td><td className="text-center"><StatusPill s={FILE_STATUS[h.status]} /></td>
            <td className="text-right"><button type="button" className={textBtn} disabled={busy} onClick={() => onOpen(h.id)}>{h.status === 'staged' ? 'Continue' : 'Open'}</button></td></tr>)}
          {data && !data.rows.length && <EmptyLine cols={8} text={error || 'No files imported yet.'} />}
        </tbody></table></div>
      <JeTablePagination page={page} pageSize={10} total={data?.total ?? 0} onPageChange={setPage} onPageSizeChange={() => {}} pageSizeOptions={[10]} itemLabel="files" />
    </section>
  );
}

export default function ImportCenterPage() {
  const { activeClientId, activeClientName } = useActiveClient();
  const { user } = useAuth();
  const cid = activeClientId || '', level = jeRoleLevel(user?.role), boleh = !!cid && level >= 3;

  const [tab, setTab] = useState<Tab>('new');
  const [file, setFile] = useState<File | null>(null);
  const [info, setInfo] = useState<Inspection | null>(null);
  const [pilih, setPilih] = useState<Record<string, Choice>>({});
  const [bacaan, setBacaan] = useState('');
  const [periode, setPeriode] = useState({ from: '', to: '' });
  const [sortir, setSortir] = useState(true);
  const [pkg, setPkg] = useState<ImportPackage | null>(null);
  const [filter, setFilter] = useState<Filter>(FILTER_AWAL);
  const [buang, setBuang] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const cidRef = useRef(cid); cidRef.current = cid;
  const atas = useRef<HTMLDivElement>(null), dokumen = useRef<HTMLElement>(null), input = useRef<HTMLInputElement>(null), terakhir = useRef('');

  const alamat = (t: Tab, id: string | null) => {
    const u = new URL(window.location.href);
    if (t === 'history') u.searchParams.set('tab', t); else u.searchParams.delete('tab');
    if (id) u.searchParams.set('batch', id); else u.searchParams.delete('batch');
    window.history.replaceState(null, '', u);
  };
  const pasang = useCallback((p: ImportPackage | null) => { setPkg(p); setFilter(FILTER_AWAL); setBuang(new Set(p?.documents.filter(d => d.version_of && p.status === 'staged').map(docKey) ?? [])); }, []);
  const kosongkan = useCallback(() => { pasang(null); setFile(null); setInfo(null); setPilih({}); setBacaan(''); setPeriode({ from: '', to: '' }); setError(''); }, [pasang]);
  const tampil = (p: ImportPackage) => { pasang(p); setTab('new'); alamat('new', p.id); atas.current?.scrollIntoView({ block: 'end' }); };
  /** Hasil untuk perusahaan yang sudah tidak dibuka diabaikan. */
  const jalankan = async <T,>(nama: string, f: () => Promise<T>, lalu: (x: T) => void) => {
    const untuk = cid;
    setBusy(nama); setError('');
    try { const x = await f(); if (cidRef.current === untuk) lalu(x); } catch (e) { if (cidRef.current === untuk) { setError(errorText(e)); atas.current?.scrollIntoView({ block: 'end' }); } } finally { setBusy(''); }
  };
  const unduh = (path: string, nama: string) => void jalankan('unduh', () => downloadImportFile(cid, path, nama), () => {});

  useEffect(() => {
    if (!boleh) return;
    const pertama = !terakhir.current;
    if (!pertama && terakhir.current !== cid) { kosongkan(); alamat(tab, null); }
    terakhir.current = cid;
    if (!pertama) return;
    const q = new URLSearchParams(window.location.search), id = q.get('batch');
    if (q.get('tab') === 'history') setTab('history');
    if (!id || !/^[a-f0-9-]{36}$/i.test(id)) return;
    const c = new AbortController();
    getImport(cid, id, c.signal).then(p => { pasang(p); setTab('new'); }).catch(e => { if (!c.signal.aborted) setError(errorText(e)); });
    return () => { c.abort(); terakhir.current = ''; };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [boleh, cid]);

  const baca = (f: File) => {
    kosongkan(); setTab('new'); alamat('new', null);
    if (!/\.(xlsx|xlsm|xls|csv|tsv|txt|pdf)$/i.test(f.name)) { setError('Use an Excel, CSV, text or PDF file.'); return; }
    if (f.size > MAX_BYTES) { setError('This file is larger than 20 MB. Split it by month.'); return; }
    setFile(f);
    void jalankan('inspect', () => inspectImport(cid, f), x => { setInfo(x); setBacaan(x.readings[0].id); setPilih(Object.fromEntries(x.readings.flatMap(r => r.sections).map(s => [s.id, { module: s.module, mapping: s.kind === 'statement' ? (s.bank_account ? { bank_account: s.bank_account } : {}) : { ...(s.module ? s.mappings[s.module] : {}) } }]))); });
  };
  const reading = info?.readings.find(r => r.id === bacaan);
  const periksa = () => {
    if (!file || !info || !reading) return;
    const sections = reading.sections.filter(s => pilih[s.id].module).map(s => ({ id: s.id, module: pilih[s.id].module!, mapping: pilih[s.id].mapping }));
    void jalankan('stage', () => stageImport(cid, file, info.file_sha256, sections, sortir, periode), tampil);
  };
  const lihatDokumen = (f: Partial<Filter>) => { setFilter({ ...FILTER_AWAL, ...f }); dokumen.current?.scrollIntoView({ block: 'start', behavior: 'smooth' }); };

  if (!boleh) {
    return <div className="mx-auto max-w-screen-2xl px-6 py-5 lg:px-8 xl:px-10"><h1 data-zafeb-type="page-title" className="text-2xl font-semibold tracking-tight text-neutral-900">Import Center</h1><p data-zafeb-type="page-description" className="mt-1 text-sm font-medium text-neutral-500">{!cid ? 'Select a company first.' : 'You need input access (level 3 or higher) to import transactions.'}</p></div>;
  }

  const step = !pkg ? 0 : pkg.status === 'staged' ? 1 : 2;
  const editable = !!pkg && (pkg.created_by === user?.id || level >= 4);
  const bekerja = !!pkg && pkg.status === 'staged' && editable;
  const adaMasalah = !!pkg && total(pkg, 'blocked') + total(pkg, 'warning') > 0;

  return (
    <div className={`${salesFont.className} mx-auto max-w-screen-2xl px-6 py-5 lg:px-8 xl:px-10`}>
      <div ref={atas} data-zafeb-header="true" className="mb-4 flex flex-wrap items-start justify-between gap-3">
        <div><h1 data-zafeb-type="page-title" className="text-2xl font-semibold tracking-tight text-neutral-900">Import Center</h1>
          <p data-zafeb-type="page-description" className="mt-1 text-sm font-medium text-neutral-500">{tab === 'history' ? `Files uploaded for ${activeClientName} and the drafts they created.` : 'One file for all transactions. Each one goes to its own page as a draft.'}</p></div>
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" className={`${headerBtn} ${GREEN}`} disabled={!!busy} onClick={() => unduh('/template', 'import-all-transactions.xlsx')}><Download size={14} /> Excel Template</button>
          <button type="button" className={headerBtnPrimary} disabled={!!busy} onClick={() => input.current?.click()}><Upload size={14} /> Upload File</button>
          <input ref={input} type="file" accept=".xlsx,.xlsm,.xls,.csv,.tsv,.txt,.pdf" className="hidden" aria-label="Financial file" onChange={e => { const f = e.target.files?.[0]; e.target.value = ''; if (f) baca(f); }} />
        </div>
      </div>
      <div className={`${elegantTabBarCls} border-b border-neutral-300`}><nav className={elegantTabNavCls} aria-label="Import Center">
        {TABS.map(t => <button key={t.id} type="button" className={elegantTabCls(tab === t.id)} aria-current={tab === t.id ? 'page' : undefined} onClick={() => { setTab(t.id); setError(''); alamat(t.id, t.id === 'new' ? pkg?.id ?? null : null); }}><t.icon size={16} strokeWidth={tab === t.id ? 2 : 1.5} /> {t.label}</button>)}
      </nav></div>

      <div className={`space-y-7 pt-5 ${pkg?.status === 'staged' && tab === 'new' ? '' : 'pb-20'}`}>
        {error && <div role="alert" className="flex items-start justify-between gap-3 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-800"><span>{error}</span><button type="button" aria-label="Close message" onClick={() => setError('')}><X size={15} /></button></div>}
        {tab === 'history' ? <History cid={cid} busy={!!busy} onOpen={id => void jalankan('open', () => getImport(cid, id), tampil)} /> : <>
          <Steps now={step} />
          {!pkg && !info && <DropZone onFile={baca} onPick={() => input.current?.click()} busy={busy === 'inspect'} />}
          {!pkg && info && reading && <SheetList cid={cid} info={info} reading={reading} onReading={setBacaan} periode={periode} onPeriode={setPeriode} pilih={pilih} sortir={sortir} busy={busy} onSortir={setSortir} onChoice={(id, c) => setPilih(o => ({ ...o, [id]: c }))} onCheck={periksa} onReplace={() => input.current?.click()} />}
          {pkg && <>
            <Summary pkg={pkg} />
            {pkg.status === 'staged' && !editable && <p className="rounded-lg border border-neutral-300 bg-neutral-50 px-4 py-2.5 text-xs text-neutral-700">Only {pkg.created_by_name || 'the person who uploaded this file'} or a manager can continue this import.</p>}
            <MatchAccounts cid={cid} pkg={pkg} busy={busy} editable={editable}
              onSave={a => void jalankan('match', () => matchAccounts(cid, pkg, a), tampil)}
              onRecheck={() => void jalankan('recheck', () => recheckImport(cid, pkg), tampil)} />
            <ByPage pkg={pkg} aktif={filter.module} onPick={m => (m === 'all' ? setFilter(FILTER_AWAL) : lihatDokumen({ module: m }))}>
              {adaMasalah && <DownloadBtn onClick={() => unduh(`/${pkg.id}/problems.csv`, 'import-problems.csv')}>Problem List</DownloadBtn>}
              <DownloadBtn onClick={() => unduh(`/${pkg.id}/source`, pkg.filename)}>Original File</DownloadBtn>
              {bekerja && !pkg.unmatched.length && <button type="button" className={btn} disabled={!!busy} title="Reads the file again with the latest accounts, customers and settings" onClick={() => void jalankan('recheck', () => recheckImport(cid, pkg), p => { tampil(p); toast.success('Checked again with the latest accounts and settings'); })}><RefreshCw size={13} className={busy === 'recheck' ? 'animate-spin' : ''} /> Check Again</button>}
              {pkg.status === 'committed' && total(pkg, 'created') > 0 && <Link className={btn} href={`/transactions/tasks?${new URLSearchParams({ batch: pkg.documents.find(d => d.id && d.module !== 'bank-feed')?.batch_id ?? pkg.id, kind: 'review' })}`}><ExternalLink size={13} /> Assign Review</Link>}
            </ByPage>
            <Problems pkg={pkg} onPick={q => lihatDokumen({ q, state: 'blocked' })} />
            <Documents ref={dokumen} cid={cid} pkg={pkg} filter={filter} onFilter={setFilter} buang={buang} onBuang={setBuang} pilihBoleh={bekerja} />
            {bekerja && <CreateBar pkg={pkg} buang={buang} busy={busy} error={error} onShowNotes={() => lihatDokumen({ state: 'warning' })}
              onCreate={() => void jalankan('commit', () => commitImport(cid, pkg, pkg.documents.filter(d => buang.has(docKey(d))).map(docKey), pkg.documents.filter(d => d.version_of && !buang.has(docKey(d))).map(docKey)), p => { tampil(p); toast.success(`${plural(total(p, 'created'), 'draft')} created`, { description: 'Open each page to review and post them.' }); })}
              onCancel={a => void jalankan('cancel', () => cancelImport(cid, pkg, a), p => { tampil(p); toast.success('Import cancelled'); })} />}
          </>}
        </>}
      </div>
    </div>
  );
}
