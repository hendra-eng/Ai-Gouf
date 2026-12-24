'use client';

// KPI halaman Fixed Assets: kartu standar aplikasi (sama dengan AR/AP).

import React from 'react';
import SimpleKpiCard, { kpiGridClass } from '@/components/shared/SimpleKpiCard';

export type FaKpiTone = 'emerald' | 'rose' | 'teal' | 'sky' | 'amber' | 'violet';

export interface FaKpiSpec {
  label: string;
  value: string;
  icon: React.ElementType;
  /** Topik KPI; semua kartu tampil monokrom. */
  tone: FaKpiTone;
  delta: React.ReactNode;
}

export function FaKpiGrid({ cards, loading }: { cards: FaKpiSpec[]; loading?: boolean; cols?: 4 | 5 | 6 }) {
  return (
    <div className={kpiGridClass(cards.length)}>
      {cards.map(c => <SimpleKpiCard key={c.label} label={c.label} value={c.value} icon={c.icon} note={c.delta} loading={loading} />)}
    </div>
  );
}
