'use client';
import JournalVoucherValue from '@/app/transactions/components/JournalVoucherValue';
import { formatAccountingDate } from '@/lib/transactionTime';
import JeDetailPanel from '../components/JeDetailPanel';
import JeProgress from '../components/JeProgress';
import JeBulkDialog from '../components/JeBulkDialog';
import { JeErrorBanner } from '../components/JeNotice';
import { JeEmptyState } from '../components/JeUploadContext';

import JeFixActions, { rejectOrReopen } from '@/app/transactions/journal-entry/components/JeFixActions';
import React, { useState, useMemo, useEffect } from 'react';
import { toast } from 'sonner';
import {
  Search, ArrowUpDown, Copy, Eye,
  CheckCircle, Send, MoreHorizontal, Trash2, Pencil, Ban, RotateCcw,
} from 'lucide-react';
import JournalEntryTabs from '@/app/transactions/journal-entry/JournalEntryTabs';
import JeFilterSelect from '@/app/transactions/journal-entry/components/JeFilterSelect';
import JeTablePagination from '@/app/transactions/journal-entry/components/JeTablePagination';
import JeAdjBadge, { JeAdjToggle, JE_TYPE_OPTIONS, matchesJeType } from '@/app/transactions/journal-entry/components/JeAdjBadge';
import { buildJeListReport, buildJeDetailReport, type JePrintRow } from '@/app/transactions/journal-entry/components/jePrintReports';
import NewJournalEntryModal from '@/app/transactions/journal-entry/components/NewJournalEntryModal';
import PrintMenu from '@/components/shared/PrintMenu';
import { printReport, type PrintFormat } from '@/lib/printExport';
import { useAuth } from '@/lib/auth';
import { useActiveClient } from '@/lib/activeClient';
import {
  useJeDrafts, listJeDraftLines, listJeDraftsWithLines, mapJeDraftToUi, mapJeDraftLineToUi, runJeDraftAction,
  JE_ACTION_FROM, JE_ACTION_LEVEL, jeRoleLevel, canEditJe, type JeUiLine, type JeUiEntry, type JeUiStatus, type JeStatusAction,
} from '@/lib/journalEntryStore';
import { useKodeAkun } from '@/lib/accountCode';

type JEStatus = JeUiStatus;

const fmt = (n: number) => 'Rp ' + n.toLocaleString('id-ID');

// Tombol Print All -- sama dengan PRINT_BTN di Purchase Transaction.
const PRINT_BTN = 'flex items-center gap-1.5 rounded-lg border border-neutral-300 bg-white px-3 py-1.5 text-xs font-semibold text-neutral-800 shadow-sm transition-colors hover:border-neutral-700 hover:bg-neutral-50 disabled:cursor-not-allowed disabled:opacity-50';

const MAIN_BTN = 'inline-flex items-center gap-1.5 whitespace-nowrap rounded-lg bg-[#0F7D4E] px-3 py-1.5 text-xs font-semibold text-white shadow-sm hover:bg-[#0B653E] disabled:opacity-50';
const ROW_BTN = 'rounded-md border border-neutral-300 bg-white px-2 py-0.5 text-[11px] font-semibold text-neutral-800 hover:border-neutral-700 disabled:opacity-50';

// Warna badge status -- sama dengan STATUS_STYLE (Overview / Posted / Source Data).
const statusColors: Record<JEStatus, string> = {
  draft: 'bg-slate-200 text-slate-800 border-slate-400',
  pending: 'bg-amber-100 text-amber-900 border-amber-300',
  approved: 'bg-blue-100 text-blue-800 border-blue-300',
  posted: 'bg-teal-100 text-teal-800 border-teal-300',
  rejected: 'bg-red-100 text-red-800 border-red-300',
  exception: 'bg-orange-100 text-orange-800 border-orange-300',
};

const statusLabels: Record<JEStatus, string> = {
  draft: 'Draft',
  pending: 'Pending',
  approved: 'Approved',
  posted: 'Posted',
  rejected: 'Rejected',
  exception: 'Exception',
};

const STATUS_ORDER: JEStatus[] = ['draft', 'pending', 'approved', 'posted', 'rejected', 'exception'];

