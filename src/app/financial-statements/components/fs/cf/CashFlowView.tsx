'use client';

import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import { Bar, CartesianGrid, ComposedChart, Line, ReferenceLine, ResponsiveContainer, XAxis, YAxis } from 'recharts';
import { AlertTriangle, Building2, ChevronDown, ChevronRight, ChevronsDownUp, ChevronsUpDown, ExternalLink, Landmark, RefreshCw, Wallet } from 'lucide-react';
import { CheckBanner, MappingNotice } from '../CheckBanner';
import { useBsPeriod } from '../bs/BsPeriodFilter';
import { PeriodFilter } from '../ui/PeriodFilter';
import { TbCode, TbMismatch, TbPill } from '../TbLink';
import { Card, DrillPanel, Findings, KpiStrip, StatementSummary, idr, type Kpi } from '../ui/kit';
import { Waterfall } from '../ui/charts';
import { FS, btnGhost } from '../ui/tokens';
import { ErrorBlock, LoadingBlock } from '../FsShell';
import { fmtAmount, fmtDate, glHref, todayIso } from '../fsFormat';
import { iso, monthEnd, pctChange, fmtRpCompact } from '../bs/bsData';
import { BsToolbar, Panel, Segmented, filterLabelCls, thCls, thRowCls, trCls } from '../bs/BsMono';
import { CF_COLORS, MAX_COLUMNS, fmtRange, mergeSeries, splitRange, useCfSeries, type CfMerged, type CfRow, type Granularity, type Method, type Tone } from './cfData';
import { cfReport } from '../statementExport';
import { kodeAkun, useKodeAkun } from '@/lib/accountCode';
import InteractiveDonutChart, { type DonutLivePreview } from '@/components/shared/InteractiveDonutChart';
import { fetchCashFlowSeries } from '@/lib/fsStore';

// Cash Flow Statement -- satu layout untuk metode langsung & tidak langsung:
// filter periode (bulanan / kuartalan / tahunan + rentang), 4 KPI vs periode
// sebelumnya, grafik trend (kolom + garis), komposisi, dan tabel per kolom
// periode + total (+ pembanding opsional / % of revenue).

export interface CfViewProps {
  clientId: string;
  method: Method;
  printedBy?: string;
}

const GRANS: { id: Granularity; label: string }[] = [
  { id: 'monthly', label: 'Monthly' },
  { id: 'quarterly', label: 'Quarterly' },
  { id: 'annual', label: 'Annual' },
];

type ChartType = 'column_line' | 'line';
type CmpBasis = 'previous_period' | 'last_year';

// Warna aktivitas sama dengan makna warna di halaman lain (lihat ui/tokens).
const CF_MONO = CF_COLORS;
const NEG = 'text-red-700';
const NOTICE = 'flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 px-4 py-2.5 text-xs font-medium text-amber-900';
const GRAN_OPTS = GRANS.map(g => [g.id, g.label] as const);

export default function CashFlowView({ clientId, method, printedBy }: CfViewProps) {
  useKodeAkun(); // re-render saat peta kode akun (Source Account Code) dimuat
  const period = useBsPeriod(todayIso());
  const [gran, setGran] = useState<Granularity>('monthly');
  const { from, to } = period;
  const columns = useMemo(() => (from && to && from <= to ? splitRange(from, to, gran) : []), [from, to, gran]);
  const tooMany = columns.length > MAX_COLUMNS;
  const valid = columns.length > 0 && !tooMany;
  const { merged: m, loading, error } = useCfSeries(clientId, columns, from, to, valid);
  const company = m?.data.client.company_name ?? '';
  const totalLabel = gran === 'annual' && columns.length === 1 ? `Total ${columns[0].label}` : from.slice(0, 4) === to.slice(0, 4) && from.endsWith('-01-01') && to.endsWith('-12-31') ? `Total ${from.slice(0, 4)}` : 'Total';

  const [showCmp, setShowCmp] = useState(false);
  const [cmpBasis, setCmpBasis] = useState<CmpBasis>('previous_period');

  return (
    <div className="space-y-4">
      <PeriodFilter p={period} loading={loading}>
        <div className={filterLabelCls}>
          Columns
          <Segmented value={gran} options={GRAN_OPTS} onChange={setGran} />
        </div>
        <div className={filterLabelCls}>
          Compare with
          <Segmented value={cmpBasis} onChange={setCmpBasis} options={[['previous_period', 'Previous period'], ['last_year', 'Last year']] as const} />
        </div>
      </PeriodFilter>
      <BsToolbar
        filters={null}
        loading={loading}
        exportReady={!!m && valid}
        templateSheet={{ sheet: 'PNL CF', asOf: to }}
        buildExport={() => cfReport(m!, method, columns.map(c => c.label), totalLabel, {
          companyName: company, period: { start: from, end: to }, fileBase: `Cash-Flow-${method}-${from}_${to}`, printedBy,
          compare: (index => ({ index, label: fmtRange(m!.periods[index].start, m!.periods[index].end) }))(cmpBasis === 'previous_period' ? m!.PREV : m!.LY),
        })}
      />

      {from > to && <ErrorBlock message="The start date must be on or before the end date." />}
      {tooMany && <ErrorBlock message={`The range has more than ${MAX_COLUMNS} ${gran === 'monthly' ? 'months' : 'periods'}. Shorten the range or use a quarterly / annual view.`} />}
      {error && <ErrorBlock message={error} />}
      <MappingNotice meta={m?.data.client} />
      {loading && !m && valid && <LoadingBlock />}
      {m && valid && (
        <div className="space-y-4">
          <Body key={`${from}:${to}:${method}`} clientId={clientId} m={m} method={method} labels={columns.map(c => c.label)} totalLabel={totalLabel} range={{ start: from, end: to }}
            showCmp={showCmp} setShowCmp={setShowCmp} cmpBasis={cmpBasis} />
        </div>
      )}
    </div>
  );
}

// ── Isi ──────────────────────────────────────────────────────────────

type Activity = 'operating' | 'investing' | 'financing';
type Focus = Activity | 'net';
const KPI_ICON: Record<Focus, React.ElementType> = { operating: RefreshCw, investing: Building2, financing: Landmark, net: Wallet };
const ACT: { id: Focus; label: string; short: string; color: string }[] = [
  { id: 'operating', label: 'Operating activities', short: 'Operating', color: CF_MONO.operating },
  { id: 'investing', label: 'Investing activities', short: 'Investing', color: CF_MONO.investing },
  { id: 'financing', label: 'Financing activities', short: 'Financing', color: CF_MONO.financing },
  { id: 'net', label: 'Net change in cash', short: 'Net', color: CF_MONO.net },
];

