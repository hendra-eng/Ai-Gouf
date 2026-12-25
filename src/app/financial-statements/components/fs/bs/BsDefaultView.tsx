'use client';

import React, { useEffect, useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import { ChevronDown, ChevronRight, ChevronsDownUp, ChevronsUpDown, Database, ExternalLink, FileText, Landmark, Pause, Play, Wallet } from 'lucide-react';
import { CheckBanner, MappingNotice, WarningsPanel } from '../CheckBanner';
import { ErrorBlock, LoadingBlock } from '../FsShell';
import { useBsPeriod } from './BsPeriodFilter';
import { fmtAmount, fmtDate, glHref, todayIso } from '../fsFormat';
import {
  ASSET_SECTIONS, LIAB_SECTIONS, monthEnd, monthLabel, parts, pctChange, shiftYear,
  topMovers, useBsSeries, type MAccount, type MLine, type MSection, type Merged,
} from './bsData';
import { BsToolbar, Panel, Segmented, filterLabelCls, thCls, thRowCls, trCls, type ViewProps } from './BsMono';
import BalanceColumns, { BLOCKS, sideTotal, type BlockKey } from './BalanceColumns';
import { PeriodFilter } from '../ui/PeriodFilter';
import { TbCode, TbMismatch, TbPill } from '../TbLink';
import { Card, DrillPanel, Findings, KpiStrip, RatioScale, StatementSummary, idr, type Kpi } from '../ui/kit';
import { Timeline, Waterfall } from '../ui/charts';
import { FS, btnGhost } from '../ui/tokens';
import { bsTemplateReport, fmtLongDate } from '../statementTemplate';
import { useKodeAkun } from '@/lib/accountCode';

// (a) Balance Sheet default -- dashboard posisi keuangan: ringkasan, 4 angka utama yang
// mengatur grafik 12 bulan, neraca visual yang mengikuti bulan terpilih, penyebab
// perubahan, rasio kesehatan, lalu laporan lengkap.

const CUR = 0, PREV = 1, LY = 2;
const TREND_START = 3;   // index 3..13 = 11 akhir bulan sebelum End Date; bulan terakhir = CUR
const TREND_LY = 14;     // index 14..24 = tanggal yang sama setahun sebelumnya; terakhir = LY
const MONTH_IDX = [...Array.from({ length: 11 }, (_, i) => TREND_START + i), CUR];
const MONTH_LY_IDX = [...Array.from({ length: 11 }, (_, i) => TREND_LY + i), LY];
const LAST = 11;

/** "2026-01-01" -> "2025-12-31" (tanggal lokal, tanpa geser zona waktu). */
function dayBefore(d: string): string {
  const [y, m, dd] = parts(d);
  const t = new Date(y, m - 1, dd - 1);
  return `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, '0')}-${String(t.getDate()).padStart(2, '0')}`;
}

type Basis = 'open' | 'ly';
type Metric = 'assets' | 'liabilities' | 'equity' | 'workingCapital';
const KPI_ICON: Record<Metric, React.ElementType> = { assets: Database, liabilities: FileText, equity: Landmark, workingCapital: Wallet };
const METRICS: { id: Metric; label: string; color: string; upIsGood: boolean }[] = [
  { id: 'assets', label: 'Total assets', color: FS.own, upIsGood: true },
  { id: 'liabilities', label: 'Total liabilities', color: FS.owe, upIsGood: false },
  { id: 'equity', label: 'Total equity', color: FS.keep, upIsGood: true },
  { id: 'workingCapital', label: 'Working capital', color: FS.alt, upIsGood: true },
];

export default function BsDefaultView({ clientId, companyName, printedBy }: ViewProps) {
  // Start Date = saldo awal (sehari sebelumnya), End Date = posisi akhir.
  const period = useBsPeriod(todayIso());
  const { from, to } = period;
  const [basis, setBasis] = useState<Basis>('open');
  const opening = useMemo(() => dayBefore(from), [from]);
  const dates = useMemo(() => {
    const [y, m] = parts(to);
    const trend = Array.from({ length: 11 }, (_, i) => monthEnd(y, m - 11 + i));
    const trendLy = Array.from({ length: 11 }, (_, i) => monthEnd(y - 1, m - 11 + i));
    return [to, opening, shiftYear(to), ...trend, ...trendLy];
  }, [to, opening]);
  const { data, merged: m, loading, error } = useBsSeries(clientId, dates, period.valid);
  const snap = data?.snapshots.find(s => s.as_of === to);
  const company = data?.client.company_name ?? companyName;

  return (
    <div className="space-y-4">
      <PeriodFilter p={period} loading={loading}>
        <div className={filterLabelCls}>
          Compare with
          <Segmented value={basis} onChange={setBasis} options={[['open', 'Opening balance'], ['ly', 'Last year']] as const} />
        </div>
      </PeriodFilter>
      <BsToolbar
        filters={null}
        loading={loading}
        exportReady={!!m && period.valid}
        templateSheet={{ sheet: 'BS', asOf: to, from }}
        buildExport={() => bsTemplateReport(m!, [CUR, basis === 'open' ? PREV : LY], [fmtDate(to), basis === 'open' ? `Opening ${fmtDate(opening)}` : fmtDate(shiftYear(to))], {
          title: 'Statement of Financial Position (Balance Sheet)', fileBase: `Balance-Sheet-${from}_to_${to}`, companyName: company ?? '',
          subtitle: `As of ${fmtLongDate(to)}`, printedBy, period: { end: to }, compare: { a: CUR, b: basis === 'open' ? PREV : LY },
        })}
      />

      {!period.valid && <ErrorBlock message="The start date must be on or before the end date." />}
      {error && <ErrorBlock message={error} />}
      <MappingNotice meta={data?.client} />
      {loading && !m && <LoadingBlock />}
      {m && snap && (
        <>
          <CheckBanner ok={snap.check.balanced} failText={`Not balanced: a difference of ${fmtAmount(snap.check.difference)}, caused by journals whose debit and credit do not match.`} journals={snap.check.unbalanced_journals} />
          <Dashboard key={`${from}:${to}`} m={m} basis={basis} balanced={snap.check.balanced} from={from} warnings={data?.warnings ?? []} />
        </>
      )}
    </div>
  );
}

function Dashboard({ m, basis, balanced, from, warnings }: { m: Merged; basis: Basis; balanced: boolean; from: string; warnings: React.ComponentProps<typeof WarningsPanel>['warnings'] }) {
  const [metric, setMetric] = useState<Metric>('assets');
  const [month, setMonth] = useState(LAST);
  const [block, setBlock] = useState<BlockKey>('current_assets');
  const [focus, setFocus] = useState<{ key: string; n: number } | null>(null);
  const [playing, setPlaying] = useState(false);
  const [both, setBoth] = useState(false);

  // Putar 12 bulan dari awal; berhenti sendiri di bulan terakhir.
  useEffect(() => {
    if (!playing) return;
    if (month >= LAST) { setPlaying(false); return; }
    const t = setTimeout(() => setMonth(x => x + 1), 750);
    return () => clearTimeout(t);
  }, [playing, month]);
  const play = () => { if (playing) { setPlaying(false); return; } if (month >= LAST) setMonth(0); setPlaying(true); };
  const pickMonth = (i: number) => { setPlaying(false); setMonth(i); };

  const C = basis === 'open' ? PREV : LY;
  const cmpName = basis === 'open' ? `the opening balance (${fmtDate(m.dates[PREV])})` : `the same date last year`;
  const cmpShort = basis === 'open' ? 'vs opening' : 'vs last year';
  const def = METRICS.find(x => x.id === metric)!;
  const A = m.assets[CUR], L = m.liabilities[CUR], E = m.equity[CUR];
  const pA = pctChange(A, m.assets[C]);

  const kpis: Kpi[] = METRICS.map(x => ({ key: x.id, label: x.label, value: m[x.id][CUR], prev: m[x.id][C], suffix: cmpShort, upIsGood: x.upIsGood, icon: KPI_ICON[x.id] }));

  // Neraca visual mengikuti bulan yang dipilih di grafik / slider.
  const at = MONTH_IDX[month];
  const atPrev = month === LAST ? C : MONTH_LY_IDX[month];
  const atCmp = month === LAST ? cmpShort : 'vs same month last year';
  const scale = Math.max(1, ...MONTH_IDX.map(i => sideTotal(m, i)));
  const sec = m.sec(block), b = BLOCKS[block];
  const base = ASSET_SECTIONS.includes(block) ? m.assets[at] : m.le[at];

  return (
    <>
      <StatementSummary
        status={{ ok: balanced, label: balanced ? 'Balanced' : 'Not balanced', title: `Assets ${fmtAmount(A)}; liabilities plus equity ${fmtAmount(m.le[CUR])}` }}
        badge={<TbPill statement="balance_sheet" />}
        note={<>Position at {fmtDate(m.dates[CUR])}{pA !== null ? <>. Total assets {pA >= 0 ? 'grew' : 'shrank'} {Math.abs(pA).toFixed(1)}% from {cmpName}</> : null}.</>}
        meterTitle={E >= 0 ? 'Who funded the assets' : undefined}
        segments={E >= 0 ? [{ label: 'Lenders and suppliers', value: L, color: FS.owe }, { label: 'Owners', value: E, color: FS.keep }] : undefined}
        bars={E < 0 ? [{ label: 'Assets', value: A, color: FS.own }, { label: 'Liabilities', value: L, color: FS.owe }] : undefined}
      >
        {Math.abs(A) < 0.5 && Math.abs(L) < 0.5 ? 'There are no balances at this date yet.' : E >= 0
          ? <>The company owns {idr(A)} and owes {idr(L)}, so {idr(E)} belongs to the owners.</>
          : A >= 0 ? <>The company owes {idr(L)} but owns only {idr(A)}, a shortfall of {idr(-E)}.</> : <>Recorded assets are negative ({idr(A)}) while the company owes {idr(L)}. Check the cash and bank balances.</>}
      </StatementSummary>
      <TbMismatch statement="balance_sheet" />

      <WarningsPanel warnings={warnings} />

      <KpiStrip items={kpis} active={metric} onSelect={k => setMetric(k as Metric)} />

      <section className="card-elevated-md rounded-xl">
        <div className="p-5">
          <Timeline name={def.label} color={def.color} kind="balance" upIsGood={def.upIsGood} selected={month} onSelect={pickMonth} height={220}
            points={MONTH_IDX.map((i, k) => ({ label: monthLabel(m.dates[i]), value: m[metric][i], compare: m[metric][MONTH_LY_IDX[k]] }))} />
          <div className="mt-3 flex items-center gap-3 border-t border-neutral-200 pt-3 print:hidden">
            <button type="button" onClick={play} className={btnGhost} aria-label={playing ? 'Pause' : 'Play the last 12 months'}>{playing ? <Pause size={14} /> : <Play size={14} />} {playing ? 'Pause' : 'Play 12 months'}</button>
            <input type="range" min={0} max={LAST} value={month} onChange={e => pickMonth(Number(e.target.value))} aria-label="Month shown in the balance below" aria-valuetext={monthLabel(m.dates[at])} className="h-2 min-w-0 flex-1 cursor-pointer accent-[#0F7D4E]" />
            <span className="w-24 text-right text-sm font-semibold tabular-nums text-neutral-900">{monthLabel(m.dates[at])}</span>
          </div>
        </div>
      </section>

      <div className="grid items-stretch gap-4 xl:grid-cols-[minmax(0,1fr)_21rem]">
        <Card title={`The balance at ${fmtDate(m.dates[at])}`} hint="Both sides are always the same height. Click a block to see what is inside it.">
          <BalanceColumns m={m} i={at} scale={scale} selected={block} onSelect={setBlock} />
        </Card>
        <DrillPanel title={b.label} color={b.color} total={sec.v[at]} prev={sec.v[atPrev]} compareLabel={atCmp} upIsGood={!LIAB_SECTIONS.includes(block)}
          share={base > 0 ? `${((sec.v[at] / base) * 100).toFixed(1)}% of total` : undefined} emptyText="No balances at this date."
          lines={sec.lines.map(l => ({ key: l.key, label: l.label, value: l.v[at], prev: l.v[atPrev], accounts: l.accounts.map(a => ({ code: a.code, name: a.name, value: a.v[at] })) }))}
          range={{ start: `${m.dates[at].slice(0, 4)}-01-01`, end: m.dates[at] }} onShow={() => setFocus({ key: block, n: Date.now() })} />
      </div>

      <div className="grid items-stretch gap-4 xl:grid-cols-2">
        <WhatChanged m={m} C={C} cmpName={cmpName} from={basis === 'open' ? 'Opening' : 'Last year'} />
        <Health m={m} C={C} />
      </div>

      <Card title="Worth knowing"><Findings wide items={insights(m, C, cmpName)} /></Card>

      <DefaultTable m={m} cols={both ? [PREV, LY] : [C]} both={both} setBoth={setBoth} focus={focus} glRange={{ start: from, end: m.dates[CUR] }} />
    </>
  );
}

// ── Tabel ────────────────────────────────────────────────────────────

function Num({ v, bold, className = '' }: { v: number | null; bold?: boolean; className?: string }) {
  return (
    <td className={`px-3 py-1.5 text-right tabular-nums whitespace-nowrap ${bold ? 'font-semibold text-neutral-900' : 'text-neutral-800'} ${v !== null && v < -0.004 ? 'text-red-700' : ''} ${className}`}>
      {fmtAmount(v)}
    </td>
  );
}

function PctCell({ cur, prev, upIsGood = true }: { cur: number; prev: number; upIsGood?: boolean }) {
  const p = pctChange(cur, prev);
  if (p === null || Math.abs(p) < 0.05) return <td className="px-3 py-1.5 text-right text-xs tabular-nums text-neutral-500">{p === null ? '–' : '0.0%'}</td>;
  const good = (p > 0) === upIsGood;
  return (
    <td className={`px-3 py-1.5 text-right text-xs tabular-nums whitespace-nowrap ${good ? 'text-emerald-700' : 'text-red-700'}`}>
      {p > 0 ? '▲' : '▼'} {Math.abs(p).toFixed(1)}%
    </td>
  );
}

function ValueCells({ v, bold, upIsGood, cols, total }: { v: number[]; bold?: boolean; upIsGood?: boolean; cols: number[]; total: number }) {
  const share = total > 0 ? (v[CUR] / total) * 100 : null;
  return (
    <>
      <Num v={v[CUR]} bold={bold} className="font-semibold" />
      <td className="px-3 py-1.5 text-right tabular-nums text-neutral-600">
        {share === null ? '–' : (
          <span className="inline-flex items-center justify-end gap-2">
            <span className="hidden h-1.5 w-16 overflow-hidden rounded-full bg-neutral-300/60 md:inline-block"><span className="block h-full rounded-full" style={{ width: `${Math.min(100, Math.abs(share))}%`, background: share < 0 ? FS.neg : upIsGood === false ? FS.owe : FS.own }} /></span>
            <span className="w-12">{share.toFixed(1)}%</span>
          </span>
        )}
      </td>
      {cols.map(i => (
        <React.Fragment key={i}>
          <Num v={v[i]} bold={bold} />
          <Num v={v[CUR] - v[i]} bold={bold} />
          <PctCell cur={v[CUR]} prev={v[i]} upIsGood={upIsGood} />
        </React.Fragment>
      ))}
    </>
  );
}

function DefaultTable({ m, cols, both, setBoth, focus, glRange }: {
  m: Merged; cols: number[]; both: boolean; setBoth: (v: boolean) => void; focus: { key: string; n: number } | null; glRange: { start: string; end: string };
}) {
  useKodeAkun(); // re-render saat peta kode akun (Source Account Code) dimuat
  const total = m.assets[CUR];
  const span = 3 + cols.length * 3;
  const boxRef = useRef<HTMLDivElement>(null);
  // Posisi awal: grup Assets & Liabilities & Equity terbuka, tapi semua section di dalamnya
  // (Current/Non-current Assets, Current/Non-current Liabilities, Equity) tertutup.
  const [closed, setClosed] = useState<Set<string>>(() => new Set([...ASSET_SECTIONS, ...LIAB_SECTIONS, 'equity']));
  const [openLines, setOpenLines] = useState<Set<string>>(new Set());
  const toggle = (set: React.Dispatch<React.SetStateAction<Set<string>>>, k: string) => set(prev => {
    const n = new Set(prev);
    if (n.has(k)) n.delete(k); else n.add(k);
    return n;
  });
  // Tombol "Show in the statement": buka seksinya lalu gulir ke tabel.
  useEffect(() => {
    if (!focus) return;
    setClosed(prev => { const n = new Set(prev); [focus.key, 'g_assets', 'g_le'].forEach(k => n.delete(k)); return n; });
    boxRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }, [focus]);
  const allLineKeys = m.sections.flatMap(s => s.lines.map(l => `${s.key}:${l.key}`));
  const allOpen = openLines.size > 0 && openLines.size >= allLineKeys.length;

  const groups: { key: string; label: string; v: number[]; sections: string[] }[] = [
    { key: 'g_assets', label: 'Assets', v: m.assets, sections: ASSET_SECTIONS },
    { key: 'g_le', label: 'Liabilities & Equity', v: m.le, sections: [...LIAB_SECTIONS, 'equity'] },
  ];

  const accountRow = (a: MAccount, i: number, upIsGood: boolean) => (
    <tr key={`${a.code ?? 'calc'}-${i}`} className={trCls}>
      <td className="pl-14 pr-3 py-1">
        <span className="inline-flex items-center gap-2 min-w-0 text-neutral-500">
          {a.code ? <TbCode code={a.code} /> : <span className="rounded bg-neutral-200 px-1.5 text-[10px] font-semibold uppercase text-neutral-700">Auto</span>}
          <span className="truncate">{a.name}</span>
          {a.code && <Link href={glHref(a.code, glRange.start, glRange.end)} target="_blank" title="Open in General Ledger" className="hover:text-neutral-900"><ExternalLink size={12} /></Link>}
        </span>
      </td>
      <ValueCells cols={cols} total={total} v={a.v} upIsGood={upIsGood} />
    </tr>
  );

  const lineRow = (s: MSection, l: MLine, upIsGood: boolean) => {
    const k = `${s.key}:${l.key}`;
    const open = openLines.has(k);
    return (
      <React.Fragment key={k}>
        <tr className={`${trCls} cursor-pointer`} onClick={() => toggle(setOpenLines, k)}>
          <td className="pl-9 pr-3 py-1.5 text-neutral-800">
            <span className="inline-flex items-center gap-1">
              {open ? <ChevronDown size={13} className="text-neutral-500" /> : <ChevronRight size={13} className="text-neutral-500" />}
              {l.label}
            </span>
          </td>
          <ValueCells cols={cols} total={total} v={l.v} upIsGood={upIsGood} />
        </tr>
        {open && l.accounts.map((a, i) => accountRow(a, i, upIsGood))}
      </React.Fragment>
    );
  };

  return (
    <div ref={boxRef} className="scroll-mt-4">
    <Panel
      title="Full statement"
      bodyClass="p-3 pt-2"
      right={
        <div className="flex flex-wrap items-center gap-3 print:hidden">
          <label className="flex cursor-pointer items-center gap-2 !text-xs text-neutral-600"><input type="checkbox" checked={both} onChange={e => setBoth(e.target.checked)} className="accent-[#0F7D4E]" /> Show both comparisons</label>
          <button type="button" onClick={() => setOpenLines(allOpen ? new Set() : new Set(allLineKeys))} className={btnGhost}>
            {allOpen ? <ChevronsDownUp size={14} /> : <ChevronsUpDown size={14} />} {allOpen ? 'Collapse accounts' : 'Expand accounts'}
          </button>
        </div>
      }
    >
      <div className="overflow-x-auto scrollbar-thin">
        <table className="w-full border-separate border-spacing-0 text-xs" style={{ minWidth: both ? 1080 : 720 }}>
          <thead>
            <tr className={thRowCls}>
              <th className={thCls}>Account</th>
              <th className={thCls}>{fmtDate(m.dates[CUR])}</th>
              <th className={thCls}>% of assets</th>
              {cols.map(i => (
                <React.Fragment key={i}><th className={thCls}>{i === PREV ? `Opening, ${fmtDate(m.dates[PREV])}` : fmtDate(m.dates[LY])}</th><th className={thCls}>Change</th><th className={thCls}>Change %</th></React.Fragment>
              ))}
            </tr>
          </thead>
          <tbody>
            {groups.map(g => {
              const gOpen = !closed.has(g.key);
              return (
                <React.Fragment key={g.key}>
                  <tr className="cursor-pointer text-xs [&>td]:bg-neutral-200 [&>td]:text-neutral-900 [&>td]:shadow-[inset_0_-1px_0_#b4b4b4]" onClick={() => toggle(setClosed, g.key)}>
                    <td className="px-3 py-2 font-bold">
                      <span className="inline-flex items-center gap-1.5">{gOpen ? <ChevronDown size={15} /> : <ChevronRight size={15} />}{g.label}</span>
                    </td>
                    <ValueCells cols={cols} total={total} v={g.v} bold />
                  </tr>
                  {gOpen && g.sections.map(sk => {
                    const s = m.sec(sk);
                    const sOpen = !closed.has(sk);
                    const upIsGood = !LIAB_SECTIONS.includes(sk);
                    return (
                      <React.Fragment key={sk}>
                        <tr className={`${trCls} cursor-pointer`} onClick={() => toggle(setClosed, sk)}>
                          <td className="pl-6 pr-3 py-2 font-semibold text-neutral-900">
                            <span className="inline-flex items-center gap-1.5">{sOpen ? <ChevronDown size={14} /> : <ChevronRight size={14} />}{s.label || sk}</span>
                          </td>
                          <ValueCells cols={cols} total={total} v={s.v} bold upIsGood={upIsGood} />
                        </tr>
                        {sOpen && s.lines.length === 0 && (
                          <tr><td colSpan={span} className="pl-12 py-1.5 text-xs italic text-neutral-500">No balances</td></tr>
                        )}
                        {sOpen && s.lines.map(l => lineRow(s, l, upIsGood))}
                      </React.Fragment>
                    );
                  })}
                  <tr><td colSpan={span} className="h-3" /></tr>
                </React.Fragment>
              );
            })}
          </tbody>
        </table>
      </div>
    </Panel>
    </div>
  );
}

// ── Penyebab perubahan ───────────────────────────────────────────────

const CHANGE: { id: 'assets' | 'liabilities' | 'equity'; label: string; sections: string[]; color: string }[] = [
  { id: 'assets', label: 'Assets', sections: ASSET_SECTIONS, color: FS.own },
  { id: 'liabilities', label: 'Liabilities', sections: LIAB_SECTIONS, color: FS.owe },
  { id: 'equity', label: 'Equity', sections: ['equity'], color: FS.keep },
];

function WhatChanged({ m, C, cmpName, from }: { m: Merged; C: number; cmpName: string; from: string }) {
  const [id, setId] = useState<'assets' | 'liabilities' | 'equity'>('assets');
  const def = CHANGE.find(x => x.id === id)!;
  const v = m[id];
  const movers = topMovers(m, def.sections, C, CUR, 4);
  const other = v[CUR] - v[C] - movers.reduce((t, x) => t + x.delta, 0);
  // Untuk liabilitas, naik = kurang baik, jadi warnanya dibalik.
  const color = (d: number) => ((d >= 0) === (id !== 'liabilities') ? FS.own : FS.neg);
  return (
    <Card title="What changed?" hint={`The largest movements since ${cmpName}. Green helped, red did not.`}
      right={<Segmented value={id} onChange={setId} options={CHANGE.map(x => [x.id, x.label] as const)} />}>
      <Waterfall height={262} start={{ label: from, value: v[C], color: '#94A3B8' }} end={{ label: monthLabel(m.dates[CUR]), value: v[CUR], color: def.color }}
        steps={[...movers.map(x => ({ key: x.label, label: x.label, delta: x.delta, color: color(x.delta) })), ...(Math.abs(other) >= 0.5 ? [{ key: '~other', label: 'Other', delta: other, color: color(other) }] : [])]} />
    </Card>
  );
}

// ── Rasio kesehatan ──────────────────────────────────────────────────

function Health({ m, C }: { m: Merged; C: number }) {
  const ratio = (a: number[], b: number[], i: number) => (Math.abs(b[i]) < 0.005 ? null : a[i] / b[i]);
  const cr = m.currentRatio[CUR], crp = m.currentRatio[C];
  const de = m.equity[CUR] > 0 ? ratio(m.liabilities, m.equity, CUR) : null, dep = m.equity[C] > 0 ? ratio(m.liabilities, m.equity, C) : null;
  const er = ratio(m.equity, m.assets, CUR), erp = ratio(m.equity, m.assets, C);
  const x = (v: number | null) => (v === null ? '–' : `${v.toFixed(2)}×`), pc = (v: number | null) => (v === null ? '–' : `${(v * 100).toFixed(0)}%`);
  const top = (a: number | null, b: number | null, min: number) => Math.max(min, Math.ceil(Math.max(a ?? 0, b ?? 0) * 1.15));
  return (
    <Card title="Can the company meet its obligations?" hint="The dark mark shows the comparison date.">
      <div className="space-y-5 pt-1">
        <RatioScale label="Current ratio" color={FS.own} value={cr} prev={crp} text={x(cr)} prevText={x(crp)} max={top(cr, crp, 3)}
          help={cr === null ? 'There are no short-term liabilities to cover.' : `For every 1 rupiah due within a year there is ${cr.toFixed(2)} in short-term assets.${cr < 1 ? ' Below 1 means they do not cover each other.' : ''}`} />
        <RatioScale label="Debt to equity" color={FS.owe} value={de} prev={dep} text={x(de)} prevText={x(dep)} max={top(de, dep, 2)}
          help={de === null ? 'Not meaningful while equity is zero or negative.' : `The company uses ${de.toFixed(2)} of other people’s money for every 1 rupiah from the owners.`} />
        <RatioScale label="Equity share of assets" color={FS.keep} value={er} prev={erp} text={pc(er)} prevText={pc(erp)} max={1}
          help="The part of all assets the owners hold free of debt." />
      </div>
    </Card>
  );
}

function insights(m: Merged, C: number, cmpName: string): { tone: 'good' | 'bad' | 'flat'; text: string }[] {
  const out: { tone: 'good' | 'bad' | 'flat'; text: string }[] = [];
  const dA = m.assets[CUR] - m.assets[C];
  const top = topMovers(m, ASSET_SECTIONS, C, CUR, 3).filter(x => Math.sign(x.delta) === Math.sign(dA)).slice(0, 2);
  out.push(Math.abs(dA) < 0.5 ? { tone: 'flat', text: `Total assets are unchanged from ${cmpName}.` }
    : { tone: dA > 0 ? 'good' : 'bad', text: `Total assets ${dA > 0 ? 'rose' : 'fell'} by ${idr(Math.abs(dA))}${top.length ? `, mainly in ${top.map(x => x.label).join(' and ')}` : ''}.` });
  const wc = m.workingCapital, dW = wc[CUR] - wc[C];
  if (Math.abs(dW) >= 0.5) out.push({ tone: dW > 0 ? 'good' : 'bad', text: `Working capital ${dW > 0 ? 'improved' : 'declined'} by ${idr(Math.abs(dW))} to ${idr(wc[CUR])}.` });
  const dL = m.liabilities[CUR] - m.liabilities[C];
  const lt = topMovers(m, LIAB_SECTIONS, C, CUR, 3).find(x => Math.sign(x.delta) === Math.sign(dL));
  if (Math.abs(dL) >= 0.5) out.push({ tone: dL > 0 ? 'bad' : 'good', text: `Liabilities ${dL > 0 ? 'rose' : 'fell'} by ${idr(Math.abs(dL))}${lt ? `, led by ${lt.label}` : ''}.` });
  return out;
}
