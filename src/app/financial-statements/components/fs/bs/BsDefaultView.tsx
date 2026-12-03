'use client';

import React, { useMemo, useState } from 'react';
import Link from 'next/link';
import { Bar, BarChart, Cell, LabelList, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { BarChart3, ChevronDown, ChevronRight, ChevronsDownUp, ChevronsUpDown, Database, ExternalLink, FileText, Lightbulb, PieChart } from 'lucide-react';
import { CheckBanner, WarningsPanel } from '../CheckBanner';
import { ErrorBlock, LoadingBlock } from '../FsShell';
import { inputCls } from './BsMono';
import { fmtAmount, fmtDate, glHref, startOfYear, todayIso } from '../fsFormat';
import {
  ASSET_SECTIONS, BS_COLORS, LIAB_SECTIONS, fmtCompact, monthEnd, monthLabel, parts, pctChange, prevMonthEnd, shiftYear,
  topMovers, useBsSeries, type MAccount, type MLine, type MSection, type Merged,
} from './bsData';
import { BsDropdown, BsToolbar, ChartTooltip, Delta, KpiCard, KpiRow, Panel, Segmented, filterLabelCls, thCls, thRowCls, trCls, type ViewProps } from './BsMono';
import { bsTemplateReport, fmtLongDate } from '../statementTemplate';
import { kodeAkun, useKodeAkun } from '@/lib/accountCode';

// (a) Balance Sheet default -- posisi per tanggal vs akhir bulan lalu & tanggal
// yang sama tahun lalu, ringkasan varians (waterfall), trend 12 bulan & insight.

const CUR = 0, PREV = 1, LY = 2;

/** "2026-01-01" -> "2025-12-31" (tanggal lokal, tanpa geser zona waktu). */
function dayBefore(d: string): string {
  const [y, m, dd] = parts(d);
  const t = new Date(y, m - 1, dd - 1);
  return `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, '0')}-${String(t.getDate()).padStart(2, '0')}`;
}
const TREND_START = 3; // index 3..13 = 11 akhir bulan sebelumnya, lalu CUR

type Metric = 'assets' | 'liabilities' | 'equity';
const METRICS: { id: Metric; label: string; sections: string[] }[] = [
  { id: 'assets', label: 'Total Assets', sections: ASSET_SECTIONS },
  { id: 'liabilities', label: 'Total Liabilities', sections: LIAB_SECTIONS },
  { id: 'equity', label: 'Total Equity', sections: ['equity'] },
];

export default function BsDefaultView({ clientId, companyName, printedBy }: ViewProps) {
  useKodeAkun(); // re-render saat peta kode akun (Source Account Code) dimuat
  // Mode "As of": posisi per tanggal vs akhir bulan lalu. Mode "Date range": posisi per tanggal
  // akhir vs saldo awal periode (sehari sebelum tanggal awal) -- permintaan user 2026-11-18.
  const [mode, setMode] = useState<'as_of' | 'range'>('as_of');
  const [asOfInput, setAsOfInput] = useState(todayIso());
  const [from, setFrom] = useState(startOfYear(todayIso()));
  const [to, setTo] = useState(todayIso());
  const isRange = mode === 'range';
  const rangeValid = !isRange || from <= to;
  const asOf = isRange ? to : asOfInput;
  const opening = useMemo(() => dayBefore(from), [from]);
  const dates = useMemo(() => {
    const [y, m] = parts(asOf);
    const trend = Array.from({ length: 11 }, (_, i) => monthEnd(y, m - 11 + i));
    return [asOf, isRange ? opening : prevMonthEnd(asOf), shiftYear(asOf), ...trend];
  }, [asOf, isRange, opening]);
  const { data, merged: m, loading, error } = useBsSeries(clientId, dates, rangeValid);
  const snap = data?.snapshots.find(s => s.as_of === asOf);
  const company = data?.client.company_name ?? companyName;

  const prevLbl = isRange ? `Opening ${fmtDate(opening)}` : monthLabel(dates[PREV]);
  const lyLbl = monthLabel(dates[LY]);

  return (
    <div className="space-y-5">
      <BsToolbar
        filters={
          <>
            <Segmented value={mode} onChange={setMode} options={[['as_of', 'As of'], ['range', 'Date range']] as const} />
            {isRange ? (
              <label className={filterLabelCls}>
                From
                <input type="date" value={from} max={to || '9999-12-31'} onChange={e => e.target.value && setFrom(e.target.value)} className={`${inputCls} w-44`} />
                to
                <input type="date" value={to} min={from} max="9999-12-31" onChange={e => e.target.value && setTo(e.target.value)} className={`${inputCls} w-44`} />
              </label>
            ) : (
              <label className={filterLabelCls}>
                As of
                <input type="date" value={asOfInput} max="9999-12-31" onChange={e => e.target.value && setAsOfInput(e.target.value)} className={`${inputCls} w-44`} />
              </label>
            )}
          </>
        }
        loading={loading}
        exportReady={!!m && rangeValid}
        templateSheet={{ sheet: 'BS', asOf }}
        buildExport={() => isRange
          ? bsTemplateReport(m!, [CUR, PREV], [fmtDate(to), `Opening ${fmtDate(opening)}`], {
              title: 'Statement of Financial Position (Balance Sheet)', fileBase: `Balance-Sheet-${from}_to_${to}`, companyName: company ?? '',
              subtitle: `For the period ${fmtLongDate(from)} – ${fmtLongDate(to)}`, printedBy,
            })
          : bsTemplateReport(m!, [CUR], ['Amount (IDR)'], {
              title: 'Statement of Financial Position (Balance Sheet)', fileBase: `Balance-Sheet-${asOf}`, companyName: company ?? '',
              subtitle: `As of ${fmtLongDate(asOf)}`, printedBy,
            })}
      />

      {!rangeValid && <ErrorBlock message="The start date must be on or before the end date." />}
      {error && <ErrorBlock message={error} />}
      {loading && !m && <LoadingBlock />}
      {m && (
        <div className={`space-y-5 ${loading ? 'opacity-60' : ''}`}>
          <KpiRow>
            <KpiCard label="Total Assets" icon={Database} tone="brand" value={`IDR ${fmtAmount(m.assets[CUR])}`}
              delta={<Delta pct={pctChange(m.assets[CUR], m.assets[PREV])} suffix={`vs ${prevLbl}`} />} />
            <KpiCard label="Total Liabilities" icon={FileText} tone="rose" value={`IDR ${fmtAmount(m.liabilities[CUR])}`}
              delta={<Delta pct={pctChange(m.liabilities[CUR], m.liabilities[PREV])} upIsGood={false} suffix={`vs ${prevLbl}`} />} />
            <KpiCard label="Total Equity" icon={BarChart3} tone="violet" value={`IDR ${fmtAmount(m.equity[CUR])}`}
              delta={<Delta pct={pctChange(m.equity[CUR], m.equity[PREV])} suffix={`vs ${prevLbl}`} />} />
            <KpiCard label="Working Capital" icon={PieChart} tone="sky" value={`IDR ${fmtAmount(m.workingCapital[CUR])}`}
              delta={<Delta pct={pctChange(m.workingCapital[CUR], m.workingCapital[PREV])} suffix={`vs ${prevLbl}`} />} />
          </KpiRow>

          {snap && (
            <CheckBanner
              mono
              ok={snap.check.balanced}
              okText={`Balanced — Total Assets ${fmtAmount(snap.totals.assets)} = Total Liabilities + Equity ${fmtAmount(snap.totals.liabilities_and_equity)}`}
              failText={`Not balanced — difference ${fmtAmount(snap.check.difference)}. Caused by journals whose debit ≠ credit.`}
              journals={snap.check.unbalanced_journals}
            />
          )}
          {data && <WarningsPanel mono warnings={data.warnings} />}

          <div className="grid grid-cols-1 xl:grid-cols-[minmax(0,1fr)_380px] gap-5 items-start">
            <DefaultTable m={m} labels={[fmtDate(asOf), prevLbl, lyLbl]} glRange={{ start: isRange ? from : startOfYear(asOf), end: asOf }} />
            <div className="space-y-5">
              <VarianceSummary m={m} prevLbl={prevLbl} lyLbl={lyLbl} curLbl={monthLabel(asOf)} />
              <AssetsTrend m={m} dates={dates} lyLbl={lyLbl} />
              <KeyInsights m={m} since={isRange ? 'the opening balance' : 'last month'} />
            </div>
          </div>
        </div>
      )}
    </div>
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
    <td className={`px-3 py-1.5 text-right text-xs tabular-nums whitespace-nowrap ${good ? 'text-neutral-900' : 'text-red-700'}`}>
      {p > 0 ? '▲' : '▼'} {Math.abs(p).toFixed(1)}%
    </td>
  );
}

function ValueCells({ v, bold, upIsGood }: { v: number[]; bold?: boolean; upIsGood?: boolean }) {
  return (
    <>
      <Num v={v[CUR]} bold={bold} className="font-semibold" />
      <Num v={v[PREV]} bold={bold} />
      <Num v={v[CUR] - v[PREV]} bold={bold} />
      <PctCell cur={v[CUR]} prev={v[PREV]} upIsGood={upIsGood} />
      <Num v={v[LY]} bold={bold} />
      <Num v={v[CUR] - v[LY]} bold={bold} />
      <PctCell cur={v[CUR]} prev={v[LY]} upIsGood={upIsGood} />
    </>
  );
}

function DefaultTable({ m, labels, glRange }: { m: Merged; labels: [string, string, string]; glRange: { start: string; end: string } }) {
  // Posisi awal: grup Assets & Liabilities & Equity terbuka, tapi semua section di dalamnya
  // (Current/Non-current Assets, Current/Non-current Liabilities, Equity) tertutup.
  const [closed, setClosed] = useState<Set<string>>(() => new Set([...ASSET_SECTIONS, ...LIAB_SECTIONS, 'equity']));
  const [openLines, setOpenLines] = useState<Set<string>>(new Set());
  const toggle = (set: React.Dispatch<React.SetStateAction<Set<string>>>, k: string) => set(prev => {
    const n = new Set(prev);
    if (n.has(k)) n.delete(k); else n.add(k);
    return n;
  });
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
          {a.code ? <span className="font-mono text-[11px]">{kodeAkun(a.code)}</span> : <span className="rounded bg-neutral-200 px-1.5 text-[10px] font-semibold uppercase text-neutral-700">Auto</span>}
          <span className="truncate">{a.name}</span>
          {a.code && <Link href={glHref(a.code, glRange.start, glRange.end)} target="_blank" title="Open in General Ledger" className="hover:text-neutral-900"><ExternalLink size={12} /></Link>}
        </span>
      </td>
      <ValueCells v={a.v} upIsGood={upIsGood} />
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
          <ValueCells v={l.v} upIsGood={upIsGood} />
        </tr>
        {open && l.accounts.map((a, i) => accountRow(a, i, upIsGood))}
      </React.Fragment>
    );
  };

  return (
    <Panel
      title="Balance Sheet"
      bodyClass="p-3 pt-2"
      right={
        <button type="button" onClick={() => setOpenLines(allOpen ? new Set() : new Set(allLineKeys))} className="inline-flex items-center gap-1.5 rounded-lg border border-neutral-300 bg-white px-3 py-1.5 text-xs font-medium text-neutral-900 shadow-sm transition-colors hover:border-neutral-700 hover:bg-neutral-50">
          {allOpen ? <ChevronsDownUp size={14} /> : <ChevronsUpDown size={14} />} {allOpen ? 'Collapse accounts' : 'Expand accounts'}
        </button>
      }
    >
      <div className="overflow-x-auto scrollbar-thin">
        <table className="w-full min-w-[1180px] border-separate border-spacing-0 text-xs">
          <thead>
            <tr className={thRowCls}>
              <th className={`${thCls} text-left`} />
              {[
                [labels[0], 'Amount (IDR)'], [labels[1], 'Amount (IDR)'], ['Change', '(IDR)'], ['Change %', ''],
                [labels[2], 'Amount (IDR)'], ['YoY Change', '(IDR)'], ['YoY %', ''],
              ].map(([a, b], i) => (
                <th key={i} className={`${thCls} text-right align-middle`}>
                  <span className="inline-flex items-baseline justify-end gap-1.5 whitespace-nowrap">
                    <span>{a}</span>
                    {b && <span className="text-[10px] font-medium text-neutral-700">{b}</span>}
                  </span>
                </th>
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
                    <ValueCells v={g.v} bold />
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
                          <ValueCells v={s.v} bold upIsGood={upIsGood} />
                        </tr>
                        {sOpen && s.lines.length === 0 && (
                          <tr><td colSpan={8} className="pl-12 py-1.5 text-xs italic text-neutral-500">No balances</td></tr>
                        )}
                        {sOpen && s.lines.map(l => lineRow(s, l, upIsGood))}
                      </React.Fragment>
                    );
                  })}
                  <tr><td colSpan={8} className="h-3" /></tr>
                </React.Fragment>
              );
            })}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}

