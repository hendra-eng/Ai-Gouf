'use client';

import ZafebSelect from '@/components/shared/ZafebSelect';
import React, { useState } from 'react';
import { toast } from 'sonner';
import { useAuth } from '@/lib/auth';
import { useActiveClient } from '@/lib/activeClient';
import {
  ADJ_CATEGORIES, JE_LEVEL_APPROVE, jeRoleLevel, setJeAdjustment, setJeAdjustmentCategory, type JeUiEntry,
} from '@/lib/journalEntryStore';
import { createReversalFor } from '@/lib/jeAdjustment';

// Penanda "ADJ" untuk jurnal penyesuaian (adjusting entry). Adjustment = Journal Entry biasa yang ditandai,
// jadi ikut GL / Trial Balance / laporan seperti jurnal lain; tanda, kategori, dan reversal hanya klasifikasi / jurnal biasa.
export default function JeAdjBadge({
  show, category, reversalOf, className = '',
}: { show: boolean; category?: string; reversalOf?: string; className?: string }) {
  if (!show) return null;
  return (
    <span className={`inline-flex items-center gap-1 ${className}`}>
      <span
        title={category ? `Adjusting entry · ${category}` : 'Adjusting entry (period-end adjustment)'}
        className="inline-flex items-center rounded border border-violet-300 bg-violet-100 px-1.5 py-px text-[10px] font-bold leading-4 tracking-wide text-violet-800"
      >
        ADJ
      </span>
      {reversalOf && (
        <span
          title={`Reversal of ${reversalOf}`}
          className="inline-flex items-center rounded border border-amber-300 bg-amber-100 px-1.5 py-px text-[10px] font-bold leading-4 tracking-wide text-amber-900"
        >
          REV
        </span>
      )}
    </span>
  );
}

/** Opsi filter "Type" untuk JeFilterSelect / dropdown serupa: semua / regular / adjustment / adjustment per kategori. */
export const JE_TYPE_OPTIONS = [
  { value: 'All', label: 'All Types' },
  { value: 'regular', label: 'Regular' },
  { value: 'adjustment', label: 'Adjustment' },
  ...ADJ_CATEGORIES.map(c => ({ value: `adj:${c}`, label: `Adjustment · ${c}` })),
];

export function matchesJeType(entry: { isAdjustment: boolean; adjustmentCategory?: string }, filter: string): boolean {
  if (filter === 'adjustment') return entry.isAdjustment;
  if (filter === 'regular') return !entry.isAdjustment;
  if (filter.startsWith('adj:')) return entry.isAdjustment && (entry.adjustmentCategory || '') === filter.slice(4);
  return true;
}

/**
 * Kontrol adjustment di panel detail satu jurnal: tandai / lepas, pilih kategori, dan buat jurnal pembalik.
 * Hanya tampil untuk Supervisor ke atas (sama dengan aturan edit di backend).
 * Tanda & kategori hanya klasifikasi: angka jurnal tidak berubah. Reversal membuat jurnal DRAFT baru (harus di-approve & post).
 */
