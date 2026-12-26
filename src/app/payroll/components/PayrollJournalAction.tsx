'use client';

// Menghubungkan payroll dengan buku besar: pratinjau jurnal payroll dibuka di form Journal Entry sebagai DRAFT, lalu lewat
// alur Approve dan Post yang biasa. Jurnalnya dikenali dari referensi PAYROLL-<periode>, jadi satu periode tidak dibuat dua kali.

import React, { useEffect, useState } from 'react';
import Link from 'next/link';
import { AlertTriangle, BookOpen, CheckCircle2 } from 'lucide-react';
import { useAuth } from '@/lib/auth';
import { useActiveClient } from '@/lib/activeClient';
import { useClientCoa, type CoaAccount } from '@/lib/coaStore';
import { listJeDrafts, type BackendJeDraft, type JeUiEntry, type JeUiLine } from '@/lib/journalEntryStore';
import NewJournalEntryModal from '@/app/transactions/journal-entry/components/NewJournalEntryModal';
import type { JournalLine } from '../lib/payrollCalc';
import type { PayrollRun } from '../lib/payrollTypes';
import { periodLabel } from '../lib/payrollStore';

const ref = (period: string) => `PAYROLL-${period}`;
const rapi = (s: string) => s.toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
/** Nama akun di Settings payroll, mis. "6-1100 Beban Gaji", ke akun COA: kode persis dulu, lalu nama persis. */
export function cariAkun(teks: string, coa: CoaAccount[]): CoaAccount | undefined {
  const [, kode, nama] = /^\s*([\d][\d.\-]*)?\s*(.*)$/.exec(teks) ?? [];
  const k = (kode ?? '').replace(/\D/g, '');
  return (k ? coa.find(a => a.is_active && [a.acc_no, a.source_acc_no ?? ''].some(x => x.replace(/\D/g, '') === k) && rapi(a.account_name) === rapi(nama)) : undefined)
    ?? coa.find(a => a.is_active && rapi(a.account_name) === rapi(nama));
}
const STATUS: Record<string, string> = { draft: 'masih Draft', pending: 'menunggu persetujuan', exception: 'perlu diperbaiki', approved: 'sudah disetujui, belum di-post', posted: 'sudah di-post ke buku besar' };

export default function PayrollJournalAction({ run, journal }: { run: PayrollRun; journal: JournalLine[] }) {
  const { user } = useAuth();
  const { activeClientId } = useActiveClient();
  const kid = activeClientId ? String(activeClientId) : null;
  const { accounts } = useClientCoa(kid);
  const [ada, setAda] = useState<BackendJeDraft | null | undefined>(undefined);
  const [gagal, setGagal] = useState(false);
  const [versi, setVersi] = useState(0);
  const [buka, setBuka] = useState(false);
  useEffect(() => {
    let batal = false;
    setAda(undefined); setGagal(false);
    if (!kid) return;
    listJeDrafts(null, undefined, kid)
      .then(d => { if (!batal) setAda(d.find(x => x.source_reference === ref(run.period) && !['rejected', 'void'].includes((x.status || '').toLowerCase())) ?? null); })
      .catch(() => { if (!batal) setGagal(true); });
    return () => { batal = true; };
  }, [kid, run.period, versi]);

  if (!kid || !user) return null;
  if (gagal) return <p className="px-5 py-3 text-[12px] text-negative">Status jurnal belum bisa dimuat. Muat ulang halaman ini.</p>;
  if (ada === undefined) return <p className="px-5 py-3 text-[12px] text-muted-foreground">Memeriksa Journal Entry…</p>;
  if (ada) {
    const posted = ada.status.toLowerCase() === 'posted';
    return (
      <div className="flex flex-wrap items-center gap-2 px-5 py-3 text-[12px] text-foreground">
        {posted ? <CheckCircle2 size={15} className="text-positive" /> : <AlertTriangle size={15} className="text-amber-600" />}
        <span>Jurnal <b>{ada.je_number}</b> {STATUS[ada.status.toLowerCase()] ?? ada.status}.</span>
        <Link href={posted ? '/transactions/journal-entry/posted' : '/transactions/journal-entry/preview'} className="font-semibold underline underline-offset-2">Buka di Journal Entry</Link>
      </div>
    );
  }
  const [y, m] = run.period.split('-').map(Number);
  const akhir = `${run.period}-${String(new Date(y, m, 0).getDate()).padStart(2, '0')}`;
  const total = journal.reduce((n, l) => n + l.debit, 0);
  const lines: JeUiLine[] = journal.map((l, i) => {
    const a = cariAkun(l.account, accounts);
    return { id: String(i), accountCode: a?.acc_no ?? '', accountName: a?.account_name ?? '', description: a ? l.memo : `${l.memo} (${l.account})`, debit: l.debit, credit: l.credit };
  });
  const kosong = lines.filter(l => !l.accountCode).length;
  const entry: JeUiEntry = {
    id: run.id, jeNumber: 'AUTO', date: akhir, postingDate: '', period: '', description: `Payroll ${periodLabel(run.period)}`, sourceType: 'Manual', sourceReference: ref(run.period),
    totalDebit: total, totalCredit: total, currency: 'IDR', status: 'draft', createdBy: '', createdDate: '', lastUpdated: '', isAdjustment: false, adjustmentCategory: '', reversalOf: '',
  };
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-3 text-[12px]">
      <span className="min-w-0 flex-1 basis-72 text-muted-foreground">
        Payroll ini <b className="text-foreground">belum ada di buku besar</b>. {run.status === 'draft' ? 'Setujui payroll dulu sebelum membuat jurnalnya.'
          : `Buat jurnalnya hanya kalau gaji periode ini belum dicatat di jurnal lain.${kosong ? ` ${kosong} akun belum dikenali dan perlu dipilih di form.` : ''}`}
      </span>
      <button type="button" disabled={run.status === 'draft' || !accounts.length} onClick={() => setBuka(true)} className="fin-btn-primary flex items-center gap-1.5 disabled:opacity-50"><BookOpen size={14} /> Buat Draft Jurnal</button>
      {buka && (
        <NewJournalEntryModal clientId={user.id} createdByName={user.nama || user.username || 'System'} fromFile heading={`Payroll ${periodLabel(run.period)}`} duplicate={{ entry, lines }}
          onCreated={() => { setVersi(v => v + 1); }} onClose={() => setBuka(false)} />
      )}
    </div>
  );
}
