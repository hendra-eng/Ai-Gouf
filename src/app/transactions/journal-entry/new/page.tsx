'use client';

import React, { Suspense } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import { useAuth } from '@/lib/auth';
import { useActiveClient } from '@/lib/activeClient';
import { FormHeader, TransactionEditor } from '../../components/TransactionFormLayout';
import NewJournalEntryModal from '../components/NewJournalEntryModal';

const BASE = '/transactions/journal-entry';
const TAB_PATHS = { overview: '', source: '/source-data', transaction: '/transactions', preview: '/preview', exceptions: '/exceptions', posted: '/posted', controls: '/controls' } as const;

function NewJournalPage() {
  const router = useRouter();
  const params = useSearchParams();
  const { user, loading } = useAuth();
  const { activeClientId } = useActiveClient();
  const from = params.get('from') || 'transaction';
  const returnPath = BASE + (Object.prototype.hasOwnProperty.call(TAB_PATHS, from) ? TAB_PATHS[from as keyof typeof TAB_PATHS] : '/transactions');
  const close = () => router.replace(returnPath);
  if (loading || !user || !activeClientId) return (
    <TransactionEditor inline label="Add Journal Entry">
      <FormHeader title="Add Journal Entry" onBack={close} />
      <p className="rounded-xl border border-border bg-card p-4 text-sm text-muted-foreground">
        {loading ? 'Loading session…' : !user ? 'Sign in to create a journal entry.' : 'Select a company in the header to create a journal entry.'}
      </p>
    </TransactionEditor>
  );
  return <NewJournalEntryModal key={`${user.id}:${activeClientId}`} inline clientId={user.id}
    createdByName={user.nama || user.username || 'System'} onClose={close} />;
}

export default function Page() {
  return <Suspense fallback={<p className="p-6 text-sm text-muted-foreground">Loading form…</p>}><NewJournalPage /></Suspense>;
}
