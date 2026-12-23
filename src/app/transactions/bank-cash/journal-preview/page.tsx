'use client';

import React, { Suspense } from 'react';
import { useSearchParams } from 'next/navigation';
import CashBankJournalPreview from '../components/CashBankJournalPreview';

// Tab bar (CashBankTabs) dirender di dalam CashBankJournalPreview supaya tombol
// Approve All / Post All bisa tampil di baris tab, sama seperti Journal Preview Purchase.
export default function CashBankJournalPreviewPage() {
  return <Suspense fallback={<p>Loading journal preview…</p>}><Preview /></Suspense>;
}
function Preview() { const p=useSearchParams(); return <CashBankJournalPreview key={p.get("tx")||"queue"} initialId={p.get("tx")}/>; }