function Body({ clientId, m, method, labels, totalLabel, range, showCmp, setShowCmp, cmpBasis }: {
  clientId: string; m: CfMerged; method: Method; labels: string[]; totalLabel: string; range: { start: string; end: string };
  showCmp: boolean; setShowCmp: (v: boolean) => void; cmpBasis: CmpBasis;
}) {
  const [focus, setFocus] = useState<Focus | null>(null);
  const [step, setStep] = useState<Activity>('operating');
  const [jump, setJump] = useState<{ key: Activity; n: number } | null>(null);
  const T = m.TOTAL, C = cmpBasis === 'previous_period' ? m.PREV : m.LY;
  const cmpShort = cmpBasis === 'previous_period' ? 'vs previous period' : 'vs last year';
  const cmpName = cmpBasis === 'previous_period' ? 'the previous period' : 'the same dates last year';
  const row = (k: string) => m.rows[method].find(r => r.key === k)!.v;
  const V: Record<Focus, number[]> = { operating: m.operating[method], investing: row('t-inv'), financing: row('t-fin'), net: row('net') };
  const ending = row('end');
  const ind = m.data.periods.find(p => p.period.start === range.start && p.period.end === range.end)?.indirect;
  // Tanpa akun kas ter-mapping tidak ada yang bisa dicocokkan; penyebabnya dijelaskan di pemberitahuan di bawah.
  const noCash = ind?.check.cash_accounts_mapped === false;
  const unmappedMoving = m.data.unmapped_accounts.filter(a => a.has_movement);
  const trendYear = Number(range.start.slice(0, 4));
  const trendLast = Number(range.end.slice(0, 4));
  const net = V.net[T];
  const kpis: Kpi[] = ACT.map(a => ({ key: a.id, label: a.label, value: V[a.id][T], prev: V[a.id][C], suffix: cmpShort, icon: KPI_ICON[a.id] }));
  const act = ACT.find(a => a.id === step)!;
  const lines = m.rows[method].filter(r => r.kind === 'line' && r.tone === step);

  const findings: { tone: 'good' | 'bad' | 'flat'; text: string }[] = [];
  const op = V.operating[T];
  if (Math.abs(op) >= 0.5) findings.push(op > 0
    ? { tone: 'good', text: `Daily operations generated ${idr(op)} of cash${V.operating[C] ? `, against ${idr(V.operating[C])} in ${cmpName}` : ''}.` }
    : { tone: 'bad', text: `Daily operations used ${idr(-op)} more cash than they brought in.` });
  if (ind && ind.operating.net_profit > 0.5 && op > 0) {
    const r = op / ind.operating.net_profit;
    findings.push({ tone: r >= 1 ? 'good' : 'flat', text: `Every 100 rupiah of net profit came with ${(r * 100).toFixed(0)} rupiah of operating cash${r < 1 ? '; the rest is still tied up in items such as receivables or inventory' : ''}.` });
  }
  if (Math.abs(V.investing[T]) >= 0.5) { const fcf = op + V.investing[T]; findings.push({ tone: fcf >= 0 ? 'good' : 'bad', text: `After investing, ${idr(Math.abs(fcf))} was ${fcf >= 0 ? 'left over' : 'still needed'} before any loans, repayments or dividends.` }); }

  return (
    <>
      <StatementSummary
        badge={<TbPill statement="cash_flow" />}
        status={ind ? { ok: ind.check.reconciled, label: ind.check.reconciled ? 'Matches the Balance Sheet' : noCash ? 'No cash account mapped' : 'Does not match the Balance Sheet', title: `Closing cash on the Balance Sheet: ${fmtAmount(ind.balance_sheet_ending_cash)}` } : undefined}
        note={<>{fmtRange(range.start, range.end)}, {method} method. Click an activity below to follow it through the page.</>}
        meterTitle="Cash on hand"
        bars={[{ label: 'At the start', value: m.opening[T], color: FS.rest }, { label: 'At the end', value: ending[T], color: net >= 0 ? FS.own : FS.owe }]}
      >
        {Math.abs(net) < 0.5 ? <>Cash is unchanged at {idr(ending[T])}.</> : <>Cash {net > 0 ? 'grew' : 'fell'} by {idr(Math.abs(net))} and now stands at {idr(ending[T])}.</>}
      </StatementSummary>
      <TbMismatch statement="cash_flow" />

      {ind && (
        <CheckBanner
          ok={ind.check.reconciled || noCash}
          failText={`Not reconciled: a difference of ${fmtAmount(ind.check.difference)}, caused by journals whose debit and credit do not match.`}
          journals={ind.check.unbalanced_journals}
        />
      )}
      {m.data.cash_accounts.length === 0 && (
        <div className={NOTICE}>
          <AlertTriangle size={16} className="mt-0.5 shrink-0 text-neutral-700" />
          <span>No account is mapped as <span className="font-semibold">Cash &amp; cash equivalents</span>, so every cash flow is zero. Set the cash flow category of the cash / bank accounts in <Link href="/financial-statements/mapping" className="underline font-semibold">Statement Mapping</Link>.</span>
        </div>
      )}
      {unmappedMoving.length > 0 && (
        <div className={NOTICE}>
          <AlertTriangle size={16} className="mt-0.5 shrink-0 text-neutral-700" />
          <span>
            {unmappedMoving.length} balance sheet account{unmappedMoving.length > 1 ? 's have' : ' has'} movement but no cash flow mapping (shown under Operating in the indirect method):{' '}
            {unmappedMoving.slice(0, 6).map(a => `${kodeAkun(a.code)} ${a.name}`).join(' · ')}{unmappedMoving.length > 6 ? ' …' : ''}.{' '}
            <Link href="/financial-statements/mapping" className="underline font-semibold">Map them</Link>
          </span>
        </div>
      )}

      <KpiStrip items={kpis} active={focus} onSelect={k => {
        setFocus(p => (p === k ? null : k as Focus));
        if (k !== 'net') setStep(k as Activity);
      }} />

      <section className="card-elevated-md relative rounded-xl">
        <TrendChart clientId={clientId} method={method} key={range.start + range.end} defaultYear={trendYear} lastYear={trendLast} range={range} focus={focus} />
      </section>

      <div className="grid items-stretch gap-4 xl:grid-cols-[minmax(0,1fr)_21rem]">
        <Card title="How the cash balance moved" hint="Follow the cash from the first day to the last. Click a step to see what is inside it.">
          <Waterfall height={290} selected={step} onSelect={k => setStep(k as Activity)}
            start={{ label: `Cash at ${fmtDate(range.start)}`, value: m.opening[T], color: '#94A3B8' }} end={{ label: `Cash at ${fmtDate(range.end)}`, value: ending[T], color: FS.ink }}
            steps={ACT.filter(a => a.id !== 'net').map(a => ({ key: a.id, label: a.short, delta: V[a.id][T], color: a.color }))} />
        </Card>
        <DrillPanel title={act.label} color={act.color} total={V[step][T]} prev={V[step][C]} compareLabel={cmpShort} emptyText="No cash movements in this period."
          lines={lines.map(l => ({ key: l.key, label: l.label, value: l.v[T], prev: l.v[C], accounts: l.accounts?.map(a => ({ code: a.code, name: a.name, value: a.v[T] })) }))}
          range={range} onShow={() => setJump({ key: step, n: Date.now() })} />
      </div>

      <div className="grid items-stretch gap-4 xl:grid-cols-2">
        <Card title="Worth knowing">{findings.length ? <Findings items={findings} /> : <p className="py-4 text-xs text-neutral-500">No cash movements in this period.</p>}</Card>
        <Composition m={m} method={method} />
      </div>

      <CfTable m={m} method={method} labels={labels} totalLabel={totalLabel} range={range} jump={jump}
        showCmp={showCmp} setShowCmp={setShowCmp} cmpBasis={cmpBasis} />
    </>
  );
}

