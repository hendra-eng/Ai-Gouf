'use client';

// Settings > Company: boleh/tidaknya pembuat jurnal meng-approve & mem-post jurnalnya sendiri.

import React, { useState } from 'react';
import { toast } from 'sonner';
import { useActiveClient } from '@/lib/activeClient';
import { fetchJournalSetting, saveJournalSetting, useLoader, type JournalSetting } from '@/lib/settingsStore';

export default function JournalApprovalSetting() {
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
      <p className="text-sm font-semibold text-neutral-900">Journal Entry approval</p>
      <label className="mt-2 flex items-start gap-2 text-xs text-neutral-700">
        <input type="checkbox" checked={!!data?.allow_self_approval} disabled={loading || saving || !data} onChange={e => toggle(e.target.checked)} className="mt-0.5 accent-neutral-800" />
        <span>Allow the creator to approve and post their own journals (for small teams). Off = another user must approve and post.</span>
      </label>
      {error && <p className="mt-1 text-xs text-red-700">{String(error)}</p>}
    </div>
  );
}
