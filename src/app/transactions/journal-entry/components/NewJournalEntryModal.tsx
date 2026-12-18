'use client';

import React, { useMemo, useState } from 'react';
import { toast } from 'sonner';
import { XMarkIcon, PlusIcon, TrashIcon, PrinterIcon } from '@heroicons/react/24/outline';
import { ADJ_CATEGORIES, createJeDraftWithLines, updateJeDraftFull, type JeDraftLineInput, type JeUiEntry, type JeUiLine } from '@/lib/journalEntryStore';
import { ADJ_TEMPLATES, createReversalFor, firstDayNextMonth } from '@/lib/jeAdjustment';
import { useActiveClient } from '@/lib/activeClient';
import { useClientCoa, type CoaAccount } from '@/lib/coaStore';
import { exportJournalEntryPdf } from './exportJournalEntryPdf';
import AccountNameAutocomplete from './AccountNameAutocomplete';
import { accNoDariKode, kodeAkun, useKodeAkun } from '@/lib/accountCode';

// Jumlah baris jurnal yang langsung tersedia saat form dibuka. Tetap bisa
// ditambah (Add Line) atau dikurangi sampai minimal 2 (syarat 1 debit + 1 kredit).
const DEFAULT_LINE_COUNT = 5;
const MIN_LINE_COUNT = 2;

const SOURCE_TYPES = ['Manual', 'Sales', 'Purchase', 'Expense', 'Cash', 'Bank', 'Payroll', 'Inventory', 'Fixed Assets', 'Tax'];

interface LineDraft {
  key: number;
  account_code: string;
  account_name: string;
  description: string;
  debit: string;
  credit: string;
  cost_center: string;
}

function baris_kosong(key: number): LineDraft {
  return { key, account_code: '', account_name: '', description: '', debit: '', credit: '', cost_center: '' };
}

function periodeDariTanggal(iso: string): string {
  try {
    const d = new Date(iso + 'T00:00:00');
    const names = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
    return `${names[d.getMonth()]} ${d.getFullYear()}`;
  } catch {
    return '';
  }
}

function nomorJeDefault(): string {
  const now = new Date();
  const yyyy = now.getFullYear();
  const mm = String(now.getMonth() + 1).padStart(2, '0');
  const rand = String(Math.floor(Math.random() * 9000) + 1000);
  return `JE-${yyyy}-${mm}-${rand}`;
}

const fmt = (n: number) => 'Rp ' + n.toLocaleString('id-ID');

