'use client';

import React from 'react';
import SimpleKpiCard, { kpiNote } from '@/components/shared/SimpleKpiCard';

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
  return <SimpleKpiCard label={label} value={count} icon={Icon} note={kpiNote(amount, pct, pctLabel)} onClick={onClick} active={active} title={active ? 'Click to show all' : `Show ${label} only`} />;
}