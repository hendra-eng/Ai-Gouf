'use client';

import ZafebSelect from '@/components/shared/ZafebSelect';
import React, { useState, useMemo, useCallback, useEffect, useRef } from 'react';
import { ChevronLeft, ChevronRight, ChevronDown, Check, Search, Store, Trophy, ShoppingCart, Percent, CreditCard, Banknote, AlertTriangle, Info } from 'lucide-react';
import { formatIDR } from '../../lib/groupAnalytics';
import InteractiveDonutChart, { type DonutLivePreview } from '@/components/shared/InteractiveDonutChart';
import { AreaChart, Area, XAxis, YAxis, CartesianGrid, Tooltip, ReferenceLine, ResponsiveContainer } from 'recharts';
import { useLanguage } from '@/lib/language';
import { useActiveClient } from '@/lib/activeClient';
import { useSalesInvoices, formatTanggalSingkat, type BackendSalesInvoice } from '@/lib/salesStore';
import {
  buildTrendIndex, buildSeries, buildTicks, makeBounds, pickGranularity, zoomRange, panRange, utc, addGran, DAY_MS,
  niceTicksRange, buildSeriesInterval, makeBoundsForInterval, defaultWindowForInterval,
  intervalStart, intervalNext, isIntraday, INTERVALS, INTERVAL_BY_ID,
  type TimeRange, type TrendPoint, type TickInfo, type Granularity, type IntervalId, type IntervalDef,
} from './salesTrendTime';
import SalesChartCrosshair from './SalesChartCrosshair';
import { salesFont } from './salesFont';
import SalesLoading from './SalesLoading';
import SalesCandleLayer, { type SalesChartType } from './SalesCandleLayer';

// ── Sumbu Y: lebarnya dihitung otomatis dari label harga terlebar (lihat salesAxisWidth di
// dalam komponen), dan margin kiri chart = 0, supaya label harga terlebar mulai tepat di
// tepi kiri kartu -- sejajar dengan judul di atasnya. Overlay drag-zoom sumbu Y mengikuti
// lebar yang sama (sama pola dengan chart Financial Overview / Balance Sheet). ──
const SALES_PLOT_LEFT = 0;        // margin.left AreaChart
const SALES_AXIS_GAP = 5;         // jarak label harga ke garis sumbu Y (offset tick Recharts + geser teks)
const SALES_SPRING_MS = 380;
// Sumbu waktu (X) ala TradingView: tarik di area label bulan = zoom, tarik di grafik = geser.
const SALES_XAXIS_HEIGHT = 34;
const SALES_PLOT_RIGHT = 10;      // margin.right AreaChart
const SALES_CHART_HEIGHT = 220;
const SALES_PLOT_TOP = 5;         // margin.top AreaChart
const SALES_TIME_ZOOM_PX = 220;   // jarak tarik (px) untuk melebarkan/menyempitkan jendela ~2,7x
const SALES_AXIS_BORDER = '#404040'; // abu gelap untuk garis tepi sumbu harga & bulan
const SALES_POSTED_COLOR = '#10B981'; // hijau: bagian sales yang sudah diposting
const SALES_LINE_COLOR = '#2563EB';  // biru garis chart (sama dengan warna nomor invoice)
const salesEaseOutQuint = (t: number) => 1 - Math.pow(1 - t, 5);

// Kartu KPI Overview -- desain sama dengan kartu KPI di tab Source Data, Sales
// Transaction & Posted (garis aksen atas, gradasi hijau lembut, kilau di sudut,
// ikon, bar proporsi). Nada hijau brand; 'warn'/'danger' hanya dipakai saat ada
// peringatan (belum diposting, piutang, jatuh tempo).
type KpiTone = 'slate' | 'amber' | 'green' | 'sky' | 'warn' | 'danger';
const KPI_TONE: Record<KpiTone, { strip: string; iconBg: string; iconText: string; bar: string; glow: string; border: string }> = {
  slate: { strip: 'bg-blue-600', iconBg: 'bg-blue-50', iconText: 'text-blue-600', bar: 'bg-blue-600', glow: '', border: 'border-neutral-300' },
  amber: { strip: 'bg-amber-500', iconBg: 'bg-amber-50', iconText: 'text-amber-600', bar: 'bg-amber-500', glow: '', border: 'border-neutral-300' },
  green: { strip: 'bg-teal-600', iconBg: 'bg-teal-50', iconText: 'text-teal-600', bar: 'bg-teal-600', glow: '', border: 'border-neutral-300' },
  sky: { strip: 'bg-sky-500', iconBg: 'bg-sky-50', iconText: 'text-sky-600', bar: 'bg-sky-500', glow: '', border: 'border-neutral-300' },
  warn: { strip: 'bg-orange-500', iconBg: 'bg-orange-50', iconText: 'text-orange-600', bar: 'bg-orange-500', glow: '', border: 'border-neutral-300' },
  danger: { strip: 'bg-red-600', iconBg: 'bg-red-50', iconText: 'text-red-600', bar: 'bg-red-600', glow: '', border: 'border-neutral-300' },
};

