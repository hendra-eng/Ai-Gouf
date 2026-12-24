'use client';

import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import Link from 'next/link';
import { ChevronDown, ChevronRight } from 'lucide-react';
import { useActiveClient } from '@/lib/activeClient';
import { kodeAkun, useKodeAkun } from '@/lib/accountCode';
import { fetchClosedYear, fetchClosedYears, type ClosedYear, type ClosedYearDetail } from '@/lib/fsStore';
import FsShell, { ErrorBlock, LoadingBlock, NoClient } from './FsShell';
import { Segmented, thCls, thRowCls, trCls } from './bs/BsMono';
import { fmtAmount, fmtDate } from './fsFormat';
import { Card, StatementSummary } from './ui/kit';
import { btnGhost, focusCls } from './ui/tokens';

// Laporan yang dibekukan saat tutup buku (fs_snapshot.py): angka terbit vs hitung ulang dari buku besar, dan akun yang
// mapping-nya sudah berubah sejak itu (tahun tertutup tetap memakai mapping lama).

const when = (iso?: string | null) => (iso ? new Date(iso).toLocaleString('en-GB', { day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : '');
const TOTALS: { key: keyof ClosedYear['totals']; label: string }[] = [
  { key: 'net_profit', label: 'Net profit' }, { key: 'revenue', label: 'Revenue' }, { key: 'assets', label: 'Total assets' },
  { key: 'liabilities', label: 'Total liabilities' }, { key: 'equity', label: 'Total equity' }, { key: 'ending_cash', label: 'Cash at year end' },
];
const td = 'px-4 py-2';
const num = `${td} text-right tabular-nums`;

export default function ClosedYearsClient() {
  const { activeClientId, hydrated } = useActiveClient();
  return (
    <FsShell title="Closed Years" subtitle="The statements exactly as they stood when each year was closed.">
      {!hydrated ? <LoadingBlock /> : !activeClientId ? <NoClient /> : <Body key={activeClientId} clientId={activeClientId} />}
    </FsShell>
  );
}

function Body({ clientId }: { clientId: string }) {
  const q = useQuery({ queryKey: ['fs', 'closed-years', clientId], queryFn: () => fetchClosedYears(clientId) });
  if (q.error) return <ErrorBlock message={(q.error as Error).message} />;
  if (!q.data) return <LoadingBlock />;
  const active = q.data.items.filter(y => y.status === 'active'), old = q.data.items.filter(y => y.status !== 'active');
  if (!q.data.items.length) {
    return (
      <div className="rounded-xl border border-dashed border-neutral-300 bg-white p-12 text-center">
        <p className="text-sm font-semibold text-neutral-900">No year has been closed yet</p>
        <p className="mt-1 text-xs font-medium text-neutral-500">When you close a year, its statements and account mapping are kept here.</p>
        <Link href="/year-end-closing" className={`${btnGhost} mt-4`}>Open Year-End Closing</Link>
      </div>
    );
  }
  const off = active.filter(y => y.matches === false);
  const moved = active.reduce((t, y) => t + (y.remapped_accounts ?? 0), 0);
  return (
    <>
      <StatementSummary
        status={{ ok: off.length === 0, label: off.length === 0 ? 'Matches the ledger' : 'Differs from the ledger' }}
        note={moved > 0 ? 'Some accounts have a different mapping today. Closed years keep the mapping they were published with; only the current year uses the new one.' : 'Changing the account mapping now does not alter these years.'}
      >
        {off.length ? `FY ${off.map(y => y.fiscal_year).join(', ')} no longer adds up to the published figures: journals dated in ${off.length === 1 ? 'that year' : 'those years'} have changed.`
          : active.length === 0 ? 'Every closed year has been reopened.'
          : `${active.length === 1 ? `FY ${active[0].fiscal_year} still adds` : `All ${active.length} closed years still add`} up to the figures published at closing.`}
      </StatementSummary>
      {active.map(y => <Year key={y.id} y={y} clientId={clientId} initial={active.length === 1} />)}
      {old.length > 0 && (
        <Card title="Earlier versions" hint="Kept when a year is reopened. They no longer drive any report." bodyClass="space-y-3 px-5 pb-5 pt-3">
          {old.map(y => <Year key={y.id} y={y} clientId={clientId} nested />)}
        </Card>
      )}
    </>
  );
}

function Year({ y, clientId, initial = false, nested = false }: { y: ClosedYear; clientId: string; initial?: boolean; nested?: boolean }) {
  const [open, setOpen] = useState(initial);
  const q = useQuery({ queryKey: ['fs', 'closed-year', clientId, y.id], queryFn: () => fetchClosedYear(clientId, y.id), enabled: open });
  const live = y.status === 'active';
  const head = (
    <button type="button" aria-expanded={open} onClick={() => setOpen(o => !o)} className={`flex w-full flex-wrap items-center gap-x-3 gap-y-1 rounded text-left ${focusCls}`}>
      {open ? <ChevronDown size={16} /> : <ChevronRight size={16} />}
      <span className="text-sm font-semibold text-neutral-900">FY {y.fiscal_year}{y.closing_revision ? `, version ${y.closing_revision + 1}` : ''}</span>
      <span className="text-xs text-neutral-500">{y.source === 'backfill' ? `Saved ${when(y.created_at)}, after it was already closed` : `Closed ${when(y.created_at)}${y.created_by_name ? ` by ${y.created_by_name}` : ''}`}</span>
      {live && y.matches === false && <span className="rounded-md bg-red-50 px-2 py-0.5 text-[11px] font-semibold text-red-700">Differs from the ledger</span>}
      {live && !!y.remapped_accounts && <span className="rounded-md bg-amber-50 px-2 py-0.5 text-[11px] font-semibold text-amber-800">{y.remapped_accounts} account{y.remapped_accounts === 1 ? '' : 's'} mapped differently today</span>}
      <span className="ml-auto text-xs tabular-nums text-neutral-900">Net profit {fmtAmount(y.totals.net_profit)}</span>
    </button>
  );
  return (
    <section className={nested ? 'rounded-lg border border-neutral-200 px-4 py-3' : 'card-elevated-md rounded-xl px-5 py-4'}>
      {head}
      {open && (
        <div className="mt-4 space-y-4">
          {!live && <p className="text-xs text-neutral-600">Reopened {when(y.superseded_at)}{y.superseded_by_name ? ` by ${y.superseded_by_name}` : ''}{y.superseded_reason ? `: ${y.superseded_reason}` : '.'}</p>}
          {y.source === 'backfill' && <p className="text-xs text-neutral-600">This year was closed before mappings were kept, so it uses the mapping in place on the day it was saved.</p>}
          <dl className="grid grid-cols-2 gap-x-8 gap-y-3 md:grid-cols-3 xl:grid-cols-6">
            {TOTALS.map(t => {
              const now = y.current_totals?.[t.key], diff = now === undefined ? 0 : now - y.totals[t.key];
              return (
                <div key={t.key}><dt className="text-[11px] text-neutral-500">{t.label}</dt><dd className="mt-0.5 text-sm font-semibold tabular-nums text-neutral-900">{fmtAmount(y.totals[t.key])}</dd>
                  {Math.abs(diff) >= 0.01 && <dd className="text-[11px] font-medium text-red-700">Now {fmtAmount(now)}</dd>}</div>
              );
            })}
          </dl>
          {live && <p className="flex flex-wrap gap-x-4 gap-y-1 text-xs">{[['profit-loss', 'Profit & Loss'], ['balance-sheet', 'Balance Sheet'], ['cash-flow', 'Cash Flow'], ['changes-in-equity', 'Changes in Equity']].map(([h, l]) => (
            <Link key={h} href={`/financial-statements/${h}`} className="font-medium text-primary hover:underline">Open {l}</Link>))}
            <span className="text-neutral-500">and choose a period in {y.fiscal_year}.</span></p>}
          {q.error ? <ErrorBlock message={(q.error as Error).message} /> : !q.data ? <p className="text-xs text-neutral-500">Loading accounts…</p> : <Accounts d={q.data} />}
        </div>
      )}
    </section>
  );
}

function Accounts({ d }: { d: ClosedYearDetail }) {
  useKodeAkun();
  const changed = d.accounts.filter(a => a.difference !== null && Math.abs(a.difference) >= 0.01), moved = d.accounts.filter(a => a.current_mapping);
  const [view, setView] = useState<'all' | 'changed' | 'moved'>(changed.length ? 'changed' : 'all');
  const rows = view === 'changed' ? changed : view === 'moved' ? moved : d.accounts;
  const live = d.status === 'active';
  return (
    <div>
      {live && (changed.length > 0 || moved.length > 0) && (
        <div className="mb-3"><Segmented value={view} onChange={setView} options={[['all', `All accounts (${d.accounts.length})`], ...(changed.length ? [['changed', `Amount differs (${changed.length})`]] : []), ...(moved.length ? [['moved', `Mapped differently (${moved.length})`]] : [])] as unknown as readonly (readonly ['all' | 'changed' | 'moved', string])[]} /></div>
      )}
      <div className="max-h-[480px] overflow-auto scrollbar-thin rounded-lg border border-neutral-200">
        <table className="w-full min-w-[760px] text-xs">
          <thead className="sticky top-0 bg-white"><tr className={thRowCls}><th className={`${thCls} text-left`}>Account</th><th className={`${thCls} text-left`}>Line when published</th><th className={`${thCls} text-right`}>Published</th>
            {live && <th className={`${thCls} text-right`}>Ledger now</th>}{live && <th className={`${thCls} text-right`}>Difference</th>}</tr></thead>
          <tbody>
            {rows.map(a => (
              <tr key={a.code} className={trCls}>
                <td className={td}><span className="font-mono text-[11px] text-neutral-500">{kodeAkun(a.code)}</span> <span className="text-neutral-900">{a.name}</span></td>
                <td className={td}>{a.mapping.line}{a.current_mapping && <span className="block text-[11px] text-amber-800">Today: {a.current_mapping.line}{a.current_mapping.section !== a.mapping.section ? ` (${a.current_mapping.section.replace(/_/g, ' ')})` : ''}</span>}</td>
                <td className={num}>{fmtAmount(a.published)}</td>
                {live && <td className={num}>{fmtAmount(a.current)}</td>}{live && <td className={`${num} ${a.difference ? 'font-semibold text-red-700' : ''}`}>{a.difference ? fmtAmount(a.difference) : '–'}</td>}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="mt-2 text-[11px] text-neutral-500">Balance sheet accounts show the balance at {fmtDate(d.period_end)}; income and cost accounts show the total for the year.</p>
    </div>
  );
}
