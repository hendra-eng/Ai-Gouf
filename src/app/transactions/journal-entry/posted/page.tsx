'use client';
import { GREEN } from '@/lib/buttonStyles';
import ZafebSelect from '@/components/shared/ZafebSelect';
import JeDetailPanel from '../components/JeDetailPanel';
import { formatAuditTime } from '@/lib/transactionTime';

import React, { useEffect, useMemo, useRef, useState } from 'react';
import { toast } from 'sonner';
import {
  Search, ArrowUpDown, MoreHorizontal, Eye, Copy, Download, Printer, ChevronLeft, ChevronRight, ChevronDown, Check,
  FileText, FileSpreadsheet, BookOpen, CalendarDays, Clock, ShieldCheck,
} from 'lucide-react';
import JournalEntryTabs from '@/app/transactions/journal-entry/JournalEntryTabs';
import { salesFont } from '@/app/transactions/sales/components/salesFont';
import JePostedKpiTile from '@/app/transactions/journal-entry/components/JePostedKpiTile';
import JeAdjBadge, { JeReversalButton, JE_TYPE_OPTIONS, matchesJeType } from '@/app/transactions/journal-entry/components/JeAdjBadge';
import JePostedPanel, { jeIconBadge } from '@/app/transactions/journal-entry/components/JePostedPanel';
import { buildJeListReport, buildJeDetailReport, type JePrintRow } from '@/app/transactions/journal-entry/components/jePrintReports';
import { printReport, type PrintFormat } from '@/lib/printExport';
import { useAuth } from '@/lib/auth';
import { useActiveClient } from '@/lib/activeClient';
import {
  useJeDrafts, useJeActivityLogs, listJeDraftLines, listJeDraftsWithLines,
  mapJeDraftToUi, mapJeDraftLineToUi, type JeUiEntry,
} from '@/lib/journalEntryStore';
import { useKodeAkun } from '@/lib/accountCode';

const fmt = (n: number) => 'Rp ' + n.toLocaleString('id-ID');

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
/** "02 Jan 2024" -- nama bulan Inggris, tidak bergantung locale browser (sama dengan Sales). */
function fmtDate(iso: string | null | undefined): string {
  if (!iso) return '-';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '-';
  return `${String(d.getDate()).padStart(2, '0')} ${MONTHS[d.getMonth()]} ${d.getFullYear()}`;
}
/** Waktu server -> tanggal di zona waktu pengguna (YYYY-MM-DD). */
const tglLokal = (iso?: string | null) => { const d = new Date(iso || ''); return Number.isNaN(d.getTime()) ? '' : d.toLocaleDateString('en-CA'); };
const todayLocal = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
};

// Gaya tombol netral -- sama dengan ACTION_BTN_* di Sales > Posted.
const ACTION_BTN_BASE = 'inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold shadow-sm transition-colors disabled:cursor-not-allowed disabled:opacity-50';
const ACTION_BTN_SECONDARY = `${ACTION_BTN_BASE} border border-neutral-300 bg-white text-neutral-800 hover:border-neutral-700 hover:bg-neutral-50`;
const ACTION_BTN_PRIMARY = `${ACTION_BTN_BASE} border border-[#0F7D4E] bg-[#0F7D4E] text-white hover:bg-[#0B653E]`;
const NAV_BTN = 'flex h-8 w-8 items-center justify-center rounded-lg border border-border bg-card text-slate-600 hover:bg-slate-100 disabled:opacity-40 disabled:cursor-not-allowed disabled:hover:bg-card';

// Pill bergaris + titik berwarna -- sama dengan Pill di Sales > Posted.
const POSTED_PILL = { pill: 'bg-teal-100 text-teal-800 border-teal-300', dot: 'bg-teal-600' };
function PostedPill({ label }: { label: string }) {
  return (
    <span className={`inline-flex items-center gap-1.5 text-[11px] px-2 py-0.5 rounded-full font-medium border ${POSTED_PILL.pill}`}>
      <span className={`h-1.5 w-1.5 rounded-full ${POSTED_PILL.dot}`} />{label}
    </span>
  );
}

// Dropdown filter kustom -- sama persis dengan FilterSelect di Sales > Posted:
// selalu terbuka ke bawah, bisa di-scroll, hover/terpilih abu netral.
interface FilterOption { value: string; label: string }

