'use client';

// Data layer untuk fitur "Transactions > Journal Entry" (src/app/transactions/
// journal-entry/*), terhubung ke backend/modules/transactions/journal_entry_v1.py:
// /api/v1/transactions/journal-entries/... -- lihat file itu untuk daftar endpoint.
//
// Mengikuti pola YANG SAMA dengan src/lib/salesStore.tsx (amplop response
// standar, authenticatedFetch, hook useXxxList yang dengar custom event) --
// baca komentar di file itu untuk alasan detailnya.
//
// [PENTING] client_id: 4 tabel financial_transaction_journal_entry_* di
// backend FK ke management_users(id_user) -- pola sama persis dengan Sales.
// client_id yang dikirim/dipakai untuk filter di SELURUH fungsi di bawah
// adalah id_user milik akun yang SEDANG LOGIN (`useAuth().user.id`).
//
// [FIX 2026-11-26] client_id = id AKUN user, BUKAN perusahaan, jadi daftar jurnal yang dimuat dengan
// client_id saja berisi jurnal SEMUA perusahaan milik akun itu. useJeDrafts & useJeActivityLogs kini
// menyaring hasilnya ke perusahaan aktif ("Switch Company") lewat management_client_id.

import { useInDateScope } from '@/lib/txDateRange';
import { useEffect, useState, useCallback, useRef } from 'react';
import { swrClear, swrGet, swrSet } from './swrCache';
import type { ImportTemplateSummary } from '@/lib/importTemplates';
import { useActiveClient } from '@/lib/activeClient';

const JE_CHANGED_EVENT = 'gouf-journal-entry-changed';

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || '';
const JE_BASE_URL = `${API_BASE_URL}/api/v1/transactions/journal-entries`;

async function authenticatedFetch(input: RequestInfo | URL, init: RequestInit = {}): Promise<Response> {
  return fetch(input, init);
}

/** Permintaan daftar jurnal yang sama dan masih berjalan dipakai bersama (tab, halaman, dan ringkasan memintanya bersamaan). */
const daftarBerjalan = new Map<string, Promise<BackendJeDraft[]>>();

