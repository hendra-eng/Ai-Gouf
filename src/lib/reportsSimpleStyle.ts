// Tampilan sederhana untuk semua sheet download Financial Statement (COA, GL, ADJ, TB, BS, PNL CF).
// Dipanggil TERAKHIR di buildReportsWorkbook, setelah styleReportSheet / styleGlSheet, supaya semua dekorasi lama
// (garis pinggir, zebra, band hijau, warna font berwarna-warni, garis judul, warna tab) dibersihkan.
//
// Yang DIPERTAHANKAN: header tabel hijau (teks putih tebal), warna penanda (kuning hasil AI / belum posted,
// kuning COA Category kosong, highlight merah muda lewat conditional formatting, angka negatif merah), huruf tebal,
// rata kiri/kanan/tengah, format angka, dan pengaturan cetak.
// Hanya TAMPILAN: isi sel, rumus, merge, filter, dan posisi kolom tidak diubah.
// Untuk mengembalikan desain lama, hapus satu baris pemanggilan simplifyReportSheet di reportsWorkbook.ts.

import type { Worksheet, Fill, Style } from 'exceljs';

const HEADER_GREEN = 'FF0F7D4E';
const BLACK = 'FF000000';
const WHITE = 'FFFFFFFF';
const GREY = 'FF595959';

/** Warna latar dekorasi lama yang dihapus (bukan penanda). */
const DECOR_FILLS = new Set([
  'FF0F7D4E', 'FF0E2F26', 'FFECFDF5', 'FFF6FBF8', 'FFD1E7DD', 'FFD7EDE2', 'FFEEF3F0', // gaya baru (primary, nav, tint, zebra, line, label, opening)
  'FFE2EFDA', 'FFF2F2F2', 'FF385623', // template lama (label, total, header hijau gelap)
]);
/** Warna font dekorasi lama yang diganti hitam. */
const DECOR_FONTS = new Set(['FF0E2F26', 'FF0F7D4E', 'FF1F2937', 'FF6B7280', 'FFB45309']);

const NO_FILL: Fill = { type: 'pattern', pattern: 'none' };
const solid = (argb: string): Fill => ({ type: 'pattern', pattern: 'solid', fgColor: { argb } });
const sty = (cell: { style: Partial<Style> }, patch: Partial<Style>): void => { cell.style = { ...cell.style, ...patch }; };

const solidArgb = (f: unknown): string | null => {
  const x = f as { type?: string; pattern?: string; fgColor?: { argb?: string } } | undefined;
  return x && x.type === 'pattern' && x.pattern === 'solid' && x.fgColor?.argb ? x.fgColor.argb : null;
};

export interface SimpleStyleOptions {
  /** Baris header tabel (1 atau 2 tingkat): hanya baris ini yang tetap berlatar hijau. */
  headerRows: number[];
  /** Jumlah baris blok judul di atas tabel. */
  titleRows: number;
  /** Kolom awal teks blok judul. */
  titleFirstCol: number;
  /** true = baris di antara blok judul dan header (GL / ADJ: Check dan Total) dibiarkan tampil. false = baris bantu rumus disembunyikan. */
  keepSummaryRows?: boolean;
}

export function simplifyReportSheet(ws: Worksheet, o: SimpleStyleOptions): void {
  const headerSet = new Set(o.headerRows);

  // Tab tanpa warna, garis bantu (gridlines) Excel ditampilkan seperti file hasil sistem biasa.
  delete (ws.properties as Partial<typeof ws.properties>).tabColor;
  ws.views = (ws.views?.length ? ws.views : [{}]).map(v => ({ ...v, showGridLines: true }));

  // Baris bantu rumus (nomor bulan, penghitung) di atas header: disembunyikan, bukan dihapus, jadi rumus tetap jalan.
  if (!o.keepSummaryRows) {
    for (let r = o.titleRows + 1; r < o.headerRows[0]; r++) ws.getRow(r).hidden = true;
  }

  ws.eachRow({ includeEmpty: true }, (row, r) => {
    if (row.hidden) return;
    row.eachCell({ includeEmpty: true }, (cell) => {
      const isHeader = headerSet.has(r);
      const fillArgb = solidArgb(cell.fill);
      const fontArgb = (cell.font?.color as { argb?: string } | undefined)?.argb;

      // Tanpa garis pinggir sama sekali.
      const patch: Partial<Style> = { border: {} };

      // Latar: header tetap hijau; dekorasi lain dihapus; warna penanda lain dibiarkan.
      let fillRemoved = false;
      if (fillArgb && DECOR_FILLS.has(fillArgb)) {
        if (isHeader && (fillArgb === 'FF0F7D4E' || fillArgb === 'FF385623')) patch.fill = solid(HEADER_GREEN);
        else { patch.fill = NO_FILL; fillRemoved = true; }
      }

      // Font: warna dekorasi diganti hitam; teks putih yang tadinya di atas latar yang dihapus jadi hitam.
      if (r > o.titleRows && cell.font) {
        if (isHeader) {
          patch.font = { ...cell.font, bold: true, color: { argb: WHITE } };
        } else if ((fontArgb && DECOR_FONTS.has(fontArgb)) || (fillRemoved && fontArgb === WHITE)) {
          patch.font = { ...cell.font, color: { argb: BLACK }, italic: false };
        }
      }
      // Kolom sempit: judul satu kata panjang (Description, Supplier/Customer), angka, dan tanggal mengecil agar muat,
      // bukan terpotong atau tampil ####. Isi sel tidak berubah.
      const v = cell.value as unknown;
      const al = cell.alignment ?? {};
      if (isHeader && typeof v === 'string' && !/\s/.test(v.trim()) && v.trim().length > 8) {
        patch.alignment = { ...al, shrinkToFit: true, wrapText: false };
      } else if (!isHeader && r > o.titleRows && (typeof v === 'number' || v instanceof Date || (v && typeof v === 'object' && 'formula' in (v as object) && /[#0]/.test(String(cell.numFmt ?? ''))))) {
        patch.alignment = { ...al, shrinkToFit: true, wrapText: false };
      }
      sty(cell, patch);
    });
  });

  // Blok judul: teks hitam polos, tanpa warna hijau.
  const title = (r: number, size: number, bold: boolean, color: string) => {
    const cell = ws.getCell(r, o.titleFirstCol);
    sty(cell, { font: { name: 'Calibri', size, bold, italic: false, color: { argb: color } } });
  };
  title(1, 14, true, BLACK);
  title(2, 12, true, BLACK);
  title(3, 10, false, BLACK);
  title(4, 9, false, GREY);
}