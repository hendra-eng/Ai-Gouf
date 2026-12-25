// Ambil data asli untuk workbook Financial Statement (halaman Reports).
//
// Sumber = Journal Preview, SEMUA status (draft / pending / approved / posted), bukan hanya posted:
//   COA : GET /api/v1/management/coa/client/{id}
//   GL  : GET /api/v1/reports/general-ledger   (backend sudah memasukkan semua status; tiap baris membawa `status`)
//   TB  : GET /api/v1/reports/trial-balance    (status_filter=all; per akun ada unposted_lines)
// Periode = 1 Januari tahun terpilih s.d. akhir bulan terpilih.

import { fetchClientCoa, type CoaAccount } from './coaStore';
import { fetchGeneralLedger, type GeneralLedger } from './generalLedgerStore';
import { fetchTrialBalance, type TrialBalance } from './trialBalanceStore';
import { fetchAdjustment, type AdjustmentReport } from './adjustmentStore';
import type { CoaRow, CoaSummary } from './reportsCoaSheet';
import type { GlCell } from './reportsGlSheet';
import type { AdjCell } from './reportsAdjSheet';
import type { JournalCell } from './reportsJournalSheet';
import { accountStatus, statusLabel, tbAccountIndex } from './reportsStatus';
import { partyForLine, type ReportsAiResult } from './reportsAiFill';
import { extrasForLine, kodeDariUraian, pihakDariUraian, bersihkanKeterangan, GL_COL_BANK, GL_COL_PAYMENT, GL_COL_ORDER, GL_COL_REFUND, GL_COL_ROOM, type GlExtra } from './reportsGlExtract';

export interface ReportsSourceData {
  coa: CoaAccount[];
  gl: GeneralLedger;
  tb: TrialBalance;
  /** Jurnal penyesuaian (semua status). */
  adj: AdjustmentReport;
}

export interface ReportsSourceQuery {
  managementClientId: string | null;
  year: number;
  endMonth: number;
  /** Opsional (YYYY-MM-DD). Diisi hanya oleh download GL satu sheet agar isi file sama dengan filter di layar. Kosong = 1 Januari s.d. akhir bulan. */
  startDate?: string;
  endDate?: string;
  /** Status jurnal untuk Trial Balance. Kosong = semua (workbook Reports menandai yang belum posted). */
  statusFilter?: 'all' | 'posted';
}

const pad2 = (n: number) => String(n).padStart(2, '0');

export async function fetchReportsSourceData(q: ReportsSourceQuery): Promise<ReportsSourceData> {
  if (!q.managementClientId) throw new Error('Pilih company terlebih dahulu sebelum download Excel.');
  const clientId = q.managementClientId;
  const lastDay = new Date(q.year, q.endMonth, 0).getDate();
  const [coa, gl, tb, adj] = await Promise.all([
    fetchClientCoa(clientId),
    fetchGeneralLedger({
      managementClientId: clientId,
      startDate: q.startDate ?? `${q.year}-01-01`,
      endDate: q.endDate ?? `${q.year}-${pad2(q.endMonth)}-${pad2(lastDay)}`,
      include: 'with_activity',
    }),
    fetchTrialBalance({ managementClientId: clientId, year: q.year, endMonth: q.endMonth, include: 'all', statusFilter: q.statusFilter ?? 'all' }),
    fetchAdjustment({ managementClientId: clientId, year: q.year, endMonth: q.endMonth, statusFilter: 'all' }),
  ]);
  return { coa, gl, tb, adj };
}

const asCode = (s: string): number | string => (/^\d+$/.test(s) ? Number(s) : s);

/**
 * Peta kode internal (acc_no, kunci di GL/TB/ADJ) -> kode tampilan (source_acc_no, kalau kosong acc_no).
 * Sheet COA memakai kode tampilan di kolom A, jadi GL/ADJ/TB/BS/PNL CF harus memakai kode yang sama
 * supaya XLOOKUP/SUMIFS antar sheet cocok. Kode yang tidak dikenal dikembalikan apa adanya.
 */
