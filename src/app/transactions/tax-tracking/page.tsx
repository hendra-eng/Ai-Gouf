'use client';
import { AlertTriangle, CreditCard, FileWarning, Flag, ReceiptText } from 'lucide-react';
import {useEffect,useMemo,useState} from 'react';
import Link from 'next/link';
import {useActiveClient} from '@/lib/activeClient';
import type {TxRecord} from '@/lib/advancedTransactions';
import {Alert,Empty,Field,Pager,SourceLinks,Status,Table,button,primary,input,panel,tr,td,load,post,params,msg,money,fmt,pretty,monthNow,download,type Options} from '../components/OperationsUI';
import SimpleKpiCard, { kpiGridClass } from '@/components/shared/SimpleKpiCard';

type Metrics={entries:number;flagged:number;payment_flags:number;filing_flags:number;open_exceptions:number;source_gaps:number};
type TaxSummary={ledger:string;dpp:string;entries:number;flagged:number;recorded_paid:string;pending:string};
type Review={id:string;fingerprint:string;summary:Metrics;note:string;actor_id:string;actor_name:string;created_at:string;current:boolean};
type Row={id:string;[k:string]:unknown;flags?:string[];source?:TxRecord|null};
type Section='ledger'|'payments'|'filings'|'exceptions'|'gaps';
type Data={month:string;metrics:Metrics;summary:Record<string,TaxSummary>;ledger:Row[];payments:Row[];filings:Row[];exceptions:Row[];gaps:Row[];fingerprint:string;reviews:Review[]};
const sections:Record<Section,{label:string;columns:[string,string][]}> = {
 ledger:{label:'Tax ledger',columns:[['entry_date','Entry date'],['tax_type','Tax type'],['source_document','Source document'],['party_name','Party'],['dpp','DPP'],['tax_amount','Tax'],['tax_document_no','Tax document'],['flags','Review flags'],['source','Actions']]},
 payments:{label:'Setoran',columns:[['payment_no','Payment'],['payment_date','Date'],['tax_type','Tax type'],['amount','Amount'],['billing_code','Billing'],['ntpn','NTPN'],['effective_status','Effective status'],['flags','Review flags'],['source','Actions']]},
 filings:{label:'SPT filings',columns:[['return_type','Return'],['tax_period','Tax period'],['due_date','Recorded due date'],['filed_date','Filed date'],['status','Status'],['receipt_no','Receipt'],['amount','Amount'],['flags','Review flags']]},
 exceptions:{label:'Native exceptions',columns:[['exception_no','Exception'],['tax_type','Tax type'],['source_document','Source'],['severity','Severity'],['potential_tax','Potential tax'],['reason','Finding'],['assigned_to','PIC'],['status','Status'],['exception_action','Actions']]},
 gaps:{label:'Invoice ↔ ledger gaps',columns:[['day','Date'],['module','Module'],['number','Document'],['party','Party'],['tax_type','Tax type'],['header_amount','Invoice tax'],['ledger_amount','Tax ledger'],['difference','Difference'],['gap_action','Actions']]}
};
const amounts=new Set(['dpp','tax_amount','amount','potential_tax','header_amount','ledger_amount','difference']);
export default function TaxTracking(){
 const {activeClientId,activeClientName}=useActiveClient(),cid=activeClientId||'';
 const [options,setOptions]=useState<Options|null>(null),[month,setMonth]=useState(monthNow),[data,setData]=useState<Data|null>(null),[error,setError]=useState(''),[notice,setNotice]=useState(''),[busy,setBusy]=useState(false),[refresh,setRefresh]=useState(0);
 const [section,setSection]=useState<Section>('ledger'),[query,setQuery]=useState(''),[flagged,setFlagged]=useState(false),[page,setPage]=useState(1),[note,setNote]=useState('');
 useEffect(()=>{const q=new URLSearchParams(window.location.search),m=q.get('month');if(m&&/^\d{4}-(0[1-9]|1[0-2])$/.test(m))setMonth(m);if(q.get('source'))setQuery(q.get('source')||'')},[]);
 useEffect(()=>{if(!cid)return;const c=new AbortController();load<Options>('/options'+params(cid),c.signal).then(v=>{if(!c.signal.aborted)setOptions(v)}).catch(e=>{if(!c.signal.aborted)setError(msg(e))});return()=>c.abort()},[cid]);
 useEffect(()=>{if(!cid||!options)return;const c=new AbortController();setData(null);setPage(1);setNote('');load<Data>('/tax'+params(cid,{month}),c.signal).then(v=>{if(!c.signal.aborted)setData(v)}).catch(e=>{if(!c.signal.aborted)setError(msg(e))});return()=>c.abort()},[cid,options,month,refresh]);
 const run=async(fn:()=>Promise<void>)=>{setError('');setNotice('');setBusy(true);try{await fn()}catch(e){setError(msg(e))}finally{setBusy(false)}};
 const filtered=useMemo(()=>{const rows=data?.[section]||[];return rows.filter(r=>(!flagged||(section==='exceptions'?!['resolved','dismissed'].includes(String(r.status)):section==='gaps'||!!r.flags?.length))&&(!query||JSON.stringify(r).toLowerCase().includes(query.toLowerCase())))},[data,section,flagged,query]);
 const metrics=data?.metrics;
 const choose=(s:Section,only=false)=>{setSection(s);setFlagged(only);setPage(1);setQuery('')};
 function renderCell(r:Row,k:string){
  if(k==='flags')return r.flags?.length?<div className="flex flex-wrap gap-1">{r.flags.map(f=><Status key={f} tone="amber">{pretty(f)}</Status>)}</div>:<span className="text-neutral-400">—</span>;
  if(k==='source')return r.source?<SourceLinks module={r.source.module} id={r.source.id} kind="evidence"/>:null;
  if(k==='gap_action')return <SourceLinks module={String(r.module)} id={r.id} kind="correction"/>;
  if(k==='exception_action'){const l=data?.ledger.find(x=>x.id===r.ledger_id);return l?.source?<SourceLinks module={l.source.module} id={l.source.id} kind="review"/>:<Link href="/tax-compliance" className="text-blue-700 hover:underline">Tax Compliance</Link>}
  if(amounts.has(k))return money(r[k]);
  return fmt(r[k]);
 }
 if(!cid)return <main className="p-6">Select an active company.</main>;
 return <main className="max-w-screen-2xl mx-auto p-4 lg:p-6 space-y-5 text-neutral-900">
 <header data-zafeb-header="true" className="flex flex-wrap justify-between items-start gap-3"><div><h1 data-zafeb-type="page-title" className="text-2xl font-semibold">Unified Tax Tracking</h1><p data-zafeb-type="page-description" className="text-sm text-neutral-500">{activeClientName} · Review recorded tax data and transaction provenance</p></div><div className="flex gap-2 flex-wrap"><input aria-label="Tax month" type="month" className={input+' !w-auto'} value={month} onChange={e=>{if(e.target.value){setError('');setMonth(e.target.value)}}}/><button className={button} disabled={busy} onClick={()=>{setError('');setRefresh(n=>n+1)}}>Refresh</button><Link href={"/tax-compliance?from="+month+"&to="+month} className={primary}>Native Tax Compliance</Link></div></header>
 <Alert error={error} notice={notice}/>
 <p className="rounded-lg border border-blue-200 bg-blue-50 text-blue-900 p-3 text-xs">This dossier uses existing tax ledger, payments and filings. It does not sync, calculate statutory liabilities, file SPT or create journals. Data availability is not proof of compliance; synchronize and correct tax records in the native Tax Compliance module. Missing or repeated document numbers and differences are review candidates, including legitimate tax-period shifts.</p>
 <div className={kpiGridClass(5)}>{([{label:'Tax entries',icon:ReceiptText,value:metrics?.entries,s:'ledger',only:false},{label:'Ledger flags',icon:Flag,value:metrics?.flagged,s:'ledger',only:true},{label:'Payment flags',icon:CreditCard,value:metrics?.payment_flags,s:'payments',only:true},{label:'Filing flags',icon:FileWarning,value:metrics?.filing_flags,s:'filings',only:true},{label:'Invoice tax gaps',icon:AlertTriangle,value:metrics?.source_gaps,s:'gaps',only:false}] as {label:string;value:number|undefined;s:Section;only:boolean;icon:React.ElementType}[]).map(k=><SimpleKpiCard key={k.label} label={k.label} value={k.value??'—'} icon={k.icon} danger={k.label!=='Tax entries'&&Number(k.value||0)>0} onClick={()=>choose(k.s,k.only)}/>)}</div>
 {!data&&!error&&<Empty text="Loading tax period dossier…"/>}
 {data&&<>
 <section className={panel}><h2 data-zafeb-type="section-heading" className="font-semibold">Recorded values by tax type · IDR</h2><Table heads={['Tax type','Ledger amount','Recorded DPP','Entries / flagged','Payments recorded paid','Pending payments']}>{Object.entries(data.summary).sort(([a],[b])=>a.localeCompare(b)).map(([k,v])=><tr key={k} className={tr}><td className={td}><strong>{pretty(k)}</strong></td><td className={td}>{money(v.ledger)}</td><td className={td}>{money(v.dpp)}</td><td className={td}>{v.entries} / {v.flagged}</td><td className={td}>{money(v.recorded_paid)}</td><td className={td}>{money(v.pending)}</td></tr>)}</Table>{!Object.keys(data.summary).length&&<Empty text="No recorded tax ledger or payment data for this month."/>}<p className="text-xs text-neutral-500">Different tax types and payment categories are shown separately; these values are not automatically netted into a tax payable calculation.</p></section>
 <section className={panel}><div className="flex flex-wrap gap-2">{(Object.keys(sections) as Section[]).map(s=><button key={s} className={section===s?primary:button} onClick={()=>choose(s)}>{sections[s].label} ({data[s].length})</button>)}</div>
 <div className="flex flex-wrap gap-3 items-end"><Field label="Search current section"><input className={input} value={query} onChange={e=>{setQuery(e.target.value);setPage(1)}} placeholder="Reference, tax type, party…"/></Field><label className="text-xs flex gap-2 items-center py-2"><input type="checkbox" checked={flagged} onChange={e=>{setFlagged(e.target.checked);setPage(1)}}/> Flagged / open only</label><button className={button} disabled={busy} onClick={()=>void run(()=>download('/tax/export.csv'+params(cid,{month,section}),month+'-'+section+'.csv'))}>Export full section CSV</button><span className="text-xs text-neutral-500">Open exceptions: {data.metrics.open_exceptions}</span></div>
 <Table heads={sections[section].columns.map(([,l])=>l)}>{filtered.slice((page-1)*30,page*30).map((r,i)=><tr key={r.id+':'+i} className={tr}>{sections[section].columns.map(([k])=><td key={k} className={td+' max-w-[260px] break-words'}>{renderCell(r,k)}</td>)}</tr>)}</Table>{!filtered.length&&<Empty text="No matching records."/>}<Pager page={page} total={filtered.length} setPage={setPage}/></section>
 <section className={panel}><h2 data-zafeb-type="section-heading" className="font-semibold">Period review checkpoint</h2><p data-zafeb-type="section-description" className="text-sm text-neutral-600">Record the manager’s review of this exact data snapshot. A checkpoint does not certify tax compliance, lock the period, or mark the return filed. Refresh after amendments; old snapshots remain visible.</p>
 {options&&options.actor.level>=4&&<form className="space-y-2" onSubmit={e=>{e.preventDefault();void run(async()=>{await post('/tax/review',{management_client_id:cid,month,expected_fingerprint:data.fingerprint,note});setNotice('Review checkpoint recorded. No native tax or accounting status changed.');setRefresh(n=>n+1)})}}><Field label="Review result, unresolved differences and follow-up"><textarea className={input} minLength={10} maxLength={2000} required value={note} onChange={e=>setNote(e.target.value)}/></Field><button type="submit" className={primary} disabled={busy}>Record review checkpoint</button></form>}
 {data.reviews.map(r=><div className="border rounded-lg p-3 text-sm" key={r.id}><div className="flex flex-wrap items-center gap-2"><Status tone={r.current?'green':'amber'}>{r.current?'Current snapshot':'Data changed since review'}</Status><span className="text-xs">{r.created_at} · Reviewer {r.actor_name||r.actor_id}</span></div><p className="mt-2 whitespace-pre-wrap">{r.note}</p><p className="text-xs text-neutral-500">{r.summary.flagged} ledger flags, {r.summary.source_gaps} gaps, {r.summary.open_exceptions} open exceptions at review</p></div>)}{!data.reviews.length&&<Empty text="No review checkpoint recorded."/>}</section>
 </>}</main>
}
