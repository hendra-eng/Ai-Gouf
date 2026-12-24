'use client';

import JournalVoucherValue from '@/app/transactions/components/JournalVoucherValue';
import ZafebSelect from '@/components/shared/ZafebSelect';
import React, { useMemo, useState } from 'react';
import { CheckCircle2, Eye, Pencil, Search, Download, RefreshCw, X } from 'lucide-react';
import Link from 'next/link';
import { useActiveClient } from '@/lib/activeClient';
import { useAuth } from '@/lib/auth';
import { useInDateScope } from '@/lib/txDateRange';
import { useBcTransactions, type BcTransaction } from '@/lib/bankCashStore';
import { JournalTable } from '../../components/PreviewLayout';
import { formatIDR } from '../lib/formatMoney';
import CashBankTabs from '../components/CashBankTabs';
import CashBankTransactionModal from '../components/CashBankTransactionModal';
import { formatAuditTime, formatAccountingDate } from '@/lib/transactionTime';
import { kodeAkun } from '@/lib/accountCode';
import { jeRoleLevel } from '@/lib/journalEntryStore';
import { cashListFilter, cashListCsv } from '../lib/cashTransactionList';

const field = 'rounded-lg border border-neutral-300 bg-white px-3 py-2 text-sm';
const btn = 'inline-flex gap-1.5 items-center rounded-lg border border-neutral-300 bg-white px-3 py-2 text-xs font-semibold hover:bg-neutral-50 disabled:opacity-50';
const tones = {draft:'bg-amber-50 text-amber-800', approved:'bg-blue-50 text-blue-800', posted:'bg-emerald-50 text-emerald-800', reversed:'bg-neutral-100 text-neutral-700'};
const title = (s: string) => s.charAt(0).toUpperCase()+s.slice(1);

