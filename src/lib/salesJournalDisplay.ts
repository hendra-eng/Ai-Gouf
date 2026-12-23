type Amounts = {
  gross_amount: number;
  dpp: number;
  ppn: number;
  journal_dpp?: number;
  journal_ppn?: number;
};

// Prefer the actual General Ledger split from the API. Legacy response fallback
// uses recorded amounts, never a hardcoded 11% assumption for a tax-free invoice.
export function salesJournalAmounts(invoice: Amounts) {
  const dpp = invoice.journal_dpp ?? (invoice.dpp || invoice.gross_amount - invoice.ppn);
  const ppn = invoice.journal_ppn ?? (invoice.ppn || invoice.gross_amount - dpp);
  const vatRate = ppn === 0
    ? '0% (Non-PPN)'
    : dpp !== 0
      ? `${(ppn / dpp * 100).toLocaleString('en-US', { maximumFractionDigits: 2 })}% (effective)`
      : '—';
  return { dpp, ppn, vatRate };
}
