'use client';
import React from 'react';
import { useRouter } from 'next/navigation';
import { ArrowRightLeft, Banknote, BarChart3, Coins, Scale, TrendingUp, Trophy, Zap } from 'lucide-react';
import { useAnalyticsData } from '../lib/useAnalyticsData';
import SimpleKpiCard, { kpiGridClass } from '@/components/shared/SimpleKpiCard';

function fmtChange(delta: number, decimals = 1, suffix = 'pp'): string {
  const sign = delta >= 0 ? '+' : '';
  return `${sign}${delta.toFixed(decimals)}${suffix}`;
}

export default function AnalyticsKPICards() {
  const router = useRouter();
  const data = useAnalyticsData();
  const { margins, liquidity, solvency, growth, isSampleData, monthLabel, prevMonthLabel } = data;

  const CARDS = [
    { id: 'rev-growth', label: 'Revenue Growth', value: `${growth.revenue >= 0 ? '+' : ''}${growth.revenue.toFixed(1)}%`, prev: '', change: growth.revenue >= 0 ? 'Growing' : 'Declining', status: growth.revenue >= 0 ? 'positive' : 'negative', icon: TrendingUp, benchmark: '>10%', route: '/ai-financial-analyst?analysis=profit-decrease' },
    { id: 'gross-margin', label: 'Gross Margin', value: `${margins.gross.current.toFixed(1)}%`, prev: `${margins.gross.previous.toFixed(1)}%`, change: fmtChange(margins.gross.current - margins.gross.previous), status: margins.gross.current >= margins.gross.previous ? 'positive' : 'negative', icon: BarChart3, benchmark: '>40%', route: '/financial-statements/profit-loss' },
    { id: 'ebitda-margin', label: 'EBITDA Margin', value: `${margins.ebitda.current.toFixed(1)}%`, prev: `${margins.ebitda.previous.toFixed(1)}%`, change: fmtChange(margins.ebitda.current - margins.ebitda.previous), status: margins.ebitda.current >= margins.ebitda.previous ? 'positive' : 'negative', icon: Coins, benchmark: '>20%', route: '/financial-statements/profit-loss' },
    { id: 'net-margin', label: 'Net Margin', value: `${margins.net.current.toFixed(1)}%`, prev: `${margins.net.previous.toFixed(1)}%`, change: fmtChange(margins.net.current - margins.net.previous), status: margins.net.current >= margins.net.previous ? 'positive' : 'negative', icon: Banknote, benchmark: '>15%', route: '/financial-statements/profit-loss' },
    { id: 'current-ratio', label: 'Current Ratio', value: liquidity.currentRatio.current.toFixed(2), prev: liquidity.currentRatio.previous.toFixed(2), change: fmtChange(liquidity.currentRatio.current - liquidity.currentRatio.previous, 2, ''), status: liquidity.currentRatio.current >= liquidity.currentRatio.previous ? 'positive' : 'negative', icon: Scale, benchmark: '>2.0', route: '/ai-financial-analyst?analysis=cash-flow' },
    { id: 'quick-ratio', label: 'Quick Ratio', value: liquidity.quickRatio.current.toFixed(2), prev: liquidity.quickRatio.previous.toFixed(2), change: fmtChange(liquidity.quickRatio.current - liquidity.quickRatio.previous, 2, ''), status: liquidity.quickRatio.current >= liquidity.quickRatio.previous ? 'positive' : 'negative', icon: Zap, benchmark: '>1.0', route: '/ai-financial-analyst?analysis=cash-flow' },
    { id: 'debt-equity', label: 'Debt-to-Equity', value: solvency.debtToEquity.current.toFixed(2), prev: solvency.debtToEquity.previous.toFixed(2), change: fmtChange(solvency.debtToEquity.current - solvency.debtToEquity.previous, 2, ''), status: solvency.debtToEquity.current <= solvency.debtToEquity.previous ? 'positive' : 'negative', icon: ArrowRightLeft, benchmark: '<0.5', route: '/financial-statements/balance-sheet' },
    { id: 'roe', label: 'Return on Equity', value: `${margins.roe.current.toFixed(1)}%`, prev: `${margins.roe.previous.toFixed(1)}%`, change: fmtChange(margins.roe.current - margins.roe.previous), status: margins.roe.current >= margins.roe.previous ? 'positive' : 'negative', icon: Trophy, benchmark: '>15%', route: '/ai-financial-analyst?analysis=profit-decrease' },
  ];

  return (
    <div>
      {isSampleData && (
        <p className="text-xs text-muted-foreground mb-2">Showing sample data</p>
      )}
      <div className={kpiGridClass(CARDS.length)}>
        {CARDS.map((card) => (
          <SimpleKpiCard
            key={card.id} label={card.id === 'roe' || !monthLabel ? card.label : `${card.label}, ${monthLabel}`} value={card.value} icon={card.icon} onClick={() => router?.push(card.route)}
            note={<><b className={`font-semibold ${card.status === 'positive' ? 'text-emerald-600' : 'text-rose-600'}`}>{card.change}</b> {card.prev ? `from ${card.prev} in ${prevMonthLabel || 'the month before'}` : prevMonthLabel ? `since ${prevMonthLabel}` : ''}. Target {card.benchmark}</>}
          />
        ))}
      </div>
    </div>
  );
}
