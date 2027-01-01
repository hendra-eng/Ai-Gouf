'use client';

import { normalizeBillFormOptions } from './purchaseFormOptions';

// Data layer untuk fitur "Transactions > Purchase" (src/app/transactions/
// purchase/*), terhubung ke backend/modules/transactions/purchase_v1.py:
// /api/v1/transactions/purchase/... -- lihat file itu untuk daftar endpoint.
//
// Mengikuti pola YANG SAMA dengan src/lib/journalEntryStore.tsx & src/lib/
// salesStore.tsx (amplop response standar, authenticatedFetch, hook
// useXxxList yang dengar custom event) -- baca komentar di file-file itu
// untuk alasan detailnya.
//
// [PENTING] client_id di tabel financial_transaction_purchase_* = id_user
// akun yang meng-import (management_users). Filter list di SELURUH hook di
// bawah BUKAN client_id itu, tapi COMPANY aktif (`useActiveClient().
// activeClientId` = management_clients.id) yang dikirim sebagai
// management_client_id -- pola sama dengan useSalesInvoices di salesStore.tsx.
//
// Mapper di bagian bawah file ini mengubah bentuk snake_case backend
// menjadi bentuk UI (`PurchaseTransaction`/`PurchaseLine`/
// `PurchaseSourceRecord`/`PurchaseException`) yang TYPE-nya dipakai ULANG
// dari src/data/purchaseData.ts (bukan didefinisikan ulang) -- supaya
// halaman-halaman di src/app/transactions/purchase/* yang sudah dibangun
// di atas bentuk itu tidak perlu diubah strukturnya, cuma sumber datanya
// yang diganti dari array mock statis menjadi hasil mapping API ini.
// `vendors` (daftar master vendor) TETAP diimpor dari purchaseData.ts apa
// adanya -- belum ada tabel vendor master di backend (lihat catatan di
// root/ddl-table bagian "FITUR TRANSACTIONS > PURCHASE").

import { useInDateScope } from '@/lib/txDateRange';
import { useEffect, useState, useCallback } from 'react';
import type {
  PurchaseStatus,
  PaymentStatus,
  PurchaseCategory,
  SourceDocType,
  ExceptionType,
  ExceptionSeverity,
  ExceptionStatus,
  PurchaseLine,
  PurchaseTransaction,
  PurchaseSourceRecord,
  PurchaseException,
} from '@/data/purchaseData';
import type { ImportTemplateSummary } from '@/lib/importTemplates';

const PURCHASE_CHANGED_EVENT = 'gouf-purchase-changed';

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || '';
const PURCHASE_BASE_URL = `${API_BASE_URL}/api/v1/transactions/purchase`;

async function authenticatedFetch(input: RequestInfo | URL, init: RequestInit = {}): Promise<Response> {
  return fetch(input, init);
}

function notifyPurchaseChanged() {
  if (typeof window === 'undefined') return;
  window.dispatchEvent(new Event(PURCHASE_CHANGED_EVENT));
}

/** Amplop response standar /api/v1/... -- lihat backend/modules/api_response.py. */
interface ApiEnvelope<T> {
  status: 'success' | 'error';
  message: string;
  data: T | null;
  errors: unknown;
}

async function baca<T>(res: Response): Promise<T> {
  const json = (await res.json().catch(() => null)) as ApiEnvelope<T> | null;
  if (!res.ok || !json || json.status !== 'success') {
    throw new Error(json?.message || `Request failed (${res.status})`);
  }
  return json.data as T;
}

