'use client';

// Detail jurnal yang terbuka dari sisi kanan, dipakai JE Transaction dan Posted. Baris debit/kredit tampil paling atas
// karena itu yang dicari saat memeriksa jurnal; tabel di belakangnya tidak menyempit.
import React, { useEffect, useMemo } from 'react';
import { createPortal } from 'react-dom';
import { ChevronLeft, ChevronRight, X } from 'lucide-react';
import { salesFont } from '@/app/transactions/sales/components/salesFont';
import { formatAccountingDate, formatAuditTime } from '@/lib/transactionTime';
import { mapJeDraftLineToUi, useJeDraftLines, type JeUiEntry, type JeUiLine } from '@/lib/journalEntryStore';
import JeAdjBadge from './JeAdjBadge';
import JeEvidence from './JeEvidence';
import JeLinesTable from './JeLinesTable';

export default function JeDetailPanel({ entry, status, onClose, onPrev, onNext, posisi, actions, children }: {
  entry: JeUiEntry;
  status: React.ReactNode;
  onClose: () => void;
  onPrev?: () => void;
  onNext?: () => void;
  posisi?: string;
  actions?: (lines: JeUiLine[]) => React.ReactNode;
  children?: React.ReactNode;
}) {
  const { lines: mentah, loading, error, refresh } = useJeDraftLines(entry.id);
  const lines = useMemo(() => mentah.map(mapJeDraftLineToUi), [mentah]);

  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      // Dialog lain di atas panel ini (edit, approve) menangani tombolnya sendiri.
      if (document.querySelector('[aria-modal="true"]')) return;
      const diKolom = (e.target as HTMLElement | null)?.closest?.('input,textarea,select');
      if (e.key === 'Escape') onClose();
      else if (!diKolom && e.key === 'ArrowLeft') onPrev?.();
      else if (!diKolom && e.key === 'ArrowRight') onNext?.();
    };
    document.addEventListener('keydown', k);
    return () => document.removeEventListener('keydown', k);
  }, [onClose, onPrev, onNext]);

  const info: [string, React.ReactNode][] = [
    ['Entry date', formatAccountingDate(entry.date)],
    ['Posting date', entry.postingDate ? formatAccountingDate(entry.postingDate) : ''],
    ['Journal No.', entry.journalVoucherNo],
    ['Source', [entry.sourceType, entry.sourceReference].filter(Boolean).join(', ')],
    ['Currency', entry.currency !== 'IDR' ? entry.currency : ''],
    ['Created', `${entry.createdBy}, ${formatAuditTime(entry.createdAt)}`],
    ['Reviewed by', entry.reviewedBy],
    ['Approved by', entry.approvedBy],
    ['Posted', entry.postedAt ? formatAuditTime(entry.postedAt) : ''],
    ['Notes', entry.notes],
  ];
  const nav = 'rounded-lg border border-neutral-300 p-1.5 text-neutral-700 hover:border-neutral-700 disabled:opacity-30';

  return createPortal(
    <div className={`${salesFont.className} fixed inset-0 z-[65] flex justify-end bg-black/20`} onMouseDown={e => { if (e.target === e.currentTarget) onClose(); }}>
      <aside aria-label={`Journal ${entry.jeNumber}`} className="flex h-full w-full max-w-[580px] flex-col border-l border-neutral-300 bg-white shadow-xl">
        <header className="flex items-start justify-between gap-3 border-b border-t-2 border-b-neutral-200 border-t-neutral-800 px-5 py-4">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-base font-semibold text-neutral-900">{entry.jeNumber}</h2>{status}
              <JeAdjBadge show={entry.isAdjustment} category={entry.adjustmentCategory} reversalOf={entry.reversalOf} />
            </div>
            <p className="mt-1 text-sm text-neutral-600">{entry.description || 'No description'}</p>
          </div>
          <div className="flex shrink-0 items-center gap-1.5">
            {posisi && <span className="mr-1 hidden whitespace-nowrap text-xs tabular-nums text-neutral-500 sm:inline">{posisi}</span>}
            <button type="button" onClick={onPrev} disabled={!onPrev} aria-label="Previous journal" className={nav}><ChevronLeft size={14} /></button>
            <button type="button" onClick={onNext} disabled={!onNext} aria-label="Next journal" className={nav}><ChevronRight size={14} /></button>
            <button type="button" onClick={onClose} aria-label="Close" className="ml-1 rounded p-1.5 text-neutral-500 hover:bg-neutral-100"><X size={16} /></button>
          </div>
        </header>
        <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-5 py-4">
          {error ? <p role="alert" className="text-xs text-red-700">{error} <button type="button" onClick={refresh} className="underline">Try again</button></p>
            : loading && !lines.length ? <p className="py-6 text-center text-xs text-neutral-500">Loading journal lines…</p> : <JeLinesTable lines={lines} />}
          <dl className="divide-y divide-neutral-200 border-y border-neutral-200 text-xs">
            {info.filter(([, v]) => !!v).map(([k, v]) => (
              <div key={k} className="flex justify-between gap-6 py-2"><dt className="shrink-0 text-neutral-500">{k}</dt><dd className="min-w-0 break-words text-right font-medium text-neutral-900">{v}</dd></div>
            ))}
          </dl>
          {children}
          <JeEvidence key={entry.id} id={entry.id} />
        </div>
        {actions && <footer className="flex flex-wrap items-center gap-2 border-t border-neutral-200 bg-white px-5 py-3">{actions(lines)}</footer>}
      </aside>
    </div>, document.body);
}
