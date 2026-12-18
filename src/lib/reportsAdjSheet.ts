// Isi sheet "ADJ" untuk workbook Financial Statement (halaman Reports).
//
// Sumber: GET /api/v1/reports/adjustment (jurnal Journal Entry bertanda "Adjusting entry", semua status).
// Jurnal penyesuaian TIDAK ikut di sheet GL (baris is_adjustment dibuang di reportsData.glSheetRows),
// jadi kolom ADJ di sheet TB (SUMIFS ke ADJ!I / ADJ!J) tidak menghitung dua kali.
//
// Kolom A-O mengikuti header template (No, COA, Keterangan COA, Bank, Month, Tanggal, Keterangan, Supplier/Customer,
// Debit, Kredit, Balance, Voucher Bantu, Payment ID, Order ID, Category). Kolom P = Status Transaksi. (Kolom Check Weda dibuang: selalu kosong.)

import type { Worksheet, Borders, Alignment } from 'exceljs';
import { REPORT_FONT_NAME, REPORT_FONT_SIZE } from './reportsFormat';
import { addStatusColumn } from './reportsStatus';

export type AdjCell = string | number | null | { formula: string };

const NUM_ACCT = '_(* #,##0_);_(* \\(#,##0\\);_(* "-"??_);_(@_)';
const DATE_FMT = '[$-409]d\\-mmm\\-yy;@';
const thin = { style: 'thin' } as const;
const BORDER: Partial<Borders> = { left: thin, right: thin, top: thin, bottom: thin };
const FONT = { name: REPORT_FONT_NAME, size: REPORT_FONT_SIZE };
const LAST_COL = 15; // O = Category

const DATA_FMT: Record<number, [string | undefined, Partial<Alignment>['horizontal']]> = {
  1: [undefined, 'center'], 2: [undefined, 'center'], 3: [undefined, 'left'], 4: [undefined, 'left'], 5: [undefined, 'center'],
  6: [DATE_FMT, 'center'], 7: [undefined, 'left'], 8: [undefined, 'left'],
  9: [NUM_ACCT, 'right'], 10: [NUM_ACCT, 'right'], 11: [NUM_ACCT, 'right'],
};

/**
 * `top` = jumlah baris judul di atas sheet. Header sudah ada (dari template, baris 3+top);
 * di sini ditambah judul seksi (baris 4+top), baris data, dan kolom Status Transaksi (Q).
 * Tanpa baris (template kosong) = hanya header + kolom status kosong.
 */
/**
 * Dipanggil SETELAH styleReportSheet: penata gaya umum memperlakukan semua baris berisi sebagai baris data (font biasa, rata kiri),
 * jadi dua baris total di bawah tabel ditata ulang di sini (tebal, label rata kanan, angka rata kanan).
 */
export function styleAdjTotalRows(ws: Worksheet): void {
  for (let r = ws.rowCount; r >= 1; r--) {
    const label = ws.getCell(r, 8).value;
    if (typeof label !== 'string' || !(label === 'GRAND TOTAL' || label.startsWith('Difference'))) continue;
    for (let col = 1; col <= 12; col++) {
      const c = ws.getCell(r, col);
      c.font = { ...FONT, bold: true };
      c.border = BORDER;
      c.fill = { type: 'pattern', pattern: 'solid', fgColor: { argb: 'FFE2EFDA' } };
      c.alignment = col === 8 || col === 9 ? { horizontal: 'right', vertical: 'middle' } : col === 10 ? { horizontal: 'center', vertical: 'middle' } : {};
    }
    ws.getRow(r).height = 20;
  }
}