function OverviewKpiTile({ label, value, sub, pct, pctLabel, tone, icon: Icon }: {
  label: string;
  value: string;
  sub?: string;
  pct: number;
  pctLabel: string;
  tone: KpiTone;
  icon: React.ElementType;
}) {
  const c = KPI_TONE[tone];
  const p = Math.min(100, Math.max(0, Math.round(Number.isFinite(pct) ? pct : 0)));
  return (
    <div className={`relative overflow-hidden rounded-[10px] border ${c.border} bg-white p-4 pt-5 shadow-sm transition-[border-color,box-shadow] duration-200 hover:border-neutral-700 hover:ring-1 hover:ring-neutral-700`}>
      <span className={`absolute inset-x-0 top-0 h-0.5 ${c.strip}`} />
      <div className="relative flex items-start justify-between gap-2">
        <p data-zafeb-type="kpi-label" className="min-w-0 truncate text-xs font-semibold uppercase tracking-wide text-neutral-600" title={label}>{label}</p>
        <span className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-lg ring-1 ring-neutral-200 ${c.iconBg}`}>
          <Icon size={16} className={c.iconText} />
        </span>
      </div>
      <p data-zafeb-type="kpi-compact" className="relative mt-1 truncate text-lg font-semibold tabular-nums tracking-tight text-neutral-900" title={value}>{value}</p>
      <p className="relative h-4 truncate text-[11px] font-medium text-neutral-500">{sub ?? '\u00A0'}</p>
      <div className="relative mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-neutral-200">
        <div className={`h-full rounded-full ${c.bar}`} style={{ width: `${p > 0 ? Math.max(p, 3) : 0}%` }} />
      </div>
      <p className="relative mt-1 truncate text-[11px] font-medium text-neutral-600">{p}% {pctLabel}</p>
    </div>
  );
}

const pctOf = (n: number, d: number) => (d > 0 ? (n / d) * 100 : 0);

// Dropdown filter kustom -- sama dengan FilterSelect di tab Sales Transaction
// & Posted: selalu terbuka ke bawah, bisa di-scroll, hover/terpilih hijau brand.
interface FilterOption { value: string; label: string; short?: string }

function FilterSelect({ value, onChange, options, searchable: searchableProp, title, neutral }: {
  value: string;
  onChange: (v: string) => void;
  options: FilterOption[];
  searchable?: boolean;
  title?: string;
  neutral?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState('');
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false); };
    document.addEventListener('mousedown', onDown);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onDown);
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);

  const current = options.find(o => o.value === value) ?? options[0];
  const searchable = searchableProp ?? options.length > 10;
  const needle = q.trim().toLowerCase();
  const shown = needle ? options.filter(o => o.label.toLowerCase().includes(needle)) : options;

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        onClick={() => { setOpen(v => !v); setQ(''); }}
        aria-haspopup="listbox"
        aria-expanded={open}
        title={title}
        className={`flex items-center gap-2 text-xs border rounded-[6px] px-3 py-1.5 bg-card text-foreground transition-colors ${neutral ? (open ? 'border-neutral-700 ring-2 ring-neutral-300' : 'border-neutral-300 hover:border-neutral-500 hover:bg-neutral-50') : (open ? 'border-primary ring-2 ring-primary/20' : 'border-primary/60 hover:border-primary hover:bg-slate-50')}`}
      >
        <span className="truncate max-w-[170px]">{current?.short ?? current?.label}</span>
        <ChevronDown size={14} className={`shrink-0 text-muted-foreground transition-transform ${open ? 'rotate-180' : ''}`} />
      </button>
      {open && (
        <div className="absolute left-0 top-full z-30 mt-1 w-max min-w-full max-w-[320px] rounded-[6px] border border-slate-300 bg-card shadow-xl">
          {searchable && (
            <div className="border-b border-border p-2">
              <input
                autoFocus
                value={q}
                onChange={e => setQ(e.target.value)}
                placeholder="Cari..."
                className="w-full rounded-md border border-border px-2 py-1.5 text-xs focus:outline-none focus:ring-2 focus:ring-primary/30"
              />
            </div>
          )}
          <ul role="listbox" className="max-h-72 overflow-y-auto py-1">
            {shown.length === 0 && <li className="px-4 py-2 text-sm text-muted-foreground">Tidak ditemukan</li>}
            {shown.map(o => {
              const selected = o.value === value;
              return (
                <li key={o.value} role="option" aria-selected={selected}>
                  <button
                    type="button"
                    onClick={() => { onChange(o.value); setOpen(false); }}
                    className={`flex w-full items-center justify-between gap-3 px-4 py-2 text-left text-sm transition-colors hover:bg-neutral-300 hover:text-neutral-900 ${selected ? 'bg-neutral-200 font-semibold text-neutral-900' : 'text-neutral-700'}`}
                  >
                    <span className="truncate">{o.label}</span>
                    {selected && <Check size={14} className="shrink-0" />}
                  </button>
                </li>
              );
            })}
          </ul>
        </div>
      )}
    </div>
  );
}

// Pilihan dropdown timeframe & bentuk grafik Tren Sales.
const INTERVAL_OPTIONS: FilterOption[] = [
  { value: 'auto', label: 'Auto', short: 'Auto' },
  // Invoice hanya punya tanggal (tanpa jam), jadi timeframe di bawah 1 hari tidak ditawarkan.
  ...INTERVALS.filter((d) => !isIntraday(d)).map((d) => ({ value: d.id, label: `${d.label} · ${d.title}`, short: d.label })),
];
const CHART_TYPE_OPTIONS: FilterOption[] = [
  { value: 'area', label: 'Area' },
  { value: 'line', label: 'Line' },
  { value: 'column', label: 'Column' },
];

function buildPageItems(current: number, total: number): (number | '…')[] {
  if (total <= 7) return Array.from({ length: total }, (_, i) => i + 1);
  const pages = new Set<number>([1, total, current - 1, current, current + 1]);
  if (current <= 3) { pages.add(2); pages.add(3); pages.add(4); }
  if (current >= total - 2) { pages.add(total - 1); pages.add(total - 2); pages.add(total - 3); }
  const sorted = Array.from(pages).filter(n => n >= 1 && n <= total).sort((a, b) => a - b);
  const items: (number | '…')[] = [];
  sorted.forEach((n, i) => {
    if (i > 0 && n - sorted[i - 1] > 1) items.push('…');
    items.push(n);
  });
  return items;
}

// Warna status invoice: lembut (tint -50, teks -700, garis -200) supaya tetap elegan.
// Draft abu (belum diproses) -> Review kuning (perlu dicek) -> Approved biru (siap posting)
// -> Posted teal (sudah masuk jurnal) -> Partial oranye (baru dibayar sebagian) -> Paid hijau (lunas).
const STATUS_STYLE: Record<string, { pill: string; dot: string }> = {
  Draft: { pill: 'bg-slate-200 text-slate-800 border-slate-400', dot: 'bg-slate-500' },
  Review: { pill: 'bg-amber-100 text-amber-900 border-amber-300', dot: 'bg-amber-600' },
  Approved: { pill: 'bg-blue-100 text-blue-800 border-blue-300', dot: 'bg-blue-600' },
  Posted: { pill: 'bg-teal-100 text-teal-800 border-teal-300', dot: 'bg-teal-600' },
  Partial: { pill: 'bg-orange-100 text-orange-800 border-orange-300', dot: 'bg-orange-600' },
  Paid: { pill: 'bg-emerald-100 text-emerald-800 border-emerald-300', dot: 'bg-emerald-600' },
};
const STATUS_STYLE_FALLBACK = { pill: 'bg-neutral-100 text-neutral-600 border-neutral-300', dot: 'bg-neutral-400' };
const NAV_BTN = 'flex h-8 w-8 items-center justify-center rounded-lg border border-border bg-card text-slate-600 hover:bg-slate-100 disabled:opacity-40 disabled:cursor-not-allowed disabled:hover:bg-card';

interface SalesDragPreview {
  index: number;
  value: number;
}

// Teks label sumbu Y: nominal angka penuh tanpa awalan "Rp". Dipakai juga untuk mengukur
// lebar sumbu, jadi harus satu sumber dengan yang digambar SalesYTick.
const salesYLabel = (value: number) =>
  new Intl.NumberFormat('id-ID', { maximumFractionDigits: 0 }).format(Math.round(value));

// Label sumbu Y: rata kanan (menempel ke garis sumbu), dalam satu baris.
function SalesYTick({ x, y, payload }: { x?: number; y?: number; payload?: { value: number } }) {
  if (x == null || y == null || !payload) return null;
  return (
    <g>
      <text x={x + 4} y={y} dy={4} textAnchor="end" fontSize={10} fill="#8a8a8a">{salesYLabel(payload.value)}</text>
    </g>
  );
}

// Label sumbu X: tahun/bulan tebal, tanggal tipis; tahun muncul di baris bawah Januari.
function SalesXTick({ x, y, payload, info }: { x?: number; y?: number; payload?: { value: number }; info: Map<number, TickInfo> }) {
  const tick = payload ? info.get(payload.value) : undefined;
  if (!tick || x == null || y == null) return null;
  const strong = tick.kind !== 'day';
  return (
    <g transform={`translate(${x},${y})`}>
      <text x={0} y={0} dy={12} textAnchor="middle" fontSize={11} fontWeight={strong ? 600 : 400} fill={strong ? '#525252' : '#8a8a8a'}>
        {tick.label}
      </text>
      {tick.sub && (
        <text x={0} y={0} dy={26} textAnchor="middle" fontSize={11} fontWeight={700} fill="#404040">
          {tick.sub}
        </text>
      )}
    </g>
  );
}

// ── Kartu Sales per Branch (donut) & Top Customer (leaderboard) ──
// Desain mengikuti kartu KPI di atas: palet hijau brand, strip aksen, glow
// mint lembut, ikon dalam chip, angka tabular.
// Warna cerah & berbeda-beda tiap irisan. Irisan "Unassigned" sengaja abu-abu supaya jelas = belum diisi.
const BRANCH_COLORS = ['#3B82F6', '#10B981', '#F59E0B', '#EC4899', '#8B5CF6', '#06B6D4'];
const BRANCH_UNASSIGNED_COLOR = '#94A3B8';
const BRANCH_OTHERS_COLOR = '#CBD5E1';

const fmtPct = (p: number) => `${p > 0 && p < 10 ? p.toFixed(1) : p.toFixed(0)}%`;

// ── Pembulatan yang jumlahnya selalu pas (metode largest remainder) ──
// Membulatkan tiap angka sendiri-sendiri bikin jumlah legenda meleset dari total
// (mis. 100% + 0,1% = 100,1%, atau Rp 1,10M + Rp 1Jt != Rp 1,11M). Di sini
// pembulatan dibagi bersama: sisa pembulatan diberikan ke yang pecahannya terbesar.
function largestRemainder(rawUnits: number[], targetUnits: number): number[] {
  const base = rawUnits.map((r) => Math.floor(r));
  let left = targetUnits - base.reduce((a, b) => a + b, 0);
  const order = rawUnits.map((r, i) => ({ i, frac: r - base[i] })).sort((a, b) => b.frac - a.frac);
  const out = base.slice();
  for (let k = 0; left > 0 && k < order.length; k++, left--) out[order[k].i] += 1;
  return out;
}

// Persen satu desimal yang dijamin berjumlah tepat 100,0.
function allocatePcts(values: number[]): number[] {
  const sum = values.reduce((a, b) => a + b, 0);
  if (sum <= 0 || values.some((v) => v < 0)) return values.map(() => 0);
  return largestRemainder(values.map((v) => (v / sum) * 1000), 1000).map((u) => u / 10);
}
const pctLabel = (p: number, value = 1) =>
  p === 0 && value > 0 ? '<0.1%' : Number.isInteger(p) ? `${p}%` : `${p.toFixed(1)}%`;

// Nominal ringkas yang dijamin berjumlah pas dengan totalnya. Di rentang miliar
// ("M") angka dihitung dalam resolusi juta, ditulis 3 desimal (Rp 1,104M) supaya
// cabang kecil (Rp 1Jt) tidak hilang karena dibulatkan ke 0,01M.
function allocateMoney(values: number[], total: number): string[] {
  if (total >= 1e9 && values.every((v) => v >= 0)) {
    const units = largestRemainder(values.map((v) => v / 1e6), Math.round(total / 1e6));
    return units.map((u, i) =>
      u >= 1000 ? `Rp ${(u / 1000).toFixed(3).replace('.', ',')}M` : u > 0 ? `Rp ${u}Jt` : formatIDR(values[i], true)
    );
  }
  return values.map((v) => formatIDR(v, true));
}
// Inisial avatar: abaikan keterangan dalam kurung (mis. "AHIN (ATX)" -> "A"), hanya huruf/angka.
// >= 2 kata -> huruf depan 2 kata pertama ("TEGUH PS" -> "TP"); 1 kata -> 1 huruf depan ("SETIAWAN" -> "S").
const initialsOf = (name: string) => {
  const cleaned = name.replace(/\(.*$/, ' ').replace(/[^\p{L}\p{N}\s]/gu, ' ');
  const words = cleaned.split(/\s+/).filter(Boolean);
  const src = words.length ? words : name.replace(/[^\p{L}\p{N}]/gu, ' ').split(/\s+/).filter(Boolean);
  if (src.length === 0) return '?';
  const out = src.length >= 2 ? src[0][0] + src[1][0] : src[0][0];
  return out.toUpperCase();
};

function SalesCardHeader({ icon: Icon, title, subtitle, right, neutral }: {
  icon: React.ElementType;
  title: string;
  subtitle: string;
  right?: React.ReactNode;
  neutral?: boolean;
}) {
  return (
    <div className="mb-4 flex items-start justify-between gap-3">
      <div className="flex min-w-0 items-start gap-3">
        <span className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-lg ${neutral ? 'bg-neutral-100 text-neutral-700 ring-1 ring-neutral-200' : 'bg-[#ECFDF5] text-[#047857] shadow-sm ring-1 ring-white'}`}>
          <Icon size={17} />
        </span>
        <div className="min-w-0">
          <h2 data-zafeb-type="card-title" className={`truncate text-sm ${neutral ? 'font-semibold text-neutral-900' : 'font-bold text-foreground'}`}>{title}</h2>
          <p className={`mt-0.5 text-xs ${neutral ? 'text-neutral-500' : 'text-muted-foreground'}`}>{subtitle}</p>
        </div>
      </div>
      {right}
    </div>
  );
}

type DonutRow = { name: string; value: number };
type DonutMode = 'branch' | 'type';

