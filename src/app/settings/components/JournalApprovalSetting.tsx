'use client';

// Settings > Company: boleh/tidaknya pembuat jurnal meng-approve & mem-post jurnalnya sendiri.

import React, { useState } from 'react';
import { toast } from 'sonner';
import { useAuth } from '@/lib/auth';
import { jeRoleLevel } from '@/lib/journalEntryStore';
import { useActiveClient } from '@/lib/activeClient';
import { fetchJournalSetting, saveJournalSetting, useLoader, type JournalSetting } from '@/lib/settingsStore';

export default function JournalApprovalSetting() {
  const { user } = useAuth();
  const { activeClientId } = useActiveClient();
  const { data, setData, loading, error } = useLoader<JournalSetting | null>(activeClientId, fetchJournalSetting, null);
  const [saving, setSaving] = useState(false);
  if (!activeClientId) return null;

  const toggle = async (allow: boolean) => {
    setSaving(true);
    try {
      setData(await saveJournalSetting(activeClientId, { allow_self_approval: allow }));
      toast.success('Journal approval setting saved.');
    } catch (e) {
      toast.error('Failed to save setting', { description: e instanceof Error ? e.message : undefined });
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="mt-4 rounded-xl border border-neutral-300 bg-white p-4">
      <p className="text-sm font-semibold text-neutral-900">Manual transaction approval</p>
      <label className="mt-2 flex items-start gap-2 text-xs text-neutral-700">
        <input type="checkbox" checked={!!data?.allow_self_approval} disabled={loading || saving || !data || jeRoleLevel(user?.role) < 5} onChange={e => toggle(e.target.checked)} className="mt-0.5 accent-neutral-800" />
        <span>Allow creators to approve their own manual transactions (for small teams). Off = independent approval across Sales, Purchase, Cash & Bank, Journal Entry and Other manual approval. Existing configured bank auto-approval rules and Other no-approval templates remain separate. Posting requires Manager access.</span>
      </label>
      {error && <p className="mt-1 text-xs text-red-700">{String(error)}</p>}
    </div>
  );
}
