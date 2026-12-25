'use client';

import React, { useState } from 'react';
import { toast } from 'sonner';
import { Ban, Pencil, RotateCcw } from 'lucide-react';
import NewJournalEntryModal from './NewJournalEntryModal';
import { useAuth } from '@/lib/auth';
import {
  listJeDraftLines, mapJeDraftLineToUi, runJeDraftAction, JE_ACTION_FROM, JE_ACTION_LEVEL, jeRoleLevel, canEditJe,
  type JeUiEntry, type JeUiLine,
} from '@/lib/journalEntryStore';

/** Reject (dengan alasan) / Reopen. Return true kalau berhasil. */
export async function rejectOrReopen(action: 'reject' | 'reopen', ids: string[]): Promise<boolean> {
  let reason: string | undefined;
  if (action === 'reject') {
    const input = window.prompt(`Reason for rejecting ${ids.length} journal entr${ids.length === 1 ? 'y' : 'ies'}:`);
    if (input === null) return false;
    reason = input.trim();
    if (!reason) { toast.error('A rejection reason is required.'); return false; }
  }
  try {
    const res = await runJeDraftAction(action, ids, { reason });
    if (res.done.length) toast.success(`${res.done.length} journal(s) ${action === 'reject' ? 'rejected' : 'reopened as draft'}`);
    if (res.skipped.length) toast.error(res.skipped.map(s => `${s.je_number ?? s.id}: ${s.reason}`).slice(0, 3).join('\n'));
    return res.done.length > 0;
  } catch (err) {
    toast.error(err instanceof Error ? err.message : 'Action failed');
    return false;
  }
}

/** Tombol perbaikan di panel detail: Edit, Reject, Reopen (mengikuti status & role). */
export default function JeFixActions({ entry }: { entry: JeUiEntry }) {
  const { user } = useAuth();
  const level = jeRoleLevel(user?.role);
  const can = (a: 'reject' | 'reopen') => level >= JE_ACTION_LEVEL[a] && JE_ACTION_FROM[a].includes(entry.status);
  const [editing, setEditing] = useState<{ entry: JeUiEntry; lines: JeUiLine[] } | null>(null);
  const btn = 'flex flex-1 items-center justify-center gap-1.5 whitespace-nowrap rounded-lg border bg-white px-3 py-1.5 text-xs font-semibold shadow-sm';

  const openEdit = async () => {
    try {
      const lines = [...(await listJeDraftLines(entry.id))].sort((a, b) => a.line_no - b.line_no).map(mapJeDraftLineToUi);
      setEditing({ entry, lines });
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to load journal lines');
    }
  };

  return (
    <>
      <div className="flex gap-2">
        {canEditJe(entry.status, level) && <button onClick={openEdit} className={`${btn} border-neutral-300 text-neutral-800 hover:border-neutral-700`}><Pencil size={12} /> Edit</button>}
        {can('reopen') && <button onClick={() => rejectOrReopen('reopen', [entry.id])} className={`${btn} border-neutral-300 text-neutral-800 hover:bg-neutral-50`}><RotateCcw size={12} /> Reopen</button>}
        {can('reject') && <button onClick={() => rejectOrReopen('reject', [entry.id])} className={`${btn} border-red-300 text-red-700 hover:bg-red-50`}><Ban size={12} /> Reject</button>}
      </div>
      {editing && user?.id && (
        <NewJournalEntryModal key={entry.id} clientId={user.id} createdByName={user.nama || user.username || 'System'} editing={editing} onClose={() => setEditing(null)} />
      )}
    </>
  );
}