// ── Cash Flow Trend: jendela 12 bulan yang bisa digeser ke belakang sampai Jan 2000 ──
// Skala sumbu X selalu per bulan (Jan, Feb, ...). Tarik grafik ke kanan = mundur ke
// bulan/tahun sebelumnya, tarik ke kiri = maju. Data tiap tahun diambil bila dibutuhkan.
const CF_FIRST_YEAR = 2000;
const CF_WINDOW = 11; // Jan..Des = 11 langkah bulan
const CF_MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sept', 'Oct', 'Nov', 'Dec'];
const cfMonthLabel = (i: number) => `${CF_MON[((i % 12) + 12) % 12]} ${CF_FIRST_YEAR + Math.floor(i / 12)}`;
const CF_AXIS_LINE = { stroke: '#404040', strokeWidth: 1.5 };
const CF_MARGIN_LEFT = 4;
const CF_PLOT_RIGHT = 14;      // margin kanan

// Langkah tick "bulat" untuk skala harga (sama seperti chart Purchase).
function cfNiceStep(span: number, target = 5): number {
  const raw = span / target;
  const pow = Math.pow(10, Math.floor(Math.log10(raw)));
  const f = raw / pow;
  return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10) * pow;
}
function cfNiceTicks(lo: number, hi: number, target = 5): number[] {
  const span = hi - lo;
  if (!(span > 0)) return [0];
  const step = Math.max(1, cfNiceStep(span, target)); // rupiah utuh: grafik kosong tidak menulis "Rp 1" dua kali
  const out: number[] = [];
  for (let k = Math.ceil(lo / step); k * step <= hi + step * 1e-9; k++) out.push(k * step || 0);
  return out;
}
const CF_XAXIS_H = 44;
const CF_PLOT_H = 288 - CF_XAXIS_H - 8; // tinggi chart (h-72) - sumbu X - margin atas

interface CfYearData { opDirect: number[]; opIndirect: number[]; investing: number[]; financing: number[]; net: number[]; directInvesting: number[]; directFinancing: number[]; directNet: number[] }

function useCfYearCache(clientId: string, range: { start: string; end: string }) {
  const cacheRef = useRef<Record<number, CfYearData>>({});
  const inflight = useRef(new Set<number>());
  const [cache, setCache] = useState<Record<number, CfYearData>>({});
  const [pending, setPending] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback((years: number[]): Promise<void> => {
    const todo = years.filter(y => !cacheRef.current[y] && !inflight.current.has(y));
    if (!clientId || todo.length === 0) return Promise.resolve();
    todo.forEach(y => inflight.current.add(y));
    setPending(n => n + todo.length);
    return Promise.all(todo.map(async y => {
      const months = Array.from({ length: 12 }, (_, i) => ({ start: iso(y, i + 1, 1), end: monthEnd(y, i + 1) }));
      const periods = months.map(p => ({
        start: p.start < range.start ? range.start : p.start,
        end: p.end > range.end ? range.end : p.end,
      })).filter(p => p.start <= p.end);
      if (!periods.length) { inflight.current.delete(y); setPending(n => n - 1); return; }
      try {
        const data = await fetchCashFlowSeries(clientId, periods);
        const mm = mergeSeries(data, periods, periods.length);
        const align = (v: number[]) => months.map(p => { const i = periods.findIndex(q => q.start.slice(0,7) === p.start.slice(0,7)); return i < 0 ? 0 : v[i]; });
        cacheRef.current = { ...cacheRef.current, [y]: { opDirect: align(mm.operating.direct), opIndirect: align(mm.operating.indirect), investing: align(mm.investing), financing: align(mm.financing), net: align(mm.net), directInvesting: align(mm.rows.direct.find(r => r.key === "t-inv")!.v), directFinancing: align(mm.rows.direct.find(r => r.key === "t-fin")!.v), directNet: align(mm.rows.direct.find(r => r.key === "net")!.v) } };
        setCache(cacheRef.current);
        setError(null);
      } catch (e) {
        setError((e as Error).message);
      } finally {
        inflight.current.delete(y);
        setPending(n => n - 1);
      }
    })).then(() => undefined);
  }, [clientId, range.start, range.end]);
  return { cache, load, loading: pending > 0, error };
}

// Rupiah nominal penuh; negatif ditulis dengan tanda minus (-Rp 100.000.000).
const cfRp = (v: number) => {
  const full = Math.round(v);
  const t = `Rp ${Math.abs(full).toLocaleString('id-ID')}`;
  return full < 0 ? `-${t}` : t;
};

// Ringkasan bulan terdekat dari kursor; menggantikan legenda selama kursor ada di grafik.
type CfPoint = { x: number; Operating: number; Investing: number; Financing: number; Net: number };
function CfHoverStrip({ row }: { row: CfPoint | null }) {
  if (!row) return null;
  const items = [
    { name: 'Operating', v: row.Operating, color: CF_MONO.operating },
    { name: 'Investing', v: row.Investing, color: CF_MONO.investing },
    { name: 'Financing', v: row.Financing, color: CF_MONO.financing },
  ];
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 whitespace-nowrap text-xs">
      <span className="font-semibold text-neutral-900">{cfMonthLabel(row.x)}</span>
      {items.map(i => (
        <span key={i.name} className="inline-flex items-center gap-1.5">
          <span className="h-3 w-[3px] rounded-full" style={{ background: i.color }} />
          <span className="text-neutral-500">{i.name}</span>
          <span className={`tabular-nums font-medium ${i.v < 0 ? NEG : 'text-neutral-900'}`}>{cfRp(i.v)}</span>
        </span>
      ))}
      <span className="inline-flex items-center gap-1.5 border-l border-neutral-200 pl-4">
        <span className="h-3 w-[3px] rounded-full" style={{ background: CF_MONO.net }} />
        <span className="font-semibold text-neutral-900">Net</span>
        <span className={`tabular-nums font-semibold ${row.Net < 0 ? NEG : 'text-neutral-900'}`}>{cfRp(row.Net)}</span>
      </span>
    </div>
  );
}