// ── Sidebar ──────────────────────────────────────────────────────────

// Label sumbu-X Variance Summary: nama akun diringkas dulu (kamus + singkatan umum), lalu dipecah
// maks 2 baris @ 9 karakter supaya antar-label tidak bertabrakan. Nama lengkap tetap muncul saat hover.
const WF_MAX_CHARS = 9;
const WF_SHORT: Record<string, string> = {
  'cash & cash equivalents': 'Cash', 'cash and cash equivalents': 'Cash', 'cash and bank': 'Cash', 'cash & bank': 'Cash',
  'accumulated depreciation': 'Accum. Depr.', 'accumulated amortization': 'Accum. Amort.',
  'inventories': 'Inventory', 'inventory': 'Inventory',
  'trade & other receivables': 'A/R', 'trade and other receivables': 'A/R', 'trade receivables': 'A/R', 'accounts receivable': 'A/R',
  'trade payables': 'A/P', 'trade & other payables': 'A/P', 'accounts payable': 'A/P',
  'prepaid taxes & expenses': 'Prepaid', 'prepaid expenses': 'Prepaid', 'prepaid taxes': 'Prepaid Tax',
  'property & equipment': 'Fixed Assets', 'property, plant & equipment': 'Fixed Assets', 'fixed assets': 'Fixed Assets',
  'taxes payable': 'Tax Payable', 'accrued expenses & other liabilities': 'Accruals', 'accrued expenses': 'Accruals',
  'retained earnings': 'Retained Earnings', 'share capital': 'Share Capital', 'current year earnings': 'Curr. Year',
  'other comprehensive income': 'OCI', 'other': 'Other',
};
const WF_ABBR: [RegExp, string][] = [
  [/\bAccumulated\b/gi, 'Accum.'], [/\bDepreciation\b/gi, 'Depr.'], [/\bAmortization\b/gi, 'Amort.'],
  [/\bEquivalents?\b/gi, 'Equiv.'], [/\bReceivables?\b/gi, 'A/R'], [/\bPayables?\b/gi, 'A/P'],
  [/\bLiabilities\b/gi, 'Liab.'], [/\bExpenses\b/gi, 'Exp.'], [/\bInvestments?\b/gi, 'Invest.'],
  [/\bProperty\b/gi, 'Prop.'], [/\bEquipment\b/gi, 'Equip.'], [/\bAllowance\b/gi, 'Allow.'],
  [/\bNon-current\b/gi, 'NC'], [/\bShort-term\b/gi, 'ST'], [/\bLong-term\b/gi, 'LT'],
  [/\s*&\s*/g, ' '], [/\band\b/gi, ' '],
];
function shortLabel(text: string): string {
  const t = text.trim();
  const hit = WF_SHORT[t.toLowerCase()];
  if (hit) return hit;
  return WF_ABBR.reduce((acc, [re, to]) => acc.replace(re, to), t).replace(/\s+/g, ' ').trim();
}
function wrapLabel(text: string): string[] {
  const clip = (t: string) => (t.length > WF_MAX_CHARS ? `${t.slice(0, WF_MAX_CHARS - 1)}…` : t);
  const lines: string[] = [];
  let cur = '';
  for (const w of shortLabel(text).split(/\s+/).filter(Boolean)) {
    const next = cur ? `${cur} ${w}` : w;
    if (next.length <= WF_MAX_CHARS) { cur = next; continue; }
    if (cur) lines.push(cur);
    cur = w;
  }
  if (cur) lines.push(cur);
  if (lines.length > 2) return [clip(lines[0]), clip(lines.slice(1).join(' '))];
  return lines.map(clip);
}
function WaterfallTick({ x, y, payload }: { x?: number; y?: number; payload?: { value: string } }) {
  const full = String(payload?.value ?? '');
  const lines = wrapLabel(full);
  return (
    <text x={x} y={(y ?? 0) + 10} textAnchor="middle" fontSize={10} fill="#737373">
      <title>{full}</title>
      {lines.map((ln, i) => <tspan key={i} x={x} dy={i === 0 ? 0 : 11}>{ln}</tspan>)}
    </text>
  );
}

