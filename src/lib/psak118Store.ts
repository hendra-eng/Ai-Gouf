// Data layer halaman Financial Statements > PSAK 118, terhubung ke backend/modules/financial_statements/psak118_v1.py.
// Tanda angka: + menambah laba, - mengurangi laba.

const URL_ = `${process.env.NEXT_PUBLIC_API_BASE_URL || ''}/api/v1/reports/psak-118`;

export type Category = 'operating' | 'investing' | 'financing' | 'income_tax' | 'discontinued';
export type Nature = 'depreciation' | 'amortisation' | 'employee' | 'impairment' | 'inventory';
export type Lang = 'en' | 'id';
export interface Labelled { label: string; label_id: string }
export const L = (x: Labelled, lang: Lang) => (lang === 'id' ? x.label_id : x.label);

export interface RowAccount { code: string; name: string; amount: number; compare: number | null; review?: boolean }
export type StatementRow =
  | ({ type: 'category'; key: Category } & Labelled)
  | ({ type: 'line'; key: string; category: Category; amount: number; compare: number | null; accounts: RowAccount[] } & Labelled)
  | ({ type: 'sum'; key: string; of: string[]; amount: number; compare: number | null } & Labelled)
  | ({ type: 'subtotal'; key: string; required: boolean; amount: number; compare: number | null } & Labelled);
export interface Pair { amount: number; compare: number | null }
export type SubtotalKey = 'revenue' | 'gross_profit' | 'operating_profit' | 'profit_before_financing_tax' | 'profit_before_tax' | 'profit_continuing' | 'profit' | 'opdai';

export type Presentation = 'function' | 'nature';
export interface Statement { rows: StatementRow[]; summary: Record<Exclude<SubtotalKey, 'gross_profit'>, Pair> & { gross_profit?: Pair } }
type WithMonths<T> = T extends { type: 'line' } ? Omit<T, 'accounts'> & { months: number[]; accounts: (RowAccount & { months: number[] })[] } : T extends { type: 'category' } ? T : T & { months: number[] };
export type MonthRow = WithMonths<StatementRow>;
export interface Months { columns: string[]; rows: MonthRow[]; opdai: { amount: number; months: number[] } }
export interface Comprehensive { groups: ({ key: 'reclassified' | 'not_reclassified'; amount: number; compare: number | null; accounts: RowAccount[] } & Labelled)[]; oci: Pair; total: Pair }
export interface PositionLine extends Labelled { key: string; amount: number; compare: number; accounts: { code: string | null; name: string; amount: number; compare: number }[] }
export type PositionSection = 'current_assets' | 'non_current_assets' | 'current_liabilities' | 'non_current_liabilities' | 'equity';
export interface Position {
  as_of: string; compare_as_of: string; balanced: boolean; has_compare: boolean; sections: { key: PositionSection; lines: PositionLine[]; amount: number; compare: number }[];
  totals: Record<'assets' | 'liabilities' | 'equity' | 'liabilities_and_equity', { amount: number; compare: number }>;
}
export interface TransitionRow extends Labelled { section: string; section_label: string; section_label_id: string; amount: number; to: ({ category: Category; amount: number; moved: boolean; accounts: { code: string; name: string; amount: number }[] } & Labelled)[] }
export interface MixedAccount { code: string; name: string; kind: 'interest' | 'bank_charge'; category: Category; count: number; amount: number; sample: string }

export interface PsakAccount {
  code: string; name: string; section: string; line: string; in_coa: boolean; amount: number; compare: number | null;
  category: Category; kind: string; nature: Nature | null; reason: string; paragraph: string | null; review: boolean;
  source: 'rule' | 'user' | 'ai'; rule_category: Category; rule_nature: Nature | null;
  /** Nama baris buatan pengguna. `chosen` = kategorinya dipilih orang. `parts` = selisih kurs yang dibagi otomatis dari jurnalnya. */
  report_name: string | null; chosen: boolean; parts: { category: Category; amount: number; compare: number | null }[] | null;
}
export interface CashLine extends Labelled { key: string; amount: number; compare: number | null; accounts: { code: string; name: string; amount: number; compare: number | null }[] }
type CashTotal = 'operating_profit' | 'cash_from_operations' | 'operating_total' | 'investing_total' | 'financing_total' | 'net_before_fx' | 'fx_on_cash' | 'net_change' | 'opening_cash' | 'ending_cash';
export interface PsakCashFlow {
  net_before_fx: number; fx_on_cash: number; compare: Record<CashTotal, number> | null;
  operating_profit: number; adjustments: CashLine[]; working_capital: CashLine[]; tax: CashLine[]; investing: CashLine[]; financing: CashLine[];
  cash_from_operations: number; operating_total: number; investing_total: number; financing_total: number; net_change: number; opening_cash: number; ending_cash: number;
  matches: boolean; reconciled: boolean; cash_accounts_mapped: boolean; unmapped_depreciation: number; before: { operating: number; investing: number; financing: number };
}
export interface NatureTable { columns: ({ key: string } & Labelled)[]; rows: ({ key: Nature; columns: Record<string, number>; compare_columns: Record<string, number>; amount: number; compare: number | null; accounts: { code: string; name: string; amount: number }[] } & Labelled)[] }
export type MeasureBase = 'operating_profit' | 'profit_before_financing_tax' | 'profit_before_tax' | 'profit';
export interface MeasureInput { id: string; name: string; reason: string; base: MeasureBase; adjustments: { label: string; codes: string[]; tax_rate: number }[] }
export interface Measure {
  id: string; name: string; reason: string; base: MeasureBase; base_amount: number; base_compare: number | null; after_tax: boolean; amount: number; compare: number | null;
  adjustments: { label: string; codes: string[]; tax_rate: number; amount: number; compare: number | null; tax_effect: number; compare_tax_effect: number | null }[];
}
export interface Profile {
  framework: 'sak_indonesia' | 'sak_ep' | 'sak_emkm' | null; invest_financial: boolean; invest_property: boolean; customer_financing: boolean; financing_policy: 'related' | 'all'; presentation: Presentation; confirmed: boolean;
}
export type PsakView = 'statement' | 'position' | 'cash' | 'notes' | 'rules';
export interface PsakCheck { key: string; status: 'ok' | 'todo' | 'error'; title: string; text: string; view: PsakView }

