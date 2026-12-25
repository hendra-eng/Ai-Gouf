// Import Center: satu file untuk semua modul transaksi. Pasangan backend: modules/transactions/import_package_v1.py
import { advanced, companyQuery } from '@/lib/advancedTransactions';

export type ImportModule = 'sales' | 'purchase' | 'bank-cash' | 'journal-entry' | 'other';
export const MODULES: ImportModule[] = ['sales', 'purchase', 'bank-cash', 'journal-entry', 'other'];
export const MODULE_LABEL: Record<ImportModule, string> = { sales: 'Sales', purchase: 'Purchase', 'bank-cash': 'Cash & Bank', 'journal-entry': 'Journal Entry', other: 'Other' };
/** Langsung ke tab daftar transaksi, tempat draft hasil impor terlihat. */
export const MODULE_HREF: Record<ImportModule, string> = {
  sales: '/transactions/sales?tab=sales-transaction', purchase: '/transactions/purchase/transaction', 'bank-cash': '/transactions/bank-cash/transactions',
  'journal-entry': '/transactions/journal-entry/transactions', other: '/transactions/other?tab=transaction',
};

export type Section = {
  id: string; sheet: string; split: string | null; module: ImportModule | null; remembered: boolean; reason: string | null; header_row: number | null;
  headers: string[]; row_count: number; sample: { row: number; cells: string[] }[]; mappings: Partial<Record<ImportModule, Record<string, string>>>;
};
export type Inspection = { filename: string; file_sha256: string; sections: Section[]; fields: Record<ImportModule, { required: string[]; optional: string[] }> };
export type ModuleSummary = { module: ImportModule; documents: number; ready: number; warning: number; blocked: number; existing: number; amount: string; created: number };
export type ImportStatus = 'staged' | 'committed' | 'cancelled';
export type ImportHead = {
  id: string; filename: string; status: ImportStatus; revision: number; created_by: string; created_by_name: string | null; created_at: string;
  committed_at: string | null; cancel_reason: string | null; modules: ModuleSummary[];
};
export type DocState = 'ready' | 'warning' | 'blocked' | 'existing' | 'created' | 'left_out';
/** Kode akun di file yang belum ada di COA (unmatched) / yang sudah dicocokkan pengguna (matched). */
export type FileAccount = { code: string; name: string; documents: number; amount: string; suggestions?: string[]; /** Nama akunnya nyaris sama persis, aman diisi otomatis. */ sure?: boolean; acc_no?: string; account_name?: string };
export type ImportDoc = {
  batch_id: string; key: string; module: ImportModule; sheet: string | null; reference: string; date: string | null; party: string; description: string; amount: string | null;
  rows: number[]; errors: string[]; warnings: string[]; sorted_from_journal: boolean; state: DocState; id: string | null; number: string | null;
};
export type ImportPackage = ImportHead & {
  digest: string; period: [string, string] | null; unmatched: FileAccount[]; matched: FileAccount[];
  skipped: { sheet: string; split: string | null; reason: string; rows: number[] }[]; documents: ImportDoc[];
};
export type ImportDocDetail = { lines: { account: string; account_name: string; debit: string; credit: string; description: string }[]; details: { notes?: string[] } & Record<string, unknown> };

const BASE = '/import-center/packages';
const url = (path: string) => (process.env.NEXT_PUBLIC_API_BASE_URL || '') + '/api/v1/transactions/advanced' + BASE + path;
const PUTUS = [408, 502, 503, 504, 524];

/** Kegagalan jaringan / batas waktu proxy: permintaan mungkin masih dikerjakan server. */
class Terputus extends Error {}

async function kirim<T>(path: string, body: FormData | string): Promise<T> {
  let res: Response;
  try {
    res = await fetch(url(path), { method: 'POST', body, credentials: 'include', cache: 'no-store', headers: typeof body === 'string' ? { 'Content-Type': 'application/json' } : undefined });
  } catch {
    throw new Terputus('Connection lost.');
  }
  const j = await res.json().catch(() => null);
  if (res.ok && j?.status === 'success') return j.data as T;
  if (res.status === 413) throw new Error('The server refused this file because it is too large. Split it by month.');
  if (!j && (PUTUS.includes(res.status) || res.status === 500)) throw new Terputus('Connection lost.');
  throw new Error(typeof j?.detail === 'string' ? j.detail : j?.message || 'The import request failed. Try again.');
}

/** File besar bisa lebih lama dari batas waktu proxy. Server tetap menyelesaikannya, jadi hasilnya ditunggu di sini. */
async function tunggu(cid: string, id: string, selesai: (p: ImportPackage) => boolean): Promise<ImportPackage> {
  const batas = Date.now() + 5 * 60_000;
  while (Date.now() < batas) {
    await new Promise(r => setTimeout(r, 4000));
    const p = await getImport(cid, id).catch(() => null);
    if (p && selesai(p)) return p;
  }
  throw new Error('No answer from the server yet. Open this file from Import history in a few minutes before uploading it again.');
}