// Crosshair ala chart Purchase: garis putus-putus horizontal + vertikal di kursor, label harga
// menempel di sumbu Y dan label bulan di sumbu X. Garis vertikal menempel ke bulan terdekat.
const CF_CHIP = 'absolute whitespace-nowrap rounded px-1.5 py-0.5 text-[11px] font-medium leading-4 text-white shadow-sm';
function CfCrosshair({ wrapRef, plotLeft, plotTop, winFrom, yMin, yMax, maxIdx, data, onHover }: {
  wrapRef: React.RefObject<HTMLDivElement | null>; plotLeft: number; plotTop: number; winFrom: number; yMin: number; yMax: number; maxIdx: number; data: CfPoint[]; onHover: (row: CfPoint | null) => void;
}) {
  const [pos, setPos] = useState<{ x: number; y: number; w: number; h: number } | null>(null);
  useEffect(() => {
    const el = wrapRef.current;
    if (!el) return;
    const onMove = (e: PointerEvent) => {
      if (e.pointerType === 'touch') { setPos(null); return; }
      const r = el.getBoundingClientRect();
      const x = e.clientX - r.left;
      const y = e.clientY - r.top;
      const inside = x >= plotLeft && x <= r.width - CF_PLOT_RIGHT && y >= plotTop && y <= r.height - CF_XAXIS_H;
      setPos(inside ? { x, y, w: r.width, h: r.height } : null);
    };
    const onLeave = () => setPos(null);
    el.addEventListener('pointermove', onMove);
    el.addEventListener('pointerleave', onLeave);
    return () => { el.removeEventListener('pointermove', onMove); el.removeEventListener('pointerleave', onLeave); };
  }, [wrapRef, plotLeft, plotTop]);
  // Bulan terdekat dari kursor -> dikirim ke header (hanya berubah saat pindah bulan).
  const hoverRow = pos
    ? data.find(d => d.x === Math.min(maxIdx, Math.max(0, Math.round(winFrom - 0.5 + ((pos.x - plotLeft) / Math.max(1, pos.w - CF_PLOT_RIGHT - plotLeft)) * (CF_WINDOW + 1)))))
    : undefined;
  useEffect(() => { onHover(hoverRow ?? null); }, [hoverRow, onHover]);
  useEffect(() => () => onHover(null), [onHover]);
  if (!pos) return null;
  const plotRight = pos.w - CF_PLOT_RIGHT;
  const plotBottom = pos.h - CF_XAXIS_H;
  const plotW = Math.max(1, plotRight - plotLeft);
  const plotH = Math.max(1, plotBottom - plotTop);
  // Garis mengikuti kursor persis; tanggal dihitung dengan interpolasi di dalam bulan
  // (tengah antara tick Jun dan Jul = pertengahan Juni).
  const t = Math.min(maxIdx, Math.max(0, winFrom - 0.5 + ((pos.x - plotLeft) / plotW) * (CF_WINDOW + 1)));
  const mi = Math.floor(t);
  const yr = CF_FIRST_YEAR + Math.floor(mi / 12);
  const mo = mi % 12;
  const dim = new Date(Date.UTC(yr, mo + 1, 0)).getUTCDate();
  const day = Math.min(dim, 1 + Math.floor((t - mi) * dim));
  const dateText = `${day} ${CF_MON[mo]} ${yr}`;
  const xPx = pos.x;
  const price = yMin + ((plotBottom - pos.y) / plotH) * (yMax - yMin);
  const dateCenter = Math.min(plotRight - 52, Math.max(plotLeft + 52, xPx));
  return (
    <div className="pointer-events-none absolute inset-0" aria-hidden="true">
      <svg width="100%" height="100%" style={{ position: 'absolute', inset: 0 }}>
        <line x1={xPx} y1={plotTop} x2={xPx} y2={plotBottom} stroke="#0F7D4E" strokeWidth={1} strokeDasharray="4 3" />
        <line x1={plotLeft} y1={pos.y} x2={plotRight} y2={pos.y} stroke="#A3A3A3" strokeWidth={1} strokeDasharray="4 3" />
      </svg>
      <div className={CF_CHIP} style={{ background: '#0E2F26', right: pos.w - plotLeft + 4, top: pos.y - 10 }}>{cfRp(price)}</div>
      <div className={CF_CHIP} style={{ background: '#0E2F26', left: dateCenter, top: plotBottom + 4, transform: 'translateX(-50%)' }}>{dateText}</div>
    </div>
  );
}

// Label sumbu X: bulan di baris atas, tahun (tebal) di baris bawah Januari / label pertama.
function CfXTick({ x, y, payload, info }: { x?: number; y?: number; payload?: { value: number }; info: Map<number, { label: string; sub?: string }> }) {
  const t = payload ? info.get(payload.value) : undefined;
  if (!t || x == null || y == null) return null;
  return (
    <g transform={`translate(${x},${y})`}>
      <text x={0} y={0} dy={12} textAnchor="middle" fontSize={11} fontWeight={600} fill="#525252">{t.label}</text>
      {t.sub && <text x={0} y={0} dy={26} textAnchor="middle" fontSize={11} fontWeight={700} fill="#404040">{t.sub}</text>}
    </g>
  );
}

