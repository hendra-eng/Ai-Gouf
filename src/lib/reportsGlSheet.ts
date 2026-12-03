// Isi sheet "GL" untuk workbook Financial Statement (halaman Reports).
// Disalin dari workbook acuan PT_BIT_WS_Financial_Statement, sheet GL:
//   - 19 kolom A-S (kolom manual rekonsiliasi acuan yang selalu kosong sudah dibuang; kolom Notes untuk catatan manual tetap ada), header di baris 3 (tinggi 34,15), data mulai baris 5 (tanpa baris kosong setelah judul seksi)
//   - baris 1-2 = rumus bantu (cek selisih, total SUBTOTAL, contoh XLOOKUP/MONTH)
//   - baris judul seksi di kolom A (mis. "BANK BCA - JOURNAL") tebal & berborder
//   - kolom C = XLOOKUP nama akun dari sheet COA, E = MONTH(D), K = Balance (saldo berjalan per akun dari data), L = D/C (Dr/Cr)
//   - kolom A-B terkunci di kiri (baris atas tidak dikunci), autofilter di header, kolom N sampai R digrup (outline 1)
//   - kolom yang dirujuk sheet lain (TB: GL!B, GL!E, GL!I, GL!J) tetap di posisi semula
//
// TAHAP 1: yang dibawa hanya struktur + 10 baris CONTOH (seksi pertama acuan).
// Data transaksi sebenarnya diisi nanti dari General Ledger aplikasi.

import type { Worksheet, Borders, Alignment } from 'exceljs';
import { REPORT_FONT_NAME, REPORT_FONT_SIZE } from './reportsFormat';
import { addStatusColumn, STATUS_HEADER_EN } from './reportsStatus';

type Cell = string | number | null | { formula: string };
export type GlCell = Cell;

// Urutan: identitas baris (No, COA, AKUN) -> kapan (Tanggal, MONTH) -> nomor jurnal -> uraian -> nominal -> klasifikasi -> detail tambahan.
// Kolom B (COA), E (MONTH), I (Debit), J (Credit) TIDAK boleh pindah: dirujuk rumus SUMIFS sheet TB.
export const GL_HEADERS = [
  'No', 'COA', 'Account Name', 'Transaction Date', 'MONTH', 'Ref No.', 'Description', 'Supplier/Customer',
  'Debit', 'Credit', 'Balance', 'D/C', 'Category', 'Bank', 'Payment ID', 'Order ID',
  'Refund', 'Room No./Recon No.', 'Notes',
] as const;

// Lebar kolom disesuaikan isi tiap kolom (urutan sudah disusun ulang dari template acuan).
const COL_WIDTHS = [
  6.29, 14, 28.86, 12, 9.86, 19.71, 52.29, 28.57, 16, 16, 18, 7, 15.43, 14, 31.14, 36,
  12, 30, 28,
];
// Header yang rata kiri: Bank (N), Room No./Recon No. (R), dan Notes (S). Lainnya tengah.
const HEADER_LEFT = new Set([14, 18, 19]);
// Kolom yang digrup (outline level 1): N sampai R (kolom 14-18), yaitu detail tambahan yang sering kosong.
const OUTLINE_COLS = new Set([14, 15, 16, 17, 18]);

const NUM_ACCT = '_(* #,##0_);_(* \\(#,##0\\);_(* "-"??_);_(@_)';
const NUM_2DP = '_-* #,##0.00_-;\\-* #,##0.00_-;_-* "-"??_-;_-@_-';
const DATE_FMT = '[$-409]d\\-mmm\\-yy;@';

const HEADER_GREEN = 'FF385623'; // accent6 (70AD47) gelap 50%, sama dengan acuan
const thin = { style: 'thin' } as const;
const BORDER: Partial<Borders> = { left: thin, right: thin, top: thin, bottom: thin };
const FONT = { name: REPORT_FONT_NAME, size: REPORT_FONT_SIZE };

// Data langsung di bawah judul seksi (baris 4), tanpa baris kosong di antaranya.
/** Baris data pertama (sebelum digeser blok judul). */
export const FIRST_DATA_ROW = 5;