export default function NewJournalEntryModal({
  clientId,
  createdByName,
  onClose,
  editing,
}: {
  clientId: string;
  createdByName: string;
  onClose: () => void;
  /** Mode edit: isi form dari jurnal yang ada, simpan lewat PUT /drafts/{id}/full (hanya draft/pending/exception/rejected). */
  editing?: { entry: JeUiEntry; lines: JeUiLine[] };
}) {
  const isEdit = !!editing;
  useKodeAkun(); // re-render saat peta kode akun (Source Account Code) dimuat
  const today = new Date().toISOString().slice(0, 10);
  const ed = editing?.entry;
  const [jeNumber, setJeNumber] = useState(ed?.jeNumber ?? nomorJeDefault());
  const [entryDate, setEntryDate] = useState((ed?.date || '').slice(0, 10) || today);
  const [periodLabel, setPeriodLabel] = useState(ed?.period ?? periodeDariTanggal(today));
  const [description, setDescription] = useState(ed?.description ?? '');
  const [sourceType, setSourceType] = useState(ed?.sourceType || 'Manual');
  const [isAdjustment, setIsAdjustment] = useState(ed?.isAdjustment ?? false);
  const [adjCategory, setAdjCategory] = useState(ed?.adjustmentCategory ?? '');
  const [autoReverse, setAutoReverse] = useState(false);
  // Template adjustment: id template terpilih, jumlah (diisi ke baris debit & kredit template), dan sisi tiap baris template.
  const [templateId, setTemplateId] = useState('');
  const [templateAmount, setTemplateAmount] = useState('');
  const [tplSides, setTplSides] = useState<Record<number, 'debit' | 'credit'>>({});
  const [sourceReference, setSourceReference] = useState(ed?.sourceReference ?? '');
  const [notes, setNotes] = useState(ed?.notes ?? '');
  const [lines, setLines] = useState<LineDraft[]>(() => editing
    ? editing.lines.map((l, i) => ({
        key: i + 1,
        account_code: l.accountCode,
        account_name: l.accountName,
        description: l.description,
        debit: l.debit ? String(l.debit) : '',
        credit: l.credit ? String(l.credit) : '',
        cost_center: l.costCenter ?? '',
      }))
    : Array.from({ length: DEFAULT_LINE_COUNT }, (_, i) => baris_kosong(i + 1)));
  const [nextKey, setNextKey] = useState((editing ? editing.lines.length : DEFAULT_LINE_COUNT) + 1);
  const [submitting, setSubmitting] = useState(false);
  const [printing, setPrinting] = useState(false);

  // Kop PDF (nama + logo) mengikuti perusahaan yang sedang aktif di dropdown header.
  const { clients, activeClientId, activeClientName } = useActiveClient();
  const activeClient = clients.find(c => c.id === activeClientId) ?? null;

  // Saran Account Name = COA milik klien yang dipilih di dropdown header.
  const { accounts: coaAccounts, loading: coaLoading } = useClientCoa(activeClientId, { activeOnly: true });
  const coaByAccNo = useMemo(() => new Map(coaAccounts.map(a => [a.acc_no, a])), [coaAccounts]);

  const pilihAkun = (key: number, akun: CoaAccount) => {
    setLines(prev => prev.map(l => (l.key === key ? { ...l, account_code: akun.acc_no, account_name: akun.account_name } : l)));
  };

  // Account Code diketik manual (kode tampilan / kode ZAFEB) & ada di COA -> nama akun ikut terisi.
  const lengkapiDariKode = (key: number, kode: string) => {
    const akun = coaByAccNo.get(accNoDariKode(kode));
    if (akun) pilihAkun(key, akun);
  };

  const totals = useMemo(() => {
    const debit = lines.reduce((s, l) => s + (Number(l.debit) || 0), 0);
    const credit = lines.reduce((s, l) => s + (Number(l.credit) || 0), 0);
    return { debit, credit, balanced: Math.abs(debit - credit) < 0.01 && debit > 0 };
  }, [lines]);

  const updateLine = (key: number, field: keyof LineDraft, value: string) => {
    setLines(prev => prev.map(l => (l.key === key ? { ...l, [field]: value } : l)));
  };

  // Terapkan template adjustment: tandai sebagai adjustment, isi kategori, deskripsi, auto-reverse, dan 2 baris (akun dipilih manual).
  const applyTemplate = (id: string) => {
    setTemplateId(id);
    setTemplateAmount('');
    const tpl = ADJ_TEMPLATES.find(t => t.id === id);
    if (!tpl) { setTplSides({}); return; }
    setIsAdjustment(true);
    setAdjCategory(tpl.category);
    setAutoReverse(tpl.autoReverse);
    setDescription(prev => prev.trim() ? prev : tpl.description);
    const baru = tpl.lines.map((tl, i) => ({ ...baris_kosong(nextKey + i), description: tl.hint }));
    setTplSides(Object.fromEntries(baru.map((l, i) => [l.key, tpl.lines[i].side])));
    setLines(baru);
    setNextKey(k => k + baru.length);
  };

  // Jumlah template: isi debit di baris sisi debit dan kredit di baris sisi kredit.
  const setAmount = (v: string) => {
    setTemplateAmount(v);
    setLines(prev => prev.map(l => {
      const side = tplSides[l.key];
      if (!side) return l;
      return side === 'debit' ? { ...l, debit: v, credit: '' } : { ...l, credit: v, debit: '' };
    }));
  };

  const addLine = () => {
    setLines(prev => [...prev, baris_kosong(nextKey)]);
    setNextKey(k => k + 1);
  };

  const removeLine = (key: number) => {
    setLines(prev => (prev.length <= MIN_LINE_COUNT ? prev : prev.filter(l => l.key !== key)));
  };

  // Cetak PDF dari isi form saat ini (tidak perlu sudah disimpan/balance).
  const printPdf = async () => {
    setPrinting(true);
    try {
      await exportJournalEntryPdf(
        {
          jeNumber, entryDate, period: periodLabel, sourceType, description, sourceReference, notes,
          typeLabel: isAdjustment ? `Adjusting entry${adjCategory ? ` · ${adjCategory}` : ''}` : undefined,
          lines,
        },
        {
          companyName: activeClient?.companyName || activeClientName || '',
          logoDataUrl: activeClient?.logo,
          printedBy: createdByName,
        },
      );
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to generate journal entry PDF');
    } finally {
      setPrinting(false);
    }
  };

  const submit = async () => {
    if (!jeNumber.trim() || !entryDate || !periodLabel.trim()) {
      toast.error('Please fill in JE Number, Entry Date, and Period first.');
      return;
    }
    const cleanedLines: JeDraftLineInput[] = [];
    for (let i = 0; i < lines.length; i++) {
      const l = lines[i];
      const debit = Number(l.debit) || 0;
      const credit = Number(l.credit) || 0;
      if (!l.account_code.trim()) {
        toast.error(`Line ${i + 1}: Account Code is required.`);
        return;
      }
      if (debit > 0 && credit > 0) {
        toast.error(`Line ${i + 1}: cannot fill both Debit and Credit.`);
        return;
      }
      if (debit === 0 && credit === 0) {
        toast.error(`Line ${i + 1}: Debit or Credit is required.`);
        return;
      }
      cleanedLines.push({
        account_code: accNoDariKode(l.account_code),
        account_name: l.account_name.trim() || undefined,
        description: l.description.trim() || undefined,
        debit, credit,
        cost_center: l.cost_center.trim() || undefined,
      });
    }
    if (!totals.balanced) {
      toast.error(`Journal entry is not balanced. Debit ${fmt(totals.debit)} ≠ Credit ${fmt(totals.credit)}.`);
      return;
    }

    setSubmitting(true);
    try {
      if (editing) {
        const diubah = await updateJeDraftFull(editing.entry.id, {
          je_number: jeNumber.trim(),
          entry_date: entryDate,
          period_label: periodLabel.trim(),
          description: description.trim(),
          source_reference: sourceReference.trim(),
          notes: notes.trim() || null,
          is_adjustment: isAdjustment,
          adjustment_category: isAdjustment && adjCategory ? adjCategory : null,
          lines: cleanedLines,
        });
        toast.success('Journal entry updated', { description: diubah.je_number });
        onClose();
        return;
      }
      const dibuat = await createJeDraftWithLines({
        client_id: clientId,
        management_client_id: activeClientId,
        je_number: jeNumber.trim(),
        entry_date: entryDate,
        period_label: periodLabel.trim(),
        description: description.trim() || undefined,
        source_type: sourceType,
        is_adjustment: isAdjustment,
        adjustment_category: isAdjustment && adjCategory ? adjCategory : null,
        source_reference: sourceReference.trim() || undefined,
        currency: 'IDR',
        status: 'draft',
        created_by_name: createdByName,
        notes: notes.trim() || undefined,
        lines: cleanedLines,
      });
      toast.success('Journal entry created successfully', { description: dibuat.je_number });
      // Auto-reverse: buat jurnal pembalik (draft) tanggal 1 bulan berikutnya. Kalau gagal, jurnal utama tetap tersimpan.
      if (isAdjustment && autoReverse) {
        try {
          const rev = await createReversalFor(
            { id: dibuat.id, jeNumber: dibuat.je_number, date: entryDate, description, adjustmentCategory: adjCategory, sourceReference: sourceReference.trim() },
            { clientId, managementClientId: activeClientId, createdByName },
            cleanedLines,
          );
          toast.success('Reversal journal created (draft)', { description: `${rev.jeNumber} · ${rev.date}` });
        } catch (err) {
          toast.error('Journal saved, but the reversal could not be created', { description: err instanceof Error ? err.message : undefined });
        }
      }
      onClose();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : isEdit ? 'Failed to update journal entry' : 'Failed to create journal entry');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
      <div className="je-card bg-card w-full max-w-3xl max-h-[90vh] overflow-y-auto scrollbar-thin p-6 space-y-4">
        <div className="flex items-center justify-between">
          <h3 className="text-base font-semibold text-foreground">{isEdit ? `Edit Journal Entry · ${editing!.entry.jeNumber}` : 'New Journal Entry'}</h3>
          <button onClick={onClose} className="p-1 hover:bg-muted rounded"><XMarkIcon className="w-4 h-4" /></button>
        </div>

        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          <div>
            <label className="text-[11px] text-muted-foreground">JE Number</label>
            <input value={jeNumber} onChange={e => setJeNumber(e.target.value)} className="je-input w-full mt-0.5" />
          </div>
          <div>
            <label className="text-[11px] text-muted-foreground">Entry Date</label>
            <input type="date" value={entryDate} onChange={e => { setEntryDate(e.target.value); setPeriodLabel(periodeDariTanggal(e.target.value)); }} className="je-input w-full mt-0.5" />
          </div>
          <div>
            <label className="text-[11px] text-muted-foreground">Period</label>
            <input value={periodLabel} onChange={e => setPeriodLabel(e.target.value)} className="je-input w-full mt-0.5" />
          </div>
          <div>
            <label className="text-[11px] text-muted-foreground">Source Type</label>
            <select value={sourceType} onChange={e => setSourceType(e.target.value)} disabled={isEdit} title={isEdit ? 'Source type cannot be changed after the journal is created' : undefined} className="je-select w-full mt-0.5 disabled:opacity-60">
              {isEdit && !SOURCE_TYPES.includes(sourceType) && <option value={sourceType}>{sourceType}</option>}
              {SOURCE_TYPES.map(s => <option key={s} value={s}>{s}</option>)}
            </select>
          </div>
          <div className="col-span-2">
            <label className="text-[11px] text-muted-foreground">Description</label>
            <input value={description} onChange={e => setDescription(e.target.value)} placeholder="Journal entry description" className="je-input w-full mt-0.5" />
          </div>
          <div className="col-span-2">
            <label className="text-[11px] text-muted-foreground">Source Reference (optional)</label>
            <input value={sourceReference} onChange={e => setSourceReference(e.target.value)} placeholder="mis. INV-2026-1847" className="je-input w-full mt-0.5" />
          </div>
          <div className="col-span-2 md:col-span-4 space-y-2">
            <label className="flex items-start gap-2 text-xs text-foreground cursor-pointer">
              <input type="checkbox" checked={isAdjustment} onChange={e => { setIsAdjustment(e.target.checked); if (!e.target.checked) { setAutoReverse(false); setAdjCategory(''); setTemplateId(''); } }} className="mt-0.5" />
              <span>
                <span className="font-semibold">Adjusting entry</span>
                <span className="block text-[11px] text-muted-foreground">Period-end adjustment (accruals, depreciation, reclass, etc.). It is posted like any journal and flows into the GL, Trial Balance and financial statements.</span>
              </span>
            </label>
            {isAdjustment && (
              <div className="grid grid-cols-2 md:grid-cols-4 gap-3 rounded-lg border border-violet-200 bg-violet-50/50 p-3">
                {!isEdit ? (
                <div className="col-span-2">
                  <label className="text-[11px] text-muted-foreground">Template (optional)</label>
                  <select value={templateId} onChange={e => applyTemplate(e.target.value)} className="je-select w-full mt-0.5">
                    <option value="">— Manual entry —</option>
                    {ADJ_TEMPLATES.map(t => <option key={t.id} value={t.id}>{t.label}</option>)}
                  </select>
                </div>
                ) : <div className="col-span-2" />}
                <div>
                  <label className="text-[11px] text-muted-foreground">Category</label>
                  <select value={adjCategory} onChange={e => setAdjCategory(e.target.value)} className="je-select w-full mt-0.5">
                    <option value="">— None —</option>
                    {ADJ_CATEGORIES.map(c => <option key={c} value={c}>{c}</option>)}
                  </select>
                </div>
                {templateId ? (
                  <div>
                    <label className="text-[11px] text-muted-foreground">Amount</label>
                    <input type="number" min="0" value={templateAmount} onChange={e => setAmount(e.target.value)} placeholder="0" className="je-input w-full mt-0.5 text-right" />
                  </div>
                ) : <div />}
                {!isEdit && (
                <label className="col-span-2 md:col-span-4 flex items-start gap-2 text-xs text-foreground cursor-pointer">
                  <input type="checkbox" checked={autoReverse} onChange={e => setAutoReverse(e.target.checked)} className="mt-0.5" />
                  <span>
                    <span className="font-semibold">Auto-reverse next period</span>
                    <span className="block text-[11px] text-muted-foreground">
                      Also creates a reversing draft (debit/credit swapped) dated {firstDayNextMonth(entryDate)}. It must be approved and posted like any other journal.
                    </span>
                  </span>
                </label>
                )}
              </div>
            )}
          </div>
        </div>

        <div>
          <div className="flex items-center justify-between mb-2">
            <label className="text-xs font-semibold text-foreground">Journal Lines</label>
            <button onClick={addLine} type="button" className="text-xs text-neutral-800 font-medium hover:underline flex items-center gap-1">
              <PlusIcon className="w-3.5 h-3.5" /> Add Line
            </button>
          </div>
          <div className="border border-border rounded-lg overflow-hidden">
            <table className="w-full text-xs">
              <thead>
                <tr className="bg-muted/40 border-b border-border">
                  <th className="px-2 py-2 text-left font-semibold text-muted-foreground">Account Code</th>
                  <th className="px-2 py-2 text-left font-semibold text-muted-foreground">Account Name</th>
                  <th className="px-2 py-2 text-left font-semibold text-muted-foreground">Description</th>
                  <th className="px-2 py-2 text-left font-semibold text-muted-foreground">Cost Center</th>
                  <th className="px-2 py-2 text-right font-semibold text-muted-foreground w-28">Debit</th>
                  <th className="px-2 py-2 text-right font-semibold text-muted-foreground w-28">Credit</th>
                  <th className="px-2 py-2 w-8" />
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {lines.map((l, idx) => (
                  <tr key={l.key}>
                    <td className="px-2 py-1.5"><input value={kodeAkun(l.account_code)} onChange={e => updateLine(l.key, 'account_code', e.target.value)} onBlur={e => lengkapiDariKode(l.key, e.target.value)} placeholder="1100" className="je-input w-full text-xs font-mono" /></td>
                    <td className="px-2 py-1.5">
                      <AccountNameAutocomplete
                        value={l.account_name}
                        accounts={coaAccounts}
                        loading={coaLoading}
                        noClient={!activeClientId}
                        onChange={v => updateLine(l.key, 'account_name', v)}
                        onSelect={akun => pilihAkun(l.key, akun)}
                        placeholder="Type to search account…"
                        className="je-input w-full text-xs"
                      />
                    </td>
                    <td className="px-2 py-1.5"><input value={l.description} onChange={e => updateLine(l.key, 'description', e.target.value)} className="je-input w-full text-xs" /></td>
                    <td className="px-2 py-1.5"><input value={l.cost_center} onChange={e => updateLine(l.key, 'cost_center', e.target.value)} className="je-input w-full text-xs" /></td>
                    <td className="px-2 py-1.5"><input type="number" min="0" step="0.01" value={l.debit} onChange={e => updateLine(l.key, 'debit', e.target.value)} placeholder="0.00" className="je-input w-full text-xs text-right" /></td>
                    <td className="px-2 py-1.5"><input type="number" min="0" step="0.01" value={l.credit} onChange={e => updateLine(l.key, 'credit', e.target.value)} placeholder="0.00" className="je-input w-full text-xs text-right" /></td>
                    <td className="px-2 py-1.5 text-center">
                      <button onClick={() => removeLine(l.key)} type="button" disabled={lines.length <= MIN_LINE_COUNT} className="text-muted-foreground hover:text-red-600 disabled:opacity-30 disabled:cursor-not-allowed">
                        <TrashIcon className="w-3.5 h-3.5" />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
              <tfoot>
                <tr className={`border-t ${totals.balanced ? 'bg-neutral-100 border-neutral-300' : 'bg-red-50 border-red-200'}`}>
                  <td colSpan={4} className={`px-2 py-2 text-right font-semibold ${totals.balanced ? 'text-neutral-900' : 'text-red-700'}`}>
                    {totals.balanced ? 'Balanced' : 'Not balanced'}
                  </td>
                  <td className={`px-2 py-2 text-right font-bold tabular-nums ${totals.balanced ? 'text-neutral-900' : 'text-red-700'}`}>{fmt(totals.debit)}</td>
                  <td className={`px-2 py-2 text-right font-bold tabular-nums ${totals.balanced ? 'text-neutral-900' : 'text-red-700'}`}>{fmt(totals.credit)}</td>
                  <td />
                </tr>
              </tfoot>
            </table>
          </div>
        </div>

        <div>
          <label className="text-[11px] text-muted-foreground">Notes (optional)</label>
          <textarea value={notes} onChange={e => setNotes(e.target.value)} rows={2} className="je-input w-full mt-0.5" />
        </div>

        <div className="flex gap-2 pt-2 border-t border-border">
          <button onClick={onClose} type="button" className="flex-1 py-2 border border-border rounded-lg text-xs font-medium hover:bg-muted transition-colors">Cancel</button>
          <button
            onClick={printPdf}
            type="button"
            disabled={printing}
            title={activeClient?.logo ? undefined : 'No logo uploaded for this company yet (add one in Clients > Edit Client)'}
            className="flex-1 py-2 border border-border rounded-lg text-xs font-medium hover:bg-muted transition-colors disabled:opacity-50 flex items-center justify-center gap-1.5"
          >
            <PrinterIcon className="w-3.5 h-3.5" /> {printing ? 'Generating…' : 'Print PDF'}
          </button>
          <button
            onClick={submit}
            type="button"
            disabled={submitting}
            className="flex-1 py-2 bg-blue-600 text-white rounded-lg text-xs font-semibold hover:bg-blue-700 transition-colors disabled:opacity-50"
          >
            {submitting ? 'Saving…' : isEdit ? 'Save Changes' : 'Save Journal Entry'}
          </button>
        </div>
      </div>
    </div>
  );
}
