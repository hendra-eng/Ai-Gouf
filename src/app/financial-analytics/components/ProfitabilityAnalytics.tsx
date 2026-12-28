'use client';
import { History, Percent, Target } from 'lucide-react';
import React, { useState } from 'react';
import dynamic from 'next/dynamic';
import { useRouter } from 'next/navigation';
import Icon from '@/components/ui/AppIcon';
import { useAnalyticsData } from '../lib/useAnalyticsData';
import SimpleKpiCard from '@/components/shared/SimpleKpiCard';

const ProfitabilityChartInner = dynamic(() => import('./ProfitabilityChartInner'), { ssr: false, loading: () => (
  <div className="h-52 animate-pulse bg-muted rounded-xl" />
) });

const METRICS = ['Gross Margin', 'EBITDA Margin', 'EBIT Margin', 'Net Margin', 'ROA', 'ROE'];

export default function ProfitabilityAnalytics() {
  const router = useRouter();
  const [metric, setMetric] = useState('Net Margin');
  const data = useAnalyticsData();
  const { margins, monthlyTrend, periodLabel, isSampleData } = data;

  const BENCHMARK: Record<string, number> = { 'Gross Margin': 40, 'EBITDA Margin': 20, 'EBIT Margin': 18, 'Net Margin': 15, 'ROA': 10, 'ROE': 15 };
  const VALUES: Record<string, { current: number; previous: number }> = {
    'Gross Margin': margins.gross, 'EBITDA Margin': margins.ebitda, 'EBIT Margin': margins.ebit,
    'Net Margin': margins.net, 'ROA': margins.roa, 'ROE': margins.roe,
  };

  const val = VALUES[metric];

  return (
    <div className="card-base p-5">
      <div className="flex items-center justify-between mb-4">
        <div>
          <h3 data-zafeb-type="section-heading" className="text-lg font-semibold text-foreground">Profitability Analysis</h3>
          <p data-zafeb-type="section-description" className="text-xs text-muted-foreground mt-0.5">
            {isSampleData ? 'Monthly trend · FY 2026 (sample data)' : `Monthly trend · ${periodLabel}`}
          </p>
        </div>
        <button
          onClick={() => router?.push('/ai-financial-analyst?analysis=profit-decrease')}
          className="flex items-center gap-1.5 text-xs text-muted-foreground hover:text-foreground transition-colors"
        >
          <Icon name="ArrowTopRightOnSquareIcon" size={14} />
          Drill Down
        </button>
      </div>

      {/* Metric switcher */}
      <div className="flex w-fit max-w-full flex-wrap gap-0.5 mb-4 rounded-lg border border-neutral-300 bg-neutral-100 p-[3px]">
        {METRICS.map((m) => (
          <button
            key={`prof-${m}`}
            onClick={() => setMetric(m)}
            className={`px-2.5 py-1 rounded-lg text-xs font-medium transition-all ${
              m === metric ? 'bg-white font-semibold text-neutral-900 shadow-sm' : 'text-neutral-600 hover:text-neutral-900'
            }`}
          >
            {m}
          </button>
        ))}
      </div>

      {/* Summary row */}
      <div className="mb-4 grid grid-cols-1 gap-4 sm:grid-cols-3">
        <SimpleKpiCard label="Current" value={`${val.current.toFixed(1)}%`} icon={Percent} note={val.current >= (BENCHMARK[metric] || 0) ? 'On target' : 'Below target'} />
        <SimpleKpiCard label={isSampleData ? 'Previous' : 'Prev. Month'} value={`${val.previous.toFixed(1)}%`} icon={History} note="Comparison" />
        <SimpleKpiCard label="Internal Target" value={`>${BENCHMARK[metric]}%`} icon={Target} note="Benchmark" />
      </div>

      <ProfitabilityChartInner metric={metric} monthlyTrend={monthlyTrend} benchmark={BENCHMARK[metric] || 15} />
    </div>
  );
}
