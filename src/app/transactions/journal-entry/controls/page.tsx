'use client';
import ZafebSelect from '@/components/shared/ZafebSelect';
import {useEffect,useMemo,useState,useCallback} from 'react';
import {CalendarClock,LockKeyhole,ShieldCheck,RefreshCw} from 'lucide-react';
import {useActiveClient} from '@/lib/activeClient';
import {useAuth} from '@/lib/auth';
import {useJeDrafts,jeRoleLevel,notifyJeChanged} from '@/lib/journalEntryStore';
import {jeControl,type JeMonth,type JeSchedule} from '@/lib/jeControls';
import JournalApprovalSetting from '@/app/settings/components/JournalApprovalSetting';
import {toast} from 'sonner';
import {advanced,companyQuery} from '@/lib/advancedTransactions';

const ctrl='w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm';
const btn='rounded-md border border-neutral-300 px-3 py-2 text-sm font-semibold hover:bg-neutral-100 disabled:opacity-50';
const PILIHAN_MAKS=100;
export default function JournalControls(){
  const {activeClientId}=useActiveClient();const {user}=useAuth();
  const level=jeRoleLevel(user?.role);
  const {allDrafts}=useJeDrafts(user?.id);
  const [cariJurnal,setCariJurnal]=useState('');
  const posted=useMemo(()=>allDrafts.filter(d=>d.status==='posted'&&!d.reversal_of),[allDrafts]);
  const [months,setMonths]=useState<JeMonth[]>([]),[schedules,setSchedules]=useState<JeSchedule[]>([]);
  const [audit,setAudit]=useState<{id:string;action:string;detail:string;created_at:string}[]>([]);
  const [month,setMonth]=useState(new Date().toISOString().slice(0,7)),[reason,setReason]=useState('');
  const [source,setSource]=useState(''),[name,setName]=useState(''),[start,setStart]=useState(''),[end,setEnd]=useState('');
  const pilihan=useMemo(()=>{const q=cariJurnal.trim().toLowerCase();const cocok=posted.filter(d=>d.id===source||!q||`${d.je_number} ${d.description??''}`.toLowerCase().includes(q));return cocok.sort((a,b)=>Number(b.id===source)-Number(a.id===source)).slice(0,PILIHAN_MAKS);},[posted,cariJurnal,source]);
  const [policyType,setPolicyType]=useState('*');
  const [policies,setPolicies]=useState<{source_type:string;required:boolean}[]>([]);
  const [policyLoading,setPolicyLoading]=useState(true);
  useEffect(()=>{setPolicies([]);setPolicyLoading(true);if(!activeClientId)return;const c=new AbortController();advanced<typeof policies>('/evidence-policy'+companyQuery(activeClientId),'GET',undefined,c.signal).then(v=>{if(!c.signal.aborted)setPolicies(v)}).catch(e=>{if(!c.signal.aborted)toast.error(e instanceof Error?e.message:'Evidence policy unavailable')}).finally(()=>{if(!c.signal.aborted)setPolicyLoading(false)});return()=>c.abort()},[activeClientId]);
  const [busy,setBusy]=useState(false),[loading,setLoading]=useState(true),[error,setError]=useState('');
  const load=useCallback(async()=>{
    if(!activeClientId)return;
    setLoading(true);setError('');
    try{
      const q='?management_client_id='+encodeURIComponent(activeClientId);
      const [m,s,a]=await Promise.all([jeControl<JeMonth[]>('/months'+q),jeControl<JeSchedule[]>('/schedules'+q),jeControl<typeof audit>('/audit'+q)]);
      setMonths(m);setSchedules(s);setAudit(a);
    }catch(e){setError(e instanceof Error?e.message:'Unable to load controls.');}finally{setLoading(false);}
  },[activeClientId]);
  useEffect(()=>{setMonths([]);setSchedules([]);setAudit([]);setSource('');void load();},[load]);
  async function changeMonth(locked:boolean){
    if(!activeClientId||!month||reason.trim().length<3)return;
    if(!window.confirm((locked?'Lock ':'Reopen ')+month+'?'))return;
    await action(async()=>{await jeControl('/months','POST',{management_client_id:activeClientId,month:month+'-01',locked,reason:reason.trim()});setReason('');},locked?'Month locked.':'Month reopened.');
  }
  async function action(fn:()=>Promise<void>,message:string){
    setBusy(true);try{await fn();toast.success(message);await load();notifyJeChanged();}catch(e){toast.error(e instanceof Error?e.message:'Action failed.');}finally{setBusy(false);}
  }
  if(!activeClientId)return <p className="text-sm text-neutral-500">Select a company first.</p>;
  return <div className="space-y-4 text-neutral-900">
    <div className="flex items-center justify-between"><div><h2 data-zafeb-type="section-heading" className="text-lg font-semibold">Journal automation & controls</h2><p data-zafeb-type="section-description" className="text-sm text-neutral-500">Monthly schedules, closing periods and approval policy for the selected company.</p></div><button className={btn} onClick={()=>void load()} disabled={loading}><RefreshCw size={14} className="inline mr-1"/>Refresh</button></div>
    {error&&<div className="rounded border border-red-200 bg-red-50 p-3 text-sm text-red-700">{error}</div>}
    <div className="grid gap-4 xl:grid-cols-2">
      <section className="rounded-xl border border-neutral-300 bg-white p-4 space-y-3">
        <h3 data-zafeb-type="card-title" className="flex items-center gap-2 font-semibold"><LockKeyhole size={17}/> Monthly period lock</h3>
        <p className="text-xs text-neutral-500">Protect posted transactions after tax reporting. Annual closing still applies. Only Partner/Admin can lock or reopen a month.</p>
        {level>=5&&<div className="space-y-2"><label className="block text-xs font-medium">Month<input type="month" value={month} onChange={e=>setMonth(e.target.value)} className={ctrl}/></label><label className="block text-xs font-medium">Reason<input value={reason} onChange={e=>setReason(e.target.value)} placeholder="e.g. VAT return filed" className={ctrl}/></label><div className="flex gap-2"><button className="rounded bg-primary px-3 py-2 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-50" disabled={busy||!month||reason.trim().length<3} onClick={()=>void changeMonth(true)}>Lock month</button><button className={btn} disabled={busy||!month||reason.trim().length<3} onClick={()=>void changeMonth(false)}>Reopen month</button></div></div>}
        <div className="max-h-56 overflow-auto"><table className="w-full text-xs"><thead className="bg-neutral-100"><tr><th className="p-2 text-left">Month</th><th className="p-2 text-left">Status</th><th className="p-2 text-left">Reason</th></tr></thead><tbody>{months.map(m=><tr key={m.month} className="border-b"><td className="p-2">{m.month.slice(0,7)}</td><td className="p-2"><span className={m.locked?'text-red-700 font-semibold':'text-green-700'}>{m.locked?'Locked':'Open'}</span></td><td className="p-2 break-words">{m.reason}</td></tr>)}</tbody></table>{!months.length&&<p className="p-3 text-xs text-neutral-500">{loading?'Loading…':'No monthly locks recorded.'}</p>}</div>
      </section>
      <section className="rounded-xl border border-neutral-300 bg-white p-4 space-y-3">
        <h3 data-zafeb-type="card-title" className="flex items-center gap-2 font-semibold"><CalendarClock size={17}/> Recurring journal</h3>
        <p className="text-xs text-neutral-500">Reuse a posted journal monthly, e.g. rent, manual depreciation or prepaid amortization. Each occurrence creates a draft for normal review and posting.</p>
        {level>=3?<form className="space-y-2" onSubmit={e=>{e.preventDefault();void action(async()=>{await jeControl('/recurring','POST',{draft_id:source,name,start,end});setName('');setSource('');},'Recurring schedule saved.');}}>
          {posted.length>PILIHAN_MAKS&&<label className="block text-xs font-medium">Find reference journal<input value={cariJurnal} onChange={e=>setCariJurnal(e.target.value)} placeholder="JE number or description" className={ctrl}/><span className="mt-1 block font-normal text-neutral-500">{posted.length.toLocaleString('id-ID')} posted journals. The list below shows up to {PILIHAN_MAKS}.</span></label>}
          <label className="block text-xs font-medium">Reference journal<ZafebSelect required value={source} onChange={e=>setSource(e.target.value)} className={ctrl}><option value="">Choose a posted journal</option>{pilihan.map(d=><option key={d.id} value={d.id}>{d.je_number} · {d.description??''}</option>)}</ZafebSelect></label>
          <label className="block text-xs font-medium">Schedule name<input required className={ctrl} value={name} onChange={e=>setName(e.target.value)} placeholder="Monthly rent"/></label>
          <div className="grid grid-cols-2 gap-2"><label className="text-xs font-medium">First occurrence<input required type="date" value={start} onChange={e=>setStart(e.target.value)} className={ctrl}/></label><label className="text-xs font-medium">End date (inclusive)<input required type="date" min={start} value={end} onChange={e=>setEnd(e.target.value)} className={ctrl}/></label></div>
          <button disabled={busy} className="rounded bg-blue-600 px-3 py-2 text-sm font-semibold text-white disabled:opacity-50">Create monthly schedule</button>
        </form>:<p className="text-xs text-neutral-500">Supervisor access required to create schedules.</p>}
      </section>
    </div>
    <section className="rounded-xl border border-neutral-300 bg-white p-4">
      <h3 data-zafeb-type="card-title" className="mb-2 font-semibold">Automation schedule</h3>
      <div className="overflow-x-auto"><table className="w-full text-xs"><thead className="bg-neutral-100"><tr>{['Schedule','Type','Source journal','Next date','End date','Status','Action'].map(h=><th key={h} className="p-2 text-left whitespace-nowrap">{h}</th>)}</tr></thead><tbody>{schedules.map(s=><tr key={s.id} className="border-b"><td className="p-2 font-medium">{s.name}</td><td className="p-2 capitalize">{s.kind}</td><td className="p-2">{s.source}</td><td className="p-2">{s.next_date>s.end_date?'—':s.next_date}</td><td className="p-2">{s.end_date}</td><td className="p-2">{s.error?<span className="text-red-700">{s.error}</span>:s.next_date>s.end_date?'Completed':s.enabled?'Active':'Paused'}</td><td className="p-2">{level>=4&&s.kind==='recurring'&&s.next_date<=s.end_date&&<button className={btn} disabled={busy} onClick={()=>void action(async()=>{await jeControl('/schedules/'+s.id,'PUT',{enabled:!s.enabled});},'Schedule updated.')}>{s.enabled?'Pause':'Resume'}</button>}</td></tr>)}</tbody></table>{!schedules.length&&<p className="p-3 text-xs text-neutral-500">{loading?'Loading…':'No schedules yet.'}</p>}</div>
      <p className="mt-3 text-xs text-neutral-500">Scheduled processing runs on the server every minute (Bali time). Locked periods stop processing and the scheduler retries automatically after reopening.</p>
    </section>
    <section className="rounded-xl border border-neutral-300 bg-white p-4"><h3 data-zafeb-type="card-title" className="mb-2 font-semibold">Control history</h3><div className="max-h-52 overflow-auto"><table className="w-full text-xs"><thead className="bg-neutral-100"><tr><th className="p-2 text-left">Date</th><th className="p-2 text-left">Action</th><th className="p-2 text-left">Details</th></tr></thead><tbody>{audit.map(a=><tr key={a.id} className="border-b"><td className="p-2">{a.created_at?.slice(0,10)}</td><td className="p-2">{a.action}</td><td className="p-2">{a.detail}</td></tr>)}</tbody></table>{!audit.length&&<p className="p-2 text-xs text-neutral-500">No control changes recorded.</p>}</div></section>
    <section className="rounded-xl border border-neutral-300 bg-white p-4 space-y-3"><h3 data-zafeb-type="card-title" className="font-semibold">Required journal evidence</h3><p className="text-xs text-neutral-500">Block manual posting without at least one attachment. Rules are additive: a required all-sources rule applies even if a specific rule is off. System reversals are exempt.</p>
    {level>=5&&<div className="flex flex-wrap gap-2 items-center"><ZafebSelect className="rounded border px-3 py-2 text-sm" value={policyType} onChange={e=>setPolicyType(e.target.value)}>{['*','Manual','Sales','Purchase','Expense','Cash','Bank','Payroll','Inventory','Fixed Assets','Tax','Adjustment:Accrual'].map(v=><option key={v} value={v}>{v==='*'?'All source types':v}</option>)}</ZafebSelect><button className={btn} disabled={busy||policyLoading} onClick={()=>void action(async()=>{await advanced('/evidence-policy','PUT',{management_client_id:activeClientId,source_type:policyType,required:true});setPolicies(await advanced<typeof policies>('/evidence-policy'+companyQuery(activeClientId)));},'Evidence required')}>Require evidence</button><button className={btn} disabled={busy||policyLoading} onClick={()=>void action(async()=>{await advanced('/evidence-policy','PUT',{management_client_id:activeClientId,source_type:policyType,required:false});setPolicies(await advanced<typeof policies>('/evidence-policy'+companyQuery(activeClientId)));},'Rule disabled')}>Disable rule</button></div>}
    <div className="flex flex-wrap gap-2">{policies.map(p=><span key={p.source_type} className="rounded border px-2 py-1 text-xs">{p.source_type==='*'?'All sources':p.source_type}: <strong>{p.required?'Required':'Off'}</strong></span>)}{!policies.length&&<p className="text-xs text-neutral-500">{policyLoading?'Loading…':'No mandatory evidence rules configured.'}</p>}</div></section>
    <section className="rounded-xl border border-neutral-300 bg-white p-4"><h3 data-zafeb-type="card-title" className="flex items-center gap-2 font-semibold"><ShieldCheck size={17}/> Approval & pre-post review</h3><p className="mt-2 text-sm text-neutral-600">Posting checks duplicate references and matching amounts/accounts, unusual historical amounts, and accounts rarely used for the journal type. Warnings require explicit confirmation before posting.</p><JournalApprovalSetting/></section>
  </div>;
}
