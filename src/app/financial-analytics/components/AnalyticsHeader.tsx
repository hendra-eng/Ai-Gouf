'use client';

import React from 'react';
import ExportMenu from '@/components/shared/ExportMenu';
import PageHeading from '@/components/shared/PageHeading';
import { useAnalyticsData, type MonthlyAbsoluteRow } from '../lib/useAnalyticsData';

/** Kolom export: nilai per bulan (disimpan dalam juta di hook, diekspor dalam rupiah). */
const KOLOM: [string, keyof Omit<MonthlyAbsoluteRow, 'month'>][] = [
  ['Revenue', 'revenue'], ['Cost of sales', 'cogs'], ['EBITDA', 'ebitda'], ['Net profit', 'netProfit'], ['Cash', 'cash'], ['Receivables', 'ar'], ['Payables', 'ap'],
  ['Assets', 'assets'], ['Liabilities', 'liabilities'], ['Equity', 'equity'],
];

export default function AnalyticsHeader() {
  const { companyName, periodLabel, loading, monthlyAbsoluteTrend } = useAnalyticsData();
  return (
    <PageHeading title="Financial Analytics" description={loading ? 'Loading…' : `${companyName}${periodLabel ? `, ${periodLabel}` : ''}`}
      actions={monthlyAbsoluteTrend.length > 0 && (
        <ExportMenu spec={() => ({
          title: 'Financial Analytics', subtitle: `${periodLabel}, rupiah`, clientName: companyName, fileName: 'Financial-analytics', orientation: 'landscape',
          columns: [{ header: 'Month', value: (r: MonthlyAbsoluteRow) => r.month, width: 10 }, ...KOLOM.map(([header, k]) => ({ header, type: 'money' as const, value: (r: MonthlyAbsoluteRow) => Math.round(r[k] * 1_000_000) }))],
          rows: monthlyAbsoluteTrend,
        })} />
      )} />
  );
}