export function displayCodeFn(coa: CoaAccount[] | undefined): (code: string) => string {
  const m = new Map<string, string>();
  for (const a of coa ?? []) m.set(String(a.acc_no), String(a.source_acc_no || a.acc_no));
  return code => m.get(String(code)) ?? code;
}

/** Nama kepala/judul kelompok akun (ASSETS, LIABILITIES, ...): Category-nya memang boleh kosong, jadi tidak ditandai. */
const COA_HEADER_NAME_RE = /^(assets?|liabilit(y|ies)|equit(y|ies)|revenues?|expenses?|cost of sales|other income|other expenses?)$/i;

/** Akun yang Category-nya dipakai Neraca dan Arus Kas (aset tetap, kas/bank, utang jangka panjang). */
const FS_CLASSIFICATIONS = new Set(['ASSET', 'LIABILITY']);

export interface MissingCategory {
  /** Indeks baris di `rows` (bukan nomor baris Excel). */
  idx: number;
  /** true = akun aset/liabilitas: Category kosong bisa menggeser pemisahan di Neraca / Arus Kas. */
  impactsFs: boolean;
}

/**
 * Baris sheet COA + status per akun (dari TB: posted / belum posted / tidak ada transaksi).
 * Category SELALU apa adanya dari COA klien (account_sub). Category tidak diisi AI maupun tebakan pola: Neraca dan Arus Kas
 * membacanya dari COA yang sama, jadi sheet COA dan laporan harus konsisten. Akun aktif yang Category-nya kosong dikembalikan
 * di `missingCategory` supaya diberi penanda dan diisi di Chart of Accounts.
 */
export function coaSheetRows(data: ReportsSourceData): { rows: CoaRow[]; statuses: string[]; missingCategory: MissingCategory[]; summary: CoaSummary } {
  const tb = tbAccountIndex(data.tb);
  const rows: CoaRow[] = [];
  const statuses: string[] = [];
  const missingCategory: MissingCategory[] = [];
  for (const a of data.coa) {
    const shown = a.source_acc_no || a.acc_no; // kode yang ditampilkan di aplikasi
    // Asumsi pemetaan: Account Type <- account_classification, Category <- account_sub.
    const category = a.account_sub;
    if (!(category ?? '').trim() && a.is_active && !COA_HEADER_NAME_RE.test((a.account_name ?? '').trim())) {
      missingCategory.push({ idx: rows.length, impactsFs: FS_CLASSIFICATIONS.has((a.account_classification ?? '').toUpperCase()) });
    }
    rows.push([asCode(shown), a.account_name, a.account_classification, category, true, false]);
    statuses.push(accountStatus(tb.get(shown) ?? tb.get(a.acc_no)));
  }
  // Ringkasan untuk blok di kanan sheet COA (jumlah akun, aktif, Category kosong, Account No ganda).
  const codeCount = new Map<string, number>();
  for (const r of rows) if (r) codeCount.set(String(r[0]), (codeCount.get(String(r[0])) ?? 0) + 1);
  const active = data.coa.filter(a => a.is_active).length;
  const summary: CoaSummary = {
    total: rows.length,
    active,
    inactive: rows.length - active,
    missingCategory: missingCategory.length,
    missingCategoryFs: missingCategory.filter(m => m.impactsFs).length,
    duplicateCodes: [...codeCount.values()].filter(n => n > 1).length,
  };
  return { rows, statuses, missingCategory, summary };
}

