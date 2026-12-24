'use client';

import React, { createContext, useContext, useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import Link from 'next/link';
import { AlertTriangle, ArrowDownRight, ArrowUpRight, Check, CheckCircle2, ChevronDown, ChevronRight, ExternalLink, Info, ListTree, Minus } from 'lucide-react';
import { kodeAkun } from '@/lib/accountCode';
import { fmtAmount, glHref } from '../fsFormat';
import { fmtCompact, pctChange } from '../bs/bsData';
import { FS, FS_ON_DARK, btnGhost, cardCls, focusCls } from './tokens';

// Komponen dashboard bersama 6 halaman Financial Statements.

/** "IDR 70.32B" / "-IDR 1.20B" */
export const idr = (v: number, digits = 2) => `${v < 0 ? '-' : ''}IDR ${fmtCompact(Math.abs(v), digits)}`;
export const signed = (v: number, digits = 2) => `${v < 0 ? '-' : '+'}${fmtCompact(Math.abs(v), digits)}`;

// ── Slot aksi di header (Print / Download) ───────────────────────────

export const FsActionSlot = createContext<HTMLElement | null>(null);
/** Merender tombol aksi di kanan judul halaman, dari komponen mana pun di dalam FsShell. */
export function FsActions({ children }: { children: React.ReactNode }) {
  const el = useContext(FsActionSlot);
  return el ? createPortal(children, el) : null;
}

/** Lebar elemen (px) untuk grafik SVG responsif. */
export function useWidth<T extends HTMLElement>(): [React.RefObject<T | null>, number] {
  const ref = useRef<T>(null);
  const [w, setW] = useState(0);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => setW(Math.floor(e.contentRect.width)));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return [ref, w];
}

// ── Ringkasan (panel hijau gelap di atas setiap halaman) ─────────────

export interface MeterSegment { label: string; value: number; color: string; text?: string }

