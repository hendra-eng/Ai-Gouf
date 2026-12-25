'use client';

import React, { useMemo, useState } from 'react';
import { BarChart3, Database, PieChart, TrendingUp } from 'lucide-react';
import { MappingNotice, SegmentCoverageNotice, WarningsPanel } from '../CheckBanner';
import { ErrorBlock, LoadingBlock } from '../FsShell';
import { fmtDate, todayIso, fmtRp } from '../fsFormat';
import { useBsPeriod } from '../bs/BsPeriodFilter';
import { fmtCompact, monthEnd, pctChange, shiftYear, type MSection } from '../bs/bsData';
import { BsToolbar, Segmented, filterLabelCls, thCls, thRowCls } from '../bs/BsMono';
import { useActivePeriod } from '@/lib/activePeriod';
import { PeriodFilter } from '../ui/PeriodFilter';
import { TbMismatch, TbPill } from '../TbLink';
import { Card, Change, DrillPanel, Findings, KpiStrip, RatioScale, StatementSummary, idr, type DrillLine, type Kpi } from '../ui/kit';
import { Timeline, Waterfall } from '../ui/charts';
import { FS, btnGhost } from '../ui/tokens';
import { segmentNote, comparePeriods, margin, monthName, monthPeriod, periodLabel, plMovers, usePlSeries, ym, type Period, type PlMerged, type ViewProps } from './plData';
import { Num, PctCell, PlTable, SegmentFilter, profitSteps, type CellCtx } from './PlUi';
import ProfitFlow, { canFlow, type FlowKey, type FlowValues } from './ProfitFlow';
import { fmtLongDate, plTemplateReport, todayLong } from '../statementTemplate';

// (a) Profit & Loss default -- dashboard periode terpilih: ringkasan satu kalimat, 4 angka
// utama yang mengatur grafik 12 bulan, aliran laba yang bisa diklik, penyebab perubahan,
// margin, lalu laporan lengkap. Pilihan "Compare with" berlaku untuk seluruh halaman.

const CUR = 0, PREV = 1, LY = 2;
const MONTHS = 3;       // index 3..14 = 12 bulan yang berakhir di bulan End Date
const MONTHS_LY = 15;   // index 15..26 = bulan yang sama tahun lalu

type Basis = 'prev' | 'ly';
type Metric = 'revenue' | 'gross_profit' | 'operating_profit' | 'net_profit';
const KPI_ICON: Record<Metric, React.ElementType> = { revenue: Database, gross_profit: BarChart3, operating_profit: TrendingUp, net_profit: PieChart };
const METRICS: { id: Metric; label: string; color: string }[] = [
  { id: 'revenue', label: 'Revenue', color: FS.own },
  { id: 'gross_profit', label: 'Gross profit', color: FS.own },
  { id: 'operating_profit', label: 'Operating profit', color: FS.own },
  { id: 'net_profit', label: 'Net profit', color: FS.keep },
];
const series = (m: PlMerged, k: Metric) => (k === 'revenue' ? m.revenue : m.sub(k));

