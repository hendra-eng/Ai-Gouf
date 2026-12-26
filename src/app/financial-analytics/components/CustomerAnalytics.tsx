'use client';

// Piutang per pelanggan dari buku pembantu AR (sama dengan halaman Accounts Receivable). Tanpa invoice: bagian ini tidak tampil.

import React, { useMemo } from 'react';
import Link from 'next/link';
import { Card } from '@/components/arap/arapSalesUi';
import { useOfficialInvoices } from '@/lib/officialInvoices';
import { rupiah } from '@/lib/receivablesPayablesStore';

const th = 'whitespace-nowrap border-y border-neutral-800 bg-neutral-300 px-3 py-2 text-xs font-bold text-black';

export default function CustomerAnalytics() {
  const { invoices, error } = useOfficialInvoices('ar');
  const rows = useMemo(() => {
    const per = new Map<string, { nama: string; tagihan: number; dibayar: number; sisa: number; telat: number }>();
    invoices.forEach(i => {
      const r = per.get(i.customerName) ?? { nama: i.customerName, tagihan: 0, dibayar: 0, sisa: 0, telat: 0 };
      if (i.amount > 0) { r.tagihan += i.amount; r.dibayar += i.paid; }
      r.sisa += i.outstanding; if (i.daysOverdue > 0) r.telat += i.outstanding;
      per.set(i.customerName, r);
    });
    return [...per.values()].sort((a, b) => b.tagihan - a.tagihan);
  }, [invoices]);
  const total = rows.reduce((t, r) => t + r.tagihan, 0);
  if (error || !rows.length) return null;
  return (
    <Card title="Customers" subtitle="Invoiced, paid, and still owed" action={<Link href="/accounts-receivable" className="text-xs font-semibold text-neutral-900 underline underline-offset-2">Open Accounts Receivable</Link>}>
      <div className="overflow-x-auto"><table className="w-full min-w-[680px] text-sm">
        <thead><tr>{['Customer', 'Invoiced', 'Share', 'Paid', 'Still owed', 'Overdue'].map((h, i) => <th key={h} className={`${th} ${i ? 'text-right' : 'text-left'}`}>{h}</th>)}</tr></thead>
        <tbody>{rows.slice(0, 10).map(r => (
          <tr key={r.nama} className="border-b border-neutral-300 tabular-nums"><td className="px-3 py-2.5">{r.nama}</td><td className="px-3 py-2.5 text-right">{rupiah(r.tagihan)}</td><td className="px-3 py-2.5 text-right text-neutral-600">{total ? (r.tagihan / total * 100).toFixed(1) : '0'}%</td><td className="px-3 py-2.5 text-right text-neutral-600">{rupiah(r.dibayar)}</td><td className="px-3 py-2.5 text-right font-semibold">{rupiah(r.sisa)}</td><td className={`px-3 py-2.5 text-right ${r.telat > 0 ? 'text-red-700' : 'text-neutral-500'}`}>{rupiah(r.telat)}</td></tr>
        ))}</tbody>
      </table></div>
      {rows.length > 10 && <p className="px-5 py-3 text-xs text-neutral-500">Showing the 10 largest of {rows.length} customers.</p>}
    </Card>
  );
}
