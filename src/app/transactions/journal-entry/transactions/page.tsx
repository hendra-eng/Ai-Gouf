'use client';
import JournalVoucherValue from '@/app/transactions/components/JournalVoucherValue';
import { formatAuditTime } from '@/lib/transactionTime';
import JeEvidence from '../components/JeEvidence';

import JeFixActions, { rejectOrReopen } from '@/app/transactions/journal-entry/components/JeFixActions';
import React, { useState, useMemo, useEffect } from 'react';
import { toast } from 'sonner';
import {
  Search, ArrowUpDown, Eye, X,
  Clock, CheckCircle, Send, AlertTriangle, ShieldCheck, MoreHorizontal, Trash2, Pencil, Ban, RotateCcw,
} from 'lucide-react';
import JournalEntryTabs from '@/app/transactions/journal-entry/JournalEntryTabs';
import JeKpiTile, { type KpiTone } from '@/app/transactions/journal-entry/components/JeKpiTile';
import JeFilterSelect from '@/app/transactions/journal-entry/components/JeFilterSelect';
import JeTablePagination from '@/app/transactions/journal-entry/components/JeTablePagination';
import JeLinesTable from '@/app/transactions/journal-entry/components/JeLinesTable';
import JeAdjBadge, { JeAdjToggle, JE_TYPE_OPTIONS, matchesJeType } from '@/app/transactions/journal-entry/components/JeAdjBadge';
import { buildJeListReport, buildJeDetailReport, type JePrintRow } from '@/app/transactions/journal-entry/components/jePrintReports';
import NewJournalEntryModal from '@/app/transactions/journal-entry/components/NewJournalEntryModal';
import PrintMenu from '@/components/shared/PrintMenu';
import { printReport, type PrintFormat } from '@/lib/printExport';
import { useAuth } from '@/lib/auth';
import { useActiveClient } from '@/lib/activeClient';
import {
  useJeDrafts, useJeDraftLines, listJeDraftLines, mapJeDraftToUi, mapJeDraftLineToUi, runJeDraftAction,
  JE_ACTION_FROM, JE_ACTION_LEVEL, jeRoleLevel, canEditJe, type JeUiLine, type JeUiEntry, type JeUiStatus, type JeStatusAction,
} from '@/lib/journalEntryStore';
import { useKodeAkun } from '@/lib/accountCode';

type JEStatus = JeUiStatus;

const fmt = (n: number) => 'Rp ' + n.toLocaleString('id-ID');

// Tombol Print All -- sama dengan PRINT_BTN di Purchase Transaction.
const PRINT_BTN = 'flex items-center gap-1.5 rounded-lg border border-neutral-300 bg-white px-3 py-1.5 text-xs font-semibold text-neutral-800 shadow-sm transition-colors hover:border-neutral-700 hover:bg-neutral-50 disabled:cursor-not-allowed disabled:opacity-50';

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
  { label: 'Debit', field: 'totalDebit', align: 'right' },
  { label: 'Credit', field: 'totalCredit', align: 'right' },
  { label: 'Period', field: 'period' },
  { label: 'Created By', field: 'createdBy' },
  { label: 'Status', field: 'status' },
];