const TABLE_COLUMNS: { label: string; field: string; align?: 'right' }[] = [
  { label: 'Date', field: 'date' },
  { label: 'JE Number', field: 'jeNumber' },
  { label: 'Description', field: 'description' },
  { label: 'Source', field: 'sourceType' },
  { label: 'Amount', field: 'totalDebit', align: 'right' },
  { label: 'Status', field: 'status' },
];

export default function JournalEntryTransactionPage() {
  useKodeAkun(); // re-render saat peta kode akun (Source Account Code) dimuat
  const { user } = useAuth();
  const clientId = user?.id ?? null;
  const { drafts: backendDrafts, loading, error, refresh } = useJeDrafts(clientId);
  const journalEntries = useMemo(() => backendDrafts.map(mapJeDraftToUi), [backendDrafts]);

  // Filters
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('All');
  // Panel langkah di tab lain membuka halaman ini dengan ?status=open|approved|posted.
  useEffect(() => {
    const s = new URLSearchParams(window.location.search).get('status');
    if (s === 'open' || STATUS_ORDER.includes(s as JEStatus)) setStatusFilter(s as string);
  }, []);
  const [sourceFilter, setSourceFilter] = useState('All');
  const [periodFilter, setPeriodFilter] = useState('All');
  const [typeFilter, setTypeFilter] = useState('All');
  const [sortField, setSortField] = useState('date');
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('asc'); // default: tanggal terawal -> terakhir (Jan -> Des, tgl 1 -> 31), sama dengan Sales/Purchase Transaction

  // Pagination (opsi & default sama dengan Sales Transaction)
  const [pageSize, setPageSize] = useState(10);
  const [currentPage, setCurrentPage] = useState(1);

  // Drawer
  const [selectedRow, setSelectedRow] = useState<JeUiEntry | null>(null);


  const { clients, activeClientId, activeClientName } = useActiveClient();
  const companyName = clients.find(c => c.id === activeClientId)?.companyName || activeClientName || undefined;
  const printedBy = user?.nama || user?.username || undefined;

  const sourceTypes = useMemo(() => Array.from(new Set(journalEntries.map(t => t.sourceType))), [journalEntries]);
  // Urut waktu, bukan urutan data datang.
  const periods = useMemo(() => Array.from(new Set([...journalEntries].sort((a, b) => (a.date || '').localeCompare(b.date || '')).map(t => t.period))), [journalEntries]);

  const filtered = useMemo(() => {
    let data = [...journalEntries];
    if (search) data = data.filter(r =>
      r.jeNumber.toLowerCase().includes(search.toLowerCase()) ||
      (r.journalVoucherNo || '').toLowerCase().includes(search.toLowerCase()) ||
      r.description.toLowerCase().includes(search.toLowerCase()) ||
      r.sourceReference.toLowerCase().includes(search.toLowerCase())
    );
    if (statusFilter !== 'All') data = data.filter(r => (statusFilter === 'open' ? JE_ACTION_FROM.approve.includes(r.status) : r.status === statusFilter));
    if (sourceFilter !== 'All') data = data.filter(r => r.sourceType === sourceFilter);
    if (periodFilter !== 'All') data = data.filter(r => r.period === periodFilter);
    if (typeFilter !== 'All') data = data.filter(r => matchesJeType(r, typeFilter));
    const byNo = (a: { jeNumber: string }, b: { jeNumber: string }) =>
      a.jeNumber.localeCompare(b.jeNumber, undefined, { numeric: true });
    data.sort((a, b) => {
      if (sortField === 'date') {
        // Urut tanggal; tanggal sama -> nomor JE (angka dibaca natural). Tanpa tanggal selalu paling atas.
        const da = (a.date || '').slice(0, 10);
        const db = (b.date || '').slice(0, 10);
        if (da !== db) {
          if (!da) return -1;
          if (!db) return 1;
          return (da < db ? -1 : 1) * (sortDir === 'asc' ? 1 : -1);
        }
        return byNo(a, b);
      }
      const av = (a as unknown as Record<string, unknown>)[sortField] as string | number;
      const bv = (b as unknown as Record<string, unknown>)[sortField] as string | number;
      if (av < bv) return sortDir === 'asc' ? -1 : 1;
      if (av > bv) return sortDir === 'asc' ? 1 : -1;
      return byNo(a, b);
    });
    return data;
  }, [journalEntries, search, statusFilter, sourceFilter, periodFilter, typeFilter, sortField, sortDir]);

  const [checkedIds, setCheckedIds] = useState<Set<string>>(new Set());
  const totalPages = Math.max(1, Math.ceil(filtered.length / pageSize));
  const pageSafe = Math.min(currentPage, totalPages);
  const paginated = filtered.slice((pageSafe - 1) * pageSize, pageSafe * pageSize);
  const checkedRows = filtered.filter(r => checkedIds.has(r.id));
  const allOnPageChecked = paginated.length > 0 && paginated.every(r => checkedIds.has(r.id));
  const toggleChecked = (id: string) => setCheckedIds(prev => { const n = new Set(prev); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const toggleAllOnPage = () => setCheckedIds(prev => {
    const n = new Set(prev);
    if (allOnPageChecked) paginated.forEach(r => n.delete(r.id)); else paginated.forEach(r => n.add(r.id));
    return n;
  });

  const handleSort = (field: string) => {
    if (sortField === field) setSortDir(d => d === 'asc' ? 'desc' : 'asc');
    else { setSortField(field); setSortDir(field === 'date' ? 'asc' : 'desc'); }
    setCurrentPage(1);
  };

  // ── Pilih baris + aksi (Approve / Post / Delete), sama dengan Sales Transaction ──
  // Syarat lengkap (role, jurnal seimbang, akun ada di COA, dst) tetap diputuskan backend: JE yang tidak lolos
  // dikembalikan sebagai "skipped" beserta alasannya.
  const [dialog, setDialog] = useState<{ aksi: 'approve' | 'post'; rows: JeUiEntry[] } | null>(null);
  const [bulkBusy, setBulkBusy] = useState<JeStatusAction | null>(null);
  const [openMenuId, setOpenMenuId] = useState<string | null>(null);
  useEffect(() => {
    if (!openMenuId) return;
    const tutup = () => setOpenMenuId(null);
    document.addEventListener('click', tutup);
    return () => document.removeEventListener('click', tutup);
  }, [openMenuId]);

  const roleLevel = jeRoleLevel(user?.role);
  const bolehAksi = (aksi: JeStatusAction, status: JeUiStatus) => roleLevel >= JE_ACTION_LEVEL[aksi] && JE_ACTION_FROM[aksi].includes(status);

  // Edit jurnal (draft / pending / exception / rejected, Supervisor ke atas): buka form lengkap dengan baris terisi.
  const [editing, setEditing] = useState<{ entry: JeUiEntry; lines: JeUiLine[] } | null>(null);
  const [duplicate,setDuplicate] = useState<{entry:JeUiEntry;lines:JeUiLine[]}|null>(null);
  useEffect(()=>{setSelectedRow(null);setCheckedIds(new Set());setEditing(null);setDuplicate(null)},[activeClientId]);
  const bolehEdit = (status: JeUiStatus) => canEditJe(status, roleLevel);
  const bukaEdit = async (row: JeUiEntry) => {
    if (!bolehEdit(row.status)) return;
    try {
      const lines = [...(await listJeDraftLines(row.id))].sort((a, b) => a.line_no - b.line_no).map(mapJeDraftLineToUi);
      if (lines.length === 0) { toast.error('This journal has no lines to edit.'); return; }
      setEditing({ entry: row, lines });
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to load journal lines');
    }
  };
  // Setelah modal ditutup, sinkronkan panel detail dengan data terbaru dari store.
  useEffect(() => {
    setSelectedRow(prev => (prev ? journalEntries.find(j => j.id === prev.id) ?? null : prev));
  }, [journalEntries]);

  const jalankanAksi = async (aksi: JeStatusAction, rows: JeUiEntry[]) => {
    const target = rows.filter(r => bolehAksi(aksi, r.status));
    if (target.length === 0 || bulkBusy) return;
    if (aksi === 'reject' || aksi === 'reopen') {
      if (await rejectOrReopen(aksi, target.map(r => r.id))) setCheckedIds(new Set());
      return;
    }
    // Posting dan approve massal lewat dialog yang memperlihatkan jumlah, total, dan hasilnya. Approve satu jurnal langsung jalan.
    if (aksi === 'post' || (aksi === 'approve' && target.length > 1)) { setDialog({ aksi, rows: target }); return; }
    if (aksi === 'bulk-delete' && !window.confirm(`Delete ${target.length} journal ${target.length === 1 ? 'entry' : 'entries'}? This cannot be undone.`)) return;
    setBulkBusy(aksi);
    const sedang = aksi === 'approve' ? 'Approving…' : 'Deleting…';
    const toastId = toast.loading(sedang);
    try {
      const res = await runJeDraftAction(aksi, target.map(r => r.id), {
        onProgress: (done, total) => { if (done < total) toast.loading(`${sedang} ${done.toLocaleString('id-ID')} of ${total.toLocaleString('id-ID')}`, { id: toastId }); },
      });
      toast.dismiss(toastId);
      if (res.done.length) toast.success(`${res.done.length} journal ${res.done.length === 1 ? 'entry' : 'entries'} ${aksi === 'approve' ? 'approved' : 'deleted'}`);
      if (res.skipped.length) {
        const ringkas = res.skipped.slice(0, 3).map(f => `${f.je_number ?? f.id}: ${f.reason}`).join('\n') + (res.skipped.length > 3 ? `\n…and ${res.skipped.length - 3} more` : '');
        toast.error(`${res.skipped.length} could not be processed`, { description: ringkas, duration: 12000 });
      }
      setCheckedIds(new Set());
      if (aksi === 'bulk-delete') setSelectedRow(prev => (prev && target.some(r => r.id === prev.id) ? null : prev));
    } catch (err) {
      toast.dismiss(toastId);
      toast.error(err instanceof Error ? err.message : 'Action failed');
    } finally {
      setBulkBusy(null);
    }
  };

  const resetFilters = () => {
    setSearch(''); setStatusFilter('All'); setSourceFilter('All'); setPeriodFilter('All'); setTypeFilter('All'); setCheckedIds(new Set());
    setCurrentPage(1);
  };

  const openDetail = (row: JeUiEntry) => {
    setSelectedRow(row);
  };

  // Print daftar = semua JE yang lolos filter (bukan cuma halaman aktif), lengkap dengan baris jurnalnya.
  const printList = async (format: PrintFormat) => {
    if (filtered.length === 0) {
      toast.error('No journal entries to print.');
      return;
    }
    // Banyak jurnal: semua baris diambil sekali, bukan satu permintaan per jurnal.
    const semua = filtered.length > 20 && activeClientId
      ? new Map((await listJeDraftsWithLines(null, undefined, undefined, activeClientId)).map(d => [d.id, d.lines]))
      : null;
    const rows: JePrintRow[] = await Promise.all(filtered.map(async (je) => ({
      ...je,
      lines: (semua?.get(je.id) ?? await listJeDraftLines(je.id)).map(mapJeDraftLineToUi),
    })));
    await printReport(buildJeListReport(rows, companyName, printedBy), format);
    toast.success('File ready', { description: `${rows.length} journal entries printed.` });
  };

  const printDetail = async (row: JeUiEntry, lines: JeUiLine[], format: PrintFormat) => {
    await printReport(buildJeDetailReport(row, lines, companyName, printedBy), format);
  };
  const gandakan = async (row: JeUiEntry) => {
    try {
      const ls = (await listJeDraftLines(row.id)).sort((a, b) => a.line_no - b.line_no).map(mapJeDraftLineToUi);
      if (ls.length < 2) throw new Error('This journal has no lines to copy.');
      setSelectedRow(null); // form salinan tampil di bawah panel detail
      setDuplicate({ entry: row, lines: ls });
    } catch (e) { toast.error(e instanceof Error ? e.message : 'Unable to copy this journal'); }
  };
  const urutanTerpilih = selectedRow ? filtered.findIndex(r => r.id === selectedRow.id) : -1;
  // Pindah jurnal dari panel detail: halaman tabel ikut bergeser.
  const pindahKe = (i: number) => { setSelectedRow(filtered[i]); setCurrentPage(Math.floor(i / pageSize) + 1); };

  return (
    <div>
      <JournalEntryTabs activeTab="transaction" />

      <div className="space-y-4">
        {error && <JeErrorBanner message={error} onRetry={refresh} />}
        <JeProgress
          entries={journalEntries}
          stage={statusFilter}
          onStage={v => { setStatusFilter(prev => (prev === v ? 'All' : v)); setCheckedIds(new Set()); setCurrentPage(1); }}
        />

        {!loading && journalEntries.length === 0 ? (error ? null : <JeEmptyState />) : (<>
        {/* Table + Drawer */}
        <div className="!mt-1">
          <div className="card w-full min-w-0">
            {/* Header + filter bar -- sama dengan Purchase Transaction List: judul kiri, Reset + Print All kanan; dropdown filter kiri, kolom cari (400px) kanan */}
            <div className="flex flex-col gap-3 px-0 py-3 border-b border-border">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <h3 data-zafeb-type="section-title" className="text-2xl font-semibold tracking-tight text-neutral-900">Journal Entry Transactions</h3>
                  <p data-zafeb-type="section-description" className="text-sm text-neutral-500 mt-0.5">
                    {loading && journalEntries.length === 0
                      ? 'Loading…'
                      : filtered.length === 0
                      ? 'Showing 0 of 0 journal entries'
                      : `Showing ${(pageSafe - 1) * pageSize + 1} - ${Math.min(pageSafe * pageSize, filtered.length)} of ${filtered.length.toLocaleString('id-ID')} journal entries`}
                  </p>
                </div>
                <div className="flex items-center justify-end gap-2">
                  <button onClick={resetFilters} className="text-xs font-semibold text-neutral-700 hover:text-neutral-900 hover:underline">
                    Reset
                  </button>
                  <PrintMenu
                    onPrint={printList}
                    label="Print All"
                    align="right"
                    disabled={loading || filtered.length === 0}
                    buttonClassName={PRINT_BTN}
                  />
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <JeFilterSelect
                  value={statusFilter}
                  onChange={v => { setStatusFilter(v); setCurrentPage(1); }}
                  options={[{ value: 'All', label: 'All Status' }, { value: 'open', label: 'To approve' }, ...STATUS_ORDER.map(s => ({ value: s, label: statusLabels[s] }))]}
                />
                <JeFilterSelect
                  value={sourceFilter}
                  onChange={v => { setSourceFilter(v); setCurrentPage(1); }}
                  options={[{ value: 'All', label: 'All Sources' }, ...sourceTypes.map(s => ({ value: s, label: s }))]}
                />
                <JeFilterSelect
                  value={periodFilter}
                  onChange={v => { setPeriodFilter(v); setCurrentPage(1); }}
                  options={[{ value: 'All', label: 'All Months' }, ...periods.map(p => ({ value: p, label: p }))]}
                />
                <JeFilterSelect
                  value={typeFilter}
                  onChange={v => { setTypeFilter(v); setCurrentPage(1); }}
                  options={JE_TYPE_OPTIONS}
                />
                <div className="relative ml-auto w-full sm:w-[340px]">
                  <Search size={14} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-neutral-500" />
                  <input
                    type="text"
                    value={search}
                    onChange={ev => { setSearch(ev.target.value); setCurrentPage(1); }}
                    placeholder="Search JE number, description, or source…"
                    className="w-full text-xs border border-neutral-300 rounded-lg pl-9 pr-3 py-1.5 bg-card text-neutral-900 placeholder:text-neutral-400 focus:outline-none focus:border-neutral-700 focus:ring-2 focus:ring-neutral-300"
                  />
                </div>
              </div>
            </div>
            {checkedRows.length > 0 && (
              <div className="flex flex-wrap items-center justify-between gap-2 border-y border-neutral-300 bg-neutral-50 px-3 py-2 text-xs">
                <span className="font-semibold text-neutral-800">
                  {checkedRows.length.toLocaleString('id-ID')} selected
                  {allOnPageChecked && checkedRows.length < filtered.length && (
                    <button onClick={() => setCheckedIds(new Set(filtered.map(r => r.id)))} disabled={bulkBusy !== null} className="ml-3 text-blue-700 underline hover:text-blue-900 disabled:opacity-50">
                      Select all {filtered.length.toLocaleString('id-ID')} journal entries
                    </button>
                  )}
                </span>
                <div className="flex flex-wrap items-center gap-2">
                  <button onClick={() => setCheckedIds(new Set())} disabled={bulkBusy !== null} className="rounded-lg border border-neutral-300 bg-white px-3 py-1.5 font-semibold text-neutral-800 shadow-sm hover:border-neutral-700 disabled:opacity-50">Clear</button>
                  {checkedRows.some(r => bolehAksi('approve', r.status)) && (
                    <button onClick={() => jalankanAksi('approve', checkedRows)} disabled={bulkBusy !== null} className="inline-flex items-center gap-1.5 rounded-lg border border-neutral-300 bg-white px-3 py-1.5 font-semibold text-neutral-800 shadow-sm hover:border-neutral-700 disabled:opacity-50">
                      <CheckCircle size={13} /> {bulkBusy === 'approve' ? 'Approving…' : `Approve selected (${checkedRows.filter(r => bolehAksi('approve', r.status)).length})`}
                    </button>
                  )}
                  {checkedRows.some(r => bolehAksi('post', r.status)) && (
                    <button onClick={() => jalankanAksi('post', checkedRows)} disabled={bulkBusy !== null} className="inline-flex items-center gap-1.5 rounded-lg border border-blue-600 bg-blue-600 px-3 py-1.5 font-semibold text-white shadow-sm hover:bg-blue-700 disabled:opacity-50">
                      <Send size={13} /> {bulkBusy === 'post' ? 'Posting…' : `Post selected (${checkedRows.filter(r => bolehAksi('post', r.status)).length})`}
                    </button>
                  )}
                  {checkedRows.some(r => bolehAksi('reject', r.status)) && (
                    <button onClick={() => jalankanAksi('reject', checkedRows)} disabled={bulkBusy !== null} className="inline-flex items-center gap-1.5 rounded-lg border border-red-300 bg-white px-3 py-1.5 font-semibold text-red-700 shadow-sm hover:bg-red-50 disabled:opacity-50">
                      <Ban size={13} /> {`Reject (${checkedRows.filter(r => bolehAksi('reject', r.status)).length})`}
                    </button>
                  )}
                  {checkedRows.some(r => bolehAksi('bulk-delete', r.status)) && (
                    <button onClick={() => jalankanAksi('bulk-delete', checkedRows)} disabled={bulkBusy !== null} className="inline-flex items-center gap-1.5 rounded-lg border border-red-300 bg-white px-3 py-1.5 font-semibold text-red-700 shadow-sm hover:bg-red-50 disabled:opacity-50">
                      <Trash2 size={13} /> {bulkBusy === 'bulk-delete' ? 'Deleting…' : `Delete (${checkedRows.filter(r => bolehAksi('bulk-delete', r.status)).length})`}
                    </button>
                  )}
                </div>
              </div>
            )}
            <div className="overflow-x-auto scrollbar-thin">
              <table className="w-full min-w-[860px] select-text border-separate border-spacing-0">
                <thead>
                  <tr className="bg-neutral-300">
                    <th className="w-8 py-2 px-2 border-t border-b border-neutral-800">
                      <input type="checkbox" checked={allOnPageChecked} onChange={toggleAllOnPage} aria-label="Select all on page" className="block rounded border-neutral-400 accent-neutral-800" />
                    </th>
                    {TABLE_COLUMNS.map(col => (
                      <React.Fragment key={col.field}>
                      <th
                        key={col.field}
                        className={`py-2 px-2 ${col.align === 'right' ? 'text-right' : 'text-left'} text-xs font-bold text-black whitespace-nowrap border-t border-b border-neutral-800`}
                      >
                        <button
                          type="button"
                          onClick={() => handleSort(col.field)}
                          className={`inline-flex items-center gap-1 select-none hover:text-neutral-600 ${col.align === 'right' ? 'flex-row-reverse' : ''}`}
                        >
                          {col.label}
                          <ArrowUpDown size={11} className={sortField === col.field ? 'opacity-100' : 'opacity-50'} />
                        </button>
                      </th>
                      {col.field === 'date' && <th scope="col" className="py-2 px-2 min-w-[110px] text-center text-xs font-bold text-black whitespace-nowrap border-t border-b border-neutral-800">Journal No.</th>}
                      </React.Fragment>
                    ))}
                    <th className="text-left py-2 px-2 text-xs font-bold text-black whitespace-nowrap border-t border-b border-neutral-800">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {loading && journalEntries.length === 0 && (
                    <tr><td colSpan={TABLE_COLUMNS.length + 3} className="py-8 text-center text-xs text-neutral-500">Loading journal entries…</td></tr>
                  )}
                  {!(loading && journalEntries.length === 0) && paginated.length === 0 && (
                    <tr><td colSpan={TABLE_COLUMNS.length + 3} className="py-8 text-center text-xs text-neutral-500">No journal entries match your filters.</td></tr>
                  )}
                  {paginated.map(row => (
                    <tr
                      key={row.id}
                      onClick={() => openDetail(row)}
                      className={`cursor-pointer [&>td]:shadow-[inset_0_-1px_0_#b4b4b4] [&:hover>td]:bg-neutral-200 text-xs ${selectedRow?.id === row.id ? '[&>td]:bg-neutral-100' : ''}`}
                    >
                      <td className="py-2 px-2" onClick={ev => ev.stopPropagation()}>
                        <input type="checkbox" checked={checkedIds.has(row.id)} onChange={() => toggleChecked(row.id)} aria-label={`Select ${row.jeNumber}`} className="block rounded border-neutral-400 accent-neutral-800" />
                      </td>
                      <td className="py-2 px-2 whitespace-nowrap text-neutral-700">{formatAccountingDate(row.date)}</td>
                      <td className="py-2 px-2 whitespace-nowrap font-medium text-blue-700"><JournalVoucherValue value={row.journalVoucherNo} status={row.status} /></td>
                      <td className="py-2 px-2 whitespace-nowrap text-blue-700 font-medium">{row.jeNumber}<JeAdjBadge show={row.isAdjustment} category={row.adjustmentCategory} reversalOf={row.reversalOf} className="ml-1.5 align-middle" /></td>
                      <td className="py-2 px-2 w-full max-w-0 truncate text-neutral-700" title={row.description}>{row.description}</td>
                      <td className="py-2 px-2 whitespace-nowrap text-neutral-500">{row.sourceType}</td>
                      <td className="py-2 px-2 whitespace-nowrap text-right tabular-nums text-neutral-900">
                        {fmt(row.totalDebit)}
                        {Math.abs(row.totalDebit - row.totalCredit) > 0.01 && <span className="block text-[11px] font-semibold text-red-700">Credit {fmt(row.totalCredit)}</span>}
                      </td>
                      <td className="py-2 px-2">
                        <span className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-semibold ${statusColors[row.status] || 'bg-neutral-100 text-neutral-600 border-neutral-300'}`}>{statusLabels[row.status] || row.status}</span>
                      </td>
                      <td className="py-2 px-2 relative" onClick={ev => ev.stopPropagation()}>
                        <div className="flex items-center justify-end gap-1">
                        {/* Langkah berikutnya untuk jurnal ini cukup satu klik; pilihan lain ada di menu. */}
                        {bolehAksi('approve', row.status) && <button onClick={() => jalankanAksi('approve', [row])} disabled={bulkBusy !== null} className={ROW_BTN}>Approve</button>}
                        {bolehAksi('post', row.status) && <button onClick={() => jalankanAksi('post', [row])} disabled={bulkBusy !== null} className={ROW_BTN}>Post</button>}
                        <button onClick={() => setOpenMenuId(prev => (prev === row.id ? null : row.id))} aria-label="Actions" className="p-1 hover:bg-neutral-300 rounded">
                          <MoreHorizontal size={14} className="text-neutral-600" />
                        </button>
                        </div>
                        {openMenuId === row.id && (
                          <div className="absolute right-2 top-8 z-20 w-36 rounded-lg border border-neutral-300 bg-white py-1 shadow-lg">
                            <button onClick={() => { setOpenMenuId(null); openDetail(row); }} className="flex w-full items-center gap-2 px-2 py-1.5 text-xs text-neutral-900 hover:bg-neutral-100"><Eye size={12} /> View</button>
                            {bolehEdit(row.status) && (
                              <button onClick={() => { setOpenMenuId(null); bukaEdit(row); }} className="flex w-full items-center gap-2 px-2 py-1.5 text-xs text-neutral-800 hover:bg-neutral-100"><Pencil size={12} /> Edit</button>
                            )}
                            {roleLevel >= 3 && <button onClick={() => { setOpenMenuId(null); void gandakan(row); }} className="flex w-full items-center gap-2 px-2 py-1.5 text-xs text-neutral-800 hover:bg-neutral-100"><Copy size={12} /> Copy as new</button>}
                            {bolehAksi('reopen', row.status) && (
                              <button onClick={() => { setOpenMenuId(null); jalankanAksi('reopen', [row]); }} className="flex w-full items-center gap-2 px-2 py-1.5 text-xs text-neutral-800 hover:bg-neutral-100"><RotateCcw size={12} /> Reopen</button>
                            )}
                            {bolehAksi('reject', row.status) && (
                              <button onClick={() => { setOpenMenuId(null); jalankanAksi('reject', [row]); }} className="flex w-full items-center gap-2 px-2 py-1.5 text-xs text-red-600 hover:bg-red-50"><Ban size={12} /> Reject</button>
                            )}
                            {bolehAksi('bulk-delete', row.status) && (
                              <button onClick={() => { setOpenMenuId(null); jalankanAksi('bulk-delete', [row]); }} className="flex w-full items-center gap-2 px-2 py-1.5 text-xs text-red-600 hover:bg-red-50"><Trash2 size={12} /> Delete</button>
                            )}
                          </div>
                        )}
                      </td>
                    </tr>
                  ))}
                  {/* Baris kosong pengisi: tinggi tabel selalu = "Rows per page", supaya footer tidak bergeser (sama dengan Purchase). */}
                  {Array.from({ length: Math.max(0, pageSize - (paginated.length > 0 ? paginated.length : 1)) }).map((_, i) => (
                    <tr key={`pad-${i}`} aria-hidden="true" className="invisible text-xs">
                      <td colSpan={TABLE_COLUMNS.length + 3} className="py-2 px-2 whitespace-nowrap">
                        <span className="inline-flex items-center rounded-full border border-transparent px-2 py-0.5 text-[11px] font-medium">&nbsp;</span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <JeTablePagination
              page={pageSafe}
              pageSize={pageSize}
              total={filtered.length}
              onPageChange={setCurrentPage}
              onPageSizeChange={n => { setPageSize(n); setCurrentPage(1); }}
            />
          </div>

        </div>
        </>)}
      </div>

      {selectedRow && (
        <JeDetailPanel
          entry={selectedRow}
          status={<span className={`rounded-full border px-2 py-0.5 text-[11px] font-semibold ${statusColors[selectedRow.status]}`}>{statusLabels[selectedRow.status]}</span>}
          onClose={() => setSelectedRow(null)}
          posisi={urutanTerpilih >= 0 ? `${(urutanTerpilih + 1).toLocaleString('id-ID')} of ${filtered.length.toLocaleString('id-ID')}` : undefined}
          onPrev={urutanTerpilih > 0 ? () => pindahKe(urutanTerpilih - 1) : undefined}
          onNext={urutanTerpilih >= 0 && urutanTerpilih < filtered.length - 1 ? () => pindahKe(urutanTerpilih + 1) : undefined}
          actions={lines => (<>
            <PrintMenu onPrint={f => printDetail(selectedRow, lines, f)} label="Print" align="left" buttonClassName={PRINT_BTN} />
            {roleLevel >= 3 && <button className={PRINT_BTN} onClick={() => void gandakan(selectedRow)}><Copy size={13} /> Copy as new</button>}
            <div className="ml-auto flex items-center gap-2">
              <JeFixActions key={selectedRow.id} entry={selectedRow} />
              {bolehAksi('approve', selectedRow.status) && <button onClick={() => jalankanAksi('approve', [selectedRow])} disabled={bulkBusy !== null} className={MAIN_BTN}><CheckCircle size={13} /> Approve</button>}
              {bolehAksi('post', selectedRow.status) && <button onClick={() => jalankanAksi('post', [selectedRow])} disabled={bulkBusy !== null} className={MAIN_BTN}><Send size={13} /> Post</button>}
            </div>
          </>)}
        >
          <JeAdjToggle entry={selectedRow} onChanged={(v, cat) => setSelectedRow(prev => (prev ? { ...prev, isAdjustment: v, adjustmentCategory: v ? cat : '' } : prev))} />
        </JeDetailPanel>
      )}
      {dialog && <JeBulkDialog action={dialog.aksi} entries={dialog.rows} onClose={selesai => { setDialog(null); if (selesai) setCheckedIds(new Set()); }} />}
      {duplicate && user && <NewJournalEntryModal clientId={user.id} createdByName={printedBy || "System"} duplicate={duplicate} onClose={()=>setDuplicate(null)}/>}
      {editing && clientId && (
        <NewJournalEntryModal
          key={editing.entry.id}
          clientId={clientId}
          createdByName={printedBy || ''}
          editing={editing}
          onClose={() => setEditing(null)}
        />
      )}
    </div>
  );
}