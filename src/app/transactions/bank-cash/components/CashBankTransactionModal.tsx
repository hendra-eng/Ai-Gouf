'use client';

import JournalVoucherField from '@/components/arap/JournalVoucherField';
import ZafebSelect from '@/components/shared/ZafebSelect';
import DimensionFields from '@/components/shared/DimensionFields';
import { dimensionsFrom, dimensionsPayload, emptyDimensions } from '@/lib/dimensionsStore';
import { FormDocumentsHint, FORM_GRID, FORM_MAIN, FORM_ASIDE, FormHeader, FormPanel, FormActions, JournalRows, TransactionEditor, FORM_BUTTON, FORM_PRIMARY } from '@/app/transactions/components/TransactionFormLayout';

// Form transaksi Cash & Bank: input manual (kas tunai / kas kecil / bank tanpa
// rekening koran) dan edit transaksi DRAFT (termasuk hasil Reconciliation).
// Baris lawan bisa pelunasan invoice (receipt -> Sales, payment -> Purchase)
// atau akun bebas. Nominal kas = total baris lawan (backend menghitung ulang
// & memvalidasi sisa tagihan). Transaksi dari Bank Feed: arah, tanggal &
// akun bank mengikuti mutasi, total baris wajib sama dengan nominal mutasi.

import React, { useEffect, useMemo, useState } from 'react';
import { toast } from 'sonner';
import { inputCls } from '@/components/arap/arapUi';
import { PlusIcon, TrashIcon } from '@heroicons/react/24/outline';
import { formatIDR } from '../lib/formatMoney';
import { parseCashAmount } from '../lib/cashAmount';
import { useActiveClient } from '@/lib/activeClient';
import {
  createBcTransaction,
  previewBcTransaction,
  type BcJournalLine,
  type BcTxInput,
  updateBcTransaction,
  useBcAccounts,
  useBcOpenInvoices,
  CASH_TYPE_LABEL,
  type BcTransaction,
  type Direction,
} from '@/lib/bankCashStore';
import { Eye, X } from 'lucide-react';
import { JournalTable } from '@/app/transactions/components/PreviewLayout';
import { kodeAkun, useKodeAkun } from '@/lib/accountCode';

const KATEGORI: Record<Direction, string[]> = {
  receipt: ['Customer Payment', 'Other Income', 'Interest Income', 'Capital Injection', 'Loan Received', 'Transfer In', 'Other'],
  payment: ['Vendor Payment', 'Expense', 'Bank Charges', 'Tax Payment', 'Salary', 'Loan Repayment', 'Transfer Out', 'Other'],
};

interface Baris {
  key: number;
  type: 'invoice' | 'account';
  invoiceId: string;
  coaId: string;
  side: 'debit' | 'credit';
  amount: string;
  description: string;
  cari: string;
}

let seq = 0;
const hariIni = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
};
const sisiLawan = (d: Direction): 'debit' | 'credit' => (d === 'receipt' ? 'credit' : 'debit');
const barisKosong = (d: Direction, type: Baris['type'] = 'invoice'): Baris => ({
  key: ++seq, type, invoiceId: '', coaId: '', side: sisiLawan(d), amount: '', description: '', cari: '',
});

/** Isian awal dari tombol "Record Payment/Receipt" di tab Payables/Receivables. */
export interface BcPreset {
  direction: Direction;
  invoiceId: string;
  /** Sisa yang bisa dibayar (sudah dikurangi pembayaran dalam proses). */
  amount: number;
  /** Vendor / customer. */
  party?: string;
}

