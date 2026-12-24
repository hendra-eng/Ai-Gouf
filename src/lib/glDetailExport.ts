import type { GeneralLedger } from './generalLedgerStore';
import type { PrintColumn, PrintReport, PrintRow } from './printExport';

// Exactly 18 data columns (B:S); A is the existing narrow visual gutter.
export const GL_DETAIL_COLUMNS: PrintColumn[] = [
  { key: 'transaction_date', header: 'Transaction Date', type: 'date', width: 16, numberFormat: 'dd/mm/yyyy' },
  { key: 'journal_no', header: 'Journal No.', type: 'text', width: 25 },
  { key: 'journal_line_no', header: 'Journal Line No.', type: 'number', width: 13, numberFormat: '0' },
  { key: 'account_code', header: 'Account Code', type: 'text', width: 14 },
  { key: 'account_name', header: 'Account Name', type: 'text', width: 23 },
  { key: 'source_module', header: 'Source Module', type: 'text', width: 16 },
  { key: 'line_description', header: 'Line Description', type: 'text', width: 48 },
  { key: 'debit_idr', header: 'Debit (IDR)', type: 'money', width: 17 },
  { key: 'credit_idr', header: 'Credit (IDR)', type: 'money', width: 17 },
  { key: 'net_movement_idr', header: 'Net Movement (IDR)', type: 'money', width: 19 },
  { key: 'opening_balance_idr', header: 'Opening Balance (IDR)', type: 'money', width: 20 },
  { key: 'running_balance_idr', header: 'Running Balance (IDR)', type: 'money', width: 20 },
  { key: 'transaction_no', header: 'Transaction No.', type: 'text', width: 23 },
  { key: 'journal_difference_idr', header: 'Journal Difference (IDR)', type: 'money', width: 21 },
  { key: 'journal_validation', header: 'Journal Validation', type: 'text', width: 18 },
  { key: 'reference_no', header: 'Reference No.', type: 'text', width: 22 },
  { key: 'journal_status', header: 'Journal Status', type: 'text', width: 16 },
  { key: 'posted_at', header: 'Posted At', type: 'text', width: 34 },
];

const cents = (v: number) => Math.round((v + Number.EPSILON) * 100);
const str = (v: unknown) => String(v ?? '');
const order = (v: unknown) => typeof v === 'number' ? v : Number.MAX_SAFE_INTEGER;

export function buildGlDetailReport(gl: GeneralLedger, companyName: string, printedBy?: string): PrintReport {
  if (!gl.detail_company) throw new Error('GL Detail metadata unavailable. Deploy the updated backend first.');
  const lines = gl.accounts.flatMap(account => account.lines.map((line, index) => ({ account, line, index })));
  if (lines.some(({ line }) => !line.detail)) throw new Error('Incomplete GL Detail metadata. Please refresh and retry.');
  lines.sort((a, b) => a.line.date.localeCompare(b.line.date)
    || order(a.line.detail?.posting_sequence) - order(b.line.detail?.posting_sequence)
    || str(a.line.journal_id).localeCompare(str(b.line.journal_id))
    || order(a.line.detail?.journal_line_no) - order(b.line.detail?.journal_line_no)
    || a.account.account_code.localeCompare(b.account.account_code) || a.index - b.index);
  const balances = new Map<string, { cents: number; year: string }>();
  const rows: PrintRow[] = [];
  let debit = 0, credit = 0;
  for (const { account, line } of lines) {
    const meta = line.detail!;
    const code = account.account_code;
    const year = line.date.slice(0, 4);
    const old = balances.get(code);
    const reset = account.balance_basis === 'ytd' && (old?.year ?? gl.filter.start_date.slice(0, 4)) !== year;
    const opening = reset ? 0 : old?.cents ?? cents(account.opening_balance);
    const dr = cents(line.debit), cr = cents(line.credit);
    const running = opening + dr - cr;
    balances.set(code, { cents: running, year });
    debit += dr; credit += cr;
    rows.push({
      journal_line_no: meta.journal_line_no,
      journal_difference_idr: meta.journal_difference_idr,
      journal_validation: meta.journal_validation,
      reference_no: meta.reference_no,
      journal_status: meta.journal_status,
      posted_at: meta.posted_at,
      transaction_date: line.date,
      journal_no: meta.journal_no || line.journal_voucher_no,
      account_code: meta.account_code ?? code,
      account_name: account.account_name,
      source_module: line.source,
      transaction_no: line.number,
      line_description: line.description,
      debit_idr: dr / 100, credit_idr: cr / 100, net_movement_idr: (dr - cr) / 100,
      opening_balance_idr: !old || reset ? opening / 100 : null,
      running_balance_idr: running / 100,
    });
  }
  return {
    title: 'General Ledger',
    fileBase: `General-Ledger-Detail-${gl.filter.start_date}_to_${gl.filter.end_date}`,
    companyName: gl.detail_company.company_name || companyName,
    subtitle: `${gl.filter.start_date} – ${gl.filter.end_date} · GL Detail · ${gl.filter.status_filter === 'all' ? 'Working (all statuses)' : 'Actual (posted only)'}`,
    printedBy,
    excelGutter: true,
    excelGlDetail: true,
    excelGlWorking: gl.filter.status_filter === 'all',
    table: { columns: GL_DETAIL_COLUMNS, rows, totals: {
      line_description: 'TOTAL', debit_idr: debit / 100, credit_idr: credit / 100, net_movement_idr: (debit - credit) / 100,
    }},
  };
}
