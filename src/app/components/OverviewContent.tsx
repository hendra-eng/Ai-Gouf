'use client';
import { ArrowRight } from 'lucide-react';
import ZafebSelect from '@/components/shared/ZafebSelect';
import React, { useEffect, useRef, useState } from 'react';
import { toast } from 'sonner';
import Link from 'next/link';
import Icon from '@/components/ui/AppIcon';
import dynamic from 'next/dynamic';
import { useQueryClient } from '@tanstack/react-query';
import { useLanguage } from '@/lib/language';
import { CURRENCIES, useCurrency, formatMoneyKpi } from '@/lib/currency';
import { useActiveClient } from '@/lib/activeClient';
import { COMPANY } from '@/lib/financialData';
import ExportMenu from '@/components/shared/ExportMenu';
import { useMonthlyFigures } from '@/lib/monthlyFigures';
import { dueWithinWeek, useOfficialInvoices } from '@/lib/officialInvoices';
import SimpleKpiCard from '@/components/shared/SimpleKpiCard';

// [BARU] KPI grid sekarang REAL: KPIBentoGrid.tsx sudah lengkap ambil data
// dari backend (GET /api/client/{id}/kpi-bento, lihat ambilKpiBento() di
// zafeb-ai/lib/api.js) untuk client yang lagi aktif (useActiveClient) --
// sebelumnya komponen ini sudah ada & sudah benar, tapi TIDAK PERNAH dipakai
// di halaman manapun; OverviewContent (halaman "/" yang sebenarnya) masih
// pakai 8 kartu KPI hardcoded sendiri (`kpiCards` di bawah, sekarang
// dihapus). KPIBentoGrid otomatis fallback ke data contoh + banner "Showing
// sample data" kalau belum ada client aktif / client belum ada jurnal sama
// sekali -- jadi halaman tidak pernah kosong.
import KPIBentoGrid from './KPIBentoGrid';
// Font & gaya disamakan dengan halaman Sales (Inter, monokrom neutral).
import { salesFont } from '@/app/transactions/sales/components/salesFont';
// [BARU] Dropdown "Branch" sekarang REAL: diambil dari tabel
// overview_overview_management_branches (schema 2_Overview) lewat
// daftarBranches(), menggantikan opsi hardcoded "Jakarta"/"Surabaya" --
// sama seperti pola KPIBentoGrid (ambilKpiBento) di atas: fallback ke
// hanya "All Branches" kalau belum ada client aktif / client belum
// punya data cabang, supaya dropdown tidak pernah kosong.
import { daftarBranches } from '@/app/zafeb-ai/lib/api';
import { useProfitLossData } from '@/app/financial-statements/lib/useProfitLossData';
import { kodeAkun } from '@/lib/accountCode';

const OverviewCharts = dynamic(() => import('./OverviewCharts'), { ssr: false });