// Warna batang Variance Summary (biru): awal = biru muda, naik = biru, turun = merah lembut, akhir = biru tua.
const WF_COLORS = { start: '#BFDBFE', up: '#3B82F6', down: '#F87171', end: '#1D4ED8' };

function VarianceSummary({ m, prevLbl, lyLbl, curLbl }: { m: Merged; prevLbl: string; lyLbl: string; curLbl: string }) {
  const [metric, setMetric] = useState<Metric>('assets');
  const def = METRICS.find(x => x.id === metric)!;
  const v = m[metric];
  const upIsGood = metric !== 'liabilities';

  const bars = useMemo(() => {
    const movers = topMovers(m, def.sections, PREV, CUR, 3);
    const total = v[CUR] - v[PREV];
    const other = total - movers.reduce((t, x) => t + x.delta, 0);
    const steps = [...movers.map(x => ({ name: x.label, delta: x.delta })), ...(Math.abs(other) >= 0.5 ? [{ name: 'Other', delta: other }] : [])];
    let run = v[PREV];
    const out: { name: string; range: [number, number]; fill: string; label: string; up?: boolean }[] = [{ name: prevLbl, range: [0, v[PREV]], fill: WF_COLORS.start, label: fmtCompact(v[PREV], 1) }];
    steps.forEach(s => {
      const base = s.delta >= 0 ? run : run + s.delta;
      out.push({ name: s.name, range: [base, base + Math.abs(s.delta)], up: s.delta >= 0, fill: s.delta >= 0 ? WF_COLORS.up : WF_COLORS.down, label: `${s.delta >= 0 ? '+' : '-'}${fmtCompact(Math.abs(s.delta), 1)}` });
      run += s.delta;
    });
    out.push({ name: curLbl, range: [0, v[CUR]], fill: WF_COLORS.end, label: fmtCompact(v[CUR], 1) });
    return out;
  }, [m, def, v, prevLbl, curLbl]);

  const levels = bars.flatMap(b => [b.range[0] || b.range[1], b.range[1]]);
  const lo = Math.min(...levels), hi = Math.max(...levels);
  const pad = (hi - lo) * 0.25 || Math.abs(hi) * 0.05 || 1;
  const domain: [number, number] = [Math.max(0, lo - pad * 0.6), hi + pad * 0.5];
  // Selisih kecil (mis. -10M di antara +198M) hampir tak terlihat; beri tinggi minimum ~5% sumbu
  // HANYA untuk gambar. Angka di label tetap nilai sebenarnya.
  const minH = (domain[1] - domain[0]) * 0.05;
  const shown = bars.map(b => {
    if (b.up === undefined || b.range[1] - b.range[0] >= minH) return b;
    const range: [number, number] = b.up ? [b.range[0], b.range[0] + minH] : [b.range[1] - minH, b.range[1]];
    return { ...b, range };
  });

  return (
    <Panel
      title="Variance Summary"
      right={
        <BsDropdown value={metric} onChange={v => setMetric(v as Metric)} options={METRICS.map(x => ({ value: x.id, label: x.label }))} align="right" />
      }
    >
      <div className="grid grid-cols-2 gap-3">
        {[{ lbl: prevLbl, i: PREV }, { lbl: lyLbl, i: LY }].map(c => {
          const d = v[CUR] - v[c.i];
          return (
            <div key={c.i} className="rounded-[10px] border border-neutral-300 bg-neutral-50 p-3 text-center">
              <p className="text-xs text-neutral-500">vs {c.lbl}</p>
              <p className="text-lg font-bold text-neutral-900 tabular-nums">{d >= 0 ? '+' : '-'}{fmtCompact(Math.abs(d))}</p>
              <Delta pct={pctChange(v[CUR], v[c.i])} upIsGood={upIsGood} />
            </div>
          );
        })}
      </div>
      <div className="h-52 mt-3">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={shown} margin={{ top: 18, right: 4, left: 4, bottom: 0 }}>
            <XAxis dataKey="name" tick={<WaterfallTick />} interval={0} tickLine={false} axisLine={false} height={34} />
            <YAxis hide domain={domain} allowDataOverflow />
            {/* Batang melayang [bawah, atas] -- tanpa batang transparan bertumpuk, jadi tidak ada garis putih di tengah kotak */}
            <Bar dataKey="range" radius={[3, 3, 0, 0]} isAnimationActive={false}>
              {shown.map((b, i) => <Cell key={i} fill={b.fill} />)}
              <LabelList dataKey="label" position="top" style={{ fontSize: 10, fontWeight: 600, fill: '#171717' }} />
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
    </Panel>
  );
}

