// Download "Financial Statement" workbook dari halaman Reports (src/app/reports).
//
// File lengkap = 5 sheet (ADJ tidak ikut; hanya ada di download dari halaman Adjustment). Semua sheet terisi data asli dari aplikasi: COA (reportsCoaSheet.ts), GL (reportsGlSheet.ts),
// ADJ (reportsAdjSheet.ts), TB (reportsTbSheet.ts), BS dan PNL CF (reportsStatementSheets.ts).
// Template dasar ADJ/TB/BS/PNL CF dari reportsSheetSpec.ts + reportsSheets/*.json. Urutan & nama sheet mengikuti
// workbook acuan (PT_BIT_WS_Financial_Statement); urutan penting karena BS dan PNL CF membaca layout TB (ctx.tbLayout).

import type { Worksheet } from 'exceljs';
import type { CoaSummary } from './reportsCoaSheet';
import { fillCoaSheet, markMissingCategory, writeCoaSummary, FIRST_DATA_ROW as COA_FIRST_DATA_ROW } from './reportsCoaSheet';
import { fillGlSheet, glSectionTitle, FIRST_DATA_ROW as GL_FIRST_DATA_ROW } from './reportsGlSheet';
import { styleGlSheet } from './reportsGlStyle';
import { formatGlExportTable } from './glExcelLayout';
import { styleReportSheet, type ReportStyleOptions } from './reportsSheetStyle';
import { fillAdjSheet, styleAdjTotalRows } from './reportsAdjSheet';
import { simplifyReportSheet } from './reportsSimpleStyle';
import { fillJournalSheet } from './reportsJournalSheet';
import { fetchReportsSourceData, coaSheetRows, glSheetRows, adjSheetRows, journalSheetRows, displayCodeFn, type ReportsSourceData } from './reportsData';
import { addStatusColumn } from './reportsStatus';
import { describeAiResult, markAiCell, REPORTS_AI_ENABLED, runReportsAiFill, type AiProgress, type ReportsAiResult } from './reportsAiFill';
import { colLetter, fillTbSheet, relabelTbHeaders, type TbSheetResult, type TbStandaloneValues } from './reportsTbSheet';
import { fillBsSheet, fillPnlSheet } from './reportsStatementSheets';
import { applySheetSpec, keepSpecColumnsUpTo, dropSpecCells, dropSpecRows, normalizeSpecCf, permuteSpecColumns, shiftSpecColumns, shiftSpecRows, type SheetSpec } from './reportsSheetSpec';
import {
  boxBorders, HEADER_FILL_ARGB, normalizeFonts, polishHeaderRows, TITLE_BLOCK_ROWS, unfreezeTopRows, writeTitleBlock,
  type SheetTitle,
} from './reportsFormat';

export interface ReportSheetDef {
  /** Nama tab di Excel (maks 31 karakter, sama dengan workbook acuan). */
  name: string;
  /** Report di aplikasi yang jadi sumber isi sheet ini (info saja, untuk tahap isi data). */
  source: string;
  /** Nomor baris header yang dirapikan (lebar kolom, rata tengah, wrap). */
  headerRows: number[];
  /** Kolom terakhir tabel utama (nomor 1-based). Dipakai untuk merapikan sel header kosong di dalam tabel; isi di kanannya tetap dibawa. */
  lastCol: number;
  /** Blok judul di atas sheet: nama PT, judul, periode, dan deskripsi (bahasa Indonesia). */
  title: SheetTitle;
  /** Pengisi isi sheet. Kosong = sheet dibiarkan kosong. */
  fill?: (ws: Worksheet, ctx: ReportsWorkbookContext) => void | Promise<void>;
}

export interface ReportsWorkbookContext {
  companyName: string;
  /** Teks periode untuk ditampilkan, mis. "Jan – Oct 2026". */
  periodLabel: string;
  /** Tahun buku dan bulan akhir (1-12); periode = 1 Januari s.d. akhir bulan tsb. */
  year: number;
  endMonth: number;
  /** Opsional (YYYY-MM-DD): rentang tanggal persis dari filter halaman (dipakai download GL). Kosong = 1 Januari s.d. akhir bulan. */
  startDate?: string;
  endDate?: string;
  /** Opsional (1-12): bulan pertama yang ditampilkan di sheet TB. Kolom bulan sebelumnya disembunyikan (saldo tetap dihitung sejak 1 Januari). Kosong = 1. */
  startMonth?: number;
  /** Sheet TB dari halaman Trial Balance mengikuti pilihan di layar; kosong = semua status. */
  statusFilter?: 'all' | 'posted';
  /**
   * Opsional (YYYY-MM-DD), khusus sheet BS dan PNL CF: rentang persis dari filter halaman Balance Sheet / Profit & Loss, HANYA untuk teks periode di judul.
   * Sengaja bukan startDate/endDate: dua field itu ikut mempersempit pengambilan GL, padahal BS dan PNL CF dihitung dari TB sejak 1 Januari.
   * Bersama startMonth, kolom bulan di luar rentang disembunyikan (lihat hideStatementMonthsOutside).
   */
  titleStartDate?: string;
  titleEndDate?: string;
  managementClientId: string | null;
  /** Data asli (COA, GL, TB; semua status jurnal). Kosong = template tanpa isi. Diisi oleh downloadReportsWorkbook. */
  data?: ReportsSourceData;
  /** Hasil Isi AI (Supplier/Customer GL, Notes TB, catatan selisih PNL CF). Kosong = tidak ada yang diisi AI. Diisi oleh downloadReportsWorkbook. */
  ai?: ReportsAiResult;
  /** Jumlah sel yang diisi AI per sheet (GL / COA / TB); diisi oleh pengisi sheet, dipakai untuk pesan ringkasan. */
  aiFilled?: Record<string, number>;
  /** Laporan progres Isi AI untuk tombol Download (opsional). */
  onProgress?: (p: AiProgress) => void;
  /** Peta baris sheet TB, diisi oleh sheet TB dan dipakai BS & PNL CF (urutan sheet: TB lebih dulu). */
  tbLayout?: TbSheetResult;
  /** Ringkasan COA (jumlah akun, Category kosong, dst); diisi sheet COA, ditulis ke blok "Ringkasan COA" setelah penataan gaya. */
  coaSummary?: CoaSummary;
  /** true = workbook hanya berisi 1 sheet (mis. TB): angka yang di workbook penuh dirujuk ke sheet lain ditulis sebagai nilai. */
  standalone?: boolean;
}