// Contoh: 10 baris pertama seksi "BANK BCA - JOURNAL" (kolom A-O).
const SAMPLE: Cell[][] = [
  [1001, 1104, { formula: "_xlfn.XLOOKUP(B6,COA!A:A,COA!B:B)" }, "BCA", 1, "2026-01-05", "Xendit Payout-Incoming", "SINAR DIGITAL TERD", 0, 7430000, { formula: "I6-J6" }, "BCA/1/2026/1001", "20260105-7430000-SINAR -2", "Internal Transfer", "Transfer"],
  [1002, 6101, { formula: "_xlfn.XLOOKUP(B7,COA!A:A,COA!B:B)" }, "BCA", 1, "2026-01-05", "Marketing-Google Ads", "PT GOOGLE INDONESIA", 7000000, 0, { formula: "I7-J7" }, "BCA/1/2026/1002", "20260105-7000000-PT GOO-3", "OPEX", "OPEX"],
  [1003, 6301, { formula: "_xlfn.XLOOKUP(B8,COA!A:A,COA!B:B)" }, "BCA", 1, "2026-01-05", "Fee-Fee", "PT GOOGLE INDONESIA", 2500, 0, { formula: "I8-J8" }, "BCA/1/2026/1003", "20260105-2500-PT GOO-4", "OPEX", "OPEX"],
  [1004, 4137, { formula: "_xlfn.XLOOKUP(B9,COA!A:A,COA!B:B)" }, "BCA", 1, "2026-01-06", "Tour Income-Bali tour", "ELIZAVETA KONIUKHO", 0, 330000, { formula: "I9-J9" }, "BCA/1/2026/1004", "20260106-330000-ELIZAV-5", "O-46028-04", "Income"],
  [1005, 1104, { formula: "_xlfn.XLOOKUP(B10,COA!A:A,COA!B:B)" }, "BCA", 1, "2026-01-06", "Xendit Payout-Incoming", "SINAR DIGITAL TERD", 0, 1972674, { formula: "I10-J10" }, "BCA/1/2026/1005", "20260106-1972674-SINAR -6", "Internal Transfer", "Transfer"],
  [1006, 6204, { formula: "_xlfn.XLOOKUP(B11,COA!A:A,COA!B:B)" }, "BCA", 1, "2026-01-07", "Healty BPJS January ", "HERMINA HARYATI", 450000, 0, { formula: "I11-J11" }, "BCA/1/2026/1006", "20260107-1981000-HERMIN-7", "OPEX", "OPEX"],
  [1006, 6204, { formula: "_xlfn.XLOOKUP(B12,COA!A:A,COA!B:B)" }, "BCA", 1, "2026-01-07", "Social Sencontry BPJS", "HERMINA HARYATI", 595120, null, { formula: "I12-J12" }, "BCA/1/2026/1006", "20260107-1981000-HERMIN-7", "OPEX", "OPEX"],
  [1006, 2300, { formula: "_xlfn.XLOOKUP(B13,COA!A:A,COA!B:B)" }, "BCA", 1, "2026-01-07", "Income Tax December 2025", "HERMINA HARYATI", 185875, null, { formula: "I13-J13" }, "BCA/1/2026/1006", "20260107-1981000-HERMIN-7", "OPEX", "OPEX"],
  [1006, 6401, { formula: "_xlfn.XLOOKUP(B14,COA!A:A,COA!B:B)" }, "BCA", 1, "2026-01-07", "Tax Service", "HERMINA HARYATI", 750000, null, { formula: "I14-J14" }, "BCA/1/2026/1006", "20260107-1981000-HERMIN-7", "OPEX", "OPEX"],
  [1006, 6204, { formula: "_xlfn.XLOOKUP(B15,COA!A:A,COA!B:B)" }, "BCA", 1, "2026-01-07", "Rounding", "HERMINA HARYATI", 5, null, { formula: "I15-J15" }, "BCA/1/2026/1006", "20260107-1981000-HERMIN-7", "OPEX", "OPEX"],
];