export const inspectImport = (cid: string, file: File) => {
  const f = new FormData(); f.append('file', file); f.append('management_client_id', cid);
  return kirim<Inspection>('/inspect', f);
};

const idBaru = () => {
  const b = crypto.getRandomValues(new Uint8Array(16)); b[6] = (b[6] & 15) | 64; b[8] = (b[8] & 63) | 128;
  const h = Array.from(b, x => x.toString(16).padStart(2, '0')).join('');
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
};

export async function stageImport(cid: string, file: File, sha: string, sections: { id: string; module: ImportModule; mapping: Record<string, string> }[], sortJournals: boolean) {
  const id = idBaru(), f = new FormData();
  f.append('file', file); f.append('management_client_id', cid); f.append('expected_file_sha256', sha); f.append('package_id', id);
  f.append('sections', JSON.stringify(sections)); f.append('sort_journals', String(sortJournals));
  try { return await kirim<ImportPackage>('/stage', f); } catch (e) {
    if (e instanceof Terputus) return tunggu(cid, id, () => true);
    throw e;
  }
}

export async function commitImport(cid: string, p: ImportPackage, exclude: string[]) {
  const body = JSON.stringify({ management_client_id: cid, expected_revision: p.revision, digest: p.digest, accept_warnings: true, skip_blocked: true, exclude });
  try { return await kirim<ImportPackage>(`/${p.id}/commit`, body); } catch (e) {
    if (e instanceof Terputus) return tunggu(cid, p.id, x => x.status !== 'staged');
    throw e;
  }
}

/** Membaca ulang file aslinya dengan akun, customer, dan pengaturan terbaru. Hasilnya paket baru, paket lama ditutup. */
async function periksaUlang(cid: string, p: ImportPackage, aksi: 'revalidate' | 'match-accounts', isi: Record<string, unknown>) {
  const id = idBaru();
  try { return await kirim<ImportPackage>(`/${p.id}/${aksi}`, JSON.stringify({ management_client_id: cid, expected_revision: p.revision, package_id: id, ...isi })); } catch (e) {
    if (e instanceof Terputus) return tunggu(cid, p.id, x => x.id !== p.id || x.revision !== p.revision);
    throw e;
  }
}
export const recheckImport = (cid: string, p: ImportPackage) => periksaUlang(cid, p, 'revalidate', {});
/** acc_no kosong = lepas pasangan yang pernah disimpan. */
export const matchAccounts = (cid: string, p: ImportPackage, accounts: { code: string; acc_no: string }[]) => periksaUlang(cid, p, 'match-accounts', { accounts });
export const cancelImport = (cid: string, p: ImportPackage, reason: string) => kirim<ImportPackage>(`/${p.id}/cancel`, JSON.stringify({ management_client_id: cid, expected_revision: p.revision, reason }));
export const getImport = (cid: string, id: string, signal?: AbortSignal) => advanced<ImportPackage>(`${BASE}/${id}${companyQuery(cid)}`, 'GET', undefined, signal);
export const listImports = (cid: string, page: number, signal?: AbortSignal) => advanced<{ rows: ImportHead[]; total: number }>(`${BASE}${companyQuery(cid)}&page=${page}`, 'GET', undefined, signal);
export const getImportDoc = (cid: string, id: string, d: ImportDoc, signal?: AbortSignal) =>
  advanced<ImportDocDetail>(`${BASE}/${id}/document${companyQuery(cid)}&${new URLSearchParams({ batch_id: d.batch_id, key: d.key })}`, 'GET', undefined, signal);

export async function downloadImportFile(cid: string, path: string, name: string) {
  const res = await fetch(url(path) + companyQuery(cid), { credentials: 'include', cache: 'no-store' });
  if (!res.ok) throw new Error('The download failed. Try again.');
  const a = document.createElement('a'), obj = URL.createObjectURL(await res.blob());
  a.href = obj; a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(obj), 1000);
}

/** Kolom wajib yang belum dipilih; aturannya sama dengan kolom_kurang() di backend. */
export function missingColumns(module: ImportModule, mapping: Record<string, string>, required: string[]): string[] {
  const kurang = required.filter(k => !mapping[k] && !(module === 'sales' && k === 'customer_name' && mapping.customer_code));
  if (module === 'bank-cash' && !(mapping.amount && mapping.direction) && !mapping.amount_in && !mapping.amount_out) kurang.push(mapping.amount ? 'direction' : 'amount');
  return kurang;
}
export const fieldLabel = (k: string) => k.replaceAll('_', ' ').replace(/^./, c => c.toUpperCase()).replace(/^Ar /, 'Receivable ').replace(/^Ap /, 'Payable ');
