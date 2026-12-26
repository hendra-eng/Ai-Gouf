'use client';
import React from 'react';
import { useRouter } from 'next/navigation';

import { rupiahShort } from '@/lib/receivablesPayablesStore';
import { useCurrency } from '@/lib/currency';
import { useAnalyticsData } from '../lib/useAnalyticsData';

export default function RevenueDrivers() {
  const router = useRouter();
  const { fx } = useCurrency();
  const { revenueByCategory, monthLabel, prevMonthLabel } = useAnalyticsData();

  const items = revenueByCategory.map((c) => ({ id: c.id, name: c.name, revenue: c.current * 1_000_000, growth: c.growth, contribution: c.contribution, previous: c.previous * 1_000_000 }));
  const maxRevenue = Math.max(1, ...items.map((i) => i.revenue));

  return (
    <div className="card-base p-5">
      <div className="flex items-center justify-between mb-4">
        <div>
          <h3 data-zafeb-type="section-heading" className="text-lg font-semibold text-foreground">Revenue Drivers</h3>
          <p data-zafeb-type="section-description" className="text-xs text-muted-foreground mt-0.5">
            {monthLabel} compared with {prevMonthLabel || 'the month before'}, largest first
          </p>
        </div>
      </div>

      <div className="space-y-2">
        {items.length === 0 && (
          <div className="text-xs text-muted-foreground py-6 text-center">
            No data yet.
          </div>
        )}
        {items.map((item) => {
          const barWidth = (item.revenue / maxRevenue) * 100;
          const isPositive = item.growth >= 0;
          return (
            <div
              key={item.id}
              className="group cursor-pointer rounded-xl p-3 hover:bg-muted/40 transition-colors border border-transparent hover:border-border"
              onClick={() => router?.push('/reports/general-ledger')}
            >
              <div className="flex items-center gap-3 mb-2">
                <span className="text-sm font-medium text-foreground flex-1 truncate">{item.name}</span>
                <span className={`text-xs font-semibold tabular-nums flex-shrink-0 ${isPositive ? 'text-positive' : 'text-negative'}`}>
                  {isPositive ? '+' : ''}{item.growth.toFixed(1)}%
                </span>
                <span className="text-xs text-muted-foreground tabular-nums flex-shrink-0 w-12 text-right">{item.contribution.toFixed(1)}%</span>
                <span className="text-sm font-semibold tabular-nums text-foreground flex-shrink-0 w-20 text-right">{fx(rupiahShort(item.revenue))}</span>
              </div>
              <div className="h-1.5 bg-muted rounded-full overflow-hidden">
                <div
                  className="h-full rounded-full bg-primary/60 transition-all duration-500"
                  style={{ width: `${barWidth}%` }}
                />
              </div>
              <div className="flex items-center justify-between mt-1">
                <span className="text-2xs text-muted-foreground">Prev: {fx(rupiahShort(item.previous))}</span>
                <button
                  onClick={(e) => {
                    e.stopPropagation();
                    router?.push('/reports/general-ledger');
                  }}
                  className="text-2xs text-primary opacity-0 group-hover:opacity-100 transition-opacity"
                >
                  Open ledger
                </button>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}