/** Baris sheet GL (kolom A-O) + status tiap baris jurnal (nilai asli dari backend). */
export function glSheetRows(
  data: ReportsSourceData, ai?: ReportsAiResult,
  /** Bulan awal periode (1-12). > 1: baris sebelum bulan itu tetap ada (dipakai rumus SUMIFS sheet TB) tapi disembunyikan, dan Opening Balance = saldo sebelum bulan itu. */
  fromMonth = 1,
): { rows: GlCell[][]; statuses: string[]; autoParty: number[]; extras: GlExtra[]; names: string[]; hidden: number[] } {
  const rows: GlCell[][] = [];
  const statuses: string[] = [];
  const names: string[] = []; // nama akun per baris (dipakai file 1 sheet GL, yang tidak punya sheet COA untuk XLOOKUP)
  const autoParty: number[] = []; // indeks baris yang kolom Supplier/Customer-nya diisi otomatis
  const hidden: number[] = []; // indeks baris sebelum bulan awal periode (disembunyikan di Excel)
  const extras: GlExtra[] = []; // sel tambahan hasil ekstraksi (Bank, Payment ID, Order ID, Refund, No Kamar)
  let no = 1000;
  const shownCode = displayCodeFn(data.coa);
  const round2 = (n: number) => Math.round(n * 100) / 100;
  // Saldo bertanda (debit - kredit) -> [angka absolut, "Dr" | "Cr"]. Saldo nol: tanpa Dr/Cr (sama seperti layar General Ledger).
  const balanceCells = (bal: number): [number, string | null] =>
    Math.abs(bal) < 0.005 ? [0, null] : [Math.abs(bal), bal > 0 ? 'Dr' : 'Cr'];

  // Bank per nomor jurnal: baris lawan (biaya, piutang, utang pajak, dst) ikut diberi bank dari baris bank di jurnal yang sama,
  // supaya filter Bank di Excel menampilkan satu jurnal utuh. Jurnal yang memuat lebih dari satu bank = ambigu (null) -> baris lawan dibiarkan kosong.
  const bankByJournal = new Map<string, string | null>();
  for (const acc of data.gl.accounts) {
    const bank = extrasForLine(0, acc.account_name, '').find(x => x.col === GL_COL_BANK)?.value;
    if (!bank) continue;
    for (const l of acc.lines) {
      if (!l.number) continue;
      const prev = bankByJournal.get(l.number);
      bankByJournal.set(l.number, prev === undefined || prev === bank ? bank : null);
    }
  }

  // Nama pihak per nomor jurnal Cash & Bank: baris lawan (biaya, pajak, dst) yang namanya kosong ikut memakai nama di jurnal yang sama.
  // Hanya bila jurnal itu memuat tepat SATU nama; lebih dari satu = ambigu, baris dibiarkan kosong.
  const partyByJournal = new Map<string, string | null>();
  for (const acc of data.gl.accounts) {
    for (const l of acc.lines) {
      if (!l.number || l.source !== 'Cash & Bank') continue;
      const nama = ((l.party ?? '').trim() || pihakDariUraian(l.description) || partyForLine(ai, l.party, l.description).value || '').trim();
      if (!nama) continue;
      const prev = partyByJournal.get(l.number);
      partyByJournal.set(l.number, prev === undefined || prev === nama ? nama : null);
    }
  }

  // Payment ID per nomor jurnal Cash & Bank: kode di uraian baris bank dipakai juga oleh baris lawan (biaya, pajak, dst) di jurnal yang sama.
  // Hanya bila jurnal itu tidak punya Payment ID dari sistem dan memuat tepat SATU kode.
  const kodeByJournal = new Map<string, string | null>();
  for (const acc of data.gl.accounts) {
    for (const l of acc.lines) {
      if (!l.number || l.source !== 'Cash & Bank' || (l.payment_id ?? '').trim()) continue;
      const kode = kodeDariUraian(l.description);
      if (!kode) continue;
      const prev = kodeByJournal.get(l.number);
      kodeByJournal.set(l.number, prev === undefined || prev === kode ? kode : null);
    }
  }

  // Urutan baris = per akun (sama dengan layar), di dalam akun urut tanggal lalu nomor jurnal (sudah diurutkan backend),
  // supaya Balance bisa dibaca sebagai saldo berjalan: saldo sebelumnya + Debit - Kredit = saldo baris ini.
  // Rumus SUMIFS di sheet TB hanya melihat kolom B/E/I/J, jadi urutan baris tidak memengaruhi TB.
  for (const acc of data.gl.accounts) {
    const code = asCode(shownCode(acc.account_code));
    let run = acc.opening_balance || 0;

    // Periode mulai setelah Januari: Opening Balance yang tampil = saldo tepat sebelum bulan awal (baris bulan sebelumnya disembunyikan).
    let shownOpen = run;
    if (fromMonth > 1) {
      for (const l of acc.lines) {
        if (Number(l.date.slice(5, 7)) >= fromMonth) break; // baris sudah urut tanggal
        if (l.year_reset) shownOpen = 0;
        shownOpen = round2(shownOpen + (l.debit || 0) - (l.credit || 0));
      }
    }

    // Baris Opening Balance supaya saldo baris pertama bisa ditelusuri. Bulan (E) sengaja kosong: tidak ikut SUMIFS TB.
    if (Math.abs(shownOpen) >= 0.005) {
      no += 1;
      const [bal, dc] = balanceCells(shownOpen);
      // Kolom Bank ikut diisi (akun bank) supaya filter Bank di Excel tidak membuang baris saldo awal.
      extras.push(...extrasForLine(rows.length, acc.account_name, ''));
      rows.push([no, code, null, null, null, '', 'Opening Balance', '', null, null, bal, dc, 'Opening Balance', null, null, null]);
      statuses.push('');
      names.push(acc.account_name);
    }

    for (const l of acc.lines) {
      // Akun laba rugi yang melewati pergantian tahun: saldo mulai lagi dari 0 (sama dengan backend).
      if (l.year_reset) run = 0;
      // Jurnal penyesuaian (is_adjustment) = Journal Entry biasa: ikut di GL seperti transaksi lain (tidak ada sheet / kolom ADJ lagi).
      no += 1;
      run = round2(run + (l.debit || 0) - (l.credit || 0));
      const [bal, dc] = balanceCells(run);
      // Pihak: nilai asli sistem -> nama yang tertulis di uraian rekening koran -> hasil AI/pola data. Sisipan "[Auto rule: ...]" tidak ikut ke Excel.
      const ket = bersihkanKeterangan(l.description);
      const dariUraian = (l.party ?? '').trim() ? null : pihakDariUraian(l.description);
      const party = dariUraian ? { value: dariUraian, auto: true } : partyForLine(ai, l.party, l.description); // l.description asli: tanda tangan teks harus sama dengan yang dipakai pengumpul AI
      if (!party.value.trim() && l.source === 'Cash & Bank') {
        const jp = partyByJournal.get(l.number);
        if (jp) { party.value = jp; party.auto = true; }
      }
      if (party.auto) autoParty.push(rows.length);
      const ex = extrasForLine(rows.length, acc.account_name, l.description);
      if (!ex.some(x => x.col === GL_COL_BANK)) {
        const jb = bankByJournal.get(l.number);
        if (jb) ex.push({ idx: rows.length, col: GL_COL_BANK, value: jb });
      }
      // Data sistem (Cash & Bank / Purchase): menimpa hasil ekstraksi teks pada kolom yang sama.
      const sys: [number, string | undefined][] = [
        [GL_COL_PAYMENT, l.payment_id], [GL_COL_ORDER, l.order_id], [GL_COL_REFUND, l.refund], [GL_COL_ROOM, l.recon_no],
      ];
      for (const [col, v] of sys) {
        const val = (v ?? '').trim();
        if (!val) continue;
        const at = ex.findIndex(x => x.col === col);
        if (at >= 0) ex.splice(at, 1);
        ex.push({ idx: rows.length, col, value: val, sys: true });
      }
      // Baris Cash & Bank tanpa Payment ID (referensi bank kosong, mis. Mandiri): pakai kode yang tertulis di uraian (tanpa `sys` = kuning, direview).
      if (l.source === 'Cash & Bank' && !ex.some(x => x.col === GL_COL_PAYMENT)) {
        const kode = kodeDariUraian(l.description) ?? kodeByJournal.get(l.number) ?? null;
        if (kode) ex.push({ idx: rows.length, col: GL_COL_PAYMENT, value: kode });
      }
      extras.push(...ex);
      if (Number(l.date.slice(5, 7)) < fromMonth) hidden.push(rows.length);
      rows.push([
        no, code, null, l.date, Number(l.date.slice(5, 7)), l.number, ket, party.value,
        l.debit, l.credit, bal, dc, l.source, null, null, null,
      ]);
      statuses.push(statusLabel(l.status));
      names.push(acc.account_name);
    }
  }
  return { rows, statuses, autoParty, extras, names, hidden };
}