export default function PlDefaultView({ clientId, segment, printedBy, onSegmentChange }: ViewProps) {
  const period = useBsPeriod(todayIso());
  const { from, to } = period;
  const [basis, setBasis] = useState<Basis>('prev');
  const periods = useMemo<Period[]>(() => {
    const cur = { start: from, end: to };
    const { prev, ly } = comparePeriods(cur);
    const [y, mo] = ym(to);
    const months = Array.from({ length: 12 }, (_, i) => { const p = monthPeriod(y, mo - 11 + i); return { ...p, end: p.end > to ? to : p.end }; });
    const lastYear = months.map(p => { const [yy, mm] = ym(p.start); const full = monthPeriod(yy - 1, mm); return { start: full.start, end: p.end === monthEnd(yy, mm) ? full.end : shiftYear(p.end) }; });
    return [cur, prev, ly, ...months, ...lastYear];
  }, [from, to]);
  const { data, merged: m, loading, error } = usePlSeries(clientId, periods, segment, period.valid);
  const company = data?.client.company_name ?? '';

  return (
    <div className="space-y-4">
      <PeriodFilter p={period} loading={loading}>
        <SegmentFilter key={clientId} clientId={clientId} value={segment} onChange={s => onSegmentChange?.(s)} />
        <div className={filterLabelCls}>
          Compare with
          <Segmented value={basis} onChange={setBasis} options={[['prev', 'Previous period'], ['ly', 'Last year']] as const} />
        </div>
      </PeriodFilter>
      <BsToolbar
        filters={null}
        loading={loading}
        exportReady={!!m && period.valid}
        templateSheet={{ sheet: 'PNL CF', asOf: to, from }}
        buildExport={() => plTemplateReport(m!, [CUR, basis === 'prev' ? PREV : LY], [periodLabel(periods[CUR]), periodLabel(periods[basis === 'prev' ? PREV : LY])], {
          title: 'Profit and Loss Statement', fileBase: `Profit-Loss-${from}_to_${to}`, companyName: company,
          subtitle: `For the period ${fmtLongDate(from)} – ${fmtLongDate(to)}`, printedBy,
          meta: [['Report Date', todayLong()], ['Currency', 'Indonesian Rupiah (IDR)'], ['Period', `${fmtLongDate(from)} – ${fmtLongDate(to)}`], ...(segment ? [[segment.type, segment.value] as [string, string]] : [])],
          period: { start: from, end: to }, note: segmentNote(segment), compare: { a: CUR, b: basis === 'prev' ? PREV : LY },
        })}
      />

      {!period.valid && <ErrorBlock message="The start date must be on or before the end date." />}
      {error && <ErrorBlock message={error} />}
      {loading && !m && <LoadingBlock />}
      <SegmentCoverageNotice coverage={data?.segment_coverage} />
      <MappingNotice meta={data?.client} />
      {m && <Dashboard key={`${from}:${to}`} m={m} periods={periods} basis={basis} warnings={data?.warnings ?? []} segmented={!!segment} />}
    </div>
  );
}

