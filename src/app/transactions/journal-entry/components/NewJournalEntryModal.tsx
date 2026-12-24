'use client';

import JournalVoucherField from '@/components/arap/JournalVoucherField';
import ZafebSelect from '@/components/shared/ZafebSelect';
import { DimensionInput } from '@/components/shared/DimensionFields';
import { DIMENSION_LABEL, type DimensionKey } from '@/lib/dimensionsStore';
import { FormDocumentsHint, FORM_LINE_EDITOR, FORM_GRID, FORM_MAIN, FORM_ASIDE, FormHeader, FormPanel, FormActions, JournalRows, TransactionEditor, FORM_BUTTON, FORM_PRIMARY } from '@/app/transactions/components/TransactionFormLayout';

import React, { useEffect, useMemo, useState, useRef } from 'react';
import { toast } from 'sonner';
import { inputCls } from '@/components/arap/arapUi';
import { PlusIcon, TrashIcon, PrinterIcon } from '@heroicons/react/24/outline';
import { ADJ_CATEGORIES, createJeDraftWithLines, updateJeDraftFull, type JeDraftLineInput, type JeUiEntry, type JeUiLine } from '@/lib/journalEntryStore';
import { ADJ_TEMPLATES, firstDayNextMonth } from '@/lib/jeAdjustment';
import { useActiveClient } from '@/lib/activeClient';
import { useClientCoa, type CoaAccount } from '@/lib/coaStore';
import { exportJournalEntryPdf } from './exportJournalEntryPdf';
import AccountNameAutocomplete from './AccountNameAutocomplete';
import { advanced, companyQuery, type Preference, type SharedLayout } from '@/lib/advancedTransactions';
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
  branch: string;
  department: string;
  project: string;
}

