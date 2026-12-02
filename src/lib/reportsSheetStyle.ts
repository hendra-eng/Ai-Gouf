// Tampilan bersama untuk sheet COA, ADJ, TB, BS, dan PNL CF (download Excel di halaman Reports).
// Mengikuti persis tampilan sheet GL (reportsGlStyle.ts): Calibri, header hijau primary aplikasi, zebra hijau muda,
// garis horizontal tipis, format angka #,##0.00 (negatif merah dalam kurung), gridlines mati, pengaturan cetak, dan footer.
//
// Hanya mengubah TAMPILAN. Isi sel, rumus, posisi kolom, filter, dan merge TIDAK diubah, jadi rumus antar sheet tetap aman.
// Dipanggil dari buildReportsWorkbook SETELAH polishHeaderRows / normalizeFonts / writeTitleBlock.

import type { Worksheet, Fill, Cell, Style } from 'exceljs';

const NAV = 'FF0E2F26';
const PRIMARY = 'FF0F7D4E';
const TINT = 'FFECFDF5';
const ZEBRA = 'FFF6FBF8';
const LINE = 'FFD1E7DD';
const LABEL = 'FFD7EDE2'; // judul kelompok (ASSETS, REVENUE, ...)
const TEXT = 'FF1F2937';
const MUTED = 'FF6B7280';
const WHITE = 'FFFFFFFF';

// Warna lama dari template (dibuat di reportsStatementSheets.ts / reportsTbSheet.ts / header lama).
const OLD_LABEL = 'FFE2EFDA';
const OLD_TOTAL = 'FFF2F2F2';
const OLD_HEADER = 'FF385623';

const FONT_NAME = 'Calibri';
const BLACK = { style: 'thin', color: { argb: 'FF000000' } } as const;
const HAIR = { style: 'thin', color: { argb: LINE } } as const;
const GRID = { style: 'thin', color: { argb: 'FF9DB8AA' } } as const; // garis kotak tabel (opsi gridBorders)
const NUM_2DP = '#,##0.00;[Red]\\(#,##0.00\\);"-"';
const DATE_FMT = 'dd\\-mmm\\-yyyy';

const solid = (argb: string): Fill => ({ type: 'pattern', pattern: 'solid', fgColor: { argb } });
const NO_FILL: Fill = { type: 'pattern', pattern: 'none' };

/** Ganti objek gaya sel (bukan memutasi): di exceljs sel dengan gaya identik bisa berbagi satu objek gaya. */
const sty = (cell: Cell, patch: Partial<Style>): void => { cell.style = { ...cell.style, ...patch }; };

const solidArgb = (f: unknown): string | null => {
  const x = f as { type?: string; pattern?: string; fgColor?: { argb?: string } } | undefined;
  return x && x.type === 'pattern' && x.pattern === 'solid' && x.fgColor?.argb ? x.fgColor.argb : null;
};

/** Baris total utama (digarisi tebal, latar hijau primary, teks putih). */
const GRAND_RE = /^(TOTAL ASSETS?$|TOTAL LIABILITAS DAN EKUITAS|PROFIT ?\/? ?\(LOSS\)|SALDO KAS AKHIR|TOTAL DEBET)/i;
/** Baris pengecekan (CONTROL, SELISIH ...): latar hijau muda. */
const CHECK_RE = /^(CONTROL|SELISIH)/i;