export interface Psak118 {
  period: { start: string; end: string }; compare_period: { start: string; end: string }; has_data: boolean; has_compare: boolean;
  statement: Statement; statement_nature: Statement; months: Months | null; months_nature: Months | null; comprehensive: Comprehensive; position: Position;
  transition: { period: 'compare' | 'current'; rows: TransitionRow[] }; mixed: MixedAccount[];
  bridge: { old: number; new: number; moved: { code: string; name: string; from: string; to: Category; effect: number; reason: string }[] };
  cash_flow: PsakCashFlow; natures: NatureTable; measures: Measure[]; accounts: PsakAccount[]; checks: PsakCheck[];
  client: { company_name: string | null }; can_edit: boolean; ai: boolean;
  settings: { ready: boolean; profile: Profile; measures: MeasureInput[]; updated_at: string | null; updated_by: string | null };
  categories: ({ key: Category } & Labelled)[]; nature_options: ({ key: Nature } & Labelled)[];
}

export interface Suggestion { code: string; name: string; confirm: boolean; from: Category; from_nature: Nature | null; category: Category; nature: Nature | null; sure: boolean; reason: string }
export interface AiResult {
  suggestions: Suggestion[]; agreed: number; checked: number; missing: number;
  profile: { invest_financial: boolean; invest_property: boolean; customer_financing: boolean; reason: string } | null;
}

async function baca<T>(res: Response): Promise<T> {
  const j = (await res.json().catch(() => null)) as { status: string; message?: string; data: T; detail?: unknown } | null;
  if (!res.ok || j?.status !== 'success') throw new Error(j?.message || (typeof j?.detail === 'string' ? j.detail : '') || `Request failed (${res.status})`);
  return j.data;
}
const kirim = <T,>(path: string, method: 'PUT' | 'POST', body: unknown) => fetch(`${URL_}${path}`, { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }).then(r => baca<T>(r));

export const fetchPsak118 = (clientId: string, start: string, end: string, signal?: AbortSignal) =>
  fetch(`${URL_}?${new URLSearchParams({ management_client_id: clientId, start_date: start, end_date: end })}`, { signal, cache: 'no-store' }).then(r => baca<Psak118>(r));
export const savePsakSettings = (clientId: string, body: { profile?: Profile; measures?: MeasureInput[] }) => kirim<null>('/settings', 'PUT', { client_id: clientId, ...body });
/** Kategori & sifat `null` = kembali ke aturan bawaan; sifat 'none' = sengaja dikosongkan. `report_name` yang tidak dikirim tidak berubah. */
export const savePsakAccounts = (clientId: string, accounts: { code: string; category: Category | null; nature: Nature | 'none' | null; report_name?: string | null; source?: 'user' | 'ai'; reason?: string | null }[]) =>
  kirim<{ changed: number }>('/accounts', 'PUT', { client_id: clientId, accounts });
export const askPsakAi = (clientId: string) => kirim<AiResult>('/ai', 'POST', { client_id: clientId });

type Saved = { category?: Category | null; nature?: Nature | 'none' | null; report_name?: string | null; source?: string } & Record<string, unknown>;
export interface HistoryItem { what: 'account' | 'settings'; code: string | null; before: Saved; after: Saved; at: string; by: string | null }
export const fetchPsakHistory = (clientId: string, signal?: AbortSignal) =>
  fetch(`${URL_}/history?${new URLSearchParams({ management_client_id: clientId })}`, { signal, cache: 'no-store' }).then(r => baca<{ items: HistoryItem[] }>(r));
