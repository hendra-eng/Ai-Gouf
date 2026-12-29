// Data layer Trial Balance (src/app/financial-statements/trial-balance),
// terhubung ke backend/modules/financial_statements/trial_balance_v1.py:
//   GET /api/v1/reports/trial-balance            TB per akun per bulan + YTD
//   GET /api/v1/reports/trial-balance/check      cocokkan laporan keuangan dengan TB
//   GET /api/v1/reports/trial-balance/periods    tahun yang punya transaksi
//
// `status_filter=posted` = angka resmi, dibaca dari saldo per akun yang sama dengan Financial Statements.
// `status_filter=all` = Working: draft / pending / approved ikut, dari modul transaksi.

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || '';
const TB_URL = `${API_BASE_URL}/api/v1/reports/trial-balance`;

export type TbInclude = 'non_zero' | 'with_activity' | 'all';
export type TbStatusFilter = 'all' | 'posted';

/** `debit` / `kredit` = seluruh mutasi bulan itu; `adj_*` = bagiannya yang berasal dari jurnal penyesuaian. */
export interface TbMonth { debit: number; kredit: number; balance: number; adj_debit: number; adj_kredit: number }

/** Kolom tampilan ringkas untuk periode terpilih. Saldo di sisi normal akun. */
export interface TbRange { opening: number; debit: number; kredit: number; ending: number; adj_debit: number; adj_kredit: number; before_adjustment: number }

/** Tempat akun di laporan keuangan. */
export interface TbGoesTo {
  statement: 'Balance Sheet' | 'Profit & Loss'; section: string; section_label: string; line: string;
  cash_flow: string | null; is_cash: boolean; coa_id: string | null; warnings: { code: string; message: string }[];
}

export interface TbAccount {
  range: TbRange;
  goes_to: TbGoesTo | null;
  /** Saldo akhir ada di sisi yang berlawanan dengan sifat akunnya, mis. utang bersaldo debit. */
  unusual: boolean;
  account_code: string;
  account_name: string;
  account_head: string | null;
  group: string;
  tipe: 'neraca' | 'pnl';
  normal_balance: 'DEBIT' | 'CREDIT';
  in_coa: boolean;
  opening_balance: number;
  months: TbMonth[];
  total_debit: number;
  total_kredit: number;
  ytd: number;
  /** Nominal yang statusnya belum posted (draft / pending / approved) s.d. akhir periode. */
  unposted_debit: number;
  unposted_kredit: number;
  unposted_lines: number;
}

export interface TbGroup {
  key: string;
  label: string;
  tipe: 'neraca' | 'pnl';
  normal_balance: 'DEBIT' | 'CREDIT';
  accounts: TbAccount[];
  total: {
    opening_balance: number;
    months: TbMonth[];
    ytd: number;
    unposted_debit: number;
    unposted_kredit: number;
    range: TbRange;
  };
}

export interface TbStatusSummary {
  status: string;
  posted: boolean;
  journals: number;
  lines: number;
  debit: number;
  kredit: number;
}

export interface TrialBalance {
  periode: { year: number; end_month: number; start_date: string; end_date: string; months: string[]; include: TbInclude; range_start: string };
  range: {
    debit: number; kredit: number; adj_debit: number; adj_kredit: number; profit_opening: number; profit_ending: number; profit_before_adjustment: number;
    total_asset: number; total_liabilities_equity: number; difference: number;
  };
  /** ledger = saldo per akun yang sama dengan Financial Statements; modules = langsung dari modul transaksi. */
  source: 'ledger' | 'modules';
  groups: TbGroup[];
  carry_forward: { prior_year_profit: number };
  current_year_profit: { months: number[]; cumulative: number[]; ytd: number };
  totals: {
    total_asset: number[];
    total_liabilities_equity: number[];
    control: number[];
    total_asset_ytd: number;
    total_liabilities_equity_ytd: number;
    control_ytd: number;
  };
  balance_check: { total_debit: number; total_kredit: number; difference: number; debit_equals_kredit: boolean; balance_sheet_balanced: boolean };
  status_summary: TbStatusSummary[];
  unposted: { lines: number; has_unposted: boolean; debit: number; kredit: number };
  tanpa_coa: { accounts: number; codes: string[]; debit: number; kredit: number; coa_available: boolean };
  has_data: boolean;
  filter: { status_filter: TbStatusFilter; management_client_id: string | null; client_id: string | null };
}

export interface TbPeriods {
  years: { year: number; last_month: number; active_months: number[] }[];
  default_year: number;
}

export interface TbQuery {
  managementClientId: string;
  year: number;
  endMonth?: number;
  include: TbInclude;
  statusFilter: TbStatusFilter;
  /** Periode persis (yyyy-mm-dd); menggantikan year & endMonth. */
  startDate?: string;
  endDate?: string;
}

export type TbStatementKey = 'balance_sheet' | 'profit_loss' | 'cash_flow' | 'changes_in_equity';
export interface TbStatementCheck {
  key: TbStatementKey; label: string; matched: boolean; difference: number; needs_mapping?: boolean;
  figures: { label: string; trial_balance: number; statement: number; difference: number }[];
}
interface TbIssueAccount { code: string; name: string; balance: number; message?: string }
export interface TbCheck {
  start: string; end: string; source: 'ledger' | 'modules'; has_data: boolean; matched: boolean; statements: TbStatementCheck[];
  ledger?: { active: boolean; matched: boolean | null; different: number };
  issues?: {
    unposted: { module: string; label: string; count: number; oldest: string | null }[];
    not_in_coa: TbIssueAccount[]; mapping: TbIssueAccount[]; negative_cash: TbIssueAccount[];
    unbalanced_journals: { number: string; date: string; source: string; debit: number; credit: number; difference: number }[];
  };
}

interface ApiEnvelope<T> {
  status: 'success' | 'error';
  message: string;
  data: T | null;
}

async function getJson<T>(url: string, signal?: AbortSignal): Promise<T> {
  const res = await fetch(url, { signal, cache: 'no-store' });
  const json = (await res.json().catch(() => null)) as ApiEnvelope<T> | null;
  if (!res.ok || !json || json.status !== 'success') {
    throw new Error(json?.message || `Request failed (${res.status})`);
  }
  return json.data as T;
}

export function fetchTrialBalance(q: TbQuery, signal?: AbortSignal): Promise<TrialBalance> {
  const params = new URLSearchParams({
    management_client_id: q.managementClientId,
    year: String(q.year),
    include: q.include,
    status_filter: q.statusFilter,
  });
  if (q.endMonth) params.set('end_month', String(q.endMonth));
  if (q.startDate) params.set('start_date', q.startDate);
  if (q.endDate) params.set('end_date', q.endDate);
  return getJson<TrialBalance>(`${TB_URL}?${params}`, signal);
}

export function fetchTbCheck(managementClientId: string, start: string, end: string, full: boolean, signal?: AbortSignal): Promise<TbCheck> {
  const params = new URLSearchParams({ management_client_id: managementClientId, start_date: start, end_date: end, full: String(full) });
  return getJson<TbCheck>(`${TB_URL}/check?${params}`, signal);
}

export function fetchTrialBalancePeriods(managementClientId: string, statusFilter: TbStatusFilter, signal?: AbortSignal): Promise<TbPeriods> {
  const params = new URLSearchParams({ management_client_id: managementClientId, status_filter: statusFilter });
  return getJson<TbPeriods>(`${TB_URL}/periods?${params}`, signal);
}
