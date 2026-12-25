import jsPDF from 'jspdf';
import autoTable, { type CellInput, type Styles } from 'jspdf-autotable';
import type { PrintReport, PrintRow } from './printExport';

// PDF version of the "GL by Account" Excel design (see glDetailExcel.ts):
// same columns, rows, colors, alignment and number format.
type RGB = [number, number, number];
const HEADER: RGB = [32, 54, 72];
const WHITE: RGB = [255, 255, 255];
const STRIPE: RGB = [243, 246, 248];
const SECTION: RGB = [217, 228, 236];
const TOTAL: RGB = [226, 235, 242];
const BORDER: RGB = [166, 184, 200];
const TEXT: RGB = [23, 43, 58];
const MUTED: RGB = [100, 116, 139];
const MARGIN = 10;
// mm, total 277 = A4 landscape minus margins.
const WIDTHS: Record<string, number> = { date: 19, voucher: 39, source: 19, number: 27, description: 92, debit: 26, credit: 26, balance: 29 };

const money = (v: number) => Math.abs(v) < 0.005 ? '-'
  : v.toLocaleString('id-ID', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const date = (v: string) => /^\d{4}-\d{2}-\d{2}$/.test(v) ? v.split('-').reverse().join('/') : v;

/** Shared with the Trial Balance PDF (trialBalanceExport.ts). */
export const GL_PDF = { HEADER, WHITE, STRIPE, SECTION, TOTAL, BORDER, TEXT, MUTED, MARGIN };
export { money as glPdfMoney };

export function buildGlByAccountPdf(report: PrintReport, printedAt: string): jsPDF {
  const doc = new jsPDF({ orientation: 'landscape', unit: 'mm', format: 'a4' });
  const pageWidth = doc.internal.pageSize.getWidth();
  const pageHeight = doc.internal.pageSize.getHeight();
  const columns = report.table.columns;

  const line = (text: string, size: number, y: number, style = 'normal', color: RGB = TEXT) => {
    doc.setFont('helvetica', style); doc.setFontSize(size); doc.setTextColor(...color);
    doc.text(text, MARGIN, y);
  };
  line(report.companyName || report.title, 14, 13, 'bold');
  line(report.title, 12, 19, 'bold');
  line(report.subtitle || '', 9, 24, 'normal', MUTED);
  line(`Printed: ${printedAt}${report.printedBy ? ` by ${report.printedBy}` : ''}`, 8, 28.5, 'italic', MUTED);

  let stripe = 0;
  const body: CellInput[][] = report.table.rows.map((row: PrintRow, index) => {
    const style = report.table.rowStyles?.[index];
    if (style === 'section') {
      // Account title (has date) or fiscal-year reset marker (description only).
      const account = row.date != null;
      if (account) stripe = 0;
      const styles: Partial<Styles> = { fontStyle: account ? 'bold' : 'bolditalic', fillColor: account ? SECTION : STRIPE, halign: 'left' };
      const skip = account ? 0 : columns.findIndex(c => c.key === 'description');
      const label = { content: String(row.date ?? row.description ?? ''), colSpan: columns.length - skip, styles };
      return [...Array.from({ length: skip }, () => ({ content: '', styles })), label];
    }
    const opening = row.date == null && row.description === 'Opening Balance';
    const movement = style === 'total' && row.description === 'Total Movement';
    const closing = style === 'total' && row.description === 'Closing Balance';
    const structural = opening || movement || closing;
    const fill = closing ? TOTAL : structural ? WHITE : stripe++ % 2 === 0 ? WHITE : STRIPE;
    return columns.map(c => {
      const v = row[c.key];
      const content = v == null || v === '' ? (structural ? '' : '-')
        : typeof v === 'number' ? money(v) : c.type === 'date' ? date(String(v)) : String(v);
      const styles: Partial<Styles> = { fillColor: fill, fontStyle: movement || closing ? 'bold' : opening ? 'italic' : 'normal' };
      return { content, styles };
    });
  });

  autoTable(doc, {
    startY: 32,
    margin: { left: MARGIN, right: MARGIN, top: MARGIN, bottom: 14 },
    head: [columns.map(c => c.header)],
    body,
    theme: 'plain',
    rowPageBreak: 'avoid',
    styles: { font: 'helvetica', fontSize: 7.5, cellPadding: { top: 0.9, bottom: 0.9, left: 1.4, right: 1.4 }, textColor: TEXT, overflow: 'linebreak', valign: 'middle' },
    headStyles: { fillColor: HEADER, textColor: WHITE, fontStyle: 'bold', halign: 'center', minCellHeight: 9 },
    columnStyles: Object.fromEntries(columns.map((c, i) => [i, {
      cellWidth: WIDTHS[c.key],
      halign: c.type === 'money' ? 'right' : c.key === 'date' ? 'center' : 'left',
    }])),
    didDrawCell: hook => {
      // Thin line above Total Movement, as in the Excel version.
      if (hook.section !== 'body' || report.table.rows[hook.row.index]?.description !== 'Total Movement') return;
      doc.setDrawColor(...BORDER); doc.setLineWidth(0.2);
      doc.line(hook.cell.x, hook.cell.y, hook.cell.x + hook.cell.width, hook.cell.y);
    },
  });

  const pages = doc.getNumberOfPages();
  for (let p = 1; p <= pages; p++) {
    doc.setPage(p);
    doc.setFont('helvetica', 'normal'); doc.setFontSize(7.5); doc.setTextColor(...MUTED);
    doc.text(`Page ${p} of ${pages}`, pageWidth - MARGIN, pageHeight - 7, { align: 'right' });
  }
  return doc;
}
