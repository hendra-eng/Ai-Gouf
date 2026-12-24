import type { GeneralLedger } from './generalLedgerStore';
import type { PrintColumn, PrintReport, PrintRow, PrintRowStyle } from './printExport';
import { buildGlDetailExcel } from './glDetailExcel';
import { formatAuditTime } from './transactionTime';

// Only Reports > General Ledger > Download > GL by Account uses this layout.
// The complete Financial Statement workbook has its own GL layout referenced by TB formulas.
export const GL_BY_ACCOUNT_COLUMNS: PrintColumn[] = [
  { key: 'date', header: 'Date', type: 'date', numberFormat: 'dd/mm/yyyy', width: 14 },
  { key: 'voucher', header: 'Journal No.', width: 26 },
  { key: 'source', header: 'Source', width: 14 },
  { key: 'number', header: 'Ref. No.', width: 22 },
  { key: 'description', header: 'Description', width: 48 },
  { key: 'debit', header: 'Debit', type: 'money', width: 18 },
  { key: 'credit', header: 'Credit', type: 'money', width: 18 },
  { key: 'balance', header: 'Balance', type: 'money', width: 20 },
];

export function buildGlByAccountReport(
  gl: GeneralLedger, companyName: string, printedBy?: string,
  displayCode: (code: string) => string = code => code,
): PrintReport {
  const rows: PrintRow[] = [];
  const rowStyles: (PrintRowStyle | undefined)[] = [];
  const push = (row: PrintRow, style?: PrintRowStyle) => { rows.push(row); rowStyles.push(style); };

  for (const a of gl.accounts) {
    push({ date: `${displayCode(a.account_code)} — ${a.account_name}` }, 'section');
    push({ description: 'Opening Balance', balance: a.opening_balance });
    for (const l of a.lines) {
      // Do not infer a balance across fiscal years: preserve the backend's P&L reset marker.
      if (l.year_reset) push({ description: `Fiscal year ${l.date.slice(0, 4)} — P&L balance starts from 0` }, 'section');
      push({
        date: l.date, voucher: l.journal_voucher_no || '', source: l.source,
        number: l.number, description: l.description,
        debit: l.debit, credit: l.credit, balance: l.balance,
      });
    }
    push({ description: 'Total Movement', debit: a.total_debit, credit: a.total_credit }, 'total');
    push({ description: 'Closing Balance', balance: a.closing_balance }, 'total');
  }

  const f = gl.filter;
  const working = f.status_filter === 'all';
  return {
    title: 'General Ledger',
    excelGlByAccount: true,
    excelGlWorking: working,
    orientation: 'landscape',
    fileBase: `General-Ledger-${f.start_date}_to_${f.end_date}`,
    companyName, printedBy,
    subtitle: `Period ${f.start_date} – ${f.end_date} · ${working ? 'Working (includes unposted)' : 'Actual (posted only)'} · IDR · Balance: positive = Debit, negative = Credit · P&L balances reset each fiscal year`,
    table: { columns: GL_BY_ACCOUNT_COLUMNS, rows, rowStyles },
  };
}

/** Keep the Working download filename and GL worksheet, but use the same
 * compact design as Actual and GL Detail. Full FS workbook remains untouched. */
export async function buildGlByAccountWorkingExcel(_gl: GeneralLedger, report: PrintReport): Promise<Blob> {
  return buildGlDetailExcel(report, formatAuditTime(new Date().toISOString()));
}
