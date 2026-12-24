'use client';
import { Coins, Hourglass, Scale, Wallet, Zap } from 'lucide-react';
import React from 'react';
import dynamic from 'next/dynamic';

import { formatIDRFull } from '@/lib/financialData';
import { useCurrency } from '@/lib/currency';
import { useAnalyticsData } from '../lib/useAnalyticsData';
import SimpleKpiCard from '@/components/shared/SimpleKpiCard';

const LiquidityChartInner = dynamic(() => import('./LiquidityChartInner'), { ssr: false, loading: () => (
  <div className="h-52 animate-pulse bg-muted rounded-xl" />
) });

export default function LiquidityAnalytics() {
  const { fx } = useCurrency();
  const { liquidity, monthlyTrend, isSampleData } = useAnalyticsData();

  const currentRatio = liquidity.currentRatio.current;
  const quickRatio = liquidity.quickRatio.current;
  const cashRatio = liquidity.cashRatio.current;
  const workingCapital = liquidity.workingCapital.current;
  const cashRunway = Math.round(liquidity.cashRunwayMonths.current);

  const METRICS = [
    { label: 'Current Ratio', icon: Scale, value: currentRatio.toFixed(2), status: currentRatio >= 2 ? 'Healthy' : currentRatio >= 1.5 ? 'Watch' : 'Risk' },
    { label: 'Quick Ratio', icon: Zap, value: quickRatio.toFixed(2), status: quickRatio >= 1 ? 'Healthy' : quickRatio >= 0.8 ? 'Watch' : 'Risk' },
    { label: 'Cash Ratio', icon: Coins, value: cashRatio.toFixed(2), status: cashRatio >= 0.5 ? 'Healthy' : 'Watch' },
    { label: 'Working Capital', icon: Wallet, value: formatIDRFull(workingCapital), status: workingCapital > 0 ? 'Healthy' : 'Risk' },
    { label: 'Cash Runway', icon: Hourglass, value: `${cashRunway}mo`, status: cashRunway >= 6 ? 'Healthy' : 'Watch' },
  ];

  const overallHealthy = METRICS.every((m) => m.status === 'Healthy');

  return (
    <div className="card-base p-5">
      <div className="flex items-center justify-between mb-4">
        <div>
          <h3 data-zafeb-type="section-heading" className="text-lg font-semibold text-foreground">Liquidity Analysis</h3>
          <p data-zafeb-type="section-description" className="text-xs text-muted-foreground mt-0.5">
            {isSampleData ? 'Thresholds are internal targets, not universal financial advice (sample data)' : 'Thresholds are internal targets, not universal financial advice'}
          </p>
        </div>
        <span className={`text-xs font-semibold px-2.5 py-1 rounded-full border ${
          overallHealthy ? 'text-positive bg-positive-subtle border-positive/20' : 'text-warning bg-warning-subtle border-warning/20'
        }`}>
          {overallHealthy ? '✓ Healthy' : '⚠ Watch'}
        </span>
      </div>

      <div className="mb-4 grid grid-cols-1 gap-4 sm:grid-cols-2">
        {METRICS.map((m) => <SimpleKpiCard key={`liq-${m.label}`} label={m.label} value={fx(m.value)} icon={m.icon} note={m.status} danger={m.status === 'Risk'} />)}
      </div>

      <LiquidityChartInner monthlyTrend={monthlyTrend} />
    </div>
  );
}
