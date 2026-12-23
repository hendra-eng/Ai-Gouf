'use client';

import React, { Suspense, useEffect, useState } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import { useAuth } from '@/lib/auth';
import { useActiveClient } from '@/lib/activeClient';
import { fetchBcOpenInvoices } from '@/lib/bankCashStore';
import { FormHeader, TransactionEditor } from '../../components/TransactionFormLayout';
import CashBankTransactionModal, { type BcPreset } from '../components/CashBankTransactionModal';

const BASE = '/transactions/bank-cash';
const TABS = ['overview', 'transactions', 'source-data', 'cash-payment', 'cash-receipt', 'reconciliation', 'journal-preview', 'exceptions', 'posted'];

function InvoiceEntry({ clientId, invoiceId, direction, close }: { clientId: string; invoiceId: string; direction: 'receipt' | 'payment'; close: () => void }) {
  const [preset, setPreset] = useState<BcPreset | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    fetchBcOpenInvoices(clientId, direction === 'receipt' ? 'sales' : 'purchase').then(rows => {
      if (!live) return;
      const invoice = rows.find(row => row.id === invoiceId);
      if (!invoice) { setError('Invoice is not available for this company.'); return; }
      const amount = Math.max(invoice.total - invoice.paid - invoice.in_process, 0);
      if (amount <= 0.005) { setError('No remaining amount is available for this invoice.'); return; }
      setPreset({ direction, invoiceId, amount, party: invoice.party || undefined });
    }).catch(e => { if (live) setError(e instanceof Error ? e.message : 'Unable to load invoice.'); });
    return () => { live = false; };
  }, [clientId, invoiceId, direction]);
  if (preset) return <CashBankTransactionModal inline open preset={preset} onClose={close} />;
  return <TransactionEditor inline label="Add Cash & Bank Transaction">
    <FormHeader title="Add Cash & Bank Transaction" onBack={close} />
    <p role={error ? 'alert' : 'status'} className="rounded-xl border border-border bg-card p-4 text-sm text-muted-foreground">{error || 'Loading invoice…'}</p>
  </TransactionEditor>;
}

function NewCashBankPage() {
  const router = useRouter();
  const params = useSearchParams();
  const { user, loading } = useAuth();
  const { activeClientId } = useActiveClient();
  const from = params.get('from') || 'journal-preview';
  const close = () => router.replace(`${BASE}/${TABS.includes(from) ? from : 'journal-preview'}`);
  const invoice = params.get('invoice');
  const direction = params.get('direction');
  if (loading || !user || !activeClientId) return (
    <TransactionEditor inline label="Add Cash & Bank Transaction">
      <FormHeader title="Add Cash & Bank Transaction" onBack={close} />
      <p className="rounded-xl border border-border bg-card p-4 text-sm text-muted-foreground">
        {loading ? 'Loading session…' : !user ? 'Sign in to create a cash/bank transaction.' : 'Select a company in the header to create a transaction.'}
      </p>
    </TransactionEditor>
  );
  if (invoice && (direction === 'receipt' || direction === 'payment')) {
    return <InvoiceEntry key={`${activeClientId}:${direction}:${invoice}`} clientId={String(activeClientId)} invoiceId={invoice} direction={direction} close={close} />;
  }
  return <CashBankTransactionModal key={String(activeClientId)} inline open onClose={close} />;
}

export default function Page() {
  return <Suspense fallback={<p className="p-6 text-sm text-muted-foreground">Loading form…</p>}><NewCashBankPage /></Suspense>;
}
