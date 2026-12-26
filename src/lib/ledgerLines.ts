'use client';

// Baris jurnal posted terbaru untuk satu bagian laporan. Sumber: buku besar, sama dengan Trial Balance.
// Menggantikan TransactionsContext yang memanggil alamat server lama yang sudah tidak ada.

import { useQuery } from '@tanstack/react-query';
import { useActiveClient } from '@/lib/activeClient';
import type { Transaction } from '@/app/transactions/components/transactionData';
import { createV1Api } from '@/lib/v1Api';

export type LedgerSection = 'liability' | 'equity' | 'expense' | 'revenue';
export interface LedgerLine {
  id: string; date: string; source: string | null; number: string | null; account_code: string; account_name: string | null;
  description: string | null; party: string | null; debit: number; credit: number;
}
const api = createV1Api('/api/v1/reports/financial-statements', 'gouf-fs-changed');

export function useLedgerLines(section: LedgerSection, limit = 1000) {
  const { activeClientId, hydrated } = useActiveClient();
  const kid = activeClientId ? String(activeClientId) : null;
  const year = new Date().getFullYear();
  const q = useQuery({
    queryKey: ['fs', 'ledger-lines', kid, section, year, limit],
    queryFn: ({ signal }) => api.get<{ year: number; total: number; lines: LedgerLine[] }>('/ledger-lines', { management_client_id: kid, section, year, limit }, signal),
    enabled: hydrated && !!kid,
  });
  return { lines: q.data?.lines ?? [], total: q.data?.total ?? 0, loading: !hydrated || (!!kid && q.isPending), error: q.error instanceof Error ? q.error.message : null };
}

/** Bentuk baris yang dipakai tabel Liabilities dan Equity. */
export const toTransaction = (l: LedgerLine): Transaction => ({
  id: l.id, date: l.date, txId: l.number ?? '', accountCode: l.account_code, accountName: l.account_name ?? l.account_code, description: l.description ?? '',
  debit: l.debit, credit: l.credit, reference: l.number ?? '', party: l.party ?? '', category: '', type: l.debit > 0 ? 'debit' : 'credit', status: 'Posted',
  jeId: l.number ?? '', voucherNo: '', saldoAkhir: 0, cek: false,
});