export interface ReportStyleOptions {
  /** Nama sheet untuk footer cetak, mis. "Trial Balance". */
  footerName: string;
  /** Baris header (1 atau 2 tingkat). */
  headerRows: number[];
  /** Kolom terakhir tabel (termasuk kolom Status Transaksi). Kolom header yang lebih ke kanan ikut diwarnai bila berisi teks. */
  lastCol: number;
  /** Kolom kode akun dan kolom label judul/total. */
  codeCol: number;
  /** Kolom yang rata tengah / rata kiri. Kolom lain di tabel dianggap angka (rata kanan, #,##0.00). */
  centerCols: number[];
  leftCols: number[];
  /** Kolom tanggal (format dd-mmm-yyyy), jika ada. */
  dateCols?: number[];
  /** Kolom teks panjang yang di-wrap. */
  wrapCols?: number[];
  /** Kolom awal dan akhir teks blok judul (sama dengan SheetTitle.firstCol / lastCol). */
  titleFirstCol: number;
  titleLastCol: number;
  /** Jumlah baris blok judul (TITLE_BLOCK_ROWS). */
  titleRows: number;
  /** Kolom yang dikunci di kiri tetap dipertahankan; kolom ini dicetak berulang di tiap halaman. */
  printTitleCols?: string;
  /** true = TB: kertas A3 dan lebar 2 halaman karena sangat lebar. */
  wide?: boolean;
  /** Baris judul seksi (merge) di bawah header, mis. ADJ. */
  sectionRow?: number;
  /** true = ADJ: dua baris di atas header berisi subtotal Debit/Credit (diberi label, bukan disembunyikan). */
  summaryRows?: boolean;
  /** Kolom yang di template acuan tersembunyi tetapi harus tampil (mis. Status Transaksi di PNL CF). Hanya dibuka bila header-nya berisi teks. */
  showCols?: number[];
  /** Lebar minimum kolom angka. */
  minNumWidth?: number;
  /** true = semua sel di bawah header (termasuk baris pemisah dan baris total) diberi garis kotak penuh seperti tabel. */
  gridBorders?: boolean;
  /**
   * true = header 2 baris dipisah: baris atas untuk judul kolom (tinggi, teks turun ke bawah, kolom cukup lebar sehingga tidak terpotong),
   * baris bawah khusus untuk tombol dropdown filter.
   */
  filterRow?: boolean;
}