// Donut komposisi sales. Default: per cabang kalau ada invoice yang cabangnya terisi; kalau semua cabang
// kosong (semua "Unassigned" = 100%, tidak informatif) otomatis pindah ke per tipe transaksi.
// Kalau keduanya tersedia, pengguna bisa pindah lewat toggle kecil di kanan atas kartu.
function BranchDonutCard({ branches, types, total, hasBranch }: { branches: DonutRow[]; types: DonutRow[]; total: number; hasBranch: boolean }) {
  const { t } = useLanguage();
  const [picked, setPicked] = useState<DonutMode | null>(null);
  const mode: DonutMode = hasBranch ? (picked ?? 'branch') : 'type';
  const rows = mode === 'branch' ? branches : types;
  // Sama seperti Purchase Status: klik segmen (atau baris legenda) -> segmen
  // membesar, yang lain meredup, dan kotak di tengah donut menampilkan nama
  // irisan + persen + nilainya. Tarik garis pemisah untuk preview "what-if".
  const [active, setActive] = useState<number | null>(null);
  const [live, setLive] = useState<DonutLivePreview[] | null>(null);

  const segs = useMemo(() => {
    let ci = 0;
    const list = rows.map((b) => {
      const unassigned = b.name === 'Unassigned';
      return {
        name: unassigned ? t('Unassigned') : b.name,
        value: b.value,
        color: unassigned ? BRANCH_UNASSIGNED_COLOR : BRANCH_COLORS[ci++ % BRANCH_COLORS.length],
      };
    });
    const rest = total - rows.reduce((s2, b) => s2 + b.value, 0);
    if (total > 0 && rest > 1) list.push({ name: t('Others'), value: rest, color: BRANCH_OTHERS_COLOR });
    return list;
  }, [rows, total, t]);

  // Jumlah segmen bisa berubah (ganti company / data baru) -> reset pilihan.
  useEffect(() => { setActive(null); setLive(null); }, [segs.length, mode]);

  // Angka yang sedang tampil (nilai asli, atau nilai preview saat garis pemisah ditarik),
  // lalu dibulatkan bersama supaya persen = 100,0% dan nominal = total.
  const shownValues = useMemo(() => (live ? live.map((p) => p.value) : segs.map((sg) => sg.value)), [live, segs]);
  const shownTotal = useMemo(() => shownValues.reduce((a, b) => a + b, 0), [shownValues]);
  const shownPcts = useMemo(() => allocatePcts(shownValues), [shownValues]);
  const shownMoney = useMemo(() => allocateMoney(shownValues, shownTotal), [shownValues, shownTotal]);
  const toggle = (i: number) => setActive((prev) => (prev === i ? null : i));

  return (
    <div className="card-elevated-md flex h-full flex-col rounded-xl p-5">
      <SalesCardHeader
        neutral
        icon={Store}
        title={mode === 'branch' ? t('Sales per Branch') : t('Sales per Transaction Type')}
        subtitle={mode === 'branch' ? t('Gross sales by branch') : t('Gross sales by transaction type')}
        right={hasBranch ? (
          <div className="flex shrink-0 rounded-full bg-neutral-100 p-0.5 text-[11px] font-semibold ring-1 ring-neutral-200">
            {(['branch', 'type'] as DonutMode[]).map((m) => (
              <button
                key={m}
                type="button"
                onClick={() => setPicked(m)}
                className={`rounded-full px-2.5 py-1 transition-colors ${mode === m ? 'bg-white text-neutral-900 shadow-sm' : 'text-neutral-500 hover:text-neutral-800'}`}
              >
                {m === 'branch' ? t('By Branch') : t('By Type')}
              </button>
            ))}
          </div>
        ) : undefined}
      />
      {segs.length === 0 || total <= 0 ? (
        <p className="py-10 text-center text-xs text-muted-foreground">{t('Belum ada data.')}</p>
      ) : (
        <>
          <div className="mx-auto w-full max-w-[220px] shrink-0">
            <InteractiveDonutChart
              data={segs}
              height={190}
              centerLabel={allocateMoney([total], total)[0]}
              centerSubLabel={t('Total Sales')}
              activeIndex={active}
              onActiveChange={setActive}
              onLiveChange={setLive}
              rawValue
              minVisibleDeg={5}
              formatValue={(v, i) => shownMoney[i] ?? formatIDR(v, true)}
              formatPct={(p, i) => pctLabel(shownPcts[i] ?? p, shownValues[i] ?? 1)}
            />
          </div>

          <ul className="mt-4 space-y-1">
            {segs.map((a, i) => {
              return (
                <li
                  key={`legend-${a.name}-${i}`}
                  onClick={() => toggle(i)}
                  className={`flex cursor-pointer items-center gap-2 rounded-md px-2 py-1.5 text-xs transition-colors ${active === i ? 'bg-neutral-100' : 'hover:bg-neutral-50'}`}
                >
                  <span className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: a.color }} />
                  <span className={`min-w-0 flex-1 truncate ${active === i ? 'font-bold' : 'font-medium'} text-foreground`} title={a.name}>{a.name}</span>
                  <span className="font-semibold tabular-nums text-foreground">{shownMoney[i]}</span>
                  <span className="w-10 shrink-0 rounded-full bg-neutral-100 py-0.5 text-center text-[10px] font-semibold tabular-nums text-neutral-600">
                    {pctLabel(shownPcts[i], shownValues[i])}
                  </span>
                </li>
              );
            })}
          </ul>
        </>
      )}
    </div>
  );
}

function TopCustomerCard({ customers, total }: { customers: { name: string; amount: number; count: number }[]; total: number }) {
  const { t } = useLanguage();
  const max = customers[0]?.amount || 1;
  const shares = customers.map((c) => (total > 0 ? (c.amount / total) * 100 : 0));
  const topShare = shares.reduce((a, b) => a + b, 0);
  const restShare = Math.max(0, 100 - topShare);

  return (
    <div className="card-elevated-md rounded-xl p-5">
      <SalesCardHeader
        neutral
        icon={Trophy}
        title={t('Top Customer')}
        subtitle={t('Berdasarkan kontribusi nominal')}
        right={customers.length > 0 ? (
          <span className="shrink-0 rounded-full bg-neutral-100 px-3 py-1 text-[11px] font-semibold text-neutral-700 ring-1 ring-neutral-300">
            Top {customers.length} · {fmtPct(topShare)} {t('of total sales')}
          </span>
        ) : undefined}
      />
      {customers.length === 0 ? (
        <p className="py-6 text-center text-xs text-muted-foreground">{t('Belum ada data.')}</p>
      ) : (
        <>
          {/* Bar konsentrasi tipis: porsi tiap top customer terhadap total sales, sisanya abu-abu. */}
          <div className="flex h-2 w-full gap-0.5 overflow-hidden rounded-full bg-neutral-100">
            {customers.map((c, i) => (
              <div
                key={`seg-${c.name}`}
                title={`${c.name} · ${fmtPct(shares[i])}`}
                className="h-full first:rounded-l-full"
                style={{ width: `${shares[i]}%`, background: BRANCH_COLORS[i % BRANCH_COLORS.length] }}
              />
            ))}
            {restShare > 0 && (
              <div title={`${t('Others')} · ${fmtPct(restShare)}`} className="h-full last:rounded-r-full" style={{ width: `${restShare}%`, background: BRANCH_OTHERS_COLOR }} />
            )}
          </div>

          <ul className="mt-3 divide-y divide-neutral-100">
            {customers.map((c, i) => {
              const color = BRANCH_COLORS[i % BRANCH_COLORS.length];
              return (
                <li
                  key={`top-customer-${c.name}`}
                  className="flex items-center gap-3 rounded-lg px-2 py-3 transition-colors duration-200 hover:bg-neutral-50"
                >
                  <span className="flex w-5 shrink-0 items-center justify-center text-[11px] font-semibold tabular-nums text-neutral-400">
                    {i === 0 ? <Trophy size={15} style={{ color: '#F59E0B' }} /> : `#${i + 1}`}
                  </span>
                  <span
                    className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full text-xs font-semibold"
                    style={{ background: `${color}1A`, color }}
                  >
                    {initialsOf(c.name)}
                  </span>
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-semibold text-neutral-900" title={c.name}>{c.name}</p>
                    <div className="mt-1.5 h-1 w-full overflow-hidden rounded-full bg-neutral-100">
                      <div className="h-full rounded-full" style={{ width: `${Math.max(3, (c.amount / max) * 100)}%`, background: color }} />
                    </div>
                  </div>
                  <div className="shrink-0 text-right">
                    <p className="text-sm font-semibold tabular-nums tracking-tight text-neutral-900" title={formatIDR(c.amount)}>
                      {formatIDR(c.amount)}
                    </p>
                    <p className="text-[11px] font-medium tabular-nums text-neutral-500">
                      {fmtPct(shares[i])} · {c.count} {c.count === 1 ? t('invoice') : t('invoices')}
                    </p>
                  </div>
                </li>
              );
            })}
          </ul>
        </>
      )}
    </div>
  );
}

// Status invoice (taksonomi financial_transaction_sales_invoices.posting_status):
// Draft/Review/Approved = belum diposting; Posted/Partial/Paid = sudah diposting.
const POSTED_STATUSES = ['Posted', 'Partial', 'Paid'];
const isPosted = (inv: BackendSalesInvoice) => POSTED_STATUSES.includes(inv.posting_status);


const num = (v: unknown) => Number(v) || 0;
const sumBy = (rows: BackendSalesInvoice[], pick: (r: BackendSalesInvoice) => unknown) => rows.reduce((s, r) => s + num(pick(r)), 0);
const yearOf = (iso: string | null | undefined) => {
  const y = Number((iso || '').slice(0, 4));
  return Number.isFinite(y) && y > 0 ? y : null;
};