/** Baris sheet ADJ (kolom A-O) + status tiap jurnal penyesuaian (nilai asli dari backend). Satu baris per baris jurnal. */
export function adjSheetRows(data: ReportsSourceData, fromMonth = 1): { rows: AdjCell[][]; statuses: string[]; names: string[]; hidden: number[] } {
  const rows: AdjCell[][] = [];
  const statuses: string[] = [];
  const names: string[] = []; // nama akun per baris (dipakai file 1 sheet ADJ, tanpa sheet COA)
  const hidden: number[] = []; // baris sebelum bulan awal periode: tetap ada untuk rumus TB, disembunyikan di Excel
  let no = 0;
  const shownCode = displayCodeFn(data.coa);
  for (const e of data.adj.entries) {
    for (const l of e.lines) {
      no += 1;
      if (Number(e.date.slice(5, 7)) < fromMonth) hidden.push(rows.length);
      rows.push([
        no, asCode(shownCode(l.account_code)), null, '', Number(e.date.slice(5, 7)), e.date, l.description || e.description, '',
        l.debit, l.kredit, null, e.number, '', '', 'Adjustment',
      ]);
      statuses.push(statusLabel(e.status));
      names.push(l.account_name);
    }
  }
  return { rows, statuses, names, hidden };
}

/**
 * Baris sheet JR (Journal Report) + status tiap jurnal. Sumber = data General Ledger yang sama dengan halaman Journal Report:
 * baris GL per akun dikelompokkan ulang per nomor jurnal (urut tanggal lalu nomor), lalu ditulis satu baris per baris jurnal.
 */
