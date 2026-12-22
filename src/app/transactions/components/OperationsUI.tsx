'use client';
import Link from 'next/link';
import type {ReactNode} from 'react';
import {advanced} from '@/lib/advancedTransactions';

export const moduleLabels={sales:'Sales',purchase:'Purchase','bank-cash':'Cash & Bank','journal-entry':'Journal Entry',other:'Other','bank-feed':'Bank Feed'} as const;
export type Module=keyof typeof moduleLabels;
export type Account={code:string;name:string;classification:string;active:boolean};
export type Actor={id:string;name:string;level:number};
export type Options={actor:Actor;accounts:Account[]};
export const base='/operations';
export const panel='rounded-xl border border-neutral-200 bg-white p-4 lg:p-5 space-y-4 min-w-0';
export const input='rounded-lg border border-neutral-300 bg-white px-3 py-2 text-sm min-w-0 w-full';
export const button='inline-flex items-center justify-center rounded-lg border border-neutral-300 bg-white px-3 py-2 text-xs font-semibold hover:bg-neutral-50 disabled:opacity-40 disabled:cursor-not-allowed';
export const primary='inline-flex items-center justify-center rounded-lg bg-blue-600 text-white px-3 py-2 text-xs font-semibold hover:bg-blue-700 disabled:opacity-40 disabled:cursor-not-allowed';
export const danger='inline-flex items-center justify-center rounded-lg bg-red-50 text-red-800 border border-red-200 px-3 py-2 text-xs font-semibold disabled:opacity-40';
export const params=(cid:string,extra:Record<string,string|number>={})=>'?'+new URLSearchParams({management_client_id:cid,...Object.fromEntries(Object.entries(extra).map(([k,v])=>[k,String(v)]))});
export const load=<T,>(path:string,signal?:AbortSignal)=>advanced<T>(base+path,'GET',undefined,signal);
export const post=<T,>(path:string,body:unknown)=>advanced<T>(base+path,'POST',body);
export const msg=(error:unknown)=>error instanceof Error?error.message:'Request failed.';
export const money=(v:unknown)=>v==null?'—':new Intl.NumberFormat('id-ID',{maximumFractionDigits:2}).format(Number(v));
export const fmt=(v:unknown)=>v==null||v===''?'—':String(v);
export const pretty=(v:string)=>v.replaceAll('_',' ').replace(/^./,c=>c.toUpperCase());
export const monthNow=()=>{const d=new Date();return d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')};
export const monthRange=(m=monthNow())=>{const [y,n]=m.split('-').map(Number);return {start:m+'-01',end:m+'-'+String(new Date(y,n,0).getDate()).padStart(2,'0')}};
export async function download(path:string,filename:string,body?:unknown){
 const res=await fetch((process.env.NEXT_PUBLIC_API_BASE_URL||'')+'/api/v1/transactions/advanced'+base+path,{credentials:'include',cache:'no-store',method:body===undefined?'GET':'POST',headers:body===undefined?undefined:{'Content-Type':'application/json'},body:body===undefined?undefined:JSON.stringify(body)});
 if(!res.ok){const j=await res.json().catch(()=>null);throw new Error(typeof j?.detail==='string'?j.detail:'Export failed.')}
 const url=URL.createObjectURL(await res.blob());const a=document.createElement('a');a.href=url;a.download=filename;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
}
export function Field({label,children}:{label:string;children:ReactNode}){return <label className="block text-xs font-medium text-neutral-600 space-y-1"><span>{label}</span>{children}</label>}
export function Status({children,tone='neutral'}:{children:ReactNode;tone?:'neutral'|'green'|'amber'|'red'|'blue'}){return <span className={'inline-flex rounded-md px-2 py-1 text-xs font-medium '+({neutral:'bg-neutral-100 text-neutral-700',green:'bg-emerald-50 text-emerald-800',amber:'bg-amber-50 text-amber-800',red:'bg-red-50 text-red-800',blue:'bg-blue-50 text-blue-800'}[tone])}>{children}</span>}
export function Alert({error,notice}:{error:string;notice?:string}){return <>{error&&<p role="alert" className="rounded-lg border border-red-200 bg-red-50 text-red-800 p-3 text-sm">{error}</p>}{notice&&<p role="status" className="rounded-lg border border-emerald-200 bg-emerald-50 text-emerald-800 p-3 text-sm">{notice}</p>}</>}
export function Table({heads,children}:{heads:string[];children:ReactNode}){return <div className="overflow-x-auto max-h-[65vh]"><table className="w-full text-sm"><thead className="sticky top-0 bg-neutral-100 text-xs text-neutral-600"><tr>{heads.map(h=><th key={h} className="p-2 text-left whitespace-nowrap">{h}</th>)}</tr></thead><tbody>{children}</tbody></table></div>}
export const tr='border-b border-neutral-100 hover:bg-neutral-50';
export const td='p-2 align-top text-xs';
export function Empty({text}:{text:string}){return <p className="text-sm text-neutral-500 p-3 text-center">{text}</p>}
export function SourceLinks({module,id,kind='review'}:{module:string;id:string;kind?:string}){
 if(!(module in moduleLabels)||!id)return null;
 const q=new URLSearchParams({module,id});
 return <span className="inline-flex flex-wrap gap-2"><Link href={'/transactions/workbench?'+q} className="text-blue-700 hover:underline font-medium">Source</Link>{module!=='bank-feed'&&<><Link href={'/transactions/evidence?'+q} className="text-blue-700 hover:underline font-medium">Evidence</Link><Link href={'/transactions/tasks?'+q+'&kind='+kind} className="text-blue-700 hover:underline font-medium">Task</Link></>}</span>
}
export function Pager({page,total,size=30,setPage}:{page:number;total:number;size?:number;setPage:(n:number)=>void}){return <div className="flex items-center justify-between gap-3 text-xs"><button className={button} disabled={page<=1} onClick={()=>setPage(page-1)}>Previous</button><span>Page {page} of {Math.max(1,Math.ceil(total/size))} · {total} rows</span><button className={button} disabled={page*size>=total} onClick={()=>setPage(page+1)}>Next</button></div>}
