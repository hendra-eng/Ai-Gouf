'use client';
import React from 'react';
import { BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from 'recharts';
import type { MonthlyAnalyticsRow } from '../lib/useAnalyticsData';

interface Props { mode: 'solvency' | 'efficiency'; monthlyTrend?: MonthlyAnalyticsRow[]; }

const CustomTooltip = ({ active, payload, label }: { active?: boolean; payload?: Array<{ name: string; value: number; color: string }>; label?: string }) => {
  if (!active || !payload?.length) return null;
  return (
    <div className="bg-card border border-border rounded-xl p-3 shadow-elevated">
      <p className="text-xs font-semibold text-foreground mb-2">{label}</p>
      {payload.map((p, i) => (
        <div key={`st-tt-${i}`} className="flex justify-between gap-4 mb-1">
          <span className="text-xs text-muted-foreground">{p.name}</span>
          <span className="text-xs font-semibold tabular-nums" style={{ color: p.color }}>{p.value}</span>
        </div>
      ))}
    </div>
  );
};

export default function SolvencyChartInner({ mode, monthlyTrend }: Props) {
  const rows = monthlyTrend ?? [];
  const data = mode === 'solvency'
    ? rows.map((r) => ({ month: r.month, debtEquity: r.debtToEquity, debtRatio: r.debtRatio }))
    : rows.map((r) => ({ month: r.month, dso: r.dso, dpo: r.dpo }));
  return (
    <ResponsiveContainer width="100%" height={160}>
      <BarChart data={data} margin={{ top: 5, right: 5, left: 0, bottom: 0 }} barSize={12}>
        <CartesianGrid stroke="var(--border)" strokeDasharray="3 3" vertical={false} />
        <XAxis dataKey="month" tick={{ fill: 'var(--muted-foreground)', fontSize: 11 }} axisLine={false} tickLine={false} />
        <YAxis tick={{ fill: 'var(--muted-foreground)', fontSize: 10 }} axisLine={false} tickLine={false} width={35} />
        <Tooltip content={<CustomTooltip />} />
        {/* Bar harus anak langsung BarChart: Recharts mengabaikan isi Fragment, dulu grafiknya kosong. */}
        {mode === 'solvency' && <Bar dataKey="debtEquity" fill="var(--chart-4)" radius={[3, 3, 0, 0]} name="D/E Ratio" />}
        {mode === 'solvency' && <Bar dataKey="debtRatio" fill="var(--chart-2)" radius={[3, 3, 0, 0]} name="Debt Ratio" />}
        {mode === 'efficiency' && <Bar dataKey="dso" fill="var(--chart-3)" radius={[3, 3, 0, 0]} name="DSO (days)" />}
        {mode === 'efficiency' && <Bar dataKey="dpo" fill="var(--chart-2)" radius={[3, 3, 0, 0]} name="DPO (days)" />}
      </BarChart>
    </ResponsiveContainer>
  );
}
