import ExcelJS from 'exceljs';
import type { PrintColumn, PrintReport, PrintRow } from './printExport';

// Compact Excel style shared ONLY by GL Detail and GL by Account.
// Trial Balance (trialBalanceExport.ts) reuses the same font, colors and number formats.
// PDF, CSV, Financial Statements and transaction exports keep their own layout.
const FONT = 'Calibri';
const COLORS = { header: 'FF203648', white: 'FFFFFFFF', stripe: 'FFF3F6F8',
  total: 'FFE2EBF2', section: 'FFD9E4EC', border: 'FFA6B8C8', text: 'FF172B3A', muted: 'FF64748B' };
const MONEY_FORMAT = '#,##0.00;-#,##0.00;"-"';
// A calculated grand-total zero is a real value, distinct from an unused cell.
const GRAND_TOTAL_MONEY_FORMAT = '#,##0.00;-#,##0.00;0.00';
const amountDisplay = new Intl.NumberFormat('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const RIGHT = new Set(['debit','credit','balance','debit_idr','credit_idr','net_movement_idr','opening_balance_idr','running_balance_idr','journal_difference_idr']);
const CENTER = new Set(['date','transaction_date','journal_line_no','account_code','journal_validation','journal_status']);
const alignment = (key: string): 'left' | 'center' | 'right' =>
  RIGHT.has(key) ? 'right' : CENTER.has(key) ? 'center' : 'left';

function cellValue(column: PrintColumn, row: PrintRow, structural = false): string | number | Date | null {
  const value = row[column.key];
  if (value == null || (typeof value === 'string' && !value.trim())) return structural ? null : '-';
  if (column.type === 'date' && typeof value === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(value)) {
    return new Date(value + 'T00:00:00Z');
  }
  // Preserve long descriptions, identifier leading zeros and original audit timestamps.
  return value;
}

export { FONT as GL_FONT, COLORS as GL_COLORS, MONEY_FORMAT as GL_MONEY_FORMAT, GRAND_TOTAL_MONEY_FORMAT as GL_GRAND_TOTAL_MONEY_FORMAT };

export async function buildGlDetailExcel(report: PrintReport, printedAt: string): Promise<Blob> {
  const wb = new ExcelJS.Workbook();
  const byAccount = report.excelGlByAccount === true;
  const ws = wb.addWorksheet(byAccount ? 'GL by Account' : 'GL Detail');
  const columns = report.table.columns;
  const firstCol = report.excelGutter ? 2 : 1;
  const lastCol = firstCol + columns.length - 1;
  const spaced = <T,>(cells: T[]): (T | null)[] => firstCol === 2 ? [null, ...cells] : cells;
  ws.columns = [
    ...(firstCol === 2 ? [{ key: '__gutter', width: 3 }] : []),
    ...columns.map(c => ({
      key: c.key,
      // Fit identifiers within a controlled bound and ensure amounts fit without
      // ####. Free-form references/descriptions never determine column width.
      // Single-line bold header + room for Excel's AutoFilter arrow.
      width: Math.max(Math.ceil(c.header.length * 1.05) + 5, c.type === 'money'
        ? Math.min(30, [...report.table.rows, ...(report.table.totals ? [report.table.totals] : [])]
          .reduce((w, row) => {
            const value = row[c.key];
            return typeof value === 'number' ? Math.max(w, amountDisplay.format(value).length + 2) : w;
          }, c.width ?? 16))
        : ['journal_no','voucher','transaction_no','number','account_code'].includes(c.key)
          ? Math.min(['journal_no','voucher'].includes(c.key) ? 40 : ['transaction_no','number'].includes(c.key) ? 30 : 18,
            report.table.rows.reduce((w, row) => Math.max(w, String(row[c.key] ?? '').length + 3), c.width ?? 16))
          : c.width ?? 16),
    })),
  ];
  const textRow = (value: string, size: number, height: number, bold = false, italic = false, muted = false) => {
    const row = ws.addRow(spaced([value]));
    ws.mergeCells(row.number, firstCol, row.number, lastCol);
    row.height = height;
    const cell = row.getCell(firstCol);
    cell.font = { name: FONT, size, bold, italic, color: { argb: muted ? COLORS.muted : COLORS.text } };
    cell.alignment = { horizontal: 'left', vertical: 'middle', wrapText: false, shrinkToFit: false };
  };
  textRow(report.companyName || report.title, 14, 21, true);
  textRow(report.title, 12, 17, true);
  textRow(report.subtitle || '', 10, 15, false, false, true);
  textRow(`Printed: ${printedAt}${report.printedBy ? ` by ${report.printedBy}` : ''}`, 9, 13, false, true, true);
  ws.addRow([]).height = 6;

  const header = ws.addRow(spaced(columns.map(c => c.header)));
  header.height = 28;
  for (let c = firstCol; c <= lastCol; c++) {
    const cell = header.getCell(c);
    cell.font = { name: FONT, size: 11, bold: true, color: { argb: COLORS.white } };
    cell.fill = { type: 'pattern', pattern: 'solid', fgColor: { argb: COLORS.header } };
    // Headers stay centered on ONE line; width includes AutoFilter space.
    cell.alignment = { horizontal: 'center', vertical: 'middle', wrapText: false, shrinkToFit: false };
  }

  let stripeIndex = 0;
  const addRow = (data: PrintRow, index: number, total = false) => {
    const style = report.table.rowStyles?.[index];
    // Account names are merged across the table, and fiscal reset markers
    // are kept in the description area without treating them as transactions.
    if (byAccount && style === 'section') {
      const row = ws.addRow([]);
      row.height = 18;
      const label = data.date ?? data.description ?? '';
      const start = data.date != null ? firstCol : firstCol + columns.findIndex(c => c.key === 'description');
      ws.mergeCells(row.number, start, row.number, lastCol);
      const cell = row.getCell(start);
      cell.value = label;
      cell.font = { name: FONT, size: 11, bold: true, italic: data.date == null, color: { argb: COLORS.text } };
      cell.alignment = { horizontal: 'left', vertical: 'middle', wrapText: false, shrinkToFit: false };
      for (let c = firstCol; c <= lastCol; c++) {
        row.getCell(c).fill = { type: 'pattern', pattern: 'solid', fgColor: { argb: data.date != null ? COLORS.section : COLORS.stripe } };
      }
      if (data.date != null) stripeIndex = 0;
      return;
    }
    const opening = byAccount && data.date == null && data.description === 'Opening Balance';
    const movement = byAccount && style === 'total' && data.description === 'Total Movement';
    const closing = byAccount && style === 'total' && data.description === 'Closing Balance';
    const isTotal = total || movement || closing;
    const structural = total || opening || movement || closing;
    const row = ws.addRow(spaced(columns.map(c => cellValue(c, data, structural))));
    row.height = isTotal ? 18 : 15;
    const fill = closing || total ? COLORS.total : opening || movement ? COLORS.white
      : stripeIndex++ % 2 === 0 ? COLORS.white : COLORS.stripe;
    columns.forEach((col, i) => {
      const cell = row.getCell(firstCol + i);
      cell.font = { name: FONT, size: 11, bold: isTotal, italic: opening, color: { argb: COLORS.text } };
      cell.fill = { type: 'pattern', pattern: 'solid', fgColor: { argb: fill } };
      cell.alignment = { horizontal: alignment(col.key), vertical: 'middle', wrapText: false, shrinkToFit: false };
      if (col.type === 'money') cell.numFmt = total || col.key === 'journal_difference_idr' ? GRAND_TOTAL_MONEY_FORMAT : MONEY_FORMAT;
      else if (col.type === 'date') cell.numFmt = 'dd/mm/yyyy';
      else if (col.type === 'number') cell.numFmt = col.numberFormat || '0';
      if (isTotal && !closing) cell.border = { top: { style: 'thin', color: { argb: COLORS.border } } };
    });
  };
  report.table.rows.forEach((r, i) => addRow(r, i));
  const endDataRow = header.number + report.table.rows.length;
  if (report.table.totals) addRow(report.table.totals, report.table.rows.length, true);
  // Detail excludes its grand total; grouped by-account includes all account blocks.
  // Excel filtering hides rows only and does not recalculate the ledger balances.
  ws.autoFilter = { from: { row: header.number, column: firstCol }, to: { row: endDataRow, column: lastCol } };
  ws.views = [{ state: 'frozen', ySplit: header.number, showGridLines: false, zoomScale: 100 }];
  ws.properties.defaultRowHeight = 15;
  if (byAccount) ws.pageSetup = { orientation: 'landscape', paperSize: 9, fitToPage: true, fitToWidth: 1, fitToHeight: 0, printTitlesRow: `${header.number}:${header.number}` };
  const buffer = await wb.xlsx.writeBuffer();
  return new Blob([buffer], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' });
}
