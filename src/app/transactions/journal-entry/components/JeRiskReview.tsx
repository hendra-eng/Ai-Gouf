'use client';
import {useState} from 'react';
import {ShieldAlert} from 'lucide-react';
import {jeControl} from '@/lib/jeControls';
import {useAuth} from '@/lib/auth';
import {jeRoleLevel} from '@/lib/journalEntryStore';

export default function JeRiskReview({id}:{id:string}){
  const {user}=useAuth();const [warnings,setWarnings]=useState<string[]|null>(null);
  const [busy,setBusy]=useState(false),[error,setError]=useState('');
  if(jeRoleLevel(user?.role)<3)return null;
  async function check(){
    setBusy(true);setError('');setWarnings(null);
    try {const r=await jeControl<{id:string;warnings:string[]}[]>('/check','POST',{draft_ids:[id]});setWarnings(r[0]?.warnings??[]);}
    catch(e){setError(e instanceof Error?e.message:'Check failed.');}finally{setBusy(false);}
  }
  return <section className="rounded-lg border border-neutral-200 bg-white p-3 text-xs">
    <div className="flex items-center justify-between gap-3"><h4 data-zafeb-type="subsection-title" className="flex items-center gap-2 font-semibold"><ShieldAlert size={15}/> Pre-post anomaly review</h4><button className="rounded border px-3 py-1.5 font-semibold hover:bg-neutral-100 disabled:opacity-50" disabled={busy} onClick={()=>void check()}>{busy?'Checking…':'Run check'}</button></div>
    {error&&<p className="mt-2 text-red-700">{error}</p>}
    {warnings?.length ? <ul className="mt-2 space-y-1 rounded border border-amber-200 bg-amber-50 p-2 text-amber-900">{warnings.map(w=><li key={w}>{w}</li>)}</ul> : warnings && <p className="mt-2 text-green-700">No anomalies found by current checks. This does not guarantee that the journal is correct.</p>}
  </section>;
}
