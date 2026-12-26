'use client';
import React, { useMemo } from 'react';
import dynamic from 'next/dynamic';
import PageHeader from '@/components/ui/PageHeader';
import BalanceValidationCard from '@/components/ui/BalanceValidationCard';
import Icon from '@/components/ui/AppIcon';
import { useCurrency, formatMoney } from '@/lib/currency';
import { useEquityData } from '../lib/useEquityData';
import ExportMenu from '@/components/shared/ExportMenu';
import { toTransaction, useLedgerLines } from '@/lib/ledgerLines';
import {
  buildEquityAccountMap,
  equityTransactionRows,
  buildEquityClassificationTree,
  retainedEarningsWaterfall,
  generateEquityInsights,
} from '../lib/equityBridge';

const EquityKPIGrid = dynamic(() => import('./EquityKPIGrid'), { ssr: false });
const EquityMovementChart = dynamic(() => import('./EquityMovementChart'), { ssr: false });
const EquityTrendChart = dynamic(() => import('./EquityTrendChart'), { ssr: false });
const EquityClassification = dynamic(() => import('./EquityClassification'), { ssr: false });
const EquityTransactions = dynamic(() => import('./EquityTransactions'), { ssr: false });
const RetainedEarningsAnalysis = dynamic(() => import('./RetainedEarningsAnalysis'), { ssr: false });
const EquityAllInsights = dynamic(() => import('./EquityAllInsights'), { ssr: false });

