'use client';

import { GREEN } from '@/lib/buttonStyles';
import ZafebSelect from '@/components/shared/ZafebSelect';
import React, { useState, useEffect, useCallback, useMemo, useRef } from 'react';
import Link from 'next/link';
import ExcelJS from 'exceljs';
import { toast } from 'sonner';
import JournalEntryTabs from '@/app/transactions/journal-entry/JournalEntryTabs';
import { salesFont as sourceFont } from '@/app/transactions/sales/components/salesFont';
import { Download, Settings, CheckCircle, AlertTriangle, FileText, ShieldCheck, MoreHorizontal, ChevronLeft, ChevronRight, Trash2, Layers } from 'lucide-react';
import { useActiveClient } from '@/lib/activeClient';
import {
  useJeSourceFiles, useJeSourceRows, deleteJeSourceFile, promoteJeSourceFileToJournals, listJeImportTemplates,
  getJeCoaCheck, applyJeCoaMapping, type JeCoaCheckResult,
  getJeAssetCheck, type JeAssetCheckResult,
  useJeDrafts, mapJeDraftToUi, jeRoleLevel, jeRowMonthBlank, jeRowLeftOut, jeRowVersion, reviewJeSourceRows, getJeSourceRowDetail,
  type BackendJeSourceFile, type BackendJeSourceRow, type JeUiEntry, type JeUiLine,
} from '@/lib/journalEntryStore';
import { COA_CHANGED_EVENT } from '@/lib/coaStore';
import NewJournalEntryModal from '@/app/transactions/journal-entry/components/NewJournalEntryModal';
import CoaMatchModal from '@/app/transactions/journal-entry/components/CoaMatchModal';
import VersionDecisionModal from '@/app/transactions/journal-entry/components/VersionDecisionModal';
import AssetMatchModal from '@/app/transactions/journal-entry/components/AssetMatchModal';
import { formatTanggalWaktu, formatTanggalSingkat } from '@/lib/salesStore';
import { HEADER_ALIASES, JE_REQUIRED_COLUMNS } from '@/app/transactions/journal-entry/components/ImportJournalModal';
import MappingRulesModal from '@/app/transactions/components/MappingRulesModal';
import { downloadBlob } from '@/app/transactions/components/exportTemplates/exportExcelShared';
import WorkbookCheckPanel from '@/app/transactions/journal-entry/components/WorkbookCheckPanel';
import JeProgress from '@/app/transactions/journal-entry/components/JeProgress';
import { JeEmptyState } from '@/app/transactions/journal-entry/components/JeUploadContext';
import { useAuth } from '@/lib/auth';
import { JeErrorBanner } from '@/app/transactions/journal-entry/components/JeNotice';

const XLSX_MIME = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet';
const PREVIEW_PAGE_SIZE = 20;

interface JeSheetInfo { sheet: string; used: boolean; rows: number; journals: number; problems: number; debit: number; credit: number; reason: string | null }
interface JeTwin { date: string | null; description: string | null; amount: number; journals: (string | null)[]; existing: string[] }
interface JeMissing { je_number: string; date: string | null; description: string | null; amount: number; status: string }
const formatIDR = (n: number) => 'Rp ' + (n || 0).toLocaleString('id-ID');

// Label field sistem untuk bagian "Generic Column Mapping" di modal Mapping Rules.
const JE_FIELD_LABELS: Record<string, string> = {
  je_number: 'JE Number', entry_date: 'Date', description: 'Description', source_type: 'Source Type',
  account_code: 'Account Code', account_name: 'Account Name', debit: 'Debit', credit: 'Credit', cost_center: 'Cost Center', is_adjustment: 'Is Adjustment (optional)', adjustment_category: 'Adjustment Category (optional)',
};
const JE_MAPPING_COLUMNS = Object.entries(HEADER_ALIASES).map(([key, accepted]) => ({
  field: JE_FIELD_LABELS[key] || key, accepted, required: JE_REQUIRED_COLUMNS.includes(key),
}));

// ── Gaya: disalin 1:1 dari SalesSourceData.tsx (monokrom abu + hitam, font Inter) ──
const ACTION_BTN_BASE = 'inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold shadow-sm transition-colors disabled:cursor-not-allowed disabled:opacity-50';
const ACTION_BTN_SECONDARY = `${ACTION_BTN_BASE} border border-neutral-300 bg-white text-neutral-800 hover:border-neutral-700 hover:bg-neutral-50`;
const PANEL_ICON_CHIP = 'flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-neutral-100 text-neutral-700 ring-1 ring-neutral-200';

const SOURCE_STATUS_STYLE: Record<string, { pill: string; dot: string }> = {
  Completed: { pill: 'bg-emerald-100 text-emerald-800 border-emerald-300', dot: 'bg-emerald-600' },
  Processing: { pill: 'bg-blue-100 text-blue-800 border-blue-300', dot: 'bg-blue-600' },
  'Needs Review': { pill: 'bg-amber-100 text-amber-900 border-amber-300', dot: 'bg-amber-600' },
  Failed: { pill: 'bg-red-100 text-red-800 border-red-300', dot: 'bg-red-600' },
};
const SOURCE_STATUS_FALLBACK = { pill: 'bg-neutral-100 text-neutral-600 border-neutral-300', dot: 'bg-neutral-400' };
const SOURCE_NUMERIC_COLS = ['Journals', 'Total Debit'];

const SourceStatusPill = ({ status }: { status: string }) => {
  const st = SOURCE_STATUS_STYLE[status] || SOURCE_STATUS_FALLBACK;
  return (
    <span className={`inline-flex items-center gap-1.5 text-[11px] px-2 py-0.5 rounded-full font-medium border ${st.pill}`}>
      <span className={`h-1.5 w-1.5 rounded-full ${st.dot}`} />{status}
    </span>
  );
};

/** Satu keterangan per file: apa yang masih harus dilakukan, bukan dua status dan persen keyakinan terpisah. */
function FileProgress({ f }: { f: BackendJeSourceFile }) {
  const n = (x: number) => x.toLocaleString('id-ID');
  if (f.status_ekstraksi === 'Failed') return <SourceStatusPill status="Failed" />;
  if (f.status_ekstraksi === 'Processing') return <SourceStatusPill status="Processing" />;
  const belum = f.rows_pending ?? 0;
  const pill = (cls: string, dot: string, teks: string) => <span className={`inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[11px] font-medium ${cls}`}><span className={`h-1.5 w-1.5 rounded-full ${dot}`} />{teks}</span>;
  return (
    <span className="inline-flex flex-wrap items-center gap-1.5">
      {belum > 0 ? pill('bg-blue-100 text-blue-800 border-blue-300', 'bg-blue-600', `${n(belum)} to create`)
        : f.rows_valid > 0 && pill('bg-emerald-100 text-emerald-800 border-emerald-300', 'bg-emerald-600', 'Journals created')}
      {(f.rows_invalid > 0 || f.rows_detected === 0) && pill('bg-amber-100 text-amber-900 border-amber-300', 'bg-amber-600', f.rows_invalid > 0 ? `${n(f.rows_invalid)} need review` : 'Not recognized')}
    </span>
  );
}

function SourcePanel({ title, leading, action, children }: {
  title: string; leading?: React.ReactNode; action?: React.ReactNode; children: React.ReactNode;
}) {
  return (
    <div className="relative flex flex-col overflow-hidden rounded-xl border border-neutral-300 bg-white shadow-sm">
      <span className="absolute inset-x-0 top-0 h-0.5 bg-neutral-800" />
      <div className="flex items-center justify-between gap-3 border-b border-neutral-300 bg-neutral-50 px-4 pb-3 pt-4">
        <div className="flex min-w-0 items-center gap-3">
          {leading}
          <h3 data-zafeb-type="card-title" className="truncate text-sm font-semibold text-neutral-900">{title}</h3>
        </div>
        {action}
      </div>
      <div className="flex flex-1 flex-col p-4">{children}</div>
    </div>
  );
}

const ROW_BTN = 'rounded-md border border-neutral-300 bg-white px-2.5 py-1 text-[11px] font-semibold text-neutral-800 hover:border-neutral-700 disabled:opacity-50';