function Dashboard({ m, periods, basis, warnings, segmented }: { m: PlMerged; periods: Period[]; basis: Basis; warnings: React.ComponentProps<typeof WarningsPanel>['warnings']; /** Hanya 1 cabang / proyek: Trial Balance tidak dipisah seperti itu, jadi tidak dicocokkan. */ segmented: boolean }) {
  const { setCustom } = useActivePeriod();
  const [metric, setMetric] = useState<Metric>('revenue');
  const [month, setMonth] = useState(11);
  const [node, setNode] = useState<FlowKey>('operating_expenses');
  const [shape, setShape] = useState<'flow' | 'steps'>('flow');
  const [focus, setFocus] = useState<{ key: string; n: number } | null>(null);
  const [both, setBoth] = useState(false);

  const C = basis === 'prev' ? PREV : LY;
  const cmpName = basis === 'prev' ? 'the previous period' : 'the same dates last year';
  const cmpShort = basis === 'prev' ? 'vs previous period' : 'vs last year';
  const rev = m.revenue[CUR], net = m.netProfit[CUR];
  const empty = [rev, net, m.cogs[CUR], m.opex[CUR]].every(v => Math.abs(v) < 0.5);
  const dNet = net - m.netProfit[C];
  const pNet = pctChange(net, m.netProfit[C]);
  const monthLabels = periods.slice(MONTHS, MONTHS + 12).map(p => monthName(...ym(p.start)));
  const def = METRICS.find(x => x.id === metric)!;

  const f: FlowValues = { revenue: rev, cogs: m.cogs[CUR], gross: m.grossProfit[CUR], opex: m.opex[CUR], operating: m.operatingProfit[CUR], other: m.otherNet[CUR], tax: m.tax[CUR], net };
  const flowOk = canFlow(f);
  const kpis: Kpi[] = METRICS.map(x => ({ key: x.id, label: x.label, value: series(m, x.id)[CUR], prev: series(m, x.id)[C], suffix: cmpShort, icon: KPI_ICON[x.id] }));

  // Ke mana setiap 100 rupiah pendapatan pergi; saat rugi, yang ditampilkan adalah susunan bebannya.
  const costSegs = [
    { label: 'Cost of sales', value: f.cogs, color: FS.owe },
    { label: 'Operating expenses', value: f.opex, color: '#FDE3A7' },
    { label: 'Tax & other', value: f.tax - f.other, color: FS.rest },
  ];
  const profitable = net >= 0 && rev > 0 && costSegs.every(s => s.value >= -0.5 || s.label === 'Tax & other');

  const show = (key: string) => setFocus({ key, n: Date.now() });

  return (
    <>
      <StatementSummary
        status={empty ? undefined : { ok: net >= 0, label: net >= 0 ? 'Profitable period' : 'Loss for the period' }}
        badge={segmented ? undefined : <TbPill statement="profit_loss" />}
        note={<>{periodLabel(periods[CUR])}, compared with {cmpName} ({periodLabel(periods[C])}).</>}
        meterTitle={profitable ? 'Where every 100 rupiah of revenue went' : 'What the money was spent on'}
        segments={[...costSegs, ...(profitable ? [{ label: 'Net profit', value: net, color: FS.keep }] : [])]}
      >
        {empty ? 'There is no revenue or expense in this period yet.' : (
          <>
            The company {net >= 0 ? 'kept' : 'lost'} {idr(Math.abs(net))}{rev > 0 ? <> on {idr(rev)} of revenue</> : null}
            {pNet !== null && Math.abs(pNet) >= 0.05 ? <>, {Math.abs(pNet).toFixed(1)}% {dNet >= 0 ? 'better' : 'worse'} than {cmpName}</> : null}.
          </>
        )}
      </StatementSummary>
      {!segmented && <TbMismatch statement="profit_loss" />}

      <WarningsPanel warnings={warnings} />

      <KpiStrip items={kpis} active={metric} onSelect={k => setMetric(k as Metric)} />

      <section className="card-elevated-md rounded-xl">
        <div className="grid gap-x-8 gap-y-5 p-5 lg:grid-cols-[minmax(0,1fr)_17rem]">
          <Timeline height={296} name={def.label} color={def.color} kind="flow" selected={month} onSelect={setMonth}
            points={monthLabels.map((label, i) => ({ label, value: series(m, metric)[MONTHS + i], compare: series(m, metric)[MONTHS_LY + i] }))} />
          <MonthDetail m={m} i={month} label={monthLabels[month]} onOpen={() => { const p = periods[MONTHS + month]; setCustom(p.start, p.end); }} />
        </div>
      </section>

      <div className="grid items-stretch gap-4 xl:grid-cols-[minmax(0,1fr)_21rem]">
        <Card title="From revenue to net profit" hint="Click any part to see what is inside it."
          right={flowOk && <Segmented value={shape} onChange={setShape} options={[['flow', 'Flow'], ['steps', 'Steps']] as const} />}>
          {flowOk && shape === 'flow' ? (
            <>
              <div className="hidden sm:block"><ProfitFlow f={f} selected={node} onSelect={setNode} /></div>
              <div className="sm:hidden"><PlSteps f={f} selected={node} onSelect={setNode} /></div>
            </>
          ) : <PlSteps f={f} selected={node} onSelect={setNode} />}
        </Card>
        <NodeDrill m={m} node={node} C={C} cmpShort={cmpShort} range={periods[CUR]} onShow={show} />
      </div>

      <div className="grid items-stretch gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <WhatChanged m={m} C={C} cmpName={cmpName} from={basis === 'prev' ? 'Previous period' : 'Last year'} />
        <Card title="How efficient is the business?" hint="Share of revenue left after each layer of cost. The dark mark shows the comparison period.">
          <div className="space-y-5 pt-1">
            {([['Gross margin', m.grossProfit, FS.own, 'Left after the direct cost of what was sold.'], ['Operating margin', m.operatingProfit, FS.own, 'Left after running the business day to day.'], ['Net margin', m.netProfit, FS.keep, 'Left for the owners after interest and tax.']] as const).map(([label, v, color, help]) => {
              const a = margin(v[CUR], rev), b = margin(v[C], m.revenue[C]);
              return <RatioScale key={label} label={label} color={color} help={help} value={a} prev={b} max={Math.max(50, Math.ceil(Math.max(a ?? 0, b ?? 0) / 25) * 25)} text={a === null ? '–' : `${a.toFixed(1)}%`} prevText={b === null ? undefined : `${b.toFixed(1)}%`} />;
            })}
          </div>
        </Card>
      </div>

      <Card title="Worth knowing"><Findings wide items={insights(m, C, cmpName)} /></Card>

      <PlTable
        m={m}
        title={<h2 data-zafeb-type="card-title" className="text-neutral-900">Full statement</h2>}
        right={<label className="flex cursor-pointer items-center gap-2 !text-xs text-neutral-600"><input type="checkbox" checked={both} onChange={e => setBoth(e.target.checked)} className="accent-[#0F7D4E]" /> Show both comparisons</label>}
        colCount={both ? 8 : 5}
        minWidth={both ? 1080 : 720}
        focus={focus}
        glRange={periods[CUR]}
        head={
          <tr className={thRowCls}>
            <th className={thCls}>Account</th>
            <th className={thCls}>This period</th>
            <th className={thCls}>% of revenue</th>
            {(both ? [PREV, LY] : [C]).map(i => (
              <React.Fragment key={i}><th className={thCls} title={periodLabel(periods[i])}>{i === PREV ? 'Previous period' : 'Last year'}</th><th className={thCls}>Change</th><th className={thCls}>Change %</th></React.Fragment>
            ))}
          </tr>
        }
        cells={(v, c) => <ValueCells v={v} c={c} rev={rev} cols={both ? [PREV, LY] : [C]} />}
      />
    </>
  );
}