export default function JournalEntryTransactionPage() {
  useKodeAkun(); // re-render saat peta kode akun (Source Account Code) dimuat
  const { user } = useAuth();
  const clientId = user?.id ?? null;
  const { drafts: backendDrafts, loading } = useJeDrafts(clientId);
  const journalEntries = useMemo(() => backendDrafts.map(mapJeDraftToUi), [backendDrafts]);

  // Filters
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('All');
  const [sourceFilter, setSourceFilter] = useState('All');
  const [periodFilter, setPeriodFilter] = useState('All');
  const [typeFilter, setTypeFilter] = useState('All');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [sortField, setSortField] = useState('date');
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('asc'); // default: tanggal terawal -> terakhir (Jan -> Des, tgl 1 -> 31), sama dengan Sales/Purchase Transaction

  // Pagination (opsi & default sama dengan Sales Transaction)
  const [pageSize, setPageSize] = useState(10);
  const [currentPage, setCurrentPage] = useState(1);

  // Drawer
  const [selectedRow, setSelectedRow] = useState<JeUiEntry | null>(null);
  const [drawerTab, setDrawerTab] = useState<'detail' | 'lines'>('detail');
  const { lines: selectedLines } = useJeDraftLines(selectedRow?.id);
  const mappedLines = useMemo(() => selectedLines.map(mapJeDraftLineToUi), [selectedLines]);


  const { clients, activeClientId, activeClientName } = useActiveClient();
  const companyName = clients.find(c => c.id === activeClientId)?.companyName || activeClientName || undefined;
  const printedBy = user?.nama || user?.username || undefined;

  const sourceTypes = useMemo(() => Array.from(new Set(journalEntries.map(t => t.sourceType))), [journalEntries]);
  const periods = useMemo(() => Array.from(new Set(journalEntries.map(t => t.period))), [journalEntries]);

  const filtered = useMemo(() => {
    let data = [...journalEntries];
    if (search) data = data.filter(r =>
      r.jeNumber.toLowerCase().includes(search.toLowerCase()) ||
      (r.journalVoucherNo || '').toLowerCase().includes(search.toLowerCase()) ||
      r.description.toLowerCase().includes(search.toLowerCase()) ||
      r.sourceReference.toLowerCase().includes(search.toLowerCase())
    );
    if (statusFilter !== 'All') data = data.filter(r => r.status === statusFilter);
    if (sourceFilter !== 'All') data = data.filter(r => r.sourceType === sourceFilter);
    if (periodFilter !== 'All') data = data.filter(r => r.period === periodFilter);
    if (typeFilter !== 'All') data = data.filter(r => matchesJeType(r, typeFilter));
    if (dateFrom) data = data.filter(r => (r.date || '').slice(0, 10) >= dateFrom);
    if (dateTo) data = data.filter(r => (r.date || '').slice(0, 10) <= dateTo);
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
  }, [journalEntries, search, statusFilter, sourceFilter, periodFilter, typeFilter, dateFrom, dateTo, sortField, sortDir]);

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
    const kata = aksi === 'approve' ? 'Approve' : aksi === 'post' ? 'Post to the general ledger' : 'Delete';
    if (!window.confirm(`${kata} ${target.length} journal ${target.length === 1 ? 'entry' : 'entries'}?`)) return;
    setBulkBusy(aksi);
    const toastId = toast.loading(aksi === 'approve' ? 'Approving…' : aksi === 'post' ? 'Posting…' : 'Deleting…');
    try {
      const res = await runJeDraftAction(aksi, target.map(r => r.id));
      toast.dismiss(toastId);
      if (res.done.length) toast.success(`${res.done.length} journal ${res.done.length === 1 ? 'entry' : 'entries'} ${aksi === 'approve' ? 'approved' : aksi === 'post' ? 'posted' : 'deleted'}`);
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
    setSearch(''); setStatusFilter('All'); setSourceFilter('All'); setPeriodFilter('All'); setTypeFilter('All'); setDateFrom(''); setDateTo(''); setCheckedIds(new Set());
    setCurrentPage(1);
  };

  const openDetail = (row: JeUiEntry) => {
    setSelectedRow(row);
    setDrawerTab('detail');
  };

  // Print daftar = semua JE yang lolos filter (bukan cuma halaman aktif), lengkap dengan baris jurnalnya.
  const printList = async (format: PrintFormat) => {
    if (filtered.length === 0) {
      toast.error('No journal entries to print.');
      return;
    }
    const rows: JePrintRow[] = await Promise.all(filtered.map(async (je) => ({
      ...je,
      lines: (await listJeDraftLines(je.id)).map(mapJeDraftLineToUi),
    })));
    await printReport(buildJeListReport(rows, companyName, printedBy), format);
    toast.success('File ready', { description: `${rows.length} journal entries printed.` });
  };

  const printDetail = async (format: PrintFormat) => {
    if (!selectedRow) return;
    await printReport(buildJeDetailReport(selectedRow, mappedLines, companyName, printedBy), format);
  };

  // KPI: 4 kartu (count + total debit + proporsi terhadap seluruh JE) -- pola sama dengan Sales.
  const kpiTiles = useMemo(() => {
    const total = journalEntries.length;
    const by = (s: JEStatus) => journalEntries.filter(t => t.status === s);
    const sumDebit = (rows: JeUiEntry[]) => rows.reduce((acc, r) => acc + r.totalDebit, 0);
    const pctOf = (n: number) => (total > 0 ? Math.round((n / total) * 100) : 0);
    const defs: { label: string; rows: JeUiEntry[]; tone: KpiTone; icon: React.ElementType }[] = [
      { label: 'Pending', rows: by('pending'), tone: 'slate', icon: Clock },
      { label: 'Approved', rows: by('approved'), tone: 'amber', icon: ShieldCheck },
      { label: 'Posted', rows: by('posted'), tone: 'green', icon: CheckCircle },
      { label: 'Exceptions', rows: by('exception'), tone: 'sky', icon: AlertTriangle },
    ];
    return defs.map(d => ({ ...d, count: d.rows.length, amount: fmt(sumDebit(d.rows)), pct: pctOf(d.rows.length) }));
  }, [journalEntries]);

  return (
    <div>
      <JournalEntryTabs activeTab="transaction" />

      <div className="space-y-4">
        {/* KPI Cards */}
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {kpiTiles.map(k => (
            <JeKpiTile
              key={k.label}
              label={k.label}
              count={k.count}
              amount={k.amount}
              pct={k.pct}
              pctLabel="of total entries"
              tone={k.tone}
              icon={k.icon}
              active={statusFilter === k.label.toLowerCase().replace('exceptions', 'exception')}
              onClick={() => {
                const v = k.label.toLowerCase().replace('exceptions', 'exception');
                setStatusFilter(statusFilter === v ? 'All' : v); setCurrentPage(1);
              }}
            />
          ))}
        </div>

        {/* Table + Drawer */}
        <div className="flex gap-4 !mt-1">
          <div className={`card flex-1 min-w-0 transition-all ${selectedRow ? 'xl:w-auto' : 'w-full'}`}>
            {/* Header + filter bar -- sama dengan Purchase Transaction List: judul kiri, Reset + Print All kanan; dropdown filter kiri, kolom cari (400px) kanan */}
            <div className="flex flex-col gap-3 px-0 py-3 border-b border-border">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <h3 data-zafeb-type="section-title" className="text-2xl font-semibold tracking-tight text-neutral-900">Journal Entry Transactions</h3>
                  <p data-zafeb-type="section-description" className="text-sm text-neutral-500 mt-0.5">
                    {loading
                      ? 'Loading…'
                      : filtered.length === 0
                      ? 'Showing 0 of 0 journal entries'
                      : `Showing ${(pageSafe - 1) * pageSize + 1} - ${Math.min(pageSafe * pageSize, filtered.length)} of ${filtered.length} journal entries`}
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
                  options={[{ value: 'All', label: 'All Status' }, ...STATUS_ORDER.map(s => ({ value: s, label: statusLabels[s] }))]}
                />
                <JeFilterSelect
                  value={sourceFilter}
                  onChange={v => { setSourceFilter(v); setCurrentPage(1); }}
                  options={[{ value: 'All', label: 'All Sources' }, ...sourceTypes.map(s => ({ value: s, label: s }))]}
                />
                <JeFilterSelect
                  value={periodFilter}
                  onChange={v => { setPeriodFilter(v); setCurrentPage(1); }}
                  options={[{ value: 'All', label: 'All Periods' }, ...periods.map(p => ({ value: p, label: p }))]}
                />
                <JeFilterSelect
                  value={typeFilter}
                  onChange={v => { setTypeFilter(v); setCurrentPage(1); }}
                  options={JE_TYPE_OPTIONS}
                />
                <div className="flex items-center gap-1 text-xs text-neutral-500">
                  <input type="date" value={dateFrom} max={dateTo || undefined} onChange={ev => { setDateFrom(ev.target.value); setCurrentPage(1); }} aria-label="From date" className="rounded-lg border border-neutral-300 bg-card px-2 py-1.5 text-xs text-neutral-900 focus:border-neutral-700 focus:outline-none" />
                  <span>–</span>
                  <input type="date" value={dateTo} min={dateFrom || undefined} onChange={ev => { setDateTo(ev.target.value); setCurrentPage(1); }} aria-label="To date" className="rounded-lg border border-neutral-300 bg-card px-2 py-1.5 text-xs text-neutral-900 focus:border-neutral-700 focus:outline-none" />
                </div>
                <div className="relative ml-auto w-full sm:w-[400px]">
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
                <span className="font-semibold text-neutral-800">{checkedRows.length} selected</span>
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
              <table className="w-full min-w-[1100px] select-text border-separate border-spacing-0">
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
                  {loading && (
                    <tr><td colSpan={TABLE_COLUMNS.length + 3} className="py-8 text-center text-xs text-neutral-500">Loading journal entries…</td></tr>
                  )}
                  {!loading && paginated.length === 0 && (
                    <tr><td colSpan={TABLE_COLUMNS.length + 3} className="py-8 text-center text-xs text-neutral-500">No journal entries match your filters.</td></tr>
                  )}
                  {!loading && paginated.map(row => (
                    <tr
                      key={row.id}
                      onClick={() => openDetail(row)}
                      className={`cursor-pointer [&>td]:shadow-[inset_0_-1px_0_#b4b4b4] [&:hover>td]:bg-neutral-200 text-xs ${selectedRow?.id === row.id ? '[&>td]:bg-neutral-100' : ''}`}
                    >
                      <td className="py-2 px-2" onClick={ev => ev.stopPropagation()}>
                        <input type="checkbox" checked={checkedIds.has(row.id)} onChange={() => toggleChecked(row.id)} aria-label={`Select ${row.jeNumber}`} className="block rounded border-neutral-400 accent-neutral-800" />
                      </td>
                      <td className="py-2 px-2 whitespace-nowrap text-neutral-500">{row.date}</td>
                      <td className="py-2 px-2 whitespace-nowrap font-medium text-blue-700"><JournalVoucherValue value={row.journalVoucherNo} status={row.status} /></td>
                      <td className="py-2 px-2 whitespace-nowrap text-blue-700 font-medium">{row.jeNumber}<JeAdjBadge show={row.isAdjustment} category={row.adjustmentCategory} reversalOf={row.reversalOf} className="ml-1.5 align-middle" /></td>
                      <td className="py-2 px-2 max-w-[200px] truncate text-neutral-500" title={row.description}>{row.description}</td>
                      <td className="py-2 px-2 whitespace-nowrap text-neutral-500">{row.sourceType}</td>
                      <td className="py-2 px-2 whitespace-nowrap text-right">{fmt(row.totalDebit)}</td>
                      <td className="py-2 px-2 whitespace-nowrap text-right">{fmt(row.totalCredit)}</td>
                      <td className="py-2 px-2 whitespace-nowrap text-neutral-500">{row.period}</td>
                      <td className="py-2 px-2 whitespace-nowrap text-neutral-500">{row.createdBy}</td>
                      <td className="py-2 px-2">
                        <span className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-semibold ${statusColors[row.status] || 'bg-neutral-100 text-neutral-600 border-neutral-300'}`}>{statusLabels[row.status] || row.status}</span>
                      </td>
                      <td className="py-2 px-2 relative" onClick={ev => ev.stopPropagation()}>
                        <button onClick={() => setOpenMenuId(prev => (prev === row.id ? null : row.id))} aria-label="Actions" className="p-1 hover:bg-neutral-300 rounded">
                          <MoreHorizontal size={14} className="text-neutral-600" />
                        </button>
                        {openMenuId === row.id && (
                          <div className="absolute right-2 top-8 z-20 w-36 rounded-lg border border-neutral-300 bg-white py-1 shadow-lg">
                            <button onClick={() => { setOpenMenuId(null); openDetail(row); }} className="flex w-full items-center gap-2 px-2 py-1.5 text-xs text-neutral-900 hover:bg-neutral-100"><Eye size={12} /> View</button>
                            {bolehEdit(row.status) && (
                              <button onClick={() => { setOpenMenuId(null); bukaEdit(row); }} className="flex w-full items-center gap-2 px-2 py-1.5 text-xs text-neutral-800 hover:bg-neutral-100"><Pencil size={12} /> Edit</button>
                            )}
                            {bolehAksi('approve', row.status) && (
                              <button onClick={() => { setOpenMenuId(null); jalankanAksi('approve', [row]); }} className="flex w-full items-center gap-2 px-2 py-1.5 text-xs text-neutral-800 hover:bg-neutral-100"><CheckCircle size={12} /> Approve</button>
                            )}
                            {bolehAksi('post', row.status) && (
                              <button onClick={() => { setOpenMenuId(null); jalankanAksi('post', [row]); }} className="flex w-full items-center gap-2 px-2 py-1.5 text-xs text-neutral-800 hover:bg-neutral-100"><Send size={12} /> Post</button>
                            )}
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
                  {Array.from({ length: Math.max(0, pageSize - (!loading && paginated.length > 0 ? paginated.length : 1)) }).map((_, i) => (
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

          {/* Detail Drawer */}
          {selectedRow && (
            <div className="w-80 flex-shrink-0 card p-4 space-y-3 self-start sticky top-4">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <span className="text-sm font-bold text-neutral-900">{selectedRow.jeNumber}</span>
                  <JeAdjBadge show={selectedRow.isAdjustment} category={selectedRow.adjustmentCategory} reversalOf={selectedRow.reversalOf} />
                  <span className={`text-[11px] px-2 py-0.5 rounded-full font-medium ${statusColors[selectedRow.status]}`}>{statusLabels[selectedRow.status]}</span>
                </div>
                <button onClick={() => setSelectedRow(null)} aria-label="Close" className="p-1 hover:bg-muted rounded"><X size={14} /></button>
              </div>
              <p className="text-xs text-neutral-500">{selectedRow.description}</p>
              <p className="text-xs text-neutral-500">{selectedRow.date}</p>

              <div className="flex gap-1 border-b border-border pb-2">
                {([
                  { key: 'detail', label: 'Detail' },
                  { key: 'lines', label: 'Journal Lines' },
                ] as const).map(dt => (
                  <button key={dt.key} onClick={() => setDrawerTab(dt.key)} className={`flex-1 py-1 text-[11px] font-medium rounded transition-colors ${drawerTab === dt.key ? 'bg-blue-600 text-white' : 'text-neutral-500 hover:text-neutral-900'}`}>{dt.label}</button>
                ))}
              </div>

              {drawerTab === 'detail' && (
                <div className="space-y-2 text-xs">
                  <div className="flex justify-between gap-3"><span className="text-neutral-500">Journal No.</span><JournalVoucherValue value={selectedRow.journalVoucherNo} status={selectedRow.status} /></div>
                  {[
                    ['Source', selectedRow.sourceType],
                    ['Source Ref', selectedRow.sourceReference || '—'],
                    ['Period', selectedRow.period],
                    ['Posting Date', selectedRow.postingDate || '—'],
                    ['Currency', selectedRow.currency],
                    ['Created By', selectedRow.createdBy],
                    ['Reviewed By', selectedRow.reviewedBy || '—'],
                    ['Approved By', selectedRow.approvedBy || '—'],
                    ['Created Date', formatAuditTime(selectedRow.createdAt)],
                    ['Last Updated', formatAuditTime(selectedRow.updatedAt)],
                  ].map(([k, v]) => (
                    <div key={k} className="flex justify-between gap-3">
                      <span className="text-neutral-500">{k}</span>
                      <span className="font-medium text-neutral-900 text-right break-words">{v}</span>
                    </div>
                  ))}
                  <div className="border-t border-border pt-2 space-y-1.5">
                    <div className="flex justify-between">
                      <span className="text-neutral-500">Total Debit</span>
                      <span>{fmt(selectedRow.totalDebit)}</span>
                    </div>
                    <div className="flex justify-between font-semibold text-neutral-900">
                      <span className="text-neutral-500">Total Credit</span>
                      <span>{fmt(selectedRow.totalCredit)}</span>
                    </div>
                  </div>
                  {selectedRow.notes && (
                    <div className="bg-neutral-100 border border-neutral-300 rounded-lg px-3 py-2">
                      <p className="text-xs text-neutral-700">{selectedRow.notes}</p>
                    </div>
                  )}
                  <JeAdjToggle entry={selectedRow} onChanged={(v, cat) => setSelectedRow(prev => (prev ? { ...prev, isAdjustment: v, adjustmentCategory: v ? cat : '' } : prev))} />
                </div>
              )}

              {drawerTab === 'lines' && (
                <div className="text-xs">
                  <JeLinesTable lines={mappedLines} />
                </div>
              )}

              {roleLevel >= 3 && <button className="w-full rounded-lg border px-3 py-2 text-xs font-semibold" onClick={async()=>{try{const ls=(await listJeDraftLines(selectedRow.id)).sort((a,b)=>a.line_no-b.line_no).map(mapJeDraftLineToUi);if(ls.length<2) throw new Error('No journal lines to duplicate');setDuplicate({entry:selectedRow,lines:ls});}catch(e){toast.error(e instanceof Error?e.message:'Unable to duplicate')}}}>Duplicate as new draft</button>}
              <JeEvidence key={selectedRow.id} id={selectedRow.id} />
                <JeFixActions key={selectedRow.id} entry={selectedRow} />
              <PrintMenu onPrint={printDetail} label="Print" align="left" className="pt-2 border-t border-border" />
            </div>
          )}
        </div>
      </div>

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