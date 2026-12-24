'use client';
import ZafebSelect from '@/components/shared/ZafebSelect';
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { toast } from 'sonner';
import Link from 'next/link';
import Icon from '@/components/ui/AppIcon';
import dynamic from 'next/dynamic';
import { useLanguage } from '@/lib/language';
import { CURRENCIES, useCurrency, formatMoney } from '@/lib/currency';
import { useActiveClient } from '@/lib/activeClient';
import { COMPANY } from '@/lib/financialData';
import { useTransactions } from '@/app/transactions/context/TransactionsContext';
import { invoicesFromTransactions, customersFromInvoices, arKpisFromInvoices } from '@/app/transactions/lib/arBridge';
import { billsFromTransactions, vendorsFromBills, apKpisFromBills } from '@/app/transactions/lib/apBridge';
// [BARU] Import file (rekening koran/Excel) langsung dari Financial Overview,
// tanpa perlu pindah ke halaman Transaksi. Pakai modal yang sama persis
// dengan yang dipakai halaman Transaksi & 5 sub halamannya, mode "append"
// supaya data yang sudah ada di seluruh dashboard TIDAK terhapus — hasil
// import hanya ditambahkan (sama seperti pola di TransactionsGroupPanel).
import ImportRekeningKoranModal from '@/app/transactions/components/ImportRekeningKoranModal';
import type { Transaction } from '@/app/transactions/components/transactionData';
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

const formatDateForFilename = () => new Date().toISOString().slice(0, 10);