function ValueCells({ v, c, rev, cols }: { v: number[]; c: CellCtx; rev: number; cols: number[] }) {
  const cls = c.level === 'account' ? 'py-1 text-neutral-500' : c.level === 'line' ? 'py-1.5 text-neutral-800' : 'text-neutral-900';
  const share = rev > 0 ? (v[CUR] / rev) * 100 : null;
  return (
    <>
      <Num v={v[CUR]} bold={c.bold} className={`${cls} font-semibold`} />
      <td className="px-3 py-1.5 text-right tabular-nums text-neutral-600">
        {share === null ? '–' : (
          <span className="inline-flex items-center justify-end gap-2">
            <span className="hidden h-1.5 w-16 overflow-hidden rounded-full bg-neutral-300/60 md:inline-block"><span className="block h-full rounded-full" style={{ width: `${Math.min(100, Math.abs(share))}%`, background: share < 0 ? FS.neg : c.upIsGood ? FS.own : FS.owe }} /></span>
            <span className="w-12">{share.toFixed(1)}%</span>
          </span>
        )}
      </td>
      {cols.map(i => (
        <React.Fragment key={i}>
          <Num v={v[i]} bold={c.bold} className={cls} />
          <Num v={v[CUR] - v[i]} bold={c.bold} className={cls} />
          <PctCell cur={v[CUR]} prev={v[i]} upIsGood={c.upIsGood} />
        </React.Fragment>
      ))}
    </>
  );
}

// ── Bulan terpilih ───────────────────────────────────────────────────

function MonthDetail({ m, i, label, onOpen }: { m: PlMerged; i: number; label: string; onOpen: () => void }) {
  const a = MONTHS + i, b = MONTHS_LY + i;
  const rows: { label: string; v: number[]; color: string; good: boolean }[] = [
    { label: 'Revenue', v: m.revenue, color: FS.own, good: true },
    { label: 'Cost of sales', v: m.cogs, color: FS.owe, good: false },
    { label: 'Operating expenses', v: m.opex, color: FS.owe, good: false },
    { label: 'Net profit', v: m.netProfit, color: FS.keep, good: true },
  ];
  const max = Math.max(1, ...rows.map(r => Math.abs(r.v[a])));
  return (
    <aside className="flex flex-col border-neutral-200 lg:border-l lg:pl-6" aria-live="polite">
      <p className="text-sm font-semibold text-neutral-900">{label}</p>
      <p className="text-[11px] text-neutral-500">Click another month in the chart</p>
      <ul className="mt-3 flex-1 space-y-3">
        {rows.map(r => (
          <li key={r.label} className="text-xs">
            <span className="flex items-baseline justify-between gap-2"><span className="text-neutral-600">{r.label}</span><span className={`font-semibold tabular-nums ${r.v[a] < -0.004 ? 'text-red-700' : 'text-neutral-900'}`} title={`${fmtRp(r.v[a])}`}>{fmtCompact(r.v[a])}</span></span>
            <span className="mt-1 block h-1.5 rounded-full bg-neutral-100"><span className="block h-full rounded-full motion-safe:transition-[width] motion-safe:duration-300" style={{ width: `${(Math.abs(r.v[a]) / max) * 100}%`, background: r.v[a] < 0 ? FS.neg : r.color }} /></span>
            <span className="mt-0.5 block"><Change cur={r.v[a]} prev={r.v[b]} upIsGood={r.good} suffix="vs last year" /></span>
          </li>
        ))}
      </ul>
      <button type="button" onClick={onOpen} className={`${btnGhost} mt-3 self-start print:hidden`}>View only {label.split(' ')[0]}</button>
    </aside>
  );
}

