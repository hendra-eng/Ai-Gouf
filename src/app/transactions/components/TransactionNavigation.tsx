'use client';
import Link from 'next/link';
import type {ReactNode} from 'react';
import {useActiveClient} from '@/lib/activeClient';
import {usePathname} from 'next/navigation';
import { LayoutDashboard, ShoppingCart, ShoppingBag, Landmark, BookOpen, Layers, ListFilter, ShieldCheck, ArrowLeftRight, Activity, Upload, FileCheck2, ClipboardList, Wand2, ReceiptText, Building2, BarChart3, ListChecks } from 'lucide-react';
export const transactionModules = [
 {key:'sales',label:'Sales',icon:ShoppingCart,description:'Invoice customers and review receivables',href:'/transactions/sales',review:'/transactions/sales?tab=journal-preview',entry:'/transactions/sales/invoice/new',entryLabel:'New invoice'},
 {key:'purchase',label:'Purchase',icon:ShoppingBag,description:'Vendor bills, costs and payables',href:'/transactions/purchase',review:'/transactions/purchase/preview',entry:'/transactions/purchase/bill/new',entryLabel:'New bill'},
 {key:'bank-cash',label:'Cash & Bank',icon:Landmark,description:'Receipts, payments and bank reconciliation',href:'/transactions/bank-cash',review:'/transactions/bank-cash/journal-preview',entry:'/transactions/bank-cash/reconciliation',entryLabel:'Reconcile bank'},
 {key:'journal-entry',label:'Journal Entry',icon:BookOpen,description:'Adjustments, accruals and manual journals',href:'/transactions/journal-entry',review:'/transactions/journal-entry/preview',entry:'/transactions/journal-entry/transactions',entryLabel:'Open journals'},
 {key:'other',label:'Other',icon:Layers,description:'Capital, loans and other special events',href:'/transactions/other',review:'/transactions/other?tab=review',entry:'/transactions/other/create',entryLabel:'New special event'},
] as const;
export default function TransactionNavigation(){
 const path=usePathname();
 // Menu ini disembunyikan di halaman modul (dan sub-halamannya).
 if(transactionModules.some(m=>path===m.href||path.startsWith(m.href+'/')))return null;
 return <nav aria-label="Transaction modules" className="flex flex-wrap items-center gap-1.5 border-b border-neutral-200 px-4 py-2 mb-3 bg-white">
  {[{href:'/transactions',label:'Transaction Center',icon:LayoutDashboard},{href:'/transactions/action-center',label:'Action Center',icon:ListChecks},{href:'/transactions/analytics',label:'Analytics',icon:BarChart3},{href:'/transactions/workbench',label:'Workbench',icon:ListFilter},{href:'/transactions/integrity',label:'Integrity',icon:ShieldCheck},{href:'/transactions/settlement',label:'Settlement',icon:ArrowLeftRight},{href:'/transactions/intelligence',label:'Smart Review',icon:Activity},{href:'/transactions/import-center',label:'Import Center',icon:Upload},{href:'/transactions/evidence',label:'Evidence & Audit',icon:FileCheck2},{href:'/transactions/tasks',label:'Task Hub',icon:ClipboardList},{href:'/transactions/smart-automation',label:'Smart Automation',icon:Wand2},{href:'/transactions/tax-tracking',label:'Tax Tracking',icon:ReceiptText},{href:'/transactions/intercompany',label:'Intercompany',icon:Building2},...(path==='/transactions'?[]:transactionModules)].map(m=>{const active=m.href==='/transactions'?path===m.href:path.startsWith(m.href);return <Link key={m.href} href={m.href} aria-current={active?'page':undefined} className={`inline-flex gap-1.5 items-center rounded-md px-3 py-2 text-xs font-semibold ${active?'bg-neutral-900 text-white':'text-neutral-600 hover:bg-neutral-100'}`}><m.icon size={15}/>{m.label}</Link>})}
 </nav>
}

export function CompanyTransactionScope({children}:{children:ReactNode}){const {activeClientId}=useActiveClient();return <div key={activeClientId||"no-company"}>{children}</div>}