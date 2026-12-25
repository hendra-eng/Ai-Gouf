'use client';

import React, { useEffect, useMemo, useRef, useState } from 'react';
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import Link from 'next/link';
import { ChevronDown, ChevronRight, ExternalLink, History, Landmark, Printer, TrendingDown, TrendingUp } from 'lucide-react';
import { useActiveClient } from '@/lib/activeClient';
import { useAuth } from '@/lib/auth';
import { fetchChangesInEquity, type ChangesInEquity, type EquityRow, type PeriodQuery } from '@/lib/fsStore';
import type { PrintColumn, PrintReport, PrintRow, PrintRowStyle } from '@/lib/printExport';
import FsShell, { ErrorBlock, LoadingBlock, NoClient } from './FsShell';
import DownloadMenu from './DownloadMenu';
import { CheckBanner, MappingNotice, WarningsPanel } from './CheckBanner';
import { fmtAmount, fmtDate, glHref, todayIso } from './fsFormat';
import { useKodeAkun } from '@/lib/accountCode';
import { BsDropdown, thCls, thRowCls, trCls } from './bs/BsMono';
import { useBsPeriod } from './bs/BsPeriodFilter';
import { pctChange } from './bs/bsData';
import { Num } from './pl/PlUi';
import { PeriodFilter } from './ui/PeriodFilter';
import { TbCode, TbMismatch, TbPill } from './TbLink';
import { Card, Change, DrillPanel, Findings, FsActions, KpiStrip, StatementSummary, idr, type DrillLine, type Kpi } from './ui/kit';
import { Waterfall } from './ui/charts';
import { FS, btnIcon, focusCls } from './ui/tokens';

// Task Plan 18 -- Statement of Changes in Equity: saldo awal komponen
// ekuitas + mutasi (setoran modal, prive/dividen, laba periode, transfer ke
// saldo laba, OCI, penyesuaian) = saldo akhir, direkonsiliasi ke Balance Sheet.

function rowLabel(label: string): string {
  // "Balance as at 2026-01-01" -> tanggal ramah baca
  return label.replace(/(\d{4}-\d{2}-\d{2})/, m => fmtDate(m));
}

function buildReport(d: ChangesInEquity, company: string, printedBy?: string): PrintReport {
  const columns: PrintColumn[] = [{ key: 'desc', header: 'Description', width: 44 }];
  d.components.forEach(c => columns.push({ key: c.key, header: c.label, type: 'money', width: 18 }));
  columns.push({ key: 'total', header: 'Total Equity', type: 'money', width: 18 });
  const rows: PrintRow[] = [];
  const styles: (PrintRowStyle | undefined)[] = [];
  d.rows.forEach(r => {
    rows.push({ desc: rowLabel(r.label), ...r.values, total: r.total });
    styles.push(r.type === 'movement' ? undefined : 'total');
  });
  return {
    title: 'Statement of Changes in Equity', fileBase: `Changes-in-Equity-${d.period.start}_${d.period.end}`,
    companyName: company, subtitle: `Period ${d.period_info.label}`, orientation: 'landscape', printedBy,
    table: { columns, rows, rowStyles: styles },
  };
}

type Finding = { tone: 'good' | 'bad' | 'flat'; text: string };

export default function EquityClient() {
  const { activeClientId, hydrated } = useActiveClient();
  const { user } = useAuth();
  const period = useBsPeriod(todayIso());
  const query = useMemo<PeriodQuery>(() => ({ period_type: 'custom', start_date: period.from, end_date: period.to, compare: 'none' }), [period.from, period.to]);

  const fsQuery = useQuery({
    queryKey: ['fs', 'changes-in-equity', activeClientId, query],
    queryFn: ({ signal }) => fetchChangesInEquity(activeClientId!, query, signal),
    enabled: hydrated && !!activeClientId && period.valid,
    placeholderData: keepPreviousData,
  });
  const data: ChangesInEquity | null = fsQuery.data ?? null;
  const loading = fsQuery.isFetching && (fsQuery.isPlaceholderData || !fsQuery.data);
  const error = fsQuery.error ? (fsQuery.error as Error).message : null;
  const company = data?.client.company_name ?? '';

  return (
    <FsShell title="Changes in Equity" subtitle="How the owners’ share of the company moved from the first day to the last.">
      {!hydrated ? <LoadingBlock /> : !activeClientId ? <NoClient /> : (
        <>
          <PeriodFilter p={period} loading={loading} />
          <FsActions>
            <button type="button" onClick={() => window.print()} className={btnIcon} title="Print" aria-label="Print"><Printer size={15} /></button>
            <DownloadMenu variant="mono" disabled={!data || loading} build={() => buildReport(data!, company, user?.nama || user?.username)} />
          </FsActions>
          {error && <ErrorBlock message={error} />}
          <MappingNotice meta={data?.client} />
          {loading && !data && <LoadingBlock />}
          {data && (
            <div className={`space-y-4 motion-safe:transition-opacity ${loading ? 'opacity-60' : ''}`}>
              <Dashboard key={`${data.period.start}:${data.period.end}:${data.client.management_client_id}`} d={data} />
            </div>
          )}
        </>
      )}
    </FsShell>
  );
}

