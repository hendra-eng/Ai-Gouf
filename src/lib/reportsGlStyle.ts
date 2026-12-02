// Tampilan sheet "GL" (download General Ledger di halaman Reports) mengikuti warna brand aplikasi.
// Hanya mengubah TAMPILAN (warna, font, garis, format angka, pengaturan cetak); isi sel, rumus, dan posisi kolom
// TIDAK diubah, jadi rumus SUMIFS sheet TB (GL!B, GL!E, GL!I, GL!J) tetap aman.
// Dipanggil dari buildReportsWorkbook SETELAH polishHeaderRows / normalizeFonts / writeTitleBlock.

import type { Worksheet, Borders, Fill, Cell, Style } from 'exceljs';

// Palet brand aplikasi (src/styles/tailwind.css): nav, primary, tint.
const NAV = 'FF0E2F26';
const PRIMARY = 'FF0F7D4E';
const TINT = 'FFECFDF5';
const ZEBRA = 'FFF6FBF8';
const LINE = 'FFD1E7DD';
const OPENING = 'FFEEF3F0';
const TEXT = 'FF1F2937';
const MUTED = 'FF6B7280';
const AMBER = 'FFB45309';

const FONT_NAME = 'Calibri';
const BLACK = { style: 'thin', color: { argb: 'FF000000' } } as const;
const HAIR = { style: 'thin', color: { argb: LINE } } as const;

const NUM_2DP = '#,##0.00;[Red]\\(#,##0.00\\);"-"';
const DATE_FMT = 'dd\\-mmm\\-yyyy';

const solid = (argb: string): Fill => ({ type: 'pattern', pattern: 'solid', fgColor: { argb } });

/**
 * Terapkan gaya ke SATU sel dengan mengganti objek gayanya (bukan memutasi). Di exceljs sel-sel dengan gaya identik bisa
 * berbagi satu objek gaya, jadi `cell.fill = ...` bisa ikut mengubah sel lain.
 */
const sty = (cell: Cell, patch: Partial<Style>): void => { cell.style = { ...cell.style, ...patch }; };
const setNum = (cell: Cell, fmt: string): void => sty(cell, { numFmt: fmt });

const hasSolidFill = (f: unknown): boolean => {
  const x = f as { type?: string; pattern?: string } | undefined;
  return !!x && x.type === 'pattern' && x.pattern === 'solid';
};

