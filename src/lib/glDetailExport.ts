import type { GeneralLedger } from './generalLedgerStore';
import type { PrintColumn, PrintReport, PrintRow } from './printExport';

// GL Detail column order (B:BN); A is the existing optional export gutter.
// Transaction No. follows Running Balance; renderer maps values and styles by column key.
export const GL_DETAIL_COLUMNS: PrintColumn[] = [
  { key: 'transaction_date', header: 'Transaction Date', type: 'date', width: 19 },
  { key: 'journal_no', header: 'Journal No.', type: 'text', width: 36 },
  { key: 'journal_line_no', header: 'Journal Line No.', type: 'number', width: 19, numberFormat: '0' },
  { key: 'account_code', header: 'Account Code', type: 'text', width: 16 },
  { key: 'account_name', header: 'Account Name', type: 'text', width: 25 },
  { key: 'source_module', header: 'Source Module', type: 'text', width: 16 },
  { key: 'line_description', header: 'Line Description', type: 'text', width: 46 },
  { key: 'debit_idr', header: 'Debit (IDR)', type: 'money', width: 16 },
  { key: 'credit_idr', header: 'Credit (IDR)', type: 'money', width: 16 },
  { key: 'net_movement_idr', header: 'Net Movement (IDR)', type: 'money', width: 21 },
  { key: 'opening_balance_idr', header: 'Opening Balance (IDR)', type: 'money', width: 24 },
  { key: 'running_balance_idr', header: 'Running Balance (IDR)', type: 'money', width: 24 },
  { key: 'transaction_no', header: 'Transaction No.', type: 'text', width: 36 },
  { key: 'journal_difference_idr', header: 'Journal Difference (IDR)', type: 'money', width: 27 },
  { key: 'journal_validation', header: 'Journal Validation', type: 'text', width: 21 },
  { key: 'company_code', header: 'Company Code', type: 'text', width: 16 },
  { key: 'company_name', header: 'Company Name', type: 'text', width: 25 },
  { key: 'fiscal_year', header: 'Fiscal Year', type: 'number', width: 16, numberFormat: '0' },
  { key: 'accounting_period', header: 'Accounting Period', type: 'text', width: 20 },
  { key: 'posting_date', header: 'Posting Date', type: 'date', width: 16 },
  { key: 'posting_sequence', header: 'Posting Sequence', type: 'number', width: 19, numberFormat: '0' },
  { key: 'journal_id', header: 'Journal ID', type: 'text', width: 36 },
  { key: 'journal_line_id', header: 'Journal Line ID', type: 'text', width: 36 },
  { key: 'journal_type', header: 'Journal Type', type: 'text', width: 16 },
  { key: 'reference_no', header: 'Reference No.', type: 'text', width: 16 },
  { key: 'document_no', header: 'Document No.', type: 'text', width: 16 },
  { key: 'document_date', header: 'Document Date', type: 'date', width: 16 },
  { key: 'account_classification', header: 'Account Classification', type: 'text', width: 25 },
  { key: 'account_head', header: 'Account Head', type: 'text', width: 16 },
  { key: 'account_sub', header: 'Account Sub', type: 'text', width: 16 },
  { key: 'ifrs_aligned_group', header: 'IFRS-aligned Group', type: 'text', width: 21 },
  { key: 'standard_account_code', header: 'Standard Account Code', type: 'text', width: 24 },
  { key: 'ifrs_taxonomy_reference', header: 'IFRS Taxonomy Reference', type: 'text', width: 25 },
  { key: 'normal_balance', header: 'Normal Balance', type: 'text', width: 17 },
  { key: 'counter_account_code', header: 'Counter Account Code', type: 'text', width: 23 },
  { key: 'counter_account_name', header: 'Counter Account Name', type: 'text', width: 25 },
  { key: 'header_description', header: 'Header Description', type: 'text', width: 46 },
  { key: 'partner_type', header: 'Partner Type', type: 'text', width: 16 },
  { key: 'partner_code', header: 'Partner Code', type: 'text', width: 16 },
  { key: 'partner_name', header: 'Partner Name', type: 'text', width: 25 },
  { key: 'due_date', header: 'Due Date', type: 'date', width: 16 },
  { key: 'currency_code', header: 'Currency Code', type: 'text', width: 16 },
  { key: 'exchange_rate', header: 'Exchange Rate', type: 'number', width: 16, numberFormat: '0.########' },
  { key: 'original_debit', header: 'Original Debit', type: 'money', width: 17 },
  { key: 'original_credit', header: 'Original Credit', type: 'money', width: 18 },
  { key: 'branch_code', header: 'Branch Code', type: 'text', width: 16 },
  { key: 'branch_name', header: 'Branch Name', type: 'text', width: 25 },
  { key: 'department', header: 'Department', type: 'text', width: 16 },
  { key: 'cost_center', header: 'Cost Center', type: 'text', width: 16 },
  { key: 'project_code', header: 'Project Code', type: 'text', width: 16 },
  { key: 'project_name', header: 'Project Name', type: 'text', width: 25 },
  { key: 'intercompany_partner', header: 'Intercompany Partner', type: 'text', width: 23 },
  { key: 'related_party_flag', header: 'Related Party Flag', type: 'text', width: 21 },
  { key: 'journal_status', header: 'Journal Status', type: 'text', width: 17 },
  { key: 'reversal_flag', header: 'Reversal Flag', type: 'text', width: 16 },
  { key: 'original_journal_no', header: 'Original Journal No.', type: 'text', width: 36 },
  { key: 'reversal_journal_no', header: 'Reversal Journal No.', type: 'text', width: 36 },
  { key: 'created_by', header: 'Created By', type: 'text', width: 16 },
  { key: 'created_at', header: 'Created At', type: 'text', width: 34 },
  { key: 'approved_by', header: 'Approved By', type: 'text', width: 16 },
  { key: 'approved_at', header: 'Approved At', type: 'text', width: 34 },
  { key: 'posted_by', header: 'Posted By', type: 'text', width: 16 },
  { key: 'posted_at', header: 'Posted At', type: 'text', width: 34 },
  { key: 'last_modified_by', header: 'Last Modified By', type: 'text', width: 19 },
  { key: 'last_modified_at', header: 'Last Modified At', type: 'text', width: 34 },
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
      ...meta,
      transaction_date: line.date,
      journal_no: meta.journal_no ?? line.journal_voucher_no,
      account_code: meta.account_code ?? code,
      account_name: account.account_name,
      source_module: line.source,
      transaction_no: line.number,
      line_description: line.description,
      debit_idr: dr / 100, credit_idr: cr / 100, net_movement_idr: (dr - cr) / 100,
      opening_balance_idr: !old || reset ? opening / 100 : null,
      running_balance_idr: running / 100,
      journal_id: line.journal_id,
      account_classification: account.classification,
      normal_balance: account.normal_balance,
      branch_name: meta.branch_name ?? line.branch,
      department: meta.department ?? line.department,
      cost_center: meta.cost_center ?? line.cost_center,
      project_name: meta.project_name ?? line.project,
    });
  }
  return {
    title: 'General Ledger',
    fileBase: `General-Ledger-Detail-${gl.filter.start_date}_to_${gl.filter.end_date}`,
    companyName: gl.detail_company.company_name || companyName,
    subtitle: `${gl.filter.start_date} – ${gl.filter.end_date} · GL Detail · ${gl.filter.status_filter === 'all' ? 'Working (all statuses)' : 'Actual (posted only)'}`,
    printedBy,
    excelGutter: true,
    excelGlLayout: true,
    excelGlWorking: gl.filter.status_filter === 'all',
    table: { columns: GL_DETAIL_COLUMNS, rows, totals: {
      line_description: 'TOTAL', debit_idr: debit / 100, credit_idr: credit / 100, net_movement_idr: (debit - credit) / 100,
    }},
  };
}