export function JeAdjToggle({
  entry, onChanged,
}: { entry: JeUiEntry; onChanged?: (isAdjustment: boolean, category: string) => void }) {
  const { user } = useAuth();
  const { activeClientId } = useActiveClient();
  const [busy, setBusy] = useState(false);
  if (jeRoleLevel(user?.role) < JE_LEVEL_APPROVE) return null;

  const next = !entry.isAdjustment;
  const toggle = async () => {
    setBusy(true);
    try {
      await setJeAdjustment(entry.id, next);
      onChanged?.(next, next ? entry.adjustmentCategory : '');
      toast.success(next ? 'Marked as adjusting entry' : 'Adjusting entry mark removed', { description: entry.jeNumber });
    } catch (e) {
      toast.error('Failed to update journal type', { description: e instanceof Error ? e.message : undefined });
    } finally {
      setBusy(false);
    }
  };

  const changeCategory = async (cat: string) => {
    setBusy(true);
    try {
      await setJeAdjustmentCategory(entry.id, cat);
      onChanged?.(true, cat);
      toast.success(cat ? `Category: ${cat}` : 'Category removed', { description: entry.jeNumber });
    } catch (e) {
      toast.error('Failed to update category', { description: e instanceof Error ? e.message : undefined });
    } finally {
      setBusy(false);
    }
  };

  const btn = 'w-full rounded-lg border border-neutral-300 bg-white px-3 py-1.5 text-xs font-semibold text-neutral-800 shadow-sm transition-colors hover:border-neutral-700 hover:bg-neutral-50 disabled:cursor-not-allowed disabled:opacity-50';
  return (
    <div className="space-y-2">
      <button type="button" onClick={toggle} disabled={busy} className={btn}>
        {busy ? 'Saving…' : next ? 'Mark as Adjusting Entry' : 'Remove Adjusting Mark'}
      </button>
      {entry.isAdjustment && (
        <>
          <label className="block text-[11px] text-neutral-500">
            Adjustment category
            <ZafebSelect
              value={entry.adjustmentCategory}
              disabled={busy}
              onChange={e => changeCategory(e.target.value)}
              className="mt-0.5 w-full rounded-lg border border-neutral-300 bg-white px-2 py-1.5 text-xs text-neutral-900 disabled:opacity-50"
            >
              <option value="">— No category —</option>
              {ADJ_CATEGORIES.map(c => <option key={c} value={c}>{c}</option>)}
            </ZafebSelect>
          </label>
        </>
      )}
    </div>
  );
}

/** Tombol Reversal untuk jurnal Posted (semua jenis). Membuat jurnal DRAFT dengan debit/kredit dibalik. */
export function JeReversalButton({ entry, all, onCreated }: { entry: JeUiEntry; all: JeUiEntry[]; onCreated?: () => void }) {
  const { user } = useAuth();
  const { activeClientId } = useActiveClient();
  const [busy, setBusy] = useState(false);
  const [date, setDate] = useState(() => new Date().toLocaleDateString('en-CA'));
  if (entry.status !== 'posted' || jeRoleLevel(user?.role) < JE_LEVEL_APPROVE) return null;

  const existing = all.find(e => e.reversalOf === entry.jeNumber && e.status !== 'rejected');
  if (existing) {
    return <p className="text-[11px] text-neutral-500">Reversed by <span className="font-semibold text-neutral-800">{existing.jeNumber}</span> ({existing.status})</p>;
  }

  const reverse = async () => {
    if (!window.confirm(`Create a reversal journal for ${entry.jeNumber} dated ${date}?\n\nIt is created as a draft and must be approved and posted.`)) return;
    setBusy(true);
    try {
      const r = await createReversalFor(entry, { clientId: user?.id ?? null, managementClientId: activeClientId, createdByName: user?.nama || user?.username }, undefined, date);
      toast.success('Reversal journal created (draft)', { description: `${r.jeNumber} · ${r.date}` });
      onCreated?.();
    } catch (e) {
      toast.error('Failed to create reversal', { description: e instanceof Error ? e.message : undefined });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-1.5">
      <label className="block text-[11px] text-neutral-500">
        Reversal date
        <input type="date" value={date} onChange={e => setDate(e.target.value)} className="mt-0.5 w-full rounded-lg border border-neutral-300 bg-white px-2 py-1.5 text-xs text-neutral-900" />
      </label>
      <button type="button" onClick={reverse} disabled={busy || !date} className="w-full rounded-lg border border-neutral-300 bg-white px-3 py-1.5 text-xs font-semibold text-neutral-800 shadow-sm hover:border-neutral-700 hover:bg-neutral-50 disabled:opacity-50">
        {busy ? 'Creating…' : 'Create Reversal'}
      </button>
    </div>
  );
}