function qs(params: Record<string, string | undefined | null>): string {
  const entries = Object.entries(params).filter(([, v]) => v != null && v !== '');
  if (entries.length === 0) return '';
  return '?' + entries.map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(v as string)}`).join('&');
}

async function post<T>(url: string, body: unknown): Promise<T> {
  const res = await authenticatedFetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  return baca<T>(res);
}

async function put<T>(url: string, body: unknown): Promise<T> {
  const res = await authenticatedFetch(url, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  return baca<T>(res);
}

async function del(url: string): Promise<void> {
  const res = await authenticatedFetch(url, { method: 'DELETE' });
  await baca<null>(res);
}

// ============================================================
// 1) Source Records (tab Source Data)
// ============================================================

export interface BackendPurchaseSourceRecord {
  id: string;
  client_id: string | null;
  source_code: string;
  source_type: string;
  vendor_name: string;
  vendor_code: string | null;
  source_date: string | null;
  invoice_number: string | null;
  po_number: string | null;
  description: string | null;
  amount: number;
  tax_amount: number;
  total_amount: number;
  currency: string;
  status: string;
  validation_status: string;
  related_transaction_id: string | null;
  period_label: string;
  created_at: string;
  created_by: string | null;
  edited_at: string | null;
  edited_by: string | null;
  aktif: boolean;
}

export async function listPurchaseSourceRecords(
  companyId?: string | null,
  sourceType?: string,
  status?: string,
): Promise<BackendPurchaseSourceRecord[]> {
  const res = await authenticatedFetch(
    `${PURCHASE_BASE_URL}/source-records${qs({ management_client_id: companyId, source_type: sourceType, status })}`,
  );
  return baca<BackendPurchaseSourceRecord[]>(res);
}

export async function createPurchaseSourceRecord(payload: Partial<BackendPurchaseSourceRecord>): Promise<BackendPurchaseSourceRecord> {
  const row = await post<BackendPurchaseSourceRecord>(`${PURCHASE_BASE_URL}/source-records`, payload);
  notifyPurchaseChanged();
  return row;
}

export async function updatePurchaseSourceRecord(id: string, payload: Partial<BackendPurchaseSourceRecord>): Promise<BackendPurchaseSourceRecord> {
  const row = await put<BackendPurchaseSourceRecord>(`${PURCHASE_BASE_URL}/source-records/${id}`, payload);
  notifyPurchaseChanged();
  return row;
}

export async function deletePurchaseSourceRecord(id: string): Promise<void> {
  await del(`${PURCHASE_BASE_URL}/source-records/${id}`);
  notifyPurchaseChanged();
}

export function usePurchaseSourceRecords(companyId: string | null | undefined): {
  records: BackendPurchaseSourceRecord[]; loading: boolean; error: string | null; refresh: () => void;
} {
  const [records, setRecords] = useState<BackendPurchaseSourceRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const muatUlang = useCallback(() => {
    if (!companyId) { setRecords([]); setLoading(false); return; }
    setLoading(true);
    listPurchaseSourceRecords(companyId)
      .then(data => { setRecords(data); setError(null); })
      .catch(err => setError(err instanceof Error ? err.message : 'Failed to load source records'))
      .finally(() => setLoading(false));
  }, [companyId]);

  useEffect(() => {
    muatUlang();
    window.addEventListener(PURCHASE_CHANGED_EVENT, muatUlang);
    return () => window.removeEventListener(PURCHASE_CHANGED_EVENT, muatUlang);
  }, [muatUlang]);

  return { records, loading, error, refresh: muatUlang };
}

// ============================================================
// 2) Transactions (entitas inti: tab Purchase Transaction / Preview /
// Exceptions (via vendor/date) / Posted)
// ============================================================

export interface BackendPurchaseTransaction {
  journal_voucher_no?: string | null;
  id: string;
  client_id: string | null;
  /** id management_clients -- klien pemilik transaksi (filter Financial Statements). */
  management_client_id?: string | null;
  purchase_no: string;
  purchase_date: string;
  invoice_date: string | null;
  invoice_number: string | null;
  po_number: string | null;
  vendor_name: string;
  vendor_code: string | null;
  source_doc_type: string;
  source_ref: string | null;
  source_record_id: string | null;
  description: string | null;
  category: string | null;
  subtotal: number;
  discount: number;
  tax_amount: number;
  total: number;
  accounts_payable: number;
  currency: string;
  /** Bill valas: IDR per 1 unit; nominal header & baris tersimpan dalam IDR. */
  exchange_rate?: number | null;
  foreign_amount?: number | null;
  payment_status: string;
  payment_terms: string | null;
  due_date: string | null;
  status: string;
  period_label: string;
  created_by_name: string | null;
  approved_by_name: string | null;
  posted_by_name: string | null;
  notes: string | null;
  journal_entry_id: number | null;
  posting_date: string | null;
  posted_at: string | null;
  /** Akun Cr Hutang Usaha / Dr PPN Masukan per transaksi -- null = akun default (2100 / 1300). */
  ap_account_code: string | null;
  ap_account_name: string | null;
  tax_account_code: string | null;
  tax_account_name: string | null;
  approved_at: string | null;
  created_at: string;
  created_by: string | null;
  edited_at: string | null;
  edited_by: string | null;
  aktif: boolean;
}

export async function listPurchaseTransactions(companyId?: string | null, status?: string): Promise<BackendPurchaseTransaction[]> {
  const res = await authenticatedFetch(`${PURCHASE_BASE_URL}/transactions${qs({ management_client_id: companyId, status })}`);
  return baca<BackendPurchaseTransaction[]>(res);
}

export async function createPurchaseTransaction(payload: Partial<BackendPurchaseTransaction>): Promise<BackendPurchaseTransaction> {
  const row = await post<BackendPurchaseTransaction>(`${PURCHASE_BASE_URL}/transactions`, payload);
  notifyPurchaseChanged();
  return row;
}

export async function updatePurchaseTransaction(id: string, payload: Partial<BackendPurchaseTransaction>): Promise<BackendPurchaseTransaction> {
  const row = await put<BackendPurchaseTransaction>(`${PURCHASE_BASE_URL}/transactions/${id}`, payload);
  notifyPurchaseChanged();
  return row;
}

export async function deletePurchaseTransaction(id: string): Promise<void> {
  await del(`${PURCHASE_BASE_URL}/transactions/${id}`);
  notifyPurchaseChanged();
}

// Alur status: draft --approve--> approved --post--> posted (tab Posted + Financial Statements).
// Transaksi yang tidak memenuhi syarat dilewati backend (lihat `skipped`), sisanya tetap diproses.
export interface PurchaseStatusActionResult {
  done: BackendPurchaseTransaction[];
  skipped: { id: string; purchase_no: string | null; reason: string }[];
}

export async function approvePurchaseTransactions(ids: string[]): Promise<PurchaseStatusActionResult> {
  const hasil = await post<PurchaseStatusActionResult>(`${PURCHASE_BASE_URL}/transactions/approve`, { transaction_ids: ids });
  notifyPurchaseChanged();
  return hasil;
}

export async function postPurchaseTransactions(ids: string[], postingDate?: string): Promise<PurchaseStatusActionResult> {
  const hasil = await post<PurchaseStatusActionResult>(`${PURCHASE_BASE_URL}/transactions/post`, {
    transaction_ids: ids,
    ...(postingDate ? { posting_date: postingDate } : {}),
  });
  notifyPurchaseChanged();
  return hasil;
}

// Journal Preview > Approve All / Post All: ribuan transaksi dikirim bertahap (200 per request) supaya tiap request tidak
// terlalu lama; store di-refresh SEKALI di akhir. Pola sama dengan bulkApproveSalesInvoices / bulkPostSalesInvoicesBertahap.
const UKURAN_BATCH_MASSAL = 200;

async function jalankanAksiBertahap(
  aksi: 'approve' | 'post',
  ids: string[],
  onProgress?: (selesai: number, total: number) => void,
): Promise<PurchaseStatusActionResult> {
  const total: PurchaseStatusActionResult = { done: [], skipped: [] };
  let selesai = 0;
  try {
    for (let i = 0; i < ids.length; i += UKURAN_BATCH_MASSAL) {
      const batch = ids.slice(i, i + UKURAN_BATCH_MASSAL);
      const res = await post<PurchaseStatusActionResult>(`${PURCHASE_BASE_URL}/transactions/${aksi}`, { transaction_ids: batch });
      total.done.push(...res.done);
      total.skipped.push(...res.skipped);
      selesai += batch.length;
      onProgress?.(selesai, ids.length);
    }
  } finally {
    notifyPurchaseChanged();
  }
  return total;
}

/** Approve banyak transaksi bertahap (draft -> approved / Ready to Post). */
export function bulkApprovePurchaseTransactionsBertahap(ids: string[], onProgress?: (selesai: number, total: number) => void) {
  return jalankanAksiBertahap('approve', ids, onProgress);
}

/** Post banyak transaksi bertahap (approved -> posted) dengan aturan yang sama dengan postPurchaseTransactions. */
export function bulkPostPurchaseTransactionsBertahap(ids: string[], onProgress?: (selesai: number, total: number) => void) {
  return jalankanAksiBertahap('post', ids, onProgress);
}

export interface PurchaseTransactionLineInput {
  line_no?: number;
  item_code?: string;
  description: string;
  quantity: number;
  unit?: string;
  unit_price: number;
  discount?: number;
  tax_rate?: number;
  tax_amount?: number;
  subtotal: number;
  total: number;
  account_code: string;
  account_name?: string;
}

export interface PurchaseTransactionWithLinesInput {
  client_id?: string | null;
  /** id management_clients -- klien pemilik transaksi (filter Financial Statements). */
  management_client_id?: string | null;
  purchase_no: string;
  purchase_date: string;
  invoice_date?: string | null;
  invoice_number?: string;
  po_number?: string;
  vendor_name: string;
  vendor_code?: string;
  source_doc_type?: string;
  source_ref?: string;
  source_record_id?: string | null;
  description?: string;
  category?: string;
  accounts_payable?: number;
  currency?: string;
  payment_status?: string;
  payment_terms?: string;
  due_date?: string | null;
  status?: string;
  period_label: string;
  created_by_name?: string;
  notes?: string;
  lines: PurchaseTransactionLineInput[];
}

/** Buat transaksi + seluruh baris item/jasanya sekaligus, atomik --
 *  header (subtotal/discount/tax_amount/total) dihitung ulang dari SUM
 *  baris di backend, pola sama seperti createJeDraftWithLines(). */
export async function createPurchaseTransactionWithLines(
  payload: PurchaseTransactionWithLinesInput,
): Promise<BackendPurchaseTransaction & { lines: BackendPurchaseTransactionLine[] }> {
  const row = await post<BackendPurchaseTransaction & { lines: BackendPurchaseTransactionLine[] }>(`${PURCHASE_BASE_URL}/transactions/full`, payload);
  notifyPurchaseChanged();
  return row;
}

export interface PurchaseImportTransactionResult {
  purchase_no: string;
  ok: boolean;
  message: string;
}

/** Ringkasan hasil POST /import/upload -- lihat backend/modules/
 *  transactions/purchase_import_v1.py::upload_purchase_import. */
export interface UploadPurchaseSourceFileResult {
  template_matched: boolean;
  transactions_detected: number;
  /** Jumlah transaksi yang disimpan ke staging Source Data (belum jadi transaksi -- `created` selalu 0). */
  staged?: number;
  created: number;
  skipped_invalid?: number;
  skipped_duplicate?: number;
  /** Transaksi yang sudah ada di aplikasi (halaman mana pun) dan tidak diproses. */
  already_in_app?: number;
  /** Nomor yang isinya berubah di file, tetapi sudah approved / posted: tidak diubah. */
  locked?: string[];
  /** Nomornya diganti, isinya sama dengan transaksi yang sudah ada: ditahan. */
  renumbered?: number;
  /** Versi lama yang diganti, dan versi baru yang tidak dipakai karena data di aplikasi lebih lengkap. */
  replaced?: number;
  kept?: number;
  transactions: PurchaseImportTransactionResult[];
}

/**
 * Upload file laporan pembelian MENTAH (CSV/Excel) -- backend mencocokkan
 * pola kolomnya ke Purchase Import Template milik klien aktif (mis.
 * "Data Pembelian Detail" SAU), lalu langsung membuat Purchase Transaction
 * draft + baris itemnya. Pola sama dengan uploadJeSourceFile() di
 * journalEntryStore.tsx.
 *
 * managementClientId WAJIB -- ID management_clients (klien aktif di
 * dropdown "Switch Company"), BUKAN client_id akun yang login.
 */
export async function uploadPurchaseSourceFile(file: File, managementClientId: string): Promise<UploadPurchaseSourceFileResult> {
  const form = new FormData();
  form.append('file', file);
  form.append('management_client_id', managementClientId);
  const res = await authenticatedFetch(`${PURCHASE_BASE_URL}/import/upload`, {
    method: 'POST',
    body: form, // JANGAN set Content-Type manual -- browser yang mengisi boundary multipart-nya
  });
  const row = await baca<UploadPurchaseSourceFileResult>(res);
  notifyPurchaseChanged(); // file baru selalu tercatat di daftar Source Data (juga yang Needs Review / Failed)
  return row;
}

/** Status ekstraksi/mapping file sumber -- label Inggris langsung dari backend. */
export type PurchaseSourceFileStatus = 'Completed' | 'Processing' | 'Needs Review' | 'Failed';

/** 1 file yang pernah diupload di tab Source Data (financial_transaction_purchase_source_files). */
export interface BackendPurchaseSourceFile {
  id: string;
  management_client_id: string;
  file_name: string;
  file_type: string | null;
  period_label: string | null;
  vendor_hint: string | null;
  /** Jumlah transaksi pembelian (blok / nomor transaksi) yang terdeteksi di file. */
  rows_detected: number;
  rows_valid: number;
  rows_invalid: number;
  /** Baris yang masih bisa dibuat jadi transaksi (dihitung backend). 0 di semua file = tombol Create All disembunyikan. */
  rows_pending?: number;
  duplicate_count: number;
  status_ekstraksi: PurchaseSourceFileStatus;
  status_mapping: PurchaseSourceFileStatus;
  confidence_score: number | null;
  dpp_total: number;
  ppn_total: number;
  grand_total: number;
  extraction_duration_ms: number | null;
  ai_model_version: string | null;
  processed_by: string | null;
  uploaded_at: string;
  uploaded_by: string | null;
}

/** GET /import/source-files -- daftar file upload company aktif (terbaru di atas). */
export async function listPurchaseSourceFiles(managementClientId: string): Promise<BackendPurchaseSourceFile[]> {
  const res = await authenticatedFetch(`${PURCHASE_BASE_URL}/import/source-files${qs({ management_client_id: managementClientId })}`);
  return baca<BackendPurchaseSourceFile[]>(res);
}

/** DELETE /import/source-files/{id} -- delete unpromoted staging only; generated transactions are protected.
 *  Ditolak backend (409) kalau ada transaksi yang sudah punya pembayaran di Cash & Bank. */
export async function deletePurchaseSourceFile(id: string): Promise<void> {
  await del(`${PURCHASE_BASE_URL}/import/source-files/${id}`);
  notifyPurchaseChanged();
}

export function usePurchaseSourceFiles(companyId: string | null | undefined): {
  files: BackendPurchaseSourceFile[]; loading: boolean; error: string | null; refresh: () => void;
} {
  const [files, setFiles] = useState<BackendPurchaseSourceFile[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const muatUlang = useCallback(() => {
    if (!companyId) { setFiles([]); setLoading(false); return; }
    setLoading(true);
    listPurchaseSourceFiles(companyId)
      .then(data => { setFiles(data); setError(null); })
      .catch(err => setError(err instanceof Error ? err.message : 'Failed to load source files'))
      .finally(() => setLoading(false));
  }, [companyId]);

  useEffect(() => {
    muatUlang();
    window.addEventListener(PURCHASE_CHANGED_EVENT, muatUlang);
    return () => window.removeEventListener(PURCHASE_CHANGED_EVENT, muatUlang);
  }, [muatUlang]);

  return { files, loading, error, refresh: muatUlang };
}

// ------------------------------------------------------------
// Source Rows (panel File Preview) + promote (tombol Create Transaction)
// ------------------------------------------------------------

/** 1 baris staging = 1 transaksi pembelian (1 blok di laporan). transaction_id terisi = sudah dibuat jadi Purchase Transaction. */
export interface BackendPurchaseSourceRow {
  id: string;
  source_file_id: string;
  row_no: number;
  tanggal: string | null;
  no_invoice: string | null;
  nama_vendor: string | null;
  vendor_code: string | null;
  cabang: string | null;
  dpp: number;
  ppn: number;
  total: number;
  is_valid: boolean;
  validation_notes: string | null;
  is_duplicate_candidate: boolean;
  transaction_id: string | null;
}

/** GET /import/source-files/{id}/rows -- baris staging 1 file (tanpa payload item), urut row_no. */
export async function listPurchaseSourceRows(sourceFileId: string): Promise<BackendPurchaseSourceRow[]> {
  const res = await authenticatedFetch(`${PURCHASE_BASE_URL}/import/source-files/${sourceFileId}/rows`);
  return baca<BackendPurchaseSourceRow[]>(res);
}

export function usePurchaseSourceRows(sourceFileId: string | null | undefined): {
  rows: BackendPurchaseSourceRow[]; loading: boolean; error: string | null; refresh: () => void;
} {
  const [rows, setRows] = useState<BackendPurchaseSourceRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const muatUlang = useCallback(() => {
    if (!sourceFileId) { setRows([]); setLoading(false); return; }
    setLoading(true);
    listPurchaseSourceRows(sourceFileId)
      .then(data => { setRows(data); setError(null); })
      .catch(err => setError(err instanceof Error ? err.message : 'Failed to load source data rows'))
      .finally(() => setLoading(false));
  }, [sourceFileId]);

  useEffect(() => {
    muatUlang();
    window.addEventListener(PURCHASE_CHANGED_EVENT, muatUlang);
    return () => window.removeEventListener(PURCHASE_CHANGED_EVENT, muatUlang);
  }, [muatUlang]);

  return { rows, loading, error, refresh: muatUlang };
}

/** Ringkasan POST /import/source-files/{id}/promote-to-transactions. */
export interface PromotePurchaseToTransactionsResult {
  total_baris: number;
  transaksi_dibuat: number;
  dilewati_tidak_valid: number;
  dilewati_duplikat: number;
  dilewati_sudah_pernah_dipromosikan: number;
  dilewati_no_bentrok: number;
  dilewati_gagal_insert: number;
  error_insert: string | null;
  sisa_belum_dibuat: number;
  status_mapping: PurchaseSourceFileStatus;
  transactions: { row_no: number; purchase_no: string; transaction_id: string | null }[];
}

/** Buat Purchase Transaction (draft) dari baris valid 1 file. Aman dipanggil ulang -- baris yang sudah dibuat dilewati. */
/** Baris yang ditahan karena nomornya berganti memang transaksi lain: boleh dibuat. */
export async function keepPurchaseSourceRows(sourceFileId: string, rowIds: string[]): Promise<void> {
  await post(`${PURCHASE_BASE_URL}/import/source-files/${sourceFileId}/rows/keep`, { row_ids: rowIds });
  notifyPurchaseChanged();
}

export async function promotePurchaseSourceFile(sourceFileId: string): Promise<PromotePurchaseToTransactionsResult> {
  const result = await post<PromotePurchaseToTransactionsResult>(`${PURCHASE_BASE_URL}/import/source-files/${sourceFileId}/promote-to-transactions`, {});
  notifyPurchaseChanged();
  return result;
}

/** Purchase Import Template aktif milik company -- GET /import/templates
 *  (read-only, dipakai modal Mapping Rules tab Source Data). */
export async function listPurchaseImportTemplates(managementClientId: string): Promise<ImportTemplateSummary[]> {
  const res = await authenticatedFetch(`${PURCHASE_BASE_URL}/import/templates${qs({ management_client_id: managementClientId })}`);
  return baca<ImportTemplateSummary[]>(res);
}

export function usePurchaseTransactions(companyId: string | null | undefined, status?: string): {
  transactions: BackendPurchaseTransaction[]; allTransactions: BackendPurchaseTransaction[]; loading: boolean; error: string | null; refresh: () => void;
} {
  const [transactions, setTransactions] = useState<BackendPurchaseTransaction[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const muatUlang = useCallback(() => {
    if (!companyId) { setTransactions([]); setLoading(false); return; }
    setLoading(true);
    listPurchaseTransactions(companyId, status)
      .then(data => { setTransactions(data); setError(null); })
      .catch(err => setError(err instanceof Error ? err.message : 'Failed to load purchase transactions'))
      .finally(() => setLoading(false));
  }, [companyId, status]);

  useEffect(() => {
    muatUlang();
    window.addEventListener(PURCHASE_CHANGED_EVENT, muatUlang);
    return () => window.removeEventListener(PURCHASE_CHANGED_EVENT, muatUlang);
  }, [muatUlang]);

  const scoped = useInDateScope(transactions, r => (status === 'posted' ? null : r.purchase_date));
  return { transactions: scoped, allTransactions: transactions, loading, error, refresh: muatUlang };
}

// ============================================================
// 3) Transaction Lines (baris item/jasa, dimuat lazy per transaksi)
// ============================================================

export interface BackendPurchaseTransactionLine {
  id: string;
  transaction_id: string;
  client_id: string | null;
  line_no: number;
  item_code: string | null;
  description: string;
  quantity: number;
  unit: string | null;
  unit_price: number;
  discount: number;
  tax_rate: number;
  tax_amount: number;
  subtotal: number;
  total: number;
  account_code: string;
  account_name: string | null;
  aktif: boolean;
}

export async function listPurchaseTransactionLines(transactionId?: string | null, clientId?: string | null): Promise<BackendPurchaseTransactionLine[]> {
  const res = await authenticatedFetch(`${PURCHASE_BASE_URL}/transaction-lines${qs({ transaction_id: transactionId, client_id: clientId })}`);
  return baca<BackendPurchaseTransactionLine[]>(res);
}

export async function createPurchaseTransactionLine(payload: Partial<BackendPurchaseTransactionLine>): Promise<BackendPurchaseTransactionLine> {
  const row = await post<BackendPurchaseTransactionLine>(`${PURCHASE_BASE_URL}/transaction-lines`, payload);
  notifyPurchaseChanged();
  return row;
}

export async function updatePurchaseTransactionLine(id: string, payload: Partial<BackendPurchaseTransactionLine>): Promise<BackendPurchaseTransactionLine> {
  const row = await put<BackendPurchaseTransactionLine>(`${PURCHASE_BASE_URL}/transaction-lines/${id}`, payload);
  notifyPurchaseChanged();
  return row;
}

export async function deletePurchaseTransactionLine(id: string): Promise<void> {
  await del(`${PURCHASE_BASE_URL}/transaction-lines/${id}`);
  notifyPurchaseChanged();
}

/** Baris item/jasa milik 1 transaksi -- dipakai lazy (cuma di-fetch begitu
 *  user membuka detail/preview 1 transaksi), BUKAN di-load untuk semua
 *  transaksi sekaligus, pola sama persis dengan useJeDraftLines(). */
export function usePurchaseTransactionLines(transactionId: string | null | undefined): {
  lines: BackendPurchaseTransactionLine[]; loading: boolean; error: string | null; refresh: () => void;
} {
  const [lines, setLines] = useState<BackendPurchaseTransactionLine[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const muatUlang = useCallback(() => {
    if (!transactionId) { setLines([]); setLoading(false); return; }
    setLoading(true);
    listPurchaseTransactionLines(transactionId)
      .then(data => { setLines([...data].sort((a, b) => a.line_no - b.line_no)); setError(null); })
      .catch(err => setError(err instanceof Error ? err.message : 'Failed to load item/service lines'))
      .finally(() => setLoading(false));
  }, [transactionId]);

  useEffect(() => {
    muatUlang();
    window.addEventListener(PURCHASE_CHANGED_EVENT, muatUlang);
    return () => window.removeEventListener(PURCHASE_CHANGED_EVENT, muatUlang);
  }, [muatUlang]);

  return { lines, loading, error, refresh: muatUlang };
}

// ============================================================
// 4) Exceptions (tab Exceptions)
// ============================================================

export interface BackendPurchaseException {
  id: string;
  client_id: string | null;
  transaction_id: string | null;
  source_record_id: string | null;
  exception_type: string;
  severity: string;
  status: string;
  vendor_name: string | null;
  invoice_number: string | null;
  purchase_date: string | null;
  amount: number;
  currency: string;
  description: string;
  detected_at: string;
  assigned_to: string | null;
  resolution: string | null;
  resolved_at: string | null;
  period_label: string;
  aktif: boolean;
}

export async function listPurchaseExceptions(companyId?: string | null, status?: string): Promise<BackendPurchaseException[]> {
  const res = await authenticatedFetch(`${PURCHASE_BASE_URL}/exceptions${qs({ management_client_id: companyId, status })}`);
  return baca<BackendPurchaseException[]>(res);
}

export async function createPurchaseException(payload: Partial<BackendPurchaseException>): Promise<BackendPurchaseException> {
  const row = await post<BackendPurchaseException>(`${PURCHASE_BASE_URL}/exceptions`, payload);
  notifyPurchaseChanged();
  return row;
}

export async function updatePurchaseException(id: string, payload: Partial<BackendPurchaseException>): Promise<BackendPurchaseException> {
  const row = await put<BackendPurchaseException>(`${PURCHASE_BASE_URL}/exceptions/${id}`, payload);
  notifyPurchaseChanged();
  return row;
}

export async function deletePurchaseException(id: string): Promise<void> {
  await del(`${PURCHASE_BASE_URL}/exceptions/${id}`);
  notifyPurchaseChanged();
}

export function usePurchaseExceptions(companyId: string | null | undefined): {
  exceptions: BackendPurchaseException[]; loading: boolean; error: string | null; refresh: () => void;
} {
  const [exceptions, setExceptions] = useState<BackendPurchaseException[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const muatUlang = useCallback(() => {
    if (!companyId) { setExceptions([]); setLoading(false); return; }
    setLoading(true);
    listPurchaseExceptions(companyId)
      .then(data => { setExceptions(data); setError(null); })
      .catch(err => setError(err instanceof Error ? err.message : 'Failed to load exceptions'))
      .finally(() => setLoading(false));
  }, [companyId]);

  useEffect(() => {
    muatUlang();
    window.addEventListener(PURCHASE_CHANGED_EVENT, muatUlang);
    return () => window.removeEventListener(PURCHASE_CHANGED_EVENT, muatUlang);
  }, [muatUlang]);

  return { exceptions, loading, error, refresh: muatUlang };
}

// ============================================================
// Mapper: Backend*  -> bentuk UI dari src/data/purchaseData.ts (dulu
// datang dari mock, sekarang dipetakan dari backend di SATU tempat ini,
// bukan diduplikasi per halaman). `lines` di mapTransactionToUi() default
// [] -- diisi belakangan lewat mapTransactionLineToUi() + usePurchase
// TransactionLines() begitu user membuka detail 1 transaksi (lazy, sama
// seperti pola JE).
// ============================================================

export function mapSourceRecordToUi(r: BackendPurchaseSourceRecord): PurchaseSourceRecord {
  return {
    id: r.id,
    sourceId: r.source_code,
    sourceType: r.source_type as SourceDocType,
    vendor: r.vendor_name,
    vendorId: r.vendor_code || '',
    sourceDate: r.source_date || '',
    invoiceNumber: r.invoice_number || '',
    poNumber: r.po_number || '',
    description: r.description || '',
    amount: r.amount,
    taxAmount: r.tax_amount,
    totalAmount: r.total_amount,
    currency: r.currency,
    status: r.status as PurchaseSourceRecord['status'],
    relatedPurchaseId: r.related_transaction_id,
    period: r.period_label,
    createdBy: '',
    createdDate: (r.created_at || '').slice(0, 10),
    validationStatus: r.validation_status as PurchaseSourceRecord['validationStatus'],
  };
}

export function mapTransactionToUi(t: BackendPurchaseTransaction, lines: PurchaseLine[] = []): PurchaseTransaction {
  return {
    id: t.id,
    purchaseId: t.purchase_no,
    journalVoucherNo: t.journal_voucher_no,
    purchaseDate: t.purchase_date,
    invoiceDate: t.invoice_date || '',
    invoiceNumber: t.invoice_number || '',
    poNumber: t.po_number || '',
    vendor: t.vendor_name,
    vendorId: t.vendor_code || '',
    sourceDocType: t.source_doc_type as SourceDocType,
    sourceRef: t.source_ref || '',
    description: t.description || '',
    category: (t.category || 'Other') as PurchaseCategory,
    subtotal: t.subtotal,
    discount: t.discount,
    taxAmount: t.tax_amount,
    total: t.total,
    accountsPayable: t.accounts_payable,
    currency: t.currency,
    paymentStatus: t.payment_status as PaymentStatus,
    paymentTerms: t.payment_terms || '',
    dueDate: t.due_date || '',
    status: t.status as PurchaseStatus,
    period: t.period_label,
    createdBy: t.created_by_name || 'System',
    approvedBy: t.approved_by_name || undefined,
    createdDate: (t.created_at || '').slice(0, 10),
    updatedDate: (t.edited_at || t.created_at || '').slice(0, 10),
    lines,
    notes: t.notes || undefined,
    postingDate: t.posting_date || undefined,
    postedBy: t.posted_by_name || undefined,
    postedTimestamp: t.posted_at || undefined,
    apAccountCode: t.ap_account_code || undefined,
    apAccountName: t.ap_account_name || undefined,
    taxAccountCode: t.tax_account_code || undefined,
    taxAccountName: t.tax_account_name || undefined,
  };
}

export function mapTransactionLineToUi(l: BackendPurchaseTransactionLine): PurchaseLine {
  return {
    id: l.id,
    itemCode: l.item_code || undefined,
    description: l.description,
    quantity: l.quantity,
    unit: l.unit || '',
    unitPrice: l.unit_price,
    discount: l.discount,
    taxRate: l.tax_rate,
    taxAmount: l.tax_amount,
    subtotal: l.subtotal,
    total: l.total,
    accountCode: l.account_code,
    accountName: l.account_name || '',
  };
}

export function mapExceptionToUi(e: BackendPurchaseException): PurchaseException {
  return {
    id: e.id,
    purchaseId: e.transaction_id || '',
    exceptionType: e.exception_type as ExceptionType,
    severity: e.severity as ExceptionSeverity,
    vendor: e.vendor_name || '',
    invoiceNumber: e.invoice_number || '',
    purchaseDate: e.purchase_date || '',
    amount: e.amount,
    currency: e.currency,
    description: e.description,
    detectedDate: (e.detected_at || '').slice(0, 10),
    assignedTo: e.assigned_to || '',
    status: e.status as ExceptionStatus,
    resolution: e.resolution || undefined,
    resolutionDate: e.resolved_at ? e.resolved_at.slice(0, 10) : undefined,
    period: e.period_label,
  };
}

// ============================================================
// 5) Create Bill (form manual) -- backend modules/transactions/purchase_bill_v1.py
// ============================================================

export type BillTaxType = 'ppn_11' | 'ppn_12' | 'non_ppn';
export type BillDiscountType = 'percent' | 'amount';

export interface BillVendorOption { name: string; code: string | null; payment_terms: string | null; bills: number; last_date: string | null }
export interface BillAccountOption { code: string; name: string; classification: string | null }
export interface BillFormOptions {
  next_number: string;
  vendors: BillVendorOption[];
  accounts: BillAccountOption[];
  /** Akun default dari Settings > Account Mapping (null = belum diatur). */
  defaults: { ap: string | null; tax: string | null; line: string | null; biaya: string | null };
  payment_terms: string[];
  categories: string[];
  source_types: string[];
  tax_types: { key: BillTaxType; label: string; rate: number }[];
}

export interface BillLineInput {
  item_code: string | null; description: string; account_code: string; quantity: number; unit: string | null;
  unit_price: number; discount_type: BillDiscountType; discount_value: number; tax_code: BillTaxType;
}
export interface BillInput {
  management_client_id: string; purchase_no: string | null; vendor_name: string; vendor_code: string | null;
  invoice_number: string; po_number: string | null; invoice_date: string; purchase_date: string; due_date: string;
  payment_terms: string; currency: string; exchange_rate?: number | null; source_doc_type: string; source_ref: string | null; category: string;
  description: string | null; tax_type: BillTaxType; tax_inclusive: boolean; ap_account_code: string;
  tax_account_code: string | null; notes: string | null; submit: boolean; lines: BillLineInput[];
  branch?: string | null; department?: string | null; project?: string | null; cost_center?: string | null;
}
export interface BillEntry extends BackendPurchaseTransaction {
  tax_type: BillTaxType | null;
  tax_inclusive: boolean;
  branch?: string | null; department?: string | null; project?: string | null; cost_center?: string | null;
  editable: boolean;
  lines: (BackendPurchaseTransactionLine & { discount_type: BillDiscountType | null; discount_value: number | null; foreign_unit_price?: number | null; foreign_discount?: number | null; input_unit_price?: number | null })[];
}

export async function fetchBillFormOptions(managementClientId: string, purchaseDate: string, signal?: AbortSignal): Promise<BillFormOptions> {
  const res = await authenticatedFetch(`${PURCHASE_BASE_URL}/bills/form-options${qs({ management_client_id: managementClientId, purchase_date: purchaseDate })}`, { signal });
  return normalizeBillFormOptions(await baca<unknown>(res));
}

export async function checkBillDuplicate(managementClientId: string, vendorName: string, invoiceNumber: string, excludeId?: string | null, signal?: AbortSignal) {
  const res = await authenticatedFetch(`${PURCHASE_BASE_URL}/bills/check-duplicate${qs({
    management_client_id: managementClientId, vendor_name: vendorName, invoice_number: invoiceNumber, exclude_id: excludeId,
  })}`, { signal });
  return baca<{ duplicate: boolean; purchase_no: string | null }>(res);
}

export async function fetchBill(managementClientId: string, id: string): Promise<BillEntry> {
  const res = await authenticatedFetch(`${PURCHASE_BASE_URL}/bills/${id}${qs({ management_client_id: managementClientId })}`);
  return baca<BillEntry>(res);
}

export async function saveBill(input: BillInput, id?: string | null): Promise<BillEntry> {
  const row = id ? await put<BillEntry>(`${PURCHASE_BASE_URL}/bills/${id}`, input) : await post<BillEntry>(`${PURCHASE_BASE_URL}/bills`, input);
  notifyPurchaseChanged();
  return row;
}