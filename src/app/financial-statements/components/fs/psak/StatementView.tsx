'use client';

import React, { useMemo, useState } from 'react';
import { ArrowRight, ChevronDown, ChevronRight } from 'lucide-react';
import { L, type Lang, type MonthRow, type Presentation, type Psak118, type StatementRow } from '@/lib/psak118Store';
import { fmtAmount, fmtRp } from '../fsFormat';
import { Segmented, thCls, thRowCls, trCls } from '../bs/BsMono';
import { Card } from '../ui/kit';
import { btnGhost, focusCls } from '../ui/tokens';
import { AccountName, CAT_LABEL, CatDot, Money, SECTION_LABEL, monthLabel, tx } from './psakUi';

// Laporan laba rugi lima kategori sampai laba komprehensif, per periode atau per bulan, lalu jembatan dari laba operasi yang lama.

/** Subtotal yang belum ada di aturan lama. */
const NEW = new Set(['operating_profit', 'profit_before_financing_tax']);
type Vals = { amount: number; compare?: number | null; months?: number[] };
type Mode = 'total' | 'months';

export default function StatementView({ d, lang, show, onShow, onRules }: { d: Psak118; lang: Lang; show: Presentation; onShow: (v: Presentation) => void; onRules: () => void }) {
  const [open, setOpen] = useState<Set<string>>(new Set());
  const [picked, setMode] = useState<Mode>('total');
  const months = show === 'nature' ? d.months_nature : d.months;
  const mode: Mode = months ? picked : 'total';
  const st = show === 'nature' ? d.statement_nature : d.statement;
  const rows: (StatementRow | MonthRow)[] = mode === 'months' ? months!.rows : st.rows;
  const lines = useMemo(() => rows.flatMap(r => (r.type === 'line' ? [r.key] : [])), [rows]);
  const cmp = d.has_compare && mode === 'total', cols = mode === 'months' ? months!.columns.length + 2 : cmp ? 4 : 2;
  const toggle = (k: string) => setOpen(p => { const s = new Set(p); if (s.has(k)) s.delete(k); else s.add(k); return s; });
  const allOpen = lines.length > 0 && lines.every(k => open.has(k));
  const c = d.comprehensive;
  // Di tampilan per bulan, kolom pertama tetap terlihat saat digeser ke kanan.
  const pin = mode === 'months' ? 'sticky left-0 z-[1] min-w-60 max-w-80' : '';

  const values = (v: Vals, bold = false, className = '') => (mode === 'months'
    ? <>{(v.months ?? []).map((m, i) => <Money key={i} v={m} bold={bold} className={className} />)}<Money v={v.amount} bold className={className} /></>
    : <><Money v={v.amount} bold className={className} />{cmp && <><Money v={v.compare} bold={bold} className={className} /><Money v={v.amount - (v.compare ?? 0)} bold={bold} className={className} /></>}</>);
  const total = (key: string, label: React.ReactNode, v: Vals, dark: boolean) => {
    const bg = `border-y border-neutral-400 ${dark ? 'bg-neutral-200' : 'bg-neutral-100'}`;
    return <tr key={key} className="text-neutral-900"><td className={`px-3 py-2.5 font-semibold ${bg} ${pin}`}>{label}</td>{values(v, true, bg)}</tr>;
  };
  const line = (key: string, label: string, v: Vals, accounts: ({ code: string; name: string; review?: boolean } & Vals)[]) => {
    const isOpen = open.has(key);
    return (
      <React.Fragment key={key}>
        <tr className={`${trCls} cursor-pointer`} onClick={() => toggle(key)}>
          <td className={`bg-white py-2 pl-3 pr-3 text-neutral-900 ${pin}`}>
            <button type="button" aria-expanded={isOpen} className={`inline-flex items-center gap-1.5 rounded text-left ${focusCls}`}>
              {isOpen ? <ChevronDown size={13} className="shrink-0 text-neutral-500" /> : <ChevronRight size={13} className="shrink-0 text-neutral-500" />}{label}
              {accounts.some(a => a.review) && <span className="rounded bg-amber-100 px-1.5 text-[10px] font-semibold text-amber-900 print:hidden">Check</span>}
            </button>
          </td>
          {values(v)}
        </tr>
        {isOpen && accounts.map(a => (
          <tr key={a.code} className={trCls}>
            <td className={`bg-white py-1.5 pl-[30px] pr-3 text-neutral-600 ${pin}`}><AccountName code={a.code} name={a.name} range={d.period} />{a.review && <span className="ml-2 rounded bg-amber-100 px-1.5 text-[10px] font-semibold text-amber-900 print:hidden">Check</span>}</td>
            {values(a, false, '!py-1.5')}
          </tr>
        ))}
      </React.Fragment>
    );
  };

  return (
    <div className="space-y-4">
      <Card bodyClass="pt-3" title={tx('statement', lang)} hint="Amounts in brackets reduce the profit. Click a line to see its accounts."
        right={<>
          <Segmented value={show} onChange={onShow} options={[['function', 'By function'], ['nature', 'By type of cost']] as const} />
          {months && <Segmented value={mode} onChange={setMode} options={[['total', 'Total'], ['months', 'Per month']] as const} />}
          <button type="button" onClick={() => setOpen(allOpen ? new Set() : new Set(lines))} className={btnGhost}>{allOpen ? 'Hide accounts' : 'Show accounts'}</button>
        </>}>
        <div className="overflow-x-auto scrollbar-thin">
          <table className="w-full border-separate border-spacing-0 text-xs">
            <thead>
              <tr className={thRowCls}>
                <th className={`${thCls} bg-neutral-300 !text-left ${pin}`}>{tx('description', lang)}</th>
                {mode === 'months' ? <>{months!.columns.map(m => <th key={m} className={`${thCls} !text-right`}>{monthLabel(m, lang)}</th>)}<th className={`${thCls} !text-right`}>{tx('total', lang)}</th></>
                  : <><th className={`${thCls} !text-right`}>{tx('thisPeriod', lang)}</th>{cmp && <><th className={`${thCls} !text-right`}>{tx('lastYear', lang)}</th><th className={`${thCls} !text-right`}>{tx('change', lang)}</th></>}</>}
              </tr>
            </thead>
            <tbody>
              {rows.map((r, i) => {
                if (r.type === 'category') return (
                  <React.Fragment key={`c-${r.key}`}>
                    <tr><td colSpan={cols} className="px-3 pb-1.5 pt-4"><span className="sticky left-3 inline-flex items-center gap-2 text-sm font-semibold text-neutral-900"><CatDot c={r.key} />{L(r, lang)}</span></td></tr>
                    {rows[i + 1]?.type !== 'line' && <tr className={trCls}><td colSpan={cols} className="py-2 pl-[30px] pr-3 text-neutral-500">No income or expenses in this category.</td></tr>}
                  </React.Fragment>
                );
                if (r.type === 'sum') return <tr key={r.key} className={`${trCls} font-semibold`}><td className={`bg-white py-2 pl-[30px] pr-3 text-neutral-900 ${pin}`}>{L(r, lang)}</td>{values(r, true)}</tr>;
                if (r.type === 'subtotal') return total(r.key, <>{L(r, lang)}{NEW.has(r.key) && <span className="ml-2 inline-block rounded bg-primary px-1.5 py-px align-[1px] text-[10px] font-semibold text-white print:hidden">New</span>}</>, r, r.required);
                return line(r.key, L(r, lang), r, r.accounts);
              })}
              {mode === 'total' && <>
                <tr><td colSpan={cols} className="px-3 pb-1.5 pt-4 text-sm font-semibold text-neutral-900">{tx('oci', lang)}</td></tr>
                {!c.groups.length && <tr className={trCls}><td colSpan={cols} className="py-2 pl-[30px] pr-3 text-neutral-500">{tx('noOci', lang)}.</td></tr>}
                {c.groups.map(g => line(`oci:${g.key}`, L(g, lang), g, g.accounts))}
                {c.groups.length > 0 && total('oci', tx('totalOci', lang), c.oci, false)}
                {total('comprehensive', tx('comprehensive', lang), c.total, true)}
              </>}
              <tr className="text-neutral-600"><td className={`bg-white px-3 py-2.5 italic ${pin}`}>{tx('opdai', lang)}</td>{values(mode === 'months' ? months!.opdai : st.summary.opdai, false, 'italic')}</tr>
            </tbody>
          </table>
        </div>
        {show !== d.settings.profile.presentation && <p className="border-t border-neutral-200 px-5 py-3 text-[11px] text-neutral-600">You are looking at the other layout. The report of this company is set to {d.settings.profile.presentation === 'nature' ? 'by type of cost' : 'by function'}. Change it under Rules.</p>}
      </Card>

      <Bridge d={d} onRules={onRules} />
    </div>
  );
}