const rowCode = (v: unknown) => String(v ?? '');

/** Jumlah debit / kredit GL dan ADJ per (kode tampil | bulan): hasil yang sama dengan SUMIFS di sheet TB workbook penuh. */
function buildTbStandalone(data: ReportsSourceData | undefined): TbStandaloneValues | undefined {
  if (!data) return undefined;
  const out: TbStandaloneValues = { glDebit: new Map(), glKredit: new Map(), adjDebit: new Map(), adjKredit: new Map() };
  const add = (m: Map<string, number>, k: string, v: unknown) => m.set(k, (m.get(k) ?? 0) + (Number(v) || 0));
  for (const row of glSheetRows(data).rows) {
    const k = `${rowCode(row[1])}|${row[4]}`;
    add(out.glDebit, k, row[8]);
    add(out.glKredit, k, row[9]);
  }
  // Jurnal penyesuaian sudah termasuk di GL (Journal Entry bertanda is_adjustment): tidak ada angka ADJ terpisah.
  return out;
}

// Sheet berbasis spesifikasi JSON (dimuat saat dibutuhkan agar bundle tetap ringan).
const fromSpec =
  (load: () => Promise<{ default: unknown }>, transform?: (s: SheetSpec) => SheetSpec): ReportSheetDef['fill'] =>
  async (ws, ctx) => {
    const raw = (await load()).default as SheetSpec;
    const spec = transform ? transform(raw) : raw;
    applySheetSpec(ws, spec, { companyName: ctx.companyName });
  };

// Baris header terakhir TB (baris 5-6); semua baris di bawahnya dikosongkan.
const TB_HEADER_LAST_ROW = 6;

/**
 * Template TB acuan punya 6 kolom per bulan [Debet, Kredit, Balance, ADJ Debit, ADJ Kredit, Balance after ADJ] (kolom E s.d. BX, YTD = BY).
 * Kolom ADJ dihapus (jurnal penyesuaian = Journal Entry biasa yang sudah ada di GL): buang 3 kolom terakhir tiap bulan,
 * dari bulan terakhir ke awal supaya nomor kolom yang belum diproses tidak bergeser. Hasil: 3 kolom per bulan, YTD = kolom 41.
 */
function dropTbAdjColumns(spec: SheetSpec): SheetSpec {
  // Kolom Balance (acuan: tersembunyi dalam grup) mengambil tampilan kolom "Balance after ADJ" (yang tampil): lebar, tidak tersembunyi, gaya header.
  const afterCol = (m: number) => 5 + 6 * (m - 1) + 5;
  const balCol = (m: number) => 5 + 6 * (m - 1) + 2;
  const colDefs = new Map(spec.cols.map(c => [c[0], c] as const));
  const cellStyle = new Map(spec.cells.map(([r, c, , st]) => [`${r}:${c}`, st] as const));
  const balToAfter = new Map<number, number>();
  for (let m = 1; m <= 12; m++) balToAfter.set(balCol(m), afterCol(m));
  let out: SheetSpec = {
    ...spec,
    merges: [], // seluruh merge header di acuan = judul "ADJ" (ADJ Debit + ADJ Kredit), ikut dihapus
    cols: spec.cols.map(c => {
      const a = balToAfter.get(c[0]);
      const src = a ? colDefs.get(a) : undefined;
      return src ? ([c[0], src[1], src[2], src[3]] as SheetSpec['cols'][number]) : c;
    }),
    cells: spec.cells.map(([r, c, v, st]) => {
      const a = balToAfter.get(c);
      const ns = a ? cellStyle.get(`${r}:${a}`) : undefined;
      return (ns !== undefined && r <= 6 ? [r, c, v, ns] : [r, c, v, st]) as SheetSpec['cells'][number];
    }),
  };
  for (let m = 12; m >= 1; m--) out = shiftSpecColumns(out, 5 + 6 * (m - 1) + 6, 3);
  return out;
}

/** Buang semua isi di bawah baris `lastRow` (sel, merge, tinggi baris) dan pangkas rentang filternya. */
function dropRowsBelow(spec: SheetSpec, lastRow: number): SheetSpec {
  const rowsOf = (ref: string) => [...ref.matchAll(/\d+/g)].map(m => Number(m[0]));
  return {
    ...spec,
    cells: spec.cells.filter(([r]) => r <= lastRow),
    merges: spec.merges.filter(m => Math.max(...rowsOf(m)) <= lastRow),
    rows: Object.fromEntries(Object.entries(spec.rows).filter(([r]) => Number(r) <= lastRow)),
    filter: spec.filter ? spec.filter.replace(/(\d+)$/, String(lastRow)) : null,
  };
}

// TEMPLATE KOSONG: tiap sheet hanya membawa judul + header; seluruh isi tabel (akun, angka, rumus, catatan) dikosongkan
// dan nanti diisi dari data aplikasi. Aturan highlight (angka negatif, kode akun ganda) berlaku sampai baris ini.
const CF_LAST_ROW = 5000;

// Semua baris template (header, tabel) digeser ke bawah sebanyak baris blok judul. Nomor baris di bawah = nomor baris acuan + T.
const T = TITLE_BLOCK_ROWS;

/**
 * Susunan baris TB untuk BS / PNL CF. Workbook penuh: dari sheet TB yang sudah dibuat (ctx.tbLayout).
 * Download 1 sheet (BS / PNL CF saja): sheet TB tidak ikut di file, jadi susunan & nilainya dihitung di sheet bayangan
 * (tidak disimpan) dan angkanya ditulis sebagai nilai.
 */
async function tbLayoutFor(ctx: ReportsWorkbookContext): Promise<TbSheetResult | undefined> {
  if (ctx.tbLayout || !ctx.standalone || !ctx.data) return ctx.tbLayout;
  const ExcelJS = (await import('exceljs')).default;
  const scratch = new ExcelJS.Workbook().addWorksheet('TB');
  ctx.tbLayout = fillTbSheet(scratch, ctx.data.tb, T, displayCodeFn(ctx.data.coa), buildTbStandalone(ctx.data));
  return ctx.tbLayout;
}