function AssetsTrend({ m, dates, lyLbl }: { m: Merged; dates: string[]; lyLbl: string }) {
  const idx = [...Array.from({ length: 11 }, (_, i) => TREND_START + i), CUR];
  const data = idx.map(i => ({ name: monthLabel(dates[i]), value: m.assets[i], last: i === CUR }));
  return (
    <Panel title="Total Assets Trend" icon={BarChart3}>
      <div className="flex items-baseline gap-2 flex-wrap">
        <span className="text-xl font-bold text-neutral-900">IDR {fmtCompact(m.assets[CUR])}</span>
        <Delta pct={pctChange(m.assets[CUR], m.assets[LY])} suffix={`vs ${lyLbl}`} />
      </div>
      <div className="h-32 mt-2">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} margin={{ top: 4, right: 0, left: 0, bottom: 0 }}>
            <XAxis dataKey="name" tick={{ fontSize: 9, fill: '#737373' }} interval={0} tickLine={false} axisLine={false}
              tickFormatter={(s: string) => s.split(' ')[0]} />
            <Tooltip cursor={{ fill: '#F5F5F5' }} content={<ChartTooltip fmt={v => `IDR ${fmtAmount(v)}`} />} />
            <Bar dataKey="value" name="Total Assets" radius={[3, 3, 0, 0]} isAnimationActive={false}>
              {data.map((d, i) => <Cell key={i} fill={d.last ? WF_COLORS.end : WF_COLORS.start} />)}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
    </Panel>
  );
}