function baris_kosong(key: number): LineDraft {
  return { key, account_code: '', account_name: '', description: '', debit: '', credit: '', cost_center: '', branch: '', department: '', project: '' };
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

const fmt = (n: number) => 'Rp ' + n.toLocaleString('id-ID');

export default function NewJournalEntryModal({
  clientId,
  createdByName,
  onClose,
  editing, duplicate, inline = false,
}: {
  clientId: string;
  createdByName: string;
  onClose: () => void;
  inline?: boolean;
  /** Mode edit: isi form dari jurnal yang ada, simpan lewat PUT /drafts/{id}/full (hanya draft/pending/exception/rejected). */
  editing?: { entry: JeUiEntry; lines: JeUiLine[] };
  duplicate?: { entry: JeUiEntry; lines: JeUiLine[] };
}) {
  const isEdit = !!editing;
  useKodeAkun(); // re-render saat peta kode akun (Source Account Code) dimuat
  const today = new Date().toISOString().slice(0, 10);
  const ed = editing?.entry ?? duplicate?.entry;
  const [jeNumber, setJeNumber] = useState(editing?.entry.jeNumber ?? 'AUTO');
  const [entryDate, setEntryDate] = useState((editing?.entry.date || '').slice(0, 10) || today);
  const [periodLabel, setPeriodLabel] = useState(editing?.entry.period ?? periodeDariTanggal(today));
  const [description, setDescription] = useState(ed?.description ?? '');
  const [sourceType, setSourceType] = useState(editing?.entry.sourceType || 'Manual');
  const [isAdjustment, setIsAdjustment] = useState(ed?.isAdjustment ?? false);
  const [adjCategory, setAdjCategory] = useState(ed?.adjustmentCategory ?? '');
  const [autoReverse, setAutoReverse] = useState(editing?.entry.autoReverse ?? false);
  // Template adjustment: id template terpilih, jumlah (diisi ke baris debit & kredit template), dan sisi tiap baris template.
  const [templateId, setTemplateId] = useState('');
  const [templateAmount, setTemplateAmount] = useState('');
  const [tplSides, setTplSides] = useState<Record<number, 'debit' | 'credit'>>({});
  const [sourceReference, setSourceReference] = useState(editing?.entry.sourceReference ?? '');
  const [notes, setNotes] = useState(editing?.entry.notes ?? '');
  const [lines, setLines] = useState<LineDraft[]>(() => (editing || duplicate)
    ? (editing || duplicate)!.lines.map((l, i) => ({
        key: i + 1,
        account_code: l.accountCode,
        account_name: l.accountName,
        description: l.description,
        debit: l.debit ? String(l.debit) : '',
        credit: l.credit ? String(l.credit) : '',
        cost_center: l.costCenter ?? '',
        branch: l.branch ?? '',
        department: l.department ?? '',
        project: l.project ?? '',
      }))
    : Array.from({ length: DEFAULT_LINE_COUNT }, (_, i) => baris_kosong(i + 1)));
  // Kolom departemen & proyek hanya muncul kalau dipakai, supaya tabelnya tetap ringkas.
  const [showDims, setShowDims] = useState(false);
  const hasMoreDims = lines.some(l => l.department || l.project);
  const moreDims = showDims || hasMoreDims;
  const [nextKey, setNextKey] = useState(((editing || duplicate)?.lines.length ?? DEFAULT_LINE_COUNT) + 1);
  const [submitting, setSubmitting] = useState(false);
  const [printing, setPrinting] = useState(false);

  // Kop PDF (nama + logo) mengikuti perusahaan yang sedang aktif di dropdown header.
  const { clients, activeClientId, activeClientName } = useActiveClient();
  const [companyAtOpen] = useState(activeClientId||'');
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

  const blank = (l: LineDraft) => ![l.account_code,l.account_name,l.description,l.cost_center,l.branch,l.department,l.project,l.debit,l.credit].some(v => v.trim());
  const lineError = (l: LineDraft) => {
    if (blank(l)) return '';
    if (!l.account_code.trim()) return 'Select an account';
    if (!coaLoading && !coaByAccNo.has(accNoDariKode(l.account_code))) return 'Account not in active COA';
    const d = Number(l.debit), c = Number(l.credit);
    if (!Number.isFinite(d) || !Number.isFinite(c) || d < 0 || c < 0 || (d > 0) === (c > 0)) return 'Enter one positive debit or credit';
    if (Math.abs(d*100-Math.round(d*100)) > 0.0001 || Math.abs(c*100-Math.round(c*100)) > 0.0001) return 'Maximum 2 decimals';
    return '';
  };
  const [paste, setPaste] = useState('');
  const [balanceKey, setBalanceKey] = useState('');
  const [templateName, setTemplateName] = useState('');
  const storageKey = 'je-workspace-v3:' + clientId + ':' + companyAtOpen;
  const [savedTemplates,setSavedTemplates] = useState<Record<string,LineDraft[]>>({});
  const [recovery,setRecovery] = useState<string|null>(null);
  const [allowAutosave,setAllowAutosave] = useState(false);
  useEffect(() => {
    try {
      setSavedTemplates(JSON.parse(localStorage.getItem(storageKey+':templates') || '{}'));
      if (!editing && !duplicate) setRecovery(sessionStorage.getItem(storageKey+':draft'));
    } catch { /* storage unavailable */ }
  }, [storageKey, editing, duplicate]);
  useEffect(() => {
    if (!allowAutosave || editing || duplicate || activeClientId !== companyAtOpen) return;
    try { sessionStorage.setItem(storageKey+':draft', JSON.stringify({entryDate,description,sourceType,isAdjustment,adjCategory,autoReverse,sourceReference,notes,lines})); } catch {}
  }, [allowAutosave,entryDate,description,sourceType,isAdjustment,adjCategory,autoReverse,sourceReference,notes,lines,storageKey,editing,duplicate,activeClientId,companyAtOpen]);
  const [shared,setShared]=useState<SharedLayout[]>([]);
  const [favorites,setFavorites]=useState<string[]>([]);
  const [recent,setRecent]=useState<{code:string;day:string}[]>([]);
  const [serverRecovery,setServerRecovery]=useState<Record<string,unknown>|null>(null);
  const [serverAutosave,setServerAutosave]=useState(false);
  const [serverReady,setServerReady]=useState(false);
  const [favoriteCode,setFavoriteCode]=useState('');
  const saveChain=useRef<Promise<void>>(Promise.resolve());
  useEffect(()=>{
    if(!companyAtOpen || activeClientId!==companyAtOpen)return;
    const ctl=new AbortController(),q=companyQuery(companyAtOpen);
    void Promise.all([
      advanced<SharedLayout[]>('/layouts'+q,'GET',undefined,ctl.signal),
      advanced<Preference[]>('/preferences'+q+'&kind=favorite-accounts','GET',undefined,ctl.signal),
      advanced<{code:string;day:string}[]>('/recent-accounts'+q,'GET',undefined,ctl.signal),
      advanced<Preference[]>('/preferences'+q+'&kind=je-recovery','GET',undefined,ctl.signal)
    ]).then(([l,f,r,d])=>{setShared(l);const codes=f.find(x=>x.name==='default')?.payload.codes;setFavorites(Array.isArray(codes)?codes.filter((x):x is string=>typeof x==='string'):[]);setRecent(r);if(!editing&&!duplicate)setServerRecovery(d.find(x=>x.name==='latest')?.payload??null);setServerReady(true);}).catch(()=>{});
    return ()=>ctl.abort();
  },[companyAtOpen,activeClientId,editing,duplicate]);
  useEffect(()=>{
    if(!serverAutosave||editing||duplicate||submitting||activeClientId!==companyAtOpen)return;
    const payload={entryDate,description,sourceType,isAdjustment,adjCategory,autoReverse,sourceReference,notes,lines,jeNumber};
    const timer=setTimeout(()=>{
      saveChain.current=saveChain.current.then(async()=>{await advanced('/preferences','PUT',{management_client_id:companyAtOpen,kind:'je-recovery',name:'latest',payload});}).catch(()=>{toast.error('Server recovery could not be saved');});
    },900);
    return ()=>clearTimeout(timer);
  },[serverAutosave,editing,duplicate,submitting,activeClientId,companyAtOpen,entryDate,description,sourceType,isAdjustment,adjCategory,autoReverse,sourceReference,notes,lines,jeNumber]);
  const useAccount=(code:string)=>{
    const a=coaByAccNo.get(code);if(!a)return;
    setLines(prev=>[...prev,{...baris_kosong(nextKey),account_code:a.acc_no,account_name:a.account_name}]);setNextKey(k=>k+1);
  };
  const toggleFavorite=async()=>{
    if(!favoriteCode||!serverReady||activeClientId!==companyAtOpen)return;
    const codes=favorites.includes(favoriteCode)?favorites.filter(c=>c!==favoriteCode):[...favorites,favoriteCode];
    try{await advanced('/preferences','PUT',{management_client_id:companyAtOpen,kind:'favorite-accounts',name:'default',payload:{codes}});setFavorites(codes);}catch(e){toast.error(e instanceof Error?e.message:'Unable to update favorites');}
  };
  const shareLayout=async()=>{
    const accounts=lines.filter(l=>!blank(l)).map(l=>accNoDariKode(l.account_code));
    if(!templateName.trim()||accounts.length<2||accounts.some(c=>!coaByAccNo.has(c))||activeClientId!==companyAtOpen){toast.error('Enter a name and at least two active accounts');return;}
    try{await advanced('/layouts','POST',{management_client_id:companyAtOpen,name:templateName.trim(),accounts});setShared(await advanced<SharedLayout[]>('/layouts'+companyQuery(companyAtOpen)));setTemplateName('');toast.success('Company layout saved');}catch(e){toast.error(e instanceof Error?e.message:'Could not share layout');}
  };
  const restore = (fromServer=false) => {
    try {
      const d = fromServer?serverRecovery:JSON.parse(recovery || '{}');
      if (!d || !Array.isArray(d.lines) || d.lines.length<2 || d.lines.length>500 || !d.lines.every((l:LineDraft)=>l && typeof l.key==='number' && ['account_code','account_name','description','debit','credit','cost_center'].every(k=>typeof l[k as keyof LineDraft]==='string')) || !['description','sourceType','adjCategory','sourceReference','notes'].every(k=>typeof d[k]==='string') || typeof d.isAdjustment!=='boolean' || typeof d.autoReverse!=='boolean' || typeof d.entryDate!=='string' || !/^\d{4}-\d{2}-\d{2}$/.test(d.entryDate)) throw new Error('Invalid recovery');
      if(fromServer && typeof d.jeNumber==='string')setJeNumber(d.jeNumber);
      setEntryDate(d.entryDate); setPeriodLabel(periodeDariTanggal(d.entryDate)); setDescription(d.description);
      setSourceType(d.sourceType); setIsAdjustment(d.isAdjustment); setAdjCategory(d.adjCategory); setAutoReverse(d.autoReverse);
      setSourceReference(d.sourceReference); setNotes(d.notes); setLines(d.lines.map((l:LineDraft)=>({...baris_kosong(l.key),...l}))); setNextKey(Math.max(0,...d.lines.map((l:LineDraft)=>l.key))+1);
      if(fromServer){setServerAutosave(true);setServerRecovery(null);}else{setAllowAutosave(true); setRecovery(null);}
    } catch { toast.error('Saved draft could not be restored'); }
  };
  const importPaste = () => {
    const rows = paste.trim().split(/\r?\n/).filter(r=>r.trim());
    if (!rows.length || rows.length > 500) { toast.error('Paste 1–500 rows'); return; }
    const parsed = rows.map((row,i) => {
      const [code, desc='', debit='', credit='', center='', branch='', department='', project=''] = row.split('\t');
      const account = coaByAccNo.get(accNoDariKode(code.trim()));
      return {...baris_kosong(nextKey+i), account_code:account?.acc_no || code.trim(), account_name:account?.account_name || '',description:desc,debit:debit.trim(),credit:credit.trim(),cost_center:center.trim(),branch:branch.trim(),department:department.trim(),project:project.trim()};
    });
    if (parsed.some(l=>lineError(l))) { toast.error('Check account codes and amounts; use plain numbers with decimal point, no thousands separator.'); return; }
    setLines(prev => [...prev.filter(l=>!blank(l)),...parsed]); setNextKey(k=>k+parsed.length); setPaste('');
  };
  const fillDifference = () => {
    const target=lines.find(l=>l.key===Number(balanceKey));
    if (!target || !target.account_code || target.debit || target.credit) { toast.error('Select an account row with empty debit and credit'); return; }
    const diff=Math.round((totals.debit-totals.credit)*100)/100;
    if (!diff) return;
    setLines(prev=>prev.map(l=>l.key===target.key ? {...l,debit:diff<0?String(-diff):'',credit:diff>0?String(diff):''}:l));
  };
  const saveTemplate = () => {
    const name=templateName.trim(); const rows=lines.filter(l=>!blank(l));
    if (!name || rows.length<2 || rows.some(l=>!coaByAccNo.has(accNoDariKode(l.account_code)))) {toast.error('Enter a template name and at least two valid account rows'); return;}
    if (savedTemplates[name] && !window.confirm('Replace existing template?')) return;
    const next={...savedTemplates,[name]:rows.map(l=>({...l,debit:'',credit:'',description:'',cost_center:'',branch:'',department:'',project:''}))};
    try {localStorage.setItem(storageKey+':templates',JSON.stringify(next)); setSavedTemplates(next); setTemplateName(''); toast.success('Account layout saved on this browser');} catch {toast.error('Browser storage unavailable');}
  };
  const submit = async () => {
    if (!activeClientId || activeClientId !== companyAtOpen) {toast.error('Company changed. Close and reopen the form.'); return;}
    if (coaLoading) {toast.error('Wait for chart of accounts to load'); return;}
    if (!description.trim()) {toast.error('Enter a journal description');return;}

    if (!jeNumber.trim() || !entryDate || !periodLabel.trim()) {
      toast.error('Please fill in JE Number, Entry Date, and Period first.');
      return;
    }
    const cleanedLines: JeDraftLineInput[] = [];
    for (let i = 0; i < lines.length; i++) {
      const l = lines[i];
      if (blank(l)) continue;
      const error = lineError(l);
      if (error) { toast.error('Line '+(i+1)+': '+error); return; }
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
        branch: l.branch.trim() || undefined,
        department: l.department.trim() || undefined,
        project: l.project.trim() || undefined,
      });
    }
    if (cleanedLines.length < 2 || !totals.balanced) {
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
          auto_reverse: isAdjustment && adjCategory === "Accrual" && autoReverse,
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
        auto_reverse: isAdjustment && adjCategory === "Accrual" && autoReverse,
        source_reference: sourceReference.trim() || undefined,
        currency: 'IDR',
        status: 'draft',
        created_by_name: createdByName,
        notes: notes.trim() || undefined,
        lines: cleanedLines,
      });
      try { sessionStorage.removeItem(storageKey+':draft'); } catch {}
      if(serverAutosave){await saveChain.current;try{await advanced('/recovery'+companyQuery(companyAtOpen),'DELETE');}catch{toast.warning('Journal saved; server recovery was not cleared.');}}
      toast.success('Journal entry created successfully', { description: dibuat.je_number });
      onClose();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : isEdit ? 'Failed to update journal entry' : 'Failed to create journal entry');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <TransactionEditor inline={inline} label="Journal Entry" onKeyDown={e=>{if(e.altKey&&e.key==='Enter'&&!submitting){e.preventDefault();addLine();}}}>
        <FormHeader title={isEdit ? `Edit Journal Entry · ${editing!.entry.jeNumber}` : 'Add Journal Entry'} onBack={onClose} status={isEdit ? <span className="rounded-full bg-muted px-3 py-1 text-xs font-medium">{editing!.entry.status}</span> : undefined} />
        <div className={FORM_GRID}><div className={FORM_MAIN}>
        {!editing && !duplicate && <div className="rounded-lg border p-3 text-xs flex flex-wrap gap-3 items-center">
          <label><input type="checkbox" checked={allowAutosave} onChange={e=>{setAllowAutosave(e.target.checked);if(!e.target.checked)try{sessionStorage.removeItem(storageKey+':draft')}catch{}}} /> Recover unsaved draft in this tab</label>
          {recovery && <><button className="underline text-blue-700" onClick={()=>restore()}>Restore unsaved draft</button><button className="underline" onClick={()=>{try{sessionStorage.removeItem(storageKey+':draft')}catch{}setRecovery(null)}}>Discard</button></>}
          {serverReady&&<><label><input type="checkbox" checked={serverAutosave} disabled={!!serverRecovery} onChange={e=>setServerAutosave(e.target.checked)}/> Recover on another device (one unsaved draft per user/company)</label>
          {serverRecovery&&<><button className="underline text-blue-700" onClick={()=>{if(window.confirm('Replace current form with server recovery?'))restore(true);}}>Restore server draft</button><button className="underline" onClick={async()=>{if(!window.confirm('Discard saved server draft?'))return;try{await advanced('/recovery'+companyQuery(companyAtOpen),'DELETE');setServerRecovery(null);}catch{toast.error('Could not discard server draft');}}}>Discard server draft</button></>}</>}
        </div>}
        <FormPanel title="Transaction Information"><div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <label className="text-sm font-medium text-foreground">JE Number</label>
            <input value={jeNumber} placeholder="AUTO = server assigned" onChange={e => setJeNumber(e.target.value)} className={`${inputCls} mt-0.5`} />
          </div>
          <div>
            <label className="text-sm font-medium text-foreground">Entry Date</label>
            <input type="date" value={entryDate} onChange={e => { setEntryDate(e.target.value); setPeriodLabel(periodeDariTanggal(e.target.value)); }} className={`${inputCls} mt-0.5`} />
          </div>
          <JournalVoucherField value={editing?.entry.journalVoucherNo} />
          <div>
            <label className="text-sm font-medium text-foreground">Period</label>
            <input value={periodLabel} onChange={e => setPeriodLabel(e.target.value)} className={`${inputCls} mt-0.5`} />
          </div>
          <div>
            <label className="text-sm font-medium text-foreground">Source Type</label>
            <ZafebSelect value={sourceType} onChange={e => setSourceType(e.target.value)} disabled={isEdit} title={isEdit ? 'Source type cannot be changed after the journal is created' : undefined} className={`${inputCls} mt-0.5 disabled:opacity-60`}>
              {isEdit && !SOURCE_TYPES.includes(sourceType) && <option value={sourceType}>{sourceType}</option>}
              {SOURCE_TYPES.map(s => <option key={s} value={s}>{s}</option>)}
            </ZafebSelect>
          </div>
          <div className="sm:col-span-2">
            <label className="text-sm font-medium text-foreground">Description</label>
            <input value={description} onChange={e => setDescription(e.target.value)} placeholder="Journal entry description" className={`${inputCls} mt-0.5`} />
          </div>
          <div className="sm:col-span-2">
            <label className="text-sm font-medium text-foreground">Source Reference (optional)</label>
            <input value={sourceReference} onChange={e => setSourceReference(e.target.value)} placeholder="mis. INV-2026-1847" className={`${inputCls} mt-0.5`} />
          </div>
          <div className="sm:col-span-2 space-y-2">
            <label className="flex items-start gap-2 text-xs text-foreground cursor-pointer">
              <input type="checkbox" checked={isAdjustment} onChange={e => { setIsAdjustment(e.target.checked); if (!e.target.checked) { setAutoReverse(false); setAdjCategory(''); setTemplateId(''); } }} className="mt-0.5" />
              <span>
                <span className="font-semibold">Adjusting entry</span>
                <span className="block text-[11px] text-muted-foreground">Period-end adjustment (accruals, depreciation, reclass, etc.). It is posted like any journal and flows into the GL, Trial Balance and financial statements.</span>
              </span>
            </label>
            {isAdjustment && (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 rounded-lg border border-violet-200 bg-violet-50/50 p-3">
                {!isEdit ? (
                <div className="sm:col-span-2">
                  <label className="text-sm font-medium text-foreground">Template (optional)</label>
                  <ZafebSelect value={templateId} onChange={e => applyTemplate(e.target.value)} className={`${inputCls} mt-0.5`}>
                    <option value="">— Manual entry —</option>
                    {ADJ_TEMPLATES.map(t => <option key={t.id} value={t.id}>{t.label}</option>)}
                  </ZafebSelect>
                </div>
                ) : <div className="sm:col-span-2" />}
                <div>
                  <label className="text-sm font-medium text-foreground">Category</label>
                  <ZafebSelect value={adjCategory} onChange={e => setAdjCategory(e.target.value)} className={`${inputCls} mt-0.5`}>
                    <option value="">— None —</option>
                    {ADJ_CATEGORIES.map(c => <option key={c} value={c}>{c}</option>)}
                  </ZafebSelect>
                </div>
                {templateId ? (
                  <div>
                    <label className="text-sm font-medium text-foreground">Amount</label>
                    <input type="number" min="0" value={templateAmount} onChange={e => setAmount(e.target.value)} placeholder="0" className={`${inputCls} mt-0.5 text-right`} />
                  </div>
                ) : <div />}
                {adjCategory === "Accrual" && !ed?.reversalOf && (
                <label className="sm:col-span-2 flex items-start gap-2 text-xs text-foreground cursor-pointer">
                  <input type="checkbox" checked={autoReverse} onChange={e => setAutoReverse(e.target.checked)} className="mt-0.5" />
                  <span>
                    <span className="font-semibold">Auto-reverse next period</span>
                    <span className="block text-[11px] text-muted-foreground">
                      After this accrual is approved and posted, the server automatically posts the opposite entry on the first day of the following posting month (expected {firstDayNextMonth(entryDate)}). A locked period blocks it.
                    </span>
                  </span>
                </label>
                )}
              </div>
            )}
          </div>
        </div></FormPanel>

        <FormPanel title="Transaction Details">
          <div className="flex items-center justify-end mb-2">
            <button onClick={addLine} type="button" className="text-xs text-neutral-800 font-medium hover:underline flex items-center gap-1">
              <PlusIcon className="w-3.5 h-3.5" /> Add Line
            </button>
            {!hasMoreDims && <button onClick={() => setShowDims(v => !v)} type="button" aria-pressed={moreDims} className="text-xs text-neutral-800 font-medium hover:underline">{moreDims ? 'Hide' : 'Show'} department &amp; project</button>}
          </div>
          <details className="rounded-lg border border-border p-3 mb-2 space-y-2 text-xs"><summary className="cursor-pointer font-medium">Journal tools · layouts, favorites, paste from Excel</summary>
            <div className="flex flex-wrap gap-2 items-center">
              <ZafebSelect className={`${inputCls} sm:w-auto max-w-full`} value="" onChange={e=>{const tpl=savedTemplates[e.target.value];if(tpl && window.confirm('Replace journal lines with saved account layout?')){setLines(tpl.map((l,i)=>({...l,key:nextKey+i})));setNextKey(k=>k+tpl.length);}}}><option value="">Saved account layouts</option>{Object.keys(savedTemplates).map(n=><option key={n}>{n}</option>)}</ZafebSelect>
              <input className={`${inputCls} sm:w-auto`} placeholder="Template name" value={templateName} onChange={e=>setTemplateName(e.target.value)}/><button className={FORM_BUTTON} onClick={saveTemplate}>Save layout</button>
              {serverReady&&<><button className={FORM_BUTTON} onClick={()=>void shareLayout()}>Share with company</button><ZafebSelect className={`${inputCls} sm:w-auto max-w-full`} value="" onChange={e=>{const l=shared.find(x=>x.id===e.target.value);if(!l)return;if(l.accounts.some(c=>!coaByAccNo.has(c))){toast.error('Layout contains inactive accounts');return;}if(window.confirm('Replace current lines?')){setLines(l.accounts.map((c,i)=>({...baris_kosong(nextKey+i),account_code:c,account_name:coaByAccNo.get(c)?.account_name||''})));setNextKey(k=>k+l.accounts.length);}}}><option value="">Shared company layouts</option>{shared.map(l=><option key={l.id} value={l.id}>{l.name}</option>)}</ZafebSelect></>}
              <ZafebSelect className={`${inputCls} sm:w-auto max-w-full`} value={balanceKey} onChange={e=>setBalanceKey(e.target.value)}><option value="">Balance into account…</option>{lines.filter(l=>l.account_code && !l.debit && !l.credit).map(l=><option key={l.key} value={l.key}>{l.account_code} {l.account_name}</option>)}</ZafebSelect>
              <button className={FORM_BUTTON} onClick={fillDifference} disabled={totals.balanced || !balanceKey}>Fill difference</button>
              <span className="font-semibold">Difference: {fmt(Math.abs(totals.debit-totals.credit))}</span>
            </div>
            {serverReady&&<div className="flex flex-wrap gap-2 items-center"><ZafebSelect className={`${inputCls} sm:w-auto max-w-full`} value="" onChange={e=>useAccount(e.target.value)}><option value="">Add favorite / recent account</option><optgroup label="Favorites">{favorites.filter(c=>coaByAccNo.has(c)).map(c=><option key={c} value={c}>{c} · {coaByAccNo.get(c)?.account_name}</option>)}</optgroup><optgroup label="Recently posted">{recent.filter(r=>coaByAccNo.has(r.code)).map(r=><option key={r.code} value={r.code}>{r.code} · {coaByAccNo.get(r.code)?.account_name}</option>)}</optgroup></ZafebSelect><ZafebSelect className={`${inputCls} sm:w-auto max-w-56`} value={favoriteCode} onChange={e=>setFavoriteCode(e.target.value)}><option value="">Manage favorite account</option>{coaAccounts.map(a=><option key={a.acc_no} value={a.acc_no}>{favorites.includes(a.acc_no)?'★ ':''}{a.acc_no} {a.account_name}</option>)}</ZafebSelect><button className={FORM_BUTTON} disabled={!favoriteCode} onClick={()=>void toggleFavorite()}>{favorites.includes(favoriteCode)?'Remove favorite':'Add favorite'}</button><span className="text-muted-foreground">Alt + Enter: add line</span></div>}
            <details><summary className="cursor-pointer font-medium">Paste rows from Excel</summary><p className="text-muted-foreground my-1">Tab-separated: Account code | Description | Debit | Credit | Cost center | Branch | Department | Project (the last four are optional). No header; plain numbers.</p><textarea className={`${inputCls}`} rows={3} value={paste} onChange={e=>setPaste(e.target.value)} /><button onClick={importPaste} className={FORM_BUTTON}>Append rows</button></details>
          </details>
          <div className={FORM_LINE_EDITOR} data-journal-lines="true">
