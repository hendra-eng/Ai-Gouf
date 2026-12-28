import ExcelJS from 'exceljs';
import JSZip from 'jszip'; // bagian dari exceljs
import jsPDF from 'jspdf';
import autoTable, { type CellInput, type Styles } from 'jspdf-autotable';
import type { PrintColumn, PrintReport, PrintRow } from './printExport';
import { GL_COLORS, GL_FONT, GL_GRAND_TOTAL_MONEY_FORMAT, GL_MONEY_FORMAT } from './glDetailExcel';
import { GL_PDF, glPdfMoney } from './glByAccountPdf';
import { formatAuditTime } from './transactionTime';

// Satu gaya file untuk Trial Balance, Balance Sheet, Profit & Loss, Cash Flow, Changes in Equity, dan (Excel saja, lewat
// ledgerTableExport.ts) Accounts Receivable, Accounts Payable, Inventory, dan Fixed Assets: sama dengan unduhan
// General Ledger (glDetailExcel.ts, glByAccountPdf.ts). Warna, font, dan format angka diambil dari sana, jadi mengubah gaya
// GL mengubah semuanya. File ini hanya mengurus tampilan; isinya disusun trialBalanceExport.ts dan statementExport.ts.

export type Kind =
  | 'section'   // judul kelompok selebar tabel
  | 'line'      // baris laporan; akun di bawahnya
  | 'account'   // 1 akun
  | 'auto'      // baris hitungan aplikasi (miring)
  | 'sub'       // judul kecil tanpa angka (miring)
  | 'total'     // total kelompok
  | 'grand';    // total utama
/** `f` = rumus Excel tanpa "="; {r} = nomor baris sendiri. `fmt` menggantikan format kolom. */
export interface Cell { v: number | string | null; f?: string; fmt?: 'percent' | 'ratio' }
export interface Row { kind: Kind; cells: Record<string, Cell>; flagged?: boolean; /** Rincian di bawah baris laporan: menjorok dan bisa dilipat. */ detail?: boolean; /** Tidak ikut di PDF. */ fileOnly?: boolean }
export interface Column { key: string; header: string; type: 'code' | 'text' | 'money' | 'percent' | 'number' | 'date'; width: number;
  /** Kolom 'number': jumlah desimal. */ digits?: number; /** Tidak ikut di PDF. */ fileOnly?: boolean;
  /** Excel: judul bersama di atas beberapa kolom (mis. nama bulan), `short` = judul kolomnya di bawah itu. */ band?: string; short?: string }
export interface Model {
  sheet: string; columns: Column[]; rows: Row[];
  /** Kolom yang diberi warna merah pada baris `flagged`. */
  redKeys?: string[];
  freezeColumns?: number; pagesWide?: number;
  /** Lebar kolom teks di PDF (mm); kolom angka membagi sisanya. */
  pdfWidths: Record<string, number>;
}

export const HEADER_ROW = 6; // 4 baris judul + 1 baris kosong, sama dengan file General Ledger
const letter = (i: number): string => (i >= 26 ? letter(Math.floor(i / 26) - 1) : '') + String.fromCharCode(65 + (i % 26));
export const columnLetters = (columns: Column[]): Record<string, string> => Object.fromEntries(columns.map((c, i) => [c.key, letter(i)]));