function TrendChart({ clientId, method, defaultYear, lastYear, range, focus }: { clientId: string; method: Method; defaultYear: number; lastYear: number; range: { start: string; end: string }; /** Aktivitas yang disorot dari baris KPI; seri lain diredupkan. */ focus: Focus | null }) {
  const [type, setType] = useState<ChartType>('column_line');
  const [hover, setHover] = useState<CfPoint | null>(null);
  const div = 1; // grafik memakai nominal Rupiah penuh
  const maxIdx = (lastYear - CF_FIRST_YEAR) * 12 + 11;
  const minFrom = Math.max(0, (defaultYear - CF_FIRST_YEAR) * 12);
  const maxFrom = Math.max(minFrom, maxIdx - CF_WINDOW);
  const defFrom = Math.min(maxFrom, Math.max(0, (defaultYear - CF_FIRST_YEAR) * 12));
  const [winFrom, setWinFrom] = useState(defFrom);
  useEffect(() => { setWinFrom(defFrom); }, [defFrom]);
  const fromRef = useRef(winFrom);
  fromRef.current = winFrom;
  const wrapRef = useRef<HTMLDivElement>(null);
  const [panning, setPanning] = useState(false);
  const { cache, load, loading, error } = useCfYearCache(clientId, range);
  // Zoom skala harga: tarik sumbu Y naik/turun (naik = zoom in). Tarik grafik juga menggeser skala.
  const [yZoom, setYZoom] = useState(1);
  const [yShift, setYShift] = useState(0);
  const yShiftRef = useRef(0);
  yShiftRef.current = yShift;
  useEffect(() => { setYZoom(1); setYShift(0); }, [method]);

  // Ambil data tahun yang terlihat dulu, lalu tahun di sekitarnya supaya geser tetap mulus.
  const iFrom = Math.floor(winFrom);
  const iTo = Math.ceil(winFrom + CF_WINDOW);
  useEffect(() => {
    const yrs = (a: number, b: number) => {
      const set = new Set<number>();
      for (let i = Math.max(0, a); i <= Math.min(maxIdx, b); i++) set.add(CF_FIRST_YEAR + Math.floor(i / 12));
      return Array.from(set);
    };
    const t = setTimeout(() => { load(yrs(iFrom, iTo)).then(() => load(yrs(iFrom - 6, iTo + 3))); }, 120);
    return () => clearTimeout(t);
  }, [iFrom, iTo, load, maxIdx]);

  const data = useMemo(() => {
    const out: { x: number; Operating: number; Investing: number; Financing: number; Net: number }[] = [];
    for (let i = Math.max(0, iFrom - 1); i <= Math.min(maxIdx, iTo + 1); i++) {
      const c = cache[CF_FIRST_YEAR + Math.floor(i / 12)];
      if (!c) continue;
      const mo = i % 12;
      const month = iso(CF_FIRST_YEAR + Math.floor(i / 12), mo + 1, 1).slice(0, 7);
      if (month < range.start.slice(0, 7) || month > range.end.slice(0, 7)) continue;
      out.push({ x: i, Operating: (method === 'direct' ? c.opDirect : c.opIndirect)[mo] / div, Investing: (method === "direct" ? c.directInvesting : c.investing)[mo] / div, Financing: (method === "direct" ? c.directFinancing : c.financing)[mo] / div, Net: (method === "direct" ? c.directNet : c.net)[mo] / div });
    }
    return out;
  }, [cache, iFrom, iTo, maxIdx, method, div, range.start, range.end]);

  const ticks = useMemo(() => {
    const out: number[] = [];
    for (let i = Math.ceil(winFrom); i <= Math.floor(winFrom + CF_WINDOW + 1e-9); i++) out.push(i);
    return out;
  }, [winFrom]);
  const tickInfo = useMemo(() => new Map(ticks.map((i, k) => [i, { label: CF_MON[i % 12], sub: i % 12 === 0 || k === 0 ? String(CF_FIRST_YEAR + Math.floor(i / 12)) : undefined }])), [ticks]);

  const yBase = useMemo(() => {
    let hi = 0, lo = 0;
    data.forEach(d => {
      if (d.x < winFrom || d.x > winFrom + CF_WINDOW) return;
      [d.Operating, d.Investing, d.Financing, d.Net].forEach(v => { if (v > hi) hi = v; if (v < lo) lo = v; });
    });
    if (hi <= 0 && lo >= 0) hi = 1;
    hi *= 1.08;
    return { lo: lo < 0 ? lo * 1.08 : -cfNiceStep(hi, 4), hi };
  }, [data, winFrom]);
  const yDomain = useMemo<[number, number]>(() => {
    const mid = (yBase.lo + yBase.hi) / 2 + yShift;
    const half = (yBase.hi - yBase.lo) / 2 / yZoom;
    return [mid - half, mid + half];
  }, [yBase, yZoom, yShift]);
  const yTicks = useMemo(() => cfNiceTicks(yDomain[0], yDomain[1], 6), [yDomain]);
  // Label sumbu harga selalu nominal penuh (mis. Rp 10.000.000.000), negatif dalam kurung.
  const fmtAxisFull = (v: number) => cfRp(v * div);
  const yAxisW = Math.max(48, Math.ceil(Math.max(...yTicks.map(t => fmtAxisFull(t).length)) * 6.6) + 12);
  const plotLeft = yAxisW + CF_MARGIN_LEFT;
  const yDomainRef = useRef(yDomain);
  yDomainRef.current = yDomain;
  const resetY = () => { setYZoom(1); setYShift(0); };

  const onAxisPointerDown = (e: React.PointerEvent) => {
    if (e.button !== 0) return;
    e.preventDefault();
    e.stopPropagation();
    const startY = e.clientY;
    const startZoom = yZoom;
    const onMove = (ev: PointerEvent) => setYZoom(Math.min(6, Math.max(0.25, startZoom * Math.exp((startY - ev.clientY) / 150))));
    const onUp = () => {
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
      window.removeEventListener('pointercancel', onUp);
    };
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp);
    window.addEventListener('pointercancel', onUp);
  };

  // withY = true: tarik di area grafik (ikut menggeser skala harga); false: tarik di label bulan (geser bulan saja).
  const startPan = (e: React.PointerEvent, withY: boolean) => {
    if (e.button !== 0) return;
    const el = wrapRef.current;
    if (!el) return;
    e.preventDefault();
    const plotW = Math.max(120, el.getBoundingClientRect().width - plotLeft - CF_PLOT_RIGHT);
    const startX = e.clientX;
    const startY = e.clientY;
    const start = fromRef.current;
    const startShift = yShiftRef.current;
    const [yLo, yHi] = yDomainRef.current;
    setPanning(true);
    const onMove = (ev: PointerEvent) => {
      setWinFrom(Math.min(maxFrom, Math.max(minFrom, start - ((ev.clientX - startX) / plotW) * CF_WINDOW)));
      if (withY) setYShift(startShift + ((ev.clientY - startY) / CF_PLOT_H) * (yHi - yLo));
    };
    const onUp = () => {
      setPanning(false);
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
      window.removeEventListener('pointercancel', onUp);
    };
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp);
    window.addEventListener('pointercancel', onUp);
  };

  const series = [
    { key: 'Operating', id: 'operating', name: 'Operating', color: CF_MONO.operating },
    { key: 'Investing', id: 'investing', name: 'Investing', color: CF_MONO.investing },
    { key: 'Financing', id: 'financing', name: 'Financing', color: CF_MONO.financing },
  ] as const;
  const op = (id: Focus) => (focus === null || focus === id ? 1 : 0.15);
  return (
    <div className="min-w-0 p-5">
      <div className="mb-2 flex flex-wrap items-center gap-x-4 gap-y-2">
        <div className="flex min-h-5 min-w-0 flex-1 flex-wrap items-center gap-x-4 gap-y-1 text-xs text-neutral-600">
          {hover ? <CfHoverStrip row={hover} /> : (
            <>
              {series.map(s => <span key={s.key} className="inline-flex items-center gap-1.5" style={{ opacity: op(s.id) === 1 ? 1 : 0.45 }}><span className="h-2.5 w-2.5 rounded-sm" style={{ background: s.color }} />{s.name}</span>)}
              <span className="inline-flex items-center gap-1.5" style={{ opacity: op('net') === 1 ? 1 : 0.45 }}><span className="h-0.5 w-5 rounded" style={{ background: CF_MONO.net }} />Net change</span>
              {loading && <span className="text-neutral-400">Loading…</span>}
              {error && <span className={NEG}>{error}</span>}
            </>
          )}
        </div>
        <Segmented value={type} onChange={setType} options={[['column_line', 'Columns'], ['line', 'Lines']] as const} />
      </div>
      <div
        ref={wrapRef}
        onPointerDown={e => startPan(e, true)}
        onDoubleClick={() => { setWinFrom(defFrom); resetY(); }}
        title="Drag left or right to change months, double-click to reset"
        className={`relative h-72 select-none ${panning ? 'cursor-grabbing' : 'cursor-grab'}`}
        style={{ touchAction: 'pan-y' }}
      >
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={data} margin={{ top: 8, right: CF_PLOT_RIGHT, left: CF_MARGIN_LEFT, bottom: 0 }}>
            <CartesianGrid stroke="#E5E5E5" vertical={false} />
            <XAxis dataKey="x" type="number" scale="linear" domain={[winFrom - 0.5, winFrom + CF_WINDOW + 0.5]} allowDataOverflow ticks={ticks} interval={0}
              tick={(p: any) => <CfXTick {...p} info={tickInfo} />} tickLine={false} axisLine={CF_AXIS_LINE} height={CF_XAXIS_H} />
            <YAxis tick={{ fontSize: 11, fill: '#737373' }} tickLine={false} axisLine={CF_AXIS_LINE} width={yAxisW} tickFormatter={fmtAxisFull}
              domain={yDomain} ticks={yTicks} allowDataOverflow />
            <ReferenceLine y={0} stroke="#A3A3A3" />
            {series.map(s => type === 'column_line'
              ? <Bar key={s.key} dataKey={s.key} name={s.name} fill={s.color} fillOpacity={op(s.id)} barSize={11} radius={[3, 3, 0, 0]} isAnimationActive={false} />
              : <Line key={s.key} type="linear" dataKey={s.key} name={s.name} stroke={s.color} strokeOpacity={op(s.id)} strokeWidth={focus === s.id ? 2.5 : 1.75} strokeLinecap="round" strokeLinejoin="round" dot={false} activeDot={false} isAnimationActive={false} />)}
            <Line type="linear" dataKey="Net" name="Net Cash Change" stroke={CF_MONO.net} strokeOpacity={op('net')} strokeWidth={focus === 'net' ? 3 : 2} strokeLinecap="round" strokeLinejoin="round" dot={false} activeDot={false} isAnimationActive={false} />
          </ComposedChart>
        </ResponsiveContainer>
        <div
          onPointerDown={e => { e.stopPropagation(); startPan(e, false); }}
          onDoubleClick={e => { e.stopPropagation(); setWinFrom(defFrom); }}
          title="Drag left or right to change months, double-click to reset"
          className="absolute bottom-0 cursor-ew-resize"
          style={{ left: plotLeft, right: CF_PLOT_RIGHT, height: CF_XAXIS_H, touchAction: 'none' }}
        />
        <div
          onPointerDown={onAxisPointerDown}
          onDoubleClick={e => { e.stopPropagation(); resetY(); }}
          title="Drag up or down to zoom, double-click to reset"
          className="absolute top-0 left-0 h-full cursor-ns-resize"
          style={{ width: plotLeft, touchAction: 'none' }}
        />
        <CfCrosshair wrapRef={wrapRef} plotLeft={plotLeft} plotTop={8} winFrom={winFrom} yMin={yDomain[0]} yMax={yDomain[1]} maxIdx={maxIdx} data={data} onHover={setHover} />
      </div>
      <p className="mt-1 text-[11px] text-neutral-500 print:hidden">Drag the chart to move through time, drag the amounts on the left to zoom, double-click to reset.</p>
    </div>
  );
}

