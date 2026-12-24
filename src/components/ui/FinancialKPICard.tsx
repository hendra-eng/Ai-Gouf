'use client';
import React from 'react';
import SimpleKpiCard, { KpiDelta } from '@/components/shared/SimpleKpiCard';

interface FinancialKPICardProps {
  label: string;
  /** Nominal lengkap, tanpa singkatan. */
  value: string;
  icon?: React.ElementType;
  subValue?: string;
  change: number;
  changeLabel?: string;
  status?: 'positive' | 'negative' | 'warning' | 'neutral';
  onClick?: () => void;
  tooltip?: string;
}

/** Kartu KPI halaman Liabilities & Equity: kartu standar aplikasi (sama dengan AR/AP). */
export default function FinancialKPICard({ label, value, icon, subValue, change, changeLabel, status = 'neutral', onClick, tooltip }: FinancialKPICardProps) {
  const good = status === 'negative' || status === 'warning' ? false : change >= 0;
  return (
    <SimpleKpiCard
      label={label} value={value} icon={icon} onClick={onClick} title={tooltip}
      note={<><KpiDelta value={change} good={good} suffix={changeLabel} />{subValue && <> · {subValue}</>}</>}
    />
  );
}