export default function OverviewContent() {
  const [viewMode, setViewMode] = useState<'Actual' | 'Budget' | 'Previous Year'>('Actual');
  const [branch, setBranch] = useState('All Branches');
  const { t } = useLanguage();
  const { currency, setCurrency } = useCurrency();
  const { activeClientId, activeClientName } = useActiveClient();
  const companyName = activeClientName || COMPANY.name;

  // [BARU] Daftar cabang REAL milik client aktif (lihat import
  // daftarBranches di atas). branchOptions selalu diawali "All Branches";
  // branchId (UUID) dicari dari nama yang lagi dipilih di dropdown, lalu
  // diteruskan ke KPIBentoGrid utk filter mode Budget
  // (overview_overview_financial_budget.branch_id).
  const [branchOptions, setBranchOptions] = useState<{ id: string; nama_cabang: string }[]>([]);
  useEffect(() => {
    if (!activeClientId) { setBranchOptions([]); return; }
    let cancelled = false;
    daftarBranches(activeClientId)
      .then((res: { branches?: { id: string; nama_cabang: string }[] }) => {
        if (!cancelled) setBranchOptions(res?.branches || []);
      })
      .catch(() => { if (!cancelled) setBranchOptions([]); });
    return () => { cancelled = true; };
  }, [activeClientId]);
  const branchId = branchOptions.find((b) => b.nama_cabang === branch)?.id;

  const figures = useMonthlyFigures();

  // Tombol reload (ikon ArrowPathIcon) sekarang benar-benar memuat
  // ulang data, bukan cuma toast kosong:
  // 1. refetchTransactions() -> tarik ulang transaksi dari backend (lihat
  //    refetch di TransactionsContext, sumber AR/AP card & OverviewCharts).
  // 2. refreshKey berubah -> KPIBentoGrid & OverviewCharts di-remount lewat
  //    prop `key` di bawah, supaya useEffect fetch internal mereka
  //    (ambilKpiBento, fetchMonthlyPLForYear) ikut jalan ulang -- kedua
  //    komponen itu sebelumnya hanya fetch saat activeClientId/branch
  //    berubah, tidak ada cara lain memicu refetch dari luar.
  const [refreshKey, setRefreshKey] = useState(0);
  const queryClient = useQueryClient();
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [lastUpdated, setLastUpdated] = useState<Date | null>(null);
  // Set sekali di client saat mount (bukan saat render server) supaya tidak
  // ada mismatch hydration antara waktu server & waktu browser.
  useEffect(() => { setLastUpdated(new Date()); }, []);
  const handleRefresh = () => {
    if (isRefreshing) return;
    setIsRefreshing(true);
    ar.refresh();
    ap.refresh();
    setRefreshKey((k) => k + 1);
    void queryClient.invalidateQueries().then(() => setLastUpdated(new Date())).finally(() => setIsRefreshing(false));
  };
  const formatLastUpdated = (d: Date) =>
    `${d.toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' })}, ${d.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })}`;

  // Piutang & utang dari buku pembantu resmi, sama dengan halaman Accounts Receivable / Payable.
  const ar = useOfficialInvoices('ar');
  const ap = useOfficialInvoices('ap');
  const totalAR = ar.invoices.reduce((n, i) => n + i.outstanding, 0);
  const overdueAR = ar.invoices.reduce((n, i) => n + (i.daysOverdue > 0 ? i.outstanding : 0), 0);
  const totalAP = ap.invoices.reduce((n, i) => n + i.outstanding, 0);
  const { periodLabel } = useProfitLossData();

  return (
    <div className={`${salesFont.className} px-6 py-5 lg:px-8 xl:px-10 max-w-screen-2xl mx-auto space-y-0`}>
      {/* Header — gaya sama dengan header halaman Sales */}
      <div data-zafeb-header="true" className="flex flex-col gap-3 border-b border-neutral-300 pb-4 lg:flex-row lg:items-end lg:justify-between">
        <div>
          <h1 data-zafeb-type="page-title" className="text-2xl font-semibold tracking-tight text-neutral-900">{t('Financial Overview')}</h1>
          <p data-zafeb-type="page-description" className="mt-1 text-sm font-medium text-neutral-500">{t('Comprehensive financial performance and business health')} — {companyName}</p>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <span className="text-xs font-semibold text-neutral-900">{periodLabel}</span>
            <span className="rounded-full bg-neutral-100 px-2 py-0.5 text-[11px] font-semibold text-neutral-700 ring-1 ring-neutral-300">YTD</span>
            <span className="text-xs font-medium text-neutral-500">{t('Last updated')}: {lastUpdated ? formatLastUpdated(lastUpdated) : '—'}</span>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <ZafebSelect
            value={branch}
            onChange={e => setBranch(e.target.value)}
            className="rounded-lg border border-neutral-300 bg-white px-3 py-2 text-sm font-medium text-neutral-900 shadow-sm transition-colors hover:border-neutral-700 focus:outline-none focus:ring-2 focus:ring-neutral-300"
          >
            <option>{t('All Branches')}</option>
            {branchOptions.map((b) => (
              <option key={b.id}>{b.nama_cabang}</option>
            ))}
          </ZafebSelect>
          <ZafebSelect
            value={currency}
            onChange={e => setCurrency(e.target.value as typeof currency)}
            className="rounded-lg border border-neutral-300 bg-white px-3 py-2 text-sm font-medium text-neutral-900 shadow-sm transition-colors hover:border-neutral-700 focus:outline-none focus:ring-2 focus:ring-neutral-300"
          >
            {CURRENCIES.map((c) => (
              <option key={c} value={c}>{c}</option>
            ))}
          </ZafebSelect>
          <div className="flex items-center rounded-lg border border-neutral-300 bg-white p-0.5 shadow-sm">
            {(['Actual', 'Budget', 'Previous Year'] as const).map((m) => (
              <button
                key={`view-${m}`}
                onClick={() => setViewMode(m)}
                className={`rounded-md px-3 py-1.5 text-sm font-semibold transition-colors ${
                  viewMode === m ? 'bg-neutral-800 text-white' : 'text-neutral-600 hover:bg-neutral-100'
                }`}
              >
                {t(m)}
              </button>
            ))}
          </div>
          <Link href="/transactions/import-center" className="flex items-center gap-2 rounded-lg border border-neutral-300 bg-white px-3 py-2 text-sm font-medium text-neutral-900 shadow-sm transition-colors hover:border-neutral-700 hover:bg-neutral-50">
            <Icon name="ArrowUpTrayIcon" size={14} className="text-neutral-500" />
            {t('Import')}
          </Link>
          {figures.data && (
            <ExportMenu spec={() => ({
              title: 'Financial Overview', subtitle: `${figures.data!.periodLabel}, rupiah`, clientName: companyName, fileName: `Overview-${figures.year}`, orientation: 'landscape',
              columns: [
                { header: 'Month', value: (r) => r.month, width: 10 }, { header: 'Revenue', type: 'money', value: (r) => r.revenue }, { header: 'Gross profit', type: 'money', value: (r) => r.grossProfit },
                { header: 'Operating expenses', type: 'money', value: (r) => r.opex }, { header: 'EBITDA', type: 'money', value: (r) => r.ebitda }, { header: 'Net profit', type: 'money', value: (r) => r.netProfit },
                { header: 'Closing cash', type: 'money', value: (r) => r.endingCash },
              ],
              rows: figures.data!.months,
            })} />
          )}
          <button
            onClick={handleRefresh}
            disabled={isRefreshing}
            title={t('Muat ulang data dashboard')}
            className="rounded-lg p-2 text-neutral-500 transition-colors hover:bg-neutral-100 disabled:cursor-not-allowed disabled:opacity-60"
          >
            <Icon name="ArrowPathIcon" size={16} className={isRefreshing ? 'animate-spin' : ''} />
          </button>
        </div>
      </div>

      {/* Konten — pt-5 + space-y-6 seperti area konten Sales */}
      <div className="space-y-6 pt-5">

      {/* KPI Grid — sekarang REAL, ambil dari backend untuk client aktif (lihat import KPIBentoGrid di atas) */}
      {/* [BARU] branch diteruskan supaya dropdown "All Branches"/"Jakarta"/"Surabaya" di atas benar2 memfilter 8 kartu ini (lihat Coa.cabang di backend/db_client.py) */}
      {/* [BARU] key={refreshKey} -> remount paksa saat tombol reload ditekan, supaya useEffect fetch (ambilKpiBento) di dalamnya jalan ulang. */}
      <div>
        <p className="mb-2 flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-neutral-700">
          <span className="h-3.5 w-1 rounded-full bg-neutral-800" />{t('Key Performance Indicators')}
        </p>
        <KPIBentoGrid key={`kpi-${refreshKey}`} viewMode={viewMode} branch={branch} branchId={branchId} />
      </div>

      {/* Charts */}
      {/* [BARU] key={refreshKey} -> sama seperti KPIBentoGrid di atas, supaya fetchMonthlyPLForYear di dalam OverviewCharts ikut jalan ulang saat reload.
          [FIX] branchId diteruskan supaya chart "Actual vs Budget" (mode Anggaran) ikut memfilter overview_overview_financial_budget per cabang, konsisten dengan KPIBentoGrid di atas. */}
      <OverviewCharts key={`charts-${refreshKey}`} viewMode={viewMode} branchId={branchId} />

      {/* Quick links — kartu monokrom seperti kartu KPI Sales */}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
        <SimpleKpiCard href="/accounts-receivable" label={t('Accounts Receivable')} icon={ArrowRight} loading={ar.loading && !ar.invoices.length}
          value={ar.error ? '—' : formatMoneyKpi(totalAR, currency)}
          note={ar.error ? ar.error : overdueAR > 0 ? `${formatMoneyKpi(overdueAR, currency)} ${t('overdue')} — ${t('action required')}` : ar.invoices.length ? `${formatMoneyKpi(0, currency)} ${t('overdue')}` : t('No posted invoices yet')} />
        <SimpleKpiCard href="/accounts-payable" label={t('Accounts Payable')} icon={ArrowRight} loading={ap.loading && !ap.invoices.length}
          value={ap.error ? '—' : formatMoneyKpi(totalAP, currency)}
          note={ap.error ? ap.error : ap.invoices.length ? `${formatMoneyKpi(dueWithinWeek(ap.invoices), currency)} ${t('due this week')}` : t('No posted bills yet')} />
        <Link href="/ai-financial-analyst" className="group relative overflow-hidden rounded-[10px] border border-neutral-300 bg-white p-4 pt-5 shadow-sm transition-[border-color,box-shadow] duration-200 hover:border-neutral-700 hover:ring-1 hover:ring-neutral-700">
          <span className="absolute inset-x-0 top-0 h-0.5 bg-neutral-800" />
          <div className="mb-1 flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wide text-neutral-600">AI Financial Analyst</span>
            <Icon name="ArrowRightIcon" size={14} className="text-neutral-500 transition-colors group-hover:text-neutral-900" />
          </div>
          <p className="text-lg font-semibold tabular-nums tracking-tight text-neutral-900">Profit, costs, cash, and debts</p>
          <p className="mt-0.5 text-[11px] font-medium text-neutral-500">Open the analysis</p>
        </Link>
      </div>
      </div>

    </div>
  );
}