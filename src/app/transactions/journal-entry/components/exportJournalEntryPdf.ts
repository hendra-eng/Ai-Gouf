import { loadLogo } from '@/lib/imageUtils';
import { buildJournalEntryPdf } from './journalEntryPdfDocument';

export interface JournalEntryPdfLine {
  account_code: string;
  account_name: string;
  description: string;
  cost_center: string;
  debit: string;
  credit: string;
}

export interface JournalEntryPdfData {
  jeNumber: string;
  entryDate: string;
  period: string;
  sourceType: string;
  description: string;
  sourceReference: string;
  notes: string;
  /** Jenis jurnal, mis. "Adjusting entry · Accrual" (kosong = jurnal biasa, kolom Type tidak dicetak). */
  typeLabel?: string;
  lines: JournalEntryPdfLine[];
}

export interface JournalEntryPdfOptions {
  companyName: string;
  /** Data URL gambar logo klien (management_clients.logo). Kosong = kop teks saja. */
  logoDataUrl?: string | null;
  printedBy: string;
}

export async function exportJournalEntryPdf(data: JournalEntryPdfData, options: JournalEntryPdfOptions): Promise<void> {
  const logo = options.logoDataUrl ? await loadLogo(options.logoDataUrl) : null;
  const doc = buildJournalEntryPdf(data, options, logo);
  const safeName = (data.jeNumber || 'draft').replace(/[^A-Za-z0-9_-]+/g, '_');
  doc.save(`Journal-Entry-${safeName}.pdf`);
}
