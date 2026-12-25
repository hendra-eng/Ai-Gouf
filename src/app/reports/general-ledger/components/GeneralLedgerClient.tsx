'use client';

import ZafebSelect from '@/components/shared/ZafebSelect';
import React, { useEffect, useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import {
  ArrowLeft, BookOpen, Check, ChevronDown, ChevronRight, ChevronsDownUp, ChevronsUpDown,
  Download, FileSpreadsheet, FileText, Filter, Loader2, RotateCcw, Search, X,
  Layers, Receipt, ArrowDownToLine, ArrowUpFromLine,
} from 'lucide-react';
import { salesFont } from '@/app/transactions/sales/components/salesFont';
import { KpiSectionLabel, PurchaseKpiTile } from '@/app/transactions/purchase/components/PurchaseKpiTile';
import { rupiah } from '@/lib/receivablesPayablesStore';
import { useActiveClient } from '@/lib/activeClient';
import { useAuth } from '@/lib/auth';
import { useClientCoa } from '@/lib/coaStore';
import {
  fetchGeneralLedger, type GeneralLedger, type GlAccount, type GlInclude, type GlLine, type GlMonth,
} from '@/lib/generalLedgerStore';
import { buildGlDetailReport } from '@/lib/glDetailExport';
import { printReport, type PrintFormat, type PrintReport, type PrintRow, type PrintRowStyle } from '@/lib/printExport';
import { buildGlByAccountReport, buildGlByAccountWorkingExcel } from '@/lib/glByAccountExport';
import { downloadBlob } from '@/app/transactions/components/exportTemplates/exportExcelShared';
import { kodeAkun, useKodeAkun } from '@/lib/accountCode';

// Reports > General Ledger. Data baru diambil setelah user menekan "Apply"
// (filter wajib dulu). Data dikelompokkan per akun; akun yang punya transaksi
// bisa di-expand untuk melihat rinciannya. Download PDF/CSV/XLSX memakai
// helper bersama src/lib/printExport.ts (jsPDF + autotable, exceljs).

export type PeriodId = 'this_month' | 'last_month' | 'this_quarter' | 'last_quarter' | 'this_year' | 'last_year' | 'custom';

export const PERIODS: { id: PeriodId; label: string }[] = [
  { id: 'this_month', label: 'This Month' },
  { id: 'last_month', label: 'Last Month' },
  { id: 'this_quarter', label: 'This Quarter' },
  { id: 'last_quarter', label: 'Last Quarter' },
  { id: 'this_year', label: 'This Year' },
  { id: 'last_year', label: 'Last Year' },
  { id: 'custom', label: 'Custom' },
];

const INCLUDE_OPTIONS: { id: GlInclude; label: string }[] = [
  { id: 'with_activity', label: 'Accounts with transactions' },
  { id: 'non_zero', label: 'Accounts with balance or transactions' },
  { id: 'all', label: 'All accounts' },
  { id: 'selected', label: 'Selected accounts' },
];

function isoDate(d: Date): string {
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${d.getFullYear()}-${m}-${day}`;
}

export function rangeFor(period: PeriodId, today = new Date()): { start: string; end: string } | null {
  const y = today.getFullYear();
  const m = today.getMonth();
  const q = Math.floor(m / 3);
  switch (period) {
    case 'this_month': return { start: isoDate(new Date(y, m, 1)), end: isoDate(new Date(y, m + 1, 0)) };
    case 'last_month': return { start: isoDate(new Date(y, m - 1, 1)), end: isoDate(new Date(y, m, 0)) };
    case 'this_quarter': return { start: isoDate(new Date(y, q * 3, 1)), end: isoDate(new Date(y, q * 3 + 3, 0)) };
    case 'last_quarter': return { start: isoDate(new Date(y, q * 3 - 3, 1)), end: isoDate(new Date(y, q * 3, 0)) };
    case 'this_year': return { start: `${y}-01-01`, end: `${y}-12-31` };
    case 'last_year': return { start: `${y - 1}-01-01`, end: `${y - 1}-12-31` };
    default: return null;
  }
}

/** Transaksi asal 1 baris buku besar. Fixed Assets & Inventory tidak punya halaman detail per jurnal. */
const SOURCE_MODULE: Record<string, string> = { je: 'journal-entry', sales: 'sales', purchase: 'purchase', cash_bank: 'bank-cash', other: 'other' };
function sourceHref(l: { journal_id?: string | null; number: string }): string | null {
  const [kind, id] = (l.journal_id ?? '').split(':');
  const module = SOURCE_MODULE[kind.replace(/_rv$/, '')];
  return module && id && l.number ? `/transactions/workbench?${new URLSearchParams({ module, id, q: l.number })}` : null;
}

export const fmtNumber = (n: number) => Math.abs(n).toLocaleString('id-ID', { minimumFractionDigits: 0, maximumFractionDigits: 2 });

function fmtAmount(n: number): string {
  return n ? fmtNumber(n) : '–';
}

/** Saldo bertanda (debit - kredit) -> "1.000.000 Dr" / "250.000 Cr". */
function fmtBalance(n: number): string {
  if (Math.abs(n) < 0.005) return '0';
  return `${fmtNumber(n)} ${n > 0 ? 'Dr' : 'Cr'}`;
}

export function fmtDate(iso: string): string {
  const [y, m, d] = iso.split('-').map(Number);
  return new Date(y, m - 1, d).toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' });
}

function fmtMonth(ym: string): string {
  const [y, m] = ym.split('-').map(Number);
  return new Date(y, m - 1, 1).toLocaleDateString('en-GB', { month: 'short', year: 'numeric' });
}

// Rule saldo (lihat backend general_ledger_v1.py):
// - akun posisi keuangan (kepala 1-3) dilaporkan PER BULAN -> tiap bulan ditutup baris saldo akhir bulan;
// - akun PNL (kepala 4-9) terakumulasi sejak awal tahun / bulan pertama klien -> kalau periode
//   melewati pergantian tahun, ada pemisah "tahun buku baru" (saldo mulai dari 0).
type DetailRow =
  | { kind: 'line'; line: GlLine }
  | { kind: 'month'; month: GlMonth }
  | { kind: 'year'; year: string };

function detailRows(a: GlAccount): DetailRow[] {
  const rows: DetailRow[] = [];
  if (a.balance_basis === 'cumulative' && a.monthly.length > 0) {
    const perMonth = new Map<string, GlLine[]>();
    a.lines.forEach(l => {
      const k = l.date.slice(0, 7);
      perMonth.set(k, [...(perMonth.get(k) ?? []), l]);
    });
    a.monthly.forEach(m => {
      (perMonth.get(m.month) ?? []).forEach(line => rows.push({ kind: 'line', line }));
      rows.push({ kind: 'month', month: m });
    });
    return rows;
  }
  a.lines.forEach(line => {
    if (line.year_reset) rows.push({ kind: 'year', year: line.date.slice(0, 4) });
    rows.push({ kind: 'line', line });
  });
  return rows;
}

function openingLabel(a: GlAccount): string {
  return a.balance_basis === 'ytd' && a.accumulated_from
    ? `Opening Balance (YTD since ${fmtDate(a.accumulated_from)})`
    : 'Opening Balance';
}

const POSTED_STATUS = new Set(['posted', 'reversed']);
export const isUnposted = (status?: string) => !!status && !POSTED_STATUS.has(status);
export const statusText = (status?: string) => (status ? status.replace(/_/g, ' ').replace(/^\w/, c => c.toUpperCase()) : '');

/** Status transaksi sumber: posted = netral, belum posted (draft/pending/approved) = amber. */
export function StatusBadge({ status }: { status?: string }) {
  if (!status) return <span className="text-neutral-400">–</span>;
  return (
    <span className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide ${isUnposted(status) ? 'border-amber-400 bg-amber-50 text-amber-800' : 'border-neutral-300 bg-neutral-100 text-neutral-700'}`}>
      {statusText(status)}
    </span>
  );
}