function FilterSelect({ value, onChange, options }: {
  value: string;
  onChange: (v: string) => void;
  options: FilterOption[];
}) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState('');
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false); };
    document.addEventListener('mousedown', onDown);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onDown);
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);

  const current = options.find(o => o.value === value) ?? options[0];
  const searchable = options.length > 10;
  const needle = q.trim().toLowerCase();
  const shown = needle ? options.filter(o => o.label.toLowerCase().includes(needle)) : options;

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        onClick={() => { setOpen(v => !v); setQ(''); }}
        aria-haspopup="listbox"
        aria-expanded={open}
        className={`flex items-center gap-2 text-xs border rounded-[6px] px-3 py-1.5 bg-card text-neutral-900 transition-colors ${open ? 'border-neutral-700 ring-2 ring-neutral-300' : 'border-neutral-300 hover:border-neutral-500 hover:bg-neutral-50'}`}
      >
        <span className="truncate max-w-[170px]">{current?.label}</span>
        <ChevronDown size={14} className={`shrink-0 text-neutral-500 transition-transform ${open ? 'rotate-180' : ''}`} />
      </button>
      {open && (
        <div className="absolute left-0 top-full z-30 mt-1 w-max min-w-full max-w-[320px] rounded-[6px] border border-neutral-300 bg-white shadow-xl">
          {searchable && (
            <div className="border-b border-border p-2">
              <input
                autoFocus
                value={q}
                onChange={e => setQ(e.target.value)}
                placeholder="Search…"
                className="w-full rounded-md border border-neutral-300 px-2 py-1.5 text-xs focus:outline-none focus:border-neutral-700 focus:ring-2 focus:ring-neutral-300"
              />
            </div>
          )}
          <ul role="listbox" className="max-h-72 overflow-y-auto py-1">
            {shown.length === 0 && <li className="px-4 py-2 text-sm text-neutral-500">No results</li>}
            {shown.map(o => {
              const selected = o.value === value;
              return (
                <li key={o.value} role="option" aria-selected={selected}>
                  <button
                    type="button"
                    onClick={() => { onChange(o.value); setOpen(false); }}
                    className={`flex w-full items-center justify-between gap-3 px-4 py-2 text-left text-sm transition-colors hover:bg-neutral-300 hover:text-neutral-900 ${selected ? 'bg-neutral-200 font-semibold text-neutral-900' : 'text-neutral-700'}`}
                  >
                    <span className="truncate">{o.label}</span>
                    {selected && <Check size={14} className="shrink-0" />}
                  </button>
                </li>
              );
            })}
          </ul>
        </div>
      )}
    </div>
  );
}

function buildPageItems(current: number, total: number): (number | '…')[] {
  if (total <= 7) return Array.from({ length: total }, (_, i) => i + 1);
  const pages = new Set<number>([1, total, current - 1, current, current + 1]);
  if (current <= 3) { pages.add(2); pages.add(3); pages.add(4); }
  if (current >= total - 2) { pages.add(total - 1); pages.add(total - 2); pages.add(total - 3); }
  const sorted = Array.from(pages).filter(n => n >= 1 && n <= total).sort((a, b) => a - b);
  const items: (number | '…')[] = [];
  sorted.forEach((n, i) => {
    if (i > 0 && n - sorted[i - 1] > 1) items.push('…');
    items.push(n);
  });
  return items;
}

const TABLE_COLUMNS: { label: string; field: string; align?: 'right' }[] = [
  { label: 'Posting Date', field: 'postingDate' },
  { label: 'Journal No.', field: 'journalVoucherNo' },
  { label: 'JE Number', field: 'jeNumber' },
  { label: 'Description', field: 'description' },
  { label: 'Source', field: 'sourceType' },
  { label: 'Amount', field: 'totalDebit', align: 'right' },
  { label: 'Approved By', field: 'approvedBy' },
];

