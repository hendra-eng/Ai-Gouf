'use client';
import React, { useMemo, useState } from 'react';
import Link from 'next/link';
import { ClipboardCheck } from 'lucide-react';
import Icon from '@/components/ui/AppIcon';
import FinancialStatusBadge from '@/components/ui/FinancialStatusBadge';
import EmptyState from '@/components/ui/EmptyState';
import { useCurrency, formatMoney } from '@/lib/currency';
import type { LiabilityObligation } from '../lib/liabilitiesBridge';

// [UBAH] Data contoh dikosongkan — tampil hanya kalau belum ada client aktif
// / belum ada jurnal (isSampleData); sekarang tetap 0 baris.
const SAMPLE_OBLIGATIONS: LiabilityObligation[] = [];

interface LiabilityDueScheduleProps {
  isSampleData: boolean;
  obligations: LiabilityObligation[];
  /** Tagihan terbuka yang belum punya jatuh tempo. */
  unscheduled?: number;
}

export default function LiabilityDueSchedule({ isSampleData, obligations, unscheduled = 0 }: LiabilityDueScheduleProps) {
  const { fx } = useCurrency();
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('All');
  const [page, setPage] = useState(1);
  const perPage = 8;

  const source = isSampleData ? SAMPLE_OBLIGATIONS : obligations;

  const filtered = useMemo(() => source.filter(o => {
    const matchSearch = o.liability.toLowerCase().includes(search.toLowerCase()) ||
      o.creditor.toLowerCase().includes(search.toLowerCase()) ||
      o.id.toLowerCase().includes(search.toLowerCase());
    const matchStatus = statusFilter === 'All' || o.status === statusFilter.toLowerCase().replace(' ', '-');
    return matchSearch && matchStatus;
  }), [source, search, statusFilter]);

  const paginated = filtered.slice((page - 1) * perPage, page * perPage);
  const totalPages = Math.max(1, Math.ceil(filtered.length / perPage));

  const fmtDate = (iso: string) => {
    const d = new Date(iso);
    if (isNaN(d.getTime())) return iso;
    return d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });
  };

  return (
    <div className="fin-card mb-6">
      <div className="p-5 border-b border-border">
        <div className="flex items-center justify-between gap-4 flex-wrap">
          <div>
            <div className="text-[14px] font-semibold text-foreground">Upcoming Liability Obligations</div>
            <div className="text-[11px] text-muted-foreground">{unscheduled > 0 ? `Open vendor bills by due date. ${unscheduled} more ${unscheduled === 1 ? 'bill has' : 'bills have'} no due date.` : 'Open vendor bills by due date'}</div>
          </div>
          <div className="flex items-center gap-2 flex-wrap">
            <div className="relative">
              <Icon name="MagnifyingGlassIcon" size={13} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-muted-foreground" />
              <input
                value={search}
                onChange={e => { setSearch(e.target.value); setPage(1); }}
                placeholder="Search obligations..."
                className="pl-8 pr-3 py-1.5 text-[12px] border border-border rounded-md bg-muted focus:outline-none focus:border-primary/50 w-48"
              />
            </div>
            <div className="flex items-center gap-0.5 bg-muted rounded-md p-0.5">
              {['All', 'Due Soon', 'Overdue', 'Scheduled'].map(s => (
                <button
                  key={`status-filter-${s}`}
                  onClick={() => { setStatusFilter(s); setPage(1); }}
                  className={`px-3 py-1 text-[11px] font-medium rounded transition-colors whitespace-nowrap ${statusFilter === s ? 'bg-card text-foreground card-shadow' : 'text-muted-foreground hover:text-foreground'}`}
                >
                  {s}
                </button>
              ))}
            </div>
          </div>
        </div>
      </div>

      {!isSampleData && source.length === 0 ? (
        <EmptyState
          icon={ClipboardCheck}
          title={unscheduled ? 'No bill has a due date yet' : 'No open bills'}
          description={unscheduled ? `${unscheduled} open vendor ${unscheduled === 1 ? 'bill has' : 'bills have'} no due date. Set the due dates in Accounts Payable to see them here.` : 'Every vendor bill is paid.'}
        />
      ) : (
        <>
          <div className="overflow-x-auto">
            <table className="w-full text-[12px]">
              <thead>
                <tr className="border-b border-border bg-muted/40">
                  {['ID', 'Liability', 'Type', 'Creditor / Vendor', 'Due Date', 'Amount', 'Days Remaining', 'Status', ''].map(col => (
                    <th key={`due-col-${col}`} className="text-left px-4 py-3 font-semibold text-muted-foreground whitespace-nowrap">{col}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {paginated.map(o => (
                  <tr key={`due-row-${o.id}`} className="border-b border-border hover:bg-muted/30 transition-colors group">
                    <td className="px-4 py-3 font-medium text-primary whitespace-nowrap">{o.id}</td>
                    <td className="px-4 py-3 text-foreground font-medium max-w-[200px]">
                      <div className="truncate" title={o.liability}>{o.liability}</div>
                    </td>
                    <td className="px-4 py-3 text-muted-foreground whitespace-nowrap">{o.type}</td>
                    <td className="px-4 py-3 text-muted-foreground max-w-[160px]">
                      <div className="truncate" title={o.creditor}>{o.creditor}</div>
                    </td>
                    <td className="px-4 py-3 whitespace-nowrap">
                      <span className={`text-[12px] font-medium ${o.daysRemaining <= 14 ? 'text-negative' : o.daysRemaining <= 30 ? 'text-warning' : 'text-foreground'}`}>
                        {fmtDate(o.dueDate)}
                      </span>
                    </td>
                    <td className="px-4 py-3 font-semibold text-foreground financial-value whitespace-nowrap">{fx(formatMoney(o.amount, 'IDR'))}</td>
                    <td className="px-4 py-3 whitespace-nowrap">
                      <span className={`text-[12px] font-semibold financial-value ${o.daysRemaining <= 0 ? 'text-negative' : o.daysRemaining <= 14 ? 'text-negative' : o.daysRemaining <= 30 ? 'text-warning' : 'text-muted-foreground'}`}>
                        {o.daysRemaining < 0 ? `${Math.abs(o.daysRemaining)}d overdue` : o.daysRemaining === 0 ? 'Due today' : `${o.daysRemaining} days`}
                      </span>
                    </td>
                    <td className="px-4 py-3 whitespace-nowrap">
                      <FinancialStatusBadge variant={o.status} />
                    </td>
                    <td className="px-4 py-3">
                      <Link href="/accounts-payable?tab=invoices" title="Open Accounts Payable" className="inline-flex rounded p-1 hover:bg-muted">
                        <Icon name="ArrowTopRightOnSquareIcon" size={13} className="text-muted-foreground" />
                      </Link>
                    </td>
                  </tr>
                ))}
                {paginated.length === 0 && (
                  <tr>
                    <td colSpan={9} className="px-4 py-8 text-center text-muted-foreground">No obligations match your filters.</td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>

          <div className="px-5 py-3 border-t border-border flex items-center justify-between">
            <div className="text-[11px] text-muted-foreground">
              Showing {filtered.length === 0 ? 0 : (page - 1) * perPage + 1}–{Math.min(page * perPage, filtered.length)} of {filtered.length} obligations
            </div>
            <div className="flex items-center gap-1">
              <button
                onClick={() => setPage(p => Math.max(1, p - 1))}
                disabled={page === 1}
                className="p-1.5 rounded hover:bg-muted disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
              >
                <Icon name="ChevronLeftIcon" size={13} className="text-muted-foreground" />
              </button>
              {Array.from({ length: totalPages }, (_, i) => i + 1).map(p => (
                <button
                  key={`due-page-${p}`}
                  onClick={() => setPage(p)}
                  className={`w-7 h-7 rounded text-[11px] font-medium transition-colors ${p === page ? 'bg-primary text-primary-foreground' : 'hover:bg-muted text-muted-foreground'}`}
                >
                  {p}
                </button>
              ))}
              <button
                onClick={() => setPage(p => Math.min(totalPages, p + 1))}
                disabled={page === totalPages}
                className="p-1.5 rounded hover:bg-muted disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
              >
                <Icon name="ChevronRightIcon" size={13} className="text-muted-foreground" />
              </button>
            </div>
          </div>
        </>
      )}
    </div>
  );
}