export function notifyJeChanged() {
  daftarBerjalan.clear(); // permintaan sebelum perubahan ini tidak boleh dipakai lagi
  swrClear('je:'); // data lama tidak boleh tampil setelah ada perubahan
  if (typeof window === 'undefined') return;
  window.dispatchEvent(new Event(JE_CHANGED_EVENT));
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
    throw new Error(json?.message || (typeof (json as unknown as {detail?:unknown})?.detail === "string" ? (json as unknown as {detail:string}).detail : `Request failed (${res.status})`));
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

export interface BackendJeSourceRecord {
  id: string;
  client_id: string | null;
  source_code: string;
  source_type: string;
  source_date: string | null;
  description: string | null;
  amount: number;
  currency: string;
  related_account_code: string | null;
  related_account_name: string | null;
  party_name: string | null;
  mapping_status: string;
  sync_status: string;
  created_at: string;
  created_by: string | null;
  edited_at: string | null;
  edited_by: string | null;
  aktif: boolean;
}

export async function listJeSourceRecords(
  clientId?: string | null,
  sourceType?: string,
  mappingStatus?: string,
): Promise<BackendJeSourceRecord[]> {
  const res = await authenticatedFetch(
    `${JE_BASE_URL}/source-records${qs({ client_id: clientId, source_type: sourceType, mapping_status: mappingStatus })}`,
  );
  return baca<BackendJeSourceRecord[]>(res);
}

export async function createJeSourceRecord(payload: Partial<BackendJeSourceRecord>): Promise<BackendJeSourceRecord> {
  const row = await post<BackendJeSourceRecord>(`${JE_BASE_URL}/source-records`, payload);
  notifyJeChanged();
  return row;
}

export async function updateJeSourceRecord(id: string, payload: Partial<BackendJeSourceRecord>): Promise<BackendJeSourceRecord> {
  const row = await put<BackendJeSourceRecord>(`${JE_BASE_URL}/source-records/${id}`, payload);
  notifyJeChanged();
  return row;
}

export async function deleteJeSourceRecord(id: string): Promise<void> {
  await del(`${JE_BASE_URL}/source-records/${id}`);
  notifyJeChanged();
}

export function useJeSourceRecords(clientId: string | null | undefined): {
  records: BackendJeSourceRecord[]; loading: boolean; error: string | null; refresh: () => void;
} {
  const cacheKey = `je:useJeSourceRecords:${clientId ?? ''}`;
  const [records, setRecords] = useState<BackendJeSourceRecord[]>(() => swrGet<BackendJeSourceRecord[]>(cacheKey) ?? []);
  const [loading, setLoading] = useState(() => swrGet(cacheKey) === undefined);
  const [error, setError] = useState<string | null>(null);

  const muatUlang = useCallback(() => {
    if (!clientId) { setRecords([]); setLoading(false); return; }
    const hit = swrGet<typeof records>(cacheKey);
    if (hit !== undefined) { setRecords(hit); setLoading(false); } else { setLoading(true); }
    listJeSourceRecords(clientId)
      .then(data => { const value = data; swrSet(cacheKey, value); setRecords(value); setError(null); })
      .catch(err => setError(err instanceof Error ? err.message : 'Gagal memuat source records'))
      .finally(() => setLoading(false));
  }, [clientId, cacheKey]);

  useEffect(() => {
    muatUlang();
    window.addEventListener(JE_CHANGED_EVENT, muatUlang);
    return () => window.removeEventListener(JE_CHANGED_EVENT, muatUlang);
  }, [muatUlang]);

  return { records, loading, error, refresh: muatUlang };
}

// ============================================================
// 2) Drafts (entitas inti: tab JE Transaction / Journal Preview /
// Exceptions (via status) / Posted)
// ============================================================

export interface BackendJeDraft {
  journal_voucher_no?: string | null;
  id: string;
  client_id: string | null;
  /** id management_clients -- klien pemilik transaksi (filter Financial Statements). */
  management_client_id?: string | null;
  je_number: string;
  entry_date: string;
  posting_date: string | null;
  period_label: string;
  description: string | null;
  source_type: string;
  /** Jurnal penyesuaian (adjusting entry) -- tampil di Reports > Adjustment. */
  is_adjustment?: boolean;
  /** Kategori adjustment (lihat ADJ_CATEGORIES); null = tanpa kategori. */
  adjustment_category?: string | null;
  /** Nomor JE asal kalau jurnal ini adalah jurnal pembalik (reversal). */
  reversal_of?: string | null;
  auto_reverse?: boolean;
  source_reference: string | null;
  source_record_id: string | null;
  total_debit: number;
  total_credit: number;
  currency: string;
  status: string;
  created_by_name: string | null;
  reviewed_by_name: string | null;
  approved_by_name: string | null;
  notes: string | null;
  journal_entry_id: string | null;
  posted_at: string | null;
  posted_by: string | null;
  created_at: string;
  created_by: string | null;
  edited_at: string | null;
  edited_by: string | null;
  aktif: boolean;
}

/** Mode compact: kolom kosong tidak dikirim server, jadi diisi null lagi di sini. */
const DRAFT_KOSONG = {
  client_id: null, posting_date: null, description: null, source_reference: null, source_record_id: null, created_by_name: null, reviewed_by_name: null,
  approved_by_name: null, notes: null, journal_entry_id: null, posted_at: null, posted_by: null, created_by: null, edited_at: null, edited_by: null,
};
const BARIS_KOSONG = { tanggal: null, je_number: null, description: null, source_type: null, validation_notes: null, draft_id: null };

export async function listJeDrafts(clientId?: string | null, status?: string, companyId?: string | null): Promise<BackendJeDraft[]> {
  const alamat = `${JE_BASE_URL}/drafts${qs({ client_id: clientId, status, management_client_id: companyId, compact: 'true' })}`;
  const berjalan = daftarBerjalan.get(alamat);
  if (berjalan) return berjalan;
  const janji = authenticatedFetch(alamat).then(res => baca<BackendJeDraft[]>(res)).then(rows => rows.map(d => ({ ...DRAFT_KOSONG, ...d })));
  daftarBerjalan.set(alamat, janji);
  const selesai = () => { if (daftarBerjalan.get(alamat) === janji) daftarBerjalan.delete(alamat); };
  janji.then(selesai, selesai);
  return janji;
}

export async function createJeDraft(payload: Partial<BackendJeDraft>): Promise<BackendJeDraft> {
  const row = await post<BackendJeDraft>(`${JE_BASE_URL}/drafts`, payload);
  notifyJeChanged();
  return row;
}

export async function updateJeDraft(id: string, payload: Partial<BackendJeDraft>): Promise<BackendJeDraft> {
  const row = await put<BackendJeDraft>(`${JE_BASE_URL}/drafts/${id}`, payload);
  notifyJeChanged();
  return row;
}

export async function deleteJeDraft(id: string): Promise<void> {
  await del(`${JE_BASE_URL}/drafts/${id}`);
  notifyJeChanged();
}

export interface JeDraftLineInput {
  line_no?: number;
  account_code: string;
  account_name?: string;
  description?: string;
  debit: number;
  credit: number;
  /** Vendor / customer baris ini, untuk rincian AR / AP. */
  party?: string;
  cost_center?: string;
  branch?: string;
  department?: string;
  project?: string;
}

export interface JeDraftWithLinesInput {
  client_id?: string | null;
  /** id management_clients -- klien pemilik transaksi (filter Financial Statements). */
  management_client_id?: string | null;
  je_number: string;
  entry_date: string;
  posting_date?: string | null;
  period_label: string;
  description?: string;
  source_type?: string;
  /** true = jurnal penyesuaian (adjusting entry), tampil di Reports > Adjustment. */
  is_adjustment?: boolean;
  adjustment_category?: string | null;
  reversal_of?: string | null;
  auto_reverse?: boolean;
  source_reference?: string;
  source_record_id?: string | null;
  currency?: string;
  status?: string;
  created_by_name?: string;
  notes?: string;
  lines: JeDraftLineInput[];
}

/** Buat draft + seluruh baris debit/kreditnya sekaligus, atomik --
 *  dipakai form "New Journal Entry" & alur "Import Journal" (1 panggilan
 *  per JE yang diimpor). BEDA dari createJeDraft() + createJeDraftLine()
 *  berkali-kali -- endpoint ini satu transaksi DB, jadi tidak mungkin ada
 *  draft "yatim" tanpa baris kalau salah satu insert baris gagal. */
export async function createJeDraftWithLines(payload: JeDraftWithLinesInput): Promise<BackendJeDraft & { lines: BackendJeDraftLine[] }> {
  const row = await post<BackendJeDraft & { lines: BackendJeDraftLine[] }>(`${JE_BASE_URL}/drafts/full`, payload);
  notifyJeChanged();
  return row;
}

/** Ringkasan hasil 1 journal entry yang dicoba diimpor lewat template --
 *  lihat backend/modules/transactions/journal_entry_import_v1.py. */
export interface JeImportDraftResult {
  je_number: string;
  ok: boolean;
  message: string;
}

/** Ringkasan hasil POST /import/upload -- BackendJeSourceFile + info pencocokan template.
 *  Lihat backend/modules/transactions/journal_entry_import_v1.py::upload_journal_entry_import.
 *  `created` selalu 0 di tahap upload (journal entry baru dibuat lewat promoteJeSourceFileToJournals). */
export interface UploadJeSourceFileResult extends Partial<BackendJeSourceFile> {
  /** Jurnal yang kolom Month-nya kosong di file: ditahan sampai pengguna memutuskan. */
  month_blank_count?: number;
  template_matched: boolean;
  groups_detected: number;
  rows_extracted?: number;
  skipped_no_key_rows?: number;
  /** Jumlah journal entry di luar periode yang tertulis di NAMA FILE (resep filter_periode_nama_file) -- dilewati. */
  skipped_by_period?: number;
  /** Periode dari nama file yang dipakai menyaring (mis. "Agustus 2026"); null/tidak ada = nama file tanpa periode. */
  file_name_period?: string | null;
  created: number;
  drafts: JeImportDraftResult[];
  /** Jurnal yang persis sama sudah pernah di-upload dan dilewati (file kumulatif). */
  already_uploaded?: number;
  /** Versi lama yang diganti, dan versi baru yang tidak dipakai karena data di aplikasi lebih lengkap. */
  replaced?: number;
  kept?: number;
  /** Jurnal yang mirip jurnal lama tetapi isinya berubah (menunggu keputusan), dan jurnal lama yang tidak ada lagi di file ini. */
  changed_count?: number;
  missing_count?: number;
  /** Jurnal yang pernah dihapus di aplikasi dan muncul lagi di file ini. */
  returned_count?: number;
  /** Jurnal yang isinya sama persis dengan jurnal lain. */
  twin_count?: number;
  /** Pesan tambahan dari backend (mis. ekstraksi gagal walau template cocok). */
  note?: string;
  /** Jumlah kode akun unik di file yang TIDAK ada / nonaktif di COA company (0 = semua cocok). */
  coa_unmatched_count?: number;
  /** Maks. 20 kode akun yang belum cocok (untuk ditampilkan di notifikasi). */
  coa_unmatched_codes?: string[];
  /** Jumlah journal entry di file yang memakai akun belum cocok (baris itu tidak bisa di-Create Journal). */
  coa_rows_affected?: number;
  /** Jumlah baris jurnal di file yang menyentuh akun aset tetap dan perlu dicocokkan ke kartu aset (tahap 2; hanya notifikasi). */
  asset_candidate_count?: number;
  /** Jumlah kode akun unik yang dipetakan OTOMATIS dari pemetaan permanen (Saved mappings) saat upload. */
  coa_auto_mapped_count?: number;
}

/**
 * Upload file laporan jurnal (CSV/Excel) SUNGGUHAN ke backend -- backend
 * yang mendeteksi pola kolom, mencocokkan ke Journal Entry Import Template
 * yang sudah pernah dipelajari untuk klien+format ini, lalu mencatat file ke
 * daftar Source Data + 1 baris staging per journal entry. Draft BARU dibuat
 * lewat promoteJeSourceFileToJournals() ("Create Journal"). BEDA dari createJeDraftWithLines()
 * (yang kirim journal entry yang SUDAH diparse/dikelompokkan) -- fungsi
 * ini yang kirim FILE MENTAH, dipakai ImportJournalModal.tsx sebagai jalur
 * pertama (fallback ke parsing alias kolom generik di browser kalau
 * template_matched=false, mis. klien yang belum punya template).
 *
 * managementClientId WAJIB -- ID management_clients (klien aktif di
 * dropdown "Switch Company"), BUKAN client_id akun yang login (pola sama
 * seperti uploadSalesSourceFile() di salesStore.tsx).
 */
export interface JeSheetOption { sheet: string; rows: number; debit: number; credit: number }

/** File tanpa sheet GL / ADJ dengan lebih dari satu sheet berisi jurnal: pengguna memilih sheet-nya. */
export class JeChooseSheetsError extends Error {
  constructor(message: string, public sheets: JeSheetOption[]) { super(message); }
}

/** File di atas ukuran ini dikirim sepotong demi sepotong dan dibaca di latar belakang (backend je_unggah_bertahap_v1.py), supaya tidak
 *  tertahan batas ukuran atau batas waktu di antara browser dan server. */
const BATAS_BERTAHAP = 15 * 1024 * 1024;
const tunggu = (ms: number) => new Promise<void>(r => setTimeout(r, ms));

/** Jaringan putus sebentar atau server sibuk: dicoba lagi. Jawaban 4xx adalah keputusan server, jadi langsung dikembalikan. */
async function kirimUlang(kirim: () => Promise<Response>, kali = 5): Promise<Response> {
  for (let i = 1; ; i += 1) {
    try {
      const res = await kirim();
      if (res.status < 500 || i >= kali) return res;
    } catch (err) {
      if (i >= kali) throw err;
    }
    await tunggu(1000 * 2 ** i);
  }
}

async function unggahBertahap(file: File, managementClientId: string, sheets?: string[]): Promise<Response> {
  const dasar = `${JE_BASE_URL}/import/parts`;
  const json = (body: unknown): RequestInit => ({ method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  const { upload_id: id, part_size: ukuran } = await baca<{ upload_id: string; part_size: number }>(
    await kirimUlang(() => authenticatedFetch(dasar, json({ management_client_id: managementClientId, file_name: file.name, size: file.size }))));
  for (let i = 0; i * ukuran < file.size; i += 1) {
    const potongan = file.slice(i * ukuran, (i + 1) * ukuran);
    await baca(await kirimUlang(() => authenticatedFetch(`${dasar}/${id}/${i}`, { method: 'PUT', headers: { 'Content-Type': 'application/octet-stream' }, body: potongan })));
  }
  await baca(await kirimUlang(() => authenticatedFetch(`${dasar}/${id}/finish`, json({ sheets: sheets?.length ? sheets : null }))));
  for (;;) {
    await tunggu(3000);
    const k = await baca<{ state: string; result?: { code: number; body: unknown } }>(await kirimUlang(() => authenticatedFetch(`${dasar}/${id}`)));
    if (k.state === 'done' && k.result) {
      return new Response(JSON.stringify(k.result.body), { status: k.result.code, headers: { 'Content-Type': 'application/json' } });
    }
  }
}

export async function uploadJeSourceFile(file: File, managementClientId: string, sheets?: string[]): Promise<UploadJeSourceFileResult> {
  const form = new FormData();
  form.append('file', file);
  form.append('management_client_id', managementClientId);
  if (sheets?.length) form.append('sheets', JSON.stringify(sheets));
  const res = file.size > BATAS_BERTAHAP ? await unggahBertahap(file, managementClientId, sheets) : await authenticatedFetch(`${JE_BASE_URL}/import/upload`, {
    method: 'POST',
    body: form, // JANGAN set Content-Type manual -- browser yang mengisi boundary multipart-nya
  });
  if (res.status === 409) {
    const j = await res.clone().json().catch(() => null) as { message?: string; errors?: { code?: string; sheets?: JeSheetOption[] } } | null;
    if (j?.errors?.code === 'CHOOSE_SHEETS') throw new JeChooseSheetsError(j.message ?? 'Choose the sheets that hold the journals.', j.errors.sheets ?? []);
  }
  const row = await baca<UploadJeSourceFileResult>(res);
  notifyJeChanged(); // file baru muncul di daftar Source Data walau belum ada draft yang dibuat
  return row;
}

// ============================================================
// 1b) Source Files & Source Rows (tab Source Data -- daftar file upload,
// File Preview, "Create Journal"). Backend: journal_entry_import_v1.py.
// ============================================================

/** Status ekstraksi/mapping file sumber -- label Inggris langsung dari backend. */
export type JeSourceStatus = 'Completed' | 'Processing' | 'Needs Review' | 'Failed';

export interface BackendJeSourceFile {
  id: string;
  client_id: string | null;
  /** id management_clients -- company yang laporannya diupload. */
  management_client_id: string;
  file_name: string;
  file_type: string | null;
  period_label: string | null;
  /** Jumlah journal entry (voucher) yang terdeteksi -- BUKAN jumlah baris debit/kredit. */
  rows_detected: number;
  /** Baris yang masih bisa dijadikan draft JE (dihitung backend saat list). Tombol Create All Journals hanya tampil kalau ada file dengan nilai > 0. */
  rows_pending?: number;
  rows_valid: number;
  rows_invalid: number;
  duplicate_count: number;
  status_ekstraksi: JeSourceStatus;
  status_mapping: JeSourceStatus;
  confidence_score: number | null;
  debit_total: number;
  credit_total: number;
  extraction_duration_ms: number | null;
  ai_model_version: string | null;
  mapping_rules: Record<string, unknown> | null;
  template_id: string | null;
  processed_by: string | null;
  uploaded_at: string;
  uploaded_by: string | null;
  created_at: string;
  aktif: boolean;
}

export interface BackendJeSourceRow {
  id: string;
  source_file_id: string;
  row_no: number;
  tanggal: string | null;
  je_number: string | null;
  description: string | null;
  source_type: string | null;
  line_count: number;
  debit_total: number;
  credit_total: number;
  is_valid: boolean;
  validation_notes: string | null;
  is_duplicate_candidate: boolean;
  /** Terisi setelah baris dipromosikan jadi draft JE (penanda "sudah dibuat"). */
  draft_id: string | null;
}

export async function listJeSourceFiles(managementClientId?: string | null): Promise<BackendJeSourceFile[]> {
  const res = await authenticatedFetch(`${JE_BASE_URL}/source-files${qs({ management_client_id: managementClientId })}`);
  return baca<BackendJeSourceFile[]>(res);
}

export async function updateJeSourceFile(id: string, payload: Partial<BackendJeSourceFile>): Promise<BackendJeSourceFile> {
  const row = await put<BackendJeSourceFile>(`${JE_BASE_URL}/source-files/${id}`, payload);
  notifyJeChanged();
  return row;
}

/** Delete raw source file only; generated journal drafts and history are protected. */
export interface JeSourceFileDeleteResult {
  assets_restored?: string[];
  drafts_removed?: string[];
  assets_kept?: string[];
}

export async function deleteJeSourceFile(id: string): Promise<JeSourceFileDeleteResult> {
  const res = await authenticatedFetch(`${JE_BASE_URL}/source-files/${id}`, { method: 'DELETE' });
  const hasil = await baca<JeSourceFileDeleteResult>(res);
  notifyJeChanged();
  return hasil;
}

export async function listJeSourceRows(sourceFileId?: string | null): Promise<BackendJeSourceRow[]> {
  const res = await authenticatedFetch(`${JE_BASE_URL}/source-rows${qs({ source_file_id: sourceFileId, compact: 'true' })}`);
  return (await baca<BackendJeSourceRow[]>(res)).map(r => ({ ...BARIS_KOSONG, ...r }));
}

export interface PromoteToJournalsResult {
  total_rows: number;
  journals_created: number;
  skipped_invalid: number;
  skipped_already_promoted: number;
  skipped_number_conflict: number;
  /** Entry yang dilewati karena masih punya baris akun aset tetap yang belum dicocokkan (Match Assets). */
  skipped_asset_unmatched?: number;
  /** Jurnal yang belum sempat dibuat pada panggilan ini (file besar dikerjakan bertahap). */
  remaining?: number;
}

/** Jurnal per permintaan ke server. File berisi ribuan jurnal dikerjakan bertahap supaya tidak terputus di tengah. */
const JE_BATCH = 1000;

/** "Create Journal": naikkan baris VALID dari file ini jadi draft Journal Entry (muncul di tab JE
 *  Transaction akun yang login). Idempoten -- baris yang sudah pernah dibuat dilewati. */
export async function promoteJeSourceFileToJournals(
  sourceFileId: string,
  onProgress?: (created: number, total: number) => void,
): Promise<PromoteToJournalsResult> {
  let dibuat = 0;
  let lanjutan = false; // pemeriksaan akun seluruh file cukup di putaran pertama
  try {
    for (;;) {
      const hasil = await post<PromoteToJournalsResult>(`${JE_BASE_URL}/source-files/${sourceFileId}/promote-to-journals?limit=${JE_BATCH}${lanjutan ? '&lanjutan=true' : ''}`, {});
      lanjutan = true;
      const sudahAda = hasil.skipped_already_promoted - dibuat; // yang dibuat putaran sebelumnya terhitung "sudah ada"
      dibuat += hasil.journals_created;
      const sisa = hasil.remaining ?? 0;
      onProgress?.(dibuat, dibuat + sisa);
      if (sisa === 0 || hasil.journals_created === 0) {
        return { ...hasil, journals_created: dibuat, skipped_already_promoted: sudahAda };
      }
    }
  } finally {
    notifyJeChanged(); // baris source (draft_id) & daftar draft berubah
  }
}

// ------------------------------------------------------------
// Pencocokan akun file upload ke Chart of Accounts (tahap 1)
// Backend: GET /source-files/{id}/coa-check, POST /source-files/{id}/coa-map
// ------------------------------------------------------------

/** Awalan catatan backend (db_client.JE_MONTH_NOTE_PREFIX / JE_LEFT_OUT_PREFIX / JE_VERSION_NOTE_PREFIX). */
export const jeRowMonthBlank = (r: BackendJeSourceRow) => /(^|; )Month is blank/.test(r.validation_notes ?? '') && !jeRowLeftOut(r);
export const jeRowLeftOut = (r: BackendJeSourceRow) => (r.validation_notes ?? '').startsWith('Left out');

/** Mirip jurnal yang sudah ada, tetapi isinya berubah: ditahan sampai pengguna memilih. */
export const jeRowVersion = (r: BackendJeSourceRow) => /(^|; )Changed version of/.test(r.validation_notes ?? '') && !jeRowLeftOut(r);

/** Jurnal yang sudah ada di aplikasi, pasangan dari baris yang ditahan. */
export interface JeVersionOf { number: string; changes: string; status: string; date: string | null; description: string | null; lines: JeSourceRowDetail['lines'] }
export interface JeSourceRowDetail {
  version_of: JeVersionOf | null;
  id: string; tanggal: string | null; description: string | null; reference: string | null; notes: string | null;
  is_adjustment: boolean; adjustment_category: string | null;
  lines: { account_code?: string; account_name?: string | null; description?: string | null; debit?: number; credit?: number; party?: string; branch?: string; department?: string; project?: string; cost_center?: string | null }[];
}
export async function getJeSourceRowDetail(sourceFileId: string, rowId: string): Promise<JeSourceRowDetail> {
  return baca<JeSourceRowDetail>(await authenticatedFetch(`${JE_BASE_URL}/source-files/${encodeURIComponent(sourceFileId)}/rows/${encodeURIComponent(rowId)}`));
}
/** include = tetap dibuat, replace = menggantikan versi lama yang belum posted, leave_out = tidak dibuat dan tidak lagi dihitung perlu diperiksa, undo = batalkan keputusan. */
export async function reviewJeSourceRows(sourceFileId: string, rowIds: string[], action: 'include' | 'leave_out' | 'undo' | 'replace', reason?: string): Promise<void> {
  try {
    for (let i = 0; i < rowIds.length; i += 5000) {
      await post(`${JE_BASE_URL}/source-files/${encodeURIComponent(sourceFileId)}/rows/review`, { row_ids: rowIds.slice(i, i + 5000), action, reason });
    }
  } finally {
    notifyJeChanged();
  }
}

export interface JeCoaSuggestion { acc_no: string; code: string; name: string }

export interface JeCoaUnmatchedAccount {
  /** Kode akun persis seperti tertulis di file. */
  code: string;
  /** missing = tidak ada di COA; inactive = ada tapi nonaktif. */
  reason: 'missing' | 'inactive' | 'conflict';
  /** Nama akun di file (bisa kosong). */
  name: string;
  je_count: number;
  je_numbers: string[];
  line_count: number;
  debit: number;
  credit: number;
  suggestions: JeCoaSuggestion[];
  /** Pemetaan permanen company untuk kode ini (akun tujuan masih aktif) -- dipilih otomatis di modal. */
  saved_mapping?: JeCoaSuggestion | null;
}

export interface JeCoaCheckResult {
  source_file_id: string;
  /** true = COA company kosong, pengecekan dilewati. */
  coa_empty: boolean;
  rows_checked: number;
  rows_affected: number;
  unmatched: JeCoaUnmatchedAccount[];
  /** Pemetaan yang sudah diterapkan ke baris file ini (bisa di-reset). */
  applied?: { code: string; name: string; acc_no: string; account_name: string; line_count: number }[];
}

export async function revertJeCoaMapping(sourceFileId: string, codes: string[]): Promise<{ lines_restored: number; lines_blocked: number }> {
  const hasil = await post<{ lines_restored: number; lines_blocked: number }>(`${JE_BASE_URL}/source-files/${encodeURIComponent(sourceFileId)}/coa-revert`, { codes });
  notifyJeChanged();
  return hasil;
}

export interface JeCoaMapResult {
  /** Jumlah pemetaan permanen yang baru disimpan / diperbarui pada Apply ini. */
  saved_aliases?: number;
  rows_total: number;
  rows_valid: number;
  rows_invalid: number;
  rows_remapped: number;
  rejected_mappings: string[];
  remaining_unmatched: string[];
}

/** Akun file yang belum cocok dengan COA (dihitung live terhadap COA sekarang). */
export async function getJeCoaCheck(sourceFileId: string): Promise<JeCoaCheckResult> {
  const res = await authenticatedFetch(`${JE_BASE_URL}/source-files/${encodeURIComponent(sourceFileId)}/coa-check`);
  return baca<JeCoaCheckResult>(res);
}

// ── Sheet COA dan TB di file yang sama (backend: je_companion_v1.py) ──
export interface JeCompanionLine { acc_no: string; name: string; net: number }
export interface JeCompanionDiff { code: string; name: string; file: number; app: number; difference?: number }
export type JeOpeningStatus = 'ready' | 'matched' | 'different' | 'draft' | 'has_history' | 'mid_year' | 'accounts_missing' | 'no_retained_earnings' | 'not_balanced';
export interface JeCompanion {
  accounts: { sheet: string; total: number; matched: { code: string; name: string; acc_no: string; account_name: string }[]; missing: { code: string; name: string; type: string; classification: string; used: boolean; conflict?: string | null; existing?: { acc_no: string; code: string; name: string } | null }[]; no_type: string[]; guessed?: boolean } | null;
  types?: { sheet: string; guessed: boolean; rows: { code: string; name: string; acc_no: string; file_type: string; file_group: string; app_type: string; app_group: string | null }[] } | null;
  opening: { sheet: string; label: string | null; fiscal_year: number; as_of: string; status: JeOpeningStatus; lines: JeCompanionLine[]; moved: number; difference: number; total_debit: number;
    unknown: { code: string; name: string; amount: number }[]; existing: { id: string; status: string; fiscal_year: number; as_of: string } | null; differences: JeCompanionDiff[] } | null;
  check: { sheet: string; period: string; as_of: string; matched: number; differences: JeCompanionDiff[]; not_posted: number; undecided: number; with_opening: boolean } | null;
}

export async function getJeCompanion(sourceFileId: string, signal?: AbortSignal): Promise<JeCompanion> {
  return baca<JeCompanion>(await authenticatedFetch(`${JE_BASE_URL}/source-files/${encodeURIComponent(sourceFileId)}/companion`, { signal }));
}

/** Pasangkan akun yang kodenya hanya beda penulisan (1-10006 di file = 110006 di Chart of Accounts). */
export async function matchJeCompanionAccounts(sourceFileId: string): Promise<{ matched: number }> {
  const r = await post<{ matched: number }>(`${JE_BASE_URL}/source-files/${encodeURIComponent(sourceFileId)}/companion/match-accounts`, {});
  notifyJeChanged();
  return r;
}

export async function addJeCompanionAccounts(sourceFileId: string, codes: string[]): Promise<{ added: number; rejected: string[] }> {
  const r = await post<{ added: number; rejected: string[] }>(`${JE_BASE_URL}/source-files/${encodeURIComponent(sourceFileId)}/companion/accounts`, { codes });
  notifyJeChanged();
  return r;
}

/** Samakan jenis dan kelompok akun dengan sheet COA. Jurnal dan laba bersih tidak berubah. */
export async function alignJeCompanionTypes(sourceFileId: string, codes: string[]): Promise<{ changed: number }> {
  const r = await post<{ changed: number }>(`${JE_BASE_URL}/source-files/${encodeURIComponent(sourceFileId)}/companion/types`, { codes });
  notifyJeChanged();
  return r;
}

export async function postJeCompanionOpening(sourceFileId: string): Promise<void> {
  await post(`${JE_BASE_URL}/source-files/${encodeURIComponent(sourceFileId)}/companion/opening-balance`, {});
  notifyJeChanged();
}

/** Petakan kode akun file -> acc_no COA, lalu backend memvalidasi ulang baris file. mappings kosong = cek ulang saja. */
export async function applyJeCoaMapping(
  sourceFileId: string,
  mappings: { from_code: string; to_acc_no: string }[],
  /** true (default) = pemetaan yang diterima disimpan permanen dan dipakai otomatis di file berikutnya. */
  remember = true,
): Promise<JeCoaMapResult> {
  const hasil = await post<JeCoaMapResult>(`${JE_BASE_URL}/source-files/${encodeURIComponent(sourceFileId)}/coa-map`, { mappings, remember });
  notifyJeChanged(); // status valid/invalid baris + ringkasan file berubah
  return hasil;
}

/** Pemetaan akun permanen company (kode di file -> akun COA). */
export interface JeCoaAlias {
  id: string;
  source_code: string;
  source_name: string;
  acc_no: string;
  target_name: string;
  /** false = akun tujuan sudah nonaktif / dihapus di COA -> alias diabaikan sampai dipetakan ulang. */
  target_active: boolean;
}

export async function getJeCoaAliases(sourceFileId: string): Promise<JeCoaAlias[]> {
  const res = await authenticatedFetch(`${JE_BASE_URL}/source-files/${encodeURIComponent(sourceFileId)}/coa-aliases`);
  return baca<JeCoaAlias[]>(res);
}

/** Hapus 1 pemetaan permanen. File yang sudah dipetakan tidak berubah. */
export async function deleteJeCoaAlias(sourceFileId: string, aliasId: string): Promise<void> {
  await del(`${JE_BASE_URL}/source-files/${encodeURIComponent(sourceFileId)}/coa-aliases/${encodeURIComponent(aliasId)}`);
}

// ------------------------------------------------------------
// Pencocokan baris file upload ke Fixed Assets (tahap 2)
// Backend: GET /source-files/{id}/asset-check, POST /source-files/{id}/asset-link
// ------------------------------------------------------------

export interface JeAssetSuggestion {
  id: string; code: string; name: string; cost: number; purchase_date: string | null; is_draft: boolean;
  /** Nomor jurnal Fixed Assets posted sejenis (perolehan / disposal) untuk aset ini -- tanda kemungkinan ganda. */
  fa_journals: string[];
}

export interface JeAssetItem {
  /** `${row_id}:${line_index}` */
  key: string;
  row_id: string;
  line_index: number;
  je_number: string;
  date: string | null;
  account_code: string;
  account_name: string;
  description: string;
  /** acquisition = debit akun aset; depreciation = kredit akun akumulasi; disposal = kredit akun aset. */
  type: 'acquisition' | 'depreciation' | 'disposal';
  amount: number;
  category_id: string;
  category_name: string;
  suggestions: JeAssetSuggestion[];
  /** Aset yang sangat mirip (nominal / referensi / nama) -- dipilih otomatis di modal. */
  suggested_asset_id: string | null;
  /** Peringatan kemungkinan ganda dengan jurnal Fixed Assets yang sudah posted (tahap 3). */
  warnings: string[];
}

/** Baris disposal yang sudah dihubungkan DAN menandai kartu aset "disposed" -- bisa dibatalkan (Undo). */
export interface JeLinkedDisposal {
  key: string;
  row_id: string;
  line_index: number;
  je_number: string;
  date: string | null;
  amount: number;
  asset_id: string | null;
  asset_code: string;
  disposal_date: string | null;
}

export interface JeAssetCheckResult {
  source_file_id: string;
  /** false = company belum punya kategori aset dengan akun COA -> tidak ada yang bisa dicocokkan. */
  has_asset_accounts: boolean;
  rows_checked: number;
  rows_affected: number;
  linked_count: number;
  skipped_count: number;
  total_items: number;
  /** Jumlah baris yang punya peringatan kemungkinan ganda. */
  warning_count: number;
  items: JeAssetItem[];
  assets: { id: string; code: string; name: string; category_id: string | null; cost: number; purchase_date: string | null; is_draft: boolean; reference: string }[];
  categories: { id: string; name: string }[];
  /** Disposal yang sudah menandai aset disposed (nomor 3) -- untuk daftar Undo. */
  linked_disposals?: JeLinkedDisposal[];
  /** Total baris penyusutan file yang sudah di-link: bulan 'YYYY-MM' -> asset_id -> total. */
  dep_linked?: Record<string, Record<string, number>>;
  /** Keputusan lain (link / create / skip) pada baris yang belum jadi jurnal -- untuk daftar Undo. */
  decisions?: {
    key: string; row_id: string; line_index: number; je_number: string; date: string | null;
    account_code: string; amount: number; action: 'linked' | 'created' | 'skipped'; asset_code: string;
  }[];
  /** true = baris aset tetap WAJIB dicocokkan sebelum Create Journal (entry yang belum cocok dilewati). */
  match_required?: boolean;
  /** Penyusutan Fixed Assets (Depreciation Run) yang sudah posted: bulan 'YYYY-MM' -> asset_id -> {amount, journals}. Hanya bulan baris penyusutan di file. */
  fa_depreciation?: Record<string, Record<string, { amount: number; journals: string[] }>>;
}

export interface JeAssetDecision {
  row_id: string; line_index: number; action: 'link' | 'create' | 'skip'; asset_id?: string;
}

export interface JeAssetLinkResult {
  linked: number; created: number; skipped: number; rejected: string[];
  /** Jumlah aset yang ditandai disposed (baris disposal dengan kredit = biaya perolehan penuh). */
  disposed?: number;
  /** Catatan per baris: aset di-link tetapi TIDAK ditandai disposed (alasannya), atau ada jurnal FA setelah tanggal disposal. */
  disposal_notes?: string[];
  /** Baris penyusutan yang di-link ke aset yang SUDAH punya penyusutan Fixed Assets di bulan yang sama (nominal dibandingkan). */
  depreciation_notes?: string[];
  depreciation_checked?: number;
  created_assets: { id: string; code: string; name: string }[];
  remaining: number;
}

/** Baris file yang menyentuh akun aset tetap dan belum dicocokkan (dihitung live). */
export async function getJeAssetCheck(sourceFileId: string): Promise<JeAssetCheckResult> {
  const res = await authenticatedFetch(`${JE_BASE_URL}/source-files/${encodeURIComponent(sourceFileId)}/asset-check`);
  return baca<JeAssetCheckResult>(res);
}

/** Simpan keputusan: hubungkan ke aset / buat aset draft baru / bukan aset tetap. Tidak membuat jurnal Fixed Assets. */
export async function applyJeAssetLinks(sourceFileId: string, decisions: JeAssetDecision[]): Promise<JeAssetLinkResult> {
  const hasil = await post<JeAssetLinkResult>(`${JE_BASE_URL}/source-files/${encodeURIComponent(sourceFileId)}/asset-link`, { decisions });
  notifyJeChanged();
  return hasil;
}

export interface JeAssetUndoResult {
  undone: number;
  assets_restored: string[];
  rejected: { key: string; reason: string }[];
  remaining: number;
}

/** Batalkan keputusan aset pada baris file. Disposal yang menandai aset disposed -> status aset dikembalikan. */
export async function undoJeAssetLinks(sourceFileId: string, items: { row_id: string; line_index: number }[]): Promise<JeAssetUndoResult> {
  const hasil = await post<JeAssetUndoResult>(`${JE_BASE_URL}/source-files/${encodeURIComponent(sourceFileId)}/asset-unlink`, { items });
  notifyJeChanged();
  return hasil;
}

export function useJeSourceFiles(managementClientId: string | null | undefined): {
  files: BackendJeSourceFile[]; loading: boolean; error: string | null; refresh: () => void;
} {
  const cacheKey = `je:useJeSourceFiles:${managementClientId ?? ''}`;
  const [files, setFiles] = useState<BackendJeSourceFile[]>(() => swrGet<BackendJeSourceFile[]>(cacheKey) ?? []);
  const [loading, setLoading] = useState(() => swrGet(cacheKey) === undefined);
  const [error, setError] = useState<string | null>(null);

  const muatUlang = useCallback(() => {
    if (!managementClientId) { setFiles([]); setLoading(false); return; }
    const hit = swrGet<BackendJeSourceFile[]>(cacheKey);
    if (hit !== undefined) { setFiles(hit); setLoading(false); } else { setLoading(true); }
    listJeSourceFiles(managementClientId)
      .then(data => { swrSet(cacheKey, data); setFiles(data); setError(null); })
      .catch(err => setError(err instanceof Error ? err.message : 'Failed to load source files'))
      .finally(() => setLoading(false));
  }, [managementClientId, cacheKey]);

  useEffect(() => {
    muatUlang();
    window.addEventListener(JE_CHANGED_EVENT, muatUlang);
    return () => window.removeEventListener(JE_CHANGED_EVENT, muatUlang);
  }, [muatUlang]);

  return { files, loading, error, refresh: muatUlang };
}

export function useJeSourceRows(sourceFileId: string | null | undefined): {
  rows: BackendJeSourceRow[]; loading: boolean; error: string | null; refresh: () => void;
} {
  const cacheKey = `je:useJeSourceRows:${sourceFileId ?? ''}`;
  const [rows, setRows] = useState<BackendJeSourceRow[]>(() => swrGet<BackendJeSourceRow[]>(cacheKey) ?? []);
  const [loading, setLoading] = useState(() => swrGet(cacheKey) === undefined);
  const [error, setError] = useState<string | null>(null);

  const muatUlang = useCallback(() => {
    if (!sourceFileId) { setRows([]); setLoading(false); return; }
    const hit = swrGet<BackendJeSourceRow[]>(cacheKey);
    if (hit !== undefined) { setRows(hit); setLoading(false); } else { setLoading(true); }
    listJeSourceRows(sourceFileId)
      .then(data => { swrSet(cacheKey, data); setRows(data); setError(null); })
      .catch(err => setError(err instanceof Error ? err.message : 'Failed to load source rows'))
      .finally(() => setLoading(false));
  }, [sourceFileId, cacheKey]);

  useEffect(() => {
    muatUlang();
    window.addEventListener(JE_CHANGED_EVENT, muatUlang);
    return () => window.removeEventListener(JE_CHANGED_EVENT, muatUlang);
  }, [muatUlang]);

  return { rows, loading, error, refresh: muatUlang };
}

export function useJeDrafts(clientId: string | null | undefined, status?: string): {
  drafts: BackendJeDraft[]; allDrafts: BackendJeDraft[]; loading: boolean; error: string | null; refresh: () => void;
} {
  const {activeClientId}=useActiveClient();
  const key=`je:useJeDrafts:${clientId??''}:${activeClientId??''}:${status??''}`;
  const enabled=!!clientId&&!!activeClientId;
  const [state,setState]=useState<{key:string;data:BackendJeDraft[];loading:boolean;error:string|null}>({key:'',data:[],loading:true,error:null});
  const generation=useRef(0);
  const refresh=useCallback(()=>{
    const id=++generation.current;
    if(!clientId||!activeClientId){setState({key,data:[],loading:false,error:null});return;}
    // Saat memuat ulang, data yang sedang tampil dipertahankan supaya halaman tidak berkedip kosong.
    setState(prev=>({key,data:swrGet<BackendJeDraft[]>(key)??(prev.key===key?prev.data:[]),loading:true,error:null}));
    listJeDrafts(clientId,status,activeClientId).then(rows=>{
      if(id!==generation.current)return;
      const data=rows.filter(d=>String(d.management_client_id)===String(activeClientId));
      swrSet(key,data);setState({key,data,loading:false,error:null});
    }).catch(err=>{if(id===generation.current)setState({key,data:[],loading:false,error:err instanceof Error?err.message:'Unable to load journal entries'});});
  },[clientId,activeClientId,status,key]);
  useEffect(()=>{refresh();window.addEventListener(JE_CHANGED_EVENT,refresh);return()=>{++generation.current;window.removeEventListener(JE_CHANGED_EVENT,refresh);};},[refresh]);
  const data=enabled&&state.key===key?state.data:[];
  const scoped=useInDateScope(data,r=>r.entry_date);
  return {drafts:scoped,allDrafts:data,loading:enabled&&(state.key!==key||state.loading),error:state.key===key?state.error:null,refresh};
}

// ============================================================
// 3) Draft Lines (baris debit/kredit, tab Journal Preview & detail panel)
// ============================================================

export interface BackendJeDraftLine {
  id: string;
  draft_id: string;
  client_id: string | null;
  line_no: number;
  account_code: string;
  account_name: string | null;
  description: string | null;
  debit: number;
  credit: number;
  party?: string | null;
  cost_center: string | null;
  branch?: string | null;
  department?: string | null;
  project?: string | null;
  aktif: boolean;
}

// ============================================================
// 2b) Halaman Other -- jurnal source_type="Other" + aksi status massal
// (backend: GET /drafts-with-lines, POST /drafts/approve|post|reject|reopen|
// bulk-delete, PUT /drafts/{id}/full)
// ============================================================

export type BackendJeDraftWithLines = BackendJeDraft & { lines: BackendJeDraftLine[] };

export async function listJeDraftsWithLines(clientId?: string | null, sourceType?: string, status?: string, managementClientId?: string): Promise<BackendJeDraftWithLines[]> {
  const res = await authenticatedFetch(`${JE_BASE_URL}/drafts-with-lines${qs({ client_id: clientId, source_type: sourceType, status, management_client_id: managementClientId })}`);
  return baca<BackendJeDraftWithLines[]>(res);
}

export interface JeStatusActionResult {
  done: Partial<BackendJeDraft>[];
  skipped: { id: string; je_number: string | null; reason: string }[];
}

export type JeStatusAction = 'approve' | 'post' | 'reject' | 'reopen' | 'bulk-delete';

/** Approve / Post / Reject / Reopen / Hapus banyak draft sekaligus. Draft yang tidak memenuhi syarat masuk `skipped` (beserta alasannya). */
export async function runJeDraftAction(
  action: JeStatusAction,
  draftIds: string[],
  opts: {
    postingDate?: string; reason?: string; onProgress?: (done: number, total: number) => void;
    /** Jurnal yang perlu dilihat sebelum diposting; kembalikan true untuk lanjut. Tanpa ini memakai dialog browser. */
    onWarnings?: (rows: { id: string; je_number: string; warnings: string[] }[]) => Promise<boolean>;
  } = {},
): Promise<JeStatusActionResult> {
  let acknowledged = false;
  if (action === 'post') {
    const reviews = await post<{id:string;je_number:string;warnings:string[]}[]>(`${JE_BASE_URL}/controls/check`, {draft_ids:draftIds});
    if (reviews.length) {
      const detail = reviews.slice(0, 8).map(r => r.je_number + ':\n' + r.warnings.join('\n')).join('\n\n')
        + (reviews.length > 8 ? `\n\n…and ${reviews.length - 8} more journals with warnings.` : '');
      const lanjut = opts.onWarnings
        ? await opts.onWarnings(reviews)
        : window.confirm('PRE-POST RISK REVIEW\n\n' + detail + '\n\nContinue posting after reviewing these warnings?');
      if (!lanjut) {
        throw new Error('Posting cancelled. Review the flagged journals first.');
      }
      acknowledged = true;
    }
  }
  const hasil: JeStatusActionResult = { done: [], skipped: [] };
  try {
    for (let i = 0; i < draftIds.length; i += JE_BATCH) {
      const bagian = await post<JeStatusActionResult>(`${JE_BASE_URL}/drafts/${action}`, {
        draft_ids: draftIds.slice(i, i + JE_BATCH),
        posting_date: opts.postingDate || undefined,
        reason: opts.reason || undefined,
        warnings_acknowledged: acknowledged,
        // Seluruh jurnal yang diposting bersama, supaya bagian pertama tidak dianggap riwayat oleh bagian berikutnya.
        batch_ids: action === 'post' && draftIds.length > JE_BATCH ? draftIds : undefined,
      });
      hasil.done.push(...bagian.done);
      hasil.skipped.push(...bagian.skipped);
      opts.onProgress?.(Math.min(i + JE_BATCH, draftIds.length), draftIds.length);
    }
  } finally {
    notifyJeChanged();
  }
  return hasil;
}

export interface JeDraftFullUpdateInput {
  je_number?: string;
  entry_date?: string;
  posting_date?: string | null;
  period_label?: string;
  description?: string;
  source_reference?: string;
  notes?: string | null;
  is_adjustment?: boolean;
  adjustment_category?: string | null;
  auto_reverse?: boolean;
  lines?: JeDraftLineInput[];
}

/** Edit header + ganti seluruh baris draft yang belum diposting. */
export async function updateJeDraftFull(id: string, payload: JeDraftFullUpdateInput): Promise<BackendJeDraftWithLines> {
  const row = await put<BackendJeDraftWithLines>(`${JE_BASE_URL}/drafts/${id}/full`, payload);
  notifyJeChanged();
  return row;
}

/** Dengarkan perubahan data JE (create/edit/approve/post/dst) dari mana pun di aplikasi. */
export function onJeChanged(handler: () => void): () => void {
  if (typeof window === 'undefined') return () => {};
  window.addEventListener(JE_CHANGED_EVENT, handler);
  return () => window.removeEventListener(JE_CHANGED_EVENT, handler);
}


export async function listJeDraftLines(draftId?: string | null, clientId?: string | null): Promise<BackendJeDraftLine[]> {
  const res = await authenticatedFetch(`${JE_BASE_URL}/draft-lines${qs({ draft_id: draftId, client_id: clientId })}`);
  return baca<BackendJeDraftLine[]>(res);
}

export async function createJeDraftLine(payload: Partial<BackendJeDraftLine>): Promise<BackendJeDraftLine> {
  const row = await post<BackendJeDraftLine>(`${JE_BASE_URL}/draft-lines`, payload);
  notifyJeChanged();
  return row;
}

export async function updateJeDraftLine(id: string, payload: Partial<BackendJeDraftLine>): Promise<BackendJeDraftLine> {
  const row = await put<BackendJeDraftLine>(`${JE_BASE_URL}/draft-lines/${id}`, payload);
  notifyJeChanged();
  return row;
}

export async function deleteJeDraftLine(id: string): Promise<void> {
  await del(`${JE_BASE_URL}/draft-lines/${id}`);
  notifyJeChanged();
}

/** Baris debit/kredit milik 1 draft -- dipakai lazy (cuma di-fetch begitu
 *  user membuka detail/preview 1 journal entry), BUKAN di-load untuk semua
 *  draft sekaligus (draft bisa banyak, baris-nya baru relevan per 1 entry). */
export function useJeDraftLines(draftId: string | null | undefined): {
  lines: BackendJeDraftLine[]; loading: boolean; error: string | null; refresh: () => void;
} {
  const key=`je:useJeDraftLines:${draftId??''}`;
  const [state,setState]=useState<{key:string;lines:BackendJeDraftLine[];loading:boolean;error:string|null}>({key:'',lines:[],loading:true,error:null});
  const generation=useRef(0);
  const refresh=useCallback(()=>{
    const id=++generation.current;
    if(!draftId){setState({key,lines:[],loading:false,error:null});return;}
    setState({key,lines:[],loading:true,error:null});
    listJeDraftLines(draftId).then(data=>{
      if(id!==generation.current)return;
      const lines=data.filter(l=>l.draft_id===draftId).sort((a,b)=>a.line_no-b.line_no);
      swrSet(key,lines);setState({key,lines,loading:false,error:null});
    }).catch(err=>{if(id===generation.current)setState({key,lines:[],loading:false,error:err instanceof Error?err.message:'Unable to load journal lines'});});
  },[draftId,key]);
  useEffect(()=>{refresh();window.addEventListener(JE_CHANGED_EVENT,refresh);return()=>{++generation.current;window.removeEventListener(JE_CHANGED_EVENT,refresh);};},[refresh]);
  return {lines:state.key===key?state.lines:[],loading:!!draftId&&(state.key!==key||state.loading),error:state.key===key?state.error:null,refresh};
}

// ============================================================
// 4) Activity Log (tab Overview -- append-only, tidak ada update/delete)
// ============================================================

export interface BackendJeActivityLog {
  id: string;
  client_id: string | null;
  draft_id: string | null;
  je_number: string | null;
  event_type: string;
  description: string;
  status_snapshot: string | null;
  performed_by: string;
  created_at: string;
}

/** Halaman Overview / Posted menampilkan aktivitas terbaru saja; riwayat lengkap ada di detail tiap jurnal. */
export const JE_LOG_MAKS = 2000;

export async function listJeActivityLogs(clientId?: string | null, draftId?: string, companyId?: string, limit?: number): Promise<BackendJeActivityLog[]> {
  const res = await authenticatedFetch(`${JE_BASE_URL}/activity-log${qs({ client_id: clientId, draft_id: draftId, management_client_id: companyId, limit: limit ? String(limit) : undefined })}`);
  return baca<BackendJeActivityLog[]>(res);
}

export async function createJeActivityLog(payload: Partial<BackendJeActivityLog>): Promise<BackendJeActivityLog> {
  const row = await post<BackendJeActivityLog>(`${JE_BASE_URL}/activity-log`, payload);
  notifyJeChanged();
  return row;
}

export function useJeActivityLogs(clientId: string | null | undefined): {
  logs: BackendJeActivityLog[]; loading: boolean; error: string | null; refresh: () => void;
} {
  // Log tidak punya kolom perusahaan: ikut perusahaan aktif lewat draft_id jurnal miliknya.
  const { activeClientId } = useActiveClient();
  const cacheKey = `je:useJeActivityLogs:${clientId ?? ''}:${activeClientId ?? ''}`;
  const [logs, setLogs] = useState<BackendJeActivityLog[]>(() => swrGet<BackendJeActivityLog[]>(cacheKey) ?? []);
  const [loading, setLoading] = useState(() => swrGet(cacheKey) === undefined);
  const [error, setError] = useState<string | null>(null);

  const muatUlang = useCallback(() => {
    if (!clientId || !activeClientId) { setLogs([]); setLoading(false); return; }
    const hit = swrGet<BackendJeActivityLog[]>(cacheKey);
    if (hit !== undefined) { setLogs(hit); setLoading(false); } else { setLoading(true); }
    // Server sudah menyaring per perusahaan aktif (lewat jurnalnya).
    listJeActivityLogs(clientId, undefined, activeClientId, JE_LOG_MAKS)
      .then(value => {
        swrSet(cacheKey, value); setLogs(value); setError(null);
      })
      .catch(err => setError(err instanceof Error ? err.message : 'Gagal memuat activity log'))
      .finally(() => setLoading(false));
  }, [clientId, activeClientId, cacheKey]);

  useEffect(() => {
    muatUlang();
    window.addEventListener(JE_CHANGED_EVENT, muatUlang);
    return () => window.removeEventListener(JE_CHANGED_EVENT, muatUlang);
  }, [muatUlang]);

  return { logs, loading, error, refresh: muatUlang };
}

// ============================================================
// Mapper: BackendJeDraft -> bentuk UI `JournalEntry` yang dipakai SELURUH
// tab (Transactions/Preview/Exceptions/Posted) -- dulu datang dari mock
// src/data/journalEntryData.ts, sekarang dipetakan dari backend di SATU
// tempat ini (bukan diduplikasi per halaman) karena bentuknya identik
// persis di semua tab, beda dari Sales yang tiap tab punya bentuk lokal
// sendiri.
// ============================================================

export type JeUiStatus = 'draft' | 'pending' | 'approved' | 'posted' | 'rejected' | 'exception';

export interface JeUiLine {
  id: string;
  accountCode: string;
  accountName: string;
  description: string;
  debit: number;
  credit: number;
  costCenter?: string;
  party?: string;
  branch?: string;
  department?: string;
  project?: string;
}

/** Dimensi satu baris untuk ditampilkan: "Jakarta · Operations". */
export const jeLineSegments = (l: JeUiLine) => [l.branch, l.department, l.project, l.costCenter].filter(Boolean).join(' · ');

export interface JeUiEntry {
  journalVoucherNo?: string | null;
  id: string; // BackendJeDraft.id (UUID)
  jeNumber: string;
  date: string;
  postingDate: string;
  period: string;
  description: string;
  sourceType: string;
  sourceReference: string;
  totalDebit: number;
  totalCredit: number;
  currency: string;
  status: JeUiStatus;
  createdBy: string;
  reviewedBy?: string;
  approvedBy?: string;
  createdDate: string;
  createdAt?: string;
  updatedAt?: string;
  creatorId?: string;
  postedBy?: string;
  lastUpdated: string;
  /** Tanggal posting ke buku besar (BackendJeDraft.posted_at, 'YYYY-MM-DD'); kosong kalau belum diposting. */
  postedAt?: string;
  notes?: string;
  /** Jurnal penyesuaian (adjusting entry) -- Journal Entry biasa yang ditandai; ikut GL / TB / laporan seperti jurnal lain. */
  isAdjustment: boolean;
  /** Kategori adjustment; '' = tanpa kategori. */
  adjustmentCategory: string;
  /** Nomor JE asal kalau ini jurnal pembalik (reversal); '' = bukan. */
  reversalOf: string;
  autoReverse?: boolean;
}

export function mapJeDraftToUi(d: BackendJeDraft): JeUiEntry {
  return {
    id: d.id,
    jeNumber: d.je_number,
    journalVoucherNo: d.journal_voucher_no,
    date: d.entry_date,
    postingDate: d.posting_date || '',
    period: d.period_label,
    description: d.description || '',
    sourceType: d.source_type,
    sourceReference: d.source_reference || '',
    totalDebit: d.total_debit,
    totalCredit: d.total_credit,
    currency: d.currency,
    status: (d.status as JeUiStatus) || 'draft',
    createdBy: d.created_by_name || 'System',
    reviewedBy: d.reviewed_by_name || undefined,
    approvedBy: d.approved_by_name || undefined,
    createdDate: (d.created_at || '').slice(0, 10),
    createdAt: d.created_at,
    updatedAt: d.edited_at || d.created_at,
    creatorId: d.created_by || undefined,
    postedBy: d.posted_by || undefined,
    lastUpdated: (d.edited_at || d.created_at || '').slice(0, 10),
    postedAt: d.posted_at || undefined,
    notes: d.notes || undefined,
    isAdjustment: !!d.is_adjustment,
    adjustmentCategory: d.adjustment_category || '',
    reversalOf: d.reversal_of || '',
    autoReverse: !!d.auto_reverse,
  };
}

/** Tandai (true) atau lepas (false) jurnal sebagai adjusting entry. Hanya klasifikasi -- angka jurnal tidak berubah; Supervisor ke atas. */
export async function setJeAdjustment(id: string, isAdjustment: boolean): Promise<BackendJeDraft> {
  // Dilepas dari adjustment -> kategori ikut dikosongkan (kategori hanya berarti untuk adjustment).
  return updateJeDraft(id, isAdjustment ? { is_adjustment: true } : { is_adjustment: false, adjustment_category: null });
}

/** Ubah kategori adjustment satu jurnal ('' = hapus kategori). Hanya klasifikasi; Supervisor ke atas. */
export async function setJeAdjustmentCategory(id: string, category: string): Promise<BackendJeDraft> {
  return updateJeDraft(id, { adjustment_category: category || null });
}

/** Kategori adjustment (disamakan dengan istilah akuntansi yang umum dipakai). */
export const ADJ_CATEGORIES = ['Accrual', 'Depreciation', 'Prepaid', 'Deferred', 'Reclass', 'Tax', 'Other'] as const;

export function mapJeDraftLineToUi(l: BackendJeDraftLine): JeUiLine {
  return {
    id: l.id,
    accountCode: l.account_code,
    accountName: l.account_name || '',
    description: l.description || '',
    debit: l.debit,
    credit: l.credit,
    party: l.party || undefined,
    costCenter: l.cost_center || undefined,
    branch: l.branch || undefined,
    department: l.department || undefined,
    project: l.project || undefined,
  };
}

// ============================================================
// Aturan workflow (SAMA dengan backend db_client.JE_STATUS_BISA_* dan
// journal_entry_v1.LEVEL_*; backend tetap penentu akhirnya) -- dipakai
// semua tab JE supaya tombol aksi & badge konsisten.
// ============================================================

export const JE_LEVEL_APPROVE = 3; // approve / reject / reopen / hapus (Supervisor ke atas)
export const JE_LEVEL_POST = 4;    // posting ke buku besar (Manager ke atas)

/** "tahap_N" -> N, super_admin -> 999. */
export function jeRoleLevel(role?: string | null): number {
  if (role === 'super_admin') return 999;
  const m = /^tahap_(\d+)$/.exec(role ?? '');
  return m ? Number(m[1]) : 0;
}

/** Status asal yang boleh dikenai tiap aksi. */
export const JE_ACTION_FROM: Record<JeStatusAction, JeUiStatus[]> = {
  approve: ['draft', 'pending', 'exception'],
  post: ['approved'],
  reject: ['draft', 'pending', 'exception', 'approved'],
  reopen: ['rejected'],
  'bulk-delete': ['draft', 'pending', 'exception', 'rejected'],
};

/** Status yang boleh diedit (SAMA dengan db_client.JE_STATUS_BISA_EDIT); level minimal = Supervisor. */
export const JE_EDIT_FROM: JeUiStatus[] = ['draft', 'pending', 'exception', 'rejected'];
export const canEditJe = (status: JeUiStatus, roleLevel: number) => roleLevel >= JE_LEVEL_APPROVE && JE_EDIT_FROM.includes(status);

export const JE_ACTION_LEVEL: Record<JeStatusAction, number> = {
  approve: JE_LEVEL_APPROVE,
  post: JE_LEVEL_POST,
  reject: JE_LEVEL_APPROVE,
  reopen: JE_LEVEL_APPROVE,
  'bulk-delete': JE_LEVEL_APPROVE,
};

/** Alasan sebuah JE masuk tab Exceptions (kosong = tidak bermasalah). Jurnal yang sudah diposting tidak pernah dianggap bermasalah. */
export function jeFlagReasons(je: JeUiEntry): string[] {
  if (je.status === 'posted') return [];
  const reasons: string[] = [];
  if (je.status === 'exception') reasons.push('Flagged as exception');
  if (je.status === 'rejected') reasons.push('Rejected');
  const imbalance = Math.abs(je.totalDebit - je.totalCredit);
  if (imbalance > 0.01) reasons.push(`Debit/credit imbalance of Rp ${imbalance.toLocaleString('id-ID')}`);
  return reasons;
}

/** Journal Entry Import Template aktif milik company -- GET /import/templates
 *  (read-only, dipakai modal Mapping Rules tab Source Data). */
export async function listJeImportTemplates(managementClientId: string): Promise<ImportTemplateSummary[]> {
  const res = await authenticatedFetch(`${JE_BASE_URL}/import/templates${qs({ management_client_id: managementClientId })}`);
  return baca<ImportTemplateSummary[]>(res);
}