function Composition({ m, method }: { m: CfMerged; method: Method }) {
  const T = m.TOTAL;
  const items = [
    { name: 'Operating', v: m.operating[method][T], color: CF_MONO.operating },
    { name: 'Investing', v: m.rows[method].find(r => r.key === 't-inv')!.v[T], color: CF_MONO.investing },
    { name: 'Financing', v: m.rows[method].find(r => r.key === 't-fin')!.v[T], color: CF_MONO.financing },
  ];
  const base = items.reduce((t, i) => t + Math.abs(i.v), 0);
  // Donut memakai nilai absolut; tanda asli (mis. Investing negatif) dibawa lewat `idx` -> items.
  const pie = items
    .map((i, idx) => ({ name: i.name, value: Math.abs(i.v), color: i.color, idx }))
    .filter(i => i.value >= 0.5);
  const p = pctChange(m.net[T], m.net[m.PREV]);

  // Interaksi seperti donut Purchase: klik segmen / baris legenda -> segmen membesar
  // & callout di tengah; klik lagi untuk melepas. `live` terisi saat garis pemisah ditarik.
  const [active, setActive] = useState<number | null>(null);
  const [live, setLive] = useState<DonutLivePreview[] | null>(null);
  useEffect(() => { setActive(null); }, [pie.length, method]);
  const toggle = (itemIdx: number) => {
    const pi = pie.findIndex(x => x.idx === itemIdx);
    if (pi < 0) return;
    setActive(prev => (prev === pi ? null : pi));
  };
  const activeItemIdx = active !== null ? pie[active]?.idx ?? null : null;
  const fmtShare = (share: number) => (share < 0 ? `(${Math.abs(share).toFixed(1)})%` : `${share.toFixed(1)}%`);
  const sgn = (pi: number) => (items[pie[pi]?.idx ?? 0]?.v < 0 ? -1 : 1);

  return (
    <Panel title="Size of each activity">
      <div className="grid items-center gap-4 sm:grid-cols-[13rem_minmax(0,1fr)]">
      <div className="relative h-52">
        {pie.length > 0 ? (
          <InteractiveDonutChart
            data={pie}
            height={208}
            activeIndex={active}
            onActiveChange={setActive}
            onLiveChange={setLive}
            rawValue
            minVisibleDeg={5}
            formatValue={(v, i) => `${fmtRpCompact(sgn(i) * v, 1)}`}
            formatPct={(pc, i) => fmtShare(sgn(i) * pc)}
          />
        ) : <div className="absolute inset-[12%] rounded-full border-[14px] border-neutral-200" />}
        {active === null && live === null && (
          <div className="absolute inset-0 flex flex-col items-center justify-center pointer-events-none">
            <span className="text-[11px] font-medium text-neutral-500">Net change</span>
            <span className={`text-lg font-semibold tracking-tight ${m.net[T] < 0 ? NEG : 'text-neutral-900'}`}>{fmtRpCompact(m.net[T], 1)}</span>
            {p !== null && <span className={`text-[11px] font-semibold ${m.net[T] >= m.net[m.PREV] ? 'text-emerald-700' : NEG}`}>{m.net[T] >= m.net[m.PREV] ? '▲' : '▼'} {Math.abs(p).toFixed(1)}%</span>}
          </div>
        )}
      </div>
      <div>
      <ul className="space-y-1">
        {items.map((i, idx) => {
          const share = base < 0.5 ? null : (i.v / base) * 100;
          const isActive = activeItemIdx === idx;
          return (
            <li
              key={i.name}
              onClick={() => toggle(idx)}
              className={`flex cursor-pointer items-center gap-2 rounded-md px-2 py-1.5 text-xs transition-colors ${isActive ? 'bg-neutral-100' : 'hover:bg-neutral-50'}`}
            >
              <span className="w-2.5 h-2.5 rounded-sm shrink-0" style={{ background: i.color }} />
              <span className={`text-neutral-700 ${isActive ? 'font-bold' : 'font-medium'}`}>{i.name}</span>
              <span className={`ml-auto tabular-nums font-semibold ${share !== null && share < 0 ? NEG : 'text-neutral-900'}`}>
                {share === null ? '–' : fmtShare(share)}
              </span>
            </li>
          );
        })}
      </ul>
      <p className="text-[11px] font-medium text-neutral-500 mt-3">Share of all cash moved, in and out. Click a slice to highlight it.</p>
      </div>
      </div>
    </Panel>
  );
}

