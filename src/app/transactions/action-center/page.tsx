'use client';
import ZafebSelect from '@/components/shared/ZafebSelect';
import {useEffect,useState} from 'react';
import Link from 'next/link';
import {useActiveClient} from '@/lib/activeClient';
import {useActivePeriod} from '@/lib/activePeriod';
import {advanced} from '@/lib/advancedTransactions';
import {Alert,Empty,Field,Pager,SourceLinks,Status,Table,button,primary,input,panel,tr,td,params,msg,pretty,moduleLabels,type Actor} from '../components/OperationsUI';

const definitions=[
 {key:'issues',label:'Exceptions & unknown status',family:'documents',basis:'Current · through today',tone:'red',hint:'Investigate rejected, error or unrecognized source status.'},
 {key:'aging',label:'Aged / undated documents',family:'documents',basis:'Current · 31+ days or undated',tone:'amber',hint:'Follow up unresolved older documents, or check missing business dates.'},
 {key:'review',label:'Awaiting review',family:'documents',basis:'Current · through today',tone:'amber',hint:'Review source documents; native approval remains separate.'},
 {key:'ready',label:'Ready for posting',family:'documents',basis:'Current · through today',tone:'blue',hint:'Check native posting controls before posting in the original module.'},
 {key:'missing_evidence',label:'Missing supporting evidence',family:'documents',basis:'Selected period · non-terminal',tone:'red',hint:'Collect and register missing required V9 categories.'},
 {key:'awaiting_evidence',label:'Evidence awaiting review',family:'documents',basis:'Selected period · non-terminal',tone:'amber',hint:'Request independent V9 evidence review; do not verify your own evidence.'},
 {key:'bank_unmatched',label:'Unmatched bank feed',family:'bank',basis:'Company-wide · through today',tone:'amber',hint:'Compare statement and source, then use native bank reconciliation.'},
 {key:'bank_invalid',label:'Matched without posted target',family:'bank',basis:'Company-wide · selected period',tone:'red',hint:'Investigate missing, deleted, or unposted cash/bank transaction.'},
 {key:'bank_low',label:'Low-confidence bank rows',family:'bank',basis:'Company-wide · selected period',tone:'amber',hint:'Manually review low-confidence statement extraction.'},
 {key:'my_tasks',label:'My active tasks',family:'tasks',basis:'Current · assigned to me',tone:'blue',hint:'Continue your assigned work in the V10 Task Hub.'},
 {key:'overdue',label:'Overdue tasks',family:'tasks',basis:'Current · due before today',tone:'red',hint:'Review assigned work that has passed the due date.'},
 {key:'due_today',label:'Due today',family:'tasks',basis:'Current · due today',tone:'amber',hint:'Complete or coordinate tasks due today.'},
 {key:'unassigned',label:'Unassigned tasks',family:'tasks',basis:'Current · no PIC',tone:'amber',hint:'Claim or allocate existing tasks in Task Hub.'},
 {key:'blocked',label:'Blocked tasks',family:'tasks',basis:'Current · blocked',tone:'red',hint:'Investigate blockers in Task Hub.'},
 {key:'task_review',label:'Tasks ready for review',family:'tasks',basis:'Current · submitted for review',tone:'blue',hint:'Independent task review follows V10 permissions.'},
] as const;
type Queue=typeof definitions[number]['key'];
type Module='all'|Exclude<keyof typeof moduleLabels,'bank-feed'>;
type Filter={queue:Queue;module:Module;mode:'header'|'month'|'last30'|'custom';start:string;end:string;only_new:boolean;q:string};
type Row={id:string;module:Exclude<Module,'all'>|'bank-feed';resource_id?:string;number:string|null;day:string|null;party?:string;description?:string;status:string;amount?:string;currency?:string;confidence?:string;task_id?:string|null;kind?:string;priority?:string;due_date?:string;assignee_name?:string};
type Summary={actor:Actor;counts:Record<Queue,number>;today:string;start:string;end:string};
type Listing={rows:Row[];total:number;page:number;queue:Queue;task_kind:string|null;start:string;end:string;today:string};
type View={id:string;name:string;payload:Omit<Filter,'start'|'end'>&{start:string|null;end:string|null}};
type Member={id:string;name:string};
const now=()=>{const d=new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Makassar',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date());return ['year','month','day'].map(k=>d.find(x=>x.type===k)?.value||'').join('-')};
const defaults=():Filter=>({queue:'my_tasks',module:'all',mode:'header',start:now().slice(0,7)+'-01',end:now(),only_new:false,q:''});
const api=<T,>(path:string,method='GET',body?:unknown,signal?:AbortSignal)=>advanced<T>('/action-center'+path,method,body,signal);
const payload=(f:Filter):Record<string,string>=>({queue:f.queue,module:f.module,mode:f.mode,only_new:String(f.only_new),q:f.q,...(f.mode==='custom'||f.mode==='header'?{start:f.start,end:f.end}:{})});
const periodParams=(f:Filter):Record<string,string>=>({module:f.module,mode:f.mode,...(f.mode==='custom'||f.mode==='header'?{start:f.start,end:f.end}:{})});
// Periode header dibatasi sesuai aturan backend: tidak boleh ke masa depan dan maksimal 366 hari.
const headerRange=(p:{start:string;end:string})=>{const today=now(),end=p.end>today?today:p.end,d=new Date(end+'T00:00:00Z');d.setUTCDate(d.getUTCDate()-365);const min=d.toISOString().slice(0,10);return {start:p.start<min?min:p.start,end,future:p.start>today,shortened:p.start<min}};
const exact=(v:unknown)=>v==null?'—':String(v).replace(/^-?\d+(?:\.\d+)?$/,s=>{const [a,b]=s.split('.');return a.replace(/\B(?=(\d{3})+(?!\d))/g,'.')+(b?','+b:'')});
const sourceLabel=(m:Row['module'])=>moduleLabels[m]||m;
const sourceKey=(r:Row)=>r.module+':'+r.id;

export default function ActionCenter(){
 const {activeClientId,activeClientName}=useActiveClient(),cid=activeClientId||'';
 const [form,setForm]=useState<Filter>(defaults),[applied,setApplied]=useState<Filter>(defaults),[page,setPage]=useState(1),[refresh,setRefresh]=useState(0);
 const [summary,setSummary]=useState<Summary|null>(null),[listing,setListing]=useState<Listing|null>(null),[views,setViews]=useState<View[]>([]),[viewName,setViewName]=useState('');
 const [summaryError,setSummaryError]=useState(''),[queueError,setQueueError]=useState(''),[error,setError]=useState(''),[notice,setNotice]=useState(''),[busy,setBusy]=useState(false);
 const [selected,setSelected]=useState<string[]>([]),[members,setMembers]=useState<Member[]>([]),[membersReady,setMembersReady]=useState(false),[assignee,setAssignee]=useState(''),[priority,setPriority]=useState('normal'),[due,setDue]=useState(''),[note,setNote]=useState('');
 const {period}=useActivePeriod(),header=headerRange(period);
 const resolve=(f:Filter):Filter=>f.mode==='header'?{...f,start:header.start,end:header.end}:f;
 const blocked=applied.mode==='header'&&header.future;
 const def=definitions.find(d=>d.key===applied.queue)!,manager=(summary?.actor.level||0)>=4,changed=JSON.stringify(form)!==JSON.stringify(applied);
 const summaryQuery=params(cid,periodParams(resolve(applied))),queueQuery=params(cid,{...payload(resolve(applied)),page});
 const resetSelection=()=>{setSelected([]);setNote('');setAssignee('');setDue('');setPriority('normal')};
 const apply=(f:Filter)=>{const changedQuery=JSON.stringify(payload(resolve(f)))!==JSON.stringify(payload(resolve(applied)))||page!==1;setForm(f);setApplied({...f});setPage(1);resetSelection();setNotice('');setError('');if(changedQuery)setListing(null)};
 const pick=(queue:Queue)=>{const next=definitions.find(x=>x.key===queue)!;apply({...applied,queue,q:'',only_new:next.family==='documents'?applied.only_new:false})};
 const reload=()=>{resetSelection();setListing(null);setRefresh(n=>n+1)};
 const run=async(fn:()=>Promise<void>)=>{setBusy(true);setError('');setNotice('');try{await fn()}catch(e){setError(msg(e))}finally{setBusy(false)}};
 useEffect(()=>{if(!cid)return;const m=new URLSearchParams(window.location.search).get('queue');if(m&&definitions.some(x=>x.key===m)){const f={...defaults(),queue:m as Queue};setForm(f);setApplied(f)}},[cid]);
 useEffect(()=>{setPage(1);setSelected([])},[period.start,period.end]);
 useEffect(()=>{if(blocked){setSummary(null);setListing(null);return}if(!cid)return;const c=new AbortController();setSummary(null);setSummaryError('');api<Summary>('/summary'+summaryQuery,'GET',undefined,c.signal).then(x=>{if(!c.signal.aborted)setSummary(x)}).catch(e=>{if(!c.signal.aborted)setSummaryError(msg(e))});return()=>c.abort()},[cid,summaryQuery,refresh,blocked]);
 useEffect(()=>{if(!cid||blocked)return;const c=new AbortController();setListing(null);setQueueError('');api<Listing>('/queue'+queueQuery,'GET',undefined,c.signal).then(x=>{if(!c.signal.aborted)setListing(x)}).catch(e=>{if(!c.signal.aborted)setQueueError(msg(e))});return()=>c.abort()},[cid,queueQuery,refresh,blocked]);
 useEffect(()=>{if(!cid)return;const c=new AbortController();api<View[]>('/views'+params(cid),'GET',undefined,c.signal).then(x=>{if(!c.signal.aborted)setViews(x)}).catch(e=>{if(!c.signal.aborted)setError(msg(e))});return()=>c.abort()},[cid,refresh]);
 useEffect(()=>{if(!cid||!manager)return;const c=new AbortController();setMembersReady(false);advanced<{members:Member[]}>('/tasks/options'+params(cid),'GET',undefined,c.signal).then(x=>{if(!c.signal.aborted){setMembers(x.members);setMembersReady(true)}}).catch(e=>{if(!c.signal.aborted)setError(msg(e))});return()=>c.abort()},[cid,manager,refresh]);
 const eligible=listing?.rows.filter(r=>!r.task_id&&r.module!=='bank-feed'&&listing?.task_kind)||[];
 const chosen=eligible.filter(r=>selected.includes(sourceKey(r)));
 const canSelect=!!summary&&!!listing?.task_kind&&!changed&&!busy;
 const toggle=(r:Row)=>setSelected(v=>v.includes(sourceKey(r))?v.filter(k=>k!==sourceKey(r)):manager?[...v,sourceKey(r)].slice(0,30):[sourceKey(r)]);
 const save=()=>void run(async()=>{const updated=await api<View>('/views','POST',{management_client_id:cid,name:viewName,...resolve(applied),...(applied.mode==='custom'||applied.mode==='header'?{}:{start:null,end:null})});setViews(v=>[updated,...v]);setViewName('');setNotice('Personal view saved.')});
 const allocate=()=>void run(async()=>{
   if(!chosen.length||!listing?.task_kind||!summary||changed)throw new Error('Select available source records and apply filters first.');
   if(!manager&&chosen.length!==1)throw new Error('Staff may create one task for themselves.');
   const r=await advanced<{count:number}>('/tasks/create','POST',{management_client_id:cid,sources:chosen.map(x=>({module:x.module,id:x.id})),kind:listing.task_kind,description:note,priority,due_date:due||null,assignee_id:manager?assignee||null:summary.actor.id});
   reload();setNotice(r.count+' task(s) created in V10. No transaction was posted or approved.');
 });
 const download=()=>void run(async()=>{const res=await fetch((process.env.NEXT_PUBLIC_API_BASE_URL||'')+'/api/v1/transactions/advanced/action-center/queue.csv'+params(cid,payload(resolve(applied))),{credentials:'include',cache:'no-store'});if(!res.ok){const j=await res.json().catch(()=>null);throw new Error(typeof j?.detail==='string'?j.detail:'Export failed.')}const u=URL.createObjectURL(await res.blob()),a=document.createElement('a');a.href=u;a.download='v15-action-queue.csv';a.click();setTimeout(()=>URL.revokeObjectURL(u),1000)});
 if(!cid)return <main className="p-6">Select an active company.</main>;
 return <main className="max-w-screen-2xl mx-auto p-4 lg:p-6 space-y-5 text-neutral-900">
 <header className="flex flex-wrap justify-between items-start gap-3"><div><h1 className="text-2xl font-semibold tracking-tight">Daily Action Center</h1><p className="text-sm text-neutral-500">{activeClientName||'Active company'} · Prioritize work, review exceptions and assign follow-up.</p></div><div className="flex flex-wrap gap-2"><Link className={button} href="/transactions/analytics">Analytics</Link><Link className={button} href="/transactions/tasks">Task Hub</Link><button className={primary} disabled={busy} onClick={reload}>Refresh queues</button></div></header>
 <Alert error={error} notice={notice}/>
 {blocked&&<Alert error="The header period starts in the future. Choose another period in the header or here."/>}
 {applied.mode==='header'&&!header.future&&header.shortened&&<Alert error="" notice="The header period is longer than 366 days. Only the latest 366 days are used."/>}
 <section className={panel}><form className="grid sm:grid-cols-2 xl:grid-cols-5 items-end gap-3" onSubmit={e=>{e.preventDefault();apply(form)}}>
 <Field label="Transaction module"><ZafebSelect className={input} value={form.module} onChange={e=>setForm(f=>({...f,module:e.target.value as Module}))}><option value="all">All five modules</option>{Object.entries(moduleLabels).filter(([k])=>k!=='bank-feed').map(([k,v])=><option key={k} value={k}>{v}</option>)}</ZafebSelect></Field>
 <Field label="Evidence / bank review period"><ZafebSelect className={input} value={form.mode} onChange={e=>setForm(f=>({...f,mode:e.target.value as Filter['mode']}))}><option value="header">Follow header period</option><option value="month">Month to date</option><option value="last30">Last 30 days</option><option value="custom">Custom dates</option></ZafebSelect></Field>
 {form.mode==='custom'&&<><Field label="From"><input type="date" required max={now()} className={input} value={form.start} onChange={e=>setForm(f=>({...f,start:e.target.value}))}/></Field><Field label="To"><input type="date" required min={form.start} max={now()} className={input} value={form.end} onChange={e=>setForm(f=>({...f,end:e.target.value}))}/></Field></>}
 <button className={primary} disabled={busy} type="submit">Apply filters</button></form>
 <div className="flex flex-wrap gap-2 items-center text-xs text-neutral-600">{changed&&<Status tone="amber">Unapplied filters</Status>}{summary&&<span>Evidence / bank period: {summary.start} to {summary.end} · Current queues as of {summary.today} WITA</span>}</div>
 <form onSubmit={e=>{e.preventDefault();save()}} className="flex flex-wrap gap-2 items-center"><input aria-label="Personal view name" placeholder="Name this filter…" maxLength={80} className={input+' sm:w-64'} value={viewName} onChange={e=>setViewName(e.target.value)}/><button className={button} disabled={busy||changed||!viewName.trim()||!summary||!listing} type="submit">Save personal view</button></form>
 {views.length>0&&<div className="flex gap-2 flex-wrap">{views.map(v=><div key={v.id} className="inline-flex border rounded-lg overflow-hidden"><button className="px-2 py-1.5 text-xs font-medium hover:bg-blue-50" disabled={busy} onClick={()=>apply({...v.payload,start:v.payload.start||defaults().start,end:v.payload.end||defaults().end})}>{v.name}</button><button aria-label={'Delete saved view '+v.name} className="px-2 text-red-700 border-l hover:bg-red-50" disabled={busy} onClick={()=>{if(window.confirm('Delete this personal filter?'))void run(async()=>{await api('/views/'+v.id+params(cid),'DELETE');setViews(x=>x.filter(a=>a.id!==v.id));setNotice('View deleted.')})}}>×</button></div>)}</div>}
 </section>
 {summaryError&&<Alert error={summaryError}/>}
 <section className="grid lg:grid-cols-3 gap-3">{(['tasks','documents','bank'] as const).map(family=><div key={family} className={panel}><h2 className="font-semibold">{family==='tasks'?'Team work':family==='documents'?'Document controls':'Bank feed'}</h2><div className="grid gap-2">{definitions.filter(x=>x.family===family).map(d=><button key={d.key} aria-pressed={applied.queue===d.key} disabled={busy} onClick={()=>pick(d.key)} className={'flex justify-between gap-2 text-left border rounded-lg p-3 transition-colors '+(applied.queue===d.key?'border-blue-600 bg-blue-50':'hover:bg-neutral-50')}><div><p className="text-sm font-medium">{d.label}</p><p className="text-[11px] text-neutral-500">{d.basis}</p></div><span className={'text-xl font-semibold tabular-nums '+(d.tone==='red'?'text-red-700':d.tone==='amber'?'text-amber-700':'text-blue-700')}>{summary?summary.counts[d.key].toLocaleString('id-ID'):'—'}</span></button>)}</div></div>)}</section>
 <section className={panel}><div className="flex flex-wrap items-start justify-between gap-3"><div><h2 className="font-semibold text-lg">{def.label}</h2><p className="text-sm text-neutral-500">{def.hint}</p><p className="text-xs text-neutral-500 mt-1">Queue counts may overlap; search and follow-up filters refine this list, not the cards.</p></div><button className={button} disabled={busy||changed||!listing} onClick={download}>Export filtered CSV</button></div>
 <form className="flex flex-wrap items-end gap-3" onSubmit={e=>{e.preventDefault();apply(form)}}><div className="min-w-[200px] flex-1"><Field label="Search number, party or description"><input className={input} value={form.q} maxLength={150} onChange={e=>setForm(f=>({...f,q:e.target.value}))}/></Field></div>{def.family==='documents'&&<label className="flex gap-2 text-xs items-center pb-2"><input type="checkbox" checked={form.only_new} onChange={e=>setForm(f=>({...f,only_new:e.target.checked}))}/>Without active suggested follow-up</label>}<button className={primary} disabled={busy} type="submit">Apply queue filters</button></form>
 {queueError&&<Alert error={queueError}/>}
 {listing?.task_kind&&<div className="flex items-center gap-3 text-xs flex-wrap"><span>{chosen.length} selected · suggested task: {pretty(listing.task_kind)}</span>{manager&&<button className={button} disabled={!canSelect||!eligible.length} onClick={()=>setSelected(eligible.map(sourceKey).slice(0,30))}>Select available on this page</button>}<button className={button} disabled={!selected.length||busy} onClick={resetSelection}>Clear selection</button></div>}
 <Table heads={['Select','Source / task','Document date','Status','Amount / PIC','Actions']}>{listing?.rows.map(r=><tr key={sourceKey(r)} className={tr}><td className={td}>{listing?.task_kind&&!r.task_id?<input type="checkbox" aria-label={'Select '+(r.number||r.id)} checked={selected.includes(sourceKey(r))} disabled={!canSelect} onChange={()=>toggle(r)}/>: '—'}</td><td className={td}><strong>{r.number||r.id.slice(0,8)}</strong><p>{sourceLabel(r.module)} · {r.party||r.description||'—'}</p></td><td className={td}>{r.day||'Undated'}{r.due_date&&<p>Due {r.due_date}</p>}</td><td className={td}><Status>{pretty(r.status||'unknown')}</Status>{r.confidence&&<p>Confidence: {r.confidence}</p>}{r.priority&&<p>Priority: {r.priority}</p>}</td><td className={td}>{def.family==='tasks'?r.assignee_name||'Unassigned':exact(r.amount)+' '+(r.currency||'')}</td><td className={td}>{def.family==='tasks'?<Link className="text-blue-700 underline" href={'/transactions/tasks?task='+r.id}>Open task</Link>:<><SourceLinks module={r.module} id={r.id} kind={listing?.task_kind||'review'}/>{r.task_id&&<p><Link className="text-blue-700 underline" href={'/transactions/tasks?task='+r.task_id}>Active follow-up</Link></p>}{def.family==='bank'&&<p><Link className="text-blue-700 underline" href="/transactions/bank-cash/reconciliation">Reconcile</Link></p>}</>}</td></tr>)}</Table>
 {!listing&&!queueError&&!blocked&&<Empty text="Loading queue…"/>}{listing&&!listing.total&&<Empty text="No records match this queue."/>}{listing&&<Pager page={page} total={listing.total} setPage={n=>{if(!busy){resetSelection();setListing(null);setPage(n)}}}/>}
 {chosen.length>0&&listing?.task_kind&&<form onSubmit={e=>{e.preventDefault();allocate()}} className="rounded-xl border border-blue-200 bg-blue-50 p-4 space-y-3"><h3 className="font-semibold">Create {chosen.length} follow-up task(s)</h3><div className="grid sm:grid-cols-3 gap-3">{manager?<Field label="Assign to"><ZafebSelect className={input} disabled={!membersReady||busy} value={assignee} onChange={e=>setAssignee(e.target.value)}><option value="">Unassigned</option>{members.map(m=><option key={m.id} value={m.id}>{m.name}</option>)}</ZafebSelect></Field>:<Field label="Assign to"><input className={input} value={summary?.actor.name||'Myself'} readOnly/></Field>}<Field label="Priority"><ZafebSelect className={input} value={priority} onChange={e=>setPriority(e.target.value)}>{['low','normal','high','urgent'].map(x=><option key={x}>{x}</option>)}</ZafebSelect></Field><Field label="Due date (optional)"><input className={input} type="date" value={due} onChange={e=>setDue(e.target.value)}/></Field></div><Field label="Follow-up instructions"><textarea className={input} minLength={5} maxLength={1000} required value={note} onChange={e=>setNote(e.target.value)} placeholder="Describe what the assigned PIC should review or resolve."/></Field><p className="text-xs text-neutral-600">Creates V10 tasks only. If any selected source already has an active task of this type or becomes unavailable, V10 rejects the entire batch. Source status may change; recheck it before native action.</p><button className={primary} disabled={busy||changed||note.trim().length<5||!summary||(manager&&!membersReady)} type="submit">Create {chosen.length} task(s)</button></form>}
 </section></main>
}
