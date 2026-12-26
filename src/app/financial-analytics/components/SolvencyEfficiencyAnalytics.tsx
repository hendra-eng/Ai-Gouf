'use client';
import { ArrowRightLeft, CalendarClock, Clock, FileText, Percent, RefreshCw, Repeat, ShieldCheck } from 'lucide-react';
import { useTabSuara } from '@/lib/tabSuara';
import React, { useState } from 'react';
import dynamic from 'next/dynamic';

import { formatIDRFull } from '@/lib/financialData';
import { useCurrency } from '@/lib/currency';
import { useAnalyticsData } from '../lib/useAnalyticsData';
import SimpleKpiCard from '@/components/shared/SimpleKpiCard';

const SolvencyChartInner = dynamic(() => import('./SolvencyChartInner'), { ssr: false, loading: () => (
  <div className="h-44 animate-pulse bg-muted rounded-xl" />
) });

type TabType = 'solvency' | 'efficiency';

export default function SolvencyEfficiencyAnalytics() {
  const { fx } = useCurrency();
  const [tab, setTab] = useState<TabType>('solvency');
  useTabSuara(['solvency', 'efficiency'], (k) => setTab(k as TabType)); // perintah suara Neo
  const { solvency, efficiency, monthlyTrend, isSampleData } = useAnalyticsData();

  const SOLVENCY = [
    { label: 'Debt-to-Equity', icon: ArrowRightLeft, value: solvency.debtToEquity.current.toFixed(2), sub: solvency.debtToEquity.current < 0.5 ? 'Low leverage' : solvency.debtToEquity.current < 1 ? 'Moderate leverage' : 'High leverage' },
    { label: 'Debt Ratio', icon: Percent, value: solvency.debtRatio.current.toFixed(3), sub: 'Assets financed by debt' },
    { label: 'Interest Coverage', icon: ShieldCheck, value: Number.isFinite(solvency.interestCoverage.current) ? `${solvency.interestCoverage.current.toFixed(1)}x` : '—', sub: Number.isFinite(solvency.interestCoverage.current) ? 'EBITDA / Interest' : 'No interest expense' },
    { label: 'Total Liabilities', icon: FileText, value: formatIDRFull(solvency.totalDebt.current), sub: 'Current + Non-Current' },
  ];

  const EFFICIENCY = [
    { label: 'Asset Turnover', icon: RefreshCw, value: `${efficiency.assetTurnover.current.toFixed(2)}x`, sub: 'Revenue / Assets' },
    { label: 'DSO', icon: Clock, value: `${Math.round(efficiency.dso.current)}d`, sub: 'Days Sales Outstanding' },
    { label: 'DPO', icon: CalendarClock, value: `${Math.round(efficiency.dpo.current)}d`, sub: 'Days Payable Outstanding' },
    { label: 'Cash Conv. Cycle', icon: Repeat, value: `${Math.round(efficiency.cashConversionCycle.current)}d`, sub: 'DSO - DPO' },
  ];

  const items = tab === 'solvency' ? SOLVENCY : EFFICIENCY;

  return (
    <div className="card-base p-5">
      <div className="flex items-center justify-between mb-4">
        <h3 data-zafeb-type="section-heading" className="text-lg font-semibold text-foreground">
          {tab === 'solvency' ? 'Solvency Analysis' : 'Operational Efficiency'}
        </h3>
        <div className="flex items-center bg-muted border border-border rounded-lg p-0.5">
          {(['solvency', 'efficiency'] as TabType[]).map((t) => (
            <button
              key={`solvtab-${t}`}
              onClick={() => setTab(t)}
              className={`px-3 py-1.5 rounded-md text-xs font-medium transition-all ${
                t === tab ? 'bg-card text-foreground shadow-card' : 'text-muted-foreground hover:text-foreground'
              }`}
            >
              {t === 'solvency' ? 'Solvency' : 'Efficiency'}
            </button>
          ))}
        </div>
      </div>
      {isSampleData && (
        <p className="text-xs text-muted-foreground -mt-2 mb-3">Showing sample data</p>
      )}

      <div className="mb-4 grid grid-cols-1 gap-4 sm:grid-cols-2">
        {items.map((item) => <SimpleKpiCard key={`solv-${item.label}`} label={item.label} value={fx(item.value)} icon={item.icon} note={fx(item.sub)} />)}
      </div>

      <SolvencyChartInner mode={tab} monthlyTrend={monthlyTrend} />
    </div>
  );
}