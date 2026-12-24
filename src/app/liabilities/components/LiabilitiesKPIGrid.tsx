'use client';
import React from 'react';
import { CalendarClock, Clock, FileText, Hourglass, Landmark, ReceiptText, Scale, Wallet } from 'lucide-react';
import { kpiGridClass } from '@/components/shared/SimpleKpiCard';
import FinancialKPICard from '@/components/ui/FinancialKPICard';
import { useCurrency } from '@/lib/currency';
import type { LiabKpiCard } from '../lib/useLiabilitiesData';

// [UBAH] Data contoh di bawah cuma FALLBACK -- lihat LiabilitiesContent.tsx
// (useLiabilitiesData()) untuk sumber data ASLI client aktif.
const KPI_ICON: Record<string, React.ElementType> = {
  'TOTAL LIABILITIES': FileText,
  'CURRENT LIABILITIES': Clock,
  'NON-CURRENT LIABILITIES': CalendarClock,
  'ACCOUNTS PAYABLE': Wallet,
  'TAX PAYABLE': ReceiptText,
  'SHORT-TERM DEBT': Hourglass,
  'LONG-TERM DEBT': Landmark,
  'TOTAL DEBT': Scale,
};

const ZERO_SPARK: { v: number }[] = Array(8).fill({ v: 0 });

const mockKpiCards: LiabKpiCard[] = [
  { label: 'TOTAL LIABILITIES', value: 'Rp 0', subValue: '', change: 0, changeLabel: 'vs prev period', sparkData: ZERO_SPARK, status: 'neutral' },
  { label: 'CURRENT LIABILITIES', value: 'Rp 0', subValue: '', change: 0, changeLabel: 'vs prev period', sparkData: ZERO_SPARK, status: 'neutral' },
  { label: 'NON-CURRENT LIABILITIES', value: 'Rp 0', subValue: '', change: 0, changeLabel: 'vs prev period', sparkData: ZERO_SPARK, status: 'neutral' },
  { label: 'ACCOUNTS PAYABLE', value: 'Rp 0', subValue: '', change: 0, changeLabel: 'vs prev period', sparkData: ZERO_SPARK, status: 'neutral' },
  { label: 'TAX PAYABLE', value: 'Rp 0', subValue: '', change: 0, changeLabel: 'vs prev period', sparkData: ZERO_SPARK, status: 'neutral' },
  { label: 'SHORT-TERM DEBT', value: 'Rp 0', subValue: 'Due within 12 months', change: 0, changeLabel: 'vs prev period', sparkData: ZERO_SPARK, status: 'neutral' },
  { label: 'LONG-TERM DEBT', value: 'Rp 0', subValue: 'Maturity > 12 months', change: 0, changeLabel: 'vs prev period', sparkData: ZERO_SPARK, status: 'neutral' },
  { label: 'TOTAL DEBT', value: 'Rp 0', subValue: '', change: 0, changeLabel: 'vs prev period', sparkData: ZERO_SPARK, status: 'neutral' },
];

export default function LiabilitiesKPIGrid({ cards }: { cards?: LiabKpiCard[] }) {
  const { fx } = useCurrency();
  const kpiCards = cards && cards.length > 0 ? cards : mockKpiCards;
  return (
    <div className={`${kpiGridClass(kpiCards.length)} mb-6`}>
      {kpiCards.map((kpi, i) => (
        <FinancialKPICard key={`liab-kpi-${i}`} label={kpi.label} icon={KPI_ICON[kpi.label]} change={kpi.change} changeLabel={kpi.changeLabel} status={kpi.status} value={fx(kpi.value)} subValue={fx(kpi.subValue)} />
      ))}
    </div>
  );
}