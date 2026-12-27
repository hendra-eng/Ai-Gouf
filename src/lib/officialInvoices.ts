'use client';

// Invoice AR & bill AP resmi (buku pembantu di backend) untuk Overview, Financial Analytics, dan Budget & Forecast.
// Angkanya sama dengan halaman Accounts Receivable / Payable. Sebelumnya halaman-halaman itu menebak piutang dari
// baris transaksi mentah (arBridge/apBridge), dan invoice tanpa keterangan pembayaran dianggap lunas.

import { useMemo } from 'react';
import { useActiveClient } from '@/lib/activeClient';
import type { Invoice } from '@/lib/mockData';
import { fetchArApDocs, todayIso, useArApData, type ArApDoc, type ArApSide } from '@/lib/receivablesPayablesStore';

const HARI = 86_400_000;
const selisihHari = (dari: string, ke: string) => Math.round((Date.parse(ke) - Date.parse(dari)) / HARI);

export function toInvoice(d: ArApDoc, hariIni: string = todayIso()): Invoice {
  const daysOverdue = d.outstanding > 0 ? Math.max(0, d.days_overdue) : 0;
  const status: Invoice['status'] = d.outstanding <= 0 ? 'Paid'
    : daysOverdue > 0 ? 'Overdue'
    : d.paid > 0 ? 'Partially Paid'
    : d.no_due_date ? 'Open'      // dari jurnal: jatuh temponya tidak diketahui
    : selisihHari(hariIni, d.due_date) <= 7 ? 'Due Soon' : 'Open';
  return {
    id: d.id, number: d.no, customerId: d.party, customerName: d.party, invoiceDate: d.date, dueDate: d.no_due_date ? '' : d.due_date,   // '' = belum punya jatuh tempo; jangan dianggap jatuh tempo di tanggal jurnal
    
    amount: d.total, paid: d.paid, outstanding: d.outstanding, daysOverdue, status,
    priority: status === 'Overdue' ? (daysOverdue > 45 ? 'Critical' : 'High') : status === 'Due Soon' ? 'Medium' : 'Low',
    accountManager: '—',
  };
}

/** Pembayaran yang belum dipasangkan (sisa negatif) mengurangi tagihan pihak yang sama, dari yang paling lama. Tanpa ini, aging
 *  menjumlahkan tagihannya saja dan bisa puluhan kali lebih besar daripada piutang / utang yang sebenarnya. */
export function pasangkanKredit(invoices: Invoice[]): Invoice[] {
  const kredit = new Map<string, number>();
  for (const i of invoices) if (i.outstanding < 0) kredit.set(i.customerId, (kredit.get(i.customerId) ?? 0) - i.outstanding);
  if (!kredit.size) return invoices;
  const sisa = new Map<string, number>();
  const tagihan = invoices.filter(i => i.outstanding > 0 && kredit.has(i.customerId)).sort((a, b) => a.invoiceDate.localeCompare(b.invoiceDate));
  for (const i of tagihan) {
    const ada = kredit.get(i.customerId)!;
    const pakai = Math.min(ada, i.outstanding);
    if (pakai <= 0) continue;
    kredit.set(i.customerId, Math.round((ada - pakai) * 100) / 100);
    sisa.set(i.id, Math.round((i.outstanding - pakai) * 100) / 100);
  }
  return invoices.map(i => {
    const s = sisa.get(i.id);
    if (s === undefined) return i;
    return { ...i, outstanding: s, paid: i.amount - s, daysOverdue: s > 0 ? i.daysOverdue : 0, status: s <= 0 ? 'Paid' : i.status === 'Overdue' ? 'Overdue' : 'Partially Paid' };
  });
}

/** Semua dokumen posted satu sisi per hari ini. `error` diisi kalau gagal; jangan tampilkan sebagai nol. */
export function useOfficialInvoices(side: ArApSide): { invoices: Invoice[]; loading: boolean; error: string | null; refresh: () => void } {
  const { activeClientId } = useActiveClient();
  const kid = activeClientId ? String(activeClientId) : null;
  const { data, loading, error, refresh } = useArApData<ArApDoc[]>(
    kid ? `official:${side}:${kid}` : null, s => fetchArApDocs(side, kid!, { include_journals: true }, s), [],
  );
  const invoices = useMemo(() => pasangkanKredit(data.map(d => toInvoice(d))), [data]);
  return { invoices, loading, error, refresh };
}

/** Sisa tagihan yang jatuh tempo hari ini s.d. 7 hari ke depan. */
export function dueWithinWeek(invoices: Invoice[], hariIni: string = todayIso()): number {
  return invoices.reduce((s, i) => {
    const h = selisihHari(hariIni, i.dueDate);
    return i.outstanding > 0 && h >= 0 && h <= 7 ? s + i.outstanding : s;
  }, 0);
}
