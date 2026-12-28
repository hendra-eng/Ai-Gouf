// AR, AP, Fixed Assets, dan Inventory dibandingkan dengan Trial Balance, serta rincian AR / AP yang berasal dari jurnal.
// Backend: modules/finance/control_v1.py (/api/v1/finance/control). Tidak ada yang mengubah jurnal atau saldo.

import { refreshNavBadges } from './navBadges';
import { ARAP_EVENT, type ArApSide } from './receivablesPayablesStore';

export const URL_CONTROL = `${process.env.NEXT_PUBLIC_API_BASE_URL || ''}/api/v1/finance/control`;
/** Akun kontrol berubah: semua perbandingan dimuat ulang. */
export const CONTROL_EVENT = 'gouf-control-changed';

export type ControlModule = 'ar' | 'ap' | 'fixed_assets' | 'inventory';
export type ControlRole = 'ar' | 'ap' | 'fa_cost' | 'fa_accum' | 'inventory';
export type ControlStatus = 'not_set' | 'empty' | 'matched' | 'no_details' | 'difference';

export interface ControlSummary {
  module: ControlModule; label: string; href: string; status: ControlStatus; matched: boolean; confirmed: boolean;
  ledger: number; subledger: number; difference: number; unnamed_lines: number;
}
export interface ControlAccount {
  id: string; account_code: string; source_acc_no: string | null; account_name: string; account_classification: 'ASSET' | 'LIABILITY';
  suggested: ControlRole | null; role: ControlRole | null; balance?: number;
}
export interface ControlAccounts { accounts: ControlAccount[]; confirmed: { at: string; by: string | null } | null }

export interface ControlEntry { part: string; source_kind: string; source_id: string; date: string | null; document_no: string | null; description: string | null; amount: number }
export interface ControlPart { key: string; label: string; ledger: number; subledger: number; difference: number; accounts: { code: string; name: string; balance: number }[] }
/** Fixed Assets / Inventory vs Trial Balance. Daftar penyebab hanya ada kalau `detail` diminta. */
export interface RegisterCheck {
  as_of: string; status: ControlStatus; matched: boolean; confirmed: boolean; ledger: number; subledger: number; difference: number;
  accounts: { code: string; name: string; balance: number }[]; parts: ControlPart[];
  ledger_only?: ControlEntry[]; ledger_only_count?: number; register_only?: ControlEntry[]; register_only_count?: number;
}

export interface PartyNames {
  parties: { name: string; documents: number; balance: number }[];
  merged: { name: string; party: string }[];
  suggestions: { names: [string, string]; suggested: string }[];
}
export interface NameFile { id: string; file_name: string; uploaded_at: string; lines: number; available: boolean }
export interface NameResult { lines: number; filled: number; missing_files: string[]; failed_files: string[] }

async function baca<T>(res: Response): Promise<{ data: T; message: string }> {
  const json = await res.json().catch(() => null);
  if (!res.ok || !json || json.status !== 'success') {
    const d = json?.detail;
    throw new Error(json?.message || (typeof d === 'string' ? d : '') || (res.status === 403 ? 'Your account does not have access to do this.' : `Request failed (${res.status})`));
  }
  return { data: json.data as T, message: json.message };
}
const ambil = async <T,>(path: string, params: Record<string, string>, signal?: AbortSignal) =>
  (await baca<T>(await fetch(`${URL_CONTROL}${path}?${new URLSearchParams(params)}`, { cache: 'no-store', signal }))).data;

async function kirim<T>(method: 'POST' | 'PUT' | 'DELETE', path: string, body: unknown) {
  const form = typeof FormData !== 'undefined' && body instanceof FormData;
  const r = await baca<T>(await fetch(`${URL_CONTROL}${path}`, { method, headers: form || body === undefined ? undefined : { 'Content-Type': 'application/json' }, body: form ? body : body === undefined ? undefined : JSON.stringify(body) }));
  window.dispatchEvent(new Event(CONTROL_EVENT));
  window.dispatchEvent(new Event(ARAP_EVENT));
  refreshNavBadges();
  return r;
}