/** kode akun (kode sistem maupun kode tampilan) -> Category COA (account_sub). */
function categoryLookup(ctx: ReportsWorkbookContext): (code: string) => string | null | undefined {
  const cat = new Map<string, string | null>();
  for (const a of ctx.data?.coa ?? []) {
    cat.set(String(a.acc_no), a.account_sub);
    if (a.source_acc_no) cat.set(String(a.source_acc_no), a.account_sub);
  }
  // Hanya Category resmi dari COA (tidak ada pengisian AI/tebakan di mana pun): BS dan arus kas memakainya untuk
  // menentukan akun kas/bank, aset tetap, dan utang jangka panjang. Category kosong ditandai di sheet COA, bukan ditebak.
  return code => cat.get(code);
}

export const REPORT_SHEETS: ReportSheetDef[] = [
  { name: 'COA', source: 'Chart of Accounts', headerRows: [2 + T], lastCol: 5,
    title: {
      title: 'DAFTAR AKUN (CHART OF ACCOUNTS)',
      description: 'Daftar seluruh akun perusahaan beserta nomor, nama, tipe, dan kategorinya. Nomor dan nama akun di sheet ini menjadi acuan penamaan akun di sheet GL, TB, BS, dan PNL CF.',
      period: 'year', firstCol: 1, lastCol: 5,
    },
    fill: (ws, ctx) => {
      const d = ctx.data ? coaSheetRows(ctx.data) : null;
      fillCoaSheet(ws, d?.rows ?? [], T, d?.statuses ?? []);
      if (d) ctx.coaSummary = d.summary; // ditulis setelah gaya umum sheet (lihat buildReportsWorkbook)
      // Category kosong tidak diisi AI (Neraca dan Arus Kas memakainya): hanya diberi penanda kuning dan catatan sel.
      for (const m of d?.missingCategory ?? []) markMissingCategory(ws, COA_FIRST_DATA_ROW + T + m.idx, m.impactsFs);
      if (ctx.aiFilled && d?.missingCategory.length) {
        ctx.aiFilled.CatKosong = d.missingCategory.length;
        ctx.aiFilled.CatKosongFs = d.missingCategory.filter(m => m.impactsFs).length;
      }
    } },
  { name: 'GL', source: 'General Ledger', headerRows: [3 + T], lastCol: 19,
    title: {
      title: 'GENERAL LEDGER',
      description: 'Buku Besar (General Ledger): rincian transaksi jurnal per akun dan per bank pada periode laporan, berisi tanggal, nomor referensi, keterangan, pihak terkait (supplier/customer), debit, kredit, dan saldo berjalan per akun (D/C: Dr = saldo debit, Cr = saldo kredit). Baris Opening Balance (jika ada) adalah saldo awal akun sebelum periode. Sheet ini menjadi sumber data Trial Balance (TB). Data diambil dari Journal Preview (semua status, tidak hanya Posted); kolom Transaction Status menunjukkan status tiap transaksi di aplikasi. Sel berwarna kuning diisi otomatis dari teks transaksi atau AI, mohon diperiksa. Jurnal penyesuaian (Journal Entry bertanda Adjusting entry) sudah termasuk di sini.',
      period: 'range', firstCol: 1, lastCol: 11,
    },
    fill: (ws, ctx) => {
      // Periode mulai setelah Januari (workbook penuh): baris bulan sebelumnya tetap ada supaya rumus TB benar, tapi disembunyikan.
      const d = ctx.data ? glSheetRows(ctx.data, ctx.ai, ctx.standalone ? 1 : (ctx.startMonth ?? 1)) : null;
      // File 1 sheet (sheet COA tidak ikut): nama akun ditulis sebagai teks, bukan XLOOKUP ke COA.
      fillGlSheet(
        ws, d?.rows ?? [], T, d?.statuses ?? [], ctx.standalone ? (d?.names ?? []) : undefined,
        glSectionTitle({ year: ctx.year, endMonth: ctx.endMonth, startDate: ctx.startDate ?? ctx.titleStartDate, endDate: ctx.endDate ?? ctx.titleEndDate }),
        d?.hidden ?? [],
      );
      for (const i of d?.hidden ?? []) ws.getRow(GL_FIRST_DATA_ROW + T + i).hidden = true;
      // Supplier/Customer hasil AI atau pola data (kolom H) diberi latar kuning.
      for (const idx of d?.autoParty ?? []) markAiCell(ws, GL_FIRST_DATA_ROW + T + idx, 8);
      // Bank, Payment ID, Order ID, Refund, No Kamar: hanya yang tertulis eksplisit di data transaksi (reportsGlExtract.ts).
      for (const x of d?.extras ?? []) {
        const r = GL_FIRST_DATA_ROW + T + x.idx;
        ws.getCell(r, x.col).value = x.value;
        if (!x.sys) markAiCell(ws, r, x.col); // data sistem tidak perlu direview; hasil ekstraksi teks tetap kuning
      }
      if (ctx.aiFilled && d?.autoParty.length) ctx.aiFilled.GL = d.autoParty.length;
    } },
  { name: 'ADJ', source: 'Adjustment', headerRows: [3 + T], lastCol: 15,
    title: {
      title: 'JURNAL PENYESUAIAN (ADJUSTMENT)',
      description: 'Jurnal penyesuaian (adjusting entry, misalnya penyesuaian pajak) yang ditambahkan ke Neraca Saldo. Jurnal ini hanya muncul di sheet ini, tidak di GL. Setiap jurnal memuat akun, tanggal, keterangan, serta nilai debit dan kredit.',
      period: 'range', firstCol: 1, lastCol: 11,
    },
    fill: async (ws, ctx) => {
      // Judul lama (A2 "ADJUSTMENT 2026") diganti blok judul baru; sisanya (ringkasan baris 2) ikut bergeser.
      // File 1 sheet: sel bantu C2 (XLOOKUP ke COA) juga dibuang karena sheet COA tidak ikut.
      // Kolom P "Check Weda" (selalu kosong) dibuang: sel dan lebar kolomnya tidak dibawa; kolom Status Transaksi jadi kolom P.
      const dropCheckWeda = (sp: SheetSpec): SheetSpec => ({ ...sp, cells: sp.cells.filter(([, c]) => c <= 15), cols: sp.cols.filter(([c]) => c <= 15) });
      await fromSpec(() => import('./reportsSheets/adj.json'), s => shiftSpecRows(dropSpecCells(dropRowsBelow(dropCheckWeda(s), 3), ctx.standalone ? [[2, 1], [2, 3]] : [[2, 1]]), T))!(ws, ctx);
      // Baris ringkasan di atas header: kotak hitam penuh hanya sampai kolom Balance (K), seperti GL.
      boxBorders(ws, 2 + T, 2 + T, 1, 11);
      // Header (A3:O3): bergaris hitam penuh. Baris data dikosongkan.
      boxBorders(ws, 3 + T, 3 + T, 1, 15);
      // Baris jurnal penyesuaian (semua status) + kolom Q "Status Transaksi" (status asli per jurnal).
      // Baris ini TIDAK ada di sheet GL (dibuang di glSheetRows), jadi kolom ADJ di TB tidak menghitung dua kali.
      const d = ctx.data ? adjSheetRows(ctx.data, ctx.standalone ? 1 : (ctx.startMonth ?? 1)) : null;
      fillAdjSheet(ws, d?.rows ?? [], T, d?.statuses ?? [], ctx.standalone ? (d?.names ?? []) : undefined, d?.hidden ?? []);
      for (const i of d?.hidden ?? []) ws.getRow(5 + T + i).hidden = true; // baris bulan sebelum periode (masih dihitung TB)
    } },
  { name: 'JR', source: 'Journal Report', headerRows: [2 + T], lastCol: 9,
    title: {
      title: 'LAPORAN JURNAL (JOURNAL REPORT)',
      description: 'Daftar jurnal pada periode laporan beserta baris debit dan kreditnya.',
      period: 'range', firstCol: 1, lastCol: 9,
    },
    fill: (ws, ctx) => {
      const d = ctx.data ? journalSheetRows(ctx.data) : null;
      fillJournalSheet(ws, d?.rows ?? [], T, d?.statuses ?? []);
    } },
  { name: 'TB', source: 'Trial Balance', headerRows: [5 + T, 6 + T], lastCol: 41,
    title: {
      title: 'NERACA SALDO (TRIAL BALANCE)',
      description: 'Saldo setiap akun per bulan: saldo awal, mutasi debit dan kredit, serta saldo (Balance), ditambah akumulasi tahun berjalan (YTD). Jurnal penyesuaian sudah termasuk karena berasal dari Journal Entry yang ada di GL. Sheet ini menjadi sumber data untuk Neraca (BS) dan Laba Rugi (PNL CF).',
      period: 'range', firstCol: 1, lastCol: 12,
    },
    fill: async (ws, ctx) => {
      // Kolom kosong BZ-CB (78-80) dibuang: blok Check s.d. Notes digeser 3 kolom ke kiri supaya menempel di YTD 2026.
      await fromSpec(() => import('./reportsSheets/tb.json'), s =>
        // Blok Saldo RK (CA-CB) dipindah ke paling kanan, sesudah Notes: urutan jadi Check, check weda, Notes, Saldo RK.
        // Highlight merah muda (angka negatif, kode akun ganda) berlaku di seluruh tabel, bukan di sel tertentu.
        // Judul lama (A2 nama PT, A3 "TRIAL BALANCE") diganti blok judul baru; baris bantu bulan ikut bergeser.
        normalizeSpecCf(
          dropTbAdjColumns(shiftSpecRows(
            // Baris 1 (penghitung urutan kolom) dibuang: tidak dipakai rumus mana pun. Baris 4 (nomor bulan) DIPERTAHANKAN
            // karena dirujuk rumus SUMIFS di tabel TB ($E$4 / $F$4 = bulan yang difilter dari GL).
            dropSpecRows(dropSpecCells(
              dropRowsBelow(keepSpecColumnsUpTo(permuteSpecColumns(shiftSpecColumns(s, 81, 3), { 79: 81, 80: 82, 81: 79, 82: 80 }), 77), TB_HEADER_LAST_ROW),
              [[2, 1], [3, 1]],
            ), [1]),
            T,
          )),
          { negative: `G${7 + T}:AO${CF_LAST_ROW}`, duplicates: `A${7 + T}:A${CF_LAST_ROW}` },
        ))!(ws, ctx);
      // Kolom kerja di kanan YTD: hanya Notes (BZ). Kolom Check, check weda, Saldo RK, dan Selisih sudah dihapus.
      // Notes diberi header 2 baris (seperti header TB lain) dan kotak hitam dari header sampai baris terakhir tabel.
      const NOTES_COL = 42;
      ws.getCell(5 + T, NOTES_COL).value = 'Notes';
      for (const r of [5 + T, 6 + T]) {
        const c = ws.getCell(r, NOTES_COL);
        c.fill = { type: 'pattern', pattern: 'solid', fgColor: { argb: HEADER_FILL_ARGB } };
        c.font = { bold: true, color: { argb: 'FFFFFFFF' } };
        c.alignment = { horizontal: 'center', vertical: 'middle', wrapText: false };
      }
      boxBorders(ws, 5 + T, 6 + T, NOTES_COL, NOTES_COL);
      // Header 2 baris: baris atas = judul kolom, baris bawah = baris khusus tombol dropdown filter (TIDAK digabung vertikal,
      // supaya tombol filter tidak menimpa teks judul). Tinggi dan lebar header diatur styleReportSheet (opsi filterRow).
      // Judul kolom ber-tahun/bulan (acuan hardcode 2026) mengikuti tahun terpilih.
      relabelTbHeaders(ws, 5 + T, ctx.year);
      // Baris akun + saldo awal + rumus ke GL/ADJ (hanya kalau data aplikasi tersedia; template kosong = header saja).
      const tbRows = fillTbSheet(ws, ctx.data?.tb, T, displayCodeFn(ctx.data?.coa), ctx.standalone ? buildTbStandalone(ctx.data) : undefined);
      ctx.tbLayout = tbRows;
      // Kolom Notes (kolom ke-42) sengaja DIKOSONGKAN di semua baris: diisi manual oleh tim accounting (tanpa AI / data otomatis).
      if ((ws.getColumn(NOTES_COL).width ?? 0) < 40) ws.getColumn(NOTES_COL).width = 40;
      // Kolom "Status Transaksi" di kanan Notes (header 2 baris, tidak digabung): status per akun dari Trial Balance.
      addStatusColumn(ws, {
        col: NOTES_COL + 1, headerRow: 5 + T, headerRowEnd: 6 + T, mergeHeader: false,
        firstDataRow: tbRows.firstDataRow, values: tbRows.statuses,
      });
    } },
  { name: 'BS', source: 'Balance Sheet', headerRows: [4 + T], lastCol: 19,
    title: {
      title: 'LAPORAN POSISI KEUANGAN (NERACA)',
      description: 'Posisi aset, liabilitas, dan ekuitas perusahaan per bulan beserta akumulasi tahun berjalan (YTD), diambil dari Neraca Saldo (TB).',
      period: 'asof', firstCol: 2, lastCol: 13,
    },
    fill: async (ws, ctx) => {
      // Catatan manual di luar tabel (kolom T dst. dan di bawah baris 57) tidak dibawa; filter dipangkas ke A4:S57.
      // Judul lama (B1 nama PT, B2 "BALANCE SHEET", B3 periode) diganti blok judul baru.
      await fromSpec(() => import('./reportsSheets/bs.json'), s => normalizeSpecCf(shiftSpecRows(dropSpecCells(dropRowsBelow({
        ...s,
        cells: s.cells.filter(([, c]) => c <= 19),
        filter: s.filter ? s.filter.replace(/^([A-Z]+\d+:)[A-Z]+(\d+)$/, '$1S$2') : null,
      }, 4), [[1, 2], [2, 2], [3, 2]]), T), { negative: `D${5 + T}:R${CF_LAST_ROW}`, duplicates: `B${5 + T}:B${CF_LAST_ROW}` }))!(ws, ctx);
      // Kolom "X" (S) diganti jadi "Check" dan dibuat tabel seperti kolom Check di TB:
      // header hijau tua (diatur polishHeaderRows) + kotak hitam dari header sampai baris terakhir tabel (57), isi rata tengah.
      const CHECK_COL = 19;
      ws.getCell(4 + T, CHECK_COL).value = 'Check';
      boxBorders(ws, 4 + T, 4 + T, CHECK_COL, CHECK_COL);
      if ((ws.getColumn(CHECK_COL).width ?? 0) < 12) ws.getColumn(CHECK_COL).width = 12;
      // Baris akun + total, dirujuk ke sheet TB (rantai GL -> TB -> BS). Aset tetap dipisah lewat Category COA.
      const bs = fillBsSheet(ws, await tbLayoutFor(ctx), categoryLookup(ctx), T, ctx.year);
      // Kolom T "Status Transaksi" di kanan Check: status akun yang dirujuk di TB.
      addStatusColumn(ws, { col: CHECK_COL + 1, headerRow: 4 + T, firstDataRow: bs.firstDataRow, values: bs.statuses });
    } },
  { name: 'PNL CF', source: 'Profit & Loss + Cash Flow', headerRows: [5 + T], lastCol: 22,
    title: {
      title: 'LAPORAN LABA RUGI DAN ARUS KAS',
      description: 'Pendapatan, beban, dan laba rugi perusahaan per bulan beserta akumulasi tahun berjalan (YTD), ditambah arus kas (metode tidak langsung) dari perubahan saldo akun neraca, diambil dari Neraca Saldo (TB).',
      period: 'range', firstCol: 5, lastCol: 16,
    },
    fill: async (ws, ctx) => {
      // Semua isi di luar tabel (kolom W dst. = kolom kerja YTD/selisih/catatan, dan baris di bawah 118) tidak dibawa;
      // filter dipangkas ke E5:V118 dan aturan highlight untuk kolom yang dibuang ikut dihapus.
      // Judul lama (E1 nama PT, E2 "PROFIT AND LOSS", B3/E3/E4 periode) diganti blok judul baru.
      await fromSpec(() => import('./reportsSheets/pnlcf.json'), s => normalizeSpecCf(shiftSpecRows(dropSpecCells(dropRowsBelow({
        ...s,
        cells: s.cells.filter(([, c]) => c <= 22),
        filter: s.filter ? s.filter.replace(/^([A-Z]+\d+:)[A-Z]+(\d+)$/, '$1V$2') : null,
      }, 5), [[1, 5], [2, 5], [3, 2], [3, 5], [4, 5]]), T), { negative: `G${6 + T}:U${CF_LAST_ROW}`, duplicates: `E${6 + T}:E${CF_LAST_ROW}` }))!(ws, ctx);
      // Kolom tanpa judul di kanan YTD 2026 (V, TRUE/FALSE) diberi judul "Check" dan dibuat tabel seperti Check di TB/BS:
      // header hijau tua (diatur polishHeaderRows) + kotak hitam dari header sampai baris terakhir tabel (118), isi rata tengah.
      const CHECK_COL = 22;
      ws.getCell(5 + T, CHECK_COL).value = 'Check';
      boxBorders(ws, 5 + T, 5 + T, CHECK_COL, CHECK_COL);
      if ((ws.getColumn(CHECK_COL).width ?? 0) < 12) ws.getColumn(CHECK_COL).width = 12;
      // Baris akun + subtotal + PROFIT/(LOSS), dirujuk ke sheet TB; baris selisih terhadap TB di bawahnya.
      const pnl = fillPnlSheet(ws, ctx.data?.tb, await tbLayoutFor(ctx), T, ctx.year, categoryLookup(ctx));
      // Kolom W "Status Transaksi" di kanan Check: status akun yang dirujuk di TB.
      addStatusColumn(ws, { col: CHECK_COL + 1, headerRow: 5 + T, firstDataRow: pnl.firstDataRow, values: pnl.statuses });
      // Kolom X "Notes": catatan AI untuk 2 baris SELISIH. Berupa rumus: catatan HANYA tampil kalau selisih di baris itu tidak nol
      // (nilai selisih baru diketahui saat Excel menghitung), jadi tidak ada catatan menyesatkan saat selisihnya 0.
      const sel = pnl.selisih;
      if (sel && ctx.ai) {
        const NOTE_COL = CHECK_COL + 2;
        const from = colLetter(sel.firstCol);
        const to = colLetter(sel.lastCol);
        let pnlNotes = 0;
        for (const [jenis, row] of [['profit', sel.profit], ['kas', sel.kas]] as const) {
          const note = ctx.ai.catatanPnl.get(jenis);
          if (!note || !row) continue;
          const literal = note.replace(/\s+/g, ' ').slice(0, 200).replace(/"/g, '""'); // literal rumus Excel maks. 255 karakter
          const cell = ws.getCell(row, NOTE_COL);
          cell.value = { formula: `IF(SUMPRODUCT(ABS(${from}${row}:${to}${row}))>0.5,"${literal}","")` };
          cell.alignment = { horizontal: 'left', vertical: 'middle', wrapText: false };
          markAiCell(ws, row, NOTE_COL);
          pnlNotes += 1;
        }
        if (pnlNotes) {
          const head = ws.getCell(5 + T, NOTE_COL);
          head.value = 'Notes';
          head.fill = { type: 'pattern', pattern: 'solid', fgColor: { argb: HEADER_FILL_ARGB } };
          head.font = { bold: true, color: { argb: 'FFFFFFFF' } };
          head.alignment = { horizontal: 'center', vertical: 'middle', wrapText: false };
          if ((ws.getColumn(NOTE_COL).width ?? 0) < 60) ws.getColumn(NOTE_COL).width = 60;
          if (ctx.aiFilled) ctx.aiFilled.PNL = pnlNotes;
        }
      }
    } },
];

// Gaya sheet selain GL (mengikuti tampilan GL, lihat reportsSheetStyle.ts). Hanya tampilan; isi & rumus tidak berubah.
const SHEET_STYLE: Record<string, Omit<ReportStyleOptions, 'headerRows' | 'titleRows' | 'titleFirstCol' | 'titleLastCol'>> = {
  COA: { footerName: 'Chart of Accounts', lastCol: 6, codeCol: 1, centerCols: [1, 5, 6], leftCols: [2, 3, 4] },
  JR: { footerName: 'Journal Report', lastCol: 10, codeCol: 5, centerCols: [2, 3, 4, 5, 10], leftCols: [6, 7], dateCols: [1], wrapCols: [7] },
  ADJ: {
    footerName: 'Adjustment', lastCol: 16, codeCol: 2, centerCols: [1, 2, 5, 12, 13, 14, 15, 16], leftCols: [3, 4, 7, 8],
    dateCols: [6], wrapCols: [3, 7, 8], sectionRow: 4 + T, summaryRows: true,
  },
  TB: { footerName: 'Trial Balance', lastCol: 43, codeCol: 1, centerCols: [43], leftCols: [2, 42], printTitleCols: 'A:B', wide: true, gridBorders: true, filterRow: true },
  BS: { footerName: 'Balance Sheet', lastCol: 20, codeCol: 2, centerCols: [19, 20], leftCols: [1, 3], printTitleCols: 'B:C' },
  'PNL CF': { footerName: 'Profit & Loss + Cash Flow', lastCol: 23, codeCol: 5, centerCols: [22, 23], leftCols: [3, 4, 6, 24], printTitleCols: 'E:F', showCols: [23, 24] },
};

// Catatan di blok judul tiap sheet: sumber data & arti kolom Status Transaksi.
const STATUS_NOTE = ' Data diambil dari Journal Preview (semua status, tidak hanya Posted); kolom Status Transaksi menunjukkan status transaksinya di aplikasi.';
const STATUS_NOTE_POSTED = ' Hanya transaksi yang sudah Posted, sama dengan Financial Statements.';
const STATUS_NOTE_EN = ' Data is taken from Journal Preview (all statuses, not only Posted); the Transaction Status column shows the status of each transaction in the app.';

function namaFileAman(s: string): string {
  return s.replace(/[\\/:*?"<>|]+/g, ' ').replace(/\s+/g, '_').replace(/^_+|_+$/g, '') || 'Company';
}

/** Sembunyikan blok kolom bulan 1..(from-1) di sheet TB (6 kolom per bulan mulai kolom E). Rumus tidak berubah, hanya tampilan. */
/**
 * Sheet BS dan PNL CF: 15 kolom nilai berurutan = Dec(y-2), Dec(y-1), Jan..Des, YTD (BS mulai kolom D, PNL CF kolom G).
 * Tampilkan hanya yang sesuai periode filter halaman:
 *  - BS (posisi per tanggal): kolom saldo awal (akhir bulan sebelum bulan mulai; Dec tahun lalu bila mulai Januari)
 *    + bulan `from`..`to`; saldo awal diberi awalan "Opening" di header.
 *  - PNL CF (arus periode): bulan `from`..`to`; kolom Desember tahun-tahun lalu disembunyikan.
 * YTD disembunyikan kalau periode tidak mulai Januari (YTD = sejak 1 Januari, jadi menyesatkan). Rumus tidak berubah, hanya tampilan.
 */
const STATEMENT_FIRST_VALUE_COL: Record<string, number> = { BS: 4, 'PNL CF': 7 };

function hideStatementMonthsOutside(ws: Worksheet, sheet: 'BS' | 'PNL CF', from: number, to: number, headerRow: number): void {
  const base = STATEMENT_FIRST_VALUE_COL[sheet];
  const decPrev = base + 1;
  const monthCol = (m: number) => decPrev + m; // Jan = base+2 ... Des = base+13
  const ytdCol = base + 14;
  const bs = sheet === 'BS';
  if (bs) {
    ws.getColumn(base).hidden = true; // Dec tahun sebelum tahun lalu
    if (from > 1) ws.getColumn(decPrev).hidden = true; // saldo awal = akhir bulan sebelumnya, bukan Dec tahun lalu
  } else {
    // PNL CF: dua kolom Desember (saldo awal tahun-tahun lalu) bukan bagian periode yang dipilih, jadi ikut disembunyikan (rumus tetap menghitungnya).
    ws.getColumn(base).hidden = true;
    ws.getColumn(decPrev).hidden = true;
  }
  for (let m = 1; m <= 12; m++) {
    const keepAsOpening = bs && m === from - 1;
    if (m > to || (m < from && !keepAsOpening)) ws.getColumn(monthCol(m)).hidden = true;
  }
  if (from > 1) ws.getColumn(ytdCol).hidden = true;
  if (bs) {
    const cell = ws.getCell(headerRow, from > 1 ? monthCol(from - 1) : decPrev);
    cell.value = `Opening ${String(cell.value ?? '')}`;
  }
}

function hideTbMonthsBefore(ws: Worksheet, from: number): void {
  for (let m = 1; m < from; m++) {
    const start = 5 + 3 * (m - 1);
    for (let c = start; c < start + 3; c++) ws.getColumn(c).hidden = true;
  }
}

/**
 * Semua sheet: header tabel tepat di bawah garis hijau blok judul (baris 5), seperti sheet COA (1 baris jarak tipis, lalu header).
 * Baris bantu antara garis dan header (rumus total GL/ADJ, nomor bulan TB, dst) tetap ada supaya rumus tidak berubah,
 * tetapi disembunyikan (di Excel: pilih baris di sekitarnya > klik kanan > Unhide).
 */
function alignHeaderBelowTitleLine(ws: Worksheet, firstHeaderRow: number): void {
  const spacer = TITLE_BLOCK_ROWS + 1; // baris 6 = jarak tipis di bawah garis
  if (firstHeaderRow < spacer + 1) return;
  const spacerRow = ws.getRow(spacer);
  spacerRow.height = 8;
  if (firstHeaderRow === spacer + 1) return; // sudah pas (COA)
  // Isi baris jarak (bila ada sisa isi dari template) dibuat tak terlihat; baris di antaranya disembunyikan.
  spacerRow.eachCell({ includeEmpty: true }, c => { c.numFmt = ';;;'; c.border = {}; c.fill = { type: 'pattern', pattern: 'none' }; });
  for (let r = spacer + 1; r < firstHeaderRow; r++) ws.getRow(r).hidden = true;
}

/** Sheet panjang yang header tabelnya dikunci saat di-scroll (kolom kiri yang sudah terkunci, mis. No & COA di GL, tetap). */
const FREEZE_HEADER_SHEETS = new Set(['COA', 'ADJ']); // GL sengaja tidak dikunci (blok judul + header terlalu makan layar)

/** Kunci semua baris dari atas sampai baris header (blok judul + header ikut diam saat tabel digulir). Dipanggil paling akhir. */
function freezeThroughHeader(ws: Worksheet, headerRow: number): void {
  const v = ws.views?.[0];
  const x = v && v.state === 'frozen' ? (v.xSplit ?? 0) : 0;
  const topLeft = `${colLetter(x + 1)}${headerRow + 1}`;
  ws.views = [{ state: 'frozen', xSplit: x, ySplit: headerRow, topLeftCell: topLeft, activeCell: topLeft, showGridLines: false }];
}

const UNIFORM_COL_WIDTH = 8.43;

/**
 * Seragamkan lebar kolom: semua kolom (kecuali yang memang disembunyikan) memakai UNIFORM_COL_WIDTH.
 * Hanya tampilan; isi sel, rumus, merge, dan posisi kolom tidak berubah. Tinggi baris deskripsi di blok judul dihitung ulang
 * karena lebar area merge-nya ikut berubah.
 */
function applyUniformColumnWidths(ws: Worksheet, titleFirstCol: number, titleLastCol: number): void {
  const maxCol = Math.max(ws.columnCount, ws.columns?.length ?? 0, titleLastCol, 1); // termasuk kolom yang hanya didefinisikan lebarnya (tanpa isi)
  for (let c = 1; c <= maxCol; c++) ws.getColumn(c).width = UNIFORM_COL_WIDTH;
  ws.properties.defaultColWidth = UNIFORM_COL_WIDTH;
  let width = 0;
  for (let c = titleFirstCol; c <= titleLastCol; c++) if (!ws.getColumn(c).hidden) width += UNIFORM_COL_WIDTH;
  const desc = String(ws.getCell(4, titleFirstCol).value ?? '');
  ws.getRow(4).height = Math.max(1, Math.ceil(desc.length / Math.max(width * 1.25, 20))) * 12 + 6;
}

export async function buildReportsWorkbook(ctx: ReportsWorkbookContext, onlySheet?: string) {
  const ExcelJS = (await import('exceljs')).default;
  const wb = new ExcelJS.Workbook();
  wb.creator = 'zafeb';
  wb.created = new Date();
  // Angka TB/BS/PNL CF berupa rumus: paksa Excel menghitung ulang saat file dibuka (exceljs tidak menyimpan hasil hitungan).
  wb.calcProperties = { fullCalcOnLoad: true };

  for (const def of REPORT_SHEETS) {
    if (onlySheet && def.name !== onlySheet) continue; // download 1 sheet: sheet lain tidak dibuat
    if (!onlySheet && (def.name === 'ADJ' || def.name === 'JR')) continue; // file lengkap = 5 sheet (tanpa ADJ); angka ADJ di sheet TB ditulis sebagai nilai
    const ws = wb.addWorksheet(def.name);
    if (def.fill) await def.fill(ws, ctx);
    polishHeaderRows(ws, def.headerRows, def.lastCol, { wrap: !!SHEET_STYLE[def.name]?.filterRow });
    unfreezeTopRows(ws); // dilepas dulu; header COA/ADJ dikunci lagi di akhir (freezeThroughHeader)
    // TB per bulan awal tertentu: teks periode di judul ikut ("Periode 1 Juni 2026 - 31 Agustus 2026"); data tetap diambil sejak 1 Januari.
    const tbFrom = def.name === 'TB' && ctx.startMonth && ctx.startMonth > 1 ? Math.min(ctx.startMonth, ctx.endMonth) : 1;
    if (tbFrom > 1) hideTbMonthsBefore(ws, tbFrom);
    // BS per periode filter (Balance Sheet page): kolom bulan di luar rentang disembunyikan, judul memakai rentang tanggal persis.
    const bsRange = (def.name === 'BS' || def.name === 'PNL CF') && !!ctx.startMonth && !!ctx.titleStartDate && !!ctx.titleEndDate;
    if (bsRange) hideStatementMonthsOutside(ws, def.name as 'BS' | 'PNL CF', Math.min(ctx.startMonth!, ctx.endMonth), ctx.endMonth, def.headerRows[0]);
    // Workbook penuh dengan periode kustom: judul GL / ADJ / TB ikut rentang yang dipilih.
    const wbRange = !onlySheet && !!ctx.titleStartDate && !!ctx.titleEndDate;
    const titleCtx = bsRange || wbRange
      ? { ...ctx, startDate: ctx.titleStartDate, endDate: ctx.titleEndDate }
      : tbFrom > 1 ? { ...ctx, startDate: `${ctx.year}-${String(tbFrom).padStart(2, '0')}-01` } : ctx;
    writeTitleBlock(ws, titleCtx, { ...def.title, ...(bsRange ? { period: 'range' as const } : {}), description: def.name === 'GL' ? def.title.description : def.title.description + (def.name === 'TB' && ctx.statusFilter === 'posted' ? STATUS_NOTE_POSTED : def.title.lang === 'en' ? STATUS_NOTE_EN : STATUS_NOTE) }); // nama PT, judul, periode, dan deskripsi (bahasa Indonesia) di atas sheet
    normalizeFonts(ws, TITLE_BLOCK_ROWS); // satu jenis & ukuran font di semua sheet (blok judul tetap pakai ukurannya sendiri)
    // Sheet GL: tampilan mengikuti warna brand aplikasi (hanya gaya; isi & rumus tidak berubah). Harus setelah normalizeFonts.
    const style = SHEET_STYLE[def.name];
    if (style) styleReportSheet(ws, { ...style, headerRows: def.headerRows, titleRows: TITLE_BLOCK_ROWS, titleFirstCol: def.title.firstCol, titleLastCol: def.title.lastCol });
    if (def.name === 'GL') styleGlSheet(ws, { headerRow: def.headerRows[0], firstDataRow: GL_FIRST_DATA_ROW + TITLE_BLOCK_ROWS, lastCol: def.lastCol, statusCol: def.lastCol + 1, titleRows: TITLE_BLOCK_ROWS });
    if (def.name === 'ADJ') styleAdjTotalRows(ws); // GRAND TOTAL di bawah tabel ADJ (setelah gaya umum)
    if (def.name === 'COA' && ctx.coaSummary) writeCoaSummary(ws, ctx.coaSummary, TITLE_BLOCK_ROWS, ctx.coaSummary.total); // ringkasan di kanan tabel (setelah gaya umum)
    // Desain sederhana: hapus garis pinggir, zebra, band, dan warna dekorasi; sisakan header hijau + warna penanda.
    simplifyReportSheet(ws, { headerRows: def.headerRows, titleRows: TITLE_BLOCK_ROWS, titleFirstCol: def.title.firstCol, keepSummaryRows: def.name === 'GL' || def.name === 'ADJ' });
    // Seragamkan lebar semua kolom (rapat, sama ukurannya) di setiap sheet.
    if (onlySheet === 'GL' && def.name === 'GL') {
      // The standalone GL by Account needs content-based widths, not a uniform 8.43 width.
      formatGlExportTable(ws, { headerRow: def.headerRows[0], firstCol: 1,
        lastCol: def.lastCol + 1, firstDataRow: GL_FIRST_DATA_ROW + TITLE_BLOCK_ROWS });
      const titleWidth = Array.from({ length: def.title.lastCol - def.title.firstCol + 1 }, (_, i) =>
        ws.getColumn(def.title.firstCol + i)).reduce((sum, col) => sum + (col.hidden ? 0 : col.width ?? 8.43), 0);
      const description = String(ws.getCell(4, def.title.firstCol).value ?? '');
      ws.getRow(4).height = Math.max(1, Math.ceil(description.length / Math.max(titleWidth * 1.25, 20))) * 12 + 6;
    } else {
      applyUniformColumnWidths(ws, def.title.firstCol, def.title.lastCol);
    }
    alignHeaderBelowTitleLine(ws, def.headerRows[0]); // baris bantu sudah selesai ditata
    if (FREEZE_HEADER_SHEETS.has(def.name)) freezeThroughHeader(ws, def.headerRows[0]); // harus paling akhir: gaya lain menimpa ws.views
  }
  return wb;
}

/**
 * Unduh workbook. Mengembalikan pesan ringkasan Isi AI (sel yang terisi / yang tidak sempat terisi) atau null.
 * Isi AI TIDAK PERNAH menggagalkan download: kalau gagal, file tetap terunduh dengan sel kosong.
 */
export async function downloadReportsWorkbook(ctx: ReportsWorkbookContext): Promise<string | null> {
  return downloadWorkbookFile(ctx);
}

/**
 * Unduh workbook yang hanya berisi 1 sheet (nama sheet = nama di REPORT_SHEETS, mis. 'TB'), dengan template yang sama
 * persis dengan sheet itu di workbook Financial Statement. Dipakai tombol Download di halaman report masing-masing.
 */
export async function downloadReportsSheet(ctx: ReportsWorkbookContext, sheetName: string): Promise<string | null> {
  if (!REPORT_SHEETS.some(d => d.name === sheetName)) throw new Error(`Sheet ${sheetName} tidak dikenal.`);
  return downloadWorkbookFile({ ...ctx, standalone: true }, sheetName);
}

async function downloadWorkbookFile(ctx: ReportsWorkbookContext, onlySheet?: string): Promise<string | null> {
  // Semua sheet membaca Journal Preview (semua status), bukan hanya posted.
  const data = await fetchReportsSourceData(ctx);
  let ai: ReportsAiResult | undefined;
  // Hasil Isi AI hanya dipakai sheet GL (nama Supplier/Customer) dan PNL CF (catatan selisih). Download 1 sheet lain
  // (BS, TB, ADJ, COA) tidak memakainya, jadi panggilan AI (lambat + memakai kuota harian/bulanan) dilewati.
  const butuhAi = !onlySheet || onlySheet === 'GL' || onlySheet === 'PNL CF';
  if (butuhAi && REPORTS_AI_ENABLED && ctx.managementClientId) {
    try {
      ai = await runReportsAiFill(data, { managementClientId: ctx.managementClientId, onProgress: ctx.onProgress });
    } catch {
      ai = undefined; // runReportsAiFill tidak melempar error, ini hanya pengaman tambahan
    }
  }
  const aiFilled: Record<string, number> = {};
  const wb = await buildReportsWorkbook({ ...ctx, data, ai, aiFilled }, onlySheet);

  const buffer = await wb.xlsx.writeBuffer();
  const blob = new Blob([buffer], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  const mm = (n: number) => String(n).padStart(2, '0');
  const periodPart = !onlySheet && ctx.startMonth && ctx.startMonth > 1 ? `${ctx.year}${mm(ctx.startMonth)}-${mm(ctx.endMonth)}` : `${ctx.year}${mm(ctx.endMonth)}`;
  a.download = `${onlySheet ? onlySheet.replace(/\s+/g, '_') : 'Financial_Statement'}_${namaFileAman(ctx.companyName)}_${periodPart}.xlsx`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
  const notice = describeAiResult(ai, aiFilled);
  const catKosong = aiFilled.CatKosong
    ? `${aiFilled.CatKosong} active account(s) have no Category in the COA${aiFilled.CatKosongFs ? ` (${aiFilled.CatKosongFs} asset/liability account(s) can shift the Balance Sheet / Cash Flow split)` : ''}: `
      + 'see the yellow cells in the COA sheet, fill them in Chart of Accounts, then download again.'
    : null;
  return [notice, catKosong].filter(Boolean).join(' ') || null;
}