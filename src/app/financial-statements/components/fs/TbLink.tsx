'use client';

import React from 'react';
import Link from 'next/link';
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { AlertTriangle, ArrowRight, CheckCircle2, Loader2 } from 'lucide-react';
import { useActiveClient } from '@/lib/activeClient';
import { useActivePeriod } from '@/lib/activePeriod';
import { kodeAkun } from '@/lib/accountCode';
import { fetchTbCheck, type TbStatementKey } from '@/lib/trialBalanceStore';
import { fmtRp } from './fsFormat';

// Hubungan laporan dengan Trial Balance: tanda cocok di panel ringkasan, penjelasan bila ada selisih, dan kode akun yang
// membuka akun itu di Trial Balance. Periodenya mengikuti filter bersama halaman Financial Statements.

export const TB_HREF = '/financial-statements/trial-balance';

/** Pencocokan untuk periode aktif. `full` = beserta daftar yang perlu dibereskan (halaman Trial Balance). */
export function useTbCheck(full = false) {
  const { activeClientId } = useActiveClient();
  const { period } = useActivePeriod();
  return useQuery({
    queryKey: ['fs', 'tb-check', activeClientId, period.start, period.end, full],
    queryFn: ({ signal }) => fetchTbCheck(activeClientId!, period.start, period.end, full, signal),
    enabled: !!activeClientId && period.start <= period.end,
    placeholderData: full ? keepPreviousData : undefined,
  });
}

const pill = 'mb-2 ml-1.5 inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] font-semibold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white/60';

/** Pil di samping status laporan (di atas panel hijau). */
export function TbPill({ statement }: { statement: TbStatementKey }) {
  const { data, isLoading, isError } = useTbCheck();
  if (isLoading) return <span className={`${pill} bg-white/10 text-white/60`}><Loader2 size={13} className="animate-spin" /> Checking the Trial Balance</span>;
  const s = data?.statements.find(x => x.key === statement);
  // Pencocokan gagal dimuat atau periode kosong: jangan menyatakan apa pun.
  if (isError || !s || !data?.has_data || s.needs_mapping) return null;
  return (
    <Link href={TB_HREF} title="Open the Trial Balance for this period" className={`${pill} ${s.matched ? 'bg-white/10 text-green-300 hover:bg-white/20' : 'bg-red-500/25 text-red-200 hover:bg-red-500/40'}`}>
      {s.matched ? <CheckCircle2 size={13} /> : <AlertTriangle size={13} />} {s.matched ? 'Matches the Trial Balance' : 'Differs from the Trial Balance'} <ArrowRight size={12} />
    </Link>
  );
}

/** Rincian selisih; tidak tampil bila cocok. */
export function TbMismatch({ statement }: { statement: TbStatementKey }) {
  const { data } = useTbCheck();
  const s = data?.statements.find(x => x.key === statement);
  if (!s || !data?.has_data || s.matched || s.needs_mapping) return null;
  return (
    <div role="alert" className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-800 print:hidden">
      <AlertTriangle size={16} className="mt-0.5 shrink-0" />
      <div className="space-y-1">
        <p className="font-semibold">This statement does not match the Trial Balance.</p>
        {s.figures.filter(f => Math.abs(f.difference) >= 1).map(f => (
          <p key={f.label} className="tabular-nums">{f.label}: {fmtRp(f.statement)} here, {fmtRp(f.trial_balance)} in the Trial Balance. Difference {fmtRp(f.difference)}.</p>
        ))}
        <p><Link href="/financial-statements/ledger" className="font-semibold underline">Open Ledger Check</Link> and run Check now to find the cause.</p>
      </div>
    </div>
  );
}

/** Kode akun di laporan -> akun itu di Trial Balance. */
export function TbCode({ code, className = 'font-mono text-[11px]' }: { code: string; className?: string }) {
  return (
    <Link href={`${TB_HREF}?${new URLSearchParams({ account: code })}`} title="Show this account in the Trial Balance" onClick={e => e.stopPropagation()}
      className={`${className} underline-offset-2 hover:text-neutral-900 hover:underline`}>{kodeAkun(code)}</Link>
  );
}