export const fetchControlStatus = (clientId: string, asOf: string, signal?: AbortSignal) => ambil<ControlSummary[]>('/status', { client_id: clientId, as_of: asOf }, signal);
export const fetchControlAccounts = (clientId: string, signal?: AbortSignal) => ambil<ControlAccounts>('/accounts', { client_id: clientId }, signal);
export const saveControlAccounts = (clientId: string, roles: Record<string, ControlRole>) => kirim<ControlAccounts>('PUT', '/accounts', { client_id: clientId, roles });
export const fetchRegisterCheck = (module: 'fixed_assets' | 'inventory', clientId: string, asOf: string, detail: boolean, signal?: AbortSignal) =>
  ambil<RegisterCheck>(module === 'fixed_assets' ? '/fixed-assets' : '/inventory', { client_id: clientId, as_of: asOf, detail: String(detail) }, signal);

export const fetchPartyNames = (side: ArApSide, clientId: string, signal?: AbortSignal) => ambil<PartyNames>('/parties', { client_id: clientId, side }, signal);
export const mergeNames = (side: ArApSide, clientId: string, names: string[], party: string) => kirim<PartyNames>('PUT', '/parties/merge', { client_id: clientId, side, names, party });
export const splitName = (side: ArApSide, clientId: string, name: string) => kirim<PartyNames>('POST', '/parties/split', { client_id: clientId, side, name });
export const keepNamesApart = (side: ArApSide, clientId: string, names: string[]) => kirim<PartyNames>('POST', '/parties/not-same', { client_id: clientId, side, names });

export const updateJournalItems = (side: ArApSide, clientId: string, ids: string[], change: { party?: string; due_date?: string; due_days?: number; clear_due_date?: boolean }) =>
  kirim<{ updated: number }>('PUT', '/items', { client_id: clientId, side, ids, ...change });
export const matchJournalPayment = (side: ArApSide, clientId: string, paymentId: string, mode: 'bill' | 'auto' | 'none', billId?: string) =>
  kirim<{ updated: number }>('PUT', '/items/match', { client_id: clientId, side, payment_id: paymentId, bill_id: billId ?? null, mode });

export const fetchNameFiles = (clientId: string, signal?: AbortSignal) => ambil<NameFile[]>('/names/files', { client_id: clientId }, signal);
export const readNamesFromFiles = (clientId: string, file?: File) => {
  const f = new FormData();
  f.set('client_id', clientId);
  if (file) f.set('file', file);
  return kirim<NameResult>('POST', '/names/read', f);
};

// Invoice / bill yang belum lunas per saldo awal (backend modules/finance/opening_items_v1.py). Tidak ada jurnal baru.
export interface OpeningRow { row: number; party: string; number: string; date: string; due_date: string | null; amount: number; account: string; notes: string; action: 'new' | 'update' | 'same' }
export interface OpeningPreview {
  file_name: string; sheet: string; sheets: string[] | null; as_of: string; has_party: boolean; total: number; already_there: number; already_there_count: number; ledger: number; difference: number;
  matched_payments: number; matched_amount: number; no_name: number; counts: Record<OpeningRow['action'], number>; problems: { row: number; name: string; reason: string }[]; problem_count: number; items: OpeningRow[];
}
export interface OpeningUpload { id: string; file_name: string; count: number; amount: number; created_at: string; created_by_name: string | null }
export const openingTemplateUrl = (side: ArApSide) => `${URL_CONTROL}/opening/template?side=${side}`;
export const previewOpening = async (side: ArApSide, clientId: string, file: File, sheet?: string) => {
  const f = new FormData();
  f.set('client_id', clientId); f.set('side', side); f.set('file', file);
  if (sheet) f.set('sheet', sheet);
  return (await baca<OpeningPreview>(await fetch(`${URL_CONTROL}/opening/preview`, { method: 'POST', body: f }))).data;
};
export const saveOpening = (side: ArApSide, clientId: string, p: OpeningPreview) => kirim<{ import_id: string | null; created: number; updated: number; unchanged: number }>('POST', '/opening', {
  client_id: clientId, side, file_name: p.file_name,
  items: p.items.map(({ party, number, date, due_date, amount, account, notes }) => ({ party, number, date, due_date, amount, account, notes })),
});
export const fetchOpeningUploads = (side: ArApSide, clientId: string, signal?: AbortSignal) => ambil<OpeningUpload[]>('/opening', { client_id: clientId, side }, signal);
export const removeOpeningUpload = (clientId: string, id: string) => kirim<{ removed: number }>('DELETE', `/opening/${id}?${new URLSearchParams({ client_id: clientId })}`, undefined);
