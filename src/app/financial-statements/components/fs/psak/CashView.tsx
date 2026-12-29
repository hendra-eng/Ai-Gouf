'use client';

import React, { useState } from 'react';
import Link from 'next/link';
import { ArrowRight, ChevronDown, ChevronRight } from 'lucide-react';
import { L, type CashLine, type Category, type Lang, type Psak118 } from '@/lib/psak118Store';
import { fmtAmount } from '../fsFormat';
import { thCls, thRowCls, trCls } from '../bs/BsMono';
import { Card } from '../ui/kit';
import { focusCls } from '../ui/tokens';
import { AccountName, CatDot, Money, tx } from './psakUi';

/** Arus kas yang mulai dari laba operasi, lalu perbandingan tiap aktivitas dengan halaman Cash Flow. */
export default function CashView({ d, lang }: { d: Psak118; lang: Lang }) {
  const c = d.cash_flow;
  const [open, setOpen] = useState<Set<string>>(new Set());
  const cmp = c.compare, cols = cmp ? 3 : 2;
  const toggle = (k: string) => setOpen(p => { const s = new Set(p); if (s.has(k)) s.delete(k); else s.add(k); return s; });
  const line = (l: CashLine) => (
    <React.Fragment key={l.key}>
      <tr className={`${trCls} cursor-pointer`} onClick={() => toggle(l.key)}>
        <td className="px-3 py-2 text-neutral-900"><button type="button" aria-expanded={open.has(l.key)} className={`inline-flex items-center gap-1.5 rounded text-left ${focusCls}`}>{open.has(l.key) ? <ChevronDown size={13} className="shrink-0 text-neutral-500" /> : <ChevronRight size={13} className="shrink-0 text-neutral-500" />}{L(l, lang)}</button></td>
        <Money v={l.amount} />{cmp && <Money v={l.compare} />}
      </tr>
      {open.has(l.key) && l.accounts.map((a, i) => <tr key={`${a.code}-${i}`} className={trCls}><td className="py-1.5 pl-[30px] pr-3 text-neutral-600"><AccountName code={a.code} name={a.name} range={d.period} /></td><Money v={a.amount} className="!py-1.5" />{cmp && <Money v={a.compare} className="!py-1.5" />}</tr>)}
    </React.Fragment>
  );
  const head = (label: string, cat: Category) => <tr><td colSpan={cols} className="px-3 pb-1.5 pt-4"><span className="inline-flex items-center gap-2 text-sm font-semibold text-neutral-900"><CatDot c={cat} />{label}</span></td></tr>;
  const total = (label: string, k: keyof NonNullable<Psak118['cash_flow']['compare']>, strong = true) => <tr className="font-semibold text-neutral-900"><td className={`border-y border-neutral-400 px-3 py-2.5 ${strong ? 'bg-neutral-200' : 'bg-neutral-100'}`}>{label}</td>{[c[k], ...(cmp ? [cmp[k]] : [])].map((v, i) => <Money key={i} v={v} bold className={`border-y border-neutral-400 ${strong ? 'bg-neutral-200' : 'bg-neutral-100'}`} />)}</tr>;
  const none = <tr className={trCls}><td colSpan={cols} className="py-2 pl-[30px] pr-3 text-neutral-500">No cash movement in this category.</td></tr>;
  const hasFx = Math.abs(c.fx_on_cash) >= 0.5 || Math.abs(cmp?.fx_on_cash ?? 0) >= 0.5;
  const moved = ([['Operating activities', c.before.operating, c.operating_total, 'operating'], ['Investing activities', c.before.investing, c.investing_total, 'investing'], ['Financing activities', c.before.financing, c.financing_total, 'financing']] as const);

  return (
    <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_23rem]">
      <Card bodyClass="pt-3" title={tx('cash', lang)} hint="Amounts in brackets are cash paid out. Click a line to see its accounts.">
        <div className="overflow-x-auto scrollbar-thin">
          <table className="w-full border-separate border-spacing-0 text-xs">
            <thead><tr className={thRowCls}><th className={`${thCls} !text-left`}>{tx('description', lang)}</th><th className={`${thCls} !text-right`}>{tx('thisPeriod', lang)}</th>{cmp && <th className={`${thCls} !text-right`}>{tx('lastYear', lang)}</th>}</tr></thead>
            <tbody>
              {head(tx('opCash', lang), 'operating')}
              <tr className={`${trCls} font-semibold`}><td className="px-3 py-2 text-neutral-900">{tx('op', lang)}<span className="ml-2 inline-block rounded bg-primary px-1.5 py-px text-[10px] font-semibold text-white print:hidden">New starting point</span></td><Money v={c.operating_profit} bold />{cmp && <Money v={cmp.operating_profit} bold />}</tr>
              {c.adjustments.map(line)}{c.working_capital.map(line)}
              {c.tax.length > 0 && <>{total(tx('fromOps', lang), 'cash_from_operations', false)}{c.tax.map(line)}</>}
              {total(tx('netOp', lang), 'operating_total')}
              {head(tx('invCash', lang), 'investing')}{c.investing.length ? c.investing.map(line) : none}{total(tx('netInv', lang), 'investing_total')}
              {head(tx('finCash', lang), 'financing')}{c.financing.length ? c.financing.map(line) : none}{total(tx('netFin', lang), 'financing_total')}
              <tr><td colSpan={cols} className="h-4" /></tr>
              {hasFx && <>{total(tx('beforeFx', lang), 'net_before_fx', false)}<tr className={trCls}><td className="px-3 py-2 text-neutral-900">{tx('fxCash', lang)}</td><Money v={c.fx_on_cash} />{cmp && <Money v={cmp.fx_on_cash} />}</tr></>}
              {total(tx('net', lang), 'net_change')}
              <tr className={trCls}><td className="px-3 py-2 text-neutral-900">{tx('open', lang)}</td><Money v={c.opening_cash} />{cmp && <Money v={cmp.opening_cash} />}</tr>
              {total(tx('end', lang), 'ending_cash')}
            </tbody>
          </table>
        </div>
      </Card>
      <Card title="Compared with the Cash Flow page" hint="The cash balance is the same. Only the grouping is different.">
        <ul className="divide-y divide-neutral-200 text-xs">
          {moved.map(([label, a, b, cat]) => (
            <li key={label} className="py-3 first:pt-1">
              <p className="flex items-center gap-2 font-semibold text-neutral-900"><CatDot c={cat} />{label}</p>
              <p className="mt-1.5 flex flex-wrap items-center gap-x-2 tabular-nums text-neutral-600">{fmtAmount(a)}<ArrowRight size={12} className="text-neutral-400" /><span className="font-semibold text-neutral-900">{fmtAmount(b)}</span></p>
              {Math.abs(b - a) >= 0.5 && <p className="mt-0.5 text-[11px] text-neutral-500">{fmtAmount(Math.abs(b - a))} {b > a ? 'moved in' : 'moved out'}</p>}
            </li>
          ))}
        </ul>
        {Math.abs(c.unmapped_depreciation) >= 0.5 && <p className="mt-2 border-t border-neutral-200 pt-3 text-[11px] leading-relaxed text-neutral-600"><b className="font-semibold text-neutral-900">{fmtAmount(c.unmapped_depreciation)} is depreciation.</b> It is not cash from investing, so it is added back in operating here. The Cash Flow page still shows it under investing, because the accumulated depreciation accounts are not mapped yet. <Link href="/financial-statements/mapping" className="font-semibold text-neutral-900 underline">Open Mapping</Link></p>}
        <p className="mt-2 border-t border-neutral-200 pt-3 text-[11px] leading-relaxed text-neutral-600">Interest and dividends received are investing, and interest paid is financing. Unpaid interest is taken into account when it has its own account. Exchange differences and gains on sold assets are not cash, so they are not shown as cash received or paid.</p>
      </Card>
    </div>
  );
}
