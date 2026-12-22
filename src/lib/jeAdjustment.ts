// Adjustment di Journal Entry: template jurnal penyesuaian umum, jurnal pembalik (reversal), dan helper tanggal.
// Semuanya memakai Journal Entry biasa (createJeDraftWithLines) -- tidak ada jalur khusus: jurnal hasil
// template / reversal tetap draft yang harus di-approve & di-post seperti jurnal lain, lalu ikut GL / TB / laporan.

import {
  createJeDraftWithLines, listJeDraftLines,
  type JeDraftLineInput, type JeUiEntry,
} from '@/lib/journalEntryStore';

export interface AdjTemplateLine {
  side: 'debit' | 'credit';
  /** Dipakai sebagai deskripsi awal baris (diisi otomatis; bisa diubah). */
  hint: string;
}

export interface AdjTemplate {
  id: string;
  label: string;
  category: string; // salah satu ADJ_CATEGORIES
  description: string;
  /** Default centang "Auto-reverse next period" (akrual: ya; penyusutan / amortisasi: tidak). */
  autoReverse: boolean;
  lines: AdjTemplateLine[];
}

export const ADJ_TEMPLATES: AdjTemplate[] = [
  { id: 'depreciation', label: 'Depreciation', category: 'Depreciation', description: 'Depreciation expense', autoReverse: false,
    lines: [{ side: 'debit', hint: 'Depreciation expense' }, { side: 'credit', hint: 'Accumulated depreciation' }] },
  { id: 'prepaid', label: 'Prepaid expense amortization', category: 'Prepaid', description: 'Amortization of prepaid expense', autoReverse: false,
    lines: [{ side: 'debit', hint: 'Expense' }, { side: 'credit', hint: 'Prepaid expense' }] },
  { id: 'accrued-expense', label: 'Accrued expense', category: 'Accrual', description: 'Accrued expense (not yet invoiced)', autoReverse: true,
    lines: [{ side: 'debit', hint: 'Expense' }, { side: 'credit', hint: 'Accrued liabilities' }] },
  { id: 'accrued-revenue', label: 'Accrued revenue', category: 'Accrual', description: 'Accrued revenue (earned, not yet invoiced)', autoReverse: true,
    lines: [{ side: 'debit', hint: 'Accrued receivable' }, { side: 'credit', hint: 'Revenue' }] },
  { id: 'unearned-revenue', label: 'Unearned revenue recognition', category: 'Deferred', description: 'Recognition of unearned revenue', autoReverse: false,
    lines: [{ side: 'debit', hint: 'Unearned revenue' }, { side: 'credit', hint: 'Revenue' }] },
  { id: 'tax-accrual', label: 'Tax accrual', category: 'Tax', description: 'Tax accrual for the period', autoReverse: false,
    lines: [{ side: 'debit', hint: 'Tax expense' }, { side: 'credit', hint: 'Tax payable' }] },
  { id: 'reclass', label: 'Reclassification', category: 'Reclass', description: 'Reclassification between accounts', autoReverse: false,
    lines: [{ side: 'debit', hint: 'To account' }, { side: 'credit', hint: 'From account' }] },
];

/** Tanggal pertama bulan berikutnya ('YYYY-MM-DD'), dihitung tanpa zona waktu supaya tidak bergeser sehari. */
export function firstDayNextMonth(iso: string): string {
  const [y, m] = iso.slice(0, 10).split('-').map(Number);
  if (!y || !m) return iso;
  const ny = m === 12 ? y + 1 : y;
  const nm = m === 12 ? 1 : m + 1;
  return `${ny}-${String(nm).padStart(2, '0')}-01`;
}

const BULAN = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
export function periodLabelFromIso(iso: string): string {
  const [y, m] = iso.slice(0, 10).split('-').map(Number);
  return y && m ? `${BULAN[m - 1]} ${y}` : '';
}

/** Balik sisi debit/kredit tiap baris -- hasilnya otomatis balance kalau jurnal asalnya balance. */
export function reverseLines(lines: JeDraftLineInput[]): JeDraftLineInput[] {
  return lines.map(l => ({ ...l, debit: l.credit, credit: l.debit }));
}

interface ReversalContext {
  clientId: string | null | undefined;
  managementClientId: string | null | undefined;
  createdByName?: string;
}

/**
 * Buat jurnal pembalik (draft) dari satu jurnal adjustment: tanggal = hari pertama bulan berikutnya,
 * debit/kredit dibalik, ditandai adjustment dengan kategori yang sama, dan mencatat nomor JE asal (reversal_of).
 * Dipakai: tombol "Create Reversal" di panel detail, dan opsi auto-reverse saat membuat adjustment baru.
 */
export async function createReversalFor(
  je: Pick<JeUiEntry, 'id' | 'jeNumber' | 'date' | 'description' | 'adjustmentCategory' | 'sourceReference'> & { isAdjustment?: boolean },
  ctx: ReversalContext,
  lines?: JeDraftLineInput[],
  reversalDate?: string,
): Promise<{ jeNumber: string; date: string }> {
  const srcLines: JeDraftLineInput[] = lines ?? (await listJeDraftLines(je.id)).map(l => ({
    account_code: l.account_code,
    account_name: l.account_name || undefined,
    description: l.description || undefined,
    debit: Number(l.debit) || 0,
    credit: Number(l.credit) || 0,
    cost_center: l.cost_center || undefined,
  }));
  if (srcLines.length < 2) throw new Error('The journal has no lines to reverse.');

  const date = reversalDate || firstDayNextMonth(je.date);
  let lastErr: unknown = null;
  // -REV, -REV2, -REV3 ... kalau nomor sudah terpakai (mis. reversal pernah dibuat).
  for (let i = 1; i <= 5; i++) {
    const no = `${je.jeNumber}-REV${i === 1 ? '' : i}`;
    try {
      await createJeDraftWithLines({
        client_id: ctx.clientId,
        management_client_id: ctx.managementClientId,
        je_number: no,
        entry_date: date,
        period_label: periodLabelFromIso(date),
        description: `Reversal of ${je.jeNumber}${je.description ? ` - ${je.description}` : ''}`,
        source_type: 'Manual',
        is_adjustment: je.isAdjustment ?? true, // auto-reverse adjustment tidak mengirim flag ini
        adjustment_category: (je.isAdjustment ?? true) ? je.adjustmentCategory || null : null,
        reversal_of: je.jeNumber,
        source_reference: je.sourceReference || undefined,
        currency: 'IDR',
        status: 'draft',
        created_by_name: ctx.createdByName,
        lines: reverseLines(srcLines),
      });
      return { jeNumber: no, date };
    } catch (e) {
      lastErr = e;
      const msg = e instanceof Error ? e.message : '';
      if (!/already used|DUPLICATE/i.test(msg)) throw e;
    }
  }
  throw lastErr instanceof Error ? lastErr : new Error('Failed to create reversal journal.');
}