// Chip klasifikasi akun: monokrom (sama dengan chip/pill netral di Purchase & Sales).
const CLASS_CHIP = 'rounded-full border border-neutral-300 bg-neutral-100 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-neutral-700';

// ── Export ───────────────────────────────────────────────────────────

function buildPrintReport(gl: GeneralLedger, companyName: string, printedBy?: string): PrintReport {
  const rows: PrintRow[] = [];
  const rowStyles: (PrintRowStyle | undefined)[] = [];
  const push = (row: PrintRow, style?: PrintRowStyle) => { rows.push(row); rowStyles.push(style); };

  gl.accounts.forEach(a => {
    push({ date: `${kodeAkun(a.account_code)} — ${a.account_name}` }, 'section');
    push({ description: openingLabel(a), balance: a.opening_balance });
    detailRows(a).forEach(r => {
      if (r.kind === 'line') {
        const l = r.line;
        push({
          date: l.date, source: l.source, voucher: l.journal_voucher_no || '', number: l.number, status: statusText(l.status), description: l.description,
          debit: l.debit || null, credit: l.credit || null, balance: l.balance,
          cost_center: l.cost_center || '', branch: l.branch || '', project: l.project || '', department: l.department || '',
        });
      } else if (r.kind === 'month') {
        push({ description: `Balance end of ${fmtMonth(r.month.month)}`, debit: r.month.debit, credit: r.month.credit, balance: r.month.closing_balance }, 'total');
      } else {
        push({ description: `Fiscal year ${r.year} — P&L balance starts from 0` }, 'section');
      }
    });
    push({ description: `Total ${kodeAkun(a.account_code)}`, debit: a.total_debit, credit: a.total_credit, balance: a.closing_balance }, 'total');
  });

  const include = INCLUDE_OPTIONS.find(o => o.id === gl.filter.include)?.label ?? gl.filter.include;
  return {
    title: 'General Ledger',
    excelGlLayout: true,
    fileBase: `General-Ledger-${gl.filter.start_date}_to_${gl.filter.end_date}`,
    companyName,
    subtitle: `Period ${fmtDate(gl.filter.start_date)} – ${fmtDate(gl.filter.end_date)} · ${include} · ${gl.filter.status_filter === "posted" ? "Actual (posted only)" : "Working (includes unposted)"} · Balance: positive = Debit, negative = Credit · P&L accounts (4-9) accumulated year-to-date, balance sheet accounts (1-3) per month`,
    orientation: 'landscape',
    printedBy,
    table: {
      columns: [
        { key: 'date', header: 'Date', width: 14 },
        { key: 'source', header: 'Source', width: 14 },
        { key: 'voucher', header: 'Journal No.', width: 26 },
        { key: 'number', header: 'Ref No.', width: 22 },
        { key: 'status', header: 'Status', width: 12 },
        { key: 'description', header: 'Description', width: 48 },
        { key: 'debit', header: 'Debit', type: 'money', width: 18 },
        { key: 'credit', header: 'Credit', type: 'money', width: 18 },
        { key: 'balance', header: 'Balance', type: 'money', width: 20 },
        // Segment tambahan: hanya di Excel/CSV, PDF tetap kolom default.
        { key: 'cost_center', header: 'Cost Center', width: 18, excelOnly: true },
        { key: 'branch', header: 'Branch', width: 16, excelOnly: true },
        { key: 'project', header: 'Project', width: 22, excelOnly: true },
        { key: 'department', header: 'Department', width: 18, excelOnly: true },
      ],
      rows,
      rowStyles,
      totals: { description: 'GRAND TOTAL', debit: gl.totals.debit, credit: gl.totals.credit },
    },
  };
}

