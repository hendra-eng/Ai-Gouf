'use client';

// Kartu KPI Inventory: kartu standar aplikasi (sama dengan AR/AP).

import React from 'react';
import SimpleKpiCard, { kpiGridClass } from '@/components/shared/SimpleKpiCard';

export type InvTone = 'blue' | 'emerald' | 'amber' | 'red';

export interface InvKpiSpec {
  label: string;
  value: string;
  icon: React.ElementType;
  /** 'red' = angka merah bila tidak nol. */
  tone: InvTone;
  /** Keterangan kecil di bawah angka. */
  note?: React.ReactNode;
}

export function InvKpiCard({ label, value, icon, tone, note, loading }: InvKpiSpec & { loading?: boolean }) {
  return <SimpleKpiCard label={label} value={value} icon={icon} note={note} loading={loading} danger={tone === 'red' ? /[1-9]/.test(value) : undefined} />;
}

export function InvKpiRow({ cards, loading }: { cards: InvKpiSpec[]; loading?: boolean }) {
  return (
    <div className={kpiGridClass(cards.length)}>
      {cards.map(c => <InvKpiCard key={c.label} {...c} loading={loading} />)}
    </div>
  );
}
