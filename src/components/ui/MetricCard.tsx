'use client';
import React from 'react';
import SimpleKpiCard, { KpiDelta } from '@/components/shared/SimpleKpiCard';

interface MetricCardProps {
  label: string;
  /** Nominal lengkap, tanpa singkatan. */
  value: string;
  icon?: React.ElementType;
  /** null = tidak ada pembanding. */
  change: number | null;
  changePeriod: string;
  status?: 'positive' | 'negative' | 'warning' | 'neutral';
  subtitle?: string;
  onClick?: () => void;
}

/** Kartu KPI halaman Overview: kartu standar aplikasi dengan perubahan terhadap periode lalu. */
export default function MetricCard({ label, value, icon, change, changePeriod, status = 'neutral', subtitle, onClick }: MetricCardProps) {
  return (
    <SimpleKpiCard
      label={label} value={value} icon={icon} onClick={onClick}
      note={<>{change === null ? 'No comparison' : <KpiDelta value={change} text={Math.abs(change) >= 1000 ? '>999%' : undefined} good={status === 'positive' ? true : status === 'negative' ? false : change > 0} suffix={changePeriod} />}{subtitle && <> · {subtitle}</>}</>}
    />
  );
}
