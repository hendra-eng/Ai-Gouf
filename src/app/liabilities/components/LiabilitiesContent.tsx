'use client';
import React, { useMemo } from 'react';
import dynamic from 'next/dynamic';
import PageHeader from '@/components/ui/PageHeader';
import BalanceValidationCard from '@/components/ui/BalanceValidationCard';
import Icon from '@/components/ui/AppIcon';
import { useCurrency, formatMoney } from '@/lib/currency';
import { useLiabilitiesData } from '../lib/useLiabilitiesData';
import ExportMenu from '@/components/shared/ExportMenu';
import { toTransaction, useLedgerLines } from '@/lib/ledgerLines';
import { useOfficialInvoices } from '@/lib/officialInvoices';
import {
  buildLiabilityAccountMap,
  liabilityTransactionRows,
  obligationsFromBills,
  obligationMaturityBuckets,
  computeDebtMetrics,
  interestExpenseFromTransactions,
  generateLiabilityInsights,
} from '../lib/liabilitiesBridge';

const LiabilitiesKPIGrid = dynamic(() => import('./LiabilitiesKPIGrid'), { ssr: false });
const LiabilitiesChartsSection = dynamic(() => import('./LiabilitiesChartsSection'), { ssr: false });
const DebtAnalysisSection = dynamic(() => import('./DebtAnalysisSection'), { ssr: false });
const LiabilityDueSchedule = dynamic(() => import('./LiabilityDueSchedule'), { ssr: false });
const LiabilityTransactions = dynamic(() => import('./LiabilityTransactions'), { ssr: false });
const LiabilitiesAllInsights = dynamic(() => import('./LiabilitiesAllInsights'), { ssr: false });

export default function LiabilitiesContent() {
  const { fx } = useCurrency();
  // [BARU] Sambungkan ke client aktif -- lihat lib/useLiabilitiesData.ts.
  const liabData = useLiabilitiesData();
  const { lines } = useLedgerLines('liability');
  const { lines: biaya } = useLedgerLines('expense', 5000);
  const { invoices: bills } = useOfficialInvoices('ap');
  const transactions = useMemo(() => lines.map(toTransaction), [lines]);
  const transaksiBiaya = useMemo(() => biaya.map(toTransaction), [biaya]);

  const liabMap = useMemo(
    () => buildLiabilityAccountMap(liabData.liabilityAccounts),
    [liabData.liabilityAccounts],
  );

  const obligations = useMemo(
    () => obligationsFromBills(bills),
    [bills],
  );
  const tanpaTempo = useMemo(() => bills.filter((b) => b.outstanding > 0.01 && !b.dueDate), [bills]);

  const txRows = useMemo(
    () => liabilityTransactionRows(transactions, liabMap),
    [transactions, liabMap],
  );

  const maturityBuckets = useMemo(
    () => obligationMaturityBuckets(obligations),
    [obligations],
  );

  const interestExpenseYtd = useMemo(
    () => interestExpenseFromTransactions(transaksiBiaya, liabData.tahun),
    [transaksiBiaya, liabData.tahun],
  );

  const debtMetrics = useMemo(
    () => computeDebtMetrics({
      shortTermDebt: liabData.shortTermDebt,
      longTermDebt: liabData.longTermDebt,
      totalEquity: liabData.totalEquity,
      netIncomeYtd: liabData.netIncomeYtd,
      interestExpenseYtd,
    }),
    [liabData.shortTermDebt, liabData.longTermDebt, liabData.totalEquity, liabData.netIncomeYtd, interestExpenseYtd],
  );

  const rp = (v: number) => fx(formatMoney(v, 'IDR'));

  const insights = useMemo(
    () => generateLiabilityInsights({
      obligations,
      metrics: debtMetrics,
      totalNow: liabData.totalLiabilities,
      totalPrev: liabData.totalLiabilitiesPrev,
      taxPayable: liabData.taxPayable,
      rp,
    }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [obligations, debtMetrics, liabData.totalLiabilities, liabData.totalLiabilitiesPrev, liabData.taxPayable],
  );

  return (
    <div className="min-h-screen bg-background pb-16">
      <div className="mx-auto max-w-screen-2xl px-6 py-5 lg:px-8 xl:px-10">
      <PageHeader
        key={liabData.periodLabel}
        moduleHeading
        title="Liabilities"
        subtitle="Monitor company obligations, debt, payables, and upcoming financial commitments"
        period={liabData.periodLabel || 'No posted data'}
        periodOptions={[liabData.periodLabel || 'No posted data']}
        actions={<ExportMenu spec={() => ({
          title: 'Liabilities', subtitle: liabData.periodLabel, clientName: liabData.companyName ?? '', fileName: 'Liabilities',
          columns: [{ header: 'Code', value: (a) => a.noAkun, width: 12 }, { header: 'Account', value: (a) => a.namaAkun, width: 34 }, { header: 'Balance', type: 'money', value: (a) => a.perBulan[liabData.lastIdx] ?? 0 }],
          rows: liabData.liabilityAccounts.filter((a) => Math.abs(a.perBulan[liabData.lastIdx] ?? 0) >= 0.01),
        })} />}
      />

      {liabData.isSampleData && !liabData.loading && (
        <div className="flex items-center gap-2 text-xs text-amber-700 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2 mb-5">
          <Icon name="ExclamationTriangleIcon" size={16} className="flex-shrink-0" />
          No journal has been posted for this company yet, so there are no figures to show.
        </div>
      )}

      <div className="mb-5">
        {liabData.accounts && (
          <BalanceValidationCard
            assets={fx(formatMoney(liabData.accounts.validasi.aset, 'IDR'))}
            liabilities={fx(formatMoney(liabData.accounts.validasi.liabilitas, 'IDR'))}
            equity={fx(formatMoney(liabData.accounts.validasi.ekuitas, 'IDR'))}
            difference={fx(formatMoney(liabData.accounts.validasi.selisih, 'IDR'))}
            balanced={liabData.accounts.validasi.seimbang}
          />
        )}
      </div>

      <LiabilitiesKPIGrid cards={liabData.kpiCards} />
      <LiabilitiesChartsSection
        trendData={liabData.trendData}
        compositionData={liabData.compositionData}
        companyName={liabData.companyName}
        periodLabel={liabData.periodLabel}
      />
      <DebtAnalysisSection
        isSampleData={liabData.isSampleData}
        companyName={liabData.companyName}
        metrics={debtMetrics}
        maturityBuckets={maturityBuckets}
        nearestObligation={obligations.find((o) => o.status !== 'scheduled') || obligations[0] || null}
      />
      <LiabilityDueSchedule isSampleData={liabData.isSampleData} obligations={obligations} unscheduled={tanpaTempo.length} />
      <LiabilityTransactions isSampleData={liabData.isSampleData} rows={txRows} />
      <LiabilitiesAllInsights isSampleData={liabData.isSampleData} insights={insights} />
      </div>
    </div>
  );
}