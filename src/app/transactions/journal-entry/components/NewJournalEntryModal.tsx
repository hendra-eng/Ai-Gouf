'use client';

import JournalVoucherField from '@/components/arap/JournalVoucherField';
import ZafebSelect from '@/components/shared/ZafebSelect';
import { DimensionInput } from '@/components/shared/DimensionFields';
import { DIMENSION_LABEL, type DimensionKey } from '@/lib/dimensionsStore';
import { FormHeader, FormPanel, FormActions, TransactionEditor, FORM_BUTTON, FORM_PRIMARY } from '@/app/transactions/components/TransactionFormLayout';

import React, { useEffect, useMemo, useState, useRef } from 'react';
import { toast } from 'sonner';
import { inputCls } from '@/components/arap/arapUi';
import { TrashIcon, PrinterIcon } from '@heroicons/react/24/outline';
import { ADJ_CATEGORIES, createJeDraftWithLines, updateJeDraftFull, type JeDraftLineInput, type JeUiEntry, type JeUiLine } from '@/lib/journalEntryStore';
import { ADJ_TEMPLATES, firstDayNextMonth } from '@/lib/jeAdjustment';
import { useActiveClient } from '@/lib/activeClient';
import { useClientCoa, type CoaAccount } from '@/lib/coaStore';
import { exportJournalEntryPdf } from './exportJournalEntryPdf';
import AccountNameAutocomplete from './AccountNameAutocomplete';
import JeAmountInput from './JeAmountInput';
import { bacaNominal, tulisNominal } from '@/lib/jeAmount';
import { advanced, companyQuery, type Preference, type SharedLayout } from '@/lib/advancedTransactions';
import { accNoDariKode, kodeAkun, useKodeAkun } from '@/lib/accountCode';
import { fetchControlAccounts, fetchPartyNames } from '@/lib/controlStore';

// Jumlah baris jurnal yang langsung tersedia saat form dibuka. Tetap bisa
// dikurangi sampai minimal 2 (syarat 1 debit + 1 kredit); baris kosong baru muncul sendiri saat baris terakhir diisi.
const DEFAULT_LINE_COUNT = 3;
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
  /** Vendor / customer, hanya diminta untuk akun AR / AP. */
  party?: string;
}

