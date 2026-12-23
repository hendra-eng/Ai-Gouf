'use client';
import type {ReactNode} from 'react';
import {useActiveClient} from '@/lib/activeClient';
import { ShoppingCart, ShoppingBag, Landmark, BookOpen, Layers } from 'lucide-react';
export const transactionModules = [
 {key:'sales',label:'Sales',icon:ShoppingCart,description:'Invoice customers and review receivables',href:'/transactions/sales',review:'/transactions/sales?tab=journal-preview',entry:'/transactions/sales/invoice/new',entryLabel:'New invoice'},
 {key:'purchase',label:'Purchase',icon:ShoppingBag,description:'Vendor bills, costs and payables',href:'/transactions/purchase',review:'/transactions/purchase/preview',entry:'/transactions/purchase/bill/new',entryLabel:'New bill'},
 {key:'bank-cash',label:'Cash & Bank',icon:Landmark,description:'Receipts, payments and bank reconciliation',href:'/transactions/bank-cash',review:'/transactions/bank-cash/journal-preview',entry:'/transactions/bank-cash/reconciliation',entryLabel:'Reconcile bank'},
 {key:'journal-entry',label:'Journal Entry',icon:BookOpen,description:'Adjustments, accruals and manual journals',href:'/transactions/journal-entry',review:'/transactions/journal-entry/preview',entry:'/transactions/journal-entry/transactions',entryLabel:'Open journals'},
 {key:'other',label:'Other',icon:Layers,description:'Capital, loans and other special events',href:'/transactions/other',review:'/transactions/other?tab=review',entry:'/transactions/other/create',entryLabel:'New special event'},
] as const;
export function CompanyTransactionScope({children}:{children:ReactNode}){const {activeClientId}=useActiveClient();return <div key={activeClientId||"no-company"}>{children}</div>}
