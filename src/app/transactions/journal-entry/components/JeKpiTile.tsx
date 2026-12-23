'use client';

import React from 'react';

// Kartu KPI JE Transaction -- desain sama dengan KpiTile di Journal Preview (JE) / JournalKpiTile di Sales Preview:
// garis aksen biru tipis, label + ikon kecil netral, angka text-lg, bar proporsi. Baris nominal (Rp) tetap
// ditampilkan di bawah angka, seperti SalesKpiTile di Sales Transaction.
export type KpiTone = 'slate' | 'amber' | 'green' | 'sky';

export default function JeKpiTile({ label, count, amount, pct, pctLabel, icon: Icon, active, onClick }: {
  label: string;
  count: number;
  amount: string;
  pct: number;
  pctLabel: string;
  tone?: KpiTone;
  icon: React.ElementType;
  active?: boolean;
  onClick?: () => void;
}) {
  const p = Math.min(100, Math.max(0, Math.round(Number.isFinite(pct) ? pct : 0)));
  return (
    <div
      role="button" tabIndex={0} aria-pressed={active} onClick={onClick}
      onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onClick?.(); } }}
      title={active ? 'Click to show all' : `Show ${label} only`}
      className={`relative cursor-pointer overflow-hidden rounded-[10px] border bg-white p-4 pt-5 shadow-sm transition-[border-color,box-shadow] duration-200 hover:border-neutral-700 ${active ? 'border-blue-600 ring-2 ring-blue-600' : 'border-neutral-300'}`}
    >
      <span className="absolute inset-x-0 top-0 h-0.5 bg-blue-600" />
      <div className="relative flex items-start justify-between gap-2">
        <p data-zafeb-type="kpi-label" className="min-w-0 truncate text-xs font-semibold uppercase tracking-wide text-neutral-700" title={label}>{label}</p>
        <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-neutral-50">
          <Icon size={16} className="text-neutral-600" />
        </span>
      </div>
      <p data-zafeb-type="kpi-compact" className="relative mt-1 truncate text-lg font-semibold tabular-nums tracking-tight text-neutral-900">{count.toLocaleString('id-ID')}</p>
      <p className="relative h-4 truncate text-[11px] font-medium text-neutral-500">{amount}</p>
      <div className="relative mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-neutral-200">
        <div className="h-full rounded-full bg-blue-600" style={{ width: `${p > 0 ? Math.max(p, 3) : 0}%` }} />
      </div>
      <p className="relative mt-1 truncate text-[11px] font-semibold text-neutral-700">{p}% {pctLabel}</p>
    </div>
  );
}