export default function Page() {
  const {activeClientId} = useActiveClient();
  const {user} = useAuth();
  return <CashList key={activeClientId || 'none'} clientId={activeClientId || null} editable={jeRoleLevel(user?.role)>=3}/>;
}
function CashList({clientId, editable}:{clientId:string|null;editable:boolean}) {
  const {transactions, loading, error, refresh} = useBcTransactions(clientId);
  const scoped = useInDateScope(transactions, t=>t.tx_date);
  const [search,setSearch]=useState('');
  const [status,setStatus]=useState('all');
  const [direction,setDirection]=useState('all');
  const [account,setAccount]=useState('all');
  const [page,setPage]=useState(1);
  const [size,setSize]=useState(10);
  const [descending,setDescending]=useState(true);
  const [selected,setSelected]=useState<string|null>(null);
  const [editing,setEditing]=useState<BcTransaction|null>(null);
  const filtered=useMemo(()=>cashListFilter(scoped,{search,status,direction,account,descending}),[scoped,search,status,direction,account,descending]);
  const accounts=useMemo(()=>Array.from(new Map(scoped.map(t=>[t.bank_coa_id,t.bank_account_name])).entries()),[scoped]);
  const pages=Math.max(1,Math.ceil(filtered.length/size)), current=Math.min(page,pages);
  const active=filtered.find(t=>t.id===selected);
  const reset=()=>{setSearch('');setStatus('all');setDirection('all');setAccount('all');setPage(1);setSelected(null)};
  const download=()=>{const url=URL.createObjectURL(new Blob(['\uFEFF'+cashListCsv(filtered)],{type:'text/csv;charset=utf-8;'}));const a=document.createElement('a');a.href=url;a.download='cash-bank-transactions.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)};
  return <>
    <CashBankTabs/>
    <div className="grid grid-cols-2 xl:grid-cols-4 gap-4 mb-4">
      {(['draft','approved','posted','reversed'] as const).map(s=><button key={s} onClick={()=>{setStatus(s===status?'all':s);setPage(1)}} aria-pressed={s===status} className={'text-left bg-white border rounded-xl p-4 border-t-2 border-t-[#0F7D4E] '+(s===status?'ring-2 ring-[#0F7D4E]':'border-neutral-200')}><p className="text-xs uppercase font-semibold text-neutral-600">{title(s)}</p><p className="mt-2 text-xl font-semibold tabular-nums">{scoped.filter(t=>t.status===s).length}</p><p className="text-xs text-neutral-500">{s==='posted'?'Finalized':s==='reversed'?'Reversal recorded':s==='approved'?'Ready to post':'Awaiting approval'}</p></button>)}
    </div>
    <section className="rounded-xl border border-neutral-200 bg-white overflow-hidden">
      <div className="flex flex-wrap gap-3 items-center justify-between p-4 border-b border-neutral-200"><div><h2 data-zafeb-type="section-heading" className="text-lg font-semibold">Cash &amp; Bank Transaction List</h2><p data-zafeb-type="section-description" className="text-xs text-neutral-500">{filtered.length} transactions · all workflow statuses</p></div><div className="flex gap-2"><button className={btn} onClick={refresh}><RefreshCw size={14}/>Refresh</button><button className={btn} onClick={download} disabled={!filtered.length||loading}><Download size={14}/>Export CSV</button></div></div>
      <div className="flex flex-wrap gap-2 p-3 items-center">
        <ZafebSelect aria-label="Workflow status" className={field} value={status} onChange={e=>{setStatus(e.target.value);setPage(1)}}><option value="all">All statuses</option>{Object.keys(tones).map(s=><option key={s}>{s}</option>)}</ZafebSelect>
        <ZafebSelect aria-label="Direction" className={field} value={direction} onChange={e=>{setDirection(e.target.value);setPage(1)}}><option value="all">All directions</option><option value="receipt">Cash Receipt</option><option value="payment">Cash Payment</option></ZafebSelect>
        <ZafebSelect aria-label="Bank account" className={field} value={account} onChange={e=>{setAccount(e.target.value);setPage(1)}}><option value="all">All accounts</option>{accounts.map(([id,name])=><option key={id} value={id}>{name}</option>)}</ZafebSelect>
        <label className="flex gap-2 items-center flex-1 min-w-[180px]"><Search size={16}/><input className={field+' w-full'} value={search} onChange={e=>{setSearch(e.target.value);setPage(1)}} placeholder="Search no., party, invoice or reference" aria-label="Search transactions"/></label>
        <button className={btn} onClick={reset}>Reset</button>
      </div>
      {!clientId ? <p className="p-5 text-sm">Select a company first.</p> : error ? <p role="alert" className="p-5 text-sm text-red-700">{error}</p> : loading ? <p role="status" className="p-5 text-sm">Loading transactions…</p> :
      <div className="overflow-x-auto"><table className="w-full whitespace-nowrap text-xs"><thead className="bg-neutral-200 border-y border-neutral-500 text-left"><tr>{['Date','Journal No.','Transaction No.','Direction','Party / Reference','Bank account','Amount','Status','Actions'].map(h=><th className={'px-3 py-2 '+(h==='Journal No.'?'min-w-[110px] text-center':h==='Amount'?'text-right':'')} key={h}>{h==='Date'?<button onClick={()=>{setDescending(v=>!v);setPage(1)}}>Date {descending?'↓':'↑'}</button>:h}</th>)}</tr></thead><tbody>
      {filtered.slice((current-1)*size,current*size).map(t=><tr key={t.id} className="border-b border-neutral-200 hover:bg-neutral-50">
        <td className="p-3">{formatAccountingDate(t.tx_date)}</td><td className="p-3 whitespace-nowrap font-medium text-blue-700"><JournalVoucherValue value={t.journal_voucher_no} status={t.status} reversalValue={t.reversal_voucher_no} showReversal /></td><td className="p-3 font-semibold text-[#0F7D4E]"><button onClick={()=>setSelected(t.id)}>{t.tx_number}</button></td><td className="p-3">{t.direction==='receipt'?'Cash Receipt':'Cash Payment'}</td><td className="p-3">{t.counterparty||'—'}<div className="text-neutral-500">{t.reference||t.lines.map(l=>l.invoice_no).filter(Boolean).join(', ')||'—'}</div></td><td className="p-3">{kodeAkun(t.bank_account_code)} · {t.bank_account_name}</td><td className="p-3 text-right tabular-nums font-semibold">{formatIDR(t.amount)}</td><td className="p-3"><span className={'px-2 py-1 rounded-full '+tones[t.status]}>{title(t.status)}</span></td><td className="p-3"><div className="flex gap-1"><button className={btn} onClick={()=>setSelected(t.id)}><Eye size={13}/>View</button>{editable&&t.status==='draft'&&<button className={btn} onClick={()=>setEditing(t)}><Pencil size={13}/>Edit</button>}{(t.status==='draft'||t.status==='approved')&&<Link className={btn} href={'/transactions/bank-cash/journal-preview?tx='+encodeURIComponent(t.id)}><CheckCircle2 size={13}/>Review</Link>}</div></td>
      </tr>)}
      {!filtered.length&&<tr><td colSpan={9} className="p-8 text-center text-neutral-500">No transactions match your filters.</td></tr>}
      </tbody></table></div>}
      <div className="border-t flex flex-wrap p-3 gap-3 justify-between items-center text-xs"><label>Rows per page <ZafebSelect className={field} value={size} onChange={e=>{setSize(Number(e.target.value));setPage(1)}}>{[10,25,50].map(n=><option key={n}>{n}</option>)}</ZafebSelect></label><span>Page {current} of {pages} · {filtered.length} transactions</span><div className="flex gap-2"><button className={btn} disabled={current===1} onClick={()=>setPage(current-1)}>Previous</button><button className={btn} disabled={current===pages} onClick={()=>setPage(current+1)}>Next</button></div></div>
    </section>
    {active&&!loading&&<section className="mt-4 rounded-xl border border-neutral-200 bg-white overflow-hidden">
      <div className="flex justify-between p-4 border-b"><div><h3 data-zafeb-type="card-title" className="font-semibold">{active.tx_number} · {title(active.status)}</h3><p className="text-xs text-neutral-600">{active.description||'—'}</p></div><button className={btn} onClick={()=>setSelected(null)}><X size={15}/>Close</button></div>
      <div className="p-4 grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs"><div>Journal No. <JournalVoucherValue value={active.journal_voucher_no} status={active.status} reversalValue={active.reversal_voucher_no} showReversal /></div><div>Created by <b>{active.created_by_name||'—'}</b><p>{formatAuditTime(active.created_at)}</p></div><div>Approved by <b>{active.approved_by_name||'—'}</b><p>{formatAuditTime(active.approved_at)}</p></div><div>Posted by <b>{active.posted_by_name||'—'}</b><p>{formatAuditTime(active.posted_at)}</p></div>{active.status==='reversed'&&<div className="sm:col-span-3 text-neutral-600">Reversed {formatAccountingDate(active.reversal_date)} · {active.reversal_reason||'—'}</div>}</div>
      <JournalTable lines={active.journal.map(j=>({key:j.line_no,code:j.account_code,name:j.account_name,description:j.description,debit:j.debit,credit:j.credit}))} totalDebit={active.journal.reduce((n,j)=>n+j.debit,0)} totalCredit={active.journal.reduce((n,j)=>n+j.credit,0)} formatAmount={formatIDR} showDescription/>
    </section>}
    {editing&&<CashBankTransactionModal key={editing.id} open initial={editing} onClose={()=>setEditing(null)}/>}
  </>
}