export function fillAdjSheet(
  ws: Worksheet, rows: AdjCell[][] = [], top = 0, statuses: string[] = [],
  /** Mode file 1 sheet (sheet COA tidak ikut): nama akun per baris ditulis sebagai teks, bukan XLOOKUP ke COA. */
  names?: string[],
  /** Indeks baris (di `rows`) yang disembunyikan karena di luar periode: tidak ikut GRAND TOTAL yang tampil. */
  hidden: number[] = [],
): number {
  const HEADER = 3 + top;
  const SECTION = 4 + top;
  const FIRST = 5 + top;

  if (rows.length) {
    for (let col = 1; col <= LAST_COL; col++) {
      const c = ws.getCell(SECTION, col);
      c.border = BORDER;
      c.font = FONT;
    }
    const sec = ws.getCell(SECTION, 1);
    sec.value = 'JURNAL PENYESUAIAN - SEMUA STATUS TRANSAKSI';
    sec.font = { ...FONT, bold: true };
  }

  rows.forEach((row, idx) => {
    const r = FIRST + idx;
    for (let col = 1; col <= LAST_COL; col++) {
      const raw = row[col - 1] ?? null;
      const c = ws.getCell(r, col);
      let v: AdjCell | Date = raw;
      if (col === 6 && typeof raw === 'string' && raw) v = new Date(`${raw}T00:00:00Z`);
      if (v !== null && v !== '') c.value = v as never;
      const [nf, h] = DATA_FMT[col] ?? [undefined, undefined];
      if (nf) c.numFmt = nf;
      c.alignment = h ? { horizontal: h } : {};
      c.border = BORDER;
      c.font = { ...FONT, bold: col === 1 };
    }
    // Nama akun dari sheet COA; Balance = Debit - Kredit (pola sama dengan GL).
    ws.getCell(r, 3).value = names ? (names[idx] ?? '') : { formula: `_xlfn.XLOOKUP(B${r},COA!A:A,COA!B:B,"")` };
    ws.getCell(r, 11).value = { formula: `I${r}-J${r}` };
  });

  const lastRow = rows.length ? FIRST + rows.length - 1 : HEADER;
  ws.autoFilter = `A${HEADER}:O${lastRow}`;

  // ── Total keseluruhan di bawah data (sama seperti sheet GL) ───────────────
  // Dua baris, satu baris kosong di bawah tabel (di luar autofilter). Kolom B/E di baris ini kosong, jadi tidak tertangkap SUMIFS sheet TB.
  //   GRAND TOTAL = SUBTOTAL(109, ...) -> mengikuti filter dan baris yang disembunyikan (periode terpilih).
  //   Difference  = SUM Debit - SUM Kredit seluruh baris + status Balanced / Not balanced.
  if (rows.length) {
    const T1 = lastRow + 2;
    const T2 = lastRow + 3;
    const r2 = (n: number) => Math.round(n * 100) / 100;
    const hiddenSet = new Set(hidden);
    const sum = (idx: number, visibleOnly: boolean) => r2(rows.reduce((t, r, i) => (visibleOnly && hiddenSet.has(i) ? t : t + (Number(r[idx]) || 0)), 0));
    const diff = r2(sum(8, false) - sum(9, false));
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
      const c = ws.getCell(r, 8);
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
    money(T1, 9, { formula: `SUBTOTAL(109,I${FIRST}:I${lastRow})`, result: sum(8, true) });
    money(T1, 10, { formula: `SUBTOTAL(109,J${FIRST}:J${lastRow})`, result: sum(9, true) });
    money(T2, 9, { formula: `SUM(I${FIRST}:I${lastRow})-SUM(J${FIRST}:J${lastRow})`, result: diff });
    const status = ws.getCell(T2, 10);
    status.value = { formula: `IF(ABS(I${T2})<0.005,"Balanced","Not balanced")`, result: Math.abs(diff) < 0.005 ? 'Balanced' : 'Not balanced' };
    status.alignment = { horizontal: 'center' };
  }
  addStatusColumn(ws, { col: LAST_COL + 1, headerRow: HEADER, firstDataRow: FIRST, values: statuses });
  return lastRow;
}
