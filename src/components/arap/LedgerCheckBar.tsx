'use client';

// Status kecocokan AR / AP dengan akun piutang / utang di Trial Balance, dokumen penyebab selisihnya, dan hal yang perlu
// dirapikan pada rincian yang berasal dari jurnal. Backend: modules/finance/control_check.py (hanya membaca).

import React, { useState } from 'react';
import Link from 'next/link';
import { ExternalLink, Loader2 } from 'lucide-react';
import { fetchLedgerCheck, fmtDate, rupiah, useArApData, type ArApDoc, type LedgerCheck, type LedgerCheckReason, type SideConfig } from '@/lib/receivablesPayablesStore';
import { kodeAkun, useKodeAkun } from '@/lib/accountCode';
import { fetchPartyNames, type PartyNames } from '@/lib/controlStore';
import ControlCard, { ControlCardLoading, type ControlNote } from '@/components/control/ControlCard';
import { glLink } from '@/components/control/RegisterCheckCard';
import { DueDatesDialog, MissingNamesDialog, NamesDialog, NO_NAME, PaymentsDialog } from './JournalItemDialogs';

const KIND: Record<string, string> = {
  sales: 'Sales', purchase: 'Purchase', cash_bank: 'Cash & Bank', journal_entry: 'Journal Entry', other: 'Other', fixed_asset: 'Fixed Assets',
  inventory: 'Inventory', settlement: 'Settlement', opening: 'Opening balance', overpaid: 'Overpayment',
};

export default function LedgerCheckBar({ cfg, clientId, asOf, docs, onUploadOpening }: { cfg: SideConfig; clientId: string; asOf: string; docs: ArApDoc[]; onUploadOpening?: () => void }) {
  useKodeAkun(); // re-render saat peta kode akun dimuat
  const [open, setOpen] = useState(false);
  const [dialog, setDialog] = useState<'names' | 'missing' | 'due' | 'payments' | null>(null);
  const dasar = `${cfg.side}:${clientId}:${asOf}`;
  const ringkas = useArApData<LedgerCheck | null>(`lc:${dasar}`, s => fetchLedgerCheck(cfg.side, clientId, asOf, false, s), null);
  const rinci = useArApData<LedgerCheck | null>(open ? `lcd:${dasar}` : null, s => fetchLedgerCheck(cfg.side, clientId, asOf, true, s), null);
  const c = ringkas.data;
  // Nama mirip hanya relevan kalau ada rincian dari jurnal (nama dari Sales / Purchase dirapikan di sana).
  const nama = useArApData<PartyNames | null>(c?.journal_lines ? `names:${cfg.side}:${clientId}` : null, s => fetchPartyNames(cfg.side, clientId, s), null);
  const mirip = nama.data?.suggestions.length ?? 0;
  if (ringkas.error) return <p className="text-xs text-neutral-500">The comparison with the Trial Balance could not be loaded: {ringkas.error}</p>;
  if (!c) return <ControlCardLoading />;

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

  const pihak = cfg.party.toLowerCase();
  const tanpaTempo = docs.filter(d => d.no_due_date && d.outstanding > 0).length;
  const belumCocok = docs.filter(d => d.status === 'unapplied' && d.party !== NO_NAME);
  const awal = c.opening_missing;
  const notes: ControlNote[] = [
    ...(awal && onUploadOpening ? [{ key: 'opening', text: awal.difference > 0
      ? <>{rupiah(awal.difference)} of the opening balance on {fmtDate(awal.date)} has no {cfg.docs.toLowerCase()} yet. The app can fill part of it from the journals, and from any list or ledger the client has.</>
      : <>The opening {cfg.docs.toLowerCase()} add up to {rupiah(-awal.difference)} more than the opening balance on {fmtDate(awal.date)}. The balance may hold prepayments that are not listed yet.</>,
      action: { label: 'Complete the data', onClick: onUploadOpening } }] : []),
    ...(c.unnamed_lines ? [{ key: 'names', text: `${c.unnamed_lines.toLocaleString('id-ID')} journal ${c.unnamed_lines === 1 ? 'line has' : 'lines have'} no ${pihak} name, so the balance cannot be shown per ${pihak} yet.`, action: { label: 'Add the names', onClick: () => setDialog('missing') } }] : []),
    ...(mirip ? [{ key: 'same', text: `${mirip} pair${mirip === 1 ? '' : 's'} of names look like the same ${pihak}.`, action: { label: 'Review names', onClick: () => setDialog('names') } }] : []),
    ...(belumCocok.length ? [{ key: 'pay', text: <>{belumCocok.length} {cfg.settle.toLowerCase()}{belumCocok.length === 1 ? '' : 's'} from journals, {rupiah(-belumCocok.reduce((n, d) => n + d.outstanding, 0))}, not matched with {seSatu} yet.</>, action: { label: `Match ${cfg.settle.toLowerCase()}s`, onClick: () => setDialog('payments') } }] : []),
    ...(tanpaTempo && !c.unnamed_lines ? [{ key: 'due', text: `${tanpaTempo} ${tanpaTempo === 1 ? satu : cfg.docs.toLowerCase()} from journals ${tanpaTempo === 1 ? 'has' : 'have'} no due date, so ${tanpaTempo === 1 ? 'its' : 'their'} age is not known.`, action: { label: 'Set due dates', onClick: () => setDialog('due') } }] : []),
  ];
  const items = rinci.data?.items ?? [];
  const beda = Math.abs(c.difference) >= 1;
  return (
    <>
    <ControlCard status={c.status} confirmed={c.confirmed} ledger={c.ledger} subledger={c.subledger} difference={c.difference}
      here={`${cfg.docs} here`} updating={ringkas.loading} notes={notes} open={open} onToggle={beda ? () => setOpen(o => !o) : undefined}
      emptyHint={c.unnamed_lines ? null : `The Trial Balance has a balance, but there are no ${cfg.docs.toLowerCase()} here. If it is an opening balance, import the opening ${cfg.docs.toLowerCase()} in Chart of Accounts, Opening Balance.`}>
          <p className="mb-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-neutral-600">
            {c.accounts.filter(a => Math.abs(a.balance) >= 0.005).map(a => (
              <Link key={a.code} href={glLink(a.code, asOf)} className="inline-flex items-center gap-1 hover:text-neutral-900 hover:underline">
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
                    <tr><th className="py-2 pr-3">Date</th><th className="py-2 pr-3">Document</th><th className="py-2 pr-3">Cause</th><th className="py-2 pr-3 text-right">Trial Balance</th><th className="py-2 pr-3 text-right">{cfg.docs}</th><th className="py-2 text-right">Difference</th></tr>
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
    </ControlCard>
    {dialog === 'names' && <NamesDialog cfg={cfg} clientId={clientId} onClose={() => setDialog(null)} />}
    {dialog === 'missing' && <MissingNamesDialog cfg={cfg} clientId={clientId} docs={docs} onClose={() => setDialog(null)} />}
    {dialog === 'due' && <DueDatesDialog cfg={cfg} clientId={clientId} docs={docs} onClose={() => setDialog(null)} />}
    {dialog === 'payments' && <PaymentsDialog cfg={cfg} clientId={clientId} docs={docs} onClose={() => setDialog(null)} onNames={() => setDialog('names')} />}
    </>
  );
}