function KeyInsights({ m, since }: { m: Merged; since: string }) {
  const items: { color: string; text: string }[] = [];
  const dA = m.assets[CUR] - m.assets[PREV];
  const pA = pctChange(m.assets[CUR], m.assets[PREV]);
  const movers = topMovers(m, ASSET_SECTIONS, PREV, CUR, 2).filter(x => Math.sign(x.delta) === Math.sign(dA));
  if (Math.abs(dA) >= 0.5) {
    items.push({
      color: dA >= 0 ? 'bg-blue-600' : 'bg-red-600',
      text: `Total assets ${dA >= 0 ? 'increased' : 'decreased'} by ${pA === null ? '' : `${Math.abs(pA).toFixed(1)}% `}(IDR ${fmtCompact(Math.abs(dA), 1)}) from ${since}${movers.length ? `, mainly due to ${movers.map(x => x.label.toLowerCase()).join(' and ')}` : ''}.`,
    });
  } else {
    items.push({ color: 'bg-neutral-400', text: `Total assets are unchanged from ${since}.` });
  }
  const wc = m.workingCapital;
  const pW = pctChange(wc[CUR], wc[PREV]);
  items.push({
    color: wc[CUR] >= wc[PREV] ? 'bg-teal-600' : 'bg-amber-500',
    text: `Working capital ${wc[CUR] >= wc[PREV] ? 'improved' : 'declined'}${pW === null ? '' : ` by ${Math.abs(pW).toFixed(1)}%`} to IDR ${fmtCompact(wc[CUR])}${m.currentRatio[CUR] !== null ? ` (current ratio ${m.currentRatio[CUR]!.toFixed(2)})` : ''}.`,
  });
  const dY = m.assets[CUR] - m.assets[LY];
  const pY = pctChange(m.assets[CUR], m.assets[LY]);
  items.push({
    color: 'bg-neutral-700',
    text: `Year-over-year, total assets ${dY >= 0 ? 'grew' : 'fell'}${pY === null ? '' : ` ${Math.abs(pY).toFixed(1)}%`} (IDR ${fmtCompact(Math.abs(dY), 1)}); equity ${m.equity[CUR] >= m.equity[LY] ? 'rose' : 'fell'} to IDR ${fmtCompact(m.equity[CUR])}.`,
  });
  return (
    <Panel title="Key Insights" icon={Lightbulb}>
      <ul className="space-y-2.5">
        {items.map((it, i) => (
          <li key={i} className="flex gap-2.5 text-sm text-neutral-800 leading-snug">
            <span className={`w-2.5 h-2.5 rounded-full mt-1.5 shrink-0 ${it.color}`} />{it.text}
          </li>
        ))}
      </ul>
    </Panel>
  );
}