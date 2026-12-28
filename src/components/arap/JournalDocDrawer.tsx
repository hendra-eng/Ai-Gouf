'use client';

// Detail tagihan / pembayaran AR / AP yang berasal dari jurnal: nama, jatuh tempo, dan pasangannya bisa dirapikan di sini.

import React, { useState } from 'react';
import Link from 'next/link';
import { toast } from 'sonner';
import { ExternalLink } from 'lucide-react';
import { docDate, docMoney, fmtDate, rupiah, type ArApDoc, type SideConfig } from '@/lib/receivablesPayablesStore';
import { matchJournalPayment, updateJournalItems } from '@/lib/controlStore';
import { kodeAkun } from '@/lib/accountCode';
import { glLink } from '@/components/control/RegisterCheckCard';
import { AgingBadge, btnSmall, DocStatusLabel, Drawer, Field, inputCls } from './arapSalesUi';
import { NO_NAME } from './JournalItemDialogs';

export default function JournalDocDrawer({ cfg, clientId, doc, onClose }: { cfg: SideConfig; clientId: string; doc: ArApDoc; onClose: () => void }) {
  const awal = doc.source === 'opening';
  const bayar = doc.status === 'unapplied' || doc.status === 'applied';
  const [nama, setNama] = useState(doc.party === NO_NAME ? '' : doc.party);
  const [tempo, setTempo] = useState(doc.no_due_date ? '' : doc.due_date);
  const [busy, setBusy] = useState(false);
  const simpan = async (fn: () => Promise<{ message: string }>) => {
    setBusy(true);
    try { toast.success((await fn()).message); } catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  };
  const namaBaru = nama.trim() && nama.trim().toUpperCase() !== doc.party;
  const tempoBaru = tempo !== (doc.no_due_date ? '' : doc.due_date);
  return (
    <Drawer open onClose={onClose} title={doc.no} subtitle={<>{doc.party}. {awal ? `Not fully paid when the opening balance was made. ${doc.origin === 'ledger' ? 'Worked out by the app from the ledger file.' : doc.origin === 'journal' ? 'Worked out by the app from its payment in the journals.' : ''}` : `Recorded in ${doc.source === 'cash_bank' ? 'Cash & Bank' : 'Journal Entry'}.`}</>}
      footer={<>
        <Link href={`${cfg.basePath}?tab=statements&party=${encodeURIComponent(doc.party)}`} className={btnSmall} onClick={onClose}>{cfg.party} Statement</Link>
        <Link href={glLink(doc.account_code, doc.date)} className={btnSmall}>Open in General Ledger <ExternalLink size={12} /></Link>
      </>}>
      <div className="flex flex-wrap items-center gap-3">
        <DocStatusLabel status={doc.status} />
        {!bayar && !doc.no_due_date && <AgingBadge bucket={doc.bucket} />}
        {doc.days_overdue > 0 && <span className="text-xs text-rose-600">{doc.days_overdue} days overdue</span>}
      </div>
      <div className="grid grid-cols-2 gap-4">
        <Field label={awal ? `${cfg.doc} Date` : 'Journal Date'}>{docDate(doc)}{doc.date_estimated && ' (estimated)'}</Field>
        <Field label={awal ? `${cfg.doc} No.` : 'Journal No.'}>{awal ? doc.no : doc.journal_voucher_no || '—'}</Field>
        <Field label={bayar ? `${cfg.settle} Amount` : awal ? 'Opening Amount' : 'Total'}>{docMoney(doc, Math.abs(doc.total))}</Field>
        <Field label={bayar ? 'Matched' : cfg.settled}>{rupiah(Math.abs(doc.paid))}</Field>
        <Field label={bayar ? 'Not Matched' : 'Outstanding'}><span className="font-semibold">{docMoney(doc, Math.abs(doc.outstanding))}</span></Field>
        <Field label={cfg.side === 'ar' ? 'Receivable Account' : 'Payable Account'}>{kodeAkun(doc.account_code)} · {doc.account_name || '—'}</Field>
      </div>
      {doc.description && <Field label="Description"><span className="whitespace-pre-line text-neutral-500">{doc.description}</span></Field>}
      <div className="space-y-3 rounded-lg border border-neutral-300 px-4 py-3">
        <label className="block text-xs font-medium text-neutral-700">{cfg.party} name
          <span className="mt-1 flex gap-2"><input value={nama} maxLength={200} onChange={e => setNama(e.target.value)} className={inputCls} />
            <button type="button" disabled={!namaBaru || busy} onClick={() => simpan(() => updateJournalItems(cfg.side, clientId, [doc.id], { party: nama }))} className={btnSmall}>Save</button></span></label>
        {!bayar && (
          <label className="block text-xs font-medium text-neutral-700">Due date
            <span className="mt-1 flex gap-2"><input type="date" min={doc.date} max="2999-12-31" value={tempo} onChange={e => setTempo(e.target.value)} className={inputCls} />
              <button type="button" disabled={!tempoBaru || busy} onClick={() => simpan(() => updateJournalItems(cfg.side, clientId, [doc.id], tempo ? { due_date: tempo } : { clear_due_date: true }))} className={btnSmall}>Save</button></span></label>
        )}
        <p className="text-[11px] text-neutral-500">{awal ? 'The amount is part of the opening balance. Changes here do not change any journal.' : 'These details are kept next to the journal. The journal itself does not change.'}</p>
      </div>
      {!bayar && (
        <div>
          <h4 data-zafeb-type="subsection-title" className="mb-2 text-sm font-semibold text-neutral-900">{cfg.settle}s for this {cfg.doc.toLowerCase()}</h4>
          {!doc.matches?.length ? <p className="rounded-lg border border-dashed border-neutral-300 px-4 py-6 text-center text-xs text-neutral-500">No {cfg.settle.toLowerCase()} yet.</p> : (
            <ul className="divide-y divide-neutral-300 rounded-lg border border-neutral-300">
              {doc.matches.map(m => (
                <li key={m.id} className="flex items-center justify-between gap-3 px-3 py-2.5 text-xs">
                  <span className="min-w-0"><span className="font-medium text-neutral-900">{m.no}</span><span className="block text-neutral-500">{fmtDate(m.date)}, matched {m.manual ? 'by a user' : 'automatically'}</span></span>
                  <span className="flex items-center gap-3"><span className="font-semibold tabular-nums">{rupiah(m.amount)}</span>
                    <button type="button" disabled={busy} onClick={() => simpan(() => matchJournalPayment(cfg.side, clientId, m.id, 'none'))} className={btnSmall}>Remove</button></span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </Drawer>
  );
}