function toCsvValue(v: string | number): string {
  const s = String(v ?? '');
  return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

// [BARU] Export tombol "Export" di header Financial Overview sekarang
// benar-benar mengunduh file, bukan cuma toast — mengikuti pola
// exportGroupToCsv() di TransactionsGroupPanel.tsx (project ini belum
// pakai library xlsx apa pun, jadi format CSV dipilih: bisa langsung dibuka
// di Excel/Google Sheets tanpa dependency tambahan). Isinya seluruh
// transaksi yang sedang jadi sumber data dashboard ini (sama seperti yang
// dipakai KPIBentoGrid/OverviewCharts/AR/AP di atas), bukan cuma yang
// tampil di layar (dashboard ini tidak punya tabel baris-per-baris sendiri).
function exportOverviewToCsv(transactions: Transaction[], companyName: string) {
  const header = ['Tanggal', 'TX ID', 'No. Jurnal', 'No. Voucher', 'Kode Akun', 'Nama Akun', 'Deskripsi', 'Pihak', 'Kategori', 'Debit', 'Kredit', 'Status'];
  const rows = transactions.map((t) => [
    t.date, t.txId, t.jeId, t.voucherNo, kodeAkun(t.accountCode), t.accountName, t.description, t.party, t.category, t.debit, t.credit, t.status,
  ]);
  const csv = [header, ...rows].map((r) => r.map(toCsvValue).join(',')).join('\n');
  const blob = new Blob([`\uFEFF${csv}`], { type: 'text/csv;charset=utf-8;' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `Financial-Overview-${companyName.replace(/[^a-z0-9]+/gi, '-')}-${formatDateForFilename()}.csv`;
  a.click();
  URL.revokeObjectURL(url);
}

const OverviewCharts = dynamic(() => import('./OverviewCharts'), { ssr: false });

export default function OverviewContent() {
  const [viewMode, setViewMode] = useState<'Actual' | 'Budget' | 'Previous Year'>('Actual');
  const [branch, setBranch] = useState('All Branches');
  const { t } = useLanguage();
  const { currency, setCurrency, fx } = useCurrency();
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

  // [BARU] Kartu "Accounts Receivable"/"Accounts Payable" di bawah SEBELUMNYA
  // teks hardcoded ("Rp 1.24M", "Rp 320M overdue", dst) -- sekarang dihitung
  // dari transaksi client aktif (TransactionsContext, SAMA PERSIS dgn sumber
  // AR Aging Donut di OverviewCharts.tsx & halaman AR/AP), jadi ikut
  // ter-update otomatis begitu Zafeb AI selesai upload (TransactionsContext
  // sudah dengarkan listenClientDataChanged).
  const { transactions, isSampleData: txIsSample, addTransactions, refetch: refetchTransactions, loading: transactionsLoading } = useTransactions();
  // [BARU] State modal import di Financial Overview. Toast konfirmasi sudah
  // ditampilkan oleh ImportRekeningKoranModal sendiri (lihat handleConfirm
  // di dalamnya) -- tidak perlu toast tambahan di sini, sama seperti pola
  // handleImported() di TransactionsContent.tsx & TransactionsGroupPanel.tsx.
  const [showImportModal, setShowImportModal] = useState(false);
  const handleImported = (newTx: Transaction[]) => {
    addTransactions(newTx);
    setShowImportModal(false);
  };

  // [BARU] Tombol reload (ikon ArrowPathIcon) sekarang benar-benar memuat
  // ulang data, bukan cuma toast kosong:
  // 1. refetchTransactions() -> tarik ulang transaksi dari backend (lihat
  //    refetch di TransactionsContext, sumber AR/AP card & OverviewCharts).
  // 2. refreshKey berubah -> KPIBentoGrid & OverviewCharts di-remount lewat
  //    prop `key` di bawah, supaya useEffect fetch internal mereka
  //    (ambilKpiBento, fetchMonthlyPLForYear) ikut jalan ulang -- kedua
  //    komponen itu sebelumnya hanya fetch saat activeClientId/branch
  //    berubah, tidak ada cara lain memicu refetch dari luar.
  const [refreshKey, setRefreshKey] = useState(0);
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [lastUpdated, setLastUpdated] = useState<Date | null>(null);
  // Set sekali di client saat mount (bukan saat render server) supaya tidak
  // ada mismatch hydration antara waktu server & waktu browser.
  useEffect(() => { setLastUpdated(new Date()); }, []);
  const wasLoadingRef = useRef(false);
  useEffect(() => {
    if (isRefreshing && wasLoadingRef.current && !transactionsLoading) {
      setIsRefreshing(false);
      setLastUpdated(new Date());
      toast.success(t('Data dashboard diperbarui'));
    }
    wasLoadingRef.current = transactionsLoading;
  }, [transactionsLoading, isRefreshing, t]);
  const handleRefresh = () => {
    if (isRefreshing) return;
    setIsRefreshing(true);
    toast.info(t('Memperbarui data dashboard...'));
    refetchTransactions();
    setRefreshKey((k) => k + 1);
  };
  const formatLastUpdated = (d: Date) =>
    `${d.toLocaleDateString('id-ID', { day: '2-digit', month: 'short', year: 'numeric' })}, ${d.toLocaleTimeString('id-ID', { hour: '2-digit', minute: '2-digit' })} WIB`;

  const invoices = useMemo(() => invoicesFromTransactions(transactions), [transactions]);
  const arKpis = useMemo(() => arKpisFromInvoices(invoices, customersFromInvoices(invoices)), [invoices]);
  const bills = useMemo(() => billsFromTransactions(transactions), [transactions]);
  const { periodLabel } = useProfitLossData();
  const apKpis = useMemo(() => apKpisFromBills(bills, vendorsFromBills(bills)), [bills]);
  const punyaDataAR = !txIsSample && invoices.length > 0;
  const punyaDataAP = !txIsSample && bills.length > 0;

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
          <button
            onClick={() => setShowImportModal(true)}
            className="flex items-center gap-2 rounded-lg border border-neutral-300 bg-white px-3 py-2 text-sm font-medium text-neutral-900 shadow-sm transition-colors hover:border-neutral-700 hover:bg-neutral-50"
          >
            <Icon name="ArrowUpTrayIcon" size={14} className="text-neutral-500" />
            {t('Import')}
          </button>
          <button
            onClick={() => {
              if (transactions.length === 0) {
                toast.error(t('Tidak ada data untuk diekspor'));
                return;
              }
              exportOverviewToCsv(transactions, companyName);
              toast.success(t('Export dimulai'), { description: `${transactions.length} transaksi diunduh sebagai CSV` });
            }}
            className="flex items-center gap-2 rounded-lg border border-neutral-300 bg-white px-3 py-2 text-sm font-medium text-neutral-900 shadow-sm transition-colors hover:border-neutral-700 hover:bg-neutral-50"
          >
            <Icon name="ArrowDownTrayIcon" size={14} className="text-neutral-500" />
            {t('Export')}
          </button>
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
        <Link href="/accounts-receivable" className="group relative overflow-hidden rounded-[10px] border border-neutral-300 bg-white p-4 pt-5 shadow-sm transition-[border-color,box-shadow] duration-200 hover:border-neutral-700 hover:ring-1 hover:ring-neutral-700">
          <span className="absolute inset-x-0 top-0 h-0.5 bg-neutral-800" />
          <div className="mb-1 flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wide text-neutral-600">{t('Accounts Receivable')}</span>
            <Icon name="ArrowRightIcon" size={14} className="text-neutral-500 transition-colors group-hover:text-neutral-900" />
          </div>
          {punyaDataAR ? (
            <>
              <p className="text-lg font-semibold tabular-nums tracking-tight text-neutral-900">{formatMoney(arKpis.totalAR, currency)}</p>
              <p className="mt-0.5 text-[11px] font-medium text-danger">{formatMoney(arKpis.overdueAR, currency)} {t('overdue')} — {t('action required')}</p>
            </>
          ) : (
            <>
              <p className="text-lg font-semibold tabular-nums tracking-tight text-neutral-900">{fx('Rp 0')}</p>
              <p className="mt-0.5 text-[11px] font-medium text-neutral-500">{t('No data yet')}</p>
            </>
          )}
        </Link>
        <Link href="/accounts-payable" className="group relative overflow-hidden rounded-[10px] border border-neutral-300 bg-white p-4 pt-5 shadow-sm transition-[border-color,box-shadow] duration-200 hover:border-neutral-700 hover:ring-1 hover:ring-neutral-700">
          <span className="absolute inset-x-0 top-0 h-0.5 bg-neutral-800" />
          <div className="mb-1 flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wide text-neutral-600">{t('Accounts Payable')}</span>
            <Icon name="ArrowRightIcon" size={14} className="text-neutral-500 transition-colors group-hover:text-neutral-900" />
          </div>
          {punyaDataAP ? (
            <>
              <p className="text-lg font-semibold tabular-nums tracking-tight text-neutral-900">{formatMoney(apKpis.totalAP, currency)}</p>
              <p className="mt-0.5 text-[11px] font-medium text-warning">{formatMoney(apKpis.dueThisWeek, currency)} {t('due this week')}</p>
            </>
          ) : (
            <>
              <p className="text-lg font-semibold tabular-nums tracking-tight text-neutral-900">{fx('Rp 0')}</p>
              <p className="mt-0.5 text-[11px] font-medium text-neutral-500">{t('No data yet')}</p>
            </>
          )}
        </Link>
        <Link href="/ai-financial-analyst" className="group relative overflow-hidden rounded-[10px] border border-neutral-300 bg-white p-4 pt-5 shadow-sm transition-[border-color,box-shadow] duration-200 hover:border-neutral-700 hover:ring-1 hover:ring-neutral-700">
          <span className="absolute inset-x-0 top-0 h-0.5 bg-neutral-800" />
          <div className="mb-1 flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wide text-neutral-600">AI Financial Analyst</span>
            <Icon name="ArrowRightIcon" size={14} className="text-neutral-500 transition-colors group-hover:text-neutral-900" />
          </div>
          <p className="text-lg font-semibold tabular-nums tracking-tight text-neutral-900">0 analyses ready</p>
          <p className="mt-0.5 text-[11px] font-medium text-neutral-500">Ask a financial question →</p>
        </Link>
      </div>
      </div>

      {showImportModal && (
        <ImportRekeningKoranModal
          mode="append"
          onClose={() => setShowImportModal(false)}
          onImported={handleImported}
        />
      )}
    </div>
  );
}