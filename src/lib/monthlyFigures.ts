'use client';

// Angka bulanan perusahaan aktif dalam rupiah penuh, dari mesin yang sama dengan Financial Statements
// (GET /reports/financial-statements/monthly-summary). Dipakai AI Financial Analyst dan Budget & Forecast.
// Tidak ada data contoh: perusahaan tanpa jurnal menghasilkan `data: null`.

import { useQuery } from '@tanstack/react-query';
import { useActiveClient } from '@/lib/activeClient';
import { ambilLaporanBulanan } from '@/app/zafeb-ai/lib/api';

export const BULAN = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

export interface MonthFigures {
  month: string; revenue: number; cogs: number; grossProfit: number; opex: number; ebitda: number; netProfit: number;
  operatingCash: number; investingCash: number; financingCash: number; openingCash: number; endingCash: number;
}
/** Akun laba rugi; `byMonth` = nilai bulan itu saja. Pendapatan dan beban sama-sama positif. */
export interface PlAccount { code: string; name: string; kind: 'revenue' | 'cost'; bucket: string | null; byMonth: number[]; total: number }
export interface MonthlyFigures { year: number; months: MonthFigures[]; accounts: PlAccount[]; cashMapped: boolean; periodLabel: string }

/* eslint-disable @typescript-eslint/no-explicit-any */
export function susunBulanan(hasil: any, year: number): MonthlyFigures | null {
  const n: number = hasil?.bulan_terakhir ?? 0;
  if (!n) return null;
  const selisih = (v: number[]) => Array.from({ length: n }, (_, i) => (v[i] ?? 0) - (i ? v[i - 1] ?? 0 : 0));
  const accounts: PlAccount[] = Object.entries<any>(hasil.trial_balance_bulanan ?? {})
    .filter(([, a]) => a.kategori === 'PENDAPATAN' || a.kategori === 'BEBAN')
    .map(([code, a]) => ({
      code, name: a.nama_akun || code, kind: a.kategori === 'PENDAPATAN' ? 'revenue' as const : 'cost' as const, bucket: a.ember ?? null,
      byMonth: selisih(a.per_bulan ?? []), total: a.per_bulan?.[n - 1] ?? 0,
    }));
  const jumlah = (i: number, pilih: (a: PlAccount) => boolean) => accounts.reduce((t, a) => (pilih(a) ? t + a.byMonth[i] : t), 0);
  const kas = hasil.arus_kas_bulanan?.per_bulan ?? [];
  const months = Array.from({ length: n }, (_, i): MonthFigures => {
    const revenue = jumlah(i, a => a.kind === 'revenue');
    const cogs = jumlah(i, a => a.bucket === 'cogs');
    const opex = jumlah(i, a => a.bucket === 'opex');
    return {
      month: BULAN[i], revenue, cogs, grossProfit: revenue - cogs, opex, ebitda: revenue - cogs - opex,
      netProfit: revenue - jumlah(i, a => a.kind === 'cost'),
      operatingCash: kas[i]?.operating_cf ?? 0, investingCash: kas[i]?.investing_cf ?? 0, financingCash: kas[i]?.financing_cf ?? 0,
      openingCash: kas[i]?.begin_cash ?? 0, endingCash: kas[i]?.end_cash ?? 0,
    };
  });
  return { year, months, accounts, cashMapped: !!hasil.arus_kas_bulanan?.cash_accounts_mapped, periodLabel: n === 1 ? `Jan ${year}` : `Jan – ${BULAN[n - 1]} ${year}` };
}

export function useMonthlyFigures() {
  const { activeClientId, activeClientName, hydrated } = useActiveClient();
  const kid = activeClientId ? String(activeClientId) : null;
  const year = new Date().getFullYear();
  const q = useQuery({
    queryKey: ['fs', 'monthly-figures', kid, year],
    queryFn: async () => susunBulanan((await ambilLaporanBulanan(kid as string, year)).hasil, year),
    enabled: hydrated && !!kid,
  });
  return { data: q.data ?? null, loading: !hydrated || (!!kid && q.isPending), error: q.error instanceof Error ? q.error.message : null, refresh: () => { void q.refetch(); }, clientId: kid, companyName: activeClientName ?? '', year };
}

export const totalOf = (rows: MonthFigures[], k: keyof Omit<MonthFigures, 'month'>) => rows.reduce((t, r) => t + r[k], 0);