// Hari termin dari teks ("Net 30", "30 hari", "COD"). null = tidak terbaca.
const hariTermin = (txt: string | null | undefined): number | null => {
  const s = (txt || '').trim().toLowerCase();
  if (!s) return null;
  if (['cod', 'cash', 'tunai', 'cbd', 'due on receipt'].includes(s)) return 0;
  const m = s.match(/(\d{1,3})/);
  return m ? Number(m[1]) : null;
};
// YYYY-MM-DD jatuh tempo invoice: due_date, atau invoice_date + termin bila due_date kosong.
const dueDateOf = (inv: BackendSalesInvoice): string | null => {
  if (inv.due_date) return (inv.due_date as string).slice(0, 10);
  const base = (inv.invoice_date || '').slice(0, 10);
  if (!base) return null;
  const hari = hariTermin(inv.term_of_payment);
  if (!hari) return base;
  const d = new Date(`${base}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + hari);
  return d.toISOString().slice(0, 10);
};

const NUMERIC_COLS = ['DPP', 'PPN', 'PPh', 'Gross', 'Paid', 'Outstanding'];

// Tab "Overview" halaman Transactions > Sales. Seluruh angkanya dihitung dari
// invoice di financial_transaction_sales_invoices (useSalesInvoices, sumber
// yang SAMA dengan tab Sales Transaction / Journal Preview / Posted) --
// bukan lagi dari TransactionsContext (pipeline jurnal-posting lama Agent AI).
// Jadi invoice hasil "Create Invoice" dari Source Data maupun input manual di
// Sales Transaction langsung tampil di sini.
//
// clientId = company aktif (Switch Company), sama seperti tab Sales lainnya & Purchase --
// invoices.client_id mengacu ke management_clients (company), bukan ke akun user yang login.
//
// Definisi angka:
//  - Total Sales / Invoices / DPP / VAT / PPh : SEMUA invoice (Draft s/d Paid),
//    supaya invoice yang baru diimport langsung terlihat.
//  - Posted / Reconciliation                  : hanya invoice berstatus Posted/Partial/Paid.
//  - Paid / Accounts Receivable / Overdue     : hanya invoice yang sudah diposting
//    (piutang baru sah setelah diposting; sama dengan kolom AR di tab Posted).
export default function SalesOverview() {
  const { t, lang } = useLanguage();
  const { activeClientId } = useActiveClient();
  const clientId = activeClientId ?? null;
  const { invoices: allInvoices, loading, error } = useSalesInvoices(clientId);
  const invoices = useMemo(() => allInvoices.filter((i) => i.aktif !== false), [allInvoices]);

  const postedInvoices = useMemo(() => invoices.filter(isPosted), [invoices]);
  const pendingInvoices = useMemo(() => invoices.filter((i) => !isPosted(i)), [invoices]);

  // ── KPI baris 1 ──
  const grossSales = sumBy(invoices, (i) => i.gross_amount);
  const txCount = invoices.length;
  const pendingCount = pendingInvoices.length;
  const pendingTotal = sumBy(pendingInvoices, (i) => i.gross_amount);
  const postedTotal = sumBy(postedInvoices, (i) => i.gross_amount);

  // ── KPI baris 2 ──
  const totalDPP = sumBy(invoices, (i) => i.dpp);
  const totalPPN = sumBy(invoices, (i) => i.ppn);
  const totalPaid = sumBy(postedInvoices, (i) => i.paid_amount);
  const totalOutstanding = sumBy(postedInvoices, (i) => i.outstanding_amount);
  // Jatuh tempo: due_date; kalau kosong, tanggal invoice + hari termin (aturan sama dengan halaman AR).
  // "Hari ini" memakai zona waktu WITA (UTC+8) supaya tidak meleset di sekitar tengah malam.
  const overdue = useMemo(() => {
    const today = new Date(Date.now() + 8 * 3600 * 1000).toISOString().slice(0, 10);
    const rows = postedInvoices.filter((i) => {
      const due = dueDateOf(i);
      return !!due && due < today && num(i.outstanding_amount) > 0;
    });
    return { count: rows.length, total: sumBy(rows, (i) => i.outstanding_amount) };
  }, [postedInvoices]);

  // ── Tren bulanan (per tahun, berdasarkan invoice_date) ──
  const availableYears = useMemo(() => {
    const ys = new Set<number>();
    invoices.forEach((i) => { const y = yearOf(i.invoice_date); if (y) ys.add(y); });
    return Array.from(ys).sort((a, b) => b - a);
  }, [invoices]);
  const [pickedYear, setPickedYear] = useState<number | null>(null);
  const trendYear = pickedYear && availableYears.includes(pickedYear) ? pickedYear : (availableYears[0] ?? new Date().getFullYear());

  // ── Sumbu waktu ala TradingView ──
  // Jendela waktu (view) bisa digeser dan di-zoom. Makin sempit jendelanya, makin halus datanya:
  // tahun -> bulan -> hari. Default = satu tahun penuh (Jan..Des) seperti sebelumnya.
  const trendIndex = useMemo(
    () => buildTrendIndex(invoices, (i) => i.invoice_date, (i) => num(i.gross_amount)),
    [invoices]
  );
  // Indeks yang sama, tapi hanya invoice yang sudah diposting -- untuk memisahkan bagian "Posted" di grafik.
  const trendIndexPosted = useMemo(
    () => buildTrendIndex(postedInvoices, (i) => i.invoice_date, (i) => num(i.gross_amount)),
    [postedInvoices]
  );
  const hasAnySales = useMemo(() => Array.from(trendIndex.month.values()).some((b) => b.total !== 0), [trendIndex]);
  const allTimeMaxMonth = useMemo(() => Math.max(0, ...Array.from(trendIndex.month.values()).map((b) => b.total)), [trendIndex]);

  const defaultView = useMemo<TimeRange>(() => ({ from: utc(trendYear, 0, 1), to: utc(trendYear, 11, 1) }), [trendYear]);
  const [range, setRange] = useState<TimeRange | null>(null);
  // Interval bucket pilihan user (5m ... 1Y) ala TradingView. null = otomatis, mengikuti zoom (perilaku lama).
  const [intervalId, setIntervalId] = useState<IntervalId | null>(null);
  const [chartType, setChartType] = useState<SalesChartType>('area');
  const intervalDef: IntervalDef | null = intervalId ? INTERVAL_BY_ID[intervalId] : null;
  const intervalWindow = useMemo(
    () => (intervalDef ? defaultWindowForInterval(trendIndex, intervalDef, trendYear) : null),
    [trendIndex, intervalDef, trendYear]
  );
  const view = range ?? intervalWindow ?? defaultView;
  const timeBounds = useMemo(
    () => (intervalDef ? makeBoundsForInterval(trendIndex, trendYear, intervalDef) : makeBounds(trendIndex, trendYear)),
    [trendIndex, trendYear, intervalDef]
  );
  const gran: Granularity = pickGranularity(view.to - view.from);

  const intlLocale = lang === 'id' ? 'id-ID' : lang === 'zh' ? 'zh-CN' : 'en-US';
  const fmtMonth = useMemo(() => new Intl.DateTimeFormat(intlLocale, { month: 'short', timeZone: 'UTC' }), [intlLocale]);
  const fmtMonthYear = useMemo(() => new Intl.DateTimeFormat(intlLocale, { month: 'short', year: 'numeric', timeZone: 'UTC' }), [intlLocale]);
  const fmtFullDay = useMemo(() => new Intl.DateTimeFormat(intlLocale, { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' }), [intlLocale]);
  const pointLabel = useCallback(
    (tm: number, g: Granularity) => (g === 'day' ? fmtFullDay.format(tm) : g === 'month' ? fmtMonthYear.format(tm) : String(new Date(tm).getUTCFullYear())),
    [fmtFullDay, fmtMonthYear]
  );
  const tickFormatters = useMemo(() => ({ monthShort: (tm: number) => fmtMonth.format(tm) }), [fmtMonth]);

  // Label bucket untuk interval pilihan (tooltip/crosshair): jam, tanggal, rentang minggu, bulan, tahun.
  const fmtTime = useMemo(() => new Intl.DateTimeFormat(intlLocale, { hour: '2-digit', minute: '2-digit', hourCycle: 'h23', timeZone: 'UTC' }), [intlLocale]);
  const fmtDayMonth = useMemo(() => new Intl.DateTimeFormat(intlLocale, { day: 'numeric', month: 'short', timeZone: 'UTC' }), [intlLocale]);
  const intervalLabel = useCallback((tm: number, d: IntervalDef) => {
    if (d.kind === 'fixed') {
      if (d.ms < DAY_MS) return `${fmtFullDay.format(tm)} ${fmtTime.format(tm)}`;
      if (d.ms === DAY_MS) return fmtFullDay.format(tm);
      return `${fmtDayMonth.format(tm)} – ${fmtFullDay.format(tm + d.ms - DAY_MS)}`;
    }
    if (d.months === 1) return fmtMonthYear.format(tm);
    if (d.months === 12) return String(new Date(tm).getUTCFullYear());
    return `${fmtMonth.format(tm)} – ${fmtMonthYear.format(addGran(tm, 'month', d.months - 1))}`;
  }, [fmtFullDay, fmtTime, fmtDayMonth, fmtMonth, fmtMonthYear]);

  // Titik chart untuk jendela saat ini (+1 bucket di tiap sisi supaya garis menyentuh tepi).
  const trend = useMemo(
    () => {
      const build = (idx: typeof trendIndex) => (intervalDef
        ? buildSeriesInterval(idx, view.from, view.to, intervalDef, (tm) => intervalLabel(tm, intervalDef))
        : buildSeries(idx, view.from, view.to, gran, pointLabel));
      const all = build(trendIndex);
      const posted = build(trendIndexPosted);
      return all.map((p, i) => ({ ...p, posted: posted[i]?.total ?? 0 }));
    },
    [trendIndex, trendIndexPosted, view.from, view.to, gran, pointLabel, intervalDef, intervalLabel]
  );
  // Pisahkan Posted vs Total di grafik hanya kalau memang ada invoice yang belum diposting
  // (kalau semuanya sudah diposting, dua garis akan tumpang tindih persis).
  const showSplit = pendingCount > 0;
  const splitExtra = useCallback(
    (i: number) => {
      const p = trend[i];
      if (!showSplit || !p || p.total === 0) return null;
      const posted = p.posted ?? 0;
      return `${t('Posted')} ${formatIDR(posted, true)} · ${t('Not posted')} ${formatIDR(p.total - posted, true)}`;
    },
    [trend, showSplit, t]
  );
  // Jumlah label sumbu waktu maksimum yang muat di lebar chart (~70px per label), supaya label
  // tidak menumpuk saat jendela waktu ditarik/di-zoom out -- sama seperti TradingView.
  const [wrapPx, setWrapPx] = useState(900);
  const maxXTicks = Math.max(3, Math.floor((wrapPx - 90) / 70));
  const xTicks = useMemo(
    () => buildTicks(view.from, view.to, gran, tickFormatters, maxXTicks),
    [view.from, view.to, gran, tickFormatters, maxXTicks]
  );
  // Lebar tiap batang = jarak ke awal periode berikutnya.
  const bucketEnd = useCallback(
    (tm: number) => (intervalDef ? intervalNext(tm, intervalDef, 1) : addGran(tm, gran, 1)),
    [intervalDef, gran]
  );

  // Ringkasan periode yang sedang terlihat di grafik: total, periode terbaik, dan perbandingan dengan
  // periode sebelumnya yang sama panjang (jumlah bucket sama, digeser ke belakang).
  const trendStats = useMemo(() => {
    const vis = trend.filter((p) => p.t >= view.from && p.t <= view.to);
    const total = vis.reduce((a, p) => a + p.total, 0);
    const count = vis.reduce((a, p) => a + p.count, 0);
    let best: TrendPoint | null = null;
    for (const p of vis) { if (p.total > 0 && (best === null || p.total > best.total)) best = p; }
    const k = vis.length;
    const prevFrom = intervalDef ? intervalNext(view.from, intervalDef, -k) : addGran(view.from, gran, -k);
    let prev = 0;
    trendIndex.day.forEach((b, tm) => { if (tm >= prevFrom && tm < view.from) prev += b.total; });
    return { total, count, best, prev, growth: prev > 0 ? ((total - prev) / prev) * 100 : null };
  }, [trend, view.from, view.to, intervalDef, gran, trendIndex]);
  const xTickValues = useMemo(() => xTicks.map((k) => k.t), [xTicks]);
  const xTickInfo = useMemo(() => new Map(xTicks.map((k) => [k.t, k])), [xTicks]);

  // Dot kalibrasi dideklarasikan di sini supaya direset tepat saat data titik berganti (sebelum chart dirender).
  const salesDotsRef = useRef<{ value: number; cy: number }[]>([]);
  useMemo(() => { salesDotsRef.current = []; }, [trend]);

  // ── Sales per cabang & top customer ──
  const groupGross = useCallback((pick: (i: BackendSalesInvoice) => string | null | undefined) => {
    const map = new Map<string, number>();
    invoices.forEach((i) => {
      const key = (pick(i) || '').trim() || 'Unassigned';
      map.set(key, (map.get(key) || 0) + num(i.gross_amount));
    });
    return Array.from(map, ([name, value]) => ({ name, value })).sort((a, b) => b.value - a.value).slice(0, 6);
  }, [invoices]);
  const byBranch = useMemo(() => groupGross((i) => i.cabang), [groupGross]);
  const byType = useMemo(() => groupGross((i) => i.transaction_type), [groupGross]);
  const hasBranch = useMemo(() => invoices.some((i) => !!(i.cabang || '').trim()), [invoices]);

  // Nama customer dinormalisasi (spasi dirapikan, huruf besar/kecil diabaikan) -- aturan sama dengan
  // halaman AR -- supaya "Thomas", "THOMAS" dan "Thomas  " dihitung satu customer. Invoice tanpa nama
  // bukan customer, jadi tidak ikut peringkat (nominalnya tetap ada di total sales / sisa "Others").
  const topCustomers = useMemo(() => {
    const map = new Map<string, { name: string; amount: number; count: number }>();
    invoices.forEach((i) => {
      const clean = (i.customer_name || '').replace(/\s+/g, ' ').trim();
      if (!clean || clean === '-') return;
      const key = clean.toUpperCase();
      const cur = map.get(key) ?? { name: clean, amount: 0, count: 0 };
      cur.amount += num(i.gross_amount);
      cur.count += 1;
      map.set(key, cur);
    });
    return Array.from(map.values()).sort((a, b) => b.amount - a.amount).slice(0, 5);
  }, [invoices]);

  // ── Tabel invoice (cari + filter cabang + paging) ──
  const [search, setSearch] = useState('');
  const [branchFilter, setBranchFilter] = useState('all');
  const [tablePage, setTablePage] = useState(1);
  const [tablePageSize, setTablePageSize] = useState(10);
  const branches = useMemo(
    () => Array.from(new Set(invoices.map((i) => (i.cabang || '').trim()).filter(Boolean))).sort(),
    [invoices]
  );
  // Cabang hanya ditampilkan (kolom + filter) kalau ada invoice yang cabangnya terisi.
  const tableCols = useMemo(
    () => ['Date', 'No. Jurnal', 'Invoice', 'Customer', ...(branches.length > 0 ? ['Cabang'] : []), 'Tipe Transaksi', 'DPP', 'PPN', 'PPh', 'Gross', 'Paid', 'Outstanding', 'Due Date', 'Status'],
    [branches]
  );
  const todayWita = new Date(Date.now() + 8 * 3600 * 1000).toISOString().slice(0, 10);
  const tableRows = useMemo(() => {
    const q = search.trim().toLowerCase();
    return invoices
      .filter((i) => {
        if (branchFilter !== 'all' && (i.cabang || '') !== branchFilter) return false;
        if (!q) return true;
        return [i.invoice_no, i.customer_name, i.cabang, i.description, i.journal_no, i.transaction_type].some((v) => (v || '').toLowerCase().includes(q));
      })
      .sort((a, b) => (b.invoice_date || '').localeCompare(a.invoice_date || ''));
  }, [invoices, search, branchFilter]);
  const tableTotalPages = Math.max(1, Math.ceil(tableRows.length / tablePageSize));
  const tablePageSafe = Math.min(tablePage, tableTotalPages);
  const pagedRows = tableRows.slice((tablePageSafe - 1) * tablePageSize, tablePageSafe * tablePageSize);

  // ── Zoom skala harga (drag vertikal di sumbu Y) — sama seperti chart
  // Financial Overview / Balance Sheet. ──
  // Skala dasar: dari 0 (atau sedikit di bawah nilai negatif terkecil) sampai nilai
  // tertinggi yang terlihat. Bisa digeser naik/turun (tarik grafik) dan di-zoom (tarik sumbu Y).
  const salesBase = useMemo(() => {
    const vals = trend.filter((d) => d.t >= view.from && d.t <= view.to).map((d) => d.total);
    let hiData = Math.max(0, ...vals);
    const loData = Math.min(0, ...vals);
    // Jendela kosong (mis. digeser ke tahun tanpa data): pakai skala bulanan tertinggi supaya sumbu Y tetap masuk akal.
    if (hiData <= 0) hiData = allTimeMaxMonth;
    hiData = Math.max(1, hiData);
    const hi = hiData * 1.08;
    // Tanpa nilai negatif sumbu Y mulai tepat dari 0 (tidak ada ruang kosong di bawah).
    return { lo: loData < 0 ? loData * 1.08 : 0, hi };
  }, [trend, view.from, view.to, allTimeMaxMonth]);
  const [salesPriceZoom, setSalesPriceZoom] = useState(1);
  const [salesYShift, setSalesYShift] = useState(0);
  const salesYShiftRef = useRef(0);
  salesYShiftRef.current = salesYShift;
  const salesZoomDragRef = useRef<{ startY: number; startZoom: number } | null>(null);

  const salesYDomain = useMemo<[number, number]>(() => {
    const mid = (salesBase.lo + salesBase.hi) / 2 + salesYShift;
    const half = (salesBase.hi - salesBase.lo) / 2 / salesPriceZoom;
    return [mid - half, mid + half];
  }, [salesBase, salesPriceZoom, salesYShift]);
  const salesYTicks = useMemo(() => niceTicksRange(salesYDomain[0], salesYDomain[1], 5), [salesYDomain]);

  // Lebar sumbu Y = label harga terlebar + jarak ke garis sumbu. Diukur dengan canvas memakai font
  // Inter milik tab Sales (diukur ulang setelah font selesai dimuat); tebakan awal dipakai untuk render pertama.
  const [salesAxisWidth, setSalesAxisWidth] = useState(() =>
    Math.ceil(Math.max(...salesYTicks.map((v) => salesYLabel(v).length)) * 6.8) + SALES_AXIS_GAP
  );
  useEffect(() => {
    const labels = salesYTicks.map(salesYLabel);
    const measure = () => {
      const ctx = document.createElement('canvas').getContext('2d');
      if (!ctx) return;
      ctx.font = `10px ${salesFont.style.fontFamily}`;
      const widest = Math.max(0, ...labels.map((l) => ctx.measureText(l).width));
      const next = Math.ceil(widest) + SALES_AXIS_GAP;
      setSalesAxisWidth((prev) => (prev === next ? prev : next));
    };
    measure();
    let alive = true;
    document.fonts?.ready.then(() => { if (alive) measure(); });
    return () => { alive = false; };
  }, [salesYTicks]);
  const salesAxisOverlayWidth = salesAxisWidth + SALES_PLOT_LEFT;
  const salesYDomainRef = useRef(salesYDomain);
  salesYDomainRef.current = salesYDomain;

  const handleSalesAxisMouseDown = (e: React.MouseEvent) => {
    e.preventDefault();
    salesZoomDragRef.current = { startY: e.clientY, startZoom: salesPriceZoom };
    const onMove = (ev: MouseEvent) => {
      if (!salesZoomDragRef.current) return;
      const deltaY = salesZoomDragRef.current.startY - ev.clientY; // tarik ke atas = zoom in
      const factor = Math.exp(deltaY / 150);
      const next = Math.min(6, Math.max(0.25, salesZoomDragRef.current.startZoom * factor));
      setSalesPriceZoom(next);
    };
    const onUp = () => {
      salesZoomDragRef.current = null;
      window.removeEventListener('mousemove', onMove);
      window.removeEventListener('mouseup', onUp);
    };
    window.addEventListener('mousemove', onMove);
    window.addEventListener('mouseup', onUp);
  };
  const resetSalesZoom = () => { setSalesPriceZoom(1); setSalesYShift(0); };

  // ── Drag titik data (tarik nilai "total" bulan tertentu) — kalibrasi
  // piksel<->nilai dari titik lain, live preview, spring-back saat dilepas. ──
  const [salesDragPreview, setSalesDragPreview] = useState<SalesDragPreview | null>(null);
  const salesDragStateRef = useRef<{
    index: number;
    originalValue: number;
    currentValue: number;
    startClientY: number;
    pxPerUnit: number;
  } | null>(null);
  const salesAnimRef = useRef<number | null>(null);

  const stopSalesSpring = () => {
    if (salesAnimRef.current) cancelAnimationFrame(salesAnimRef.current);
    salesAnimRef.current = null;
  };

  useEffect(() => {
    stopSalesSpring();
    salesDragStateRef.current = null;
    setSalesDragPreview(null);
  }, [trend]);

  useEffect(() => stopSalesSpring, []);

  const springBackSales = useCallback(() => {
    const drag = salesDragStateRef.current;
    if (!drag) return;
    stopSalesSpring();
    const from = drag.currentValue;
    const target = drag.originalValue;
    const { index } = drag;
    const start = performance.now();
    const step = (now: number) => {
      const elapsed = Math.min(1, (now - start) / SALES_SPRING_MS);
      const eased = salesEaseOutQuint(elapsed);
      const next = from + (target - from) * eased;
      if (salesDragStateRef.current) salesDragStateRef.current.currentValue = next;
      setSalesDragPreview({ index, value: next });
      if (elapsed < 1) {
        salesAnimRef.current = requestAnimationFrame(step);
      } else {
        salesDragStateRef.current = null;
        salesAnimRef.current = null;
        setSalesDragPreview(null);
      }
    };
    salesAnimRef.current = requestAnimationFrame(step);
  }, []);

  const handleSalesDotPointerDown = useCallback((e: React.PointerEvent, index: number, originalValue: number) => {
    e.preventDefault();
    e.stopPropagation();
    stopSalesSpring();

    const samples = salesDotsRef.current.filter((pt, i) => i !== index && Number.isFinite(pt?.cy));
    let pxPerUnit = 0; // 0 = belum terkalibrasi -> pakai fallback di bawah
    if (samples.length >= 2) {
      let a = samples[0];
      let b = samples[0];
      for (const pt of samples) {
        if (pt.value < a.value) a = pt;
        if (pt.value > b.value) b = pt;
      }
      if (b.value !== a.value) pxPerUnit = (b.cy - a.cy) / (b.value - a.value);
    }
    if (!Number.isFinite(pxPerUnit) || pxPerUnit === 0) {
      const [dMin, dMax] = salesYDomainRef.current;
      pxPerUnit = -160 / (dMax - dMin || 1);
    }

    salesDragStateRef.current = {
      index,
      originalValue,
      currentValue: originalValue,
      startClientY: e.clientY,
      pxPerUnit,
    };
    setSalesDragPreview({ index, value: originalValue });
  }, []);

  useEffect(() => {
    const handleMove = (e: PointerEvent) => {
      const drag = salesDragStateRef.current;
      if (!drag) return;
      const deltaY = e.clientY - drag.startClientY;
      const [, dMax] = salesYDomainRef.current;
      const maxValue = dMax * 1.4;
      const value = Math.max(0, Math.min(maxValue, drag.originalValue + deltaY / drag.pxPerUnit));
      drag.currentValue = value;
      setSalesDragPreview({ index: drag.index, value });
    };
    const handleUp = () => {
      if (salesDragStateRef.current) springBackSales();
    };
    window.addEventListener('pointermove', handleMove);
    window.addEventListener('pointerup', handleUp);
    window.addEventListener('pointercancel', handleUp);
    return () => {
      window.removeEventListener('pointermove', handleMove);
      window.removeEventListener('pointerup', handleUp);
      window.removeEventListener('pointercancel', handleUp);
    };
  }, [springBackSales]);

  const salesDisplayTrend = useMemo(() => {
    if (!salesDragPreview) return trend;
    return trend.map((d, i) => (i === salesDragPreview.index ? { ...d, total: salesDragPreview.value } : d));
  }, [trend, salesDragPreview]);

  // Dot tak terlihat: cuma merekam posisi piksel & nilai asli tiap titik, buat kalibrasi drag.
  const renderSalesCalibrationDot = (props: any) => {
    const { cx, cy, index, payload } = props;
    salesDotsRef.current[index] = { value: payload.total, cy };
    return <circle key={`sales-cal-${index}`} cx={cx} cy={cy} r={0} fill="transparent" />;
  };

  // Dot terlihat + target genggam (hit-area) lebih besar di atasnya, biar mudah ditarik.
  const renderSalesActiveDot = (props: any) => {
    const { cx, cy, index, payload } = props;
    if (cx == null || cy == null) return null;
    const isDraggingThis = salesDragPreview?.index === index;
    return (
      <g key={`sales-pt-${index}`}>
        <circle cx={cx} cy={cy} r={isDraggingThis ? 5 : 3} fill={SALES_LINE_COLOR} stroke="#fff" strokeWidth={1.5} />
        <circle
          cx={cx}
          cy={cy}
          r={12}
          fill="transparent"
          style={{ cursor: 'ns-resize', touchAction: 'none' }}
          onPointerDown={(e) => handleSalesDotPointerDown(e, index, payload.total)}
        />
      </g>
    );
  };

  // ── Zoom & geser sumbu waktu (ala TradingView) ──
  //  - Tarik di area label bulan: kanan = jendela melebar (bulan -> tahun), kiri = menyempit (bulan -> tanggal).
  //    Titik yang diklik tetap di tempatnya saat zoom.
  //  - Tarik di grafik: geser periode kiri/kanan. Klik dua kali di label = kembali ke satu tahun penuh.
  const chartWrapRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = chartWrapRef.current;
    if (!el) return;
    const measure = () => setWrapPx((prev) => (Math.abs(prev - el.clientWidth) < 2 ? prev : el.clientWidth));
    measure();
    if (typeof ResizeObserver === 'undefined') return;
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, [hasAnySales]);
  const [panning, setPanning] = useState(false);
  const viewRef = useRef(view);
  viewRef.current = view;
  const boundsRef = useRef(timeBounds);
  boundsRef.current = timeBounds;

  const beginTimeDrag = (e: React.PointerEvent, mode: 'zoom' | 'pan') => {
    const el = chartWrapRef.current;
    if (!el) return;
    e.preventDefault();
    const rect = el.getBoundingClientRect();
    const plotLeft = rect.left + salesAxisOverlayWidth;
    const plotWidth = Math.max(60, rect.width - salesAxisOverlayWidth - SALES_PLOT_RIGHT);
    const start = viewRef.current;
    const span = start.to - start.from;
    const startX = e.clientX;
    const startY = e.clientY;
    const startShift = salesYShiftRef.current;
    const [yLo, yHi] = salesYDomainRef.current;
    const plotH = Math.max(60, SALES_CHART_HEIGHT - SALES_XAXIS_HEIGHT - SALES_PLOT_TOP);
    if (mode === 'pan') setPanning(true);
    const anchor = Math.min(1, Math.max(0, (startX - plotLeft) / plotWidth));
    const onMove = (ev: PointerEvent) => {
      const dx = ev.clientX - startX;
      if (mode === 'zoom') setRange(zoomRange(start, Math.exp(dx / SALES_TIME_ZOOM_PX), anchor, boundsRef.current));
      else {
        setRange(panRange(start, (-dx / plotWidth) * span, boundsRef.current));
        // Tarik ke bawah = grafik turun (rentang nilai yang terlihat naik), seperti TradingView.
        setSalesYShift(startShift + ((ev.clientY - startY) / plotH) * (yHi - yLo));
      }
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

  const handleChartPointerDown = (e: React.PointerEvent) => {
    if (e.button !== 0) return;
    const el = chartWrapRef.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    const x = e.clientX - rect.left;
    const y = e.clientY - rect.top;
    if (x < salesAxisOverlayWidth || y > rect.height - SALES_XAXIS_HEIGHT) return; // sumbu Y & sumbu X punya handler sendiri
    beginTimeDrag(e, 'pan');
  };

  const chartGeometry = {
    plotLeft: salesAxisOverlayWidth,
    plotRightMargin: SALES_PLOT_RIGHT,
    plotTop: SALES_PLOT_TOP,
    plotBottom: SALES_CHART_HEIGHT - SALES_XAXIS_HEIGHT,
  };

  const selectInterval = (id: IntervalId | null) => {
    setIntervalId(id);
    setRange(null);
    setSalesPriceZoom(1);
    setSalesYShift(0);
  };

  return (
    <div className={`${salesFont.className} space-y-6`}>
      {error && (
        <div className="flex items-start gap-2.5 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-800">
          <span className="font-semibold">{t('Error:')}</span>
          <span>{error}</span>
        </div>
      )}

      {/* Invoice yang belum diposting tetap dihitung di Total Sales, tapi
          diberi peringatan supaya jelas mana yang belum resmi masuk jurnal. */}
      {pendingCount > 0 && (
        <div className="flex items-start gap-3 rounded-lg border border-neutral-300 border-l-[3px] border-l-neutral-800 bg-neutral-50 px-4 py-3 text-xs text-neutral-700">
          <Info size={15} className="mt-px shrink-0 text-neutral-700" />
          <p className="leading-relaxed">
            <span className="font-semibold text-neutral-900">{t('Perhatian:')}</span>{' '}
            {pendingCount} {t('invoices worth')} {formatIDR(pendingTotal, true)} {t('are not posted yet (Draft / Review / Approved) — they are included in Total Sales, but not in Paid, Accounts Receivable, or Overdue.')}
          </p>
        </div>
      )}

      {/* KPI Cards -- 5 kartu inti: penjualan, pajak keluaran, kas masuk, piutang, tunggakan */}
      <div className="grid grid-cols-2 lg:grid-cols-3 xl:grid-cols-5 gap-4">
        <OverviewKpiTile
          label={t('Total Sales')} value={formatIDR(grossSales)} tone="green" icon={ShoppingCart}
          sub={txCount > 0 ? `${txCount} ${t('invoices')} · ${formatIDR(postedTotal, true)} ${t('posted')}` : undefined}
          pct={pctOf(postedTotal, grossSales)} pctLabel={t('of sales posted')}
        />
        <OverviewKpiTile
          label={t('VAT Output')} value={formatIDR(totalPPN)} tone="amber" icon={Percent}
          sub={totalDPP > 0 ? `${t('DPP')} ${formatIDR(totalDPP, true)}` : undefined}
          pct={pctOf(totalPPN, totalDPP)} pctLabel={t('of tax base')}
        />
        <OverviewKpiTile
          label={t('Paid')} value={formatIDR(totalPaid)} tone="green" icon={CreditCard}
          pct={pctOf(totalPaid, postedTotal)} pctLabel={t('of posted sales')}
        />
        <OverviewKpiTile
          label={t('Accounts Receivable')} value={formatIDR(totalOutstanding)} tone={totalOutstanding > 0 ? 'warn' : 'amber'} icon={Banknote}
          pct={pctOf(totalOutstanding, postedTotal)} pctLabel={t('of posted sales')}
        />
        <OverviewKpiTile
          label={t('Overdue Invoices')} value={String(overdue.count)} tone={overdue.count > 0 ? 'danger' : 'sky'} icon={AlertTriangle}
          sub={overdue.count > 0 ? `${t('Worth')} ${formatIDR(overdue.total, true)}` : undefined}
          pct={pctOf(overdue.count, postedInvoices.length)} pctLabel={t('of posted invoices')}
        />
      </div>

      {/* Charts */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="lg:col-span-2 card-elevated-md rounded-xl p-5">
          <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 data-zafeb-type="card-title" className="text-sm font-semibold text-neutral-900">{t('Sales Trend')}</h2>
              <p className="text-xs text-neutral-500 mt-0.5">{t('Based on invoice date, gross amount')}</p>
            </div>
            <div className="flex flex-wrap items-center justify-end gap-2">
              {/* Timeframe (5m ... 1Y) + bentuk grafik ala TradingView */}
              <FilterSelect
                neutral
                title="Timeframe"
                searchable={false}
                value={intervalId ?? 'auto'}
                onChange={(v) => selectInterval(v === 'auto' ? null : (v as IntervalId))}
                options={INTERVAL_OPTIONS}
              />
              <FilterSelect
                neutral
                title="Bentuk grafik"
                searchable={false}
                value={chartType}
                onChange={(v) => setChartType(v as SalesChartType)}
                options={CHART_TYPE_OPTIONS}
              />
              {(range || intervalId) && (
                <button
                  type="button"
                  onClick={() => { setRange(null); setIntervalId(null); setSalesYShift(0); setSalesPriceZoom(1); }}
                  className="text-xs border border-neutral-300 rounded-lg px-2 py-1 bg-card text-neutral-900 hover:bg-neutral-100"
                >
                  {t('Reset')}
                </button>
              )}
              {availableYears.length > 1 && (
                <ZafebSelect
                  value={trendYear}
                  onChange={(e) => { setPickedYear(Number(e.target.value)); setRange(null); }}
                  className="text-xs border border-neutral-300 rounded-lg px-2 py-1 bg-card text-neutral-900"
                >
                  {availableYears.map((y) => <option key={y} value={y}>{y}</option>)}
                </ZafebSelect>
              )}
            </div>
          </div>

          {hasAnySales && showSplit && (
            <div className="mb-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] font-medium text-neutral-600">
              <span className="inline-flex items-center gap-1.5"><span className="h-2 w-2 rounded-full" style={{ background: SALES_LINE_COLOR }} />{t('Total (all invoices)')}</span>
              <span className="inline-flex items-center gap-1.5"><span className="h-2 w-2 rounded-full" style={{ background: SALES_POSTED_COLOR }} />{t('Posted')}</span>
            </div>
          )}
          {hasAnySales && (
            <div className="mb-4 flex flex-wrap gap-x-8 gap-y-2 border-y border-neutral-100 py-3">
              <div>
                <p className="text-[10px] font-semibold uppercase tracking-wide text-neutral-500">{t('Period Total')}</p>
                <p className="text-sm font-semibold tabular-nums text-neutral-900">{formatIDR(trendStats.total)}</p>
                <p className="text-[11px] text-neutral-500">{trendStats.count} {trendStats.count === 1 ? t('invoice') : t('invoices')}</p>
              </div>
              <div>
                <p className="text-[10px] font-semibold uppercase tracking-wide text-neutral-500">{t('Best Period')}</p>
                <p className="text-sm font-semibold tabular-nums text-neutral-900">{trendStats.best ? formatIDR(trendStats.best.total, true) : '-'}</p>
                <p className="text-[11px] text-neutral-500">{trendStats.best ? trendStats.best.label : '\u00A0'}</p>
              </div>
              <div>
                <p className="text-[10px] font-semibold uppercase tracking-wide text-neutral-500">{t('vs Previous Period')}</p>
                {trendStats.growth == null ? (
                  <p className="text-sm font-semibold text-neutral-400">-</p>
                ) : (
                  <p className={`text-sm font-semibold tabular-nums ${trendStats.growth >= 0 ? 'text-emerald-600' : 'text-red-600'}`}>
                    {trendStats.growth >= 0 ? '▲' : '▼'} {Math.abs(trendStats.growth).toFixed(1)}%
                  </p>
                )}
                <p className="text-[11px] text-neutral-500">{trendStats.prev > 0 ? formatIDR(trendStats.prev, true) : '\u00A0'}</p>
              </div>
            </div>
          )}
          {!hasAnySales ? (
            <p className="text-xs text-muted-foreground py-10 text-center">{loading ? t('Loading...') : t('No sales invoices to display yet.')}</p>
          ) : (
            <div
              ref={chartWrapRef}
              onPointerDown={handleChartPointerDown}
              className={`relative select-none ${panning ? 'cursor-grabbing' : 'cursor-crosshair'}`}
              style={{ touchAction: 'pan-y' }}
            >
              <ResponsiveContainer width="100%" height={SALES_CHART_HEIGHT}>
                <AreaChart data={salesDisplayTrend} margin={{ top: SALES_PLOT_TOP, right: SALES_PLOT_RIGHT, left: SALES_PLOT_LEFT, bottom: 0 }}>
                  <defs>
                    <linearGradient id="gradSalesMain" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor={SALES_LINE_COLOR} stopOpacity={0.30} />
                      <stop offset="95%" stopColor={SALES_LINE_COLOR} stopOpacity={0.02} />
                    </linearGradient>
                    <linearGradient id="gradSalesPosted" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor={SALES_POSTED_COLOR} stopOpacity={0.28} />
                      <stop offset="95%" stopColor={SALES_POSTED_COLOR} stopOpacity={0.02} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" stroke="#ececec" />
                  <XAxis
                    dataKey="t"
                    type="number"
                    scale="linear"
                    domain={[view.from, view.to]}
                    allowDataOverflow
                    ticks={xTickValues}
                    interval={0}
                    tick={(p: any) => <SalesXTick {...p} info={xTickInfo} />}
                    axisLine={{ stroke: SALES_AXIS_BORDER, strokeWidth: 1.5 }}
                    tickLine={false}
                    height={SALES_XAXIS_HEIGHT}
                  />
                  <YAxis
                    tick={(p: any) => <SalesYTick {...p} />}
                    axisLine={{ stroke: SALES_AXIS_BORDER, strokeWidth: 1.5 }}
                    tickLine={false}
                    width={salesAxisWidth}
                    ticks={salesYTicks}
                    domain={salesYDomain}
                    allowDataOverflow
                  />
                  <ReferenceLine y={0} stroke={SALES_AXIS_BORDER} strokeOpacity={0.35} />
                  <Tooltip content={() => null} cursor={false} />
                  {(chartType === 'area' || chartType === 'line') && (
                    <Area
                      type="monotone"
                      dataKey="total"
                      name="Sales"
                      stroke={SALES_LINE_COLOR}
                      strokeWidth={2.5}
                      baseValue={0}
                    fill={chartType === 'area' ? 'url(#gradSalesMain)' : 'none'}
                      dot={renderSalesCalibrationDot as any}
                      activeDot={renderSalesActiveDot as any}
                      isAnimationActive={!salesDragPreview && range === null}
                    />
                  )}
                  {showSplit && (chartType === 'area' || chartType === 'line') && (
                    <Area
                      type="monotone"
                      dataKey="posted"
                      name="Posted"
                      stroke={SALES_POSTED_COLOR}
                      strokeWidth={2}
                      baseValue={0}
                      fill={chartType === 'area' ? 'url(#gradSalesPosted)' : 'none'}
                      dot={false}
                      activeDot={false}
                      isAnimationActive={!salesDragPreview && range === null}
                    />
                  )}
                </AreaChart>
              </ResponsiveContainer>
              {/* Overlay drag: tarik naik/turun di atas sumbu harga buat zoom in/out skala harga */}
              <div
                onMouseDown={handleSalesAxisMouseDown}
                onDoubleClick={resetSalesZoom}
                title={t('Tarik untuk zoom skala harga · klik dua kali untuk reset')}
                className="absolute top-0 left-0 h-full cursor-ns-resize"
                style={{ width: salesAxisOverlayWidth }}
              />
              {/* Overlay drag di area label waktu: tarik kanan = zoom out (tahun), tarik kiri = zoom in (tanggal) */}
              <div
                onPointerDown={(e) => { if (e.button !== 0) return; e.stopPropagation(); beginTimeDrag(e, 'zoom'); }}
                onDoubleClick={() => setRange(null)}
                title={t('Tarik kanan/kiri untuk zoom periode · klik dua kali untuk reset')}
                className="absolute bottom-0 cursor-ew-resize"
                style={{ left: salesAxisOverlayWidth, right: SALES_PLOT_RIGHT, height: SALES_XAXIS_HEIGHT, touchAction: 'none' }}
              />
              {chartType === 'column' && (
                <SalesCandleLayer
                  wrapRef={chartWrapRef}
                  geometry={chartGeometry}
                  view={view}
                  yMin={salesYDomain[0]}
                  yMax={salesYDomain[1]}
                  points={trend}
                  nextOf={bucketEnd}
                  type={chartType}
                  showPosted={showSplit}
                />
              )}
              {/* Crosshair: garis horizontal + vertikal di kursor dengan label harga & tanggal */}
              <SalesChartCrosshair
                wrapRef={chartWrapRef}
                geometry={chartGeometry}
                view={view}
                gran={gran}
                yMin={salesYDomain[0]}
                yMax={salesYDomain[1]}
                trend={trend}
                pointLabel={pointLabel}
                bucketOf={intervalDef ? (tm) => intervalStart(tm, intervalDef) : undefined}
                labelOf={intervalDef ? (tm) => intervalLabel(tm, intervalDef) : undefined}
                extraOf={showSplit ? splitExtra : undefined}
                dragPreview={salesDragPreview}
                estimatedLabel={t('Estimated')}
                salesLabel={t('Sales')}
              />
            </div>
          )}
        </div>

        <BranchDonutCard branches={byBranch} types={byType} total={grossSales} hasBranch={hasBranch} />
      </div>

      {/* Top Customer -- leaderboard lebar penuh */}
      <TopCustomerCard customers={topCustomers} total={grossSales} />

      {/* Tabel invoice Sales (read-only ringkasan -- edit/approve/posting ada di tab Sales Transaction) */}
      {invoices.length === 0 ? (
        loading ? (
          <SalesLoading loading message={t('Memuat...')} />
        ) : (
          <div className="card p-8 text-center text-xs text-muted-foreground">
            {t('No sales invoices yet. Upload a file in Source Data and create invoices, or add one in Sales Transaction.')}
          </div>
        )
      ) : (
        <div className="card overflow-hidden">
          <div className="px-0 py-3 border-b border-border">
            <h3 data-zafeb-type="section-title" className="text-2xl font-semibold tracking-tight text-neutral-900">{t('Daftar Invoice Penjualan')}</h3>
            <p data-zafeb-type="section-description" className="text-sm text-neutral-500 mt-0.5">
              {tableRows.length === 0
                ? t('Menampilkan 0 dari 0 transaksi')
                : `${t('Menampilkan')} ${(tablePageSafe - 1) * tablePageSize + 1} - ${Math.min(tablePageSafe * tablePageSize, tableRows.length)} ${t('dari')} ${tableRows.length} ${t('transaksi')}`}
            </p>
          </div>

          {/* Filter -- desain sama dengan filter di Sales Transaction */}
          <div className="py-3 flex flex-wrap items-center gap-2 border-b border-border">
            {branches.length > 0 && (
              <FilterSelect
                neutral
                value={branchFilter}
                onChange={(v) => { setBranchFilter(v); setTablePage(1); }}
                options={[{ value: 'all', label: t('All Branches') }, ...branches.map((b) => ({ value: b, label: b }))]}
              />
            )}
            <div className="relative ml-auto w-full sm:w-[400px]">
              <Search size={14} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-neutral-500" />
              <input
                value={search}
                onChange={(e) => { setSearch(e.target.value); setTablePage(1); }}
                placeholder={t('Cari Invoice, deskripsi, customer, no. jurnal...')}
                className="w-full text-xs border border-neutral-300 rounded-lg pl-9 pr-3 py-1.5 bg-card text-neutral-900 placeholder:text-neutral-400 focus:outline-none focus:border-neutral-700 focus:ring-2 focus:ring-neutral-300"
              />
            </div>
          </div>

          <div className="overflow-x-auto scrollbar-thin">
            <table className="w-full min-w-[1300px] select-text border-separate border-spacing-0">
              <thead>
                <tr className="bg-neutral-300">
                  {tableCols.map((h) => (
                    <th key={h} className={`py-2 px-2 text-xs font-bold text-black whitespace-nowrap border-t border-b border-neutral-800 ${NUMERIC_COLS.includes(h) ? 'text-right' : 'text-left'}`}>{t(h)}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {pagedRows.length === 0 && (
                  <tr>
                    <td colSpan={tableCols.length} className="py-2 px-2 text-center text-xs text-muted-foreground">
                      <span className="inline-flex items-center gap-1.5 rounded-full border border-transparent px-2 py-0.5 text-xs">{t('Tidak ada transaksi yang cocok dengan filter.')}</span>
                    </td>
                  </tr>
                )}
                {pagedRows.map((r) => {
                  const st = STATUS_STYLE[r.posting_status] || STATUS_STYLE_FALLBACK;
                  const money = (v: unknown, extra = '') => (
                    <td className={`py-2 px-2 text-right tabular-nums whitespace-nowrap ${extra}`}>{formatIDR(num(v))}</td>
                  );
                  return (
                    <tr key={r.id} className="[&>td]:shadow-[inset_0_-1px_0_#b4b4b4] [&:hover>td]:bg-neutral-200 text-xs">
                      <td className="py-2 px-2 text-foreground whitespace-nowrap">{formatTanggalSingkat(r.invoice_date)}</td>
                      <td className="py-2 px-2 font-medium text-blue-700 whitespace-nowrap">{r.journal_no || '—'}</td>
                      <td className="py-2 px-2 font-medium text-blue-700 whitespace-nowrap">{r.invoice_no}</td>
                      <td className="py-2 px-2 font-medium text-neutral-900 whitespace-nowrap">{r.customer_name}</td>
                      {branches.length > 0 && <td className="py-2 px-2 text-neutral-600 whitespace-nowrap">{r.cabang || '—'}</td>}
                      <td className="py-2 px-2 text-neutral-600 whitespace-nowrap max-w-[220px] truncate" title={r.transaction_type || ''}>{r.transaction_type || '—'}</td>
                      {money(r.dpp)}
                      {money(r.ppn)}
                      {money(r.pph)}
                      {money(r.gross_amount, 'font-semibold')}
                      {money(r.paid_amount)}
                      {isPosted(r)
                        ? money(r.outstanding_amount, num(r.outstanding_amount) > 0 ? 'font-semibold' : '')
                        : <td className="py-2 px-2 text-right text-neutral-400 whitespace-nowrap">—</td>}
                      {(() => {
                        // Jatuh tempo merah = sudah lewat & masih ada sisa piutang (invoice yang sudah diposting).
                        const due = dueDateOf(r);
                        const late = isPosted(r) && !!due && due < todayWita && num(r.outstanding_amount) > 0;
                        return (
                          <td className={`py-2 px-2 whitespace-nowrap ${late ? 'font-semibold text-red-600' : 'text-neutral-600'}`}>
                            {r.due_date ? formatTanggalSingkat(r.due_date) : '—'}
                          </td>
                        );
                      })()}
                      <td className="py-2 px-2 whitespace-nowrap">
                        <span className={`inline-flex items-center gap-1.5 text-[11px] px-2 py-0.5 rounded-full font-medium border ${st.pill}`}>
                          <span className={`h-1.5 w-1.5 rounded-full ${st.dot}`} />{t(r.posting_status)}
                        </span>
                      </td>
                    </tr>
                  );
                })}
                {/* Baris kosong pengisi: tinggi tabel selalu = jumlah "Baris per halaman",
                    jadi layar tidak bergeser saat filter/halaman menampilkan lebih sedikit baris. */}
                {Array.from({ length: Math.max(0, tablePageSize - Math.max(pagedRows.length, 1)) }).map((_, i) => (
                  <tr key={`pad-${i}`} aria-hidden="true" className="invisible text-xs">
                    <td colSpan={tableCols.length} className="py-2 px-2 whitespace-nowrap">
                      <span className="inline-flex items-center gap-1.5 rounded-full border border-transparent px-2 py-0.5 text-[11px] font-medium">&nbsp;</span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="px-0 py-3 border-t border-border flex flex-wrap items-center justify-between gap-3 text-xs text-muted-foreground">
            <div className="flex items-center gap-3">
              <label className="flex items-center gap-2">
                <span>{t('Baris per halaman')}</span>
                <ZafebSelect value={tablePageSize} onChange={(e) => { setTablePageSize(Number(e.target.value)); setTablePage(1); }} className="border border-border rounded-lg px-2 py-1.5 text-xs font-medium text-foreground bg-card focus:outline-none focus:ring-2 focus:ring-primary/30">
                  <option value={10}>10</option>
                  <option value={25}>25</option>
                  <option value={50}>50</option>
                </ZafebSelect>
              </label>
              <span className="hidden sm:inline text-slate-300">|</span>
              <span>
                <span className="font-semibold text-foreground">
                  {tableRows.length === 0 ? 0 : (tablePageSafe - 1) * tablePageSize + 1}–{Math.min(tablePageSafe * tablePageSize, tableRows.length)}
                </span>{' '}
                {t('dari')} <span className="font-semibold text-foreground">{tableRows.length}</span> {t('transaksi')}
              </span>
            </div>
            <div className="flex items-center gap-1">
              <button onClick={() => setTablePage(tablePageSafe - 1)} disabled={tablePageSafe <= 1} aria-label={t('Halaman sebelumnya')} className={NAV_BTN}><ChevronLeft size={16} /></button>
              {buildPageItems(tablePageSafe, tableTotalPages).map((p, idx) =>
                p === '…' ? (
                  <span key={`gap-${idx}`} className="flex h-8 w-6 items-center justify-center text-slate-400">…</span>
                ) : (
                  <button key={p} onClick={() => setTablePage(p)} aria-current={p === tablePageSafe ? 'page' : undefined} className={`h-8 min-w-[2rem] rounded-lg px-2 text-sm transition-colors ${p === tablePageSafe ? 'bg-blue-600 font-semibold text-white shadow-sm' : 'text-neutral-600 hover:bg-neutral-100'}`}>{p}</button>
                )
              )}
              <button onClick={() => setTablePage(tablePageSafe + 1)} disabled={tablePageSafe >= tableTotalPages} aria-label={t('Halaman berikutnya')} className={NAV_BTN}><ChevronRight size={16} /></button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}