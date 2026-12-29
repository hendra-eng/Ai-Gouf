'use client';

import React, { useState } from 'react';
import { ChevronDown, ChevronRight } from 'lucide-react';
import { L, type Lang, type Psak118 } from '@/lib/psak118Store';
import { fmtDate } from '../fsFormat';
import { thCls, thRowCls, trCls } from '../bs/BsMono';
import { Card } from '../ui/kit';
import { btnGhost, focusCls } from '../ui/tokens';
import { AccountName, Money, tx } from './psakUi';

/** Posisi keuangan dengan baris yang diminta PSAK 118, dibandingkan dengan akhir tahun sebelumnya. Totalnya sama dengan halaman Balance Sheet. */
export default function PositionView({ d, lang }: { d: Psak118; lang: Lang }) {
  const p = d.position, cols = p.has_compare ? 4 : 2;
  const [open, setOpen] = useState<Set<string>>(new Set());
  const keys = p.sections.flatMap(s => s.lines.map(l => l.key));
  const allOpen = keys.length > 0 && keys.every(k => open.has(k));
  const toggle = (k: string) => setOpen(x => { const s = new Set(x); if (s.has(k)) s.delete(k); else s.add(k); return s; });
  const values = (v: { amount: number; compare: number }, bold = false, className = '') => <><Money v={v.amount} bold className={className} />{p.has_compare && <><Money v={v.compare} bold={bold} className={className} /><Money v={v.amount - v.compare} bold={bold} className={className} /></>}</>;
  const total = (label: string, v: { amount: number; compare: number }, dark: boolean) => {
    const bg = `border-y border-neutral-400 ${dark ? 'bg-neutral-200' : 'bg-neutral-100'}`;
    return <tr className="text-neutral-900"><td className={`px-3 py-2.5 font-semibold ${bg}`}>{label}</td>{values(v, true, bg)}</tr>;
  };
  return (
    <Card bodyClass="pt-3" title={tx('position', lang)} hint="Compared with the end of last year. Accumulated depreciation is taken off the asset, and goodwill always has its own line."
      right={<button type="button" onClick={() => setOpen(allOpen ? new Set() : new Set(keys))} className={btnGhost}>{allOpen ? 'Hide accounts' : 'Show accounts'}</button>}>
      <div className="overflow-x-auto scrollbar-thin">
        <table className="w-full border-separate border-spacing-0 text-xs">
          <thead><tr className={thRowCls}><th className={`${thCls} !text-left`}>{tx('description', lang)}</th><th className={`${thCls} !text-right`}>{fmtDate(p.as_of)}</th>{p.has_compare && <><th className={`${thCls} !text-right`}>{fmtDate(p.compare_as_of)}</th><th className={`${thCls} !text-right`}>{tx('change', lang)}</th></>}</tr></thead>
          <tbody>
            {p.sections.map(s => (
              <React.Fragment key={s.key}>
                <tr><td colSpan={cols} className="px-3 pb-1.5 pt-4 text-sm font-semibold text-neutral-900">{tx(s.key, lang)}</td></tr>
                {!s.lines.length && <tr className={trCls}><td colSpan={cols} className="py-2 pl-[30px] pr-3 text-neutral-500">Nothing here yet.</td></tr>}
                {s.lines.map(l => (
                  <React.Fragment key={l.key}>
                    <tr className={`${trCls} cursor-pointer`} onClick={() => toggle(l.key)}>
                      <td className="px-3 py-2 text-neutral-900"><button type="button" aria-expanded={open.has(l.key)} className={`inline-flex items-center gap-1.5 rounded text-left ${focusCls}`}>{open.has(l.key) ? <ChevronDown size={13} className="shrink-0 text-neutral-500" /> : <ChevronRight size={13} className="shrink-0 text-neutral-500" />}{L(l, lang)}</button></td>
                      {values(l)}
                    </tr>
                    {open.has(l.key) && l.accounts.map((a, i) => <tr key={a.code ?? i} className={trCls}><td className="py-1.5 pl-[30px] pr-3 text-neutral-600">{a.code ? <AccountName code={a.code} name={a.name} range={d.period} /> : a.name}</td>{values(a, false, '!py-1.5')}</tr>)}
                  </React.Fragment>
                ))}
                {total(lang === 'id' ? `Jumlah ${tx(s.key, lang).toLowerCase()}` : `Total ${tx(s.key, lang).toLowerCase()}`, s, false)}
                {s.key === 'non_current_assets' && total(tx('assets', lang), p.totals.assets, true)}
                {s.key === 'non_current_liabilities' && total(tx('liabilities', lang), p.totals.liabilities, true)}
              </React.Fragment>
            ))}
            {total(tx('liabilities_and_equity', lang), p.totals.liabilities_and_equity, true)}
          </tbody>
        </table>
      </div>
    </Card>
  );
}
