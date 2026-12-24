// Data layer halaman Ledger Check (buku besar permanen): backend/modules/financial_statements/ledger_v1.py

const URL_LEDGER = `${process.env.NEXT_PUBLIC_API_BASE_URL || ''}/api/v1/reports/ledger`;

export interface LedgerDiffDocument {
  source_kind: string; source_id: string; document_no: string | null; date: string;
  issue: 'not_recorded' | 'source_removed' | 'changed'; module_amount: number; ledger_amount: number;
}
export interface LedgerCheck {
  matched: boolean;
  module_documents: number; ledger_documents: number; module_lines: number; ledger_lines: number;
  different_documents: number; documents: LedgerDiffDocument[];
  accounts: { account_code: string; module_balance: number; ledger_balance: number; difference: number }[];
  unbalanced_documents: number; unbalanced: string[];
  /** Saldo bulanan yang tidak sama dengan buku besar (migration 85). */
  different_months?: number;
}
export interface LedgerStatus {
  available: boolean;
  mode?: 'shadow' | 'active';
  filled_at?: string | null; lines?: number; cancelled_lines?: number; documents?: number; last_entry_at?: string | null; pending?: number;
  last_check_at?: string | null; last_check?: LedgerCheck | null; changed_at?: string | null; changed_by?: string | null;
  permissions: { check: boolean; manage: boolean };
}
export interface LedgerCorrection {
  source_kind: string; source_id: string; revision: number; document_no: string | null; date: string; reason: string;
  corrected_at: string; old_amount: number; new_amount: number;
}
export interface LedgerEntry {
  id: number; entry_type: 'post' | 'cancel'; revision: number; entry_date: string; account_code: string; account_name: string | null;
  debit: number; credit: number; reason: string; created_at: string;
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${URL_LEDGER}${path}`, { cache: 'no-store', ...init });
  const json = await res.json().catch(() => null);
  if (!res.ok || json?.status !== 'success') throw new Error(json?.message || json?.detail || `Request failed (${res.status})`);
  return json.data as T;
}
const post = <T,>(path: string, body: object) => call<T>(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
const q = (p: Record<string, string>) => `?${new URLSearchParams(p)}`;

export const fetchLedgerStatus = (id: string) => call<LedgerStatus>(`/status${q({ management_client_id: id })}`);
export const fetchLedgerCorrections = (id: string) => call<{ items: LedgerCorrection[] }>(`/corrections${q({ management_client_id: id })}`);
export const fetchLedgerDocument = (id: string, kind: string, source: string) =>
  call<{ entries: LedgerEntry[] }>(`/document${q({ management_client_id: id, source_kind: kind, source_id: source })}`);
export const runLedgerCheck = (id: string) => post<LedgerCheck>('/check', { management_client_id: id });
export const syncLedger = (id: string) => post<{ posted: number; skipped_locked: number; check: LedgerCheck }>('/sync', { management_client_id: id });
export const setLedgerMode = (id: string, mode: 'shadow' | 'active') => post<LedgerStatus>('/mode', { management_client_id: id, mode });