function baris_kosong(key: number): LineDraft {
  return { key, account_code: '', account_name: '', description: '', debit: '', credit: '', cost_center: '', branch: '', department: '', project: '', party: '' };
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

const sel = 'h-9 w-full rounded-lg border border-neutral-300 bg-white px-2.5 text-sm text-neutral-900 placeholder:text-neutral-400 focus:border-neutral-700 focus:outline-none focus:ring-2 focus:ring-neutral-300';
const fmt = (n: number) => 'Rp ' + n.toLocaleString('id-ID');

export default function NewJournalEntryModal({
  clientId,
  createdByName,
  onClose,
  editing, duplicate, inline = false, fromFile = false, heading, onCreated,
}: {
  clientId: string;
  createdByName: string;
  onClose: () => void;
  inline?: boolean;
  /** Mode edit: isi form dari jurnal yang ada, simpan lewat PUT /drafts/{id}/full (hanya draft/pending/exception/rejected). */
  editing?: { entry: JeUiEntry; lines: JeUiLine[] };
  duplicate?: { entry: JeUiEntry; lines: JeUiLine[] };
  /** `duplicate` berasal dari file upload yang perlu diperbaiki: tanggal, referensi dan catatannya ikut dipakai. */
  fromFile?: boolean;
  /** Judul form kalau jurnalnya disiapkan halaman lain (mis. Payroll). */
  heading?: string;
  onCreated?: (jeNumber: string) => void | Promise<void>;
}) {
  const isEdit = !!editing;
  useKodeAkun(); // re-render saat peta kode akun (Source Account Code) dimuat
  const today = new Date().toISOString().slice(0, 10);
  const ed = editing?.entry ?? duplicate?.entry;
  const [jeNumber, setJeNumber] = useState(editing?.entry.jeNumber ?? 'AUTO');
  const tetap = editing?.entry ?? (fromFile ? duplicate?.entry : undefined);
  const [entryDate, setEntryDate] = useState((tetap?.date || '').slice(0, 10) || today);
  const [periodLabel, setPeriodLabel] = useState(editing?.entry.period ?? periodeDariTanggal((tetap?.date || '').slice(0, 10) || today));
  const [description, setDescription] = useState(ed?.description ?? '');
  const [sourceType, setSourceType] = useState(editing?.entry.sourceType || 'Manual');
  const [isAdjustment, setIsAdjustment] = useState(ed?.isAdjustment ?? false);
  const [adjCategory, setAdjCategory] = useState(ed?.adjustmentCategory ?? '');
  const [autoReverse, setAutoReverse] = useState(editing?.entry.autoReverse ?? false);
  // Template adjustment: id template terpilih, jumlah (diisi ke baris debit & kredit template), dan sisi tiap baris template.
  const [templateId, setTemplateId] = useState('');
  const [templateAmount, setTemplateAmount] = useState('');
  const [tplSides, setTplSides] = useState<Record<number, 'debit' | 'credit'>>({});
  const [sourceReference, setSourceReference] = useState(tetap?.sourceReference ?? '');
  const [notes, setNotes] = useState(tetap?.notes ?? '');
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
        party: l.party ?? '',
      }))
    : Array.from({ length: DEFAULT_LINE_COUNT }, (_, i) => baris_kosong(i + 1)));
  // Kolom cabang, departemen, proyek dan cost center hanya muncul kalau dipakai, supaya tabelnya tetap ringkas.
  const [showDims, setShowDims] = useState(false);
  const hasMoreDims = lines.some(l => l.branch || l.cost_center || l.department || l.project);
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

  const totals = useMemo(() => {
    const debit = lines.reduce((s, l) => s + (Number(l.debit) || 0), 0);
    const credit = lines.reduce((s, l) => s + (Number(l.credit) || 0), 0);
    return { debit, credit, balanced: Math.abs(debit - credit) < 0.01 && debit > 0 };
  }, [lines]);

  const updateLine = (key: number, field: keyof LineDraft, value: string) => {
    setLines(prev => prev.map(l => (l.key === key ? { ...l, [field]: value } : l)));
  };
  // Satu baris hanya punya satu sisi: mengisi debit mengosongkan kredit, dan sebaliknya.
  const updateAmount = (key: number, sisi: 'debit' | 'credit', value: string) => {
    setLines(prev => prev.map(l => (l.key !== key ? l : { ...l, [sisi]: value, ...(value ? { [sisi === 'debit' ? 'credit' : 'debit']: '' } : {}) })));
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

  // Akun AR / AP: minta nama customer / vendor, supaya utang dan piutangnya bisa dirinci di halaman AR / AP.
  const [kontrol, setKontrol] = useState<Record<string, 'ar' | 'ap'>>({});
  const [pihak, setPihak] = useState<{ ar?: string[]; ap?: string[] }>({});
  useEffect(() => {
    if (!companyAtOpen) return;
    const ctl = new AbortController();
    fetchControlAccounts(companyAtOpen, ctl.signal)
      .then(d => setKontrol(Object.fromEntries(d.accounts.filter(a => a.role === 'ar' || a.role === 'ap').map(a => [a.account_code, a.role as 'ar' | 'ap']))))
      .catch(() => { /* tanpa daftar ini form tetap berjalan, hanya kolom namanya tidak muncul */ });
    return () => ctl.abort();
  }, [companyAtOpen]);
  const sisiPihak = (l: LineDraft): 'ar' | 'ap' | undefined => (l.account_code ? kontrol[accNoDariKode(l.account_code)] : undefined);
  const sisiDipakai = Array.from(new Set(lines.map(sisiPihak).filter((x): x is 'ar' | 'ap' => !!x))).sort().join(',');
  useEffect(() => {
    if (!companyAtOpen || !sisiDipakai) return;
    const ctl = new AbortController();
    (sisiDipakai.split(',') as ('ar' | 'ap')[]).forEach(k => {
      fetchPartyNames(k, companyAtOpen, ctl.signal).then(d => setPihak(p => ({ ...p, [k]: d.parties.map(x => x.name).filter(n => n !== '(NO NAME)') }))).catch(() => {});
    });
    return () => ctl.abort();
  }, [companyAtOpen, sisiDipakai]);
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
  // Baris yang baru setengah diisi belum ditandai salah, kecuali hanya itu yang menahan penyimpanan.
  const tampilError = (l: LineDraft) => ((!l.debit && !l.credit) || !l.account_code) && !totals.balanced ? '' : lineError(l);
  // Selalu ada satu baris kosong di bawah, jadi tidak perlu menekan Add Line.
  useEffect(() => {
    if (lines.length === 0 || lines.length >= 500 || blank(lines[lines.length - 1])) return;
    setLines(prev => [...prev, baris_kosong(nextKey)]);
    setNextKey(k => k + 1);
  }, [lines, nextKey]);
  const [paste, setPaste] = useState('');
  const [showPaste, setShowPaste] = useState(false);
  const [templateName, setTemplateName] = useState('');
  const storageKey = 'je-workspace-v3:' + clientId + ':' + companyAtOpen;
  const [savedTemplates,setSavedTemplates] = useState<Record<string,LineDraft[]>>({});
  const [recovery,setRecovery] = useState<string|null>(null);
  useEffect(() => {
    try {
      setSavedTemplates(JSON.parse(localStorage.getItem(storageKey+':templates') || '{}'));
      if (!editing && !duplicate) setRecovery(sessionStorage.getItem(storageKey+':draft'));
    } catch { /* storage unavailable */ }
  }, [storageKey, editing, duplicate]);
  useEffect(() => {
    // Isian yang belum disimpan diingat di tab browser ini saja. Tidak menimpa isian lama yang masih ditawarkan untuk dipulihkan.
    if (recovery || editing || duplicate || activeClientId !== companyAtOpen) return;
    if (!description.trim() && lines.every(blank)) return;
    try { sessionStorage.setItem(storageKey+':draft', JSON.stringify({entryDate,description,sourceType,isAdjustment,adjCategory,autoReverse,sourceReference,notes,lines})); } catch {}
  }, [recovery,entryDate,description,sourceType,isAdjustment,adjCategory,autoReverse,sourceReference,notes,lines,storageKey,editing,duplicate,activeClientId,companyAtOpen]);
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
      if(fromServer){setServerAutosave(true);setServerRecovery(null);}else setRecovery(null);
    } catch { toast.error('Saved draft could not be restored'); }
  };
  /** Baris dari Excel: Kode | Uraian | Debit | Kredit | ..., atau Kode | Nama akun | Uraian | Debit | Kredit. Baris judul dilewati. */
  const importPaste = (teks: string): boolean => {
    const angka = (v?: string) => { const n = bacaNominal(v ?? ''); return n === '' || /^\d+(\.\d+)?$/.test(n); };
    let rows = teks.replace(/\s+$/, '').split(/\r?\n/).filter(r=>r.trim()).map(r=>r.split('\t').map(c=>c.trim()));
    if (rows.length > 1 && !coaByAccNo.has(accNoDariKode(rows[0][0])) && (!angka(rows[0][2]) || !angka(rows[0][3]))) rows = rows.slice(1);
    if (!rows.length || rows.length > 500) { toast.error('Paste 1 to 500 rows'); return false; }
    const parsed = rows.map((c,i) => {
      if (!angka(c[2])) c = [c[0], c[2], ...c.slice(3)];
      const [code, desc='', debit='', credit='', center='', branch='', department='', project=''] = c;
      const account = coaByAccNo.get(accNoDariKode(code));
      const nol = (v: string) => { const n = bacaNominal(v); return Number(n) === 0 ? '' : n; };
      return {...baris_kosong(nextKey+i), account_code:account?.acc_no || code, account_name:account?.account_name || code, description:desc,debit:nol(debit),credit:nol(credit),cost_center:center,branch,department,project};
    });
    setLines(prev => [...prev.filter(l=>!blank(l)),...parsed]); setNextKey(k=>k+parsed.length); setPaste(''); setShowPaste(false);
    const salah = parsed.filter(l=>lineError(l)).length;
    if (salah) toast.warning(`${parsed.length} rows added, ${salah} need checking`, { description: 'They are marked in the table with the reason.' });
    else toast.success(`${parsed.length} rows added`);
    return true;
  };
  // Menempel beberapa sel dari Excel di kolom mana pun pada tabel langsung menjadi baris jurnal.
  const pasteTable = (e: React.ClipboardEvent) => {
    const teks = e.clipboardData.getData('text/plain');
    if (!teks.includes('\t') || coaLoading) return;
    e.preventDefault();
    importPaste(teks);
  };
  const selisih = Math.round((totals.debit-totals.credit)*100)/100;
  /** Selisih diisikan ke baris terakhir yang nominalnya masih kosong (akun yang sudah dipilih didahulukan). */
  const fillDifference = () => {
    if (!selisih) return;
    const kosong = lines.filter(l=>!l.debit && !l.credit);
    const target = kosong.find(l=>l.account_code) ?? kosong[0];
    if (!target) return;
    updateAmount(target.key, selisih<0?'debit':'credit', String(Math.abs(selisih)));
  };
  const saveTemplate = () => {
    const name=templateName.trim(); const rows=lines.filter(l=>!blank(l));
    if (!name || rows.length<2 || rows.some(l=>!coaByAccNo.has(accNoDariKode(l.account_code)))) {toast.error('Enter a template name and at least two valid account rows'); return;}
    if (savedTemplates[name] && !window.confirm('Replace existing template?')) return;
    const next={...savedTemplates,[name]:rows.map(l=>({...l,debit:'',credit:'',description:'',cost_center:'',branch:'',department:'',project:'',party:''}))};
    try {localStorage.setItem(storageKey+':templates',JSON.stringify(next)); setSavedTemplates(next); setTemplateName(''); toast.success('Account layout saved on this browser');} catch {toast.error('Browser storage unavailable');}
  };
  const kosongkan = () => {
    // Tanggal dan sumber dipertahankan: jurnal berikutnya biasanya di hari yang sama.
    setJeNumber('AUTO'); setDescription(''); setSourceReference(''); setNotes(''); setIsAdjustment(false); setAdjCategory(''); setAutoReverse(false);
    setTemplateId(''); setTemplateAmount(''); setTplSides({});
    setLines(Array.from({ length: DEFAULT_LINE_COUNT }, (_, i) => baris_kosong(nextKey + i))); setNextKey(k => k + DEFAULT_LINE_COUNT);
    setTimeout(() => document.getElementById('je-description')?.focus(), 0);
  };
  const submit = async (lagi = false) => {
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
        party: sisiPihak(l) ? l.party?.trim() || undefined : undefined,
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
      toast.success('Journal saved as draft', { description: dibuat.je_number });
      if (onCreated) await onCreated(dibuat.je_number);
      if (lagi) kosongkan(); else onClose();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : isEdit ? 'Failed to update journal entry' : 'Failed to create journal entry');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <TransactionEditor inline={inline} label="Journal Entry" onKeyDown={e=>{if(e.altKey&&e.key==='Enter'&&!submitting){e.preventDefault();addLine();}}}>
        <FormHeader title={isEdit ? `Edit Journal Entry · ${editing!.entry.jeNumber}` : heading ?? (fromFile ? 'Fix journal from file' : 'Add Journal Entry')} onBack={onClose} status={isEdit ? <span className="rounded-full bg-muted px-3 py-1 text-xs font-medium">{editing!.entry.status}</span> : undefined} />
        <div className="space-y-4">
        {recovery && (
          <div className="flex flex-wrap items-center gap-3 rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-900">
            <span className="flex-1">You have an unsaved journal from earlier.</span>
            <button type="button" className="font-semibold underline" onClick={()=>restore()}>Continue it</button>
            <button type="button" className="underline" onClick={()=>{try{sessionStorage.removeItem(storageKey+':draft')}catch{}setRecovery(null)}}>Discard</button>
          </div>
        )}
        {serverRecovery && (
          <div className="flex flex-wrap items-center gap-3 rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-900">
            <span className="flex-1">You have an unsaved journal from another device.</span>
            <button type="button" className="font-semibold underline" onClick={()=>{if(window.confirm('Replace what is in this form?'))restore(true);}}>Continue it</button>
            <button type="button" className="underline" onClick={async()=>{if(!window.confirm('Discard the unsaved journal from another device?'))return;try{await advanced('/recovery'+companyQuery(companyAtOpen),'DELETE');setServerRecovery(null);}catch{toast.error('Could not discard it. Try again.');}}}>Discard</button>
          </div>
        )}
        <FormPanel title="Transaction">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-[170px_minmax(0,1fr)] lg:grid-cols-[170px_minmax(0,1fr)_260px]">
            <label className="text-sm font-medium text-foreground">Date
              <input type="date" value={entryDate} onChange={e => { setEntryDate(e.target.value); setPeriodLabel(periodeDariTanggal(e.target.value)); }} className={`${inputCls} mt-1`} />
            </label>
            <label className="text-sm font-medium text-foreground">Description
              <input id="je-description" value={description} onChange={e => setDescription(e.target.value)} placeholder="What is this journal for?" className={`${inputCls} mt-1`} />
            </label>
            <label className="text-sm font-medium text-foreground sm:col-span-2 lg:col-span-1">Reference <span className="font-normal text-muted-foreground">(optional)</span>
              <input value={sourceReference} onChange={e => setSourceReference(e.target.value)} placeholder="Example: INV-2026-1847" className={`${inputCls} mt-1`} />
            </label>
          </div>
          <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div className="sm:col-span-2 space-y-2">
            <label className="flex items-start gap-2 text-xs text-foreground cursor-pointer">
              <input type="checkbox" checked={isAdjustment} onChange={e => { setIsAdjustment(e.target.checked); if (!e.target.checked) { setAutoReverse(false); setAdjCategory(''); setTemplateId(''); } }} className="mt-0.5" />
              <span>
                <span className="font-semibold">Adjusting entry</span>
                <span className="block text-[11px] text-muted-foreground">For period-end corrections such as accruals, depreciation or reclassification.</span>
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
          </div>
        </FormPanel>

        <FormPanel title="Journal lines">
          <div className="mb-3 flex flex-wrap items-center gap-2">
            <p className="flex-1 text-xs text-muted-foreground">Type an account name or code. You can also copy rows in Excel and paste them straight into the table.</p>
            <button onClick={() => setShowPaste(v => !v)} type="button" aria-expanded={showPaste} className="rounded-lg border border-neutral-300 bg-white px-3 py-1.5 text-xs font-semibold text-neutral-800 shadow-sm hover:border-neutral-700">Paste from Excel</button>
            {!hasMoreDims && <button onClick={() => setShowDims(v => !v)} type="button" aria-pressed={moreDims} className="rounded-lg border border-neutral-300 bg-white px-3 py-1.5 text-xs font-semibold text-neutral-800 shadow-sm hover:border-neutral-700">{moreDims ? 'Hide' : 'Show'} branch and project</button>}
          </div>
          {showPaste && (
            <div className="mb-3 space-y-2 rounded-lg border border-neutral-300 bg-neutral-50 p-3 text-xs">
              <p className="text-neutral-700">Column order: account code, description, debit, credit. Cost center, branch, department and project may follow.</p>
              <textarea autoFocus aria-label="Rows copied from Excel" className={inputCls} rows={4} value={paste} onChange={e=>setPaste(e.target.value)} />
              <button type="button" onClick={()=>importPaste(paste)} disabled={!paste.trim() || coaLoading} className="rounded-lg bg-[#0F7D4E] px-3 py-1.5 font-semibold text-white hover:bg-[#0B653E] disabled:opacity-50">Add these rows</button>
            </div>
          )}
          {(['ar', 'ap'] as const).map(k => <datalist key={k} id={`je-party-${k}`}>{(pihak[k] ?? []).map(n => <option key={n} value={n} />)}</datalist>)}
          <div className="relative overflow-x-auto" onPaste={pasteTable}>
            <table className={`w-full border-separate border-spacing-0 text-sm ${moreDims ? 'min-w-[1240px]' : 'min-w-[720px]'}`}>
              <thead>
                <tr className="bg-neutral-300">
                  <th className="px-2 py-2 text-xs font-bold text-black whitespace-nowrap border-t border-b border-neutral-800 w-8 text-center">No</th>
                  <th className="px-2 py-2 text-xs font-bold text-black whitespace-nowrap border-t border-b border-neutral-800 w-[30%] text-left">Account</th>
                  <th className="px-2 py-2 text-xs font-bold text-black whitespace-nowrap border-t border-b border-neutral-800 text-left">Description</th>
                  {moreDims && (['branch','department','project','cost_center'] as DimensionKey[]).map(k => <th key={k} className="px-2 py-2 text-xs font-bold text-black whitespace-nowrap border-t border-b border-neutral-800 text-left">{DIMENSION_LABEL[k]}</th>)}
                  <th className="px-2 py-2 text-xs font-bold text-black whitespace-nowrap border-t border-b border-neutral-800 w-40 text-right">Debit</th>
                  <th className="px-2 py-2 text-xs font-bold text-black whitespace-nowrap border-t border-b border-neutral-800 w-40 text-right">Credit</th>
                  <th className="px-2 py-2 text-xs font-bold text-black whitespace-nowrap border-t border-b border-neutral-800 w-9"><span className="sr-only">Remove</span></th>
                </tr>
              </thead>
              <tbody>
                {lines.map((l, idx) => { const salah = tampilError(l); return (
                  <tr key={l.key} className={salah ? 'bg-amber-50' : ''}>
                    <td className="px-2 py-1.5 align-top text-xs text-neutral-500"><span className="flex h-9 items-center justify-center">{idx + 1}</span></td>
                    <td className="px-1 py-1.5 align-top">
                      <div className="relative">
                        <AccountNameAutocomplete
                          value={l.account_name}
                          accounts={coaAccounts}
                          loading={coaLoading}
                          noClient={!activeClientId}
                          onChange={v => setLines(prev => prev.map(x => (x.key === l.key ? { ...x, account_name: v, account_code: '' } : x)))}
                          onSelect={akun => pilihAkun(l.key, akun)}
                          placeholder="Account name or code"
                          className={`${sel} ${l.account_code ? 'pr-16' : ''}`}
                        />
                        {l.account_code && <span className="pointer-events-none absolute right-2.5 top-1/2 max-w-14 -translate-y-1/2 truncate text-xs tabular-nums text-neutral-500">{kodeAkun(l.account_code)}</span>}
                      </div>
                      {sisiPihak(l) && (
                        <input list={`je-party-${sisiPihak(l)}`} aria-label={`${sisiPihak(l) === 'ar' ? 'Customer' : 'Vendor'}, line ${idx + 1}`} maxLength={200} value={l.party ?? ''}
                          onChange={e => updateLine(l.key, 'party', e.target.value)} placeholder={sisiPihak(l) === 'ar' ? 'Customer name' : 'Vendor name'} className={`${sel} mt-1.5`} />
                      )}
                      {salah && <p className="mt-1 text-xs text-amber-800">{salah}</p>}
                    </td>
                    <td className="px-1 py-1.5 align-top"><input aria-label={`Description, line ${idx + 1}`} value={l.description} onChange={e => updateLine(l.key, 'description', e.target.value)} placeholder={blank(l) ? '' : description} className={sel} /></td>
                    {moreDims && (['branch','department','project','cost_center'] as DimensionKey[]).map(k => (
                      <td key={k} className="px-1 py-1.5 align-top"><DimensionInput clientId={activeClientId} dimension={k} value={l[k]} onChange={v => updateLine(l.key, k, v)} ariaLabel={`${DIMENSION_LABEL[k]}, line ${idx + 1}`} className={sel} /></td>
                    ))}
                    <td className="px-1 py-1.5 align-top"><JeAmountInput ariaLabel={`Debit, line ${idx + 1}`} value={l.debit} onChange={v => updateAmount(l.key, 'debit', v)} className={`${sel} text-right tabular-nums`} /></td>
                    <td className="px-1 py-1.5 align-top"><JeAmountInput ariaLabel={`Credit, line ${idx + 1}`} value={l.credit} onChange={v => updateAmount(l.key, 'credit', v)} className={`${sel} text-right tabular-nums`} /></td>
                    <td className="px-1 py-1.5 align-top">
                      <button onClick={() => removeLine(l.key)} type="button" aria-label={`Remove line ${idx + 1}`} disabled={lines.length <= MIN_LINE_COUNT} className="flex h-9 w-full items-center justify-center text-neutral-500 hover:text-red-600 disabled:cursor-not-allowed disabled:opacity-30">
                        <TrashIcon className="h-4 w-4" />
                      </button>
                    </td>
                  </tr>
                ); })}
              </tbody>
              <tfoot>
                <tr className="font-semibold text-neutral-900">
                  <td colSpan={moreDims ? 7 : 3} className="border-t border-neutral-800 px-2 py-3">Total</td>
                  <td className="border-t border-neutral-800 px-3.5 py-3 text-right tabular-nums">{tulisNominal(String(Math.round(totals.debit*100)/100))}</td>
                  <td className="border-t border-neutral-800 px-3.5 py-3 text-right tabular-nums">{tulisNominal(String(Math.round(totals.credit*100)/100))}</td>
                  <td className="border-t border-neutral-800" />
                </tr>
              </tfoot>
            </table>
          </div>
          <details className="mt-3 text-xs"><summary className="cursor-pointer font-semibold text-neutral-700">Saved layouts and favorite accounts</summary>
            <div className="mt-3 space-y-2 rounded-lg border border-border p-3">
            <div className="flex flex-wrap gap-2 items-center">
              <ZafebSelect className={`${inputCls} sm:w-auto max-w-full`} value="" onChange={e=>{const tpl=savedTemplates[e.target.value];if(tpl && window.confirm('Replace journal lines with saved account layout?')){setLines(tpl.map((l,i)=>({...l,key:nextKey+i})));setNextKey(k=>k+tpl.length);}}}><option value="">Saved account layouts</option>{Object.keys(savedTemplates).map(n=><option key={n}>{n}</option>)}</ZafebSelect>
              <input className={`${inputCls} sm:w-auto`} placeholder="Template name" value={templateName} onChange={e=>setTemplateName(e.target.value)}/><button className={FORM_BUTTON} onClick={saveTemplate}>Save layout</button>
              {serverReady&&<><button className={FORM_BUTTON} onClick={()=>void shareLayout()}>Share with company</button><ZafebSelect className={`${inputCls} sm:w-auto max-w-full`} value="" onChange={e=>{const l=shared.find(x=>x.id===e.target.value);if(!l)return;if(l.accounts.some(c=>!coaByAccNo.has(c))){toast.error('Layout contains inactive accounts');return;}if(window.confirm('Replace current lines?')){setLines(l.accounts.map((c,i)=>({...baris_kosong(nextKey+i),account_code:c,account_name:coaByAccNo.get(c)?.account_name||''})));setNextKey(k=>k+l.accounts.length);}}}><option value="">Shared company layouts</option>{shared.map(l=><option key={l.id} value={l.id}>{l.name}</option>)}</ZafebSelect></>}
            </div>
            {serverReady&&<div className="flex flex-wrap gap-2 items-center"><ZafebSelect className={`${inputCls} sm:w-auto max-w-full`} value="" onChange={e=>useAccount(e.target.value)}><option value="">Add favorite / recent account</option><optgroup label="Favorites">{favorites.filter(c=>coaByAccNo.has(c)).map(c=><option key={c} value={c}>{c} · {coaByAccNo.get(c)?.account_name}</option>)}</optgroup><optgroup label="Recently posted">{recent.filter(r=>coaByAccNo.has(r.code)).map(r=><option key={r.code} value={r.code}>{r.code} · {coaByAccNo.get(r.code)?.account_name}</option>)}</optgroup></ZafebSelect><ZafebSelect className={`${inputCls} sm:w-auto max-w-56`} value={favoriteCode} onChange={e=>setFavoriteCode(e.target.value)}><option value="">Manage favorite account</option>{coaAccounts.map(a=><option key={a.acc_no} value={a.acc_no}>{favorites.includes(a.acc_no)?'★ ':''}{a.acc_no} {a.account_name}</option>)}</ZafebSelect><button className={FORM_BUTTON} disabled={!favoriteCode} onClick={()=>void toggleFavorite()}>{favorites.includes(favoriteCode)?'Remove favorite':'Add favorite'}</button></div>}
            </div>
          </details>
        </FormPanel>

        <details className="rounded-xl border border-border bg-card p-4 sm:p-5" open={isEdit && !!notes ? true : undefined}>
          <summary className="cursor-pointer text-sm font-semibold text-neutral-900">More details <span className="font-normal text-muted-foreground">(numbers and period are filled in automatically)</span></summary>
          <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <label className="text-sm font-medium text-foreground">JE Number
              <input value={jeNumber} placeholder="AUTO" onChange={e => setJeNumber(e.target.value)} className={`${inputCls} mt-1`} />
            </label>
            <JournalVoucherField value={editing?.entry.journalVoucherNo} />
            <label className="text-sm font-medium text-foreground">Period
              <input value={periodLabel} onChange={e => setPeriodLabel(e.target.value)} className={`${inputCls} mt-1`} />
            </label>
            <label className="text-sm font-medium text-foreground">Source Type
              <ZafebSelect value={sourceType} onChange={e => setSourceType(e.target.value)} disabled={isEdit} title={isEdit ? 'Source type cannot be changed after the journal is created' : undefined} className={`${inputCls} mt-1 disabled:opacity-60`}>
                {!SOURCE_TYPES.includes(sourceType) && <option value={sourceType}>{sourceType}</option>}
                {SOURCE_TYPES.map(s => <option key={s} value={s}>{s}</option>)}
              </ZafebSelect>
            </label>
            <label className="text-sm font-medium text-foreground sm:col-span-2 lg:col-span-4">Notes
              <textarea value={notes} onChange={e => setNotes(e.target.value)} rows={2} className={`${inputCls} mt-1`} />
            </label>
            {!isEdit && !duplicate && serverReady && (
              <label className="flex items-center gap-2 text-xs text-foreground sm:col-span-2 lg:col-span-4"><input type="checkbox" checked={serverAutosave} disabled={!!serverRecovery} onChange={e=>setServerAutosave(e.target.checked)} className="accent-neutral-800" /> Let me continue this unsaved journal on another device</label>
            )}
          </div>
        </details>
        <p className="text-xs text-muted-foreground">Invoices and other documents can be attached after saving: open the journal in JE Transaction.</p>
        </div>
        <FormActions>
          <div aria-live="polite" className="mr-auto flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
            {totals.balanced
              ? <span className="font-semibold text-emerald-800">Balanced, {fmt(Math.round(totals.debit*100)/100)}</span>
              : selisih !== 0
                ? <><span className="font-semibold text-rose-700">{selisih > 0 ? 'Credit' : 'Debit'} is short {fmt(Math.abs(selisih))}</span>
                    {lines.some(l=>!l.debit && !l.credit) && <button type="button" onClick={fillDifference} className="font-semibold text-neutral-900 underline underline-offset-2 hover:text-neutral-600">Fill it in</button>}</>
                : <span className="text-muted-foreground">Enter the debit and credit amounts</span>}
          </div>
          <button onClick={onClose} type="button" className={`${FORM_BUTTON} max-sm:hidden`}>Cancel</button>
          <button
            onClick={printPdf}
            type="button"
            disabled={printing}
            title={activeClient?.logo ? undefined : 'No logo uploaded for this company yet (add one in Clients > Edit Client)'}
            className={`${FORM_BUTTON} max-sm:hidden`}
          >
            <PrinterIcon className="w-3.5 h-3.5" /> {printing ? 'Generating…' : 'Print PDF'}
          </button>
          {!isEdit && !duplicate && (
            <button onClick={() => submit(true)} type="button" disabled={submitting || !totals.balanced || lines.some(l=>!!lineError(l)) || activeClientId !== companyAtOpen || coaLoading} className={`${FORM_BUTTON} max-sm:hidden`}>Save and add another</button>
          )}
          <button
            onClick={() => submit()}
            type="button"
            disabled={submitting || !totals.balanced || lines.some(l=>!!lineError(l)) || activeClientId !== companyAtOpen || coaLoading}
            className={FORM_PRIMARY}
          >
            {submitting ? 'Saving…' : isEdit ? 'Save Changes' : 'Save Draft'}
          </button>
          {/* Ruang untuk tombol chat mengambang, supaya tombol simpan tidak tertutup. */}
          <span aria-hidden className="w-14 shrink-0" />
        </FormActions>
    </TransactionEditor>
  );
}