export function StatementSummary({ children, note, status, meterTitle, segments, bars }: {
  /** Kesimpulan satu kalimat, bahasa sehari-hari. */
  children: React.ReactNode;
  note?: React.ReactNode;
  /** `todo` = belum selesai (kuning), bukan kesalahan (merah). */
  status?: { ok: boolean; label: string; title?: string; todo?: boolean };
  meterTitle?: string;
  /** Satu batang terbagi (bagian dari keseluruhan). */
  segments?: MeterSegment[];
  /** Beberapa batang sejajar (mis. awal vs akhir). */
  bars?: MeterSegment[];
}) {
  const segs = (segments ?? []).filter(s => s.value > 0);
  const total = segs.reduce((t, s) => t + s.value, 0);
  const max = Math.max(1, ...(bars ?? []).map(b => Math.abs(b.value)));
  const dark = (c: string) => FS_ON_DARK[c] ?? c;
  return (
    <section className="grid gap-x-10 gap-y-5 rounded-xl bg-nav px-5 py-5 text-white sm:px-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,26rem)] lg:items-center">
      <div className="min-w-0">
        {status && (
          <span title={status.title} className={`mb-2 inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] font-semibold ${status.ok ? 'bg-white/10 text-green-300' : status.todo ? 'bg-amber-400/15 text-amber-200' : 'bg-red-500/25 text-red-200'}`}>
            {status.ok ? <CheckCircle2 size={13} /> : <AlertTriangle size={13} />} {status.label}
          </span>
        )}
        <p data-zafeb-type="section-title" className="max-w-[60ch] text-balance text-white">{children}</p>
        {note && <p className="mt-1.5 max-w-[72ch] text-xs leading-relaxed text-white/70">{note}</p>}
      </div>
      {total > 0 && (
        <div className="min-w-0">
          {meterTitle && <p className="mb-2 text-xs font-medium text-white/70">{meterTitle}</p>}
          <div className="flex h-7 gap-0.5 overflow-hidden rounded-md" role="img" aria-label={segs.map(s => `${s.label} ${((s.value / total) * 100).toFixed(0)}%`).join(', ')}>
            {segs.map(s => <span key={s.label} title={`${s.label}: ${s.text ?? fmtAmount(s.value)}`} className="motion-safe:transition-[flex-grow] motion-safe:duration-500" style={{ flex: `${Math.max(s.value / total, 0.006)} 1 0`, background: dark(s.color) }} />)}
          </div>
          <ul className="mt-2.5 flex flex-wrap gap-x-5 gap-y-1.5 text-xs">
            {segs.map(s => (
              <li key={s.label} className="inline-flex items-center gap-1.5 text-white/75">
                <span className="h-2 w-2 rounded-sm" style={{ background: dark(s.color) }} />{s.label}
                <span className="font-semibold tabular-nums text-white">{s.text ?? `${((s.value / total) * 100).toFixed(0)}%`}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      {bars && (
        <div className="min-w-0">
          {meterTitle && <p className="mb-2 text-xs font-medium text-white/70">{meterTitle}</p>}
          <ul className="space-y-2.5">
            {bars.map(b => (
              <li key={b.label} className="grid grid-cols-[6.5rem_minmax(0,1fr)_auto] items-center gap-3 text-xs">
                <span className="text-white/75">{b.label}</span>
                <span className="h-3.5 rounded-sm bg-white/10"><span className="block h-full rounded-sm motion-safe:transition-[width] motion-safe:duration-500" style={{ width: `${(Math.abs(b.value) / max) * 100}%`, background: dark(b.value < 0 ? FS.neg : b.color) }} /></span>
                <span className="text-right font-semibold tabular-nums text-white">{b.text ?? idr(b.value)}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

// ── Kartu ────────────────────────────────────────────────────────────

export function Card({ title, hint, right, children, className = '', bodyClass = 'px-5 pb-5 pt-3' }: {
  title?: React.ReactNode; hint?: React.ReactNode; right?: React.ReactNode; children: React.ReactNode; className?: string; bodyClass?: string;
}) {
  return (
    <section className={`${cardCls} min-w-0 ${className}`}>
      {title && (
        <header className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2 px-5 pt-4">
          <div className="min-w-0">
            <h2 data-zafeb-type="card-title" className="text-neutral-900">{title}</h2>
            {hint && <p className="mt-0.5 max-w-[70ch] text-xs text-neutral-500">{hint}</p>}
          </div>
          {right && <div className="flex flex-wrap items-center gap-2 print:hidden">{right}</div>}
        </header>
      )}
      <div className={bodyClass}>{children}</div>
    </section>
  );
}

/** Perubahan: panah + persen (warna mengikuti baik/buruk, bukan naik/turun). */
export function Change({ cur, prev, upIsGood = true, suffix }: { cur: number; prev: number | null | undefined; upIsGood?: boolean; suffix?: React.ReactNode }) {
  const p = pctChange(cur, prev);
  if (p === null) return <span className="text-[11px] font-medium text-neutral-500">No comparison{suffix ? <> {suffix}</> : null}</span>;
  const flat = Math.abs(p) < 0.05;
  const Icon = flat ? Minus : p > 0 ? ArrowUpRight : ArrowDownRight;
  const color = flat ? 'text-neutral-500' : (p > 0) === upIsGood ? 'text-emerald-700' : 'text-red-700';
  return (
    <span className="inline-flex min-w-0 items-center gap-1 text-[11px]">
      <span className={`inline-flex shrink-0 items-center gap-0.5 font-semibold tabular-nums ${color}`}><Icon size={13} />{Math.abs(p) >= 1000 ? '>999' : Math.abs(p).toFixed(1)}%</span>
      {suffix && <span className="truncate font-medium text-neutral-500">{suffix}</span>}
    </span>
  );
}

export function Spark({ values, color, className = 'hidden h-7 w-20 sm:block' }: { values: number[]; color: string; className?: string }) {
  if (values.length < 2) return null;
  const lo = Math.min(...values), hi = Math.max(...values), r = hi - lo || 1;
  const pts = values.map((v, i) => `${((i / (values.length - 1)) * 100).toFixed(2)},${(28 - ((v - lo) / r) * 24).toFixed(2)}`);
  return (
    <svg viewBox="0 0 100 32" preserveAspectRatio="none" className={`shrink-0 ${className}`} aria-hidden="true">
      <polygon points={`0,32 ${pts.join(' ')} 100,32`} fill={color} opacity={0.1} />
      <polyline points={pts.join(' ')} fill="none" stroke={color} strokeWidth={2} vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
    </svg>
  );
}

// ── Baris KPI ────────────────────────────────────────────────────────

export interface Kpi {
  key: string; label: string; value: number; prev?: number | null; suffix?: string; upIsGood?: boolean; color: string; spark?: number[];
  /** Mengganti teks nilai besar (mis. rasio, nama bulan). */
  text?: string;
  /** Baris kedua di bawah nilai; default = nominal penuh. */
  sub?: React.ReactNode;
}

/**
 * Empat angka utama. Kalau `onSelect` diisi, tiap angka jadi tab yang mengatur grafik
 * di bawahnya; tanpa itu hanya tampilan.
 */
export function KpiStrip({ items, active, onSelect, embedded }: { items: Kpi[]; active?: string | null; onSelect?: (key: string) => void; embedded?: boolean }) {
  const shell = embedded ? 'rounded-t-xl border-b border-neutral-200' : cardCls;
  return (
    <div className={`grid grid-cols-2 gap-px overflow-hidden !bg-neutral-200 xl:grid-cols-4 ${shell}`} {...(onSelect ? { role: 'group', 'aria-label': 'Choose the figure shown in the chart' } : {})}>
      {items.map(k => {
        const on = active === k.key;
        const body = (
          <>
            <span className="flex items-center gap-2 text-xs font-medium text-neutral-600"><span className="h-2.5 w-2.5 rounded-sm" style={{ background: k.color }} />{k.label}</span>
            <span className="mt-1.5 flex items-end justify-between gap-3">
              <span data-zafeb-type="kpi-hero" style={{ whiteSpace: 'nowrap' }} className={k.value < -0.004 && !k.text ? 'text-red-700' : 'text-neutral-900'}>{k.text ?? idr(k.value)}</span>
              {k.spark && <Spark values={k.spark} color={k.color} />}
            </span>
            <span className="mt-0.5 block truncate text-[11px] tabular-nums text-neutral-500">{k.sub ?? `IDR ${fmtAmount(k.value)}`}</span>
            {k.prev !== undefined && <span className="mt-1.5 flex min-w-0"><Change cur={k.value} prev={k.prev} upIsGood={k.upIsGood} suffix={k.suffix} /></span>}
          </>
        );
        return onSelect ? (
          <button key={k.key} type="button" aria-pressed={on} onClick={() => onSelect(k.key)}
            className={`relative min-w-0 px-4 py-4 text-left sm:px-5 transition-colors ${on ? 'bg-white' : 'bg-neutral-50 hover:bg-white'} focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-primary/50`}>
            <span className="absolute inset-x-0 bottom-0 h-[3px] motion-safe:transition-opacity" style={{ background: k.color, opacity: on ? 1 : 0 }} />
            {body}
          </button>
        ) : <div key={k.key} className="min-w-0 bg-white px-4 py-4 sm:px-5">{body}</div>;
      })}
    </div>
  );
}

// ── Rincian (drill-down) ─────────────────────────────────────────────

export interface DrillLine { key: string; label: string; value: number; prev?: number | null; accounts?: { code: string | null; name: string; value: number }[] }

/** Isi angka yang sedang dipilih di grafik: baris terbesar dulu, klik untuk melihat akunnya. */
export function DrillPanel({ title, color, total, prev, compareLabel, upIsGood = true, share, lines, range, onShow, emptyText = 'No transactions in this period.', className = '' }: {
  title: string; color: string; total: number; prev?: number | null; compareLabel?: string; upIsGood?: boolean; share?: string; lines: DrillLine[];
  range: { start: string; end: string }; onShow?: () => void; emptyText?: string; className?: string;
}) {
  const [open, setOpen] = useState<string | null>(null);
  useEffect(() => { setOpen(null); }, [title]);
  const rows = lines.filter(l => Math.abs(l.value) >= 0.5 || Math.abs(l.prev ?? 0) >= 0.5).sort((a, b) => Math.abs(b.value) - Math.abs(a.value));
  const max = Math.max(1, ...rows.map(r => Math.abs(r.value)));
  return (
    <section className={`${cardCls} flex min-w-0 flex-col p-5 ${className}`} aria-live="polite">
      <p className="flex items-center gap-2 text-xs font-medium text-neutral-600"><span className="h-2.5 w-2.5 rounded-sm" style={{ background: color }} />{title}</p>
      <p data-zafeb-type="kpi-value" className={`mt-1 ${total < -0.004 ? 'text-red-700' : 'text-neutral-900'}`}>IDR {fmtAmount(total)}</p>
      <div className="mt-0.5 flex flex-wrap items-center gap-x-3 gap-y-1">
        {prev !== undefined && <Change cur={total} prev={prev} upIsGood={upIsGood} suffix={compareLabel} />}
        {share && <span className="text-[11px] font-medium text-neutral-500">{share}</span>}
      </div>
      <ul className="-mx-2 mt-3 max-h-72 flex-1 space-y-0.5 overflow-y-auto scrollbar-thin">
        {rows.length === 0 && <li className="px-2 py-6 text-center text-xs text-neutral-500">{emptyText}</li>}
        {rows.map(r => {
          const can = !!r.accounts?.length, isOpen = open === r.key;
          return (
            <li key={r.key}>
              <button type="button" disabled={!can} aria-expanded={can ? isOpen : undefined} onClick={() => setOpen(isOpen ? null : r.key)}
                className={`block w-full rounded-lg px-2 py-1.5 text-left transition-colors ${can ? 'hover:bg-neutral-100' : 'cursor-default'} ${focusCls}`}>
                <span className="flex items-baseline justify-between gap-3 text-xs">
                  <span className="flex min-w-0 items-center gap-1 text-neutral-800">
                    {can ? (isOpen ? <ChevronDown size={13} className="shrink-0 text-neutral-400" /> : <ChevronRight size={13} className="shrink-0 text-neutral-400" />) : <span className="w-[13px] shrink-0" />}
                    <span className="truncate" title={r.label}>{r.label}</span>
                  </span>
                  <span className={`shrink-0 font-semibold tabular-nums ${r.value < -0.004 ? 'text-red-700' : 'text-neutral-900'}`}>{fmtCompact(r.value)}</span>
                </span>
                <span className="ml-[17px] mt-1 block h-1.5 rounded-full bg-neutral-100">
                  <span className="block h-full rounded-full motion-safe:transition-[width] motion-safe:duration-300" style={{ width: `${Math.max(1, (Math.abs(r.value) / max) * 100)}%`, background: r.value < 0 ? FS.neg : color }} />
                </span>
              </button>
              {isOpen && (
                <ul className="mb-1.5 ml-[25px] mr-2 space-y-1 border-l border-neutral-200 pl-3 pt-1">
                  {r.accounts!.map((a, i) => (
                    <li key={`${a.code}-${i}`} className="flex items-baseline justify-between gap-3 text-[11px] text-neutral-600">
                      <span className="min-w-0 truncate" title={a.name}>
                        {a.code && <span className="mr-1.5 text-neutral-400">{kodeAkun(a.code)}</span>}{a.name}
                        {a.code && <Link href={glHref(a.code, range.start, range.end)} target="_blank" title="Open in General Ledger" className="ml-1 inline-block align-[-2px] text-neutral-400 hover:text-primary"><ExternalLink size={11} /></Link>}
                      </span>
                      <span className="shrink-0 tabular-nums text-neutral-900">{fmtAmount(a.value)}</span>
                    </li>
                  ))}
                </ul>
              )}
            </li>
          );
        })}
      </ul>
      {onShow && <button type="button" onClick={onShow} className={`${btnGhost} mt-3 self-start print:hidden`}><ListTree size={14} /> Show in the statement</button>}
    </section>
  );
}

// ── Indikator dengan ambang ──────────────────────────────────────────

/** Rasio pada skala, dengan garis penanda nilai pembanding. */
export function RatioScale({ label, value, prev, text, prevText, max, color, help }: {
  label: string; value: number | null; prev?: number | null; text: string; prevText?: string; max: number; color: string; help: string;
}) {
  const pos = (v: number) => `${Math.min(100, Math.max(0, (v / max) * 100))}%`;
  return (
    <div>
      <div className="flex items-baseline justify-between gap-3">
        <span className="text-xs font-medium text-neutral-800">{label}</span>
        <span className={`text-sm font-semibold tabular-nums ${value !== null && value < 0 ? 'text-red-700' : 'text-neutral-900'}`}>{text}</span>
      </div>
      <div className="relative mt-1.5 h-2 rounded-full bg-neutral-100">
        {value !== null && <span className="block h-full rounded-full motion-safe:transition-[width] motion-safe:duration-500" style={{ width: pos(value), background: color }} />}
        {prev !== null && prev !== undefined && <span title={`Comparison: ${prevText ?? prev}`} className="absolute -top-1 h-4 w-0.5 rounded bg-neutral-900" style={{ left: pos(prev) }} />}
      </div>
      <p className="mt-1.5 text-[11px] leading-snug text-neutral-500">{help}</p>
    </div>
  );
}

/** Kalimat temuan; tanda menunjukkan membaik / memburuk / netral. */
export function Findings({ items, wide }: { items: { tone: 'good' | 'bad' | 'flat'; text: string }[]; /** Dua kolom untuk kartu selebar halaman. */ wide?: boolean }) {
  const S = { good: ['bg-emerald-50 text-emerald-700', Check, 'Good sign'], bad: ['bg-amber-50 text-amber-700', AlertTriangle, 'Needs attention'], flat: ['bg-neutral-100 text-neutral-600', Info, 'For information'] } as const;
  return (
    <ul className={wide ? 'grid gap-x-8 gap-y-3 lg:grid-cols-2' : 'space-y-3'}>
      {items.map((it, i) => {
        const [cls, Icon, name] = S[it.tone];
        return (
          <li key={i} className="flex gap-2.5 text-xs leading-relaxed text-neutral-800">
            <span title={name} className={`mt-px flex h-5 w-5 shrink-0 items-center justify-center rounded-md ${cls}`}><Icon size={13} /></span>
            <span>{it.text}</span>
          </li>
        );
      })}
    </ul>
  );
}
