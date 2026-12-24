'use client';

import React, { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { ChevronDown, ChevronRight, ChevronsDownUp, ChevronsUpDown, ExternalLink } from 'lucide-react';
import { fetchSegments, type SegmentType } from '@/lib/fsStore';
import { fmtAmount, glHref } from '../fsFormat';
import { pctChange, type MLine, type MSection } from '../bs/bsData';
import { PL_LAYOUT, type PlMerged, type Segment } from './plData';
import { kodeAkun, useKodeAkun } from '@/lib/accountCode';
import { salesFont } from '@/app/transactions/sales/components/salesFont';
import { KpiCard, KpiRow, Select, filterLabelCls, trCls } from '../bs/BsMono';
import { FS, btnGhost, cardCls } from '../ui/tokens';

// Potongan UI bersama tampilan Profit & Loss: tabel laporan yang bisa
// dibuka per seksi -> baris -> akun, waterfall bridge, filter segment.
// Tema elegant monokrom (neutral-*) disamakan dengan halaman Sales; merah hanya untuk nilai negatif.

// ── Sel angka ────────────────────────────────────────────────────────

export function Num({ v, bold, className = '' }: { v: number | null; bold?: boolean; className?: string }) {
  useKodeAkun(); // re-render saat peta kode akun (Source Account Code) dimuat
  return (
    <td className={`px-3 py-1.5 text-right tabular-nums whitespace-nowrap ${bold ? 'font-semibold text-neutral-900' : 'text-neutral-800'} ${v !== null && v < -0.004 ? 'text-red-700' : ''} ${className}`}>
      {fmtAmount(v)}
    </td>
  );
}

/** Persentase perubahan dengan segitiga; `upIsGood=false` untuk beban. */
export function PctCell({ cur, prev, upIsGood = true, className = '' }: { cur: number; prev: number; upIsGood?: boolean; className?: string }) {
  useKodeAkun(); // re-render saat peta kode akun (Source Account Code) dimuat
  const p = pctChange(cur, prev);
  if (p === null || Math.abs(p) < 0.05) return <td className={`px-3 py-1.5 text-right text-xs tabular-nums text-neutral-500 ${className}`}>{p === null ? '–' : '0.0%'}</td>;
  const good = (p > 0) === upIsGood;
  return (
    <td className={`px-3 py-1.5 text-right text-xs tabular-nums whitespace-nowrap ${good ? 'text-emerald-700' : 'text-red-700'} ${className}`}>
      {p > 0 ? '▲' : '▼'} {Math.abs(p).toFixed(1)}%
    </td>
  );
}

// ── Tabel laporan ────────────────────────────────────────────────────

export interface CellCtx { bold: boolean; upIsGood: boolean; level: 'subtotal' | 'section' | 'line' | 'account' }

/**
 * Tabel P&L mengikuti PL_LAYOUT. `cells(v, ctx)` merender sel nilai untuk
 * satu baris (v = nilai per kolom periode). Seksi terbuka secara default;
 * rincian akun per baris dibuka dengan klik.
 */
export function PlTable({ m, head, cells, colCount, glRange, title, minWidth = 860, compact, focus, right }: {
  m: PlMerged;
  head: React.ReactNode;
  cells: (v: number[], ctx: CellCtx) => React.ReactNode;
  colCount: number;
  glRange: { start: string; end: string };
  title?: React.ReactNode;
  minWidth?: number;
  compact?: boolean;
  /** Buka seksi ini lalu gulir ke tabel (dari tombol "Show in the statement"); `n` berubah tiap klik. */
  focus?: { key: string; n: number } | null;
  right?: React.ReactNode;
}) {
  const boxRef = useRef<HTMLElement>(null);
  useKodeAkun(); // re-render saat peta kode akun (Source Account Code) dimuat
  // Posisi awal: semua seksi (Revenue, Cost of Sales, Operating Expenses, ...) tertutup; subtotal tetap tampil.
  const [closed, setClosed] = useState<Set<string>>(() => new Set(PL_LAYOUT.filter(x => x.kind === 'section').map(x => x.key)));
  const [openLines, setOpenLines] = useState<Set<string>>(new Set());
  const toggle = (set: React.Dispatch<React.SetStateAction<Set<string>>>, k: string) => set(prev => {
    const n = new Set(prev);
    if (n.has(k)) n.delete(k); else n.add(k);
    return n;
  });
  useEffect(() => {
    if (!focus) return;
    setClosed(prev => { const n = new Set(prev); n.delete(focus.key); return n; });
    boxRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }, [focus]);
  const sections = PL_LAYOUT.filter(x => x.kind === 'section').map(x => m.sec(x.key));
  const allLineKeys = sections.flatMap(s => s.lines.map(l => `${s.key}:${l.key}`));
  const allOpen = openLines.size > 0 && openLines.size >= allLineKeys.length;
  const py = compact ? 'py-2' : 'py-2.5';

  const lineRow = (s: MSection, l: MLine, upIsGood: boolean) => {
    const k = `${s.key}:${l.key}`;
    const open = openLines.has(k);
    return (
      <React.Fragment key={k}>
        <tr className={`${trCls} cursor-pointer`} onClick={() => toggle(setOpenLines, k)}>
          <td className="pl-9 pr-3 py-1.5 whitespace-nowrap text-neutral-800">
            <span className="inline-flex items-center gap-1">
              {open ? <ChevronDown size={13} className="text-neutral-500" /> : <ChevronRight size={13} className="text-neutral-500" />}
              {l.label}
            </span>
          </td>
          {cells(l.v, { bold: false, upIsGood, level: 'line' })}
        </tr>
        {open && l.accounts.map((a, i) => (
          <tr key={`${a.code ?? 'calc'}-${i}`} className={trCls}>
            <td className="pl-14 pr-3 py-1 whitespace-nowrap">
              <span className="inline-flex items-center gap-2 min-w-0 text-neutral-500">
                {a.code ? <span className="font-mono text-[11px]">{kodeAkun(a.code)}</span> : <span className="rounded bg-neutral-200 px-1.5 text-[10px] font-semibold uppercase text-neutral-700">Auto</span>}
                <span className="truncate">{a.name}</span>
                {a.code && (
                  <Link href={glHref(a.code, glRange.start, glRange.end)} target="_blank" title="Open in General Ledger" onClick={e => e.stopPropagation()} className="hover:text-neutral-900">
                    <ExternalLink size={12} />
                  </Link>
                )}
              </span>
            </td>
            {cells(a.v, { bold: false, upIsGood, level: 'account' })}
          </tr>
        ))}
      </React.Fragment>
    );
  };

  return (
    <section ref={boxRef} className={`${cardCls} scroll-mt-4 ${salesFont.className}`}>
      <header className="flex flex-wrap items-center gap-3 px-5 pt-4 pb-1">
        {title}
        <div className="ml-auto flex flex-wrap items-center gap-3 print:hidden">
        {right}
        <button type="button" onClick={() => setOpenLines(allOpen ? new Set() : new Set(allLineKeys))}
          className={btnGhost}>
          {allOpen ? <ChevronsDownUp size={14} /> : <ChevronsUpDown size={14} />} {allOpen ? 'Collapse accounts' : 'Expand accounts'}
        </button>
        </div>
      </header>
      <div className="overflow-x-auto scrollbar-thin p-3 pt-2">
        <table className="w-full border-separate border-spacing-0 text-xs" style={{ minWidth }}>
          <thead>{head}</thead>
          <tbody>
            {PL_LAYOUT.map(item => {
              if (item.kind === 'subtotal') {
                return (
                  <tr key={item.key} className="text-xs [&>td]:bg-neutral-200 [&>td]:shadow-[inset_0_-1px_0_#171717,inset_0_1px_0_#171717]">
                    <td className={`px-3 ${py} whitespace-nowrap font-bold text-neutral-900`}>{item.label}</td>
                    {cells(m.sub(item.key), { bold: true, upIsGood: true, level: 'subtotal' })}
                  </tr>
                );
              }
              const s = m.sec(item.key);
              const open = !closed.has(item.key);
              return (
                <React.Fragment key={item.key}>
                  <tr className={`${trCls} cursor-pointer`} onClick={() => toggle(setClosed, item.key)}>
                    <td className={`px-3 ${py} whitespace-nowrap font-semibold text-neutral-900`}>
                      <span className="inline-flex items-center gap-1.5">{open ? <ChevronDown size={14} /> : <ChevronRight size={14} />}{item.label}</span>
                    </td>
                    {cells(s.v, { bold: true, upIsGood: item.upIsGood, level: 'section' })}
                  </tr>
                  {open && s.lines.length === 0 && (
                    <tr><td colSpan={colCount + 1} className="pl-12 py-1.5 text-xs italic text-neutral-500">No transactions</td></tr>
                  )}
                  {open && s.lines.map(l => lineRow(s, l, item.upIsGood))}
                </React.Fragment>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}

// ── Bridge laba ──────────────────────────────────────────────────────

export interface BridgeStep { name: string; delta: number }

/** Langkah bridge laba antara kolom `from` -> `to` (efek ke laba: beban naik = negatif). */
export function profitSteps(m: PlMerged, from: number, to: number, upTo: 'gross_profit' | 'operating_profit' | 'net_profit'): BridgeStep[] {
  const d = (v: number[]) => v[to] - v[from];
  const word = (x: number, up: string, down: string) => (x >= 0 ? up : down);
  const steps: BridgeStep[] = [];
  const dr = d(m.revenue);
  steps.push({ name: `Revenue ${word(dr, 'Increase', 'Decrease')}`, delta: dr });
  const dc = d(m.cogs);
  steps.push({ name: `Cost of Sales ${word(dc, 'Increase', 'Decrease')}`, delta: -dc });
  if (upTo === 'gross_profit') return steps;
  const dox = d(m.opex);
  steps.push({ name: `Operating Expenses ${word(dox, 'Increase', 'Decrease')}`, delta: -dox });
  if (upTo === 'operating_profit') return steps;
  const don = d(m.otherNet);
  steps.push({ name: `Other Income ${word(don, 'Increase', 'Decrease')}`, delta: don });
  const dt = d(m.tax);
  steps.push({ name: `Income Tax ${word(dt, 'Increase', 'Decrease')}`, delta: -dt });
  return steps;
}

// ── Filter segment ───────────────────────────────────────────────────

/** Pilih segment (branch / cost center / project ...) -- berlaku untuk semua tampilan. */
export function SegmentFilter({ clientId, value, onChange }: { clientId: string; value: Segment | null; onChange: (s: Segment | null) => void }) {
  const [types, setTypes] = useState<SegmentType[]>([]);
  const [type, setType] = useState(value?.type ?? '');

  useEffect(() => {
    setTypes([]);
    if (clientId) fetchSegments(clientId).then(d => setTypes(d.types)).catch(() => setTypes([]));
  }, [clientId]);

  const cur = types.find(t => t.key === type);
  return (
    <>
      <label className={filterLabelCls}>
        Segment
        <div className="w-36">
          <Select value={type} onChange={v => { setType(v); if (!v) onChange(null); }}>
            <option value="">All segments</option>
            {types.map(t => <option key={t.key} value={t.key}>{`${t.label}${t.values.length === 0 ? ' (no data)' : ''}`}</option>)}
          </Select>
        </div>
      </label>
      {type && (
        <label className={filterLabelCls}>
          {cur?.label ?? 'Value'}
          <div className="w-40">
            <Select value={value?.type === type ? value.value : ''} onChange={v => onChange(v ? { type, value: v } : null)}>
              <option value="">Choose…</option>
              {(cur?.values ?? []).map(v => <option key={v} value={v}>{v}</option>)}
            </Select>
          </div>
        </label>
      )}
    </>
  );
}

// ── Kartu KPI ────────────────────────────────────────────────────────
// Nilai, perubahan, lalu batang proporsi + keterangan persen.

export { Delta as KpiDelta } from '../bs/BsMono';

/** n / d dalam persen; null kalau pembanding tidak positif. */
export const ratioPct = (n: number, d: number): number | null => (d > 0.004 ? (n / d) * 100 : null);

export const PlKpiRow = KpiRow;

export function PlKpiTile({ label, value, sub, pct, pctLabel, color = FS.own }: {
  label: string;
  value: React.ReactNode;
  sub?: React.ReactNode;
  pct: number | null;
  pctLabel: string;
  icon?: React.ElementType;
  color?: string;
}) {
  const raw = pct !== null && Number.isFinite(pct) ? pct : 0;
  const bar = Math.min(100, Math.max(0, raw));
  return (
    <KpiCard label={label} value={value} color={color} delta={sub}>
      <div className="mt-2.5 h-1.5 w-full overflow-hidden rounded-full bg-neutral-100">
        <div className="h-full rounded-full" style={{ width: `${bar > 0 ? Math.max(bar, 2) : 0}%`, background: color }} />
      </div>
      <p className="mt-1 truncate text-[11px] text-neutral-500">{pct === null ? '–' : `${Math.round(raw)}%`} {pctLabel}</p>
    </KpiCard>
  );
}