export default function CashBankTransactionModal({ open, onClose, initial, preset, onSaved, inline = false }: {
  open: boolean;
  inline?: boolean;
  onClose: () => void;
  /** Transaksi baru dengan invoice, arah, dan nominal sudah terisi (abaikan kalau `initial` ada). */
  preset?: BcPreset | null;
  /** Transaksi DRAFT yang diedit; kosong = transaksi baru. */
  initial?: BcTransaction | null;
  onSaved?: (tx: BcTransaction) => void;
}) {
  useKodeAkun(); // re-render saat peta kode akun (Source Account Code) dimuat
  const { activeClientId } = useActiveClient();
  const clientId = activeClientId ? String(activeClientId) : null;
  const { accounts } = useBcAccounts(open ? clientId : null);
  const dariBankFeed = initial?.source === 'bank_feed';

  const [direction, setDirection] = useState<Direction>('receipt');
  const [tanggal, setTanggal] = useState(hariIni());
  const [bankCoaId, setBankCoaId] = useState('');
  const [kategori, setKategori] = useState('');
  const [pihak, setPihak] = useState('');
  const [referensi, setReferensi] = useState('');
  const [keterangan, setKeterangan] = useState('');
  const [segmen, setSegmen] = useState(emptyDimensions);
  const [baris, setBaris] = useState<Baris[]>([barisKosong('receipt')]);
  const [menyimpan, setMenyimpan] = useState(false);
  const [review, setReview] = useState<{amount:number; journal:BcJournalLine[]} | null>(null);
  const [previewing, setPreviewing] = useState(false);
  const [pesan, setPesan] = useState<string | null>(null);

  const invSales = useBcOpenInvoices(open && direction === 'receipt' ? clientId : null, 'sales');
  const invPurchase = useBcOpenInvoices(open && direction === 'payment' ? clientId : null, 'purchase');
  const invoices = direction === 'receipt' ? invSales.invoices : invPurchase.invoices;

  // Isi ulang form tiap dibuka.
  useEffect(() => {
    if (!open) return;
    setPesan(null);
    setReview(null);
    setSegmen(dimensionsFrom(initial));
    if (initial) {
      setDirection(initial.direction);
      setTanggal(initial.tx_date);
      setBankCoaId(initial.bank_coa_id);
      setKategori(initial.category || '');
      setPihak(initial.counterparty || '');
      setReferensi(initial.reference || '');
      setKeterangan(initial.description || '');
      setBaris(initial.lines.map((l) => ({
        key: ++seq,
        type: l.line_type === 'account' ? 'account' : 'invoice',
        invoiceId: l.sales_invoice_id || l.purchase_transaction_id || '',
        coaId: l.coa_id || '',
        side: l.debit > 0 ? 'debit' : 'credit',
        amount: String(l.debit || l.credit),
        description: l.description || '',
        cari: '',
      })));
    } else if (preset) {
      setDirection(preset.direction);
      setTanggal(hariIni());
      setKategori(preset.direction === 'receipt' ? 'Customer Payment' : 'Vendor Payment');
      setPihak(preset.party || '');
      setReferensi('');
      setKeterangan('');
      setBaris([{ ...barisKosong(preset.direction), invoiceId: preset.invoiceId, amount: String(Math.round(preset.amount * 100) / 100) }]);
    } else {
      setDirection('receipt');
      setTanggal(hariIni());
      setKategori('');
      setPihak('');
      setReferensi('');
      setKeterangan('');
      setBaris([barisKosong('receipt')]);
    }
  }, [open, initial, preset]);

  const akunKas = useMemo(() => accounts.filter((a) => a.cash_type && a.is_active), [accounts]);
  const akunLawan = useMemo(() => accounts.filter((a) => a.is_active && a.id !== bankCoaId), [accounts, bankCoaId]);

  useEffect(() => {
    if (open && !initial && !akunKas.some((a) => a.id === bankCoaId)) setBankCoaId(akunKas[0]?.id ?? '');
  }, [open, initial, akunKas, bankCoaId]);

  // Sisa invoice yang bisa dipakai di form ini = outstanding + alokasi transaksi ini sendiri (saat edit).
  const sisaInvoice = useMemo(() => {
    const peta = new Map(invoices.map((i) => [i.id, i.outstanding]));
    initial?.lines.forEach((l) => {
      const id = l.sales_invoice_id || l.purchase_transaction_id;
      if (id && peta.has(id)) peta.set(id, (peta.get(id) || 0) + l.amount);
    });
    return peta;
  }, [invoices, initial]);

  const nominal = useMemo(() => baris.reduce((n, b) => {
    const v = parseCashAmount(b.amount) || 0;
    if (b.type === 'invoice') return n + v;
    return n + (b.side === sisiLawan(direction) ? v : -v);
  }, 0), [baris, direction]);

  const ubah = (key: number, patch: Partial<Baris>) => setBaris((prev) => prev.map((b) => (b.key === key ? { ...b, ...patch } : b)));

  const gantiArah = (d: Direction) => {
    if (dariBankFeed || d === direction) return;
    setDirection(d);
    setKategori('');
    setBaris([barisKosong(d)]);
  };

  const prepare = (): BcTxInput | undefined => {
    if (initial && (initial.adjustment || initial.lines.some(l => l.is_adjustment || l.fx_amount != null || l.is_fx_difference))) {
      return void setPesan("This draft contains FX or reconciliation adjustments. Amend it through the original settlement/reconciliation workflow to preserve those details.");
    }
    setPesan(null);
    if (!clientId) return void setPesan('Select an active company first.');
    if (!bankCoaId) return void setPesan('Select a cash/bank account.');
    if (baris.some((b) => (b.type === 'invoice' ? !b.invoiceId : !b.coaId))) return void setPesan('Fill in the invoice / account on every line.');
    if (baris.some((b) => !(parseCashAmount(b.amount) > 0))) return void setPesan('Enter a valid positive amount (e.g. 10.000.000 or 10000000).');
    if (nominal <= 0) return void setPesan('The transaction total must be greater than 0 — check the debit/credit side of account lines.');
    if (dariBankFeed && Math.abs(nominal - initial!.amount) > 0.5) {
      return void setPesan(`Line total must equal the bank line amount (${formatIDR(initial!.amount)}).`);
    }
    return {
      client_id: clientId,
      direction,
      tx_date: tanggal,
      bank_coa_id: bankCoaId,
      category: kategori || null,
      counterparty: pihak || null,
      reference: referensi || null,
      description: keterangan || null,
      ...dimensionsPayload(segmen),
      lines: baris.map((b) => b.type === 'invoice'
        ? { type: direction === 'receipt' ? 'sales_invoice' as const : 'purchase' as const, invoice_id: b.invoiceId, amount: parseCashAmount(b.amount), description: b.description || null }
        : { type: 'account' as const, coa_id: b.coaId, side: b.side, amount: parseCashAmount(b.amount), description: b.description || null }),
    };
  };

  const simpan = async () => {
    const input = prepare();
    if (!input || menyimpan || previewing) return;
    setMenyimpan(true);
    try {
      const { data, message } = initial ? await updateBcTransaction(initial.id, input) : await createBcTransaction(input);
      toast.success(message, { description: `${data.tx_number} · ${formatIDR(data.amount)}` });
      onSaved?.(data);
      onClose();
    } catch (e: any) {
      setPesan(e?.message || 'Failed to save the transaction.');
    } finally {
      setMenyimpan(false);
    }
  };

  const preview = async () => {
    const input = prepare();
    if (!input || previewing || menyimpan) return;
    setPreviewing(true);
    try { setReview(await previewBcTransaction(input, initial?.id)); }
    catch (e) { setPesan(e instanceof Error ? e.message : 'Unable to validate journal.'); }
    finally { setPreviewing(false); }
  };

  if (!open) return null;
  const input = inputCls;

  return (
    <TransactionEditor inline={inline} label="Cash & Bank Transaction">
        <FormHeader title={initial ? `Edit ${initial.tx_number}` : 'Add Cash & Bank Transaction'} onBack={onClose} status={initial ? <span className="rounded-full bg-muted px-3 py-1 text-xs font-medium">{initial.status.replace(/_/g, " ")}</span> : undefined} subtitle={dariBankFeed ? 'From Source Data: direction, date and bank account follow the selected line.' : undefined} />
        <div className={FORM_GRID} inert={previewing || menyimpan}><div className={FORM_MAIN}>
        <FormPanel title="Transaction Information">
        <div className="mb-4 flex flex-wrap items-center gap-1 bg-muted rounded-lg p-1 border border-border w-fit">
          {(['receipt', 'payment'] as const).map((d) => (
            <button
              key={d}
              onClick={() => gantiArah(d)}
              disabled={dariBankFeed && d !== direction}
              className={`px-4 py-1.5 rounded-md text-xs font-semibold transition-colors disabled:opacity-40 ${
                direction === d ? 'bg-card text-[#0F7D4E] shadow-card' : 'text-neutral-500 hover:text-neutral-900'
              }`}
            >
              {d === 'receipt' ? 'Cash Receipt (money in)' : 'Cash Payment (money out)'}
            </button>
          ))}
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <JournalVoucherField value={initial?.journal_voucher_no} />
          <label className="block">
            <span className="text-[11px] text-neutral-500">Date</span>
            <input type="date" value={tanggal} onChange={(e) => setTanggal(e.target.value)} disabled={dariBankFeed} className={`mt-1 ${input}`} />
          </label>
          <label className="block">
            <span className="text-[11px] text-neutral-500">Cash / bank account</span>
            <ZafebSelect value={bankCoaId} onChange={(e) => setBankCoaId(e.target.value)} disabled={dariBankFeed} className={`mt-1 ${input}`}>
              {akunKas.length === 0 && <option value="">No cash/bank account in the COA yet</option>}
              {akunKas.map((a) => (
                <option key={a.id} value={a.id}>{kodeAkun(a.code)} - {a.name} ({a.cash_type ? CASH_TYPE_LABEL[a.cash_type] : ''})</option>
              ))}
            </ZafebSelect>
          </label>
          <label className="block">
            <span className="text-[11px] text-neutral-500">Category</span>
            <input list={`kategori-${direction}`} value={kategori} onChange={(e) => setKategori(e.target.value)} placeholder="Select or type…" className={`mt-1 ${input}`} />
            <datalist id={`kategori-${direction}`}>
              {KATEGORI[direction].map((k) => <option key={k} value={k} />)}
            </datalist>
          </label>
          <label className="block">
            <span className="text-[11px] text-neutral-500">Party (customer / vendor / other)</span>
            <input value={pihak} onChange={(e) => setPihak(e.target.value)} placeholder="Taken from the invoice if left empty" className={`mt-1 ${input}`} />
          </label>
          <label className="block">
            <span className="text-[11px] text-neutral-500">Reference (voucher / slip no.)</span>
            <input value={referensi} onChange={(e) => setReferensi(e.target.value)} className={`mt-1 ${input}`} />
          </label>
          <label className="block">
            <span className="text-[11px] text-neutral-500">Description</span>
            <input value={keterangan} onChange={(e) => setKeterangan(e.target.value)} className={`mt-1 ${input}`} />
          </label>
          <DimensionFields clientId={clientId} value={segmen} onChange={setSegmen} inputClassName={`mt-1 ${input}`}
            placeholder={baris.some((b) => b.type === 'invoice') ? 'Taken from the invoice if left empty' : 'Optional'} />
        </div></FormPanel>

        <FormPanel title="Transaction Details" subtitle="Allocate to invoices or other accounts."><div className="space-y-2">
          {baris.map((b) => {
            const q = b.cari.trim().toLowerCase();
            const pilihanAkun = akunLawan.filter((a) => a.id === b.coaId || !q || `${a.code} ${kodeAkun(a.code)} ${a.name}`.toLowerCase().includes(q)).slice(0, 80);
            const inv = invoices.find((i) => i.id === b.invoiceId);
            return (
              <div key={b.key} className="rounded-lg border border-border bg-muted/20 p-3 space-y-2">
                <div className="flex items-center gap-2">
                  <ZafebSelect
                    value={b.type}
                    onChange={(e) => ubah(b.key, { type: e.target.value as Baris['type'], invoiceId: '', coaId: '', side: sisiLawan(direction) })}
                    className="rounded-lg border border-border bg-card px-2 py-1.5 text-xs"
                  >
                    <option value="invoice">{direction === 'receipt' ? 'Sales invoice settlement' : 'Purchase payment'}</option>
                    <option value="account">Other account</option>
                  </ZafebSelect>
                  <div className="flex-1" />
                  {baris.length > 1 && (
                    <button onClick={() => setBaris((prev) => prev.filter((x) => x.key !== b.key))} className="p-1 text-neutral-500 hover:text-rose-600" title="Delete line">
                      <TrashIcon className="w-3.5 h-3.5" />
                    </button>
                  )}
                </div>

                {b.type === 'invoice' ? (
                  <ZafebSelect
                    value={b.invoiceId}
                    onChange={(e) => {
                      const sisa = sisaInvoice.get(e.target.value) ?? 0;
                      ubah(b.key, { invoiceId: e.target.value, amount: b.amount || (sisa > 0 ? String(sisa) : '') });
                    }}
                    className={input}
                  >
                    <option value="">— select {direction === 'receipt' ? 'Sales invoice' : 'Purchase'} —</option>
                    {invoices
                      .filter((i) => i.id === b.invoiceId || (sisaInvoice.get(i.id) ?? 0) > 0.5)
                      .map((i) => (
                        <option key={i.id} value={i.id}>
                          {i.no} · {i.party || '—'} · outstanding {formatIDR(sisaInvoice.get(i.id) ?? 0)}
                        </option>
                      ))}
                  </ZafebSelect>
                ) : (
                  <div className="grid grid-cols-1 sm:grid-cols-[1fr_1.4fr] gap-2">
                    <input value={b.cari} onChange={(e) => ubah(b.key, { cari: e.target.value })} placeholder="Search account (no. or name)…" className={input} />
                    <ZafebSelect value={b.coaId} onChange={(e) => ubah(b.key, { coaId: e.target.value })} className={input}>
                      <option value="">— select account —</option>
                      {pilihanAkun.map((a) => <option key={a.id} value={a.id}>{kodeAkun(a.code)} · {a.name}</option>)}
                    </ZafebSelect>
                  </div>
                )}

                <div className="flex flex-wrap items-center gap-2">
                  {b.type === 'account' && (
                    <ZafebSelect value={b.side} onChange={(e) => ubah(b.key, { side: e.target.value as Baris['side'] })} className="rounded-lg border border-border bg-card px-2 py-1.5 text-xs">
                      <option value="debit">Debit</option>
                      <option value="credit">Credit</option>
                    </ZafebSelect>
                  )}
                  <input
                    type="text" inputMode="decimal" value={b.amount} aria-label="Amount (IDR)"
                    onChange={(e) => ubah(b.key, { amount: e.target.value })}
                    placeholder="e.g. 10.000.000"
                    className="min-w-0 w-32 sm:w-44 shrink-0 rounded-lg border border-border bg-card px-2.5 py-1.5 text-xs tabular-nums text-right"
                  />
                  <input value={b.description} onChange={(e) => ubah(b.key, { description: e.target.value })} placeholder="Line description (optional)" className={input} />
                </div>
                {b.amount && !Number.isFinite(parseCashAmount(b.amount)) && <p className="text-[11px] text-rose-700">Invalid amount. Use 10000000 or 10.000.000,00.</p>}
                {inv && parseCashAmount(b.amount) > (sisaInvoice.get(inv.id) ?? 0) + 0.5 && (
                  <p className="text-[11px] text-rose-700">Exceeds the outstanding amount {formatIDR(sisaInvoice.get(inv.id) ?? 0)}.</p>
                )}
              </div>
            );
          })}
          <div className="flex gap-3">
            <button onClick={() => setBaris((prev) => [...prev, barisKosong(direction, 'invoice')])} className="flex items-center gap-1 text-xs font-semibold text-[#0F7D4E] hover:underline">
              <PlusIcon className="w-3 h-3" /> Add invoice
            </button>
            <button onClick={() => setBaris((prev) => [...prev, barisKosong(direction, 'account')])} className="flex items-center gap-1 text-xs font-semibold text-[#0F7D4E] hover:underline">
              <PlusIcon className="w-3 h-3" /> Add account (e.g. bank charges)
            </button>
          </div>
        </div>

        </FormPanel>
        <FormDocumentsHint />
        </div><aside className={FORM_ASIDE}>
          <FormPanel title="Summary">
            <p className="text-sm text-muted-foreground">{direction === 'receipt' ? 'Money in' : 'Money out'}</p>
            <p className={`mt-1 text-xl font-semibold tabular-nums ${nominal > 0 ? 'text-[#0F7D4E]' : 'text-rose-600'}`}>{formatIDR(nominal)}</p>
            {dariBankFeed && <p className="mt-2 text-xs text-muted-foreground">Required bank amount: {formatIDR(initial!.amount)}</p>}
          </FormPanel>
          <FormPanel title="Journal Preview" subtitle="Estimated allocation. Invoice account mapping is confirmed when saved.">
            <JournalRows rows={[
              ...(nominal > 0 ? [{label:akunKas.find(a=>a.id===bankCoaId)?.name || 'Cash / bank account', debit: direction === 'receipt' ? formatIDR(nominal) : undefined, credit: direction === 'payment' ? formatIDR(nominal) : undefined}] : []),
              ...baris.filter(b=>parseCashAmount(b.amount)>0).map(b=>{
                const side = b.type === 'invoice' ? sisiLawan(direction) : b.side;
                const label = b.type === 'invoice' ? `${direction === 'receipt' ? 'Accounts Receivable' : 'Accounts Payable'} · ${invoices.find(i=>i.id===b.invoiceId)?.no || 'Select invoice'}` : akunLawan.find(a=>a.id===b.coaId)?.name || 'Select account';
                return {label, description:b.description, debit:side==='debit'?formatIDR(parseCashAmount(b.amount)):undefined, credit:side==='credit'?formatIDR(parseCashAmount(b.amount)):undefined};
              }),
            ]} />
          </FormPanel>
        </aside></div>
        {pesan && <p className="text-xs text-rose-700">{pesan}</p>}

        <FormActions>
          <button onClick={onClose} disabled={menyimpan || previewing} className={FORM_BUTTON}>Cancel</button>
          <button type="button" onClick={preview} disabled={menyimpan || previewing} className={FORM_BUTTON}><Eye size={16} /> {previewing ? 'Validating…' : 'Journal Preview'}</button>
          <button
            onClick={simpan}
            disabled={menyimpan || previewing}
            className={FORM_PRIMARY}
          >
            {menyimpan ? 'Saving…' : initial ? 'Save changes' : 'Save Draft'}
          </button>
        </FormActions>
        {review && <div className="fixed inset-0 z-[70] flex items-center justify-center bg-black/40 p-3" onClick={() => setReview(null)}>
          <section role="dialog" aria-modal="true" aria-label="Validated journal preview" onClick={e=>e.stopPropagation()} className="w-full max-w-4xl max-h-[90vh] overflow-auto rounded-xl bg-card border border-border shadow-xl">
            <div className="sticky top-0 bg-card z-10 border-b border-border p-4 flex items-center justify-between">
              <div><h2 data-zafeb-type="section-heading" className="font-semibold">Journal Preview · Draft</h2><p data-zafeb-type="section-description" className="text-xs text-muted-foreground">Validated by server · no transaction saved or posted.</p></div>
              <button type="button" autoFocus onClick={()=>setReview(null)} aria-label="Close preview" className={FORM_BUTTON}><X size={16}/></button>
            </div>
            <div className="p-4 space-y-3"><p className="text-sm font-semibold">{direction === 'receipt' ? 'Total received' : 'Total paid'}: {formatIDR(review.amount)}</p>
              <JournalTable lines={review.journal.map(j=>({key:j.line_no,code:j.account_code,name:j.account_name,description:j.description,debit:j.debit,credit:j.credit}))}
                totalDebit={review.journal.reduce((n,j)=>n+j.debit,0)} totalCredit={review.journal.reduce((n,j)=>n+j.credit,0)} formatAmount={formatIDR} showDescription />
              <p className="text-xs text-muted-foreground">Save Draft will validate the current invoice balances again.</p>
              <button type="button" className={FORM_BUTTON} onClick={()=>setReview(null)}>Back to form</button>
            </div>
          </section>
        </div>}
    </TransactionEditor>
  );
}
