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

/** Kesalahan dari backend beserta kodenya, supaya layar bisa menawarkan langkah berikutnya. */
export class ControlError extends Error {
  constructor(message: string, readonly code: string, readonly detail?: { ai?: boolean }) { super(message); }
}

export const readControl = <T,>(res: Response) => baca<T>(res);

async function baca<T>(res: Response): Promise<{ data: T; message: string }> {
  const json = await res.json().catch(() => null);
  if (!res.ok || !json || json.status !== 'success') {
    const d = json?.detail;
    throw new ControlError(json?.message || (typeof d === 'string' ? d : '') || (res.status === 403 ? 'Your account does not have access to do this.' : `Request failed (${res.status})`), json?.errors?.code ?? '', json?.errors?.detail);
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

// Rincian saldo awal AR / AP (backend modules/finance/opening_items_v1.py). Tidak ada jurnal baru.
/** file = daftar dari klien, ledger = disusun dari buku besar, journal = disusun dari pembayaran di jurnal. */
export type OpeningSource = 'file' | 'ledger' | 'journal';
export type OpeningReview = 'overpaid' | 'no_bill' | 'old';
export interface OpeningRow {
  row: number; party: string; /** "" / null = kosong di file. */ number: string; date: string | null; due_date: string | null; amount: number | null; account: string; notes: string; review: OpeningReview | null; estimated: boolean;
  action: 'new' | 'update' | 'same' | 'keep' | 'ask'; maybe: { id: string; number: string; date: string; party: string } | null;
}
export interface LedgerLine { date: string; amount: number; number: string; description: string }
export interface LedgerCompare {
  from: string; to: string; file: number; journals: number; difference: number; only_file: LedgerLine[]; only_file_count: number; only_file_total: number; only_journals: LedgerLine[]; only_journals_count: number; only_journals_total: number;
}
export interface OpeningPreview {
  /** Baris yang merupakan saldo satu akun per pelanggan / vendor, bukan satu invoice. */
  balances?: number;
  file_name: string; source: OpeningSource; ai: boolean; sheet: string | null; sheets: string[] | null; as_of: string; has_party: boolean; complete: boolean; total: number; already_there: number; already_there_count: number; ledger: number; difference: number;
  matched_payments: number; matched_amount: number; no_name: number; empty: { number: number; date: number; amount: number }; counts: Record<OpeningRow['action'], number>; replaced: number; removed: { count: number; amount: number };
  reading: { documents: number; settled: number; by_number: number; by_amount: number; to_check: number } | null; compare: LedgerCompare | null; unclear: number;
  problems: { row: number; name: string; reason: string }[]; problem_count: number; items: OpeningRow[];
}
export interface OpeningSummary {
  as_of: string; ledger: number; listed: number; difference: number; sources: { source: OpeningSource; count: number; amount: number }[]; to_check: number; no_name: number; from_journals: { count: number; balances?: number; amount: number }; ai: boolean;
}
export interface OpeningUpload { id: string; file_name: string; count: number; amount: number; created_at: string; created_by_name: string | null }
export interface OpeningSaved { import_id: string | null; created: number; updated: number; unchanged: number; kept: number; named: number; removed: number }
export const openingTemplateUrl = (side: ArApSide) => `${URL_CONTROL}/opening/template?side=${side}`;
export const fetchOpeningSummary = (side: ArApSide, clientId: string, signal?: AbortSignal) => ambil<OpeningSummary>('/opening/summary', { client_id: clientId, side }, signal);
export const previewOpening = async (side: ArApSide, clientId: string, file: File, o: { sheet?: string; ai?: boolean } = {}) => {
  const f = new FormData();
  f.set('client_id', clientId); f.set('side', side); f.set('file', file);
  if (o.sheet) f.set('sheet', o.sheet);
  if (o.ai) f.set('ai', 'true');
  return (await baca<OpeningPreview>(await fetch(`${URL_CONTROL}/opening/preview`, { method: 'POST', body: f }))).data;
};
export const previewFromJournals = (side: ArApSide, clientId: string) => ambil<OpeningPreview>('/opening/from-journals', { client_id: clientId, side });
/** `same` = jawaban untuk nomor yang mirip: true = invoice yang sama, false = invoice lain. */
export const saveOpening = (side: ArApSide, clientId: string, p: OpeningPreview, same: Record<number, boolean>, pakai: (i: OpeningRow) => boolean = () => true) => kirim<OpeningSaved>('POST', '/opening', {
  client_id: clientId, side, file_name: p.file_name, source: p.source,
  items: p.items.map((i, n) => ({ i, n })).filter(x => pakai(x.i)).map(({ i, n }) => ({ party: i.party, number: i.number, date: i.date, due_date: i.due_date, amount: i.amount, account: i.account, notes: i.notes, review: i.review, estimated: i.estimated,
    ...(i.action === 'ask' ? (same[n] ?? true) ? { same_as: i.maybe?.id } : { different: true } : {}) })),
});
export const fetchOpeningUploads = (side: ArApSide, clientId: string, signal?: AbortSignal) => ambil<OpeningUpload[]>('/opening', { client_id: clientId, side }, signal);
export const removeOpeningUpload = (clientId: string, id: string) => kirim<{ removed: number }>('DELETE', `/opening/${id}?${new URLSearchParams({ client_id: clientId })}`, undefined);

/** Baris yang perlu diperiksa orang: kelebihan bayar, pembayaran tanpa tagihan, tagihan yang sangat lama. */
export interface CheckBill { id: string; number: string; date: string; open: number; party: string; notes?: string }
export interface CheckLine { id: string; kind: string; number: string; date: string; party: string; amount: number; reason: OpeningReview; origin: OpeningSource | null; notes: string; same_amount: CheckBill[] }
export interface CheckList { items: CheckLine[]; count: number; amount: number; ai: boolean }
export interface AiSuggestion { id: string; kind: 'match' | 'name'; bill: CheckBill | null; party: string | null; reason: string }
export const fetchToCheck = (side: ArApSide, clientId: string, signal?: AbortSignal) => ambil<CheckList>('/opening/to-check', { client_id: clientId, side }, signal);
export const fetchOpenBills = (side: ArApSide, clientId: string, signal?: AbortSignal) => ambil<CheckBill[]>('/opening/open-bills', { client_id: clientId, side }, signal);
/** Beberapa saran dalam satu kali simpan; yang gagal dilaporkan beserta alasannya. */
export const applySuggestions = (side: ArApSide, clientId: string, items: { id: string; bill_id?: string; party?: string }[]) =>
  kirim<{ used: number; failed: { id: string; number: string; reason: string }[] }>('PUT', '/items/apply', { client_id: clientId, side, items });
export const markChecked = (side: ArApSide, clientId: string, ids: string[]) => kirim<{ updated: number }>('POST', '/opening/checked', { client_id: clientId, side, ids });
export const askAiSuggestions = async (side: ArApSide, clientId: string) =>
  (await baca<{ items: AiSuggestion[]; read: number }>(await fetch(`${URL_CONTROL}/opening/ai-suggestions`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ client_id: clientId, side }) }))).data;