function buildPageItems(current: number, total: number): (number | '…')[] {
  if (total <= 7) return Array.from({ length: total }, (_, i) => i + 1);
  const pages = new Set<number>([1, total, current - 1, current, current + 1]);
  if (current <= 3) { pages.add(2); pages.add(3); pages.add(4); }
  if (current >= total - 2) { pages.add(total - 1); pages.add(total - 2); pages.add(total - 3); }
  const sorted = Array.from(pages).filter(n => n >= 1 && n <= total).sort((a, b) => a - b);
  const items: (number | '…')[] = [];
  sorted.forEach((n, i) => {
    if (i > 0 && n - sorted[i - 1] > 1) items.push('…');
    items.push(n);
  });
  return items;
}

export default function SourceDataPage() {
  const { activeClientId } = useActiveClient();
  const { user } = useAuth();
  const { drafts } = useJeDrafts(user?.id ?? null);
  const entries = useMemo(() => drafts.map(mapJeDraftToUi), [drafts]);

  const { files: sourceFiles, loading, error, refresh } = useJeSourceFiles(activeClientId);
  const [currentPage, setCurrentPage] = useState(1);
  const [selectedFileId, setSelectedFileId] = useState<string | null>(null);
  const selectedFile: BackendJeSourceFile | null = sourceFiles.find(f => f.id === selectedFileId) ?? sourceFiles[0] ?? null;
  useEffect(() => {
    if (!selectedFileId && sourceFiles.length > 0) setSelectedFileId(sourceFiles[0].id);
    if (selectedFileId && !sourceFiles.some(f => f.id === selectedFileId)) setSelectedFileId(sourceFiles[0]?.id ?? null);
  }, [sourceFiles, selectedFileId]);
  // File yang baru selesai diupload langsung terpilih, supaya hasil bacaannya yang tampil.
  const terbaru = sourceFiles[0]?.id ?? null;
  const terbaruSebelumnya = useRef<string | null>(null);
  useEffect(() => {
    if (terbaru && terbaruSebelumnya.current && terbaru !== terbaruSebelumnya.current) { setSelectedFileId(terbaru); setCurrentPage(1); }
    terbaruSebelumnya.current = terbaru;
  }, [terbaru]);

  const [pageSize, setPageSize] = useState(10);
  useEffect(() => { setCurrentPage(1); }, [activeClientId]);
  const totalPages = Math.max(1, Math.ceil(sourceFiles.length / pageSize));
  const pageSafe = Math.min(currentPage, totalPages);
  const paginated = sourceFiles.slice((pageSafe - 1) * pageSize, pageSafe * pageSize);
  const goToPage = (p: number) => setCurrentPage(Math.min(Math.max(1, p), totalPages));

  const { rows: previewRows, loading: loadingRows } = useJeSourceRows(selectedFile?.id);
  const [previewPage, setPreviewPage] = useState(1);
  const [onlyProblems, setOnlyProblems] = useState(false);
  useEffect(() => { setPreviewPage(1); setOnlyProblems(false); }, [selectedFile?.id]);
  // Baris yang baru diputuskan langsung hilang dari daftar, tidak menunggu file besar dimuat ulang.
  const [diputuskan, setDiputuskan] = useState<ReadonlySet<string>>(new Set());
  useEffect(() => { setDiputuskan(new Set()); }, [previewRows]);
  const problemRows = useMemo(() => previewRows.filter(r => !r.is_valid && !r.draft_id && !jeRowLeftOut(r) && !diputuskan.has(r.id)), [previewRows, diputuskan]);
  const leftOutRows = useMemo(() => previewRows.filter(r => !r.draft_id && jeRowLeftOut(r)), [previewRows]);
  const monthRows = useMemo(() => problemRows.filter(jeRowMonthBlank), [problemRows]);
  const versionRows = useMemo(() => problemRows.filter(r => jeRowVersion(r) && !jeRowMonthBlank(r)), [problemRows]);
  // Bulan kosong tampil paling atas: hanya butuh keputusan, bukan perbaikan.
  const shownRows = useMemo(() => (onlyProblems ? [...monthRows, ...problemRows.filter(r => !monthRows.includes(r)), ...leftOutRows] : previewRows), [onlyProblems, monthRows, problemRows, leftOutRows, previewRows]);
  const bolehPutuskan = jeRoleLevel(user?.role) >= 3;
  const [reviewBusy, setReviewBusy] = useState(false);
  const putuskan = async (rows: BackendJeSourceRow[], action: 'include' | 'leave_out' | 'undo' | 'replace', reason?: string) => {
    if (!selectedFile || rows.length === 0) return;
    setReviewBusy(true);
    try {
      await reviewJeSourceRows(selectedFile.id, rows.map(r => r.id), action, reason);
      if (action !== 'undo') setDiputuskan(prev => new Set([...prev, ...rows.map(r => r.id)]));
      const teks = `${rows.length.toLocaleString('id-ID')} ${rows.length === 1 ? 'journal' : 'journals'}`;
      // Keputusan sekaligus banyak bisa dibatalkan langsung dari pemberitahuannya.
      if (!reason) toast.success(action === 'include' ? `${teks} will be created` : action === 'replace' ? `${teks} will replace the earlier version` : action === 'leave_out' ? `${teks} left out` : `${teks} back on the review list`,
        rows.length > 1 && action !== 'undo' ? { duration: 12000, action: { label: 'Undo', onClick: () => void putuskan(rows, 'undo') } } : undefined);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'The change could not be saved');
    } finally { setReviewBusy(false); }
  };
  const [membandingkan, setMembandingkan] = useState<BackendJeSourceRow | null>(null);
  // Jurnal bermasalah dibuka di form dengan isi dari file; setelah disimpan, jurnal aslinya di file tidak ikut dibuat lagi.
  const [fixing, setFixing] = useState<{ row: BackendJeSourceRow; entry: JeUiEntry; lines: JeUiLine[] } | null>(null);
  const bukaPerbaikan = async (row: BackendJeSourceRow) => {
    if (!selectedFile) return;
    setReviewBusy(true);
    try {
      const d = await getJeSourceRowDetail(selectedFile.id, row.id);
      setFixing({
        row,
        entry: { id: row.id, jeNumber: 'AUTO', date: d.tanggal || '', postingDate: '', period: '', description: d.description || '', sourceType: 'Manual', sourceReference: d.reference || '', totalDebit: row.debit_total, totalCredit: row.credit_total, currency: 'IDR', status: 'draft', createdBy: '', createdDate: '', lastUpdated: '', notes: d.notes || undefined, isAdjustment: d.is_adjustment, adjustmentCategory: d.adjustment_category || '', reversalOf: '' },
        lines: d.lines.map((l, i) => ({ id: String(i), accountCode: l.account_code || '', accountName: l.account_code ? l.account_name || '' : '', description: l.description || '', debit: Number(l.debit) || 0, credit: Number(l.credit) || 0, party: l.party, branch: l.branch, department: l.department, project: l.project, costCenter: l.cost_center || undefined })),
      });
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'The journal could not be opened');
    } finally { setReviewBusy(false); }
  };
  // File tanpa template: sheet mana yang dibaca, dan mana yang dilewati beserta alasannya.
  const rules = selectedFile?.mapping_rules as { format_type?: string; sheets?: JeSheetInfo[]; already_uploaded?: number; missing_in_file?: { count: number; journals: JeMissing[] }; twins?: { count: number; groups: JeTwin[] } } | null | undefined;
  const hilang = rules?.missing_in_file;
  const kembar = rules?.twins;
  const barisNomor = useMemo(() => new Map(previewRows.map(r => [r.je_number, r])), [previewRows]);
  const sheets = rules?.format_type === 'journal_workbook' ? rules.sheets ?? [] : null;
  const previewTotalPages = Math.max(1, Math.ceil(shownRows.length / PREVIEW_PAGE_SIZE));
  const previewPageSafe = Math.min(previewPage, previewTotalPages);
  const pagedPreviewRows = shownRows.slice((previewPageSafe - 1) * PREVIEW_PAGE_SIZE, previewPageSafe * PREVIEW_PAGE_SIZE);

  // Menu aksi "···" per baris file: delete raw staging only.
  const [menuFileId, setMenuFileId] = useState<string | null>(null);
  const [deletingFileId, setDeletingFileId] = useState<string | null>(null);
  const handleDeleteFile = async (f: BackendJeSourceFile) => {
    setMenuFileId(null);
    if (!window.confirm(`Delete file "${f.file_name}"?\n\nOnly raw, unpromoted data may be deleted. Files linked to journals or assets are protected; use the correction or reversal workflow.`)) return;
    setDeletingFileId(f.id);
    try {
      const hasil = await deleteJeSourceFile(f.id);
      toast.success('File deleted', {
        description: [f.file_name,
          hasil.assets_restored?.length ? `Restored: ${hasil.assets_restored.join(', ')}` : '',
          hasil.drafts_removed?.length ? `Draft assets removed: ${hasil.drafts_removed.join(', ')}` : '',
        ].filter(Boolean).join(' · '),
      });
      if (hasil.assets_kept?.length) {
        toast.warning('Some assets need a manual check', { description: `${hasil.assets_kept.join(', ')} were changed in Fixed Assets, so they were left as they are.`, duration: 30000 });
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to delete file');
    } finally {
      setDeletingFileId(null);
    }
  };

  const [isPromoting, setIsPromoting] = useState(false);
  const [promoteProgress, setPromoteProgress] = useState<{ done: number; total: number } | null>(null);
  // Semua baris valid file ini sudah jadi journal entry -> tabel preview diganti panel centang hijau (dan tombol
  // Create Journal disembunyikan). Dibaca dari draft_id di backend, jadi tetap tampil setelah refresh.
  // Sama dengan semuaSudahInvoice di Sales Source Data.
  const jumlahSudahJurnal = previewRows.filter(r => !!r.draft_id).length;
  const jumlahTidakValid = previewRows.filter(r => !r.is_valid && !jeRowLeftOut(r)).length;
  const semuaSudahJurnal = previewRows.length > 0 && jumlahSudahJurnal > 0 && previewRows.every(r => !!r.draft_id || !r.is_valid);
  // Pencocokan akun file -> Chart of Accounts (tahap 1): dihitung live untuk file yang dipilih, dan dihitung ulang
  // tiap data JE / COA berubah. Banner di panel File Preview muncul kalau ada akun yang belum cocok.
  const [coaCheck, setCoaCheck] = useState<JeCoaCheckResult | null>(null);
  const [showCoaMatch, setShowCoaMatch] = useState(false);
  const coaSyncRef = useRef('');
  const selectedFileKey = selectedFile?.id ?? null;
  const jumlahCatatanCoaLama = previewRows.filter(r => !r.draft_id && !r.is_valid && (r.validation_notes ?? '').includes('Account code not in COA')).length;
  const loadCoaCheck = useCallback(async () => {
    if (!selectedFileKey) { setCoaCheck(null); return; }
    try {
      const hasil = await getJeCoaCheck(selectedFileKey);
      setCoaCheck(hasil);
      // Akun sudah ditambah di halaman COA -> baris yang masih bertanda "tidak ada di COA" disinkronkan otomatis.
      const kunci = `${selectedFileKey}:${jumlahCatatanCoaLama}`;
      if (hasil.unmatched.length === 0 && jumlahCatatanCoaLama > 0 && coaSyncRef.current !== kunci) {
        coaSyncRef.current = kunci;
        await applyJeCoaMapping(selectedFileKey, []);
      }
    } catch {
      setCoaCheck(null);
    }
  }, [selectedFileKey, jumlahCatatanCoaLama]);
  useEffect(() => { loadCoaCheck(); }, [loadCoaCheck, previewRows]);
  useEffect(() => {
    window.addEventListener(COA_CHANGED_EVENT, loadCoaCheck);
    return () => window.removeEventListener(COA_CHANGED_EVENT, loadCoaCheck);
  }, [loadCoaCheck]);
  const coaBelumCocok = coaCheck && !coaCheck.coa_empty ? coaCheck.unmatched : [];

  // Pencocokan baris file -> Fixed Assets (tahap 2): baris yang menyentuh akun aset tetap (akun aset / akumulasi dari kategori
  // Fixed Assets) dan belum dihubungkan ke kartu aset. Entry yang masih punya baris belum cocok dilewati oleh Create Journal
  // (backend; kecuali assetCheck.match_required === false).
  const [assetCheck, setAssetCheck] = useState<JeAssetCheckResult | null>(null);
  const [showAssetMatch, setShowAssetMatch] = useState(false);
  const loadAssetCheck = useCallback(async () => {
    if (!selectedFileKey) { setAssetCheck(null); return; }
    try {
      setAssetCheck(await getJeAssetCheck(selectedFileKey));
    } catch {
      setAssetCheck(null);
    }
  }, [selectedFileKey]);
  useEffect(() => { loadAssetCheck(); }, [loadAssetCheck, previewRows]);
  useEffect(() => {
    window.addEventListener(COA_CHANGED_EVENT, loadAssetCheck);
    return () => window.removeEventListener(COA_CHANGED_EVENT, loadAssetCheck);
  }, [loadAssetCheck]);
  const asetBelumCocok = assetCheck && assetCheck.has_asset_accounts ? assetCheck.total_items : 0;

  const handleCreateJournal = async () => {
    if (!selectedFile) return;
    setIsPromoting(true);
    try {
      const hasil = await promoteJeSourceFileToJournals(selectedFile.id, (done, total) => setPromoteProgress({ done, total }));
      if (hasil.journals_created > 0) {
        toast.success('Journals created', { description: `${hasil.journals_created.toLocaleString('id-ID')} new journals. Approve them in the panel above.` });
      } else if ((hasil.skipped_asset_unmatched ?? 0) === 0) {
        toast.info('No new journals', {
          description: `${hasil.skipped_already_promoted} already created, ${hasil.skipped_invalid} invalid, ${hasil.skipped_number_conflict} JE number conflicts.`,
        });
      }
      if ((hasil.skipped_asset_unmatched ?? 0) > 0) {
        toast.warning(`${hasil.skipped_asset_unmatched} journal entr${hasil.skipped_asset_unmatched === 1 ? 'y was' : 'ies were'} not created`, {
          description: 'They still have fixed asset lines to match. Click Match Assets, then Create Journal again.', duration: 15000,
        });
        loadAssetCheck();
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to create journals');
    } finally {
      setPromoteProgress(null);
      setIsPromoting(false);
    }
  };

  // Create All Journals: jalankan promote untuk SEMUA file sumber company aktif sekali klik (sama dengan "Buat Semua
  // Invoice" di Sales). Endpoint promote aman diulang (baris yang sudah punya draft dilewati backend), jadi file yang
  // sudah beres tidak menimbulkan duplikat. Dijalankan berurutan (bukan paralel) supaya tidak membebani database &
  // no. JE tidak saling bentrok; progres tampil di tombol.
  const [bulkProgress, setBulkProgress] = useState<{ done: number; total: number } | null>(null);
  const isBulkPromoting = bulkProgress !== null;
  const handleCreateAllJournals = async () => {
    if (isBulkPromoting || isPromoting) return;
    const targets = sourceFiles.filter(f => (f.rows_pending ?? 0) > 0);
    if (targets.length === 0) {
      toast.info('No files to process');
      return;
    }
    let totalCreated = 0;
    let totalAlready = 0;
    let totalInvalid = 0;
    let totalConflict = 0;
    let totalAssetBlocked = 0;
    const failedFiles: string[] = [];
    setBulkProgress({ done: 0, total: targets.length });
    for (let i = 0; i < targets.length; i++) {
      const f = targets[i];
      try {
        const hasil = await promoteJeSourceFileToJournals(f.id, (done, total) => setPromoteProgress({ done, total }));
        totalCreated += hasil.journals_created ?? 0;
        totalAlready += hasil.skipped_already_promoted ?? 0;
        totalInvalid += hasil.skipped_invalid ?? 0;
        totalConflict += hasil.skipped_number_conflict ?? 0;
        totalAssetBlocked += hasil.skipped_asset_unmatched ?? 0;
      } catch (err) {
        failedFiles.push(`${f.file_name} (${err instanceof Error ? err.message : 'Failed to create journals'})`);
      }
      setBulkProgress({ done: i + 1, total: targets.length });
    }
    setBulkProgress(null);
    setPromoteProgress(null);

    if (totalCreated > 0) {
      toast.success('All journals created', {
        description: `${totalCreated.toLocaleString('id-ID')} new journals. Approve them in the panel above.`,
      });
    } else if (failedFiles.length === 0 && totalAssetBlocked === 0) {
      toast.info('No new journals', {
        description: `${totalAlready} already created, ${totalInvalid} invalid, ${totalConflict} JE number conflicts.`,
      });
    }
    if (totalAssetBlocked > 0) {
      toast.warning(`${totalAssetBlocked} journal entr${totalAssetBlocked === 1 ? 'y was' : 'ies were'} not created`, {
        description: 'They still have fixed asset lines to match. Open the file in Source Data, click Match Assets, then create again.', duration: 15000,
      });
    }
    if (failedFiles.length > 0) {
      toast.error(`${failedFiles.length} files failed to process`, {
        description: `${failedFiles.slice(0, 3).join('; ')}${failedFiles.length > 3 ? ' ...' : ''}`,
        duration: 20000,
      });
    }
  };

  const [showMapping, setShowMapping] = useState(false);
  const loadTemplates = useCallback(() => listJeImportTemplates(activeClientId ?? ''), [activeClientId]);

  const handleDownloadTemplate = async () => {
    const workbook = new ExcelJS.Workbook();
    const sheet = workbook.addWorksheet('Journal Entry Template');
    sheet.columns = [
      { header: 'JE Number', key: 'je', width: 18 },
      { header: 'Date', key: 'date', width: 12 },
      { header: 'Description', key: 'description', width: 30 },
      { header: 'Source Type', key: 'type', width: 14 },
      { header: 'Account Code', key: 'code', width: 14 },
      { header: 'Account Name', key: 'name', width: 24 },
      { header: 'Debit', key: 'debit', width: 14 },
      { header: 'Credit', key: 'credit', width: 14 },
      { header: 'Cost Center', key: 'cc', width: 14 },
    ];
    sheet.getRow(1).font = { bold: true };
    sheet.addRow({ je: 'JE-2026-09-0100', date: '2026-09-18', description: 'Capital injection', type: 'Manual', code: '1100', name: 'Cash', debit: 1000000, credit: 0, cc: '' });
    sheet.addRow({ je: 'JE-2026-09-0100', date: '2026-09-18', description: 'Capital injection', type: 'Manual', code: '3100', name: 'Owner Equity', debit: 0, credit: 1000000, cc: '' });
    const buffer = await workbook.xlsx.writeBuffer();
    downloadBlob(new Blob([buffer], { type: XLSX_MIME }), 'Journal_Entry_Template.xlsx');
    toast.success('Excel template downloaded');
  };

  const handleExport = async () => {
    const workbook = new ExcelJS.Workbook();
    const sheet = workbook.addWorksheet('Source Data');
    sheet.columns = [
      { header: 'Upload Date', key: 'uploaded', width: 18 },
      { header: 'Source File', key: 'file', width: 34 },
      { header: 'Type', key: 'type', width: 10 },
      { header: 'Period', key: 'period', width: 14 },
      { header: 'JE Detected', key: 'je', width: 12 },
      { header: 'Total Debit', key: 'debit', width: 18 },
      { header: 'Total Credit', key: 'credit', width: 18 },
      { header: 'Extraction Status', key: 'ext', width: 16 },
      { header: 'Mapping Status', key: 'map', width: 16 },
      { header: 'Confidence', key: 'conf', width: 12 },
      { header: 'Processed By', key: 'by', width: 18 },
    ];
    sheet.getRow(1).font = { bold: true };
    sourceFiles.forEach(f => sheet.addRow({
      uploaded: formatTanggalWaktu(f.uploaded_at), file: f.file_name, type: f.file_type || '-', period: f.period_label || '-',
      je: f.rows_detected, debit: f.debit_total, credit: f.credit_total, ext: f.status_ekstraksi, map: f.status_mapping,
      conf: f.confidence_score ?? 0, by: f.processed_by || '-',
    }));
    sheet.getColumn('debit').numFmt = '#,##0';
    sheet.getColumn('credit').numFmt = '#,##0';
    const buffer = await workbook.xlsx.writeBuffer();
    downloadBlob(new Blob([buffer], { type: XLSX_MIME }), `Journal_Entry_Source_Data_${new Date().toISOString().slice(0, 10)}.xlsx`);
    toast.success('Export successful', { description: `${sourceFiles.length} files downloaded as Excel.` });
  };

  const headers = ['Uploaded', 'File', 'Period', 'Journals', 'Total Debit', 'Status', 'Uploaded By', ''];

  return (
    <div>
      <JournalEntryTabs activeTab="source" />
      {showCoaMatch && selectedFile && (
        <CoaMatchModal file={selectedFile} onClose={() => setShowCoaMatch(false)} onChanged={() => { refresh(); loadCoaCheck(); }} />
      )}
      {membandingkan && selectedFile && (
        <VersionDecisionModal fileId={selectedFile.id} row={membandingkan} busy={reviewBusy} onClose={() => setMembandingkan(null)}
          onDecide={async aksi => { const r = membandingkan; await putuskan([r], aksi); setMembandingkan(null); }} />
      )}
      {fixing && user && (
        <NewJournalEntryModal
          key={fixing.row.id} clientId={user.id} createdByName={user.nama || user.username || 'System'} fromFile
          duplicate={{ entry: fixing.entry, lines: fixing.lines }}
          onCreated={no => putuskan([fixing.row], 'leave_out', `entered as ${no}`)}
          onClose={() => setFixing(null)}
        />
      )}
      {showAssetMatch && selectedFile && (
        <AssetMatchModal file={selectedFile} onClose={() => setShowAssetMatch(false)} onChanged={() => { refresh(); loadAssetCheck(); }} />
      )}
      {showMapping && (
        <MappingRulesModal
          onClose={() => setShowMapping(false)}
          loadTemplates={activeClientId ? loadTemplates : undefined}
          columns={JE_MAPPING_COLUMNS}
          columnsNote="Used when no import template matches the uploaded file: every sheet with a date, account, debit and credit column is read, and rows are grouped into balanced journals."
        />
      )}

      <div className={`${sourceFont.className} space-y-5`}>
        {error && <JeErrorBanner message={error} onRetry={refresh} />}

        <JeProgress
          entries={entries}
          onCreate={handleCreateAllJournals}
          creating={isBulkPromoting || isPromoting ? (promoteProgress ? `Creating ${promoteProgress.done.toLocaleString('id-ID')} of ${promoteProgress.total.toLocaleString('id-ID')}` : 'Creating…') : undefined}
        />

        {!loading && sourceFiles.length === 0 ? <JeEmptyState title="No files uploaded yet" /> : (<>
        {/* File Table */}
        <div className="card overflow-hidden">
          <div className="flex flex-wrap items-start justify-between gap-3 px-0 py-3 border-b border-border">
            <div>
            <h3 data-zafeb-type="section-title" className="text-2xl font-semibold tracking-tight text-neutral-900">Journal Source File List</h3>
            <p data-zafeb-type="section-description" className="text-sm text-neutral-500 mt-0.5">
              {loading
                ? 'Loading...'
                : sourceFiles.length === 0
                ? 'Showing 0 of 0 files'
                : `Showing ${(pageSafe - 1) * pageSize + 1} - ${Math.min(pageSafe * pageSize, sourceFiles.length)} of ${sourceFiles.length} files`}
            </p>
            </div>
            <div className="flex flex-wrap items-center justify-end gap-2">
              <button onClick={handleDownloadTemplate} className={`${ACTION_BTN_SECONDARY} ${GREEN}`}><Download size={13} /> Excel Template</button>
              <button onClick={() => setShowMapping(true)} className={ACTION_BTN_SECONDARY}><Settings size={13} /> Mapping Rules</button>
              <button onClick={handleExport} className={`${ACTION_BTN_SECONDARY} ${GREEN}`}><Download size={13} /> Export List</button>
            </div>
          </div>
          <div className={`overflow-x-auto scrollbar-thin ${menuFileId ? 'pb-12' : ''}`}>
            <table className="w-full min-w-[820px] select-text border-separate border-spacing-0">
              <thead>
                <tr className="bg-neutral-300">
                  {headers.map(h => (
                    <th key={h} className={`py-2 px-2 text-xs font-bold text-black whitespace-nowrap border-t border-b border-neutral-800 ${SOURCE_NUMERIC_COLS.includes(h) ? 'text-right' : 'text-left'}`}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {!loading && sourceFiles.length === 0 && (
                  <tr><td colSpan={headers.length} className="py-2 px-2 text-center text-xs text-muted-foreground"><span className="inline-flex items-center gap-1.5 rounded-full border border-transparent px-2 py-0.5 text-xs">No files uploaded yet.</span></td></tr>
                )}
                {paginated.map(f => (
                  <tr
                    key={f.id}
                    onClick={() => setSelectedFileId(f.id)}
                    className={`cursor-pointer [&>td]:shadow-[inset_0_-1px_0_#b4b4b4] [&:hover>td]:bg-neutral-200 text-xs ${selectedFile?.id === f.id ? '[&>td]:bg-neutral-100' : ''}`}
                  >
                    <td className="py-2 px-2 text-foreground whitespace-nowrap">{formatTanggalWaktu(f.uploaded_at)}</td>
                    <td className="w-full max-w-0 truncate py-2 px-2 font-semibold text-neutral-900" title={f.file_name}>{f.file_name}</td>
                    <td className="py-2 px-2 text-neutral-600 whitespace-nowrap">{f.period_label || '-'}</td>
                    <td className="py-2 px-2 text-right tabular-nums whitespace-nowrap">{f.rows_detected.toLocaleString('id-ID')}</td>
                    <td className="py-2 px-2 text-right tabular-nums whitespace-nowrap">
                      {formatIDR(f.debit_total)}
                      {Math.abs((f.debit_total || 0) - (f.credit_total || 0)) > 0.01 && <span className="block text-[11px] font-semibold text-red-700">Credit {formatIDR(f.credit_total)}</span>}
                    </td>
                    <td className="py-2 px-2 whitespace-nowrap"><FileProgress f={f} /></td>
                    <td className="py-2 px-2 text-foreground whitespace-nowrap">{f.processed_by || '-'}</td>
                    <td className="py-2 px-2">
                      <div className="relative" onClick={e => e.stopPropagation()}>
                        <button
                          onClick={() => setMenuFileId(menuFileId === f.id ? null : f.id)}
                          disabled={deletingFileId === f.id}
                          className="p-1 hover:bg-neutral-300 rounded transition-colors disabled:opacity-50"
                          aria-label="Actions"
                        >
                          <MoreHorizontal size={14} className="text-neutral-600" />
                        </button>
                        {menuFileId === f.id && (
                          <>
                            <div className="fixed inset-0 z-10" onClick={() => setMenuFileId(null)} />
                            <div className="absolute right-0 top-full mt-1 z-20 min-w-[140px] rounded-lg border border-border bg-card shadow-lg py-1">
                              <button onClick={() => handleDeleteFile(f)} className="w-full flex items-center gap-2 px-3 py-1.5 text-xs text-red-600 hover:bg-red-50 text-left">
                                <Trash2 size={12} /> Delete file
                              </button>
                            </div>
                          </>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="px-0 py-3 border-t border-border flex flex-wrap items-center justify-between gap-3 text-xs text-muted-foreground">
            <div className="flex items-center gap-3">
              <label className="flex items-center gap-2">
                <span>Rows per page</span>
                <ZafebSelect value={pageSize} onChange={ev => { setPageSize(Number(ev.target.value)); setCurrentPage(1); }} className="border border-border rounded-lg px-2 py-1.5 text-xs font-medium text-foreground bg-card focus:outline-none focus:ring-2 focus:ring-primary/30">
                  <option value={10}>10</option>
                  <option value={25}>25</option>
                  <option value={50}>50</option>
                </ZafebSelect>
              </label>
              <span className="hidden sm:inline text-slate-300">|</span>
              <span>
                <span className="font-semibold text-foreground">{sourceFiles.length === 0 ? 0 : (pageSafe - 1) * pageSize + 1}–{Math.min(pageSafe * pageSize, sourceFiles.length)}</span>{' '}
                of <span className="font-semibold text-foreground">{sourceFiles.length}</span> files
              </span>
            </div>
            <div className="flex items-center gap-1">
              <button onClick={() => goToPage(pageSafe - 1)} disabled={pageSafe <= 1} aria-label="Previous page" className="flex h-8 w-8 items-center justify-center rounded-lg border border-border bg-card text-slate-600 hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-40 disabled:hover:bg-card">
                <ChevronLeft size={15} />
              </button>
              {buildPageItems(pageSafe, totalPages).map((p, idx) =>
                p === '…' ? (
                  <span key={`gap-${idx}`} className="flex h-8 w-6 items-center justify-center text-slate-400">…</span>
                ) : (
                  <button key={p} onClick={() => goToPage(p)} aria-current={p === pageSafe ? 'page' : undefined} className={`h-8 min-w-[2rem] rounded-lg px-2 text-sm transition-colors ${p === pageSafe ? 'bg-blue-600 font-semibold text-white shadow-sm' : 'text-slate-600 hover:bg-slate-100'}`}>{p}</button>
                )
              )}
              <button onClick={() => goToPage(pageSafe + 1)} disabled={pageSafe >= totalPages} aria-label="Next page" className="flex h-8 w-8 items-center justify-center rounded-lg border border-border bg-card text-slate-600 hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-40 disabled:hover:bg-card">
                <ChevronRight size={15} />
              </button>
            </div>
          </div>
        </div>

        {/* Sheet COA dan TB di file yang sama: akun baru, saldo awal, pencocokan */}
        {selectedFile && sheets && (
          <WorkbookCheckPanel key={selectedFile.id} fileId={selectedFile.id} version={previewRows} canEdit={bolehPutuskan}
            onShowUndecided={problemRows.length > 0 ? () => { setOnlyProblems(true); setPreviewPage(1); document.getElementById('je-file-preview')?.scrollIntoView({ behavior: 'smooth', block: 'start' }); } : undefined} />
        )}

        {/* Bottom Section */}
        <div id="je-file-preview" className="grid grid-cols-1 items-start xl:grid-cols-3 gap-4 scroll-mt-4">
          {/* File Preview */}
          <SourcePanel
            title="File Preview"
            leading={<span className={PANEL_ICON_CHIP}><FileText size={17} /></span>}
            action={sourceFiles.length > 0 ? (
              <div className="flex shrink-0 items-center gap-2">
                {selectedFile && previewRows.length > 0 && !semuaSudahJurnal && (
                  <button
                    onClick={handleCreateJournal}
                    disabled={isPromoting || isBulkPromoting}
                    className="inline-flex shrink-0 items-center gap-1 rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white shadow-sm transition-colors hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-50"
                    title="Promote valid rows to official draft journals in the JE Transaction tab"
                  >
                    {isPromoting ? (promoteProgress ? `Creating ${promoteProgress.done.toLocaleString('id-ID')} of ${promoteProgress.total.toLocaleString('id-ID')}` : 'Processing...') : 'Create Journal'}
                  </button>
                )}
              </div>
            ) : undefined}
          >
            {selectedFile ? (
              <div className="mb-3 flex items-center gap-3 rounded-xl border border-neutral-200 bg-neutral-50 p-2.5">
                <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-blue-600 text-[11px] font-bold uppercase tracking-wider text-white">{(selectedFile.file_type || '?').slice(0, 3).toUpperCase()}</div>
                <div className="min-w-0">
                  <p className="truncate text-sm font-semibold text-neutral-900">{selectedFile.file_name}</p>
                  <p className="text-xs font-medium text-neutral-500">{selectedFile.rows_detected} journal entries · Uploaded {formatTanggalWaktu(selectedFile.uploaded_at)}</p>
                </div>
              </div>
            ) : (
              <p className="mb-3 text-xs text-neutral-500">No file selected.</p>
            )}
            {selectedFile && coaBelumCocok.length > 0 && (
              <div className="mb-3 flex items-start gap-2.5 rounded-xl border border-amber-300 bg-amber-50 p-3">
                <AlertTriangle size={16} className="mt-0.5 shrink-0 text-amber-700" />
                <div className="min-w-0 flex-1">
                  <p className="text-xs font-semibold text-amber-900">
                    {coaBelumCocok.length} account code{coaBelumCocok.length > 1 ? 's' : ''} not matched to the Chart of Accounts
                  </p>
                  <p className="mt-0.5 text-[11px] text-amber-800">
                    {coaCheck?.rows_affected} journal entr{coaCheck?.rows_affected === 1 ? 'y' : 'ies'} use{coaCheck?.rows_affected === 1 ? 's' : ''} {coaBelumCocok.slice(0, 4).map(u => u.code).join(', ')}{coaBelumCocok.length > 4 ? ` and ${coaBelumCocok.length - 4} more` : ''}.
                    They cannot be created as journals until the accounts are matched.
                  </p>
                </div>
                <button
                  onClick={() => setShowCoaMatch(true)}
                  className="shrink-0 rounded-lg border border-amber-700 bg-amber-600 px-3 py-1.5 text-xs font-semibold text-white shadow-sm transition-colors hover:bg-amber-700"
                >
                  Match Accounts
                </button>
              </div>
            )}
            {selectedFile && ((coaBelumCocok.length === 0 && (coaCheck?.applied?.length ?? 0) > 0)
              || (asetBelumCocok === 0 && ((assetCheck?.decisions?.length ?? 0) + (assetCheck?.linked_disposals?.length ?? 0)) > 0)) && (
              <div className="mb-3 flex flex-wrap gap-3 text-[11px] font-semibold text-blue-700">
                {coaBelumCocok.length === 0 && (coaCheck?.applied?.length ?? 0) > 0 && (
                  <button onClick={() => setShowCoaMatch(true)} className="underline">Review account mappings</button>
                )}
                {asetBelumCocok === 0 && ((assetCheck?.decisions?.length ?? 0) + (assetCheck?.linked_disposals?.length ?? 0)) > 0 && (
                  <button onClick={() => setShowAssetMatch(true)} className="underline">Review asset matching</button>
                )}
              </div>
            )}
            {selectedFile && asetBelumCocok > 0 && (
              <div className={`mb-3 flex items-start gap-2.5 rounded-xl border p-3 ${assetCheck?.match_required === false ? 'border-blue-300 bg-blue-50' : 'border-amber-300 bg-amber-50'}`}>
                <Layers size={16} className={`mt-0.5 shrink-0 ${assetCheck?.match_required === false ? 'text-blue-700' : 'text-amber-700'}`} />
                <div className="min-w-0 flex-1">
                  <p className={`text-xs font-semibold ${assetCheck?.match_required === false ? 'text-blue-900' : 'text-amber-900'}`}>
                    {asetBelumCocok} journal line{asetBelumCocok > 1 ? 's' : ''} touch fixed asset accounts
                  </p>
                  <p className={`mt-0.5 text-[11px] ${assetCheck?.match_required === false ? 'text-blue-800' : 'text-amber-800'}`}>
                    {assetCheck?.rows_affected} journal entr{assetCheck?.rows_affected === 1 ? 'y' : 'ies'}.{(assetCheck?.warning_count ?? 0) > 0 ? ` ${assetCheck?.warning_count} may duplicate journals already posted by Fixed Assets.` : ''} Link them to asset cards so the journal and the asset register stay in sync.
                    {assetCheck?.match_required === false
                      ? ' This does not block Create Journal.'
                      : ' These journal entries are skipped by Create Journal until every line is matched.'}
                  </p>
                </div>
                <button
                  onClick={() => setShowAssetMatch(true)}
                  className={`shrink-0 rounded-lg border px-3 py-1.5 text-xs font-semibold text-white shadow-sm transition-colors ${assetCheck?.match_required === false ? 'border-blue-700 bg-blue-600 hover:bg-blue-700' : 'border-amber-700 bg-amber-600 hover:bg-amber-700'}`}
                >
                  Match Assets
                </button>
              </div>
            )}
            {selectedFile && !loadingRows && previewRows.length === 0 && (
              <p className="py-6 text-center text-xs text-neutral-500">No data rows for this file yet.</p>
            )}
            {selectedFile && problemRows.length + leftOutRows.length > 0 && (
              <div className={`mb-3 rounded-xl border p-3 ${problemRows.length ? 'border-red-200 bg-red-50' : 'border-neutral-200 bg-neutral-50'}`}>
                <div className="flex items-center justify-between gap-3">
                <div className={`text-xs ${problemRows.length ? 'text-red-800' : 'text-neutral-700'}`}>
                  <p className="font-semibold">{problemRows.length
                    ? `${problemRows.length.toLocaleString('id-ID')} journal entr${problemRows.length === 1 ? 'y needs' : 'ies need'} your decision`
                    : `${leftOutRows.length.toLocaleString('id-ID')} journal entr${leftOutRows.length === 1 ? 'y was' : 'ies were'} left out`}</p>
                  {problemRows.length > 0 && <p className="mt-0.5">{monthRows.length > 0 ? `${monthRows.length.toLocaleString('id-ID')} with no month in the file. ` : ''}{versionRows.length > 0 ? `${versionRows.length.toLocaleString('id-ID')} changed since an earlier upload. ` : ''}They are not created until you decide.</p>}
                </div>
                <button
                  onClick={() => { setOnlyProblems(v => !v); setPreviewPage(1); }}
                  className={ACTION_BTN_SECONDARY}
                >
                  {onlyProblems ? 'Show all' : 'Show them'}
                </button>
                </div>
                {bolehPutuskan && (monthRows.length > 1 || versionRows.length > 1 || (problemRows.length === 0 && leftOutRows.length > 1)) && (
                  <div className={`mt-3 flex flex-wrap items-center gap-2 border-t pt-3 ${problemRows.length ? 'border-red-200' : 'border-neutral-200'}`}>
                    {monthRows.length > 1 ? (
                      <>
                        <span className="w-full text-xs font-medium text-neutral-800">All {monthRows.length.toLocaleString('id-ID')} with no month</span>
                        <button type="button" disabled={reviewBusy} onClick={() => putuskan(monthRows, 'include')} className={ROW_BTN}>Create all</button>
                        <button type="button" disabled={reviewBusy} onClick={() => putuskan(monthRows, 'leave_out')} className={ROW_BTN}>Leave out all</button>
                      </>
                    ) : versionRows.length <= 1 && (
                      <button type="button" disabled={reviewBusy} onClick={() => putuskan(leftOutRows, 'undo')} className={ROW_BTN}>Put all back</button>
                    )}
                    {versionRows.length > 1 && (
                      <>
                        <span className="w-full text-xs font-medium text-neutral-800">All {versionRows.length.toLocaleString('id-ID')} that changed</span>
                        <button type="button" disabled={reviewBusy} onClick={() => putuskan(versionRows, 'leave_out')} className={ROW_BTN}>Leave out all</button>
                      </>
                    )}
                  </div>
                )}
              </div>
            )}
            {selectedFile && hilang && hilang.count > 0 && (
              <details className="mb-3 rounded-xl border border-amber-300 bg-amber-50 p-3 text-xs text-amber-900">
                <summary className="cursor-pointer font-semibold">{hilang.count.toLocaleString('id-ID')} {hilang.count === 1 ? 'journal' : 'journals'} in the app not found in this file</summary>
                <p className="mt-1">This file repeats the same months, but these are gone or changed. Nothing was deleted. Check whether they should be corrected.</p>
                <ul className="mt-2 max-h-60 select-text divide-y divide-amber-200 overflow-y-auto border-t border-amber-200">
                  {hilang.journals.map(j => (
                    <li key={j.je_number} className="flex items-baseline justify-between gap-3 py-1.5">
                      <span className="min-w-0"><span className="font-semibold">{j.je_number}</span>, {j.date ? formatTanggalSingkat(j.date) : 'no date'}, {j.status}<span className="block truncate" title={j.description || ''}>{j.description || '-'}</span></span>
                      <span className="shrink-0 tabular-nums">{j.amount.toLocaleString('id-ID')}</span>
                    </li>
                  ))}
                </ul>
                {hilang.count > hilang.journals.length && <p className="mt-1">Showing the first {hilang.journals.length.toLocaleString('id-ID')}.</p>}
              </details>
            )}
            {selectedFile && kembar && kembar.count > 0 && (
              <details className="mb-3 rounded-xl border border-neutral-300 bg-neutral-50 p-3 text-xs text-neutral-700">
                <summary className="cursor-pointer font-semibold text-neutral-900">{kembar.count.toLocaleString('id-ID')} {kembar.count === 1 ? 'transaction appears' : 'transactions appear'} more than once</summary>
                <p className="mt-1">Same date, accounts, amount and description. They may have really happened twice, so they are created. Check them against the bank statement and leave out the extra ones.</p>
                <ul className="mt-2 max-h-72 select-text divide-y divide-neutral-200 overflow-y-auto border-t border-neutral-200">
                  {kembar.groups.map((g, i) => (
                    <li key={i} className="py-2">
                      <div className="flex items-baseline justify-between gap-3"><span className="min-w-0 font-semibold text-neutral-900">{g.description || '-'}</span><span className="shrink-0 tabular-nums text-neutral-900">{g.amount.toLocaleString('id-ID')}</span></div>
                      <p>{g.date ? formatTanggalSingkat(g.date) : 'no date'}, {g.journals.length + g.existing.length} times{g.existing.length > 0 ? `, already in the app: ${g.existing.join(', ')}` : ''}</p>
                      <div className="mt-1 flex flex-wrap gap-2">{g.journals.map((no, k) => {
                        const r = no ? barisNomor.get(no) : undefined;
                        const keluar = !!r && jeRowLeftOut(r), jadi = !r || !!r.draft_id;
                        return <span key={no ?? k} className="inline-flex items-center gap-1.5"><span className={keluar ? 'text-neutral-400 line-through' : ''}>{no}</span>
                          {bolehPutuskan && !jadi && <button type="button" disabled={reviewBusy} onClick={() => putuskan([r!], keluar ? 'undo' : 'leave_out')} className={ROW_BTN}>{keluar ? 'Put back' : 'Leave out'}</button>}</span>;
                      })}</div>
                    </li>
                  ))}
                </ul>
                {kembar.count > kembar.groups.length && <p className="mt-1">Showing the {kembar.groups.length.toLocaleString('id-ID')} largest.</p>}
              </details>
            )}
            {selectedFile && semuaSudahJurnal && !onlyProblems && (
              <div className="flex flex-col items-center justify-center gap-2 py-10 text-center">
                <span className="flex h-14 w-14 items-center justify-center rounded-full bg-emerald-100 text-emerald-600">
                  <CheckCircle size={32} />
                </span>
                <p className="text-sm font-semibold text-emerald-700">Journals already created</p>
                <p className="max-w-xs text-xs text-neutral-500">
                  {jumlahSudahJurnal} journal entries from this file are in Journal Preview until they are posted. They are also listed in JE Transaction.
                  {jumlahTidakValid > 0 ? ` ${jumlahTidakValid} still need your decision.` : ''}
                </p>
                <Link href="/transactions/journal-entry/preview" className="mt-2 inline-flex items-center gap-1.5 rounded-lg border border-blue-600 bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white shadow-sm hover:bg-blue-700">Open Journal Preview</Link>
              </div>
            )}
            {selectedFile && previewRows.length > 0 && (!semuaSudahJurnal || onlyProblems) && (
              <>
                {onlyProblems ? (
                  <ul className="select-text divide-y divide-neutral-300 border-y border-neutral-300 text-xs">
                    {pagedPreviewRows.map(r => (
                      <li key={r.id} className="py-2.5">
                        <div className="flex items-baseline justify-between gap-3">
                          <span className="line-clamp-2 font-semibold text-neutral-900" title={r.description || ''}>{r.description || '-'}</span>
                          <span className="shrink-0 tabular-nums text-neutral-900">{(r.debit_total || r.credit_total || 0).toLocaleString('id-ID')}</span>
                        </div>
                        <p className="mt-0.5 text-neutral-500">{r.je_number || 'No number'}, {r.tanggal ? formatTanggalSingkat(r.tanggal) : 'no date'}, {r.line_count} lines</p>
                        <p className={`mt-1 ${jeRowLeftOut(r) ? 'text-neutral-600' : 'text-red-700'}`}>{r.validation_notes || 'Invalid journal entry.'}</p>
                        {bolehPutuskan && (
                          <div className="mt-2 flex flex-wrap gap-2">
                            {jeRowLeftOut(r)
                              ? <button type="button" disabled={reviewBusy} onClick={() => putuskan([r], 'undo')} className={ROW_BTN}>Put back</button>
                              : <>
                                  {jeRowVersion(r)
                                    ? <button type="button" disabled={reviewBusy} onClick={() => setMembandingkan(r)} className={ROW_BTN}>Compare and decide</button>
                                    : jeRowMonthBlank(r) && <button type="button" disabled={reviewBusy} onClick={() => putuskan([r], 'include')} className={ROW_BTN}>Create it</button>}
                                  {!jeRowVersion(r) && !(r.validation_notes ?? '').includes('Account code not in COA') && <button type="button" disabled={reviewBusy} onClick={() => void bukaPerbaikan(r)} className={ROW_BTN}>Fix in form</button>}
                                  <button type="button" disabled={reviewBusy} onClick={() => putuskan([r], 'leave_out')} className={ROW_BTN}>Leave out</button>
                                </>}
                          </div>
                        )}
                      </li>
                    ))}
                  </ul>
                ) : (
                <div className="overflow-x-auto scrollbar-thin">
                  <table className="w-full select-text border-separate border-spacing-0 text-xs">
                    <thead>
                      <tr className="bg-neutral-300">
                        {['No', 'Date', 'JE Number', 'Description', 'Lines', 'Debit (IDR)', 'Credit (IDR)'].map(h => (
                          <th key={h} className={`whitespace-nowrap border-b border-t border-neutral-800 px-2 py-2 text-xs font-bold text-black ${['Debit (IDR)', 'Credit (IDR)', 'Lines'].includes(h) ? 'text-right' : 'text-left'}`}>{h}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {pagedPreviewRows.map(r => (
                        <tr key={r.id} className="[&>td]:shadow-[inset_0_-1px_0_#b4b4b4] [&:hover>td]:bg-neutral-200">
                          <td className="px-2 py-2 text-neutral-600">{r.row_no}</td>
                          <td className="whitespace-nowrap px-2 py-2">{r.tanggal ? formatTanggalSingkat(r.tanggal) : '-'}</td>
                          <td className="whitespace-nowrap px-2 py-2 font-medium text-blue-700">{r.je_number || '-'}</td>
                          <td className="max-w-[160px] truncate px-2 py-2 font-medium text-neutral-900" title={r.description || ''}>{r.description || '-'}</td>
                          <td className="px-2 py-2 text-right tabular-nums text-neutral-600">{r.line_count}</td>
                          <td className="px-2 py-2 text-right tabular-nums">{(r.debit_total || 0).toLocaleString('id-ID')}</td>
                          <td className="px-2 py-2 text-right font-semibold tabular-nums">{(r.credit_total || 0).toLocaleString('id-ID')}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                )}
                <div className="mt-auto flex items-center justify-between border-t border-neutral-200 pt-3 text-xs text-neutral-500">
                  <span>
                    <span className="font-semibold text-foreground">{(previewPageSafe - 1) * PREVIEW_PAGE_SIZE + 1}–{Math.min(previewPageSafe * PREVIEW_PAGE_SIZE, shownRows.length)}</span> of <span className="font-semibold text-foreground">{shownRows.length}</span>
                  </span>
                  <div className="flex items-center gap-1">
                    <button onClick={() => setPreviewPage(p => Math.max(1, p - 1))} disabled={previewPageSafe <= 1} className="flex h-7 w-7 items-center justify-center rounded-lg border border-border bg-card text-slate-600 hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-40 disabled:hover:bg-card">
                      <ChevronLeft size={14} />
                    </button>
                    <span className="min-w-[3.5rem] text-center font-semibold text-foreground">{previewPageSafe} / {previewTotalPages}</span>
                    <button onClick={() => setPreviewPage(p => Math.min(previewTotalPages, p + 1))} disabled={previewPageSafe >= previewTotalPages} className="flex h-7 w-7 items-center justify-center rounded-lg border border-border bg-card text-slate-600 hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-40 disabled:hover:bg-card">
                      <ChevronRight size={14} />
                    </button>
                  </div>
                </div>
              </>
            )}
          </SourcePanel>

          {/* AI Extraction Summary */}
          <SourcePanel title="What was read" leading={<span className={`${PANEL_ICON_CHIP} text-xs font-bold`}>AI</span>}>
            {!selectedFile ? (
              <p className="py-6 text-center text-xs text-neutral-500">Select or upload a file to see the summary.</p>
            ) : (
              <>
                {selectedFile.ai_model_version ? (
                  <p className="mb-3 text-xs text-neutral-600">
                    Model: <span className="ml-1 rounded-full border border-neutral-300 bg-neutral-100 px-2 py-0.5 font-semibold text-neutral-700">{selectedFile.ai_model_version}</span>
                  </p>
                ) : (
                  <p className="mb-3 text-xs text-neutral-500">{sheets ? 'Journals come from the GL and ADJ sheets only.' : 'No automatic extraction result for this file yet.'}</p>
                )}
                {(() => {
                  const totalRows = selectedFile.rows_detected || 0;
                  const validPct = totalRows > 0 ? Math.floor((selectedFile.rows_valid / totalRows) * 100) : 0;
                  const stats = [
                    { label: 'Total JE Detected', value: selectedFile.rows_detected, cls: 'text-neutral-900' },
                    { label: 'Valid JE', value: selectedFile.rows_valid, cls: 'text-neutral-900' },
                    { label: 'Invalid JE', value: selectedFile.rows_invalid, cls: selectedFile.rows_invalid > 0 ? 'text-red-600' : 'text-neutral-900' },
                  ];
                  const rows: [string, string][] = [
                    ['Potential Duplicates', String(selectedFile.duplicate_count)],
                    ['Total Debit', formatIDR(selectedFile.debit_total)],
                    ['Total Credit', formatIDR(selectedFile.credit_total)],
                    ['Difference', formatIDR(Math.abs((selectedFile.debit_total || 0) - (selectedFile.credit_total || 0)))],
                  ];
                  return (
                    <>
                      <div className="grid grid-cols-3 gap-2">
                        {stats.map(st => (
                          <div key={st.label} className="rounded-lg border border-neutral-200 bg-neutral-50 p-2.5">
                            <p className="truncate text-[10px] font-semibold uppercase leading-tight tracking-wide text-neutral-500" title={st.label}>{st.label}</p>
                            <p className={`mt-1.5 text-lg font-semibold leading-none tabular-nums tracking-tight ${st.cls}`}>{st.value.toLocaleString('id-ID')}</p>
                          </div>
                        ))}
                      </div>
                      <div className="mt-3">
                        <div className="h-1.5 w-full overflow-hidden rounded-full bg-neutral-200">
                          <div className="h-full rounded-full bg-blue-600" style={{ width: `${selectedFile.rows_valid > 0 ? Math.max(validPct, 3) : 0}%` }} />
                        </div>
                        <p className="mt-1 text-[11px] font-medium text-neutral-600">{validPct}% valid journal entries</p>
                      </div>
                      <div className="mt-3 divide-y divide-neutral-200 text-xs">
                        {rows.map(([k, v]) => (
                          <div key={k} className="flex items-center justify-between py-2">
                            <span className="text-neutral-500">{k}</span>
                            <span className="text-sm font-semibold tabular-nums text-neutral-900">{v}</span>
                          </div>
                        ))}
                      </div>
                    </>
                  );
                })()}
                {selectedFile.extraction_duration_ms != null && (
                  <div className="mt-auto border-t border-neutral-200 pt-3">
                    <p className="text-[11px] font-medium text-neutral-500">ℹ Extraction completed in {(selectedFile.extraction_duration_ms / 1000).toFixed(1)} seconds</p>
                  </div>
                )}
              </>
            )}
          </SourcePanel>

          {/* Data Quality Check */}
          <SourcePanel title="Data Quality Check" leading={<span className={PANEL_ICON_CHIP}><ShieldCheck size={17} /></span>}>
            {!selectedFile || previewRows.length === 0 ? (
              <p className="py-6 text-center text-xs text-neutral-500">No data rows to check yet.</p>
            ) : (
              (() => {
                // Jurnal yang sudah dikeluarkan pengguna tidak ikut dinilai.
                const dinilai = previewRows.filter(r => !jeRowLeftOut(r));
                const total = dinilai.length;
                const withDate = dinilai.filter(r => !!r.tanggal).length;
                const withNumber = dinilai.filter(r => !!r.je_number).length;
                const balanced = dinilai.filter(r => Math.abs((r.debit_total || 0) - (r.credit_total || 0)) < 0.005).length;
                const duplicates = dinilai.filter(r => r.is_duplicate_candidate).length;
                const invalid = dinilai.filter(r => !r.is_valid).length;
                const checks = [
                  { label: 'Valid date format', val: `${withDate} / ${total}`, ok: withDate === total },
                  { label: 'JE number found', val: `${withNumber} / ${total}`, ok: withNumber === total },
                  { label: 'Debit = Credit (balanced)', val: `${balanced} / ${total}`, ok: balanced === total },
                  { label: 'Duplicate data', val: String(duplicates), ok: duplicates === 0 },
                  { label: 'Entries to decide', val: String(invalid), ok: invalid === 0 },
                ];
                const okCount = checks.filter(c => c.ok).length;
                const okPct = Math.round((okCount / checks.length) * 100);
                return (
                  <>
                    <div className="mb-3">
                      <div className="flex items-end justify-between">
                        <p className="text-xs font-semibold text-neutral-600">Checks passed</p>
                        <p className="text-lg font-semibold leading-none tabular-nums tracking-tight text-neutral-900">{okCount}<span className="text-sm font-medium text-neutral-500"> / {checks.length}</span></p>
                      </div>
                      <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-neutral-200">
                        <div className={`h-full rounded-full ${okCount === checks.length ? 'bg-teal-600' : 'bg-red-500'}`} style={{ width: `${okCount > 0 ? Math.max(okPct, 3) : 0}%` }} />
                      </div>
                    </div>
                    <div className="divide-y divide-neutral-200 text-xs">
                      {checks.map(item => (
                        <div key={item.label} className={`flex items-center justify-between py-2 ${item.ok ? '' : 'rounded-lg bg-red-50 px-2'}`}>
                          <div className="flex items-center gap-2">
                            <span className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-full ${item.ok ? 'bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200' : 'bg-red-100 text-red-600'}`}>
                              {item.ok ? <CheckCircle size={12} /> : <AlertTriangle size={12} />}
                            </span>
                            <span className="text-neutral-600">{item.label}</span>
                          </div>
                          <span className={`text-sm font-semibold tabular-nums ${item.ok ? 'text-neutral-900' : 'text-red-600'}`}>{item.val}</span>
                        </div>
                      ))}
                    </div>
                  </>
                );
              })()
            )}
            {sheets ? (
            <div className="mt-3 border-t border-neutral-200 pt-3">
              <p className="mb-1 text-sm font-semibold text-neutral-900">Sheets in this file</p>
              <ul className="divide-y divide-neutral-200 text-xs">
                {sheets.filter(s => s.used || s.rows > 0).sort((a, b) => Number(b.used) - Number(a.used)).map(s => (
                  <li key={s.sheet} className="py-2">
                    <div className="flex items-center justify-between gap-3">
                      <span className={`truncate font-semibold ${s.used ? 'text-neutral-900' : 'text-neutral-500'}`} title={s.sheet}>{s.sheet}</span>
                      <span className={`shrink-0 tabular-nums ${s.used ? 'font-semibold text-neutral-900' : 'text-neutral-500'}`}>{s.used ? `${s.journals.toLocaleString('id-ID')} journals` : 'Left out'}</span>
                    </div>
                    <p className="mt-0.5 text-[11px] text-neutral-500">
                      {s.used ? `${s.rows.toLocaleString('id-ID')} rows, ${formatIDR(s.debit)}` : ''}{s.used && s.reason ? '. ' : ''}{s.reason}
                    </p>
                  </li>
                ))}
              </ul>
              {sheets.some(s => !s.used && !s.rows) && (
                <p className="mt-2 text-[11px] text-neutral-500">{sheets.filter(s => !s.used && !s.rows).length} other sheets are reports, lists or hidden, so they do not become journals.</p>
              )}
              {(rules?.already_uploaded ?? 0) > 0 && (
                <p className="mt-2 text-[11px] text-neutral-500">{rules!.already_uploaded!.toLocaleString('id-ID')} journals were already uploaded before and were skipped.</p>
              )}
            </div>
            ) : (
            <div className="mt-3 border-t border-neutral-200 pt-3">
              <p className="mb-2 text-sm font-semibold text-neutral-900">Detected Fields</p>
              {(() => {
                const rules = selectedFile?.mapping_rules as Record<string, unknown> | null | undefined;
                const mapping = (rules && typeof rules.field_mapping === 'object' && rules.field_mapping ? rules.field_mapping : rules) as Record<string, unknown> | null | undefined;
                const detected = mapping ? Object.keys(JE_FIELD_LABELS).filter(k => !!mapping[k]) : [];
                if (detected.length === 0) {
                  return <p className="text-[11px] text-neutral-500">No field mapping saved for this file yet -- use the "Mapping Rules" button above.</p>;
                }
                return (
                  <div className="flex flex-wrap gap-1.5">
                    {detected.map(k => (
                      <span key={k} className="flex items-center gap-1 rounded-full border border-neutral-300 bg-neutral-100 px-2.5 py-1 text-[11px] font-medium text-neutral-700">
                        <CheckCircle size={10} /> {JE_FIELD_LABELS[k]}
                      </span>
                    ))}
                  </div>
                );
              })()}
            </div>
            )}
          </SourcePanel>
        </div>
        </>)}
      </div>
    </div>
  );
}