// Format per kolom data (A-P): [format angka, rata]
const DATA_FMT: Record<number, [string | undefined, Partial<Alignment>['horizontal']]> = {
  2: [undefined, 'center'], 3: [undefined, 'left'], 4: [DATE_FMT, 'center'], 5: [undefined, 'center'],
  6: [undefined, 'left'], 7: [undefined, 'left'], 8: [undefined, 'left'],
  9: [NUM_ACCT, 'right'], 10: [NUM_ACCT, 'right'], 11: [NUM_ACCT, 'right'],
  12: [undefined, 'center'], 13: [undefined, 'left'], 14: [undefined, 'left'], 15: [undefined, undefined], 16: [undefined, undefined],
};

const MONTH_EN_UP = ['JANUARY', 'FEBRUARY', 'MARCH', 'APRIL', 'MAY', 'JUNE', 'JULY', 'AUGUST', 'SEPTEMBER', 'OCTOBER', 'NOVEMBER', 'DECEMBER'];

/**
 * Judul seksi sheet GL mengikuti periode yang dipilih pengguna (bulan + tahun):
 *   1 bulan            -> "GENERAL LEDGER - JUNI 2026"
 *   beda bulan, 1 tahun -> "GENERAL LEDGER - JUNI - AGUSTUS 2026"
 *   beda tahun          -> "GENERAL LEDGER - DESEMBER 2025 - FEBRUARI 2026"
 * Tanpa startDate/endDate (workbook penuh) = Januari s.d. bulan akhir pada tahun buku.
 */
export function glSectionTitle(p: { year: number; endMonth: number; startDate?: string; endDate?: string }): string {
  const sy = p.startDate ? Number(p.startDate.slice(0, 4)) : p.year;
  const sm = p.startDate ? Number(p.startDate.slice(5, 7)) : 1;
  const ey = p.endDate ? Number(p.endDate.slice(0, 4)) : p.year;
  const em = p.endDate ? Number(p.endDate.slice(5, 7)) : p.endMonth;
  const bulan = (m: number) => MONTH_EN_UP[m - 1] ?? '';
  let range: string;
  if (sy === ey && sm === em) range = `${bulan(sm)} ${sy}`;
  else if (sy === ey) range = `${bulan(sm)} - ${bulan(em)} ${sy}`;
  else range = `${bulan(sm)} ${sy} - ${bulan(em)} ${ey}`;
  return `GENERAL LEDGER - ${range}`;
}