// ── Aliran & rincian ─────────────────────────────────────────────────

function PlSteps({ f, selected, onSelect }: { f: FlowValues; selected: FlowKey; onSelect: (k: FlowKey) => void }) {
  return (
    <Waterfall height={300} start={{ label: 'Revenue', value: f.revenue, color: FS.own }} end={{ label: 'Net profit', value: f.net, color: FS.keep }}
      selected={selected} onSelect={k => onSelect(k as FlowKey)}
      steps={[
        { key: 'cost_of_sales', label: 'Cost of sales', delta: -f.cogs, color: FS.owe },
        { key: 'operating_expenses', label: 'Operating expenses', delta: -f.opex, color: FS.owe },
        { key: 'other_net', label: 'Other, net', delta: f.other, color: f.other < 0 ? FS.owe : FS.alt },
        { key: 'income_tax', label: 'Income tax', delta: -f.tax, color: FS.owe },
      ]} />
  );
}

const lineRows = (s: MSection, C: number, sign = 1): DrillLine[] => s.lines.map(l => ({
  key: `${s.key}:${l.key}`, label: l.label, value: sign * l.v[CUR], prev: sign * l.v[C],
  accounts: l.accounts.map(a => ({ code: a.code, name: a.name, value: sign * a.v[CUR] })),
}));

function NodeDrill({ m, node, C, cmpShort, range, onShow }: { m: PlMerged; node: FlowKey; C: number; cmpShort: string; range: Period; onShow: (key: string) => void }) {
  const rev = m.revenue[CUR];
  const part = (label: string, v: number[], sign: number): DrillLine => ({ key: label, label, value: sign * v[CUR], prev: sign * v[C] });
  const D: Record<FlowKey, { title: string; v: number[]; color: string; good: boolean; lines: DrillLine[]; sec?: string }> = {
    revenue: { title: 'Revenue', v: m.revenue, color: FS.own, good: true, lines: lineRows(m.sec('revenue'), C), sec: 'revenue' },
    cost_of_sales: { title: 'Cost of sales', v: m.cogs, color: FS.owe, good: false, lines: lineRows(m.sec('cost_of_sales'), C), sec: 'cost_of_sales' },
    operating_expenses: { title: 'Operating expenses', v: m.opex, color: FS.owe, good: false, lines: lineRows(m.sec('operating_expenses'), C), sec: 'operating_expenses' },
    other_net: { title: 'Other income and expense', v: m.otherNet, color: FS.alt, good: true, lines: lineRows(m.sec('other_net'), C), sec: 'other_net' },
    income_tax: { title: 'Income tax', v: m.tax, color: FS.owe, good: false, lines: lineRows(m.sec('income_tax'), C), sec: 'income_tax' },
    gross_profit: { title: 'Gross profit', v: m.grossProfit, color: FS.own, good: true, lines: [part('Revenue', m.revenue, 1), part('Cost of sales', m.cogs, -1)] },
    operating_profit: { title: 'Operating profit', v: m.operatingProfit, color: FS.own, good: true, lines: [part('Gross profit', m.grossProfit, 1), part('Operating expenses', m.opex, -1)] },
    net_profit: { title: 'Net profit', v: m.netProfit, color: FS.keep, good: true, lines: [part('Operating profit', m.operatingProfit, 1), part('Other, net', m.otherNet, 1), part('Income tax', m.tax, -1)] },
  };
  const d = D[node];
  const s = margin(d.v[CUR], rev);
  return <DrillPanel title={d.title} color={d.color} total={d.v[CUR]} prev={d.v[C]} compareLabel={cmpShort} upIsGood={d.good} share={s === null || node === 'revenue' ? undefined : `${s.toFixed(1)}% of revenue`} lines={d.lines} range={range} onShow={d.sec ? () => onShow(d.sec!) : undefined} />;
}