export default function JournalEntryPostedPage() {
  useKodeAkun(); // re-render saat peta kode akun (Source Account Code) dimuat
  const { user } = useAuth();
  const clientId = user?.id ?? null;
  const { clients, activeClientId, activeClientName } = useActiveClient();
  const companyName = clients.find(c => c.id === activeClientId)?.companyName || activeClientName || undefined;
  const printedBy = user?.nama || user?.username || undefined;

  // Semua JE (bukan hanya posted) supaya KPI bisa menghitung proporsi terhadap seluruh JE.
  const { drafts: backendDrafts, allDrafts, loading, error, refresh } = useJeDrafts(clientId);
  const { logs: activityLogs } = useJeActivityLogs(clientId);
  const allEntries = useMemo(() => backendDrafts.map(mapJeDraftToUi), [backendDrafts]);
  const postedEntries = useMemo(() => allEntries.filter(e => e.status === 'posted'), [allEntries]);

  // nomor jurnal asal -> nomor jurnal pembaliknya
  const reversedBy = useMemo(() => new Map(allDrafts.map(mapJeDraftToUi).filter(e => e.reversalOf && e.status !== 'rejected').map(e => [e.reversalOf as string, e.jeNumber])), [allDrafts]);

  // Filters
  const [search, setSearch] = useState('');
  // Tautan dari halaman lain (Equity, Liabilities) membawa nomor jurnal di ?search=.
  useEffect(() => { const s = new URLSearchParams(window.location.search).get('search'); if (s) setSearch(s); }, []);
  const [periodFilter, setPeriodFilter] = useState('all');
  const [sourceFilter, setSourceFilter] = useState('all');
  const [typeFilter, setTypeFilter] = useState('All');
  const [sortField, setSortField] = useState('postingDate');
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc');

  // Selection / detail
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [selectedRows, setSelectedRows] = useState<Set<string>>(new Set());
  const [openMenuId, setOpenMenuId] = useState<string | null>(null);
  const [showAllActivity, setShowAllActivity] = useState(false);

  const [currentPage, setCurrentPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);

  const periods = useMemo(() => Array.from(new Set([...postedEntries].sort((a, b) => (a.date || '').localeCompare(b.date || '')).map(t => t.period))), [postedEntries]);
  const sourceTypes = useMemo(() => Array.from(new Set(postedEntries.map(t => t.sourceType))), [postedEntries]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    const data = postedEntries.filter(r => {
      if (q && !(r.jeNumber.toLowerCase().includes(q) || (r.journalVoucherNo ?? '').toLowerCase().includes(q) || r.description.toLowerCase().includes(q) || r.sourceReference.toLowerCase().includes(q))) return false;
      if (periodFilter !== 'all' && r.period !== periodFilter) return false;
      if (sourceFilter !== 'all' && r.sourceType !== sourceFilter) return false;
      if (!matchesJeType(r, typeFilter)) return false;
      return true;
    });
    data.sort((a, b) => {
      const av = ((a as unknown as Record<string, unknown>)[sortField] ?? '') as string | number;
      const bv = ((b as unknown as Record<string, unknown>)[sortField] ?? '') as string | number;
      if (av < bv) return sortDir === 'asc' ? -1 : 1;
      if (av > bv) return sortDir === 'asc' ? 1 : -1;
      return 0;
    });
    return data;
  }, [postedEntries, search, periodFilter, sourceFilter, typeFilter, sortField, sortDir]);

  const totalPages = Math.max(1, Math.ceil(filtered.length / pageSize));
  const pageSafe = Math.min(currentPage, totalPages);
  const paginated = filtered.slice((pageSafe - 1) * pageSize, pageSafe * pageSize);
  const selected = filtered.find(r => r.id === selectedId) || null;
  const urutan = selected ? filtered.findIndex(r => r.id === selected.id) : -1;
  const pindahKe = (i: number) => { setSelectedId(filtered[i].id); setCurrentPage(Math.floor(i / pageSize) + 1); };

  // KPI
  const totalPosted = postedEntries.length;
  const totalDebit = postedEntries.reduce((s, r) => s + r.totalDebit, 0);
  const allDebit = allEntries.reduce((s, r) => s + r.totalDebit, 0);
  const today = todayLocal();
  const postedToday = postedEntries.filter(r => tglLokal(r.postedAt) === today).length;
  const pctOf = (n: number, d: number) => (d > 0 ? (n / d) * 100 : 0);

  const goToPage = (p: number) => setCurrentPage(Math.min(Math.max(1, p), totalPages));

  const handleSort = (field: string) => {
    if (sortField === field) setSortDir(d => d === 'asc' ? 'desc' : 'asc');
    else { setSortField(field); setSortDir('desc'); }
    setCurrentPage(1);
  };

  const resetFilters = () => {
    setSearch(''); setPeriodFilter('all'); setSourceFilter('all'); setTypeFilter('all');
    setCurrentPage(1);
  };

  const toggleRow = (id: string) => {
    setSelectedRows(prev => {
      const next = new Set(prev);
      next.has(id) ? next.delete(id) : next.add(id);
      return next;
    });
  };
  const allOnPageSelected = paginated.length > 0 && paginated.every(r => selectedRows.has(r.id));
  const toggleSelectAllOnPage = () => {
    setSelectedRows(prev => {
      const next = new Set(prev);
      if (allOnPageSelected) paginated.forEach(r => next.delete(r.id));
      else paginated.forEach(r => next.add(r.id));
      return next;
    });
  };

  const openDetail = (row: JeUiEntry) => {
    setSelectedId(row.id);
    setOpenMenuId(null);
  };

  const copyNumber = (no: string) => {
    navigator.clipboard?.writeText(no);
    toast.success('JE number copied', { description: no });
    setOpenMenuId(null);
  };

  // Export / cetak daftar: format General Journal (1 baris per journal line), memakai builder yang sama dengan tab JE Transaction.
  const exportEntries = async (entries: JeUiEntry[], format: PrintFormat, label: string) => {
    if (entries.length === 0) {
      toast.error('No data to export');
      return;
    }
    try {
      // Banyak jurnal: semua baris diambil sekali, bukan satu permintaan per jurnal.
      const semua = entries.length > 20 && activeClientId
        ? new Map((await listJeDraftsWithLines(null, undefined, 'posted', activeClientId)).map(d => [d.id, d.lines]))
        : null;
      const rows: JePrintRow[] = await Promise.all(entries.map(async (je) => ({
        ...je,
        lines: (semua?.get(je.id) ?? await listJeDraftLines(je.id)).map(mapJeDraftLineToUi),
      })));
      await printReport(buildJeListReport(rows, companyName, printedBy), format);
      toast.success('Export successful', { description: `${label}: ${rows.length} entries` });
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to generate file.');
    }
  };
  const exportSelected = () => exportEntries(postedEntries.filter(r => selectedRows.has(r.id)), 'csv', 'Selected entries');

  const printEntry = async (row: JeUiEntry, lines?: ReturnType<typeof mapJeDraftLineToUi>[]) => {
    try {
      const l = lines ?? (await listJeDraftLines(row.id)).map(mapJeDraftLineToUi);
      await printReport(buildJeDetailReport(row, l, companyName, printedBy), 'pdf');
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to generate file.');
    }
    setOpenMenuId(null);
  };

  const recentActivity = showAllActivity ? activityLogs : activityLogs.slice(0, 5);

  const actionBar = (
    <div className="flex flex-wrap items-center justify-end gap-2">
      <button onClick={() => exportEntries(filtered, 'excel', 'All data (filtered)')} className={`${ACTION_BTN_SECONDARY} ${GREEN}`}>
        <FileSpreadsheet size={13} /> Export Excel
      </button>
      <button onClick={() => exportEntries(filtered, 'pdf', 'All data (filtered)')} className={ACTION_BTN_SECONDARY}>
        <Printer size={13} /> Print List
      </button>
      {selectedRows.size > 0 && (
        <button onClick={exportSelected} className={ACTION_BTN_PRIMARY}>
          <Download size={13} /> Export Selected ({selectedRows.size})
        </button>
      )}
    </div>
  );

  return (
    <div>
      <JournalEntryTabs activeTab="posted" />

      <div className={`${salesFont.className} space-y-4`}>
        {error && (
          <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-2.5 text-xs text-red-700 flex items-center justify-between">
            <span>{error}</span>
            <button onClick={refresh} className="underline font-medium">Retry</button>
          </div>
        )}

        {/* KPI Cards -- desain sama dengan Sales > Posted */}
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
          <JePostedKpiTile label="Total Posted" value={totalPosted.toLocaleString('id-ID')} pct={pctOf(totalPosted, allEntries.length)} pctLabel="of all entries" icon={FileText} />
          <JePostedKpiTile label="Posted Value" value={fmt(totalDebit)} pct={pctOf(totalDebit, allDebit)} pctLabel="of all entry value" icon={BookOpen} />
          <JePostedKpiTile label="Posted Today" value={postedToday.toLocaleString('id-ID')} pct={pctOf(postedToday, totalPosted)} pctLabel="of total posted" icon={CalendarDays} />
        </div>

        {/* Table + Drawer */}
        <div className="flex flex-col gap-4 items-start !mt-1">
          <div className="card w-full flex-1 min-w-0">
            {/* Header + filter bar -- sama dengan Journal Entry Transactions / Purchase: judul kiri, Reset kanan; filter kiri, kolom cari (400px) kanan */}
            <div className="flex flex-col gap-3 px-0 py-3 border-b border-border">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <h3 data-zafeb-type="section-title" className="text-2xl font-semibold tracking-tight text-neutral-900">Posted Journal Entries</h3>
                  <p data-zafeb-type="section-description" className="text-sm text-neutral-500 mt-0.5">
                    {loading
                      ? 'Loading…'
                      : filtered.length === 0
                      ? 'Showing 0 of 0 journal entries'
                      : `Showing ${(pageSafe - 1) * pageSize + 1} - ${Math.min(pageSafe * pageSize, filtered.length)} of ${filtered.length} journal entries`}
                  </p>
                </div>
                <div className="flex items-center justify-end gap-2">
                  <button onClick={resetFilters} className="text-xs font-semibold text-neutral-700 hover:text-neutral-900 hover:underline">Reset</button>
                  {actionBar}
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <FilterSelect
                  value={periodFilter}
                  onChange={v => { setPeriodFilter(v); setCurrentPage(1); }}
                  options={[{ value: 'all', label: 'All Months' }, ...periods.map(p => ({ value: p, label: p }))]}
                />
                <FilterSelect
                  value={sourceFilter}
                  onChange={v => { setSourceFilter(v); setCurrentPage(1); }}
                  options={[{ value: 'all', label: 'All Sources' }, ...sourceTypes.map(s => ({ value: s, label: s }))]}
                />
                <FilterSelect
                  value={typeFilter}
                  onChange={v => { setTypeFilter(v); setCurrentPage(1); }}
                  options={JE_TYPE_OPTIONS}
                />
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
            <div className="overflow-x-auto scrollbar-thin">
              <table className="w-full min-w-[900px] select-text border-separate border-spacing-0">
                <thead>
                  <tr className="bg-neutral-300">
                    <th className="py-2 px-3 w-8 leading-none border-t border-b border-neutral-800">
                      <input type="checkbox" checked={allOnPageSelected} onChange={toggleSelectAllOnPage} className="block rounded border-neutral-400 accent-primary" />
                    </th>
                    {TABLE_COLUMNS.map(col => (
                      <th
                        key={col.field}
                        className={`py-2 px-2 ${col.align === 'right' ? 'text-right' : 'text-left'} text-xs font-bold text-black whitespace-nowrap border-t border-b border-neutral-800`}
                      >
                        <button
                          type="button"
                          onClick={() => handleSort(col.field)}
                          className={`inline-flex items-center gap-1 select-none hover:text-neutral-700 ${col.align === 'right' ? 'flex-row-reverse' : ''}`}
                        >
                          {col.label}
                          <ArrowUpDown size={11} className={sortField === col.field ? 'opacity-100' : 'opacity-50'} />
                        </button>
                      </th>
                    ))}
                    <th className="text-left py-2 px-2 text-xs font-bold text-black whitespace-nowrap border-t border-b border-neutral-800">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {loading && allEntries.length === 0 && (
                    <tr><td colSpan={TABLE_COLUMNS.length + 2} className="py-2 px-2 text-center text-xs text-neutral-500">Loading posted journal entries…</td></tr>
                  )}
                  {!(loading && allEntries.length === 0) && paginated.length === 0 && (
                    <tr>
                      <td colSpan={TABLE_COLUMNS.length + 2} className="py-2 px-2 text-center text-xs text-neutral-500"><span className="inline-flex items-center gap-1.5 rounded-full border border-transparent px-2 py-0.5 text-xs">No posted journal entries match your filters.</span></td>
                    </tr>
                  )}
                  {paginated.map(row => (
                    <tr
                      key={row.id}
                      className={`cursor-pointer [&>td]:shadow-[inset_0_-1px_0_#b4b4b4] [&:hover>td]:bg-neutral-200 text-xs ${selectedId === row.id ? '[&>td]:bg-neutral-100' : ''}`}
                      onClick={() => openDetail(row)}
                    >
                      <td className="py-2 px-3" onClick={ev => ev.stopPropagation()}>
                        <input type="checkbox" checked={selectedRows.has(row.id)} onChange={() => toggleRow(row.id)} className="rounded border-neutral-400 accent-primary" />
                      </td>
                      <td className="py-2 px-2 whitespace-nowrap text-neutral-900">{fmtDate(row.postingDate)}</td>
                      <td className="py-2 px-2 whitespace-nowrap text-blue-700">{row.journalVoucherNo || '—'}</td>
                      <td className="py-2 px-2 whitespace-nowrap font-medium text-[#0F7D4E]">{row.jeNumber}<JeAdjBadge show={row.isAdjustment} category={row.adjustmentCategory} reversalOf={row.reversalOf} className="ml-1.5 align-middle" />{reversedBy.has(row.jeNumber) && <span title={`Reversed by ${reversedBy.get(row.jeNumber)}`} className="ml-1.5 rounded border border-neutral-400 bg-neutral-100 px-1.5 py-px text-[10px] font-bold text-neutral-700">REVERSED</span>}</td>
                      <td className="py-2 px-2 w-full max-w-0 truncate text-neutral-700" title={row.description}>{row.description}</td>
                      <td className="py-2 px-2 whitespace-nowrap text-neutral-600">{row.sourceType}</td>
                      <td className="py-2 px-2 text-right tabular-nums whitespace-nowrap">{fmt(row.totalDebit)}</td>
                      <td className="py-2 px-2 whitespace-nowrap text-neutral-900">{row.approvedBy || '—'}</td>
                      <td className="py-2 px-2" onClick={ev => ev.stopPropagation()}>
                        <div className="relative flex items-center gap-1">
                          <button onClick={() => openDetail(row)} className="text-xs font-semibold text-neutral-800 hover:text-neutral-900 hover:underline">View</button>
                          <button onClick={() => setOpenMenuId(prev => (prev === row.id ? null : row.id))} className="p-1 hover:bg-neutral-300 rounded transition-colors">
                            <MoreHorizontal size={13} className="text-neutral-600" />
                          </button>
                          {openMenuId === row.id && (
                            <>
                              <div className="fixed inset-0 z-10" onClick={() => setOpenMenuId(null)} />
                              <div className="absolute right-0 top-full mt-1 z-20 min-w-[180px] rounded-lg border border-neutral-300 bg-white shadow-lg py-1">
                                <button onClick={() => openDetail(row)} className="w-full flex items-center gap-2 px-3 py-1.5 text-xs text-neutral-900 hover:bg-neutral-100 text-left">
                                  <Eye size={12} /> View Detail
                                </button>
                                <button onClick={() => copyNumber(row.jeNumber)} className="w-full flex items-center gap-2 px-3 py-1.5 text-xs text-neutral-900 hover:bg-neutral-100 text-left">
                                  <Copy size={12} /> Copy JE Number
                                </button>
                                <button onClick={() => printEntry(row)} className="w-full flex items-center gap-2 px-3 py-1.5 text-xs text-neutral-900 hover:bg-neutral-100 text-left">
                                  <Download size={12} /> Download PDF
                                </button>
                              </div>
                            </>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="px-0 py-3 border-t border-border flex flex-wrap items-center justify-between gap-3 text-xs text-neutral-500">
              <div className="flex items-center gap-3">
                <label className="flex items-center gap-2">
                  <span>Rows per page</span>
                  <ZafebSelect value={pageSize} onChange={ev => { setPageSize(Number(ev.target.value)); setCurrentPage(1); }} className="border border-neutral-300 rounded-lg px-2 py-1.5 text-xs font-medium text-neutral-900 bg-card focus:outline-none focus:border-neutral-700 focus:ring-2 focus:ring-neutral-300">
                    <option value={5}>5</option>
                    <option value={10}>10</option>
                    <option value={25}>25</option>
                    <option value={50}>50</option>
                  </ZafebSelect>
                </label>
                <span className="hidden sm:inline text-slate-300">|</span>
                <span>
                  <span className="font-semibold text-neutral-900">
                    {filtered.length === 0 ? 0 : (pageSafe - 1) * pageSize + 1}–{Math.min(pageSafe * pageSize, filtered.length)}
                  </span>{' '}
                  of <span className="font-semibold text-neutral-900">{filtered.length}</span> journal entries
                </span>
              </div>
              <div className="flex items-center gap-1">
                <button onClick={() => goToPage(pageSafe - 1)} disabled={pageSafe <= 1} aria-label="Previous page" className={NAV_BTN}><ChevronLeft size={16} /></button>
                {buildPageItems(pageSafe, totalPages).map((p, idx) =>
                  p === '…' ? (
                    <span key={`gap-${idx}`} className="flex h-8 w-6 items-center justify-center text-slate-400">…</span>
                  ) : (
                    <button key={p} onClick={() => goToPage(p)} aria-current={p === pageSafe ? 'page' : undefined} className={`h-8 min-w-[2rem] rounded-lg px-2 text-sm transition-colors ${p === pageSafe ? 'bg-[#0F7D4E] font-semibold text-white shadow-sm' : 'text-neutral-600 hover:bg-neutral-100'}`}>{p}</button>
                  )
                )}
                <button onClick={() => goToPage(pageSafe + 1)} disabled={pageSafe >= totalPages} aria-label="Next page" className={NAV_BTN}><ChevronRight size={16} /></button>
              </div>
            </div>
          </div>

        </div>

        {selected && (
          <JeDetailPanel
            entry={selected}
            status={<PostedPill label={reversedBy.has(selected.jeNumber) ? 'Posted, reversed' : 'Posted'} />}
            onClose={() => setSelectedId(null)}
            posisi={urutan >= 0 ? `${(urutan + 1).toLocaleString('id-ID')} of ${filtered.length.toLocaleString('id-ID')}` : undefined}
            onPrev={urutan > 0 ? () => pindahKe(urutan - 1) : undefined}
            onNext={urutan >= 0 && urutan < filtered.length - 1 ? () => pindahKe(urutan + 1) : undefined}
            actions={lines => (<>
              <button disabled={!lines.length} onClick={() => printEntry(selected, lines)} className={ACTION_BTN_SECONDARY}><Printer size={13} /> Print</button>
              <button onClick={() => copyNumber(selected.jeNumber)} className={ACTION_BTN_SECONDARY}><Copy size={13} /> Copy number</button>
            </>)}
          >
            <div className="rounded-lg border border-neutral-200 p-3">
              <p className="mb-2 text-xs font-semibold text-neutral-900">Correct this journal</p>
              {selected.autoReverse ? <p className="text-xs text-neutral-600">Auto-reversal scheduled. Check Automation &amp; Controls.</p> : <JeReversalButton key={selected.id} entry={selected} all={allDrafts.map(mapJeDraftToUi)} onCreated={() => refresh()} />}
            </div>
          </JeDetailPanel>
        )}

        {/* Bottom Section -- panel sama dengan panel bawah Sales > Posted */}
        <div className="grid grid-cols-1 items-start gap-4">
          <JePostedPanel
            title="Recent Activity"
            leading={jeIconBadge(<Clock size={17} />)}
            action={activityLogs.length > 5 ? (
              <button onClick={() => setShowAllActivity(v => !v)} className="text-xs font-semibold text-neutral-700 hover:text-neutral-900 hover:underline">
                {showAllActivity ? 'Show Less' : 'View All'}
              </button>
            ) : undefined}
          >
            <div className="space-y-2">
              {recentActivity.length === 0 && (
                <p className="py-6 text-center text-xs text-neutral-500">No journal activity yet.</p>
              )}
              {recentActivity.map(a => (
                <div key={a.id} className="flex items-start gap-3 rounded-xl border border-neutral-200 bg-neutral-50 p-2.5">
                  <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-neutral-100 text-neutral-700 ring-1 ring-neutral-200">
                    {a.performed_by === 'System' ? <ShieldCheck size={15} /> : <FileText size={15} />}
                  </div>
                  <div className="min-w-0 w-full flex-1">
                    <p className="text-xs font-semibold text-neutral-900">{a.description}</p>
                    <div className="mt-0.5 flex flex-wrap items-center gap-x-2 text-[11px] text-neutral-500">
                      <span>{formatAuditTime(a.created_at)}</span>
                      {a.je_number && <span className="font-semibold text-[#0F7D4E]">{a.je_number}</span>}
                      <span>{a.performed_by}</span>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </JePostedPanel>

        </div>
      </div>
    </div>
  );
}