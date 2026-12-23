import type { Worksheet, Cell } from 'exceljs';

// Presentation only: never change cell values, types, formulas, financial formats or column order.
type GlAlignment = 'left' | 'center' | 'right';

const MONEY = new Set([
  'debit', 'credit', 'balance', 'debit idr', 'credit idr', 'net movement idr',
  'opening balance idr', 'running balance idr', 'journal difference idr',
  'exchange rate', 'original debit', 'original credit',
]);

const CENTER = new Set([
  'no', 'coa', 'date', 'transaction date', 'posting date', 'document date', 'due date',
  'month', 'fiscal year', 'accounting period', 'journal line no', 'posting sequence',
  'account code', 'company code', 'counter account code', 'standard account code',
  'partner code', 'branch code', 'project code', 'currency code', 'journal no',
  'original journal no', 'reversal journal no', 'transaction no', 'ref no',
  'reference no', 'document no', 'journal id', 'journal line id', 'payment id',
  'order id', 'room no recon no', 'source', 'source module', 'status',
  'transaction status', 'journal status', 'journal validation', 'journal type',
  'partner type', 'normal balance', 'd c', 'related party flag', 'reversal flag', 'refund',
  'created at', 'approved at', 'posted at', 'last modified at',
]);

const normalize = (value: string) => value.toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
const alignmentFor = (header: string): GlAlignment => MONEY.has(header) ? 'right' : CENTER.has(header) ? 'center' : 'left';

// Format based on actual data + a bounded column width. Long strings wrap instead of shrinking.
const displayNumber = new Intl.NumberFormat('en-US', { maximumFractionDigits: 8 });
function display(cell: Cell): string {
  const val = cell.value;
  if (val === null || val === undefined) return '';
  if (val instanceof Date) return '2026-12-31';
  if (typeof val === 'number') return displayNumber.format(val);
  if (typeof val === 'object' && 'formula' in val) {
    const result = cell.result;
    if (typeof result === 'number') return displayNumber.format(result);
    if (typeof result === 'string') return result;
    return '';
  }
  return cell.text;
}

// Approximate line wrapping for Excel's proportional typeface; leave room for filter arrows.
function linesFor(value: string, width: number): number {
  const capacity = Math.max(5, Math.floor((width - 3) * 1.02));
  return value.split(/\r?\n/).reduce((sum, part) => sum + Math.max(1, Math.ceil(part.length / capacity)), 0);
}

export function formatGlExportTable(ws: Worksheet, options: {
  headerRow: number; firstCol: number; lastCol: number; firstDataRow: number;
  /** Account section headers remain left-aligned. Never wrap them into a narrow date column. */
  sectionRows?: ReadonlySet<number>;
}): void {
  const { headerRow, firstCol, lastCol, firstDataRow, sectionRows } = options;
  const columns = [];
  const lastRow = ws.rowCount;
  for (let c = firstCol; c <= lastCol; c++) {
    const header = ws.getCell(headerRow, c).text;
    const key = normalize(header);
    const horizontal = alignmentFor(key);
    const description = /description|notes/.test(key);
    const min = horizontal === 'right' ? 20 : description ? 38 : key === 'no' || key === 'd c' ? 9 : 15;
    const max = horizontal === 'right' ? 32 : description ? 58 : 42;
    let width = Math.min(max, Math.max(min, ws.getColumn(c).width ?? min, Math.min(header.length + 4, max)));
    for (let r = firstDataRow; r <= lastRow; r++) {
      if (sectionRows?.has(r)) continue;
      const cell = ws.getCell(r, c);
      if (cell.isMerged) continue;
      const value = display(cell);
      if (value) width = Math.min(max, Math.max(width, ...value.split(/\r?\n/).map(line => Math.min(max, line.length + (horizontal === 'right' ? 5 : 3)))));
    }
    ws.getColumn(c).width = width;
    columns.push({ c, header, horizontal, width });
    const cell = ws.getCell(headerRow, c);
    cell.alignment = { horizontal: 'center', vertical: 'middle', wrapText: true, shrinkToFit: false };
  }
  ws.getRow(headerRow).height = Math.max(30, ...columns.map(col => 14 * linesFor(col.header, col.width - 2) + 8));
  for (let r = firstDataRow; r <= lastRow; r++) {
    const row = ws.getRow(r);
    if (sectionRows?.has(r)) {
      row.eachCell(cell => { if (cell.value !== null) cell.alignment = { ...cell.alignment, horizontal: 'left', vertical: 'middle', wrapText: false, shrinkToFit: false }; });
      continue;
    }
    if (!row.hasValues) continue;
    let height = 18;
    for (const col of columns) {
      const cell = row.getCell(col.c);
      if (cell.isMerged) continue;
      const value = display(cell);
      const wrap = col.horizontal !== 'right' && typeof cell.value !== 'number' && !(cell.value instanceof Date);
      cell.alignment = { horizontal: col.horizontal, vertical: 'middle', wrapText: wrap, shrinkToFit: false };
      if (wrap && value) height = Math.max(height, 14 * linesFor(value, col.width) + 4);
    }
    row.height = Math.min(409, Math.max(height, row.height ?? 0));
  }
}
