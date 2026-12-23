'use client';

import JournalVoucherField from '@/components/arap/JournalVoucherField';
import ZafebSelect from '@/components/shared/ZafebSelect';
import { TransactionEditor, FORM_GRID, FORM_MAIN, FORM_ASIDE, FormHeader, FormPanel, FormActions, JournalRows } from '@/app/transactions/components/TransactionFormLayout';

// Form Create / Edit Other Transaction (dataset/picture/Template UI/other/2-8.jpeg):
// single-page Transaction Information, Supporting Documents, Notes and Review,
// kolom kanan Summary + Journal Preview (dihitung backend POST /preview dari aturan template).
// URL: /transactions/other/create?type=<jenis>&template=<id>  atau  ?id=<transaksi> untuk edit.

import React, { useEffect, useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import { CloudUpload, FileText, Loader2, Paperclip, Save, Send, Trash2, X } from 'lucide-react';
import { toast } from 'sonner';
import { useActiveClient } from '@/lib/activeClient';
import { fmtDate, rupiah, todayIso } from '@/lib/receivablesPayablesStore';
import {
  attachmentUrl, bulkAction, CURRENCIES, deleteAttachment, fetchMeta, fetchTransaction, previewTransaction, saveTransaction, uploadAttachments, useOtherTxData,
  type Meta, type OtherTx, type Preview, type Role, type TxInput, type TypeKey,
} from '@/lib/otherTransactionStore';
import { btnOutline, btnPrimary, inputCls } from '@/components/arap/arapUi';
import { AccountSelect, FormField } from '@/components/shared/moduleUi';
import { IssueList, StatusPill, TYPE_UI, type DetailField } from './otherUi';
import { kodeAkun, useKodeAkun } from '@/lib/accountCode';
import { fmtRate, lookupRate, type RateLookup } from '@/lib/exchangeRateStore';

const MAKS = 10 * 1024 * 1024;

const kosong = (type: TypeKey): TxInput => ({
  template_id: null, type_key: type, subtype: '', journal_no: null, journal_date: todayIso(), counterparty: '', counterparty_code: '', reference_no: '',
  description: '', currency: 'IDR', exchange_rate: 1, amount: 0, extra_amount: 0, main_coa_id: null, bank_coa_id: null, offset_coa_id: null, extra_coa_id: null,
  branch: '', department: '', project: '', cost_center: '', due_date: null, period_start: null, period_end: null, details: {}, notes: '', requires_approval: true,
});

const dariTx = (t: OtherTx): TxInput => ({
  template_id: t.template_id, type_key: t.type_key, subtype: t.subtype, journal_no: t.journal_no, journal_date: t.journal_date,
  counterparty: t.counterparty ?? '', counterparty_code: t.counterparty_code ?? '', reference_no: t.reference_no ?? '', description: t.description ?? '',
  currency: t.currency, exchange_rate: t.exchange_rate, amount: t.amount, extra_amount: t.extra_amount,
  main_coa_id: t.main_coa_id, bank_coa_id: t.bank_coa_id, offset_coa_id: t.offset_coa_id, extra_coa_id: t.extra_coa_id,
  branch: t.branch ?? '', department: t.department ?? '', project: t.project ?? '', cost_center: t.cost_center ?? '',
  due_date: t.due_date, period_start: t.period_start, period_end: t.period_end, details: t.details ?? {}, notes: t.notes ?? '', requires_approval: t.requires_approval,
});

const tambahBulan = (iso: string, n: number) => {
  const [y, m, d] = iso.split('-').map(Number);
  const t = new Date(y, m - 1 + n, 1);
  const akhir = new Date(t.getFullYear(), t.getMonth() + 1, 0).getDate();
  return `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, '0')}-${String(Math.min(d, akhir)).padStart(2, '0')}`;
};

/** Input angka dengan pemisah ribuan id-ID. */
function MoneyInput({ value, onChange, prefix = 'Rp', disabled }: { value: number; onChange: (n: number) => void; prefix?: string; disabled?: boolean }) {
  const [teks, setTeks] = useState(value ? value.toLocaleString('id-ID') : '');
  const fokus = useRef(false);
  useEffect(() => { if (!fokus.current) setTeks(value ? value.toLocaleString('id-ID', { maximumFractionDigits: 2 }) : ''); }, [value]);
  return (
    <div className="flex">
      <span className="inline-flex items-center rounded-l-xl border border-r-0 border-border bg-slate-50 px-3 text-sm text-muted-foreground">{prefix}</span>
      <input value={teks} disabled={disabled} inputMode="decimal"
        onFocus={() => { fokus.current = true; }}
        onBlur={() => { fokus.current = false; setTeks(value ? value.toLocaleString('id-ID', { maximumFractionDigits: 2 }) : ''); }}
        onChange={e => {
          const t = e.target.value.replace(/[^\d,]/g, '');
          setTeks(t);
          onChange(Number(t.replace(/\./g, '').replace(',', '.')) || 0);
        }}
        className={`${inputCls} rounded-l-none text-right`} placeholder="0" />
    </div>
  );
}

function Suggest({ id, value, onChange, options, placeholder, disabled }: {
  id: string; value: string; onChange: (v: string) => void; options: string[]; placeholder?: string; disabled?: boolean;
}) {
  return <>
    <input list={id} value={value} disabled={disabled} onChange={e => onChange(e.target.value)} placeholder={placeholder} className={inputCls} maxLength={255} />
    <datalist id={id}>{options.map(o => <option key={o} value={o} />)}</datalist>
  </>;
}

export default function OtherTransactionForm() {
  useKodeAkun(); // re-render saat peta kode akun (Source Account Code) dimuat
  const router = useRouter();
  const params = useSearchParams();
  const { activeClientId } = useActiveClient();
  const kid = activeClientId ? String(activeClientId) : null;
  const editId = params.get('id');
  const tipeQuery = (params.get('type') as TypeKey) || 'employee_advance';
  const meta = useOtherTxData<Meta | null>(kid ? `otmeta:${kid}` : null, s => fetchMeta(kid as string, s), null);
  const tx = useOtherTxData<OtherTx | null>(kid && editId ? `otx:${kid}:${editId}` : null, s => fetchTransaction(kid as string, editId as string, s), null);

  const [f, setF] = useState<TxInput>(() => kosong(tipeQuery));
  const [siap, setSiap] = useState(false);
  const [pv, setPv] = useState<Preview | null>(null);
  const [pvBusy, setPvBusy] = useState(false);
  const [files, setFiles] = useState<File[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [tampilErr, setTampilErr] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);

  const m = meta.data;
  const t = editId ? tx.data : null;
  const jenis = m?.types.find(x => x.key === f.type_key);
  const sub = jenis?.subtypes.find(s => s.key === f.subtype);
  const ui = TYPE_UI[f.type_key] ?? TYPE_UI.other_event;
  const template = m?.templates.find(x => x.id === f.template_id);
  const terkunci = !!t && (['posted', 'reversed'].includes(t.status) || t.source === 'legacy');

  // Isi awal: dari transaksi (edit) atau dari template + aturan sub jenis pertama (baru).
  useEffect(() => {
    if (siap || !m) return;
    if (editId) {
      if (!tx.data) return;
      setF(dariTx(tx.data));
      setSiap(true);
      return;
    }
    const tp = m.templates.find(x => x.id === params.get('template') && x.type_key === tipeQuery)
      ?? m.templates.find(x => x.type_key === tipeQuery && x.is_system);
    const j = m.types.find(x => x.key === tipeQuery);
    if (!j) return;
    const s0 = j.subtypes[0];
    const r = tp?.rules.find(x => x.subtype === s0.key);
    setF(v => ({
      ...v, type_key: tipeQuery, template_id: tp?.id ?? null, subtype: s0.key, requires_approval: tp?.requires_approval ?? true,
      main_coa_id: r?.accounts.main?.id ?? null, bank_coa_id: r?.accounts.bank?.id ?? null, offset_coa_id: r?.accounts.offset?.id ?? null, extra_coa_id: r?.accounts.extra?.id ?? null,
      details: (tipeQuery === 'intercompany' ? { from_entity: m.client_name ?? '', settlement_type: 'Bank Transfer' } : {}) as TxInput['details'],
    }));
    setSiap(true);
  }, [m, tx.data, editId, siap, tipeQuery, params]);

  const set = <K extends keyof TxInput>(k: K, v: TxInput[K]) => setF(x => ({ ...x, [k]: v }));
  const setDetail = (k: string, v: string | number) => setF(x => ({ ...x, details: { ...x.details, [k]: v } }));

  // Kurs dari master (Management > Exchange Rates): isi otomatis saat mata uang / tanggal berubah.
  // Kurs tetap bisa diubah manual setelahnya. Saat membuka transaksi yang sudah tersimpan, kurs
  // tersimpan TIDAK ditimpa -- hanya info kurs master yang ditampilkan.
  const [kursInfo, setKursInfo] = useState<{ state: 'loading' | 'found' | 'missing' | 'error'; rate?: NonNullable<RateLookup['rate']> } | null>(null);
  const kursDimuat = useRef(false);
  useEffect(() => {
    if (!siap || terkunci || f.currency === 'IDR' || !f.journal_date) { setKursInfo(null); return; }
    const terapkan = !(editId && !kursDimuat.current);
    kursDimuat.current = true;
    const ctrl = new AbortController();
    setKursInfo({ state: 'loading' });
    lookupRate(f.currency, f.journal_date, 'middle', ctrl.signal)
      .then(r => {
        if (!r.found || !r.rate) { setKursInfo({ state: 'missing' }); return; }
        setKursInfo({ state: 'found', rate: r.rate });
        if (terapkan) setF(x => (x.currency === f.currency && x.journal_date === f.journal_date ? { ...x, exchange_rate: r.rate!.rate } : x));
      })
      .catch(e => { if ((e as Error).name !== 'AbortError') setKursInfo({ state: 'error' }); });
    return () => ctrl.abort();
  }, [siap, terkunci, f.currency, f.journal_date, editId]);

  const gantiSub = (key: string) => {
    const r = template?.rules.find(x => x.subtype === key);
    setF(x => {
      const n: TxInput = { ...x, subtype: key };
      (['main', 'bank', 'offset', 'extra'] as Role[]).forEach(p => {
        const a = r?.accounts[p]?.id;
        if (a) n[`${p}_coa_id`] = a;
      });
      if (x.type_key === 'intercompany') {
        const kita = m?.client_name ?? '';
        const keluar = key === 'due_from_funding' || key === 'due_to_settlement';
        n.details = { ...x.details, from_entity: keluar ? kita : x.counterparty || '', to_entity: keluar ? x.counterparty || '' : kita };
      }
      if (!jenis?.subtypes.find(s => s.key === key)?.extra_label) n.extra_amount = 0;
      return n;
    });
  };

  // Intercompany: entitas lawan ikut counterparty.
  useEffect(() => {
    if (f.type_key !== 'intercompany' || !siap) return;
    const kita = m?.client_name ?? '';
    const keluar = f.subtype === 'due_from_funding' || f.subtype === 'due_to_settlement';
    setF(x => ({ ...x, details: { ...x.details, [keluar ? 'to_entity' : 'from_entity']: x.counterparty || '', [keluar ? 'from_entity' : 'to_entity']: x.details[keluar ? 'from_entity' : 'to_entity'] || kita } }));
  }, [f.counterparty, f.subtype, f.type_key, siap, m?.client_name]);

  // Loan: maturity date = tanggal + jangka waktu (kalau belum diisi manual).
  const term = Number(f.details.loan_term_months) || 0;
  useEffect(() => {
    if (f.type_key === 'loan_financing' && f.subtype === 'loan_received' && term > 0 && f.journal_date) set('due_date', tambahBulan(f.journal_date, term));
  }, [term, f.journal_date, f.type_key, f.subtype]);  

  // Journal Preview live dari backend.
  const kunciPv = JSON.stringify(f);
  useEffect(() => {
    if (!kid || !siap || !f.subtype || terkunci) return;
    const h = setTimeout(async () => {
      setPvBusy(true);
      try { setPv(await previewTransaction(kid, f)); } catch { setPv(null); } finally { setPvBusy(false); }
    }, 350);
    return () => clearTimeout(h);
  }, [kunciPv, kid, siap, terkunci]); // eslint-disable-line react-hooks/exhaustive-deps

  const baris = terkunci ? t?.lines ?? [] : pv?.lines ?? [];
  const isu = terkunci ? [] : pv?.issues ?? [];
  const totalIdr = Math.round(f.amount * (f.currency === 'IDR' ? 1 : f.exchange_rate || 1) * 100) / 100;

  const wajibKosong = useMemo(() => {
    const k: string[] = [];
    if (!f.journal_date) k.push('Transaction Date');
    if (!(f.counterparty || '').trim()) k.push(jenis?.party_label ?? 'Counterparty');
    if (ui.referenceRequired && !(f.reference_no || '').trim()) k.push(ui.referenceLabel);
    if (!(f.description || '').trim()) k.push(ui.descriptionLabel);
    if (f.amount <= 0) k.push('Amount');
    if (f.currency !== 'IDR' && !(f.exchange_rate > 0)) k.push('Exchange Rate');
    ui.details.filter(d => d.required && !String(f.details[d.key] ?? '').trim()).forEach(d => k.push(d.label));
    if (ui.claimPeriod && (!f.period_start || !f.period_end)) k.push('Claim Period');
    return k;
  }, [f, ui, jenis]);

  const simpan = async (action: 'draft' | 'submit') => {
    if (!kid) return;
    if (action === 'submit' && wajibKosong.length) {
      setTampilErr(true);
      document.querySelector('main')?.scrollTo({ top: 0, behavior: 'smooth' });
      toast.error(`Complete the required fields: ${wajibKosong.join(', ')}.`);
      return;
    }
    setBusy(action);
    try {
      const r = await saveTransaction(kid, f, action, editId ?? undefined);
      if (files.length) {
        try { await uploadAttachments(kid, r.data.id, files); } catch (e) { toast.error(`Saved, but documents failed to upload: ${(e as Error).message}`); }
      }
      (r.message.includes('could not be submitted') ? toast.warning : toast.success)(r.message);
      router.push(r.data.status === 'pending_review' ? '/transactions/other?tab=review' : r.data.status === 'posted' ? '/transactions/other?tab=posted' : '/transactions/other');
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(null);
    }
  };

  const post = async () => {
    if (!kid || !t) return;
    setBusy('post');
    try {
      const r = await bulkAction(kid, 'post', [t.id]);
      (r.data.failed.length ? toast.warning : toast.success)(r.message);
      if (!r.data.failed.length) router.push('/transactions/other?tab=posted');
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(null);
    }
  };

  const pilihFile = (list: FileList | null) => {
    if (!list) return;
    const ok: File[] = [];
    Array.from(list).forEach(x => {
      if (!/\.(pdf|jpe?g|png)$/i.test(x.name)) toast.error(`${x.name}: only PDF, JPG and PNG are supported.`);
      else if (x.size > MAKS) toast.error(`${x.name} is larger than 10 MB.`);
      else ok.push(x);
    });
    setFiles(s => [...s, ...ok]);
  };

  if (!kid) return <div className="p-6"><div className="rounded-2xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">Select a client first (Switch Company in the top bar).</div></div>;
  if (meta.error || tx.error) return <div className="p-6"><div className="rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">{meta.error || tx.error}</div></div>;
  if (!siap || !jenis) return <div className="p-6"><div className="h-96 animate-pulse rounded-2xl bg-slate-100" /></div>;

  const err = (label: string) => tampilErr && wajibKosong.includes(label) ? 'border-rose-400' : '';
  const roleLabel = (p: Role) => jenis.roles[p] ?? p;
  const akunNama = (id: string | null) => { const a = m?.accounts.find(x => x.id === id); return a ? `${kodeAkun(a.code)} - ${a.name}` : '—'; };
  const statusTx = t?.status ?? 'draft';
  const bolehPost = !!t && t.status === 'approved' && !!m?.can_post;

  const detailInput = (d: DetailField) => {
    const v = f.details[d.key] ?? '';
    if (d.kind === 'select') {
      return <ZafebSelect value={String(v)} disabled={terkunci} onChange={e => setDetail(d.key, e.target.value)} className={`${inputCls} ${err(d.label)}`}>
        <option value="">Select...</option>{d.options?.map(o => <option key={o} value={o}>{o}</option>)}</ZafebSelect>;
    }
    if (d.kind === 'date') return <input type="date" value={String(v)} disabled={terkunci} onChange={e => setDetail(d.key, e.target.value)} className={`${inputCls} ${err(d.label)}`} />;
    if (d.kind === 'percent' || d.kind === 'number') {
      return <div className="flex"><input type="number" min={0} step={d.kind === 'percent' ? 0.01 : 1} value={String(v)} disabled={terkunci} placeholder={d.placeholder}
        onChange={e => setDetail(d.key, e.target.value === '' ? '' : Number(e.target.value))} className={`${inputCls} ${d.kind === 'percent' ? 'rounded-r-none' : ''}`} />
        {d.kind === 'percent' && <span className="inline-flex items-center rounded-r-xl border border-l-0 border-border bg-slate-50 px-3 text-sm text-muted-foreground">%</span>}</div>;
    }
    if (d.key === 'from_entity' || d.key === 'to_entity') {
      return <Suggest id={`ent-${d.key}`} value={String(v)} disabled={terkunci} onChange={x => setDetail(d.key, x)} options={(m?.entities ?? []).map(e => e.name)} />;
    }
    return <input value={String(v)} disabled={terkunci} onChange={e => setDetail(d.key, e.target.value)} className={`${inputCls} ${err(d.label)}`} maxLength={255} />;
  };

  const ringkas: [string, React.ReactNode][] = [
    ['Transaction Type', sub?.label ?? '—'],
    ['Amount', <b key="a" className="text-[#0F7D4E]">{rupiah(totalIdr)}</b>],
    [jenis.party_label, `${f.counterparty || '—'}${f.counterparty_code ? ` (${f.counterparty_code})` : ''}`],
    ...(sub?.extra_label && f.extra_amount > 0 ? [
      [f.type_key === 'capital_injection' ? 'Share Capital Portion' : 'Principal Portion', rupiah(f.amount - f.extra_amount)] as [string, React.ReactNode],
      [sub.extra_label, rupiah(f.extra_amount)] as [string, React.ReactNode],
    ] : []),
    ...((sub?.roles ?? []) as Role[]).map(p => [roleLabel(p), akunNama(f[`${p}_coa_id`])] as [string, React.ReactNode]),
    ...(f.type_key === 'loan_financing' && f.details.interest_rate ? [['Interest Rate (p.a)', `${f.details.interest_rate}%`] as [string, React.ReactNode]] : []),
    ...(f.type_key === 'loan_financing' && term ? [['Loan Term', `${term} months`] as [string, React.ReactNode]] : []),
    ...(ui.dueDateLabel && f.due_date ? [[ui.dueDateLabel, fmtDate(f.due_date)] as [string, React.ReactNode]] : []),
    ...(ui.claimPeriod && f.period_start ? [['Claim Period', `${fmtDate(f.period_start)} – ${fmtDate(f.period_end)}`] as [string, React.ReactNode]] : []),
    ...ui.details.filter(d => f.details[d.key] && !['interest_rate', 'loan_term_months'].includes(d.key))
      .map(d => [d.label, d.kind === 'date' ? fmtDate(String(f.details[d.key])) : String(f.details[d.key])] as [string, React.ReactNode]),
    ...(f.branch ? [['Branch', f.branch] as [string, React.ReactNode]] : []),
    ...(f.department ? [['Department', f.department] as [string, React.ReactNode]] : []),
  ];

  const panelJurnal = (
    <div>
      <JournalRows rows={baris.map(l => ({
        label: `${kodeAkun(l.account_code)} · ${l.account_name}`,
        description: l.description,
        debit: l.debit ? rupiah(l.debit) : undefined,
        credit: l.credit ? rupiah(l.credit) : undefined,
      }))} />
      {baris.length > 0 && <div className="mt-2 border-t border-border pt-2 text-xs tabular-nums space-y-1">
        <p className="flex justify-between"><span>Total debit</span><strong>{rupiah(baris.reduce((n,l)=>n+l.debit,0))}</strong></p>
        <p className="flex justify-between"><span>Total credit</span><strong>{rupiah(baris.reduce((n,l)=>n+l.credit,0))}</strong></p>
      </div>}
    </div>
  );
  const seimbang = terkunci ? baris.length > 0 && Math.abs(baris.reduce((n,l) => n + l.debit - l.credit, 0)) < 0.01 : !!pv?.balanced;

  const dropzone = (
    <div onDragOver={e => e.preventDefault()} onDrop={e => { e.preventDefault(); if (!terkunci) pilihFile(e.dataTransfer.files); }}
      onClick={() => !terkunci && fileRef.current?.click()}
      className={`flex cursor-pointer flex-col items-center justify-center gap-1 rounded-xl border-2 border-dashed border-border px-4 py-5 text-center text-xs text-muted-foreground hover:bg-slate-50 ${terkunci ? 'pointer-events-none opacity-50' : ''}`}>
      <CloudUpload size={22} />
      <span>Drag &amp; drop files here or <span className="text-[#0F7D4E]">click to upload</span></span>
      <span className="text-[10px]">PDF, JPG, PNG (Max. 10 MB per file)</span>
      <input ref={fileRef} type="file" multiple accept=".pdf,.jpg,.jpeg,.png" className="hidden" onChange={e => { pilihFile(e.target.files); e.target.value = ''; }} />
    </div>
  );
  const daftarFile = (
    <ul className="space-y-1 text-xs">
      {t?.attachments?.map(a => (
        <li key={a.id} className="flex items-center gap-2 rounded-lg border border-border px-3 py-2">
          <FileText size={14} className="text-muted-foreground" />
          <a href={attachmentUrl(kid, a.id)} target="_blank" rel="noreferrer" className="flex-1 truncate hover:underline">{a.file_name}</a>
          <span className="text-muted-foreground">{(a.size_bytes / 1024).toFixed(0)} KB</span>
          {!terkunci && <button type="button" onClick={async () => { try { toast.success((await deleteAttachment(kid, a.id)).message); } catch (e) { toast.error((e as Error).message); } }}
            className="text-rose-500"><Trash2 size={13} /></button>}
        </li>
      ))}
      {files.map((x, i) => (
        <li key={`${x.name}-${i}`} className="flex items-center gap-2 rounded-lg border border-dashed border-[#22C55E] px-3 py-2">
          <Paperclip size={14} className="text-[#0F7D4E]" /><span className="flex-1 truncate">{x.name}</span>
          <span className="text-muted-foreground">{(x.size / 1024).toFixed(0)} KB · uploads on save</span>
          <button type="button" onClick={() => setFiles(s => s.filter((_, j) => j !== i))} className="text-muted-foreground"><X size={13} /></button>
        </li>
      ))}
    </ul>
  );

  return (
    <TransactionEditor inline label="Other Transaction">
        <FormHeader title={editId ? `${t?.journal_no ?? ''} · ${ui.title}` : ui.title} backHref="/transactions/other" status={<StatusPill s={statusTx} />} subtitle={ui.subtitle} />
        {terkunci && t && (
          <div className="rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-slate-700">
            {t.source === 'legacy' ? 'This journal was migrated from the old Other journal and cannot be edited. Reverse or delete it from the transaction list.'
              : `This transaction is ${t.status_label.toLowerCase()} and can no longer be edited.`}
          </div>
        )}
        {t?.status === 'rejected' && t.rejected_reason && <div className="rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">Rejected by {t.rejected_by_name ?? '—'}: {t.rejected_reason}</div>}


        <div className={FORM_GRID}>
          <div className={FORM_MAIN}>
            <FormPanel title="Transaction Information" subtitle={template ? `Template: ${template.name}` : undefined}>
                <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                  <FormField label="Transaction Type" required>
                    <ZafebSelect value={f.subtype} disabled={terkunci} onChange={e => gantiSub(e.target.value)} className={inputCls}>
                      {jenis.subtypes.map(s => <option key={s.key} value={s.key}>{s.label}</option>)}
                    </ZafebSelect>
                  </FormField>
                  <FormField label="Transaction Date" required>
                    <input type="date" value={f.journal_date} disabled={terkunci} onChange={e => set('journal_date', e.target.value)} className={`${inputCls} ${err('Transaction Date')}`} />
                  </FormField>
                  <JournalVoucherField value={t?.journal_voucher_no} />
                  <FormField label={jenis.party_label} required>
                    <Suggest id="ot-party" value={f.counterparty || ''} disabled={terkunci} onChange={v => set('counterparty', v)}
                      options={[...(f.type_key === 'intercompany' ? (m?.entities ?? []).map(e => e.name).filter(n => n !== m?.client_name) : []), ...(m?.suggestions.counterparty ?? [])]} />
                    {err(jenis.party_label) && <span className="text-[11px] text-rose-600">Required</span>}
                  </FormField>
                  {ui.partyCodeLabel ? (
                    <FormField label={ui.partyCodeLabel}>
                      <input value={f.counterparty_code || ''} disabled={terkunci} onChange={e => set('counterparty_code', e.target.value)} className={inputCls} maxLength={100} />
                    </FormField>
                  ) : (
                    <FormField label={ui.referenceLabel} required={ui.referenceRequired}>
                      <input value={f.reference_no || ''} disabled={terkunci} onChange={e => set('reference_no', e.target.value)} className={`${inputCls} ${err(ui.referenceLabel)}`} maxLength={100} />
                    </FormField>
                  )}
                  {ui.details.filter(d => d.kind === 'select' && d.key !== 'reimbursement_category').map(d => (
                    <FormField key={d.key} label={d.label} required={d.required}>{detailInput(d)}</FormField>
                  ))}
                  {ui.partyCodeLabel && (
                    <FormField label={ui.referenceLabel} required={ui.referenceRequired}>
                      <input value={f.reference_no || ''} disabled={terkunci} onChange={e => set('reference_no', e.target.value)} className={`${inputCls} ${err(ui.referenceLabel)}`} maxLength={100} />
                    </FormField>
                  )}
                  <FormField label={ui.descriptionLabel} required className="md:col-span-2">
                    <textarea value={f.description || ''} disabled={terkunci} onChange={e => set('description', e.target.value)} rows={2} maxLength={500}
                      className={`${inputCls} ${err(ui.descriptionLabel)}`} />
                    <span className="mt-0.5 block text-right text-[10px] text-muted-foreground">{(f.description || '').length}/500</span>
                  </FormField>
                </div>
            </FormPanel>
            <FormPanel title="Transaction Details">
                <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                  <FormField label="Amount" required>
                    <MoneyInput value={f.amount} disabled={terkunci} prefix={f.currency === 'IDR' ? 'Rp' : f.currency} onChange={v => set('amount', v)} />
                  </FormField>
                  <FormField label="Currency">
                    <ZafebSelect value={f.currency} disabled={terkunci} onChange={e => setF(x => ({ ...x, currency: e.target.value, exchange_rate: e.target.value === 'IDR' ? 1 : 0 }))} className={inputCls}>
                      {CURRENCIES.map(c => <option key={c.code} value={c.code}>{c.label}</option>)}
                    </ZafebSelect>
                  </FormField>
                  {f.currency !== 'IDR' && (
                    <FormField label={`Exchange Rate (IDR per ${f.currency})`} required hint={<>
                      Journal amount: {rupiah(totalIdr)}
                      {kursInfo?.state === 'loading' && <span className="block">Looking up the rate…</span>}
                      {kursInfo?.state === 'found' && kursInfo.rate && <span className={`block ${kursInfo.rate.exact ? 'text-emerald-700' : 'text-amber-700'}`}>
                        {kursInfo.rate.exact ? 'Master rate' : `No rate on this date; latest earlier rate (${kursInfo.rate.days_old}d old)`}: {fmtRate(kursInfo.rate.rate)} on {fmtDate(kursInfo.rate.rate_date)}
                        {kursInfo.rate.source_name ? ` · ${kursInfo.rate.source_name}` : ''}
                        {Math.abs(f.exchange_rate - kursInfo.rate.rate) > 1e-6 && <> · <button type="button" className="underline" onClick={() => set('exchange_rate', kursInfo.rate!.rate)}>use master rate</button></>}
                      </span>}
                      {kursInfo?.state === 'missing' && <span className="block text-amber-700">No master rate for {f.currency} up to this date. Enter it manually or add it in Exchange Rates.</span>}
                      {kursInfo?.state === 'error' && <span className="block text-amber-700">Could not load the master rate. Enter the rate manually.</span>}
                    </>}>
                      <input type="number" min={0} step="0.000001" value={f.exchange_rate} disabled={terkunci} onChange={e => set('exchange_rate', Number(e.target.value) || 0)} className={inputCls} />
                    </FormField>
                  )}
                  {sub?.extra_label && (f.type_key === 'capital_injection' ? <>
                    <FormField label="Share Capital Portion" required>
                      <MoneyInput value={Math.max(0, f.amount - f.extra_amount)} disabled={terkunci} onChange={v => set('extra_amount', Math.max(0, f.amount - v))} />
                    </FormField>
                    <FormField label={sub.extra_label} hint={f.amount ? `${((f.extra_amount / f.amount) * 100).toFixed(2)}% of the amount` : undefined}>
                      <MoneyInput value={f.extra_amount} disabled={terkunci} onChange={v => set('extra_amount', v)} />
                    </FormField>
                  </> : (
                    <FormField label={sub.extra_label} hint={`Principal portion: ${rupiah(Math.max(0, f.amount - f.extra_amount))}`}>
                      <MoneyInput value={f.extra_amount} disabled={terkunci} onChange={v => set('extra_amount', v)} />
                    </FormField>
                  ))}
                  {(sub?.roles ?? []).map(p => (
                    <FormField key={p} label={roleLabel(p)} required={sub?.lines.some(l => l.role === p && l.portion !== 'extra') || (p === 'extra' && f.extra_amount > 0)}>
                      <AccountSelect accounts={m?.accounts ?? []} value={f[`${p}_coa_id`]} disabled={terkunci} placeholder="Select account"
                        filter={p === 'bank' ? a => !!a.cash_type : undefined} onChange={v => set(`${p}_coa_id`, v)} />
                    </FormField>
                  ))}
                  {ui.details.filter(d => d.kind !== 'select' || d.key === 'reimbursement_category').map(d => (
                    <FormField key={d.key} label={d.label} required={d.required}>{detailInput(d)}</FormField>
                  ))}
                  {ui.dueDateLabel && (
                    <FormField label={ui.dueDateLabel}>
                      <input type="date" value={f.due_date ?? ''} disabled={terkunci} onChange={e => set('due_date', e.target.value || null)} className={inputCls} />
                    </FormField>
                  )}
                  {ui.claimPeriod && (
                    <FormField label="Claim Period" required>
                      <div className="flex items-center gap-2">
                        <input type="date" value={f.period_start ?? ''} disabled={terkunci} onChange={e => set('period_start', e.target.value || null)} className={`${inputCls} ${err('Claim Period')}`} />
                        <span className="text-muted-foreground">–</span>
                        <input type="date" value={f.period_end ?? ''} min={f.period_start ?? undefined} disabled={terkunci} onChange={e => set('period_end', e.target.value || null)} className={`${inputCls} ${err('Claim Period')}`} />
                      </div>
                    </FormField>
                  )}
                  {(['branch', 'department', 'project', 'cost_center'] as const).map(k => (
                    <FormField key={k} label={{ branch: 'Branch', department: 'Department', project: 'Project (Optional)', cost_center: 'Cost Center (Optional)' }[k]}>
                      <Suggest id={`ot-${k}`} value={f[k] || ''} disabled={terkunci} onChange={v => set(k, v)} options={m?.suggestions[k] ?? []} />
                    </FormField>
                  ))}
                </div>

            </FormPanel>
            <FormPanel title="Supporting Documents" subtitle="Files are uploaded when the transaction is saved.">
              {dropzone}
              {daftarFile}
            </FormPanel>
            <FormPanel title="Notes">
                  <FormField label="Additional notes (optional)" className="md:col-span-2">
                    <textarea value={f.notes || ''} disabled={terkunci} onChange={e => set('notes', e.target.value)} rows={2} maxLength={500} placeholder="Add additional notes (optional)..." className={inputCls} />
                    <span className="mt-0.5 block text-right text-[10px] text-muted-foreground">{(f.notes || '').length}/500</span>
                  </FormField>

            </FormPanel>
            {!terkunci && <FormPanel title="Review">
               <IssueList issues={isu} />
               {wajibKosong.length > 0 && <p className="my-2 rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-800">Required before submitting: {wajibKosong.join(', ')}.</p>}
                <label className="flex items-start gap-3 rounded-xl border border-border p-3">
                  <input type="checkbox" checked={f.requires_approval} disabled={terkunci} onChange={e => set('requires_approval', e.target.checked)} className="mt-1" />
                  <span className="text-sm"><b className="font-medium">Requires approval</b>
                    <span className="block text-xs text-muted-foreground">This transaction must be approved in the Review Queue before it can be posted.{template?.auto_post ? ' The template posts it automatically once approved by a Manager+.' : ''}</span></span>
                </label>

            </FormPanel>}
          </div>
          <aside className={FORM_ASIDE}>
            <FormPanel title="Summary">
              <dl className="space-y-2 text-sm break-words">
                {ringkas.map(([k, v]) => <div key={k} className="flex justify-between gap-3"><dt className="text-muted-foreground">{k}</dt><dd className="min-w-0 text-right break-words">{v}</dd></div>)}
              </dl>

            </FormPanel>
            <FormPanel title="Journal Preview" subtitle="Generated from the transaction template.">
              <p className={`mb-2 text-xs font-medium ${!pvBusy && seimbang && !pv?.has_error ? 'text-[#0F7D4E]' : 'text-muted-foreground'}`} aria-live="polite">{pvBusy ? 'Calculating…' : !baris.length ? 'Awaiting details' : pv?.has_error ? 'Needs review' : seimbang ? 'Balanced' : 'Not balanced'}</p>
              {panelJurnal}
            </FormPanel>
            <details className="rounded-xl border border-border bg-card p-4 text-xs"><summary className="cursor-pointer font-medium">About {ui.title}</summary><p className="mt-2 text-muted-foreground">{ui.about}</p></details>
          </aside>
        </div>
        <FormActions>
          <Link href="/transactions/other" className={btnOutline}>Cancel</Link>
          {!terkunci && <>
            <button type="button" disabled={!!busy} onClick={() => simpan('draft')} className={btnOutline}>{busy === 'draft' ? <Loader2 size={14} className="animate-spin" /> : <Save size={14} />} Save Draft</button>
            <button type="button" disabled={!!busy || !!pv?.has_error} onClick={() => simpan('submit')} className={btnPrimary}>{busy === 'submit' ? <Loader2 size={14} className="animate-spin" /> : <Send size={14} />} {f.requires_approval ? 'Submit for Review' : 'Submit'}</button>
            {bolehPost && <button type="button" disabled={!!busy} onClick={post} className={btnPrimary}>{busy === 'post' ? 'Posting…' : 'Post to GL'}</button>}
          </>}
        </FormActions>
    </TransactionEditor>
  );
}