// ── Tabel ────────────────────────────────────────────────────────────

// Gaya tabel disamakan dengan Balance Sheet (BsMono): header abu, baris grup
// abu muda, garis pemisah tipis, hover abu, tanpa warna per-aktivitas.
const GROUP_ROW = 'text-xs text-neutral-900 [&>td]:bg-neutral-200 [&>td]:shadow-[inset_0_-1px_0_#b4b4b4]';
const TOTAL_ROW = `${trCls} text-neutral-900 [&>td]:bg-neutral-100`;

function CfTable({ m, method, labels, totalLabel, range, jump, showCmp, setShowCmp, cmpBasis }: {
  m: CfMerged; method: Method; labels: string[]; totalLabel: string; range: { start: string; end: string };
  showCmp: boolean; setShowCmp: (v: boolean) => void; cmpBasis: CmpBasis; jump: { key: Activity; n: number } | null;
}) {
  const boxRef = useRef<HTMLDivElement>(null);
  // Default: ketiga seksi (Operating / Investing / Financing) tertutup saat halaman pertama dibuka.
  const [closed, setClosed] = useState<Set<string>>(() => new Set<string>(['operating', 'investing', 'financing']));
  const [open, setOpen] = useState<Set<string>>(new Set());
  const [pctRev, setPctRev] = useState(false);
  // Tombol "Show in the statement": buka seksinya lalu gulir ke tabel.
  useEffect(() => {
    if (!jump) return;
    setClosed(prev => { const n = new Set(prev); n.delete(jump.key); return n; });
    boxRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }, [jump]);
  const toggle = (set: React.Dispatch<React.SetStateAction<Set<string>>>, k: string) => set(prev => { const n = new Set(prev); if (n.has(k)) n.delete(k); else n.add(k); return n; });
  const rows = m.rows[method];
  const lineKeys = rows.filter(r => r.kind === 'line' && r.accounts?.length).map(r => r.key);
  const allOpen = open.size > 0 && open.size >= lineKeys.length;
  const cmpIdx = cmpBasis === 'previous_period' ? m.PREV : m.LY;
  const cols = [...labels.map((_, i) => i), m.TOTAL];
  const colCount = cols.length + (showCmp ? 2 : 0) + 1;

  // Seksi yang sedang ditutup -> sembunyikan barisnya sampai total seksi itu.
  let hidden: Tone | null = null;

  const fmtV = (v: number, i: number, cash = false) => {
    if (pctRev && !cash) {
      const r = m.revenue[i];
      if (Math.abs(r) < 0.005) return '–';
      const p = (v / r) * 100;
      if (Math.abs(p) < 0.05) return '–';
      return p < 0 ? `(${Math.abs(p).toFixed(1)}%)` : `${p.toFixed(1)}%`;
    }
    return fmtAmount(v);
  };
  // Angka negatif selalu merah (menggantikan warna teks bawaan baris).
  const tone = (cls: string, neg: boolean) => (neg ? `${cls.replace(/text-neutral-\d+/g, '')} ${NEG}` : cls);
  const cell = (v: number[], i: number, cls: string, cash = false) => (
    <td key={i} className={`px-3 text-right tabular-nums whitespace-nowrap ${tone(cls, v[i] < -0.004)} ${i === m.TOTAL ? 'font-semibold border-l border-neutral-300' : ''}`}>{fmtV(v[i], i, cash)}</td>
  );
  const cmpCells = (v: number[], cls: string, upIsGood = true) => {
    if (!showCmp) return null;
    const d = v[m.TOTAL] - v[cmpIdx];
    const good = Math.abs(d) < 0.5 ? null : (d > 0) === upIsGood;
    return (
      <>
        <td className={`px-3 text-right tabular-nums whitespace-nowrap border-l border-neutral-300 ${tone(cls, v[cmpIdx] < -0.004)}`}>{fmtV(v[cmpIdx], cmpIdx)}</td>
        <td className={`px-3 text-right tabular-nums whitespace-nowrap ${cls.replace(/text-neutral-\d+/g, '')} ${good === null ? 'text-neutral-500' : good ? 'text-neutral-900' : NEG}`}>{fmtAmount(d)}</td>
      </>
    );
  };
  const valueCells = (v: number[], cls: string, cash = false) => <>{cols.map(i => cell(v, i, cls, cash))}{cmpCells(v, cls)}</>;

  const render = (r: CfRow, idx: number): React.ReactNode => {
    if (r.kind === 'heading') {
      const isClosed = closed.has(r.tone!);
      hidden = isClosed ? r.tone! : null;
      // Seksi tanpa satu pun baris -> tampilkan keterangan, seperti "No balances" di Balance Sheet.
      const rest = rows.slice(idx + 1);
      const endAt = rest.findIndex(x => x.kind === 'total' && !!x.tone);
      const empty = !(endAt < 0 ? rest : rest.slice(0, endAt)).some(x => x.kind === 'line');
      return (
        <React.Fragment key={r.key}>
          <tr className={`${GROUP_ROW} cursor-pointer`} onClick={() => toggle(setClosed, r.tone!)}>
            <td colSpan={colCount} className="px-3 py-2 font-bold">
              <span className="inline-flex items-center gap-1.5">{isClosed ? <ChevronRight size={15} /> : <ChevronDown size={15} />}{r.label}</span>
            </td>
          </tr>
          {!isClosed && empty && (
            <tr><td colSpan={colCount} className="pl-9 py-1.5 text-xs italic text-neutral-500">No cash movements</td></tr>
          )}
        </React.Fragment>
      );
    }
    if (r.kind === 'total' && r.tone) {
      hidden = null;
      return (
        <tr key={r.key} className={TOTAL_ROW}>
          <td className="pl-6 pr-3 py-2 font-semibold">{r.label}</td>
          {valueCells(r.v, 'py-2 font-semibold')}
        </tr>
      );
    }
    if (hidden) return null;
    if (r.kind === 'sub') {
      return <tr key={r.key}><td colSpan={colCount} className="pl-9 pr-3 pt-2 pb-1 text-xs font-semibold text-neutral-700">{r.label}</td></tr>;
    }
    if (r.kind === 'grand') {
      return (
        <tr key={r.key} className={GROUP_ROW}>
          <td className="px-3 py-2.5 font-bold">{r.label}</td>
          {valueCells(r.v, 'py-2.5 font-bold', r.key === 'end')}
        </tr>
      );
    }
    if (r.kind === 'cash') {
      return (
        <tr key={r.key} className={trCls}>
          <td className="px-3 py-2 text-neutral-900">{r.label}</td>
          {valueCells(r.v, 'py-2 text-neutral-900', true)}
        </tr>
      );
    }
    // line
    const isOpen = open.has(r.key);
    const hasAcc = !!r.accounts?.length;
    const indent = r.key.startsWith('nc:') || r.key.startsWith('wc:') ? 'pl-12' : 'pl-9';
    return (
      <React.Fragment key={r.key}>
        <tr className={`${trCls} ${hasAcc ? 'cursor-pointer' : ''}`} onClick={() => hasAcc && toggle(setOpen, r.key)}>
          <td className={`${indent} pr-3 py-1.5 text-neutral-800`}>
            <span className="inline-flex items-center gap-1">
              {hasAcc ? (isOpen ? <ChevronDown size={13} className="text-neutral-500" /> : <ChevronRight size={13} className="text-neutral-500" />) : <span className="w-[13px]" />}
              <span className={r.key === 'np' ? 'font-semibold' : ''}>{r.label}</span>
              {r.flag && <AlertTriangle size={13} className="text-neutral-500" />}
              {r.key === 'np' && (
                <Link href="/financial-statements/profit-loss" onClick={e => e.stopPropagation()} title="Open Profit & Loss" className="text-neutral-500 hover:text-neutral-900"><ExternalLink size={12} /></Link>
              )}
            </span>
          </td>
          {valueCells(r.v, `py-1.5 text-neutral-800 ${r.key === 'np' ? 'font-semibold' : ''}`)}
        </tr>
        {isOpen && r.accounts!.map(a => (
          <tr key={`${r.key}:${a.code}`} className={trCls}>
            <td className="pl-16 pr-3 py-1">
              <span className="inline-flex items-center gap-2 text-neutral-500">
                <TbCode code={a.code} />
                <span className="truncate max-w-[220px]">{a.name}</span>
                <Link href={glHref(a.code, range.start, range.end)} target="_blank" title="Open in General Ledger" className="hover:text-neutral-900"><ExternalLink size={12} /></Link>
              </span>
            </td>
            {valueCells(a.v, 'py-1 text-neutral-500')}
          </tr>
        ))}
      </React.Fragment>
    );
  };

  return (
    <div ref={boxRef} className="scroll-mt-4">
    <Panel
      title={
        <>
          <span className="block">Full statement</span>
          <span className="mt-0.5 block text-xs !font-normal text-neutral-500">
            {fmtRange(range.start, range.end)}, {pctRev ? 'as a percentage of revenue' : 'in IDR'}
          </span>
        </>
      }
      bodyClass="p-3 pt-2"
      right={
        <div className="flex flex-wrap items-center justify-end gap-2 print:hidden">
          <button type="button" onClick={() => setOpen(allOpen ? new Set() : new Set(lineKeys))} className={btnGhost}>
            {allOpen ? <ChevronsDownUp size={14} /> : <ChevronsUpDown size={14} />} {allOpen ? 'Collapse accounts' : 'Expand accounts'}
          </button>
          <label className="flex cursor-pointer items-center gap-2 !text-xs text-neutral-600"><input type="checkbox" checked={showCmp} onChange={e => setShowCmp(e.target.checked)} className="accent-[#0F7D4E]" /> Show comparison</label>
          <Segmented value={pctRev ? 'pct' : 'nominal'} onChange={v => setPctRev(v === 'pct')} options={[['nominal', 'Amount'], ['pct', '% of revenue']] as const} />
        </div>
      }
    >
      <div className="overflow-x-auto scrollbar-thin">
        <table className="w-full border-separate border-spacing-0 text-xs" style={{ minWidth: 300 + cols.length * 96 }}>
          <thead>
            <tr className={thRowCls}>
              <th className={`${thCls} text-left min-w-[260px]`}>Description</th>
              {labels.map(l => <th key={l} className={`${thCls} text-right`}>{l}</th>)}
              <th className={`${thCls} text-right border-l border-l-neutral-400`}>{totalLabel}</th>
              {showCmp && (
                <>
                  <th className={`${thCls} text-right border-l border-l-neutral-400`}>{cmpBasis === 'previous_period' ? 'Previous Period' : 'Same Period LY'}</th>
                  <th className={`${thCls} text-right`}>Variance</th>
                </>
              )}
            </tr>
          </thead>
          <tbody>{rows.map(render)}</tbody>
        </table>
      </div>
      {method === 'direct' && (
        <p className="px-2 pt-3 pb-1 text-[11px] font-medium text-neutral-500">
          Direct method: every journal that moves a cash account is split over its counter-accounts (revenue / receivables → customers, cost of sales / inventory / trade payables → suppliers, tax accounts → taxes, investing &amp; financing per the cash flow mapping). Transfers between cash accounts are excluded.
          {pctRev && ' % of Revenue = amount ÷ revenue of the same column.'}
        </p>
      )}
    </Panel>
    </div>
  );
}