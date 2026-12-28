'use client';

// Fixed Assets & Inventory: total register / kartu stok dibandingkan dengan akunnya di Trial Balance.

import React, { useEffect, useState } from 'react';
import Link from 'next/link';
import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query';
import { ExternalLink, Loader2 } from 'lucide-react';
import { fmtDate, rupiah } from '@/lib/receivablesPayablesStore';
import { listenLedgerChanged } from '@/lib/ledgerSync';
import { kodeAkun, useKodeAkun } from '@/lib/accountCode';
import { fetchRegisterCheck, type ControlEntry } from '@/lib/controlStore';
import ControlCard, { ControlCardLoading } from './ControlCard';

const ASAL: Record<string, string> = {
  journal_entry: 'Journal Entry', purchase: 'Purchase', sales: 'Sales', cash_bank: 'Cash & Bank', other: 'Other', fixed_asset: 'Fixed Assets', inventory: 'Inventory', asset: 'Asset Register',
};
const TEKS = {
  fixed_assets: {
    here: 'Asset Register', kosong: 'The Trial Balance has a fixed asset balance, but the Asset Register is empty. Upload the asset list. No journal is made, because the cost is already recorded.',
    kiri: 'In the Trial Balance, not in the Asset Register', kanan: 'In the Asset Register, not in the Trial Balance',
  },
  inventory: {
    here: 'Stock value', kosong: 'The Trial Balance has an inventory balance, but no stock is recorded here. Upload the stock list. No journal is made, because the value is already recorded.',
    kiri: 'In the Trial Balance, not in the stock records', kanan: 'In the stock records, not in the Trial Balance',
  },
};

export const glLink = (code: string, asOf: string) =>
  `/reports/general-ledger?${new URLSearchParams({ account: code, start: `${asOf.slice(0, 4)}-01-01`, end: asOf, status_filter: 'posted' })}`;

function Daftar({ judul, baris, jumlah, parts }: { judul: string; baris: ControlEntry[]; jumlah: number; parts: boolean }) {
  return (
    <div className="min-w-0">
      <h4 className="mb-1.5 text-xs font-semibold text-neutral-900">{judul}</h4>
      {baris.length === 0 ? <p className="text-xs text-neutral-500">Nothing.</p> : (
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <tbody>
              {baris.map((b, i) => (
                <tr key={`${b.source_kind}:${b.source_id}:${b.part}:${i}`} className="border-b border-neutral-200 align-top">
                  <td className="whitespace-nowrap py-1.5 pr-3 text-neutral-500">{b.date ? fmtDate(b.date) : '—'}</td>
                  <td className="py-1.5 pr-3"><span className="font-medium text-neutral-900">{b.document_no || ASAL[b.source_kind] || '—'}</span>
                    <span className="block text-neutral-500">{[ASAL[b.source_kind], parts && b.part === 'accum' ? 'Accumulated depreciation' : null, b.description].filter(Boolean).join(', ')}</span></td>
                  <td className="whitespace-nowrap py-1.5 text-right font-medium tabular-nums">{rupiah(b.amount)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {jumlah > baris.length && <p className="pt-1.5 text-xs text-neutral-500">Showing the {baris.length} largest of {jumlah}.</p>}
    </div>
  );
}

export default function RegisterCheckCard({ module, clientId, asOf, onUpload }: { module: 'fixed_assets' | 'inventory'; clientId: string; asOf: string; onUpload?: () => void }) {
  useKodeAkun();
  const [open, setOpen] = useState(false);
  const qc = useQueryClient();
  const kunci = ['control', module, clientId, asOf];
  useEffect(() => listenLedgerChanged(() => { void qc.invalidateQueries({ queryKey: ['control'] }); }), [qc]);
  const ringkas = useQuery({ queryKey: [...kunci, false], queryFn: ({ signal }) => fetchRegisterCheck(module, clientId, asOf, false, signal), placeholderData: keepPreviousData });
  const rinci = useQuery({ queryKey: [...kunci, true], queryFn: ({ signal }) => fetchRegisterCheck(module, clientId, asOf, true, signal), enabled: open });
  const c = ringkas.data, t = TEKS[module];
  if (ringkas.error && !c) return <p className="text-xs text-neutral-500">The comparison with the Trial Balance could not be loaded: {(ringkas.error as Error).message}</p>;
  if (!c) return <ControlCardLoading />;
  const d = rinci.data;
  return (
    <ControlCard status={c.status} confirmed={c.confirmed} ledger={c.ledger} subledger={c.subledger} difference={c.difference} here={t.here} emptyHint={onUpload ? null : t.kosong}
      notes={onUpload && c.status === 'no_details' ? [{ key: 'upload', text: t.kosong, action: { label: module === 'fixed_assets' ? 'Upload asset list' : 'Upload stock list', onClick: onUpload } }] : []} open={open} onToggle={() => setOpen(o => !o)}>
      <div className="space-y-4">
        {module === 'fixed_assets' && (
          <table className="w-full max-w-2xl text-xs">
            <thead><tr className="border-b border-neutral-300 text-left font-semibold text-neutral-600"><th className="py-1.5" /><th className="py-1.5 text-right">Trial Balance</th><th className="py-1.5 text-right">{t.here}</th><th className="py-1.5 text-right">Difference</th></tr></thead>
            <tbody>{c.parts.map(p => (
              <tr key={p.key} className="border-b border-neutral-200 tabular-nums"><td className="py-1.5 font-medium">{p.label}</td><td className="py-1.5 text-right">{rupiah(p.ledger)}</td><td className="py-1.5 text-right">{rupiah(p.subledger)}</td>
                <td className={`py-1.5 text-right font-semibold ${Math.abs(p.difference) >= 1 ? 'text-rose-600' : 'text-emerald-700'}`}>{rupiah(p.difference)}</td></tr>
            ))}</tbody>
          </table>
        )}
        <p className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-neutral-600">
          {c.accounts.filter(a => Math.abs(a.balance) >= 0.005).map(a => (
            <Link key={a.code} href={glLink(a.code, asOf)} className="inline-flex items-center gap-1 hover:text-neutral-900 hover:underline">{kodeAkun(a.code)} {a.name}: {rupiah(a.balance)} <ExternalLink size={11} /></Link>
          ))}
        </p>
        {rinci.error ? <p className="text-xs text-rose-700">{(rinci.error as Error).message}</p>
          : !d ? <p className="flex items-center gap-2 text-xs text-neutral-500"><Loader2 size={14} className="animate-spin" /> Comparing every entry…</p>
          : (
            <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
              <Daftar judul={t.kiri} baris={d.ledger_only ?? []} jumlah={d.ledger_only_count ?? 0} parts={module === 'fixed_assets'} />
              <Daftar judul={t.kanan} baris={d.register_only ?? []} jumlah={d.register_only_count ?? 0} parts={module === 'fixed_assets'} />
            </div>
          )}
      </div>
    </ControlCard>
  );
}