/** `rows` = baris transaksi dari aplikasi (kolom A-P); default kosong (template hanya header). SAMPLE di atas hanya contoh acuan. */
export function fillGlSheet(
  ws: Worksheet, rows: Cell[][] = [], top = 0, statuses: string[] = [],
  /** Mode file 1 sheet (sheet COA tidak ikut): nama akun per baris ditulis sebagai teks, bukan XLOOKUP ke COA. */
  names?: string[],
  /** Teks judul seksi (baris 4); default mengikuti glSectionTitle dari pemanggil. */
  sectionTitle = 'GENERAL LEDGER',
  /** Indeks baris (di `rows`) yang disembunyikan karena di luar periode: tidak ikut total yang tampil. */
  hidden: number[] = [],
): void {
  // `top` = jumlah baris judul di atas sheet; semua baris template digeser sebesar ini.
  const R1 = 1 + top;
  const R2 = 2 + top;
  const R3 = 3 + top;
  const R4 = 4 + top;
  const FIRST = FIRST_DATA_ROW + top;
  const lastRow = rows.length ? FIRST + rows.length - 1 : R3;
  const r2 = (n: number) => Math.round(n * 100) / 100;
  // Total Debit / Credit seluruh baris data (dipakai sebagai hasil tersimpan rumus, supaya angka tampil juga di Protected View / preview).
  const sumCol = (idx: number) => r2(rows.reduce((t, r) => t + (Number(r[idx]) || 0), 0));
  const totalDebit = sumCol(8);
  const totalCredit = sumCol(9);
  // Total yang tampil = hanya baris yang terlihat (SUBTOTAL 109 mengabaikan baris tersembunyi dan baris terfilter).
  const hiddenSet = new Set(hidden);
  const sumVisible = (idx: number) => r2(rows.reduce((t, r, i) => (hiddenSet.has(i) ? t : t + (Number(r[idx]) || 0)), 0));
  const visDebit = sumVisible(8);
  const visCredit = sumVisible(9);
  ws.columns = COL_WIDTHS.map((width, i) => ({ width, outlineLevel: OUTLINE_COLS.has(i + 1) ? 1 : 0 }));

  // ── Baris 1-2: rumus bantu ───────────────────────────────────────────────
  const j1 = ws.getCell(`J${R1}`);
  j1.value = { formula: `J${R2}-I${R2}`, result: r2(visCredit - visDebit) };
  j1.numFmt = NUM_ACCT;
  j1.font = FONT;

  const c2 = ws.getCell(`C${R2}`);
  if (!names) c2.value = { formula: `_xlfn.XLOOKUP(B${R2},COA!A:A,COA!B:B)` }; // file 1 sheet: sel bantu ini dibiarkan kosong
  c2.fill = { type: 'pattern', pattern: 'solid', fgColor: { argb: 'FFFFFF00' } };
  c2.border = BORDER;
  c2.alignment = { horizontal: 'left' };
  c2.font = FONT;

  const e2 = ws.getCell(`E${R2}`);
  e2.value = { formula: `MONTH(D${R2})` };
  e2.border = BORDER;
  e2.alignment = { horizontal: 'center' };
  e2.font = FONT;

  for (const colLetter of ['I', 'J']) {
    const c = ws.getCell(`${colLetter}${R2}`);
    // Rentang berakhir di baris data terakhir (bukan sampai dasar sheet) supaya baris Grand Total di bawah data tidak ikut terhitung.
    c.value = { formula: `SUBTOTAL(109,${colLetter}${FIRST}:${colLetter}${rows.length ? lastRow : 1048576})`, result: colLetter === 'I' ? visDebit : visCredit };
    c.numFmt = NUM_ACCT;
    c.border = BORDER;
    c.font = FONT;
  }

  // Kotak baris 2 (di atas header): garis pinggir hitam di semua kolom A sampai L (D/C).
  for (let col = 1; col <= 12; col++) {
    const c = ws.getCell(R2, col);
    c.border = BORDER;
    if (!c.font) c.font = FONT;
  }

  // ── Baris 3: header ──────────────────────────────────────────────────────
  const header = ws.getRow(R3);
  header.height = 34.15;
  GL_HEADERS.forEach((h, i) => {
    const c = header.getCell(i + 1);
    const col = i + 1;
    c.value = h;
    c.alignment = { horizontal: HEADER_LEFT.has(col) ? 'left' : 'center', vertical: 'middle', wrapText: true };
    c.font = { ...FONT, bold: true, color: { argb: 'FFFFFFFF' } };
    c.fill = { type: 'pattern', pattern: 'solid', fgColor: { argb: HEADER_GREEN } };
    c.border = BORDER;
  });

  // ── Baris 4: judul seksi ─────────────────────────────────────────────────
  // Template kosong: tanpa judul seksi; baris 4 baru dipakai kalau ada data dari aplikasi.
  if (rows.length) {
    // Sampai kolom Transaction Status (T) juga, supaya baris judul seksi tidak bolong di pojok kanan.
    for (let col = 1; col <= GL_HEADERS.length + 1; col++) {
      const c = ws.getCell(R4, col);
      c.border = BORDER;
      c.font = FONT;
    }
    const sec = ws.getCell(`A${R4}`);
    sec.value = sectionTitle;
    sec.font = { ...FONT, bold: true };
    sec.alignment = { horizontal: 'left', vertical: 'middle' };
    // Judul seksi digabung dari kolom A sampai ujung kanan (T, Transaction Status) supaya baris paling atas tabel bersih.
    ws.mergeCells(R4, 1, R4, GL_HEADERS.length + 1);
  }

  // ── Baris data contoh ────────────────────────────────────────────────────
  rows.forEach((row, idx) => {
    const r = FIRST + idx;
    row.forEach((raw, i) => {
      const col = i + 1;
      const c = ws.getCell(r, col);
      let v: Cell | Date = raw;
      if (col === 4 && typeof raw === 'string') v = new Date(`${raw}T00:00:00Z`);
      if (v !== null) c.value = v as never;
      const [nf, h] = DATA_FMT[col] ?? [undefined, undefined];
      if (nf) c.numFmt = nf;
      c.alignment = h ? { horizontal: h } : {};
      c.border = BORDER;
      c.font = { ...FONT, bold: col === 1 };
    });
    // Rumus yang pola barisnya sama di seluruh sheet acuan.
    ws.getCell(r, 3).value = names ? (names[idx] ?? '') : { formula: `_xlfn.XLOOKUP(B${r},COA!A:A,COA!B:B)` };
    // Balance (K) + D/C (L) = saldo berjalan per akun dari data, ditulis sebagai nilai (bukan rumus) supaya tampil juga di Protected View / preview.
  });


  // Kolom Q-S (Refund, Room No./Recon No., Notes): tabel yang sama (garis & font); Refund/No Kamar terisi hanya bila tertulis di keterangan transaksi, Notes untuk catatan manual.
  for (let r = FIRST; r <= lastRow; r++) {
    for (let col = 17; col <= GL_HEADERS.length; col++) {
      const c = ws.getCell(r, col);
      c.border = BORDER;
      c.font = FONT;
    }
  }

  // ── Total keseluruhan di bawah data ──────────────────────────────────────
  // Dua baris, satu baris kosong di bawah tabel (di luar rentang autofilter, jadi tidak ikut terfilter/terurut):
  //   GRAND TOTAL  = SUBTOTAL(9, ...) -> mengikuti filter (mis. filter Bank = Bank BNI -> total bank itu saja).
  //   Difference   = SUM Debit - SUM Credit seluruh baris (tidak terpengaruh filter) + status Balanced / Not balanced.
  // Kolom B/E di baris ini kosong, jadi tidak tertangkap SUMIFS sheet TB.
  if (rows.length) {
    const T1 = lastRow + 2;
    const T2 = lastRow + 3;
    const diff = r2(totalDebit - totalCredit);
    const fill = { type: 'pattern', pattern: 'solid', fgColor: { argb: 'FFE2EFDA' } } as const;
    for (const r of [T1, T2]) {
      for (let col = 1; col <= 12; col++) {
        const c = ws.getCell(r, col);
        c.border = BORDER;
        c.fill = fill;
        c.font = { ...FONT, bold: true };
      }
    }
    const label = (r: number, text: string) => {
      const c = ws.getCell(r, 7);
      c.value = text;
      c.alignment = { horizontal: 'right' };
    };
    label(T1, 'GRAND TOTAL');
    label(T2, 'Difference (Debit - Credit, all rows)');
    const money = (r: number, col: number, v: { formula: string; result: number }) => {
      const c = ws.getCell(r, col);
      c.value = v;
      c.numFmt = NUM_ACCT;
      c.alignment = { horizontal: 'right' };
    };
    money(T1, 9, { formula: `SUBTOTAL(109,I${FIRST}:I${lastRow})`, result: visDebit });
    money(T1, 10, { formula: `SUBTOTAL(109,J${FIRST}:J${lastRow})`, result: visCredit });
    money(T2, 9, { formula: `SUM(I${FIRST}:I${lastRow})-SUM(J${FIRST}:J${lastRow})`, result: diff });
    const status = ws.getCell(T2, 10);
    status.value = { formula: `IF(ABS(I${T2})<0.005,"Balanced","Not balanced")`, result: Math.abs(diff) < 0.005 ? 'Balanced' : 'Not balanced' };
    status.alignment = { horizontal: 'center' };
  }

  // ── Tampilan ─────────────────────────────────────────────────────────────
  // Hanya kolom A-B (No, COA) yang terkunci di kiri; baris atas TIDAK dikunci
  // supaya header & baris 1-2 ikut bergulir saat di-scroll.
  ws.views = [{ state: 'frozen', xSplit: 2, ySplit: 0, topLeftCell: 'C1', activeCell: 'C4', showGridLines: false }];
  ws.autoFilter = `A${R3}:${ws.getColumn(GL_HEADERS.length).letter}${lastRow}`;

  // Kolom T "Transaction Status": status tiap baris jurnal di aplikasi (Draft / Pending / Approved / Posted).
  addStatusColumn(ws, { col: GL_HEADERS.length + 1, headerRow: R3, firstDataRow: FIRST, values: statuses, header: STATUS_HEADER_EN });
  ws.properties.tabColor = { argb: 'FF92D050' };
}