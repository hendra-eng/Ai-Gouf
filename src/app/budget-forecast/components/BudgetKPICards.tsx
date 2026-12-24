'use client';
import React from 'react';
import { toast } from 'sonner';
import { Banknote, BarChart3, Coins, Package, ReceiptText, RefreshCw, Scale, TrendingUp } from 'lucide-react';
import { formatIDRFull, calcVariance } from '@/lib/financialData';
import { useCurrency } from '@/lib/currency';
import { useBudgetData } from '../lib/budgetBridge';
import SimpleKpiCard, { KpiDelta, kpiGridClass } from '@/components/shared/SimpleKpiCard';

export default function BudgetKPICards() {
  const { fx } = useCurrency();
  const { lines, kpis } = useBudgetData();

  const CARDS: { id: string; label: string; actual: number; budget: number; forecast: number; icon: React.ElementType; invertVariance?: boolean }[] = [
    { id: 'rev-budget', label: 'Revenue Budget', ...lines.revenue, icon: Banknote },
    { id: 'ebitda-budget', label: 'EBITDA Budget', ...lines.ebitda, icon: BarChart3 },
    { id: 'net-profit-budget', label: 'Net Profit Budget', ...lines.netProfit, icon: TrendingUp },
    { id: 'cogs-budget', label: 'COGS Budget', ...lines.cogs, icon: Package, invertVariance: true },
    { id: 'opex-budget', label: 'OpEx Budget', ...lines.operatingExpenses, icon: ReceiptText, invertVariance: true },
    { id: 'gross-profit-budget', label: 'Gross Profit Budget', ...lines.grossProfit, icon: Coins },
    { id: 'rev-forecast', label: 'Revenue Full-Year Forecast', ...lines.revenue, icon: RefreshCw },
    { id: 'total-variance', label: 'Total Budget Variance', actual: kpis.totalActual, budget: kpis.totalBudget, forecast: lines.revenue.forecast, icon: Scale },
  ];

  return (
    <div className={kpiGridClass(CARDS.length)}>
      {CARDS.map((card) => {
        const { diff, pct } = calcVariance(card.actual, card.budget);
        const isPositive = card.invertVariance ? diff <= 0 : diff >= 0;
        const rp = (v: number) => fx(formatIDRFull(v));
        return (
          <SimpleKpiCard
            key={card.id} label={card.label} value={rp(card.actual)} icon={card.icon}
            title={`Budget ${rp(card.budget)} · Forecast ${rp(card.forecast)}`}
            onClick={() => toast.info(card.label, { description: `Aktual: ${rp(card.actual)} · Budget: ${rp(card.budget)} · Forecast: ${rp(card.forecast)}` })}
            note={<KpiDelta value={pct} good={isPositive} suffix={`vs budget ${rp(card.budget)}`} />}
          />
        );
      })}
    </div>
  );
}
