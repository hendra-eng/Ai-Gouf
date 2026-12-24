'use client';
import {useEffect,useState} from 'react';
import Link from 'next/link';
import {ArrowRight, RefreshCw, ShieldCheck, AlertTriangle, Clock, CheckCircle} from 'lucide-react';
import {useActiveClient} from '@/lib/activeClient';
import {transactionModules} from './components/TransactionNavigation';
import SimpleKpiCard, { kpiGridClass } from '@/components/shared/SimpleKpiCard';
type ModuleSummary={key:string;total:number;review:number;ready:number;issues:number;posted:number;terminal:number;other:number;undated:number;statuses:Record<string,number>};
type Summary={month:string;modules:ModuleSummary[];unmatched:number;legacy_other:number;monthly_locked:boolean};
export default function TransactionCenter(){
 const {activeClientId,activeClientName}=useActiveClient();
 const [month,setMonth]=useState(()=>{const d=new Date();return d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')});
 const [data,setData]=useState<Summary|null>(null);
 const [error,setError]=useState('');const [loading,setLoading]=useState(false);const [refresh,setRefresh]=useState(0);
 useEffect(()=>{setData(null);setError('');if(!activeClientId){setLoading(false);return;}const c=new AbortController();setLoading(true);
 fetch((process.env.NEXT_PUBLIC_API_BASE_URL||'')+'/api/v1/transactions/workspace/summary?'+new URLSearchParams({management_client_id:activeClientId,month}),{signal:c.signal,cache:'no-store',credentials:'include'}).then(async r=>{const j=await r.json();if(!r.ok||j.status!=='success')throw new Error(j.message||j.detail||'Unable to load transaction summary');if(!c.signal.aborted)setData(j.data)}).catch(e=>{if(!c.signal.aborted)setError(e.message)}).finally(()=>{if(!c.signal.aborted)setLoading(false)});return()=>c.abort()},[activeClientId,month,refresh]);
 const total=(k:'review'|'ready'|'issues'|'posted'|'terminal'|'undated'|'other')=>data?.modules.reduce((s,m)=>s+m[k],0);
 const cards=[{label:'Awaiting review',value:total('review'),icon:Clock},{label:'Ready to post',value:total('ready'),icon:ShieldCheck},{label:'Needs attention',value:total('issues'),icon:AlertTriangle},{label:'Posted / paid',value:total('posted'),icon:CheckCircle}];
 return <div className="max-w-screen-2xl mx-auto p-4 lg:p-6 space-y-5 text-neutral-900">
 <div data-zafeb-header="true" className="flex flex-wrap justify-between items-start gap-4"><div><h1 data-zafeb-type="page-title" className="text-2xl font-semibold tracking-tight">Transaction Center</h1><p data-zafeb-type="page-description" className="text-sm text-neutral-500 mt-1">{activeClientName||'Select a company'} · Review, post and reconcile transactions</p></div>
 <div className="flex gap-2 flex-wrap"><input aria-label="Reporting month" type="month" value={month} onChange={e=>{if(e.target.value)setMonth(e.target.value)}} className="rounded-lg border px-3 py-2 text-sm"/><button onClick={()=>setRefresh(n=>n+1)} className="border rounded-lg px-3 py-2" aria-label="Refresh summary"><RefreshCw size={16}/></button></div></div>
 {error&&<p role="alert" className="rounded-lg bg-red-50 border border-red-200 p-3 text-sm text-red-800">{error}</p>}
 {loading&&<p className="text-sm text-neutral-500">Loading company transactions…</p>}
 <div className={kpiGridClass(4)}>{cards.map(c=><SimpleKpiCard key={c.label} label={c.label} value={c.value??'—'} icon={c.icon}/>)}</div>
 <div className="grid grid-cols-1 xl:grid-cols-5 md:grid-cols-2 gap-3">{transactionModules.map(m=>{const stat=data?.modules.find(x=>x.key===m.key);return <section key={m.key} className="bg-white border border-neutral-200 rounded-xl p-4 flex flex-col gap-3"><div className="flex items-center gap-2"><m.icon size={20}/><Link href={m.href} className="font-semibold hover:underline">{m.label}</Link></div><p className="text-xs text-neutral-500 min-h-8">{m.description}</p><dl className="text-xs space-y-2">{(['review','ready','issues','posted','terminal'] as const).map(k=><div key={k} className="flex justify-between"><dt className="capitalize">{k==='terminal'?'Cancelled / void / reversed':k}</dt><dd className="font-semibold tabular-nums">{stat?.[k]??'—'}</dd></div>)}</dl><Link className="mt-auto flex justify-between bg-neutral-100 hover:bg-neutral-200 rounded-lg px-3 py-2 text-xs font-semibold" href={m.review}>Review queue <ArrowRight size={14}/></Link><Link href={m.entry} className="text-xs text-blue-700 font-medium hover:underline">{m.entryLabel}</Link></section>})}</div>
 <section className="border rounded-xl bg-white p-4 space-y-3"><h2 data-zafeb-type="section-heading" className="font-semibold">Month-end checklist · {month}</h2>
 <Link href="/transactions/intelligence" className="text-xs font-semibold text-blue-700 hover:underline">Open live V7 closing readiness checks →</Link><p className="text-xs text-neutral-500">Counts are based on transaction dates. Closing still requires ledger, tax and account reconciliation checks. Review links open the module, not a pre-filtered month.</p>
 {[{label:'Review unapproved transactions',count:total('review')},{label:'Post approved transactions',count:total('ready')},{label:'Resolve transaction exceptions',count:total('issues')},{label:'Check unmatched bank movements',count:data?.unmatched,href:'/transactions/bank-cash/reconciliation'},{label:'Check undated transactions (all periods)',count:total('undated')},{label:'Check other / unclassified statuses',count:total('other')},{label:'Review legacy Other journals (included in JE)',count:data?.legacy_other,href:'/transactions/journal-entry/transactions'}].map(x=><div key={x.label} className="flex justify-between items-center border-t pt-2 text-sm"><span>{x.href?<Link href={x.href} className="hover:underline">{x.label}</Link>:x.label}</span><span className={x.count===0?'text-teal-700 font-semibold':'text-amber-700 font-semibold'}>{x.count===undefined?'—':x.count===0?'Clear':x.count}</span></div>)}
 <div className="flex justify-between items-center border-t pt-3 text-sm"><span>Monthly period lock: <strong>{data?(data.monthly_locked?'Locked':'Open'):'—'}</strong></span><Link href="/transactions/journal-entry/controls" className="text-blue-700 font-semibold hover:underline">Manage period lock</Link></div></section>
 </div>
}