export const inputClass = 'w-full rounded-lg border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900 shadow-sm transition-colors focus:outline-none focus:border-neutral-700 focus:ring-2 focus:ring-neutral-300';

// ── Dropdown monokrom (pengganti <select> bawaan browser yang sorotnya biru) ──

export function NeutralSelect<T extends string>({ value, onChange, options }: {
  value: T; onChange: (v: T) => void; options: { id: T; label: string }[];
}) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false); };
    document.addEventListener('mousedown', close);
    document.addEventListener('keydown', esc);
    return () => { document.removeEventListener('mousedown', close); document.removeEventListener('keydown', esc); };
  }, [open]);
  const current = options.find(o => o.id === value);
  return (
    <div className="relative" ref={ref}>
      <button
        type="button"
        aria-haspopup="listbox"
        aria-expanded={open}
        onClick={() => setOpen(o => !o)}
        className={`${inputClass} flex items-center justify-between gap-2 text-left hover:border-neutral-700`}
      >
        <span className="truncate">{current?.label ?? ''}</span>
        <ChevronDown size={16} className={`shrink-0 text-neutral-500 transition-transform ${open ? 'rotate-180' : ''}`} />
      </button>
      {open && (
        <div role="listbox" className="absolute left-0 z-30 mt-1 w-full min-w-max overflow-hidden rounded-lg border border-neutral-300 bg-white py-1 shadow-lg">
          {options.map(o => {
            const active = o.id === value;
            return (
              <button
                key={o.id}
                type="button"
                role="option"
                aria-selected={active}
                onClick={() => { onChange(o.id); setOpen(false); }}
                className={`flex w-full items-center justify-between gap-3 px-3 py-2 text-left text-sm transition-colors hover:bg-neutral-200 hover:text-neutral-900 ${active ? 'bg-neutral-100 font-semibold text-neutral-900' : 'font-medium text-neutral-700'}`}
              >
                {o.label}
                {active && <Check size={14} className="shrink-0 text-neutral-800" />}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}

// ── Account picker (Include Account = Selected accounts) ─────────────

function AccountPicker({ clientId, value, onChange }: {
  clientId: string | null;
  value: string[];
  onChange: (codes: string[]) => void;
}) {
  useKodeAkun(); // re-render saat peta kode akun (Source Account Code) dimuat
  const { accounts, loading } = useClientCoa(clientId);
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener('mousedown', close);
    return () => document.removeEventListener('mousedown', close);
  }, [open]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    const list = q ? accounts.filter(a => a.acc_no.toLowerCase().includes(q) || kodeAkun(a.acc_no).toLowerCase().includes(q) || a.account_name.toLowerCase().includes(q)) : accounts;
    return list.slice(0, 300);
  }, [accounts, query]);

  const nameOf = (code: string) => accounts.find(a => a.acc_no === code)?.account_name ?? '';
  const toggle = (code: string) => onChange(value.includes(code) ? value.filter(c => c !== code) : [...value, code]);

  return (
    <div className="relative" ref={ref}>
      <button
        type="button"
        onClick={() => setOpen(o => !o)}
        className="w-full min-h-[42px] flex items-center flex-wrap gap-1.5 text-left bg-white border border-neutral-300 rounded-lg pl-3 pr-9 py-1.5 text-sm focus:outline-none focus:ring-2 focus:ring-neutral-300 focus:border-neutral-700"
      >
        {value.length === 0 && <span className="text-neutral-500 py-1">Choose accounts…</span>}
        {value.map(code => (
          <span key={code} className="inline-flex items-center gap-1 rounded-md bg-neutral-100 px-2 py-0.5 text-xs font-medium text-neutral-800 ring-1 ring-neutral-300">
            {kodeAkun(code)}
            <span
              role="button"
              tabIndex={0}
              aria-label={`Remove ${kodeAkun(code)}`}
              onClick={e => { e.stopPropagation(); toggle(code); }}
              onKeyDown={e => { if (e.key === 'Enter') { e.stopPropagation(); toggle(code); } }}
              className="hover:text-neutral-900"
            >
              <X size={12} />
            </span>
          </span>
        ))}
        <ChevronDown size={16} className="absolute right-3 top-3 text-neutral-500 pointer-events-none" />
      </button>

      {open && (
        <div data-zafeb-dropdown-panel="" className="absolute z-30 mt-1 w-full min-w-[22rem] bg-white border border-neutral-300 rounded-[10px] shadow-lg overflow-hidden">
          <div className="p-2 border-b border-neutral-300">
            <div className="relative">
              <Search size={14} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-neutral-500" />
              <input
                autoFocus
                value={query}
                onChange={e => setQuery(e.target.value)}
                placeholder="Search code or name"
                className="w-full pl-8 pr-2 py-2 text-sm border border-neutral-300 rounded-md focus:outline-none focus:ring-2 focus:ring-neutral-300"
              />
            </div>
          </div>
          <div className="max-h-72 overflow-y-auto scrollbar-thin py-1">
            {loading && <p className="px-3 py-3 text-sm text-neutral-500">Loading accounts…</p>}
            {!loading && filtered.length === 0 && <p className="px-3 py-3 text-sm text-neutral-500">No accounts found.</p>}
            {filtered.map(a => {
              const checked = value.includes(a.acc_no);
              return (
                <button
                  key={a.id}
                  type="button"
                  data-zafeb-dropdown-option="" data-selected={checked} onClick={() => toggle(a.acc_no)}
                  className={`w-full flex items-center gap-2.5 px-3 py-2 text-sm text-left hover:bg-neutral-50 ${checked ? 'bg-neutral-100' : ''}`}
                >
                  <span className={`w-4 h-4 rounded border flex items-center justify-center flex-shrink-0 ${checked ? 'bg-neutral-800 border-neutral-800' : 'border-neutral-300'}`}>
                    {checked && <Check size={12} className="text-white" />}
                  </span>
                  <span className="font-mono text-xs text-neutral-500 w-24 flex-shrink-0">{kodeAkun(a.acc_no)}</span>
                  <span className="truncate text-neutral-900">{a.account_name}</span>
                </button>
              );
            })}
          </div>
          {value.length > 0 && (
            <div className="flex items-center justify-between px-3 py-2 border-t border-neutral-300 text-xs">
              <span className="text-neutral-500 truncate" title={value.map(c => `${c} ${nameOf(c)}`).join(', ')}>{value.length} selected</span>
              <button type="button" onClick={() => onChange([])} className="text-neutral-800 font-medium hover:underline">Clear</button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

// ── Account group ────────────────────────────────────────────────────

function AccountGroup({ account, expanded, onToggle }: { account: GlAccount; expanded: boolean; onToggle: () => void }) {
  const hasLines = account.line_count > 0;
  return (
    <div className="overflow-hidden rounded-[10px] border border-neutral-300 bg-white shadow-sm transition-colors duration-200 hover:border-neutral-500">
      <button
        type="button"
        onClick={hasLines ? onToggle : undefined}
        disabled={!hasLines}
        aria-expanded={hasLines ? expanded : undefined}
        className={`w-full grid grid-cols-[1.25rem_minmax(0,1fr)] lg:grid-cols-[1.25rem_minmax(0,1fr)_9rem_9rem_9rem_10rem] items-center gap-x-4 gap-y-2 px-4 py-3.5 text-left ${
          hasLines ? 'hover:bg-neutral-50 cursor-pointer' : 'cursor-default'
        } ${expanded ? 'bg-neutral-50 border-b border-neutral-300' : ''}`}
      >
        <span className="text-neutral-500">
          {hasLines ? (expanded ? <ChevronDown size={18} /> : <ChevronRight size={18} />) : null}
        </span>
        <span className="min-w-0 flex items-center gap-2.5 flex-wrap">
          <span className="font-mono text-sm font-semibold text-neutral-900">{kodeAkun(account.account_code)}</span>
          <span className="text-sm font-semibold text-neutral-900 truncate">{account.account_name}</span>
          {account.classification && <span className={CLASS_CHIP}>{account.classification}</span>}
          <span className="text-xs text-neutral-500">
            {hasLines ? `${account.line_count} transaction${account.line_count > 1 ? 's' : ''}` : 'No transactions'}
            {' · '}
            {account.balance_basis === 'ytd' && account.accumulated_from
              ? `YTD since ${fmtDate(account.accumulated_from)}`
              : 'Monthly balance'}
          </span>
        </span>
        <Figure label="Opening" value={fmtBalance(account.opening_balance)} />
        <Figure label="Debit" value={fmtAmount(account.total_debit)} />
        <Figure label="Credit" value={fmtAmount(account.total_credit)} />
        <Figure label="Closing" value={fmtBalance(account.closing_balance)} strong />
      </button>

      {expanded && hasLines && (
        <div className="overflow-x-auto scrollbar-thin">
          <table className="w-full text-xs min-w-[960px]">
            <thead>
              <tr className="bg-neutral-300 text-xs uppercase tracking-wide text-black">
                <th className="text-left font-bold border-t border-b border-neutral-800 px-4 py-2.5 w-32">Date</th>
                <th className="text-left font-bold border-t border-b border-neutral-800 px-3 py-2.5 w-32">Source</th>
                <th className="text-left font-bold border-t border-b border-neutral-800 px-3 py-2.5 w-48">Ref No.</th>
                <th className="text-center font-bold border-t border-b border-neutral-800 px-3 py-2.5 whitespace-nowrap">Journal No.</th>
                <th className="text-left font-bold border-t border-b border-neutral-800 px-3 py-2.5 w-28">Status</th>
                <th className="text-left font-bold border-t border-b border-neutral-800 px-3 py-2.5">Description</th>
                <th className="text-right font-bold border-t border-b border-neutral-800 px-3 py-2.5 w-36">Debit</th>
                <th className="text-right font-bold border-t border-b border-neutral-800 px-3 py-2.5 w-36">Credit</th>
                <th className="text-right font-bold border-t border-b border-neutral-800 px-4 py-2.5 w-40">Balance</th>
              </tr>
            </thead>
            <tbody>
              <tr className="border-t border-neutral-200 bg-neutral-50">
                <td className="px-4 py-2 text-neutral-500" colSpan={8}><span className="italic">{openingLabel(account)}</span></td>
                <td className="px-4 py-2 text-right tabular-nums font-medium">{fmtBalance(account.opening_balance)}</td>
              </tr>
              {detailRows(account).map((r, i) => {
                if (r.kind === 'month') {
                  return (
                    <tr key={`m-${r.month.month}`} className="border-t border-neutral-300 bg-neutral-100 text-xs">
                      <td className="px-4 py-2 font-semibold text-neutral-900" colSpan={6}>Balance end of {fmtMonth(r.month.month)}</td>
                      <td className="px-3 py-2 text-right tabular-nums text-neutral-900">{fmtAmount(r.month.debit)}</td>
                      <td className="px-3 py-2 text-right tabular-nums text-neutral-900">{fmtAmount(r.month.credit)}</td>
                      <td className="px-4 py-2 text-right tabular-nums font-semibold text-neutral-900">{fmtBalance(r.month.closing_balance)}</td>
                    </tr>
                  );
                }
                if (r.kind === 'year') {
                  return (
                    <tr key={`y-${r.year}`} className="border-t border-neutral-300 bg-neutral-200">
                      <td className="px-4 py-2 text-xs font-semibold text-neutral-800" colSpan={9}>
                        Fiscal year {r.year} — P&amp;L balance starts from 0
                      </td>
                    </tr>
                  );
                }
                const l = r.line;
                return (
                  <tr key={`${l.number}-${i}`} className="border-t border-neutral-200 transition-colors hover:bg-neutral-50">
                    <td className="px-4 py-2 whitespace-nowrap text-neutral-900">{fmtDate(l.date)}</td>
                    <td className="px-3 py-2 whitespace-nowrap text-neutral-500">{l.source}</td>
                    <td className="px-3 py-2 whitespace-nowrap font-mono text-xs text-neutral-900">{sourceHref(l) ? <Link href={sourceHref(l)!} title="Open the transaction" className="underline-offset-2 hover:text-primary hover:underline">{l.number}</Link> : l.number || '–'}</td>
                    <td className="px-3 py-2 whitespace-nowrap font-medium text-blue-700">{l.journal_voucher_no || ''}</td>
                    <td className="px-3 py-2 whitespace-nowrap"><StatusBadge status={l.status} /></td>
                    <td className="px-3 py-2 text-neutral-900">{l.description || '–'}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{fmtAmount(l.debit)}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{fmtAmount(l.credit)}</td>
                    <td className="px-4 py-2 text-right tabular-nums text-neutral-900">{fmtBalance(l.balance)}</td>
                  </tr>
                );
              })}
              <tr className="border-t-2 border-neutral-800 bg-neutral-50 font-semibold">
                <td className="px-4 py-2.5 text-neutral-900" colSpan={6}>Closing Balance</td>
                <td className="px-3 py-2.5 text-right tabular-nums">{fmtAmount(account.total_debit)}</td>
                <td className="px-3 py-2.5 text-right tabular-nums">{fmtAmount(account.total_credit)}</td>
                <td className="px-4 py-2.5 text-right tabular-nums text-neutral-900">{fmtBalance(account.closing_balance)}</td>
              </tr>
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function Figure({ label, value, strong }: { label: string; value: string; strong?: boolean }) {
  return (
    <span className="col-start-2 lg:col-start-auto flex lg:block items-baseline justify-between lg:text-right">
      <span className="block text-[11px] font-semibold uppercase tracking-wide text-neutral-500">{label}</span>
      <span className={`block tabular-nums text-sm ${strong ? 'font-semibold text-neutral-900' : 'font-medium text-neutral-800'}`}>{value}</span>
    </span>
  );
}

// ── Page ─────────────────────────────────────────────────────────────

export default function GeneralLedgerClient() {
  useKodeAkun(); // re-render saat peta kode akun (Source Account Code) dimuat
  const { clients, activeClientId, activeClientName, hydrated } = useActiveClient();
  const { user } = useAuth();

  const initial = rangeFor('this_month')!;
  const [period, setPeriod] = useState<PeriodId>('this_month');
  const [startDate, setStartDate] = useState(initial.start);
  const [endDate, setEndDate] = useState(initial.end);
  const [include, setInclude] = useState<GlInclude>('with_activity');
  const [statusFilter,setStatusFilter]=useState<"all"|"posted">("posted");
  const [accountCodes, setAccountCodes] = useState<string[]>([]);

  const [data, setData] = useState<GeneralLedger | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  const [search, setSearch] = useState('');
  const [downloadOpen, setDownloadOpen] = useState(false);
  const [downloading, setDownloading] = useState<PrintFormat | 'gl-detail' | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const downloadRef = useRef<HTMLDivElement>(null);

  const companyName = activeClientName ?? clients.find(c => c.id === activeClientId)?.companyName ?? '';

  // Ganti klien -> hasil lama tidak berlaku lagi (filter harus di-apply ulang).
  useEffect(() => {
    abortRef.current?.abort();
    setData(null);
    setError(null);
    setAccountCodes([]);
    setExpanded(new Set());
  }, [activeClientId]);

  useEffect(() => () => abortRef.current?.abort(), []);

  useEffect(() => {
    if (!downloadOpen) return;
    const close = (e: MouseEvent) => { if (downloadRef.current && !downloadRef.current.contains(e.target as Node)) setDownloadOpen(false); };
    document.addEventListener('mousedown', close);
    return () => document.removeEventListener('mousedown', close);
  }, [downloadOpen]);

  const changePeriod = (p: PeriodId) => {
    setPeriod(p);
    const r = rangeFor(p);
    if (r) { setStartDate(r.start); setEndDate(r.end); }
  };

  const validation = !activeClientId
    ? 'Select a company first.'
    : !startDate || !endDate
      ? 'Start date and end date are required.'
      : startDate > endDate
        ? 'Start date must be on or before end date.'
        : include === 'selected' && accountCodes.length === 0
          ? 'Choose at least one account.'
          : null;

  const runQuery = async (q: { startDate: string; endDate: string; include: GlInclude; accountCodes: string[]; statusFilter?: "all"|"posted" }, expand: string[] = []) => {
    if (!activeClientId) return;
    abortRef.current?.abort();
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    setLoading(true);
    setError(null);
    try {
      const gl = await fetchGeneralLedger({ managementClientId: activeClientId, statusFilter, ...q }, ctrl.signal);
      setData(gl);
      setExpanded(new Set(expand));
      setSearch('');
    } catch (e) {
      if ((e as Error).name === 'AbortError') return;
      setError(e instanceof Error ? e.message : 'Failed to load general ledger');
      setData(null);
    } finally {
      if (abortRef.current === ctrl) setLoading(false);
    }
  };

  const apply = () => {
    if (validation) return;
    runQuery({ startDate, endDate, include, accountCodes });
  };

  // Dari Financial Statements (drill-down): /reports/general-ledger?account=X&start=..&end=..
  //   -> filter diisi (akun terpilih) & langsung dijalankan sekali begitu klien aktif siap.
  // Dari halaman Reports: /reports/general-ledger?start=..&end=.. (tanpa account)
  //   -> hanya periode yang diisi, akun mengikuti filter default.
  const searchParams = useSearchParams();
  const drillDone = useRef(false);
  useEffect(() => {
    if (drillDone.current || !hydrated || !activeClientId) return;
    const acc = searchParams.get('account');
    const mode = searchParams.get('status_filter') === 'all' ? 'all' : 'posted';
    const s = searchParams.get('start');
    const e = searchParams.get('end');
    if (!s || !e || !/^\d{4}-\d{2}-\d{2}$/.test(s) || !/^\d{4}-\d{2}-\d{2}$/.test(e) || s > e) return;
    drillDone.current = true;
    setPeriod('custom');
    setStatusFilter(mode);
    setStartDate(s);
    setEndDate(e);
    if (acc) {
      setInclude('selected');
      setAccountCodes([acc]);
      runQuery({ startDate: s, endDate: e, include: 'selected', accountCodes: [acc], statusFilter:mode }, [acc]);
    } else {
      runQuery({ startDate: s, endDate: e, include, accountCodes,statusFilter:mode });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- dijalankan sekali per kunjungan drill-down
  }, [hydrated, activeClientId, searchParams]);

  const reset = () => {
    abortRef.current?.abort();
    setLoading(false);
    changePeriod('this_month');
    setInclude('with_activity');
    setStatusFilter('posted');
    setAccountCodes([]);
    setData(null);
    setError(null);
  };

  const visibleAccounts = useMemo(() => {
    if (!data) return [];
    const q = search.trim().toLowerCase();
    if (!q) return data.accounts;
    return data.accounts.filter(a => a.account_code.toLowerCase().includes(q) || kodeAkun(a.account_code).toLowerCase().includes(q) || a.account_name.toLowerCase().includes(q));
  }, [data, search]);

  const expandable = visibleAccounts.filter(a => a.line_count > 0);
  const allExpanded = expandable.length > 0 && expandable.every(a => expanded.has(a.account_code));

  const toggle = (code: string) => setExpanded(prev => {
    const next = new Set(prev);
    if (next.has(code)) next.delete(code); else next.add(code);
    return next;
  });

  const download = async (format: PrintFormat | 'gl-detail') => {
    if (!data) return;
    setDownloadOpen(false);
    setDownloading(format);
    try {
      if (format === 'gl-detail') {
        const f = data.filter;
        if (!f.management_client_id || f.management_client_id !== activeClientId) throw new Error('Select the company and apply the filters again.');
        const detail = await fetchGeneralLedger({
          managementClientId: f.management_client_id, startDate: f.start_date, endDate: f.end_date,
          include: f.include, accountCodes: f.account_codes, statusFilter: f.status_filter, detail: true,
        });
        await printReport(buildGlDetailReport(detail, companyName, user?.nama || user?.username), 'excel');
      } else if (format === 'excel') {
        // Both scopes use the applied GL snapshot (including selected-account filters).
        // Both Excel scopes share the compact design without changing the Financial Statement workbook.
        const report = buildGlByAccountReport(data, companyName, user?.nama || user?.username, kodeAkun);
        if (data.filter.status_filter === 'all') {
          const blob = await buildGlByAccountWorkingExcel(data, report);
          const company = companyName.replace(/[\\/:*?"<>|]+/g, ' ').replace(/\s+/g, '_') || 'Company';
          downloadBlob(blob, `GL_${company}_${data.filter.start_date}_to_${data.filter.end_date}.xlsx`);
        } else {
          await printReport(report, 'excel');
        }
      } else if (format === 'pdf') {
        // Same data and design as the "GL by Account" Excel, rendered as PDF.
        await printReport(buildGlByAccountReport(data, companyName, user?.nama || user?.username, kodeAkun), 'pdf');
      } else {
        await printReport(buildPrintReport(data, companyName, user?.nama || user?.username), format);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to download the Excel file.');
    } finally {
      setDownloading(null);
    }
  };

  const withLines = data ? data.accounts.filter(a => a.line_count > 0).length : 0;
  const unpostedLines = data ? data.accounts.reduce((s, a) => s + a.lines.filter(l => isUnposted(l.status)).length, 0) : 0;
  const balanced = data ? Math.abs(data.totals.debit - data.totals.credit) < 0.005 : true;

  return (
    <div className={`${salesFont.className} px-6 py-5 lg:px-8 xl:px-10 max-w-screen-2xl mx-auto space-y-5 fade-in`}>
      {/* Header */}
      <div data-zafeb-header="true" className="flex flex-col sm:flex-row sm:items-end sm:justify-between gap-3">
        <div>
          <Link href="/reports" className="mb-2 inline-flex items-center gap-1.5 text-sm font-medium text-neutral-500 transition-colors hover:text-neutral-900">
            <ArrowLeft size={15} /> Reports
          </Link>
          <h1 data-zafeb-type="page-title" className="flex items-center gap-3 text-2xl font-semibold tracking-tight text-neutral-900">
            <span className="flex h-10 w-10 items-center justify-center rounded-[10px] bg-neutral-100 ring-1 ring-neutral-200">
              <BookOpen size={22} className="text-neutral-700" />
            </span>
            General Ledger
          </h1>
          <p data-zafeb-type="page-description" className="mt-1 text-sm font-medium text-neutral-500">
            Account-level postings with opening, running, and closing balances{companyName ? ` · ${companyName}` : ''}.
          </p>
        </div>

        <div className="relative" ref={downloadRef}>
          <button
            type="button"
            onClick={() => setDownloadOpen(o => !o)}
            disabled={!data || data.accounts.length === 0 || downloading !== null}
            className="inline-flex items-center gap-2 rounded-lg border border-neutral-800 bg-neutral-800 px-4 py-2 text-sm font-semibold text-white shadow-sm transition-colors hover:bg-neutral-700 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {downloading ? <Loader2 size={16} className="animate-spin" /> : <Download size={16} />}
            Download <ChevronDown size={15} />
          </button>
          {downloadOpen && (
            <div className="absolute right-0 z-30 mt-1 w-48 rounded-lg border border-neutral-300 bg-white py-1 shadow-lg">
              {([
                ['pdf', 'PDF', FileText, 'text-neutral-600'],
                ['csv', 'CSV', FileText, 'text-neutral-600'],
                ['excel', 'GL by Account', FileSpreadsheet, 'text-neutral-600'],
                ['gl-detail', 'GL Detail', FileSpreadsheet, 'text-neutral-600'],
              ] as const).map(([fmt, label, Icon, color]) => (
                <button
                  key={label}
                  type="button"
                  onClick={() => download(fmt)}
                  className="w-full flex items-center gap-2.5 px-3.5 py-2 text-sm font-medium text-neutral-900 transition-colors hover:bg-neutral-200"
                >
                  <Icon size={16} className={color} /> {label}
                </button>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Filter */}
      <form
        onSubmit={e => { e.preventDefault(); apply(); }}
        className="panel-top-line relative space-y-4 rounded-[10px] border border-neutral-300 bg-white p-5 pt-6 shadow-sm"
      >
        <KpiSectionLabel><Filter size={14} className="text-neutral-700" /> Filters</KpiSectionLabel>
        <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-[12rem_11rem_11rem_minmax(0,1fr)] gap-4">
          <label className="block">
            <span className="block text-xs font-semibold text-neutral-500 uppercase tracking-wide mb-1.5">Period</span>
            <NeutralSelect value={period} onChange={changePeriod} options={PERIODS} />
          </label>
          <label className="block">
            <span className="block text-xs font-semibold text-neutral-500 uppercase tracking-wide mb-1.5">Start Date</span>
            <input type="date" value={startDate} max={endDate || undefined} onChange={e => { setStartDate(e.target.value); setPeriod('custom'); }} className={inputClass} required />
          </label>
          <label className="block">
            <span className="block text-xs font-semibold text-neutral-500 uppercase tracking-wide mb-1.5">End Date</span>
            <input type="date" value={endDate} min={startDate || undefined} onChange={e => { setEndDate(e.target.value); setPeriod('custom'); }} className={inputClass} required />
          </label>
          <div className="grid grid-cols-1 lg:grid-cols-[16rem_minmax(0,1fr)] gap-4 sm:col-span-2 xl:col-span-1">
            <label className="block">
              <span className="block text-xs font-semibold text-neutral-500 uppercase tracking-wide mb-1.5">Include Account</span>
              <NeutralSelect value={include} onChange={setInclude} options={INCLUDE_OPTIONS} />
            </label>
            {include === 'selected' && (
              <div className="block">
                <span className="block text-xs font-semibold text-neutral-500 uppercase tracking-wide mb-1.5">Accounts</span>
                <AccountPicker clientId={activeClientId} value={accountCodes} onChange={setAccountCodes} />
              </div>
            )}
          </div>
        </div>

        <label className="block max-w-xs text-xs font-semibold text-neutral-600">Journal scope<ZafebSelect className={inputClass} value={statusFilter} onChange={e=>setStatusFilter(e.target.value as "all"|"posted")}><option value="all">Working · includes unposted</option><option value="posted">Actual · posted only</option></ZafebSelect></label>
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-1">
          <p className={`text-xs font-medium ${validation && hydrated ? 'text-amber-700' : 'text-neutral-500'}`}>
            {hydrated && validation ? validation : (statusFilter === 'posted' ? 'Actual: only finalized postings are included.' : 'Working: includes all transactions in Journal Preview except rejected and voided.')}
          </p>
          <div className="flex items-center gap-2">
            <button type="button" onClick={reset} className="inline-flex items-center gap-2 rounded-lg border border-neutral-300 bg-white px-4 py-2 text-sm font-medium text-neutral-900 shadow-sm transition-colors hover:border-neutral-700 hover:bg-neutral-50">
              <RotateCcw size={15} /> Reset
            </button>
            <button
              type="submit"
              disabled={!!validation || loading}
              className="inline-flex items-center gap-2 rounded-lg border border-neutral-800 bg-neutral-800 px-5 py-2 text-sm font-semibold text-white shadow-sm transition-colors hover:bg-neutral-700 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {loading ? <Loader2 size={15} className="animate-spin" /> : <Filter size={15} />} Apply Filter
            </button>
          </div>
        </div>
      </form>

      {/* Hasil */}
      {error && (
        <div className="border border-neutral-800 bg-neutral-100 text-neutral-900 rounded-[10px] px-4 py-3 text-sm">{error}</div>
      )}

      {!data && !loading && !error && (
        <div className="bg-white border border-dashed border-neutral-300 rounded-[10px] p-12 text-center">
          <BookOpen size={30} className="mx-auto text-neutral-300 mb-3" />
          <p className="text-sm font-semibold text-neutral-900">Set your filters to view the general ledger</p>
          <p className="text-xs text-neutral-500 mt-1">Choose a period or date range and which accounts to include, then click <b>Apply Filter</b>.</p>
        </div>
      )}

      {loading && !data && (
        <div className="space-y-2">
          {[0, 1, 2, 3].map(i => <div key={i} className="h-16 rounded-[10px] bg-neutral-100 animate-pulse" />)}
        </div>
      )}

      {data && (
        <div className={`space-y-4 ${loading ? 'opacity-60 pointer-events-none' : ''}`}>
          <div>
            <KpiSectionLabel>Ledger Summary</KpiSectionLabel>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
              <PurchaseKpiTile
                label="Accounts" value={data.totals.accounts.toLocaleString('id-ID')} icon={Layers}
                sub={`${withLines.toLocaleString('id-ID')} with transactions`}
                pct={data.totals.accounts > 0 ? (withLines / data.totals.accounts) * 100 : 0} pctLabel="of accounts have transactions"
              />
              <PurchaseKpiTile
                label="Transactions" value={data.totals.lines.toLocaleString('id-ID')} icon={Receipt}
                sub={`Across ${withLines.toLocaleString('id-ID')} accounts`}
                pct={data.totals.lines > 0 ? 100 : 0} pctLabel="of ledger lines"
              />
              <PurchaseKpiTile
                label="Total Debit" value={rupiah(data.totals.debit)} icon={ArrowDownToLine}
                sub={balanced ? 'Balanced with credit' : `Difference ${rupiah(data.totals.debit - data.totals.credit)}`}
                pct={data.totals.credit > 0 ? (data.totals.debit / data.totals.credit) * 100 : data.totals.debit > 0 ? 100 : 0} pctLabel="of total credit"
              />
              <PurchaseKpiTile
                label="Total Credit" value={rupiah(data.totals.credit)} icon={ArrowUpFromLine}
                sub={balanced ? 'Balanced with debit' : `Difference ${rupiah(data.totals.credit - data.totals.debit)}`}
                pct={data.totals.debit > 0 ? (data.totals.credit / data.totals.debit) * 100 : data.totals.credit > 0 ? 100 : 0} pctLabel="of total debit"
              />
            </div>
          </div>

          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <p className="text-sm text-neutral-500">
              {fmtDate(data.filter.start_date)} – {fmtDate(data.filter.end_date)} · {INCLUDE_OPTIONS.find(o => o.id === data.filter.include)?.label} · {data.filter.status_filter === "posted" ? "Actual (posted only)" : "Working (includes unposted)"}
            </p>
            <div className="flex items-center gap-2">
              <div className="relative">
                <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-neutral-500" />
                <input
                  value={search}
                  onChange={e => setSearch(e.target.value)}
                  placeholder="Find account"
                  className="w-56 rounded-lg border border-neutral-300 bg-white py-2 pl-8 pr-3 text-sm text-neutral-900 shadow-sm placeholder:text-neutral-400 focus:outline-none focus:border-neutral-700 focus:ring-2 focus:ring-neutral-300"
                />
              </div>
              <button
                type="button"
                onClick={() => setExpanded(allExpanded ? new Set() : new Set(expandable.map(a => a.account_code)))}
                disabled={expandable.length === 0}
                className="inline-flex items-center gap-2 rounded-lg border border-neutral-300 bg-white px-3.5 py-2 text-sm font-medium text-neutral-900 shadow-sm transition-colors hover:border-neutral-700 hover:bg-neutral-50 disabled:opacity-50"
              >
                {allExpanded ? <ChevronsDownUp size={15} /> : <ChevronsUpDown size={15} />}
                {allExpanded ? 'Collapse all' : 'Expand all'}
              </button>
            </div>
          </div>

          {unpostedLines > 0 && (
            <div className="rounded-[10px] border border-amber-300 bg-amber-50 px-4 py-2.5 text-sm text-amber-900">
              {unpostedLines.toLocaleString('id-ID')} ledger lines come from journals that are not posted yet (draft, pending, or approved). They are included here, and the Trial Balance shows them too. Use the Status column to tell them apart.
            </div>
          )}

          {visibleAccounts.length === 0 ? (
            <div className="bg-white border border-dashed border-neutral-300 rounded-[10px] p-10 text-center">
              <p className="text-sm font-semibold text-neutral-900">No accounts to show</p>
              <p className="text-xs text-neutral-500 mt-1">
                {search ? 'No account matches your search.' : 'There are no transactions for this filter.'}
              </p>
            </div>
          ) : (
            <div className="space-y-2">
              {visibleAccounts.map(a => (
                <AccountGroup key={a.account_code} account={a} expanded={expanded.has(a.account_code)} onToggle={() => toggle(a.account_code)} />
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}