function Bridge({ d, onRules }: { d: Psak118; onRules: () => void }) {
  const { old, new: now, moved } = d.bridge, diff = now - old;
  const row = 'flex items-baseline justify-between gap-4 text-xs';
  return (
    <Card title="Why operating profit is different now" right={d.can_edit && <button type="button" onClick={onRules} className={btnGhost}>Change the rules</button>}
      hint={Math.abs(diff) < 0.5 && !moved.length ? 'Nothing moved: operating profit is the same as on the Profit & Loss page.' : 'The profit itself does not change. These accounts only moved to another part of the report.'}>
      <div className={`${row} border-b border-neutral-400 pb-2 font-semibold text-neutral-900`}><span>Operating profit on the Profit &amp; Loss page</span><span className="tabular-nums">{fmtRp(old)}</span></div>
      <ul className="divide-y divide-neutral-200">
        {moved.map(m => (
          <li key={`${m.code}-${m.to}`} className="py-2.5">
            <div className={row}>
              <span className="min-w-0 text-neutral-900"><AccountName code={m.code} name={m.name} range={d.period} /></span>
              <span className={`shrink-0 font-semibold tabular-nums ${m.effect < 0 ? 'text-red-700' : 'text-emerald-700'}`}>{m.effect > 0 ? '+' : ''}{fmtAmount(m.effect)}</span>
            </div>
            <p className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[11px] text-neutral-500">
              <span>{SECTION_LABEL[m.from] ?? m.from}</span><ArrowRight size={11} /><span className="inline-flex items-center gap-1.5 font-medium text-neutral-800"><CatDot c={m.to} />{CAT_LABEL[m.to]}</span><span>{m.reason}</span>
            </p>
          </li>
        ))}
      </ul>
      <div className={`${row} border-t border-neutral-400 pt-2 font-semibold text-neutral-900`}><span>Operating profit under PSAK 118</span><span className="tabular-nums">{fmtRp(now)}</span></div>
    </Card>
  );
}
