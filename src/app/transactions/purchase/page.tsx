'use client';

import React, { useMemo } from 'react';
import PurchaseTabs from '@/app/transactions/purchase/components/PurchaseTabs';
import { useActiveClient } from '@/lib/activeClient';
import { usePurchaseTransactions, usePurchaseExceptions, mapTransactionToUi, mapExceptionToUi } from '@/lib/purchaseStore';
import { PurchaseKpiTile, KpiSectionLabel } from '@/app/transactions/purchase/components/PurchaseKpiTile';
import { salesFont } from '@/app/transactions/sales/components/salesFont';
import { useLanguage } from '@/lib/language';
import { ShoppingBag, FileText, Calculator, Banknote, Clock, CheckCircle, AlertTriangle, Receipt, CalendarClock } from 'lucide-react';
import { PurchaseCategoryCard, PurchasePaymentStatusCard } from '@/app/transactions/purchase/components/PurchaseBreakdownCards';
import { PurchaseTopVendorsCard, PurchaseRecentActivityCard } from '@/app/transactions/purchase/components/PurchaseVendorActivityCards';
import PurchaseExceptionSummary from '@/app/transactions/purchase/components/PurchaseExceptionSummary';
import { PurchaseTrendCard, PurchaseStatusDonutCard } from '@/app/transactions/purchase/components/PurchaseOverviewCharts';


const fmt = (n: number) =>
  new Intl.NumberFormat('id-ID', { style: 'currency', currency: 'IDR', minimumFractionDigits: 0, maximumFractionDigits: 0 }).format(n);