const ALL = 'total';

function Dashboard({ d }: { d: ChangesInEquity }) {
  const opening = d.rows.find(r => r.type === 'opening');
  const closing = d.rows.find(r => r.type === 'closing');
  const moves = d.rows.filter(r => r.type === 'movement');
  const live = moves.filter(r => Math.abs(r.total) >= 0.5 || Object.values(r.values).some(v => Math.abs(v) >= 0.5));
  const biggest = [...live].sort((a, b) => Math.abs(b.total) - Math.abs(a.total));
  const [comp, setCompRaw] = useState<string>(ALL);
  const [sel, setSel] = useState<string>(biggest[0]?.key ?? '');
  const [focus, setFocus] = useState<{ key: string; n: number } | null>(null);

  // Ganti komponen -> pilih langkah terbesar di komponen itu, supaya rinciannya tidak kosong.
  const setComp = (k: string) => {
    setCompRaw(k);
    const v = (r: EquityRow) => Math.abs(k === ALL ? r.total : r.values[k] ?? 0);
    const cur = live.find(r => r.key === sel);
    if (!cur || v(cur) < 0.5) { const best = [...live].sort((a, b) => v(b) - v(a))[0]; if (best) setSel(best.key); }
  };
  const of = (r: EquityRow | undefined) => (!r ? 0 : comp === ALL ? r.total : r.values[comp] ?? 0);
  const o = opening?.total ?? 0, c = closing?.total ?? 0, net = c - o;
  const p = pctChange(c, o);
  const added = live.reduce((t, r) => t + Math.max(0, r.total), 0), taken = live.reduce((t, r) => t + Math.min(0, r.total), 0);
  const comps = d.components.filter(x => [opening, closing, ...live].some(r => Math.abs(r?.values[x.key] ?? 0) >= 0.5));
  const compName = comp === ALL ? 'Total equity' : comps.find(x => x.key === comp)?.label ?? '';
  const row = moves.find(r => r.key === sel);
  const drill: DrillLine[] = row ? comps.filter(x => comp === ALL || x.key === comp).map(x => ({ key: x.key, label: x.label, value: row.values[x.key] ?? 0, accounts: (row.accounts[x.key] ?? []).map(a => ({ code: a.code, name: a.name, value: a.amount })) })) : [];
  const max = Math.max(1, ...comps.flatMap(x => [Math.abs(opening?.values[x.key] ?? 0), Math.abs(closing?.values[x.key] ?? 0)]));

  const findings: Finding[] = [];
  const up = biggest.find(r => r.total > 0), down = biggest.find(r => r.total < 0);
  if (up) findings.push({ tone: 'good', text: `The largest increase came from ${lower(up.label)}: ${idr(up.total)}.` });
  if (down) findings.push({ tone: 'flat', text: `The largest decrease came from ${lower(down.label)}: ${idr(-down.total)}.` });
  if (added > 0.5 && taken < -0.5) findings.push({ tone: -taken > added ? 'bad' : 'flat', text: `For every 100 rupiah added to equity, ${((-taken / added) * 100).toFixed(0)} rupiah left again.` });
  const main = [...comps].sort((a, b) => Math.abs(closing?.values[b.key] ?? 0) - Math.abs(closing?.values[a.key] ?? 0))[0];
  if (main && c > 0.5) findings.push({ tone: 'flat', text: `${main.label} is the largest part of closing equity, at ${(((closing?.values[main.key] ?? 0) / c) * 100).toFixed(0)}%.` });
  if (c < 0) findings.push({ tone: 'bad', text: 'Equity is negative: the company owes more than it owns.' });

  const kpis: Kpi[] = [
    { key: 'open', label: 'Opening equity', value: o, icon: History, sub: `At ${fmtDate(d.period.start)}` },
    { key: 'up', label: 'Added', value: added, icon: TrendingUp, sub: 'Profit, capital and other increases' },
    { key: 'down', label: 'Taken out', value: taken, icon: TrendingDown, sub: 'Losses, dividends and other decreases' },
    { key: 'close', label: 'Closing equity', value: c, icon: Landmark, prev: o, suffix: 'vs opening' },
  ];

  return (
    <>
      <StatementSummary
        badge={<TbPill statement="changes_in_equity" />}
        status={{ ok: d.check.reconciled, label: d.check.reconciled ? 'Matches the Balance Sheet' : 'Does not match the Balance Sheet', title: `Equity on the Balance Sheet: ${fmtAmount(d.check.balance_sheet_equity)}` }}
        note={<>{fmtDate(d.period.start)} – {fmtDate(d.period.end)}{p !== null ? <>, a change of {p > 0 ? '+' : ''}{p.toFixed(1)}%</> : null}.</>}
        meterTitle="Owners’ equity"
        bars={[{ label: 'At the start', value: o, color: FS.rest }, { label: 'At the end', value: c, color: FS.keep }]}
      >
        {Math.abs(net) < 0.5 ? <>The owners’ share is unchanged at {idr(c)}.</> : <>The owners’ share {net > 0 ? 'grew' : 'shrank'} by {idr(Math.abs(net))} to {idr(c)}.</>}
      </StatementSummary>
      <TbMismatch statement="changes_in_equity" />

      <CheckBanner ok={d.check.reconciled} failText={`Not reconciled with the Balance Sheet: a difference of ${fmtAmount(d.check.difference)}.`} />
      <WarningsPanel warnings={d.warnings} />
      <KpiStrip items={kpis} />

      <div className="grid items-stretch gap-4 xl:grid-cols-[minmax(0,1fr)_21rem]">
        <Card title="From opening to closing" hint="Click a step to see which accounts are behind it."
          right={comps.length > 1 && (
            <BsDropdown align="right" value={comp} onChange={setComp} options={[{ value: ALL, label: 'All components' }, ...comps.map(x => ({ value: x.key, label: x.label }))]} />
          )}>
          {live.length === 0
            ? <p className="py-16 text-center text-xs text-neutral-500">No equity movements in this period.</p>
            : <Waterfall height={300} selected={sel} onSelect={setSel}
                start={{ label: 'Opening', value: of(opening), color: '#94A3B8' }} end={{ label: 'Closing', value: of(closing), color: FS.keep }}
                steps={live.map(r => ({ key: r.key, label: r.label, delta: of(r), color: of(r) < 0 ? FS.owe : FS.own }))} />}
        </Card>
        {row
          ? <DrillPanel title={row.label} color={of(row) < 0 ? FS.owe : FS.own} total={of(row)} share={compName} lines={drill} range={d.period} onShow={() => setFocus({ key: row.key, n: Date.now() })} />
          : <Card title="Details"><p className="py-8 text-center text-xs text-neutral-500">Nothing moved in this period.</p></Card>}
      </div>

      <div className="grid items-stretch gap-4 xl:grid-cols-2">
        <Card title="What equity is made of" hint="Light bar: opening. Solid bar: closing. Click a component to follow it in the chart above.">
          <ul className="-mx-2 space-y-1">
            {comps.length === 0 && <li className="px-2 py-6 text-center text-xs text-neutral-500">No equity balances yet.</li>}
            {comps.map(x => {
              const a = opening?.values[x.key] ?? 0, b = closing?.values[x.key] ?? 0, on = comp === x.key;
              return (
                <li key={x.key}>
                  <button type="button" aria-pressed={on} onClick={() => setComp(on ? ALL : x.key)} className={`block w-full rounded-lg px-2 py-2 text-left transition-colors ${on ? 'bg-neutral-100' : 'hover:bg-neutral-50'} ${focusCls}`}>
                    <span className="flex items-baseline justify-between gap-3 text-xs"><span className="font-medium text-neutral-800">{x.label}</span><span className={`font-semibold tabular-nums ${b < -0.004 ? 'text-red-700' : 'text-neutral-900'}`}>{idr(b)}</span></span>
                    {[[a, 0.35], [b, 1]].map(([v, op], k) => <span key={k} className="mt-1 block h-2 rounded-sm bg-neutral-100"><span className="block h-full rounded-sm" style={{ width: `${(Math.abs(v) / max) * 100}%`, background: v < 0 ? FS.neg : FS.keep, opacity: op }} /></span>)}
                    <span className="mt-1 block"><Change cur={b} prev={a} suffix="vs opening" /></span>
                  </button>
                </li>
              );
            })}
          </ul>
        </Card>
        <Card title="Worth knowing">{findings.length ? <Findings items={findings} /> : <p className="py-4 text-xs text-neutral-500">No equity movements in this period.</p>}</Card>
      </div>

      <EquityTable d={d} focus={focus} />
    </>
  );
}

