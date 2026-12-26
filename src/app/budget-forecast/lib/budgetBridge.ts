'use client';

// Anggaran & perkiraan setahun. Actual dari buku besar (monthlyFigures), anggaran dari tabel planning_budgets.
// Target dikunci dari dasar yang disimpan bersama anggaran (base_revenue, base_opex), jadi tidak ikut bergerak ketika
// angka aktual berubah. Perusahaan tanpa anggaran: `plan` null, tidak ada angka bawaan.
// Semua nilai dalam rupiah penuh.

import { useMemo } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useActiveClient } from '@/lib/activeClient';
import { ambilForecastAssumption, daftarScenario, hapusScenario, simpanForecastAssumption, tambahScenario } from '@/app/zafeb-ai/lib/api';
import { BULAN, totalOf, useMonthlyFigures, type MonthFigures, type MonthlyFigures } from '@/lib/monthlyFigures';

export interface BudgetAssumption {
  base_revenue: number; base_opex: number; revenue_growth_pct: number; cogs_pct: number; opex_growth_pct: number;
  collection_rate_pct: number; tax_rate_pct: number; capex: number; interest_expense: number;
  updated_at?: string; updated_by?: string | null;
}
export type LineKey = 'revenue' | 'cogs' | 'grossProfit' | 'opex' | 'ebitda' | 'netProfit';
export type Lines = Record<LineKey, number>;
export interface Scenario { id: string; nama_skenario: string; revenue_growth_pct: number | null; cogs_pct: number | null; opex_growth_pct: number | null; tax_rate_pct: number | null; created_by: string | null }

export const LINE_LABEL: Record<LineKey, string> = { revenue: 'Revenue', cogs: 'Cost of sales', grossProfit: 'Gross profit', opex: 'Operating expenses', ebitda: 'EBITDA', netProfit: 'Net profit' };
export const LINE_KEYS = Object.keys(LINE_LABEL) as LineKey[];
/** Kenaikan yang berarti lebih buruk. */
export const isCost = (k: LineKey) => k === 'cogs' || k === 'opex';

/** Rencana setahun dari satu set asumsi. */
export function planOf(a: Pick<BudgetAssumption, 'base_revenue' | 'base_opex' | 'revenue_growth_pct' | 'cogs_pct' | 'opex_growth_pct' | 'tax_rate_pct' | 'interest_expense'>): Lines {
  const revenue = a.base_revenue * (1 + a.revenue_growth_pct / 100);
  const cogs = revenue * a.cogs_pct / 100;
  const opex = a.base_opex * (1 + a.opex_growth_pct / 100);
  const ebitda = revenue - cogs - opex;
  const sebelumPajak = ebitda - a.interest_expense;
  return { revenue, cogs, grossProfit: revenue - cogs, opex, ebitda, netProfit: sebelumPajak - Math.max(0, sebelumPajak) * a.tax_rate_pct / 100 };
}
export const actualOf = (rows: MonthFigures[]): Lines => Object.fromEntries(LINE_KEYS.map(k => [k, totalOf(rows, k)])) as Lines;
export const scale = (l: Lines, f: number): Lines => Object.fromEntries(LINE_KEYS.map(k => [k, l[k] * f])) as Lines;

/** Titik awal formulir: rata-rata bulan yang sudah ada datanya, disetahunkan. */
export function defaultsFrom(f: MonthlyFigures | null): BudgetAssumption {
  const n = f?.months.length ?? 0;
  const a = n ? scale(actualOf(f!.months), 12 / n) : null;
  return {
    base_revenue: Math.round(a?.revenue ?? 0), base_opex: Math.round(a?.opex ?? 0), revenue_growth_pct: 0,
    cogs_pct: a && a.revenue > 0 ? Math.round(Math.max(0, Math.min(100, a.cogs / a.revenue * 100)) * 10) / 10 : 0,
    opex_growth_pct: 0, collection_rate_pct: 100, tax_rate_pct: 0, capex: 0, interest_expense: 0,
  };
}

export function useBudget() {
  const { activeClientId, hydrated } = useActiveClient();
  const kid = activeClientId ? String(activeClientId) : null;
  const figures = useMonthlyFigures();
  const qc = useQueryClient();
  const { year } = figures;
  const q = useQuery({
    queryKey: ['budget', kid, year], enabled: hydrated && !!kid,
    queryFn: async () => ((await ambilForecastAssumption(kid, year)) as { assumption: BudgetAssumption | null }).assumption,
  });
  const s = useQuery({
    queryKey: ['budget-scenarios', kid, year], enabled: hydrated && !!kid,
    queryFn: async () => ((await daftarScenario(kid, year)) as { scenarios: Scenario[] }).scenarios,
  });
  const months = figures.data?.months;
  const hitung = useMemo(() => {
    const n = months?.length ?? 0;
    const actual = months && n ? actualOf(months) : null;
    const plan = q.data ? planOf(q.data) : null;
    return { n, actual, plan, planToDate: plan ? scale(plan, n / 12) : null, forecast: actual ? scale(actual, 12 / n) : null };
  }, [months, q.data]);

  return {
    ...figures, ...hitung, assumption: q.data ?? null, scenarios: s.data ?? [],
    loading: figures.loading || (!!kid && q.isPending),
    error: figures.error ?? (q.error instanceof Error ? q.error.message : null),
    save: async (a: BudgetAssumption) => { await simpanForecastAssumption(kid, year, a); await qc.invalidateQueries({ queryKey: ['budget', kid, year] }); },
    addScenario: async (nama: string, v: Partial<Record<'revenue_growth_pct' | 'cogs_pct' | 'opex_growth_pct' | 'tax_rate_pct', number>>) => { await tambahScenario(kid, year, nama, v); await s.refetch(); },
    removeScenario: async (id: string) => { await hapusScenario(kid, id); await s.refetch(); },
  };
}
export { BULAN };