export default function PurchaseOverviewPage() {
  const { t } = useLanguage();
  const { activeClientId } = useActiveClient();
  // Filter Purchase = company aktif ("Switch Company"), dikirim sbg management_client_id -- lihat purchaseStore.tsx.
  const clientId = activeClientId ?? null;
  const { transactions: backendTransactions } = usePurchaseTransactions(clientId);
  const purchaseTransactions = useMemo(() => backendTransactions.map(t => mapTransactionToUi(t)), [backendTransactions]);
  const { exceptions: backendExceptions } = usePurchaseExceptions(clientId);
  const purchaseExceptions = useMemo(() => backendExceptions.map(mapExceptionToUi), [backendExceptions]);

  // purchaseOverviewKPIs dulu diekspor statis dari purchaseData.ts, sekarang
  // dihitung dari data backend (pola sama dengan kpis di Sales/JE Overview).
  const kpis = useMemo(() => ({
    totalPurchases: purchaseTransactions.length,
    totalAmount: purchaseTransactions.reduce((s, p) => s + p.total, 0),
    pendingReview: purchaseTransactions.filter(p => p.status === 'pending_review').length,
    approved: purchaseTransactions.filter(p => p.status === 'approved').length,
    posted: purchaseTransactions.filter(p => p.status === 'posted').length,
    exceptions: purchaseTransactions.filter(p => p.status === 'exception').length,
    totalTax: purchaseTransactions.reduce((s, p) => s + p.taxAmount, 0),
    totalAP: purchaseTransactions.filter(p => p.paymentStatus !== 'paid' && p.paymentStatus !== 'non_cash').reduce((s, p) => s + p.accountsPayable, 0),
    overdueAmount: purchaseTransactions.filter(p => p.paymentStatus === 'overdue').reduce((s, p) => s + p.total, 0),
    unpaidCount: purchaseTransactions.filter(p => p.paymentStatus !== 'paid').length,
    overdueCount: purchaseTransactions.filter(p => p.paymentStatus === 'overdue').length,
    pendingReviewAmount: purchaseTransactions.filter(p => p.status === 'pending_review').reduce((s, p) => s + p.total, 0),
    postedAmount: purchaseTransactions.filter(p => p.status === 'posted').reduce((s, p) => s + p.total, 0),
    // Rata-rata & bill terbesar -- untuk kartu "Average per Transaction" (sama seperti Sales Overview).
    avgAmount: purchaseTransactions.length > 0
      ? purchaseTransactions.reduce((s, p) => s + p.total, 0) / purchaseTransactions.length
      : 0,
    largestAmount: purchaseTransactions.reduce((m, p) => Math.max(m, p.total), 0),
  }), [purchaseTransactions]);

  const topVendors = useMemo(() => {
    const per = new Map<string, { id: string; name: string; totalSpend: number; txCount: number }>();
    purchaseTransactions.forEach(p => {
      const nama = (p.vendor || '').trim() || '-';
      const cur = per.get(nama) ?? { id: nama, name: nama, totalSpend: 0, txCount: 0 };
      cur.totalSpend += p.total;
      cur.txCount += 1;
      per.set(nama, cur);
    });
    return [...per.values()].filter(v => v.totalSpend > 0).sort((a, b) => b.totalSpend - a.totalSpend).slice(0, 6);
  }, [purchaseTransactions]);

  const recentActivity = useMemo(() => [...purchaseTransactions]
    .sort((a, b) => b.purchaseDate.localeCompare(a.purchaseDate))
    .slice(0, 6), [purchaseTransactions]);

  // Data tren (contoh, sumber sama seperti sebelumnya) untuk kartu Purchase Volume Trend.
  const trendRecords = useMemo(() => purchaseTransactions.filter(p=>!!p.purchaseDate && !['cancelled','rejected','void'].includes(p.status)).map(p=>({date:p.purchaseDate.slice(0,10),amount:p.total})), [purchaseTransactions]);
  const categoryData = useMemo(()=>{const m=new Map<string,number>();purchaseTransactions.forEach(p=>m.set(p.category||'Other',(m.get(p.category||'Other')||0)+p.total));return Array.from(m,([name,value])=>({name,value}));},[purchaseTransactions]);
  const statusDist = useMemo(()=>['posted','approved','pending_posting','pending_review','draft','exception','cancelled','rejected'].map((status,i)=>({name:status.replaceAll('_',' '),value:purchaseTransactions.filter(p=>String(p.status)===status).length,color:['#0D9488','#2563EB','#2563EB','#D97706','#64748B','#EA580C','#9CA3AF','#DC2626'][i]})).filter(d=>d.value>0),[purchaseTransactions]);
  const paymentStatusDist = useMemo(()=>['unpaid','paid','partially_paid','overdue','on_hold','non_cash'].map((status,i)=>({name:status.replaceAll('_',' '),value:purchaseTransactions.filter(p=>String(p.paymentStatus)===status).length,color:['#D97706','#10B981','#2563EB','#DC2626','#64748B','#9CA3AF'][i]})).filter(d=>d.value>0),[purchaseTransactions]);

  // Kartu KPI memakai desain yang sama dengan Sales Overview (tema elegant monokrom), dibagi dua
  // kelompok berlabel seperti di Sales. Persen dihitung dari data asli.
  const nTx = kpis.totalPurchases;
  const pctOfCount = (n: number) => (nTx > 0 ? (n / nTx) * 100 : 0);
  const pctOfAmount = (v: number) => (kpis.totalAmount > 0 ? Math.min(100, (v / kpis.totalAmount) * 100) : 0);
  const openExceptions = purchaseExceptions.filter(e => e.status === 'Open').length;

  return (
    <div className="px-6 py-5 lg:px-8 xl:px-10 max-w-screen-2xl mx-auto space-y-0">
      <PurchaseTabs variant="elegant" />

      <div className={`${salesFont.className} pt-5 space-y-6`}>
        {/* KPI Cards -- desain & pengelompokan sama dengan Sales Overview */}
        <div>
          <KpiSectionLabel>{t('Purchase Performance')}</KpiSectionLabel>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
            <PurchaseKpiTile
              label={t('Total Purchases')} value={fmt(kpis.totalAmount)} icon={ShoppingBag}
              sub={nTx > 0 ? `${fmt(kpis.postedAmount)} ${t('posted')}` : undefined}
              pct={pctOfAmount(kpis.postedAmount)} pctLabel={t('of purchases posted')}
            />
            <PurchaseKpiTile
              label={t('Number of Transactions')} value={nTx.toLocaleString('id-ID')} icon={FileText}
              sub={`${kpis.posted} ${t('posted')}`}
              pct={pctOfCount(kpis.posted)} pctLabel={t('of transactions posted')}
            />
            <PurchaseKpiTile
              label={t('Average per Transaction')} value={fmt(kpis.avgAmount)} icon={Calculator}
              sub={kpis.largestAmount > 0 ? `${t('Largest')} ${fmt(kpis.largestAmount)}` : undefined}
              pct={kpis.largestAmount > 0 ? (kpis.avgAmount / kpis.largestAmount) * 100 : 0} pctLabel={t('of largest bill')}
            />
            <PurchaseKpiTile
              label="Pending Review" value={kpis.pendingReview.toLocaleString('id-ID')} icon={Clock}
              sub={kpis.pendingReview > 0 ? `${fmt(kpis.pendingReviewAmount)} awaiting approval` : undefined}
              pct={pctOfCount(kpis.pendingReview)} pctLabel="of all transactions"
            />
            <PurchaseKpiTile
              label="Posted" value={kpis.posted.toLocaleString('id-ID')} icon={CheckCircle}
              sub={kpis.posted > 0 ? `${fmt(kpis.postedAmount)} finalized to GL` : undefined}
              pct={pctOfCount(kpis.posted)} pctLabel="of all transactions"
            />
            <PurchaseKpiTile
              label="Exceptions" value={kpis.exceptions.toLocaleString('id-ID')} icon={AlertTriangle}
              sub={`${openExceptions} open exceptions`}
              pct={pctOfCount(kpis.exceptions)} pctLabel="of all transactions"
            />
          </div>
        </div>

        <div>
          <KpiSectionLabel>{t('Tax & Payables')}</KpiSectionLabel>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
            <PurchaseKpiTile
              label="Input Tax (VAT)" value={fmt(kpis.totalTax)} icon={Receipt}
              sub="Recoverable input tax"
              pct={pctOfAmount(kpis.totalTax)} pctLabel="of purchase amount"
            />
            <PurchaseKpiTile
              label="Outstanding AP" value={fmt(kpis.totalAP)} icon={Banknote}
              sub={`${kpis.unpaidCount} unpaid invoices`}
              pct={pctOfAmount(kpis.totalAP)} pctLabel="of purchase amount"
            />
            <PurchaseKpiTile
              label="Overdue Amount" value={fmt(kpis.overdueAmount)} icon={CalendarClock}
              sub={`${kpis.overdueCount} past due date`}
              pct={pctOfAmount(kpis.overdueAmount)} pctLabel="of purchase amount"
            />
          </div>
        </div>

        {/* Charts Row 1 */}
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          {/* Purchase Volume Trend & Purchase Status -- desain/fungsi sama dengan Sales Overview */}
          <PurchaseTrendCard records={trendRecords} />
          <PurchaseStatusDonutCard data={statusDist} />
        </div>

        {/* Charts Row 2 -- desain disamakan dengan kartu Overview lain */}
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <PurchaseCategoryCard data={categoryData} />
          <PurchasePaymentStatusCard data={paymentStatusDist} overdueAmount={kpis.overdueAmount} outstandingAP={kpis.totalAP} />
        </div>

        {/* Top Vendors + Recent Activity -- desain disamakan dengan kartu Overview lain */}
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <PurchaseTopVendorsCard vendors={topVendors} />
          <PurchaseRecentActivityCard transactions={recentActivity} />
        </div>

        {/* Exception Summary -- desain disamakan dengan kartu KPI Overview */}
        <PurchaseExceptionSummary exceptions={purchaseExceptions} />
      </div>
    </div>
  );
}