const RED = 'FFB91C1C';
const PERCENT = '0.0%;-0.0%;"-"';
const amount = new Intl.NumberFormat('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const solid = (argb: string): ExcelJS.Fill => ({ type: 'pattern', pattern: 'solid', fgColor: { argb } });
const isNumeric = (c: Column) => c.type === 'money' || c.type === 'percent' || c.type === 'number';
const centered = (c: Column) => c.type === 'code' || c.type === 'date';
const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;
const strong = (k: Kind) => k === 'total' || k === 'grand';

/**
 * exceljs menulis <pageSetUpPr> sebelum <outlinePr>, padahal format Excel mewajibkan kebalikannya. Excel lalu menolak seluruh
 * sheet ("Repaired", isinya kosong), walau aplikasi lain tetap membukanya. Urutannya dibetulkan di sini.
 */
async function fixSheetPr(buffer: ExcelJS.Buffer): Promise<ArrayBuffer> {
  const zip = await JSZip.loadAsync(buffer as ArrayBuffer);
  await Promise.all(Object.keys(zip.files).filter(n => /^xl\/worksheets\/sheet\d+\.xml$/.test(n)).map(async n => {
    const xml = await zip.file(n)!.async('string');
    zip.file(n, xml.replace(/(<pageSetUpPr[^>]*\/>)(<outlinePr[^>]*\/>)/, '$2$1'));
  }));
  return zip.generateAsync({ type: 'arraybuffer', compression: 'DEFLATE' });
}

async function buildExcel(m: Model, r: PrintReport, printedAt: string): Promise<Blob> {
  const wb = new ExcelJS.Workbook();
  wb.calcProperties.fullCalcOnLoad = true;
  const ws = wb.addWorksheet(m.sheet);
  const n = m.columns.length;
  ws.columns = m.columns.map(c => ({ key: c.key, width: Math.max(Math.ceil(c.header.length * 1.05) + 5, c.type === 'percent' ? c.width : c.type === 'money'
    ? Math.min(30, m.rows.reduce((w, x) => { const v = x.cells[c.key]?.v; return typeof v === 'number' ? Math.max(w, amount.format(v).length + 2) : w; }, c.width))
    : Math.min(60, m.rows.reduce((w, x) => (x.kind === 'section' ? w : Math.max(w, String(x.cells[c.key]?.v ?? '').length + (x.detail ? 6 : 3))), c.type === 'text' ? 24 : c.width))) }));
  // Tabel yang dicetak beberapa halaman ke samping: judul tidak digabung melewati halaman pertama.
  const wide = (m.pagesWide ?? 1) > 1, titleSpan = wide ? Math.min(n, 8) : n;
  const text = (value: string, size: number, height: number, bold = false, italic = false, muted = false) => {
    const row = ws.addRow([value]);
    ws.mergeCells(row.number, 1, row.number, titleSpan);
    row.height = height;
    row.getCell(1).font = { name: GL_FONT, size, bold, italic, color: { argb: muted ? GL_COLORS.muted : GL_COLORS.text } };
    row.getCell(1).alignment = { horizontal: 'left', vertical: 'middle', wrapText: false, shrinkToFit: false };
  };
  text(r.companyName || r.title, 14, 21, true);
  text(r.title, 12, 17, true);
  text(subtitleOf(r), 10, 15, false, false, true);
  text(`Printed: ${printedAt}${r.printedBy ? ` by ${r.printedBy}` : ''}`, 9, 13, false, true, true);
  // Baris kosong di atas judul kolom dipakai untuk judul bersama kalau ada.
  const banded = m.columns.some(c => c.band), bandRow = ws.addRow([]);
  bandRow.height = banded ? 20 : 6;

  const header = ws.addRow(m.columns.map(c => (c.band && c.short) || c.header));
  header.height = banded ? 20 : 28;
  if (banded) {
    m.columns.forEach((c, i) => {
      const cell = bandRow.getCell(i + 1);
      if (c.band && m.columns[i - 1]?.band !== c.band) {
        let last = i;
        while (m.columns[last + 1]?.band === c.band) last += 1;
        cell.value = c.band;
        if (last > i) ws.mergeCells(bandRow.number, i + 1, bandRow.number, last + 1);
      }
    });
    for (let i = 1; i <= n; i++) {
      const cell = bandRow.getCell(i);
      cell.font = { name: GL_FONT, size: 11, bold: true, color: { argb: GL_COLORS.white } };
      cell.fill = solid(GL_COLORS.header);
      cell.alignment = { horizontal: 'center', vertical: 'middle' };
    }
  }
  header.eachCell(cell => {
    cell.font = { name: GL_FONT, size: 11, bold: true, color: { argb: GL_COLORS.white } };
    cell.fill = solid(GL_COLORS.header);
    cell.alignment = { horizontal: 'center', vertical: 'middle', wrapText: false, shrinkToFit: false };
  });

  let stripe = 0;
  m.rows.forEach(x => {
    const row = ws.addRow([]);
    if (x.kind === 'section') {
      row.height = 18;
      if (!wide) ws.mergeCells(row.number, 1, row.number, n);
      const cell = row.getCell(1);
      cell.value = x.cells[m.columns[0].key].v;
      cell.font = { name: GL_FONT, size: 11, bold: true, color: { argb: GL_COLORS.text } };
      cell.alignment = { horizontal: 'left', vertical: 'middle', wrapText: false, shrinkToFit: false };
      for (let c = 1; c <= n; c++) row.getCell(c).fill = solid(GL_COLORS.section);
      stripe = 0;
      return;
    }
    const isStrong = strong(x.kind);
    row.height = isStrong ? 18 : 15;
    if (x.detail) row.outlineLevel = 1;
    if (x.kind === 'line' || x.kind === 'sub') stripe = 0;
    const fill = isStrong ? GL_COLORS.total : stripe++ % 2 === 0 ? GL_COLORS.white : GL_COLORS.stripe;
    m.columns.forEach((c, i) => {
      const cell = row.getCell(i + 1), d = x.cells[c.key];
      const value = d?.v ?? null;
      if (d?.f && typeof value === 'number') cell.value = { formula: d.f.replaceAll('{r}', String(row.number)), result: value };
      // Sel kosong pada baris akun ditulis "-" seperti di General Ledger.
      else if (c.type === 'date' && typeof value === 'string' && ISO_DATE.test(value)) cell.value = new Date(`${value}T00:00:00Z`);
      else cell.value = value === null && x.kind === 'account' && c.key !== 'note' ? '-' : value;
      const red = x.flagged && m.redKeys?.includes(c.key);
      cell.font = { name: GL_FONT, size: 11, bold: isStrong || x.kind === 'line', italic: x.kind === 'auto' || x.kind === 'sub', color: { argb: red ? RED : GL_COLORS.text } };
      cell.fill = solid(fill);
      cell.alignment = { horizontal: isNumeric(c) ? 'right' : centered(c) ? 'center' : 'left', vertical: 'middle', wrapText: false, shrinkToFit: false,
        ...(c.key === 'note' || (x.detail && c.key === 'name') ? { indent: 1 } : {}) };
      const fmt = d?.fmt ?? (c.type === 'percent' ? 'percent' : null);
      if (fmt === 'percent') cell.numFmt = PERCENT;
      else if (fmt === 'ratio') cell.numFmt = '0.00;-0.00;"-"';
      else if (c.type === 'money') cell.numFmt = x.kind === 'grand' ? GL_GRAND_TOTAL_MONEY_FORMAT : GL_MONEY_FORMAT;
      else if (c.type === 'date') cell.numFmt = 'dd/mm/yyyy';
      else if (c.type === 'number') { const d0 = `#,##0${c.digits ? `.${'0'.repeat(c.digits)}` : ''}`; cell.numFmt = `${d0};-${d0};${x.kind === 'grand' ? d0 : '"-"'}`; }
      // Garis tipis di awal tiap blok kolom (tiap bulan) supaya mudah dibaca ke samping.
      const edge = c.band && m.columns[i - 1]?.band !== c.band;
      if (x.kind === 'grand' || edge) cell.border = { ...(x.kind === 'grand' ? { top: { style: 'thin', color: { argb: GL_COLORS.border } } } : {}), ...(edge ? { left: { style: 'thin', color: { argb: GL_COLORS.border } } } : {}) };
    });
  });
  // Total utama di akhir tabel tidak ikut tersaring.
  let last = m.rows.length;
  while (last > 1 && m.rows[last - 1].kind === 'grand') last -= 1;
  ws.autoFilter = { from: { row: HEADER_ROW, column: 1 }, to: { row: HEADER_ROW + last, column: n } };
  ws.views = [{ state: 'frozen', ySplit: HEADER_ROW, ...(m.freezeColumns ? { xSplit: m.freezeColumns } : {}), showGridLines: false, zoomScale: 100 }];
  ws.properties.defaultRowHeight = 15;
  if (m.rows.some(x => x.detail)) {
    ws.properties.outlineLevelRow = 1;
    ws.properties.outlineProperties = { summaryBelow: false, summaryRight: false }; // tombol lipat di baris laporannya
  }
  ws.pageSetup = { orientation: 'landscape', paperSize: 9, fitToPage: true, fitToWidth: m.pagesWide ?? 1, fitToHeight: 0, printTitlesRow: `${banded ? HEADER_ROW - 1 : HEADER_ROW}:${HEADER_ROW}`,
    ...(m.pagesWide && m.pagesWide > 1 ? { printTitlesColumn: 'A:B' } : {}) };
  const buffer = await fixSheetPr(await wb.xlsx.writeBuffer());
  return new Blob([buffer], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' });
}

const MAX_PDF_COLUMNS = 14;

function buildPdf(m: Model, r: PrintReport, printedAt: string): jsPDF {
  const { HEADER, WHITE, STRIPE, SECTION, TOTAL, BORDER, TEXT, MUTED, MARGIN } = GL_PDF;
  const doc = new jsPDF({ orientation: 'landscape', unit: 'mm', format: 'a4' });
  const W = doc.internal.pageSize.getWidth(), H = doc.internal.pageSize.getHeight();
  const line = (t: string, size: number, y: number, style = 'normal', color = TEXT) => {
    doc.setFont('helvetica', style); doc.setFontSize(size); doc.setTextColor(...color); doc.text(t, MARGIN, y);
  };
  line(r.companyName || r.title, 14, 13, 'bold');
  line(r.title, 12, 19, 'bold');
  line(subtitleOf(r), 9, 24, 'normal', MUTED);
  line(`Printed: ${printedAt}${r.printedBy ? ` by ${r.printedBy}` : ''}`, 8, 28.5, 'italic', MUTED);

  // Kolom angka lebih dari 14 diteruskan di halaman berikutnya, kode & nama diulang.
  const rows = m.rows.filter(x => !x.fileOnly), visible = m.columns.filter(c => !c.fileOnly);
  const texts = visible.filter(c => !isNumeric(c)), numbers = visible.filter(isNumeric);
  for (let part = 0; part < numbers.length; part += MAX_PDF_COLUMNS) {
    if (part) doc.addPage();
    const cols = [...texts, ...numbers.slice(part, part + MAX_PDF_COLUMNS)];
    const count = cols.length - texts.length;
    const rest = Math.min(45, (W - 2 * MARGIN - texts.reduce((s, c) => s + (m.pdfWidths[c.key] ?? 30), 0)) / count);
    const size = rest >= 24.5 ? 7.5 : rest >= 20 ? 6.3 : 5.4, dense = rest < 20, pad = dense ? 0.5 : 1.4;
    const show = (v: number, c: Column, fmt?: Cell['fmt']) => (fmt === 'ratio' ? v.toFixed(2).replace('.', ',') : fmt === 'percent' || c.type === 'percent' ? `${(v * 100).toFixed(1).replace('.', ',')}%`
      : dense ? (Math.abs(v) < 0.5 ? '-' : Math.round(v).toLocaleString('id-ID')) : glPdfMoney(v));
    let stripe = 0;
    const body: CellInput[][] = rows.map(x => {
      if (x.kind === 'section') { stripe = 0; return [{ content: String(x.cells[m.columns[0].key].v), colSpan: cols.length, styles: { fontStyle: 'bold', fillColor: SECTION, halign: 'left' } }]; }
      if (x.kind === 'line' || x.kind === 'sub') stripe = 0;
      const fill = strong(x.kind) ? TOTAL : stripe++ % 2 === 0 ? WHITE : STRIPE;
      return cols.map(c => {
        const d = x.cells[c.key], v = d?.v ?? null;
        const styles: Partial<Styles> = { fillColor: fill, fontStyle: strong(x.kind) || x.kind === 'line' ? 'bold' : x.kind === 'auto' || x.kind === 'sub' ? 'italic' : 'normal' };
        if (x.flagged && m.redKeys?.includes(c.key)) styles.textColor = [185, 28, 28];
        if (x.detail && c.key === 'name') styles.cellPadding = { top: 0.9, bottom: 0.9, left: pad + 2.5, right: pad };
        return { content: v === null ? (x.kind === 'account' ? '-' : '') : typeof v === 'number' ? show(v, c, d?.fmt) : v, styles };
      });
    });
    autoTable(doc, {
      startY: part ? MARGIN : 32, margin: { left: MARGIN, right: MARGIN, top: MARGIN, bottom: 14 }, head: [cols.map(c => c.header)], body, theme: 'plain', rowPageBreak: 'avoid',
      styles: { font: 'helvetica', fontSize: size, cellPadding: { top: 0.9, bottom: 0.9, left: pad, right: pad }, textColor: TEXT, overflow: 'linebreak', valign: 'middle' },
      headStyles: { fillColor: HEADER, textColor: WHITE, fontStyle: 'bold', halign: 'center', minCellHeight: 9 },
      columnStyles: Object.fromEntries(cols.map((c, i) => [i, { cellWidth: isNumeric(c) ? rest : m.pdfWidths[c.key] ?? 30, halign: isNumeric(c) ? 'right' : c.type === 'code' ? 'center' : 'left' }])),
      didDrawCell: hook => {
        if (hook.section !== 'body' || rows[hook.row.index]?.kind !== 'grand') return;
        doc.setDrawColor(...BORDER); doc.setLineWidth(0.2);
        doc.line(hook.cell.x, hook.cell.y, hook.cell.x + hook.cell.width, hook.cell.y);
      },
    });
  }
  const pages = doc.getNumberOfPages();
  for (let p = 1; p <= pages; p++) {
    doc.setPage(p); doc.setFont('helvetica', 'normal'); doc.setFontSize(7.5); doc.setTextColor(...MUTED);
    doc.text(`Page ${p} of ${pages}`, W - MARGIN, H - 7, { align: 'right' });
  }
  return doc;
}

const subtitleOf = (r: PrintReport) => r.ledgerSubtitle ?? r.subtitle ?? '';

/** Isi yang sama sebagai tabel biasa (CSV). */
export function ledgerTable(m: Model): PrintReport['table'] {
  return {
    columns: m.columns.map(c => ({ key: c.key, header: c.header, type: c.type === 'money' ? 'money' : 'text' }) as PrintColumn),
    rows: m.rows.map(x => Object.fromEntries(m.columns.map(c => [c.key, x.cells[c.key]?.v ?? null])) as PrintRow),
  };
}

/** `pdf: false` = PDF memakai template laporan resmi (kop dan logo klien). */
export function ledgerRender(m: Model, r: PrintReport, opts: { pdf?: boolean } = {}): NonNullable<PrintReport['render']> {
  const now = formatAuditTime(new Date().toISOString());
  return { excel: () => buildExcel(m, r, now), ...(opts.pdf === false ? {} : { pdf: () => buildPdf(m, r, now) }), table: ledgerTable(m) };
}