export function styleReportSheet(ws: Worksheet, o: ReportStyleOptions): void {
  const hdrFirst = o.headerRows[0];
  const hdrLast = o.headerRows[o.headerRows.length - 1];

  // Kolom terakhir efektif: ikut kolom header berisi teks di kanan lastCol (mis. kolom Notes PNL CF).
  let lastCol = o.lastCol;
  for (let c = o.lastCol + 1; c <= o.lastCol + 3; c++) if (ws.getCell(hdrFirst, c).value) lastCol = c;
  // Kolom awal tabel = kolom awal filter (kolom bantu di kiri tabel, mis. LPK / CALK, tetap tampil sebagai header tetapi tidak diberi zebra).
  const af = ws.autoFilter as unknown;
  const afStr = typeof af === 'string' ? af : '';
  const m = /^([A-Z]+)\d+/.exec(afStr);
  const tableFirst = m ? [...m[1]].reduce((n, ch) => n * 26 + ch.charCodeAt(0) - 64, 0) : 1;
  const headerFirst = 1;

  const centerSet = new Set(o.centerCols);
  const leftSet = new Set(o.leftCols);
  const dateSet = new Set(o.dateCols ?? []);
  const wrapSet = new Set(o.wrapCols ?? []);
  const isNumCol = (c: number) => c !== o.codeCol && !centerSet.has(c) && !leftSet.has(c) && !dateSet.has(c);

  // ── Tampilan lembar ────────────────────────────────────────────────────
  ws.properties.tabColor = { argb: PRIMARY };
  const v = ws.views?.[0];
  const xSplit = v && v.state === 'frozen' ? (v.xSplit ?? 0) : 0;
  ws.views = xSplit > 0
    ? [{ state: 'frozen', xSplit, ySplit: 0, topLeftCell: `${colName(xSplit + 1)}1`, activeCell: `${colName(xSplit + 1)}1`, showGridLines: false }]
    : [{ showGridLines: false }];

  for (const c of o.showCols ?? []) {
    if (!ws.getCell(hdrFirst, c).value) continue;
    const col = ws.getColumn(c);
    col.hidden = false;
    if ((col.width ?? 0) < 28) col.width = 28;
  }

  // Lebar kolom angka cukup untuk 1.078.480.619,09.
  const minNum = o.minNumWidth ?? 18;
  for (let c = tableFirst; c <= lastCol; c++) {
    if (isNumCol(c) && (ws.getColumn(c).width ?? 8.43) < minNum) ws.getColumn(c).width = minNum;
  }

  // ── Blok judul ─────────────────────────────────────────────────────────
  const setTitle = (r: number, font: object, align: object) => {
    const cell = ws.getCell(r, o.titleFirstCol);
    sty(cell, { font: { name: FONT_NAME, ...font }, alignment: align });
  };
  setTitle(1, { size: 16, bold: true, color: { argb: NAV } }, { horizontal: 'left', vertical: 'middle' });
  setTitle(2, { size: 13, bold: true, color: { argb: PRIMARY } }, { horizontal: 'left', vertical: 'middle' });
  setTitle(3, { size: 10, color: { argb: TEXT } }, { horizontal: 'left', vertical: 'middle' });
  setTitle(4, { size: 9, italic: true, color: { argb: MUTED } }, { horizontal: 'left', vertical: 'top', wrapText: true });
  ws.getRow(1).height = 26;
  ws.getRow(2).height = 20;
  ws.getRow(3).height = 16;
  let width = 0;
  for (let c = o.titleFirstCol; c <= o.titleLastCol; c++) {
    const col = ws.getColumn(c);
    if (!col.hidden) width += col.width ?? 8.43;
  }
  const desc = String(ws.getCell(4, o.titleFirstCol).value ?? '');
  ws.getRow(4).height = Math.max(1, Math.ceil(desc.length / Math.max(width * 1.05, 20))) * 12.5 + 4;
  ws.getRow(o.titleRows).height = 8;
  // Garis hijau pemisah blok judul dan tabel.
  for (let c = o.titleFirstCol; c <= lastCol; c++) sty(ws.getCell(o.titleRows, c), { border: { bottom: { style: 'medium', color: { argb: PRIMARY } } } });

  // ── Baris bantu di atas header ─────────────────────────────────────────
  const helperFrom = o.titleRows + 1;
  const helperTo = hdrFirst - 1;
  if (o.summaryRows) {
    // ADJ: dua baris di atas header = cek selisih + subtotal (mengikuti filter). Diberi label seperti di GL.
    const R1 = hdrFirst - 2;
    const R2 = hdrFirst - 1;
    for (let r = R1; r <= R2; r++) {
      for (let c = 1; c <= 12; c++) {
        const cell = ws.getCell(r, c);
        sty(cell, { border: {}, fill: NO_FILL, font: { name: FONT_NAME, size: 9, color: { argb: MUTED } } });
      }
    }
    // Sel bantu rumus (XLOOKUP / MONTH) tetap ada, tetapi disembunyikan dari tampilan.
    for (const r of [R1, R2]) for (const c of [1, 2, 3, 5]) sty(ws.getCell(r, c), { numFmt: ';;;' });
    const lbl = (r: number, text: string) => {
      const c = ws.getCell(r, 8);
      c.value = text;
      sty(c, { alignment: { horizontal: 'right', vertical: 'middle' }, font: { name: FONT_NAME, size: 9, bold: true, color: { argb: NAV } } });
    };
    lbl(R1, 'Selisih (Debit - Kredit)');
    lbl(R2, 'Total (mengikuti filter)');
    for (const col of [9, 10]) {
      sty(ws.getCell(R2, col), {
        numFmt: NUM_2DP, fill: solid(TINT),
        font: { name: FONT_NAME, size: 10, bold: true, color: { argb: NAV } },
        alignment: { horizontal: 'right', vertical: 'middle' },
        border: { top: HAIR, bottom: { style: 'thin', color: { argb: PRIMARY } }, left: HAIR, right: HAIR },
      });
    }
    sty(ws.getCell(R1, 11), { numFmt: NUM_2DP, alignment: { horizontal: 'right', vertical: 'middle' } });
    sty(ws.getCell(R2, 11), { numFmt: NUM_2DP, alignment: { horizontal: 'right', vertical: 'middle' } });
  } else {
    // Sheet lain: baris bantu (nomor bulan, penghitung) tetap ada untuk rumus, tetapi dibuat tipis dan tak terlihat.
    for (let r = helperFrom; r <= helperTo; r++) {
      ws.getRow(r).height = 4;
      for (let c = 1; c <= lastCol; c++) sty(ws.getCell(r, c), { numFmt: ';;;', fill: NO_FILL, border: {}, font: { name: FONT_NAME, size: 6, color: { argb: WHITE } } });
    }
  }

  // ── Header tabel ───────────────────────────────────────────────────────
  const twoLevel = o.headerRows.length > 1;
  for (const r of o.headerRows) {
    ws.getRow(r).height = o.filterRow && twoLevel ? (r === hdrFirst ? 58 : 22) : twoLevel ? 22 : 30;
    for (let c = headerFirst; c <= lastCol; c++) {
      const cell = ws.getCell(r, c);
      const blankOutside = c < tableFirst && (cell.value === null || cell.value === undefined || cell.value === '') && solidArgb(cell.fill) !== OLD_HEADER;
      if (blankOutside) continue;
      sty(cell, {
        fill: solid(PRIMARY),
        font: { name: FONT_NAME, size: 10, bold: true, color: { argb: WHITE } },
        alignment: { horizontal: 'center', vertical: 'middle', wrapText: true },
        border: { left: BLACK, right: BLACK, top: BLACK, bottom: BLACK }, // header tetap bergaris hitam
      });
    }
  }

  // Opsi filterRow: lebar kolom cukup supaya judul muat di maksimal 3 baris dan tidak ada kata yang terpotong.
  if (o.filterRow) {
    for (let c = tableFirst; c <= lastCol; c++) {
      const cell = ws.getCell(hdrFirst, c);
      const col = ws.getColumn(c);
      if (col.hidden || cell.isMerged || typeof cell.value !== 'string' || !cell.value) continue;
      const text = String(cell.value).trim();
      const longestWord = Math.max(...text.split(/\s+/).map((w: string) => w.length));
      const need = Math.max(Math.ceil(text.length * 1.15 / 3) + 3, Math.ceil(longestWord * 1.2) + 3, 12);
      if ((col.width ?? 8.43) < need) col.width = need;
    }
  }

  // ── Judul seksi (merge), mis. ADJ ──────────────────────────────────────
  if (o.sectionRow) {
    const sec = ws.getCell(o.sectionRow, 1);
    if (sec.value) {
      ws.getRow(o.sectionRow).height = 22;
      for (let c = 1; c <= lastCol; c++) {
        sty(ws.getCell(o.sectionRow, c), {
          fill: solid(TINT), font: { name: FONT_NAME, size: 11, bold: true, color: { argb: NAV } },
          alignment: { horizontal: 'left', vertical: 'middle', indent: c === 1 ? 1 : 0 },
          border: { top: BLACK, bottom: { style: 'medium', color: { argb: PRIMARY } }, left: c === 1 ? BLACK : undefined, right: c === lastCol ? BLACK : undefined },
        });
      }
    }
  }

  // ── Baris data ─────────────────────────────────────────────────────────
  const firstData = (o.sectionRow ?? hdrLast) + 1;
  let n = 0;
  const grid = !!o.gridBorders;
  const H = grid ? GRID : HAIR; // garis horizontal biasa
  const sides = grid ? { left: GRID, right: GRID } : {}; // garis vertikal hanya bila gridBorders
  for (let r = firstData; r <= ws.rowCount; r++) {
    let hasContent = false;
    for (let c = tableFirst; c <= lastCol; c++) {
      const val = ws.getCell(r, c).value;
      if (val !== null && val !== undefined && val !== '') { hasContent = true; break; }
    }
    // Baris tanpa isi: hanya latar polos tanpa garis (pemisah antar kelompok).
    if (!hasContent) {
      for (let c = tableFirst; c <= lastCol; c++) sty(ws.getCell(r, c), { fill: NO_FILL, border: grid ? { left: GRID, right: GRID, top: GRID, bottom: GRID } : {} });
      continue;
    }

    const label = String(ws.getCell(r, o.codeCol).value ?? ws.getCell(r, o.codeCol + 1).value ?? '').trim();
    const probe = solidArgb(ws.getCell(r, tableFirst).fill) ?? solidArgb(ws.getCell(r, o.codeCol).fill);
    const isLabel = probe === OLD_LABEL;
    const isTotalBand = probe === OLD_TOTAL;
    const isGrand = isTotalBand && GRAND_RE.test(label);
    const isCheck = isTotalBand && CHECK_RE.test(label);
    const isBand = isLabel || isTotalBand;

    if (isBand) {
      for (let c = tableFirst; c <= lastCol; c++) {
        const cell = ws.getCell(r, c);
        const numeric = isNumCol(c) && typeof cell.value !== 'string';
        const keep = solidArgb(cell.fill);
        const keepOther = keep && keep !== OLD_LABEL && keep !== OLD_TOTAL && keep !== OLD_HEADER;
        sty(cell, {
          fill: keepOther ? (cell.fill as Fill) : solid(isLabel ? LABEL : isGrand ? PRIMARY : TINT),
          font: { name: FONT_NAME, size: 10, bold: true, color: { argb: isGrand ? WHITE : NAV } },
          border: isGrand
            ? { ...sides, top: { style: 'medium', color: { argb: PRIMARY } }, bottom: { style: 'double', color: { argb: PRIMARY } } }
            : isLabel
              ? { ...sides, top: H, bottom: { style: 'thin', color: { argb: PRIMARY } } }
              : { ...sides, top: { style: 'thin', color: { argb: PRIMARY } }, bottom: isCheck ? { style: 'thin', color: { argb: PRIMARY } } : H },
          alignment: {
            horizontal: centerSet.has(c) ? 'center' : numeric ? 'right' : 'left',
            vertical: 'middle', ...(c === o.codeCol ? { indent: 0 } : {}),
          },
          ...(numeric ? { numFmt: NUM_2DP } : {}),
        });
      }
      ws.getRow(r).height = isGrand ? 21 : 19;
      continue;
    }

    n += 1;
    for (let c = tableFirst; c <= lastCol; c++) {
      const cell = ws.getCell(r, c);
      const val = cell.value;
      const keep = solidArgb(cell.fill);
      const keepFill = !!keep && keep !== OLD_LABEL && keep !== OLD_TOTAL && keep !== OLD_HEADER; // kuning (hasil AI / belum posted) tetap
      const fill: Fill = keepFill ? (cell.fill as Fill) : n % 2 === 0 ? solid(ZEBRA) : NO_FILL;
      const isCode = c === o.codeCol;
      const textInCode = isCode && typeof val === 'string' && !/^\d+$/.test(val); // baris uraian (arus kas) di kolom kode
      const numeric = isNumCol(c) && typeof val !== 'string';
      let horizontal: 'left' | 'center' | 'right' = 'left';
      if (textInCode) horizontal = 'left';
      else if (isCode || centerSet.has(c) || dateSet.has(c)) horizontal = 'center';
      else if (numeric) horizontal = 'right';
      sty(cell, {
        fill,
        font: { name: FONT_NAME, size: 10, bold: isCode && !textInCode, color: { argb: isCode && !textInCode ? NAV : TEXT } },
        border: { ...sides, top: H, bottom: H },
        alignment: { horizontal, vertical: 'top', wrapText: wrapSet.has(c) },
        ...(dateSet.has(c) ? { numFmt: DATE_FMT } : {}),
        ...(numeric ? { numFmt: NUM_2DP } : {}),
      });
    }
  }

  // ── Pengaturan cetak ───────────────────────────────────────────────────
  ws.pageSetup = {
    orientation: 'landscape', paperSize: (o.wide ? 8 : 9) as never, fitToPage: true, fitToWidth: o.wide ? 3 : 1, fitToHeight: 0,
    printTitlesRow: `${hdrFirst}:${hdrLast}`,
    ...(o.printTitleCols ? { printTitlesColumn: o.printTitleCols } : {}),
    margins: { left: 0.4, right: 0.4, top: 0.6, bottom: 0.6, header: 0.3, footer: 0.3 },
  };
  ws.headerFooter = { ...(ws.headerFooter ?? {}), oddFooter: `&L&8${o.footerName}&R&8Page &P of &N` };
}

function colName(n: number): string {
  let s = '';
  while (n > 0) {
    const m = (n - 1) % 26;
    s = String.fromCharCode(65 + m) + s;
    n = Math.floor((n - 1) / 26);
  }
  return s;
}