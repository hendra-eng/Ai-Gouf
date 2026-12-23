import React from 'react';
import { Check, Clock, ShieldCheck, Send } from 'lucide-react';
import type { JeUiEntry } from '@/lib/journalEntryStore';
export default function JeWorkflow({entry,balanced}:{entry:JeUiEntry;balanced:boolean}) {
  const approved=entry.status==='approved'||entry.status==='posted', posted=entry.status==='posted';
  const steps=[{label:'Transaction Information',sub:'Reference & dates',done:true,Icon:Check},{label:'Journal Lines',sub:balanced?'Balanced':'Needs review',done:balanced,Icon:Check},{label:'Approval',sub:approved?'Approved':entry.status==='rejected'?'Rejected':'Awaiting approval',done:approved,Icon:ShieldCheck},{label:'Posting',sub:posted?'Posted to ledger':approved?'Ready to post':'Not posted',done:posted,Icon:Send}];
  return <ol aria-label="Journal workflow" className="grid grid-cols-2 sm:grid-cols-4 gap-2 mt-4">
    {steps.map(({label,sub,done,Icon})=><li key={label} className="flex flex-col items-center text-center gap-1 border border-neutral-200 rounded-lg p-2"><span className={'rounded-full p-1.5 '+(done?'bg-emerald-50 text-emerald-700':'bg-neutral-100 text-neutral-500')}>{done?<Check size={16}/>:<Icon size={16}/>}</span><span className="font-semibold text-xs">{label}</span><span className="text-[11px] text-neutral-500">{sub}</span></li>)}
  </ol>;
}
