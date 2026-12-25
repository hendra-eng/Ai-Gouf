'use client';

// Status kecocokan AR / AP dengan akun piutang / utang di Balance Sheet, plus dokumen penyebab selisihnya.
// Backend: modules/finance/control_check.py (hanya membaca).

import React, { useState } from 'react';
import Link from 'next/link';
import { AlertTriangle, CheckCircle2, ChevronDown, ExternalLink, Loader2 } from 'lucide-react';
import { fetchLedgerCheck, fmtDate, rupiah, useArApData, type LedgerCheck, type LedgerCheckReason, type SideConfig } from '@/lib/receivablesPayablesStore';
import { kodeAkun, useKodeAkun } from '@/lib/accountCode';

const KIND: Record<string, string> = {
  sales: 'Sales', purchase: 'Purchase', cash_bank: 'Cash & Bank', journal_entry: 'Journal Entry', other: 'Other', fixed_asset: 'Fixed Assets',
  inventory: 'Inventory', settlement: 'Settlement', opening: 'Opening balance', overpaid: 'Overpayment',
};

export default function LedgerCheckBar({ cfg, clientId, asOf }: { cfg: SideConfig; clientId: string; asOf: string }) {
  useKodeAkun(); // re-render saat peta kode akun dimuat
  const [open, setOpen] = useState(false);
  const dasar = `${cfg.side}:${clientId}:${asOf}`;
  const ringkas = useArApData<LedgerCheck | null>(`lc:${dasar}`, s => fetchLedgerCheck(cfg.side, clientId, asOf, false, s), null);
  const rinci = useArApData<LedgerCheck | null>(open ? `lcd:${dasar}` : null, s => fetchLedgerCheck(cfg.side, clientId, asOf, true, s), null);
  const c = ringkas.data;
  if (ringkas.error) return <p className="text-xs text-neutral-500">The comparison with the Balance Sheet could not be loaded: {ringkas.error}</p>;
  if (!c) return null;

  const satu = cfg.doc.toLowerCase();
  const seSatu = `${/^[aeiou]/.test(satu) ? 'an' : 'a'} ${satu}`;
  const ALASAN: Record<LedgerCheckReason, string> = {
    direct_journal: `Journal posted straight to the account, without ${seSatu}`,
    fx_revaluation: 'Exchange-rate revaluation, not part of the ' + satu + ' balance',
    opening_balance: `Opening balance journal and opening ${cfg.docs.toLowerCase()} have different totals`,
    not_linked: `Cash & Bank entry not linked to any ${satu}`,
    settled_without_cash: 'Marked as paid without a Cash & Bank transaction',
    date_differs: `The ${satu} date and the journal date fall on different sides of this date`,
    amount_differs: `The ${satu} amount and its journal amount are different`,
    overpaid: 'Paid more than its amount',
    other_module: 'Posted to this account from another module',
  };

  if (c.matched) {
    return (
      <p className="flex items-center gap-1.5 text-xs text-neutral-600">
        <CheckCircle2 size={14} className="shrink-0 text-emerald-600" /> Matches the Balance Sheet: {rupiah(c.ledger)}
      </p>
    );
  }
  const items = rinci.data?.items ?? [];
  return (
    <section className="rounded-[10px] border border-amber-300 bg-amber-50 text-neutral-900">
      <button type="button" aria-expanded={open} onClick={() => setOpen(o => !o)} className="flex w-full items-start gap-2.5 rounded-[10px] px-4 py-3 text-left text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-neutral-700">
        <AlertTriangle size={16} className="mt-0.5 shrink-0 text-amber-700" />
        <span className="min-w-0 flex-1">
          The Balance Sheet shows <b className="whitespace-nowrap font-semibold">{rupiah(c.ledger)}</b>, but the {cfg.docs.toLowerCase()} here add up to <b className="whitespace-nowrap font-semibold">{rupiah(c.subledger)}</b>.
          {' '}Difference: <b className="whitespace-nowrap font-semibold text-rose-600">{rupiah(c.difference)}</b>
        </span>
        <span className="inline-flex shrink-0 items-center gap-1 text-xs font-semibold">{open ? 'Hide' : 'See what causes it'} <ChevronDown size={14} className={open ? 'rotate-180' : ''} /></span>
      </button>
      {open && (
        <div className="rounded-b-[10px] border-t border-amber-300 bg-white px-4 py-3">
          <p className="mb-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-neutral-600">
            {c.accounts.map(a => (
              <Link key={a.code} href={`/reports/general-ledger?${new URLSearchParams({ account: a.code, start: `${asOf.slice(0, 4)}-01-01`, end: asOf, status_filter: 'posted' })}`} className="inline-flex items-center gap-1 hover:text-neutral-900 hover:underline">
                {kodeAkun(a.code)} {a.name}: {rupiah(a.balance)} <ExternalLink size={11} />
              </Link>
            ))}
          </p>
          {rinci.error ? <p className="py-4 text-xs text-rose-700">{rinci.error}</p>
            : !rinci.data ? <p className="flex items-center gap-2 py-4 text-xs text-neutral-500"><Loader2 size={14} className="animate-spin" /> Comparing every document with its journal…</p>
            : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[760px] text-xs">
                  <thead className="border-b border-neutral-300 text-left font-semibold text-neutral-600">
                    <tr><th className="py-2 pr-3">Date</th><th className="py-2 pr-3">Document</th><th className="py-2 pr-3">Cause</th><th className="py-2 pr-3 text-right">Balance Sheet</th><th className="py-2 pr-3 text-right">{cfg.docs}</th><th className="py-2 text-right">Difference</th></tr>
                  </thead>
                  <tbody>
                    {items.map(b => (
                      <tr key={`${b.source_kind}:${b.source_id}`} className="border-b border-neutral-100 align-top">
                        <td className="whitespace-nowrap py-2 pr-3 text-neutral-600">{b.date ? fmtDate(b.date) : '—'}</td>
                        <td className="py-2 pr-3"><span className="font-medium">{b.document_no || KIND[b.source_kind] || '—'}</span><span className="block text-neutral-500">{[KIND[b.source_kind], b.party].filter(Boolean).join(' · ')}</span></td>
                        <td className="py-2 pr-3 text-neutral-700">{ALASAN[b.reason]}{b.description && <span className="block max-w-[42ch] truncate text-neutral-500" title={b.description}>{b.description}</span>}</td>
                        <td className="whitespace-nowrap py-2 pr-3 text-right tabular-nums">{rupiah(b.ledger)}</td>
                        <td className="whitespace-nowrap py-2 pr-3 text-right tabular-nums">{rupiah(b.subledger)}</td>
                        <td className="whitespace-nowrap py-2 text-right font-semibold tabular-nums">{rupiah(b.difference)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {(rinci.data.item_count ?? 0) > items.length && <p className="pt-2 text-xs text-neutral-500">Showing the {items.length} largest of {rinci.data.item_count}.</p>}
              </div>
            )}
        </div>
      )}
    </section>
  );
}