export default function EquityContent() {
  const { fx } = useCurrency();
  // [BARU] Sambungkan ke client aktif -- lihat lib/useEquityData.ts.
  const equityData = useEquityData();
  const { lines } = useLedgerLines('equity');
  const transactions = useMemo(() => lines.map(toTransaction), [lines]);

  const eqMap = useMemo(
    () => buildEquityAccountMap(equityData.equityAccounts),
    [equityData.equityAccounts],
  );

  const txRows = useMemo(
    () => equityTransactionRows(transactions, eqMap),
    [transactions, eqMap],
  );

  const dividendsPaid = useMemo(
    () => txRows.filter((r) => r.type === 'Dividend' && r.debit > 0).reduce((s, r) => s + r.debit, 0),
    [txRows],
  );

  const classificationTree = useMemo(
    () => buildEquityClassificationTree({
      equityAccounts: equityData.equityAccounts,
      lastIdx: equityData.lastIdx,
      netIncomeYtd: equityData.netIncomeYtd,
      totalEquity: equityData.totalEquity,
    }),
    [equityData.equityAccounts, equityData.lastIdx, equityData.netIncomeYtd, equityData.totalEquity],
  );

  const equityGrowthPct = useMemo(() => {
    if (Math.abs(equityData.totalEquityPrev) < 0.01) return 0;
    return Math.round(((equityData.totalEquity - equityData.totalEquityPrev) / Math.abs(equityData.totalEquityPrev)) * 1000) / 10;
  }, [equityData.totalEquity, equityData.totalEquityPrev]);

  // Saldo laba per 1 Januari = saldo sekarang dikurangi mutasi tahun ini.
  const saldoLabaAwal = useMemo(() => equityData.retainedEarnings - transactions.reduce((n, t) => (eqMap.get(t.accountCode)?.type === 'Profit Allocation' ? n + t.credit - t.debit : n), 0), [equityData.retainedEarnings, transactions, eqMap]);

  const retainedSteps = useMemo(
    () => retainedEarningsWaterfall({
      retainedBeginning: saldoLabaAwal,
      retainedEnding: equityData.retainedEarnings + equityData.netIncomeYtd,
      netIncomeYtd: equityData.netIncomeYtd,
      dividendsPaid,
      beginLabel: `1 Jan ${equityData.tahun}`,
      endLabel: `${equityData.periodLabel || 'Current period'} balance`,
    }),
    [equityData.retainedEarnings, equityData.retainedEarningsPrev, equityData.netIncomeYtd, saldoLabaAwal, equityData.tahun, equityData.periodLabel, dividendsPaid],
  );

  const rp = (v: number) => fx(formatMoney(v, 'IDR'));

  const insights = useMemo(
    () => generateEquityInsights({
      totalNow: equityData.totalEquity,
      totalPrev: equityData.totalEquityPrev,
      paidInNow: equityData.paidInCapital,
      paidInPrev: equityData.paidInCapitalPrev,
      retainedNow: equityData.retainedEarnings,
      retainedPrev: equityData.retainedEarningsPrev,
      otherNow: equityData.otherEquity,
      otherPrev: equityData.otherEquityPrev,
      netIncomeYtd: equityData.netIncomeYtd,
      dividendsPaid,
      rp,
    }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [equityData.totalEquity, equityData.totalEquityPrev, equityData.paidInCapital, equityData.paidInCapitalPrev,
      equityData.retainedEarnings, equityData.retainedEarningsPrev, equityData.otherEquity, equityData.otherEquityPrev,
      equityData.netIncomeYtd, dividendsPaid],
  );

  return (
    <div className="min-h-screen bg-background pb-16">
      <div className="mx-auto max-w-screen-2xl px-6 py-5 lg:px-8 xl:px-10">
      <PageHeader
        key={equityData.periodLabel}
        moduleHeading
        title="Equity"
        subtitle="Monitor shareholder equity, capital structure, and retained earnings movement"
        period={equityData.periodLabel || 'No posted data'}
        periodOptions={[equityData.periodLabel || 'No posted data']}
        actions={<ExportMenu spec={() => ({
          title: 'Equity', subtitle: equityData.periodLabel, clientName: equityData.companyName ?? '', fileName: 'Equity',
          columns: [{ header: 'Date', value: (r) => r.date, width: 14 }, { header: 'Journal', value: (r) => r.txId, width: 20 }, { header: 'Account', value: (r) => r.account, width: 28 }, { header: 'Type', value: (r) => r.type, width: 20 }, { header: 'Description', value: (r) => r.description, width: 40 }, { header: 'Change', type: 'money', value: (r) => r.amount }],
          rows: txRows,
        })} />}
      />

      {equityData.isSampleData && !equityData.loading && (
        <div className="flex items-center gap-2 text-xs text-amber-700 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2 mb-5">
          <Icon name="ExclamationTriangleIcon" size={16} className="flex-shrink-0" />
          No journal has been posted for this company yet, so there are no figures to show.
        </div>
      )}

      <div className="mb-5">
        {equityData.accounts && (
          <BalanceValidationCard
            assets={fx(formatMoney(equityData.accounts.validasi.aset, 'IDR'))}
            liabilities={fx(formatMoney(equityData.accounts.validasi.liabilitas, 'IDR'))}
            equity={fx(formatMoney(equityData.accounts.validasi.ekuitas, 'IDR'))}
            difference={fx(formatMoney(equityData.accounts.validasi.selisih, 'IDR'))}
            balanced={equityData.accounts.validasi.seimbang}
          />
        )}
      </div>

      <EquityKPIGrid cards={equityData.kpiCards} />

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-4 mb-6">
        <EquityMovementChart steps={equityData.waterfall} periodLabel={equityData.periodLabel} />
        <EquityTrendChart trendData={equityData.trendData} companyName={equityData.companyName} />
      </div>

      <div className="mb-6">
        <EquityClassification
          isSampleData={equityData.isSampleData}
          tree={classificationTree}
          totalEquity={equityData.totalEquity}
          growthPct={equityGrowthPct}
        />
      </div>
      <EquityTransactions isSampleData={equityData.isSampleData} rows={txRows} />
      <div className="mb-6">
        <RetainedEarningsAnalysis
          isSampleData={equityData.isSampleData}
          steps={retainedSteps}
          periodLabel={equityData.periodLabel}
        />
      </div>
      <EquityAllInsights isSampleData={equityData.isSampleData} insights={insights} />
      </div>
    </div>
  );
}