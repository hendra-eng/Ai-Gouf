// Isi sheet "JR" (Journal Report) untuk download Excel dari halaman Reports > Journal Report.
// Dibuat dengan alur yang sama seperti sheet COA / GL / TB (blok judul, header hijau, tanpa garis tepi, lebar kolom seragam),
// jadi tampilannya sama dengan file Financial Statement. Satu baris = satu baris jurnal (debit / kredit); data jurnal
// yang sama (nomor, tanggal, sumber, status) diulang di tiap barisnya supaya mudah difilter di Excel.
// Sheet ini hanya dibuat saat didownload sendiri (standaloneOnly), tidak ikut di workbook Financial Statement.

import type { Worksheet } from 'exceljs';
import { REPORT_FONT_NAME, REPORT_FONT_SIZE, HEADER_FILL_ARGB } from './reportsFormat';
import { addStatusColumn } from './reportsStatus';

/** [Tanggal YYYY-MM-DD, No. Jurnal, Sumber, Tipe, Kode Akun, Nama Akun, Keterangan, Debit, Kredit] */
export type JournalCell = string | number | null;

export const JR_HEADERS = ['Date', 'Journal No.', 'Source', 'Type', 'Account No', 'Account Name', 'Description', 'Debit', 'Credit'] as const;
export const JR_COL_STATUS = JR_HEADERS.length + 1;

const NUM_ACCT = '_(* #,##0.00_);_(* \\(#,##0.00\\);_(* "-"??_);_(@_)';
const DATE_FMT = 'dd\\-mmm\\-yyyy';

/** `top` = jumlah baris blok judul di atas sheet. Header di baris (2 + top), data mulai tepat di bawahnya. */
export function fillJournalSheet(ws: Worksheet, rows: JournalCell[][] = [], top = 0, statuses: string[] = []): void {
  const HDR = 2 + top;
  const FIRST = HDR + 1;
  const font = { name: REPORT_FONT_NAME, size: REPORT_FONT_SIZE };

  JR_HEADERS.forEach((h, i) => {
    const cell = ws.getCell(HDR, i + 1);
    cell.value = h;
    cell.font = { ...font, bold: true, color: { argb: 'FFFFFFFF' } };
    cell.fill = { type: 'pattern', pattern: 'solid', fgColor: { argb: HEADER_FILL_ARGB } };
    cell.alignment = { horizontal: 'center', vertical: 'middle', wrapText: true };
  });

  rows.forEach((row, idx) => {
    const r = FIRST + idx;
    row.forEach((raw, i) => {
      if (raw === null || raw === '') return;
      const cell = ws.getCell(r, i + 1);
      // Tanggal ditulis sebagai tanggal Excel asli (bukan teks), supaya bisa diurutkan dan difilter.
      cell.value = i === 0 && typeof raw === 'string' ? new Date(`${raw}T00:00:00Z`) : raw;
      cell.font = font;
      if (i === 0) cell.numFmt = DATE_FMT;
      if (i === 7 || i === 8) cell.numFmt = NUM_ACCT;
    });
  });

  const last = FIRST + rows.length - 1;
  // Baris total di bawah tabel (kolom Debit dan Kredit).
  if (rows.length) {
    const t = last + 1;
    ws.getCell(t, 6).value = 'GRAND TOTAL';
    for (const c of [8, 9]) {
      const L = c === 8 ? 'H' : 'I';
      const cell = ws.getCell(t, c);
      cell.value = { formula: `SUM(${L}${FIRST}:${L}${last})` };
      cell.numFmt = NUM_ACCT;
    }
    for (let c = 1; c <= 9; c++) ws.getCell(t, c).font = { ...font, bold: true };
  }

  ws.views = [{ state: 'frozen', xSplit: 0, ySplit: HDR, topLeftCell: `A${FIRST}`, activeCell: `A${FIRST}` }];
  ws.autoFilter = `A${HDR}:I${Math.max(last, HDR)}`;

  addStatusColumn(ws, { col: JR_COL_STATUS, headerRow: HDR, firstDataRow: FIRST, values: statuses });
}