export function journalSheetRows(data: ReportsSourceData): { rows: JournalCell[][]; statuses: string[] } {
  interface J { date: string; number: string; source: string; status?: string; isAdj: boolean; description: string; lines: { code: string; name: string; description: string; debit: number; credit: number }[] }
  const map = new Map<string, J>();
  let orphan = 0;
  for (const a of data.gl.accounts) {
    for (const l of a.lines) {
      const key = l.number ? `${l.source}|${l.number}` : `__no_number_${orphan++}`; // tanpa nomor jurnal = jurnal sendiri
      let j = map.get(key);
      if (!j) {
        j = { date: l.date, number: l.number ?? '', source: l.source, status: l.status, isAdj: !!l.is_adjustment, description: l.description || '', lines: [] };
        map.set(key, j);
      }
      if (!j.description && l.description) j.description = l.description;
      j.lines.push({ code: a.account_code, name: a.account_name, description: l.description || '', debit: l.debit || 0, credit: l.credit || 0 });
    }
  }
  const shownCode = displayCodeFn(data.coa);
  const rows: JournalCell[][] = [];
  const statuses: string[] = [];
  const journals = Array.from(map.values()).sort((x, y) => x.date.localeCompare(y.date) || x.number.localeCompare(y.number));
  for (const j of journals) {
    for (const l of j.lines) {
      rows.push([
        j.date, j.number || '-', j.source, j.isAdj ? 'Adjustment' : 'Journal',
        shownCode(l.code), l.name, l.description || j.description,
        l.debit || null, l.credit || null,
      ] as JournalCell[]);
      statuses.push(statusLabel(j.status));
    }
  }
  return { rows, statuses };
}
