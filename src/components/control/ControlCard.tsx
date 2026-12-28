'use client';

// Kartu "dibandingkan dengan Trial Balance" yang sama untuk AR, AP, Fixed Assets, dan Inventory:
// status, tiga angka (Trial Balance, halaman ini, selisih), hal yang perlu dikerjakan, dan penyebab selisihnya.

import React from 'react';
import Link from 'next/link';
import { AlertTriangle, CheckCircle2, ChevronDown, CircleDashed, Loader2 } from 'lucide-react';
import { rupiah } from '@/lib/receivablesPayablesStore';
import type { ControlStatus } from '@/lib/controlStore';

export const CONTROL_SETTINGS = '/settings/control-accounts';

export interface ControlNote { key: string; text: React.ReactNode; action?: { label: string; onClick?: () => void; href?: string } }

const btn = 'inline-flex shrink-0 items-center justify-center rounded-lg border border-neutral-300 bg-white px-2.5 py-1 text-xs font-semibold text-neutral-800 transition-colors hover:border-neutral-700 hover:bg-neutral-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-neutral-700';

function Figure({ label, value, tone }: { label: string; value: string; tone?: string }) {
  return (
    <div className="min-w-0">
      <p className="text-[11px] text-neutral-500">{label}</p>
      <p className={`whitespace-nowrap text-sm font-semibold tabular-nums ${tone ?? 'text-neutral-900'}`}>{value}</p>
    </div>
  );
}

/** Pengganti kartu selama angkanya dihitung, supaya tidak dikira tidak ada. */
export function ControlCardLoading() {
  return (
    <section aria-label="Comparison with the Trial Balance" aria-busy="true" className="relative rounded-lg border border-neutral-300 bg-white shadow-sm panel-top-line">
      <p className="flex items-center gap-2 px-5 py-4 text-sm text-neutral-600"><Loader2 size={16} className="shrink-0 animate-spin" /> Comparing with the Trial Balance…</p>
    </section>
  );
}

export default function ControlCard({ status, confirmed, ledger, subledger, difference, here, emptyHint, updating, notes = [], open, onToggle, children }: {
  status: ControlStatus; confirmed: boolean; ledger: number; subledger: number; difference: number;
  /** Nama angka di halaman ini, mis. "Vendor details". */
  here: string;
  /** Yang perlu dilakukan kalau Trial Balance bersaldo tetapi halaman ini kosong. */
  emptyHint: React.ReactNode;
  /** Angkanya sedang dihitung ulang sesudah ada yang disimpan. */
  updating?: boolean; notes?: ControlNote[]; open?: boolean; onToggle?: () => void; children?: React.ReactNode;
}) {
  const bad = status === 'difference' || status === 'no_details';
  const judul = status === 'matched' ? 'Matches the Trial Balance' : status === 'difference' ? 'Different from the Trial Balance'
    : status === 'no_details' ? 'No details yet' : status === 'not_set' ? 'Not compared with the Trial Balance yet' : 'No balance in the Trial Balance';
  const Icon = status === 'matched' ? CheckCircle2 : bad ? AlertTriangle : CircleDashed;
  const semua: ControlNote[] = [
    ...(status === 'not_set' ? [{ key: 'set', text: 'Choose which accounts belong to this page. If the company does not use it, leave it empty and save.', action: { label: 'Choose accounts', href: CONTROL_SETTINGS } }] : []),
    ...(status === 'no_details' && emptyHint ? [{ key: 'none', text: emptyHint }] : []),
    ...notes,
    ...(!confirmed && status !== 'not_set' ? [{ key: 'conf', text: 'The accounts compared here were suggested by the app. Check them once.', action: { label: 'Check accounts', href: CONTROL_SETTINGS } }] : []),
  ];
  return (
    <section aria-label="Comparison with the Trial Balance" className="relative rounded-lg border border-neutral-300 bg-white shadow-sm panel-top-line">
      <div className="flex flex-wrap items-center gap-x-8 gap-y-3 px-5 py-3.5">
        <p className="flex min-w-[15rem] flex-1 items-center gap-2 text-sm font-semibold text-neutral-900">
          <Icon size={17} className={`shrink-0 ${status === 'matched' ? 'text-emerald-600' : bad ? 'text-amber-600' : 'text-neutral-400'}`} /> {judul}
          {updating && <span role="status" className="ml-2 inline-flex items-center gap-1.5 text-xs font-normal text-neutral-500"><Loader2 size={13} className="animate-spin" /> Updating the figures…</span>}
        </p>
        {status !== 'not_set' && status !== 'empty' && (
          <div className="grid grid-cols-2 gap-x-8 gap-y-2 sm:grid-cols-3">
            <Figure label="Trial Balance" value={rupiah(ledger)} />
            <Figure label={here} value={rupiah(subledger)} />
            <Figure label="Difference" value={rupiah(difference)} tone={Math.abs(difference) >= 1 ? 'text-rose-600' : 'text-emerald-700'} />
          </div>
        )}
        {onToggle && bad && (
          <button type="button" aria-expanded={!!open} onClick={onToggle} className={btn}>
            {open ? 'Hide' : 'See what causes it'} <ChevronDown size={14} className={`ml-1 transition-transform ${open ? 'rotate-180' : ''}`} />
          </button>
        )}
      </div>
      {semua.length > 0 && (
        <ul className="divide-y divide-neutral-200 border-t border-neutral-200 text-xs text-neutral-700">
          {semua.map(n => (
            <li key={n.key} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 px-5 py-2.5">
              <span className="min-w-0 flex-1 basis-60">{n.text}</span>
              {n.action && (n.action.href ? <Link href={n.action.href} className={btn}>{n.action.label}</Link>
                : <button type="button" onClick={n.action.onClick} className={btn}>{n.action.label}</button>)}
            </li>
          ))}
        </ul>
      )}
      {open && bad && <div className="border-t border-neutral-300 px-5 py-3.5">{children}</div>}
    </section>
  );
}