export function styleGlSheet(
  ws: Worksheet,
  o: { headerRow: number; firstDataRow: number; lastCol: number; statusCol: number; titleRows: number },
): void {
  const { headerRow, firstDataRow, statusCol, titleRows } = o;
  const lastCol = statusCol; // sampai kolom Transaction Status
  const R1 = headerRow - 2; // baris cek selisih (J)
  const R2 = headerRow - 1; // baris subtotal Debit / Credit
  const sectionRow = headerRow + 1; // judul seksi (merge)

  ws.properties.tabColor = { argb: PRIMARY };
  ws.views = [{ state: 'frozen', xSplit: 3, ySplit: 0, topLeftCell: 'D1', activeCell: 'D1', showGridLines: false }];

  // ── Blok judul ─────────────────────────────────────────────────────────
  const set = (r: number, c: number, font: object, align?: object) => {
    const cell = ws.getCell(r, c);
    sty(cell, { font: { name: FONT_NAME, ...font } });
    if (align) sty(cell, { alignment: align });
  };
  set(1, 1, { size: 16, bold: true, color: { argb: NAV } }, { horizontal: 'left', vertical: 'middle' });
  set(2, 1, { size: 13, bold: true, color: { argb: PRIMARY } }, { horizontal: 'left', vertical: 'middle' });
  set(3, 1, { size: 10, color: { argb: TEXT } }, { horizontal: 'left', vertical: 'middle' });
  set(4, 1, { size: 9, italic: true, color: { argb: MUTED } }, { horizontal: 'left', vertical: 'top', wrapText: true });
  ws.getRow(1).height = 26;
  ws.getRow(2).height = 20;
  ws.getRow(3).height = 16;
  let width = 0;
  for (let c = 1; c <= 11; c++) width += ws.getColumn(c).width ?? 8.43;
  const desc = String(ws.getCell(4, 1).value ?? '');
  ws.getRow(4).height = Math.max(1, Math.ceil(desc.length / Math.max(width * 1.05, 20))) * 12.5 + 4;
  // Garis hijau tipis pemisah blok judul dan tabel (baris 5).
  for (let c = 1; c <= lastCol; c++) sty(ws.getCell(titleRows, c), { border: { bottom: { style: 'medium', color: { argb: PRIMARY } } } });

  // ── Baris bantu di atas header (cek selisih + subtotal) ────────────────
  for (let r = R1; r <= R2; r++) {
    for (let c = 1; c <= 12; c++) {
      const cell = ws.getCell(r, c);
      sty(cell, { border: {} });
      sty(cell, { fill: { type: 'pattern', pattern: 'none' } });
      sty(cell, { font: { name: FONT_NAME, size: 9, color: { argb: MUTED } } });
    }
  }
  // Sel bantu rumus (MONTH / XLOOKUP) tetap ada untuk TB, tetapi disembunyikan dari tampilan.
  setNum(ws.getCell(R2, 3), ';;;');
  setNum(ws.getCell(R2, 5), ';;;');
  const lbl = (r: number, text: string) => {
    const c = ws.getCell(r, 8);
    c.value = text;
    sty(c, { alignment: { horizontal: 'right', vertical: 'middle' } });
    sty(c, { font: { name: FONT_NAME, size: 9, bold: true, color: { argb: NAV } } });
  };
  lbl(R1, 'Check (Credit - Debit)');
  lbl(R2, 'Total (follows filter)');
  for (const col of [9, 10]) {
    const c = ws.getCell(R2, col);
    setNum(c, NUM_2DP);
    sty(c, { fill: solid(TINT) });
    sty(c, { font: { name: FONT_NAME, size: 10, bold: true, color: { argb: NAV } } });
    sty(c, { alignment: { horizontal: 'right', vertical: 'middle' } });
    sty(c, { border: { top: HAIR, bottom: { style: 'thin', color: { argb: PRIMARY } }, left: HAIR, right: HAIR } });
  }
  const chk = ws.getCell(R1, 10);
  setNum(chk, NUM_2DP);
  sty(chk, { alignment: { horizontal: 'right', vertical: 'middle' } });

  // ── Header tabel ───────────────────────────────────────────────────────
  const hdr = ws.getRow(headerRow);
  hdr.height = 30;
  for (let c = 1; c <= lastCol; c++) {
    const cell = hdr.getCell(c);
    sty(cell, { fill: solid(PRIMARY) });
    sty(cell, { font: { name: FONT_NAME, size: 10, bold: true, color: { argb: 'FFFFFFFF' } } });
    sty(cell, { alignment: { horizontal: c === 14 || c === 18 || c === 19 ? 'left' : 'center', vertical: 'middle', wrapText: true } });
    sty(cell, { border: { left: BLACK, right: BLACK, top: BLACK, bottom: BLACK } }); // header tetap bergaris hitam
  }

  // ── Judul seksi (merge A..T) ───────────────────────────────────────────
  const sec = ws.getCell(sectionRow, 1);
  if (sec.value) {
    ws.getRow(sectionRow).height = 22;
    sty(sec, { fill: solid(TINT) });
    sty(sec, { font: { name: FONT_NAME, size: 11, bold: true, color: { argb: NAV } } });
    sty(sec, { alignment: { horizontal: 'left', vertical: 'middle', indent: 1 } });
    sty(sec, { border: { top: BLACK, bottom: { style: 'medium', color: { argb: PRIMARY } }, left: BLACK, right: BLACK } });
  }

  // ── Baris data ─────────────────────────────────────────────────────────
  let prevCode: unknown;
  let n = 0;
  for (let r = firstDataRow; r <= ws.rowCount; r++) {
    const label = String(ws.getCell(r, 7).value ?? '');
    const isGrand = label === 'GRAND TOTAL';
    const isDiff = label.startsWith('Difference');

    if (isGrand || isDiff) {
      for (let c = 1; c <= 12; c++) {
        const cell = ws.getCell(r, c);
        sty(cell, {
          fill: solid(isGrand ? PRIMARY : TINT),
          font: { name: FONT_NAME, size: 10, bold: true, color: { argb: isGrand ? 'FFFFFFFF' : NAV } },
          border: isGrand
            ? { top: { style: 'medium', color: { argb: PRIMARY } }, bottom: { style: 'double', color: { argb: PRIMARY } } }
            : { bottom: { style: 'thin', color: { argb: PRIMARY } } },
          alignment: { horizontal: cell.alignment?.horizontal, vertical: 'middle' },
          ...(c === 9 || c === 10 ? { numFmt: NUM_2DP } : {}),
        });
      }
      ws.getRow(r).height = 20;
      continue;
    }
    if (typeof ws.getCell(r, 1).value !== 'number') continue; // baris kosong pemisah

    n += 1;
    const code = ws.getCell(r, 2).value;
    const newAccount = prevCode !== undefined && code !== prevCode;
    prevCode = code;
    const isOpening = label === 'Opening Balance';

    for (let c = 1; c <= lastCol; c++) {
      const cell = ws.getCell(r, c);
      const keepFill = hasSolidFill(cell.fill); // kuning (hasil AI / status belum posted) tetap
      const fill: Fill = keepFill
        ? (cell.fill as Fill)
        : isOpening ? solid(OPENING) : n % 2 === 0 ? solid(ZEBRA) : { type: 'pattern', pattern: 'none' };
      const bold = c === 2 || c === 11 || c === 12;
      let color = c === 1 ? MUTED : c === 2 ? NAV : TEXT;
      if (c === 12) color = cell.value === 'Cr' ? AMBER : PRIMARY;
      if (c === statusCol) color = /posted/i.test(String(cell.value ?? '')) ? PRIMARY : AMBER;
      const center = c === 1 || c === 2 || c === 4 || c === 5 || c === 12 || c === statusCol;
      const right = c === 9 || c === 10 || c === 11;
      sty(cell, {
        fill,
        font: { name: FONT_NAME, size: 10, bold: bold || (c === statusCol && !!cell.value), italic: isOpening, color: { argb: color } },
        border: {
          top: newAccount ? { style: 'medium', color: { argb: PRIMARY } } : HAIR, // pemisah antar akun
          bottom: HAIR,
        },
        alignment: { horizontal: center ? 'center' : right ? 'right' : 'left', vertical: 'top', wrapText: c === 7 || c === 8 },
        ...(c === 4 ? { numFmt: DATE_FMT } : {}),
        ...(right ? { numFmt: NUM_2DP } : {}),
      });
    }
  }

  // ── Pengaturan cetak ───────────────────────────────────────────────────
  ws.pageSetup = {
    orientation: 'landscape', paperSize: 9, fitToPage: true, fitToWidth: 1, fitToHeight: 0,
    printTitlesRow: `${headerRow}:${headerRow}`,
    margins: { left: 0.4, right: 0.4, top: 0.6, bottom: 0.6, header: 0.3, footer: 0.3 },
  };
  ws.headerFooter = { ...(ws.headerFooter ?? {}), oddFooter: '&L&8General Ledger&R&8Page &P of &N' };
}