// ── Penyebab perubahan ───────────────────────────────────────────────

function WhatChanged({ m, C, cmpName, from }: { m: PlMerged; C: number; cmpName: string; from: string }) {
  const [metric, setMetric] = useState<'net_profit' | 'revenue'>('net_profit');
  const v = series(m, metric);
  const steps = useMemo(() => {
    if (metric === 'net_profit') return profitSteps(m, C, CUR, 'net_profit').map(s => ({ name: s.name.replace(/ (Increase|Decrease)$/, ''), delta: s.delta }));
    const movers = plMovers(m, ['revenue'], C, CUR, 3);
    const other = (v[CUR] - v[C]) - movers.reduce((t, x) => t + x.delta, 0);
    return [...movers.map(x => ({ name: x.label, delta: x.delta })), ...(Math.abs(other) >= 0.5 ? [{ name: 'Other', delta: other }] : [])];
  }, [m, metric, C, v]);
  return (
    <Card title="What moved the result?" hint={`Green lifted ${metric === 'revenue' ? 'revenue' : 'net profit'} compared with ${cmpName}, red pulled it down.`}
      right={<Segmented value={metric} onChange={setMetric} options={[['net_profit', 'Net profit'], ['revenue', 'Revenue']] as const} />}>
      <Waterfall height={250} start={{ label: from, value: v[C], color: '#94A3B8' }} end={{ label: 'This period', value: v[CUR], color: metric === 'revenue' ? FS.own : FS.keep }}
        steps={steps.map(s => ({ key: s.name, label: s.name, delta: s.delta }))} />
    </Card>
  );
}

function insights(m: PlMerged, C: number, cmpName: string): { tone: 'good' | 'bad' | 'flat'; text: string }[] {
  const out: { tone: 'good' | 'bad' | 'flat'; text: string }[] = [];
  const pc = (a: number, b: number) => { const p = pctChange(a, b); return p === null ? '' : ` (${Math.abs(p).toFixed(1)}%)`; };
  const dR = m.revenue[CUR] - m.revenue[C];
  const top = plMovers(m, ['revenue'], C, CUR, 4).find(x => Math.sign(x.delta) === Math.sign(dR));
  out.push(Math.abs(dR) < 0.5 ? { tone: 'flat', text: `Revenue is unchanged from ${cmpName}.` }
    : { tone: dR > 0 ? 'good' : 'bad', text: `Revenue ${dR > 0 ? 'rose' : 'fell'} by ${idr(Math.abs(dR))}${pc(m.revenue[CUR], m.revenue[C])}${top ? `, mostly from ${top.label}` : ''}.` });
  const cost = plMovers(m, ['cost_of_sales', 'operating_expenses'], C, CUR, 1)[0];
  if (cost) out.push({ tone: cost.delta > 0 ? 'bad' : 'good', text: `The cost that changed most is ${cost.label}: ${cost.delta > 0 ? 'up' : 'down'} ${idr(Math.abs(cost.delta))} from ${cmpName}.` });
  const a = margin(m.grossProfit[CUR], m.revenue[CUR]), b = margin(m.grossProfit[C], m.revenue[C]);
  if (a !== null && b !== null) out.push({ tone: Math.abs(a - b) < 0.1 ? 'flat' : a > b ? 'good' : 'bad', text: `Gross margin ${Math.abs(a - b) < 0.1 ? 'held at' : `moved from ${b.toFixed(1)}% to`} ${a.toFixed(1)}%.` });
  const np = m.netProfit.slice(MONTHS, MONTHS + 12);
  const hi = np.indexOf(Math.max(...np));
  if (np.some(x => Math.abs(x) > 0.5)) out.push({ tone: 'flat', text: `The strongest month of the last 12 was ${monthName(...ym(m.periods[MONTHS + hi].start), 'long')}, with net profit of ${idr(np[hi])}. Data through ${fmtDate(m.periods[CUR].end)}.` });
  return out;
}