const lower = (t: string) => (/^[A-Z]{2}/.test(t) ? t : t.charAt(0).toLowerCase() + t.slice(1));

// ── Tabel ────────────────────────────────────────────────────────────

function EquityTable({ d: data, focus }: { d: ChangesInEquity; focus: { key: string; n: number } | null }) {
  useKodeAkun(); // re-render saat peta kode akun (Source Account Code) dimuat
  const [open, setOpen] = useState<Set<string>>(new Set());
  const boxRef = useRef<HTMLDivElement>(null);
  const toggle = (k: string) => setOpen(p => { const n = new Set(p); if (n.has(k)) n.delete(k); else n.add(k); return n; });
  // Tombol "Show in the statement": buka barisnya lalu gulir ke tabel.
  useEffect(() => {
    if (!focus) return;
    setOpen(prev => new Set(prev).add(focus.key));
    boxRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }, [focus]);
  return (
    <div ref={boxRef} className="scroll-mt-4">
      <Card title="Full statement" hint="Click a row to see the accounts behind it. Columns follow the equity component set in Mapping." bodyClass="p-3">
        <div className="overflow-x-auto scrollbar-thin">
                  <table className="w-full border-separate border-spacing-0 text-xs" style={{ minWidth: 760 }}>
                    <thead>
                      <tr className={thRowCls}>
                        <th className={`${thCls} pl-8 text-left`}>Description</th>
                        {data.components.map(c => <th key={c.key} className={`${thCls} text-right`}>{c.label}</th>)}
                        <th className={`${thCls} text-right`}>Total Equity</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.rows.map(r => {
                        const strong = r.type !== 'movement';
                        const drill = Object.values(r.accounts).some(l => l.length > 0);
                        const isOpen = open.has(r.key);
                        const chevron = drill
                          ? (isOpen ? <ChevronDown size={14} className="text-neutral-500" /> : <ChevronRight size={14} className="text-neutral-500" />)
                          : <span className="w-[14px]" />;
                        return (
                          <React.Fragment key={r.key}>
                            <tr
                              className={strong
                                ? `text-xs [&>td]:bg-neutral-200 [&>td]:shadow-[inset_0_-1px_0_#171717,inset_0_1px_0_#171717] ${drill ? 'cursor-pointer' : ''}`
                                : `${trCls} ${drill ? 'cursor-pointer' : ''}`}
                              onClick={drill ? () => toggle(r.key) : undefined}
                            >
                              <td className={`px-3 ${strong ? 'py-2.5 font-bold' : 'py-2'} whitespace-nowrap text-neutral-900`}>
                                <span className="inline-flex items-center gap-1.5">{chevron}{rowLabel(r.label)}</span>
                              </td>
                              {data.components.map(c => <Num key={c.key} v={r.values[c.key]} bold={strong} className="py-2" />)}
                              <Num v={r.total} bold={strong} className="py-2" />
                            </tr>
                            {isOpen && data.components.filter(c => r.accounts[c.key]?.length).flatMap(c =>
                              r.accounts[c.key].map((a, i) => (
                                <tr key={`${r.key}-${c.key}-${a.code ?? 'auto'}-${i}`} className={trCls}>
                                  <td className="pl-14 pr-3 py-1 whitespace-nowrap">
                                    <span className="inline-flex items-center gap-2 min-w-0 text-neutral-500">
                                      {a.code ? <TbCode code={a.code} /> : <span className="rounded bg-neutral-200 px-1.5 text-[10px] font-semibold uppercase text-neutral-700">Auto</span>}
                                      <span className="truncate">{a.name}</span>
                                      {a.code && (
                                        <Link href={glHref(a.code, data.period.start, data.period.end)} target="_blank" title="Open in General Ledger" onClick={e => e.stopPropagation()} className="hover:text-neutral-900">
                                          <ExternalLink size={12} />
                                        </Link>
                                      )}
                                    </span>
                                  </td>
                                  {data.components.map(cc => (cc.key === c.key ? <Num key={cc.key} v={a.amount} className="py-1" /> : <td key={cc.key} className="px-3 py-1" />))}
                                  <Num v={a.amount} className="py-1" />
                                </tr>
                              ))
                            )}
                          </React.Fragment>
                        );
                      })}
                    </tbody>
                  </table>
        </div>
      </Card>
    </div>
  );
}