<table className={`w-full text-xs ${moreDims ? 'min-w-[1160px]' : 'min-w-[900px]'}`}>
              <thead>
                <tr className="bg-muted/40 border-b border-border">
                  <th className="px-2 py-2 text-left font-semibold text-muted-foreground">Account Code</th>
                  <th className="px-2 py-2 text-left font-semibold text-muted-foreground">Account Name</th>
                  <th className="px-2 py-2 text-left font-semibold text-muted-foreground">Description</th>
                  <th className="px-2 py-2 text-left font-semibold text-muted-foreground">Branch</th>
                  {moreDims && <th className="px-2 py-2 text-left font-semibold text-muted-foreground">Department</th>}
                  {moreDims && <th className="px-2 py-2 text-left font-semibold text-muted-foreground">Project</th>}
                  <th className="px-2 py-2 text-left font-semibold text-muted-foreground">Cost Center</th>
                  <th className="px-2 py-2 text-right font-semibold text-muted-foreground w-28">Debit</th>
                  <th className="px-2 py-2 text-right font-semibold text-muted-foreground w-28">Credit</th>
                  <th className="px-2 py-2 w-8" />
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {lines.map((l, idx) => (
                  <tr key={l.key} className={lineError(l) ? 'bg-amber-50/60' : ''} title={lineError(l)}>
                    <td data-label="Account Code" className="px-2 py-1.5"><input value={kodeAkun(l.account_code)} onChange={e => updateLine(l.key, 'account_code', e.target.value)} onBlur={e => lengkapiDariKode(l.key, e.target.value)} placeholder="1100" className={`${inputCls} text-xs font-mono`} /></td>
                    <td data-label="Account Name" className="px-2 py-1.5">
                      <AccountNameAutocomplete
                        value={l.account_name}
                        accounts={coaAccounts}
                        loading={coaLoading}
                        noClient={!activeClientId}
                        onChange={v => updateLine(l.key, 'account_name', v)}
                        onSelect={akun => pilihAkun(l.key, akun)}
                        placeholder="Type to search account…"
                        className={`${inputCls} text-xs`}
                      />
                    </td>
                    <td data-label="Description" data-wide="true" className="px-2 py-1.5"><input value={l.description} onChange={e => updateLine(l.key, 'description', e.target.value)} className={`${inputCls} text-xs`} /></td>
                    {(['branch', ...(moreDims ? ['department', 'project'] : []), 'cost_center'] as DimensionKey[]).map(k => (
                      <td key={k} data-label={DIMENSION_LABEL[k]} className="px-2 py-1.5"><DimensionInput clientId={activeClientId} dimension={k} value={l[k]} onChange={v => updateLine(l.key, k, v)} ariaLabel={`${DIMENSION_LABEL[k]}, line ${idx + 1}`} className={`${inputCls} text-xs`} /></td>
                    ))}
                    <td data-label="Debit" className="px-2 py-1.5"><input type="number" min="0" step="0.01" value={l.debit} onChange={e => updateLine(l.key, 'debit', e.target.value)} placeholder="0.00" className={`${inputCls} text-xs text-right`} /></td>
                    <td data-label="Credit" className="px-2 py-1.5"><input type="number" min="0" step="0.01" value={l.credit} onChange={e => updateLine(l.key, 'credit', e.target.value)} placeholder="0.00" className={`${inputCls} text-xs text-right`} /></td>
                    <td data-label="Remove" data-action="true" className="px-2 py-1.5 text-center">
                      <button onClick={() => removeLine(l.key)} type="button" disabled={lines.length <= MIN_LINE_COUNT} className="text-muted-foreground hover:text-red-600 disabled:opacity-30 disabled:cursor-not-allowed">
                        <TrashIcon className="w-3.5 h-3.5" />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
              <tfoot>
                <tr className={`border-t ${totals.balanced ? 'bg-neutral-100 border-neutral-300' : 'bg-red-50 border-red-200'}`}>
                  <td colSpan={moreDims ? 7 : 5} className={`px-2 py-2 text-right font-semibold ${totals.balanced ? 'text-neutral-900' : 'text-red-700'}`}>
                    {totals.balanced ? 'Balanced' : 'Not balanced'}
                  </td>
                  <td className={`px-2 py-2 text-right font-bold tabular-nums ${totals.balanced ? 'text-neutral-900' : 'text-red-700'}`}>{fmt(totals.debit)}</td>
                  <td className={`px-2 py-2 text-right font-bold tabular-nums ${totals.balanced ? 'text-neutral-900' : 'text-red-700'}`}>{fmt(totals.credit)}</td>
                  <td />
                </tr>
              </tfoot>
            </table>
          </div>
        </FormPanel>

        {lines.some(l=>lineError(l)) && <ul className="text-xs text-amber-800 space-y-1" aria-live="polite">{lines.map((l,i)=>lineError(l)?<li key={l.key}>Line {i+1}: {lineError(l)}</li>:null)}</ul>}
        <FormDocumentsHint nativeJournal />
        <FormPanel title="Notes">
          <label className="sr-only">Notes (optional)</label>
          <textarea value={notes} onChange={e => setNotes(e.target.value)} rows={2} className={`${inputCls} mt-0.5`} />
        </FormPanel>
        </div><aside className={FORM_ASIDE}>
          <FormPanel title="Summary">
            <div className="space-y-2 text-sm tabular-nums">
              <p className="flex justify-between gap-2"><span>Total debit</span><strong>{fmt(totals.debit)}</strong></p>
              <p className="flex justify-between gap-2"><span>Total credit</span><strong>{fmt(totals.credit)}</strong></p>
              <p className="flex justify-between gap-2 border-t border-border pt-2"><span>Difference</span><strong className={totals.balanced ? 'text-[#0F7D4E]' : 'text-rose-600'}>{fmt(Math.abs(totals.debit-totals.credit))}</strong></p>
            </div>
          </FormPanel>
          <FormPanel title="Journal Preview">
            <p className={`mb-2 text-xs font-semibold ${totals.balanced && !lines.some(l=>lineError(l)) ? 'text-[#0F7D4E]' : 'text-amber-700'}`}>{totals.balanced ? (lines.some(l=>lineError(l)) ? 'Needs review' : 'Balanced') : 'Not balanced'}</p>
            <JournalRows rows={lines.filter(l=>l.account_code || Number(l.debit) || Number(l.credit)).map(l=>({label:l.account_code ? `${kodeAkun(l.account_code)} · ${l.account_name}` : 'Account not selected', description:l.description, debit:Number(l.debit) ? fmt(Number(l.debit)) : undefined, credit:Number(l.credit) ? fmt(Number(l.credit)) : undefined}))} />
          </FormPanel>
        </aside></div>
        <FormActions>
          <button onClick={onClose} type="button" className={FORM_BUTTON}>Cancel</button>
          <button
            onClick={printPdf}
            type="button"
            disabled={printing}
            title={activeClient?.logo ? undefined : 'No logo uploaded for this company yet (add one in Clients > Edit Client)'}
            className={FORM_BUTTON}
          >
            <PrinterIcon className="w-3.5 h-3.5" /> {printing ? 'Generating…' : 'Print PDF'}
          </button>
          <button
            onClick={submit}
            type="button"
            disabled={submitting || !totals.balanced || lines.some(l=>!!lineError(l)) || activeClientId !== companyAtOpen || coaLoading}
            className={FORM_PRIMARY}
          >
            {submitting ? 'Saving…' : isEdit ? 'Save Changes' : 'Save Draft'}
          </button>
        </FormActions>
    </TransactionEditor>
  );
}
