'use client';

import React, { useState } from 'react';
import { Area, Bar, CartesianGrid, Cell, ComposedChart, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { fmtAmount } from '../fsFormat';
import { fmtCompact } from '../bs/bsData';
import { Change, idr, signed, useWidth } from './kit';
import { FS } from './tokens';

// Grafik interaktif bersama: garis waktu 12 bulan, waterfall yang bisa diklik.

// ── Garis waktu 12 bulan ─────────────────────────────────────────────

export interface TimePoint { label: string; value: number; compare: number | null }

function TimeTip({ active, payload, compareName, upIsGood }: { active?: boolean; payload?: { payload: TimePoint }[]; compareName: string; upIsGood: boolean }) {
  const p = active ? payload?.[0]?.payload : undefined;
  if (!p) return null;
  return (
    <div className="min-w-[200px] rounded-lg border border-neutral-200 bg-white p-3 text-xs shadow-lg">
      <p className="font-semibold text-neutral-900">{p.label}</p>
      <p className="mt-1 font-semibold tabular-nums text-neutral-900">IDR {fmtAmount(p.value)}</p>
      {p.compare !== null && <><p className="mt-1 flex justify-between gap-4 text-neutral-500"><span>{compareName}</span><span className="tabular-nums">{fmtAmount(p.compare)}</span></p><p className="mt-1"><Change cur={p.value} prev={p.compare} upIsGood={upIsGood} /></p></>}
    </div>
  );
}

/** `kind="flow"` = batang (angka per bulan), `kind="balance"` = area (posisi akhir bulan). Klik bulan untuk memilihnya. */
export function Timeline({ name, points, color, kind, selected, onSelect, compareName = 'Same month last year', upIsGood = true, height = 248 }: {
  name: string; points: TimePoint[]; color: string; kind: 'flow' | 'balance'; selected: number; onSelect: (i: number) => void; compareName?: string; upIsGood?: boolean; height?: number;
}) {
  const gid = `fs-area-${color.slice(1)}`;
  return (
    <div>
      <div className="mb-1 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-neutral-600">
        <span className="inline-flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm" style={{ background: color }} />{name}</span>
        <span className="inline-flex items-center gap-1.5"><span className="w-4 border-t-2 border-dashed border-neutral-400" />{compareName}</span>
      </div>
      <div style={{ height }} className="[&_.recharts-surface]:cursor-pointer [&_.recharts-surface]:outline-none">
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={points} margin={{ top: 10, right: 8, left: 0, bottom: 0 }} accessibilityLayer
            onClick={(e: { activeTooltipIndex?: number } | null) => { if (typeof e?.activeTooltipIndex === 'number') onSelect(e.activeTooltipIndex); }}>
            <defs><linearGradient id={gid} x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor={color} stopOpacity={0.24} /><stop offset="100%" stopColor={color} stopOpacity={0.02} /></linearGradient></defs>
            <CartesianGrid stroke={FS.grid} vertical={false} />
            <XAxis dataKey="label" tick={{ fontSize: 11, fill: FS.axis }} tickLine={false} axisLine={false} interval="preserveStartEnd" tickFormatter={(s: string) => s.split(' ')[0]} />
            <YAxis tick={{ fontSize: 11, fill: FS.axis }} tickLine={false} axisLine={false} width={50} tickFormatter={(v: number) => fmtCompact(v, 1)} />
            <Tooltip cursor={{ fill: '#F5F5F5', stroke: '#D4D4D4' }} content={<TimeTip compareName={compareName} upIsGood={upIsGood} />} />
            <ReferenceLine y={0} stroke="#A3A3A3" />
            {/* Recharts tidak membaca Fragment, jadi tiap elemen harus anak langsung. */}
            {kind === 'flow' && (
              <Bar dataKey="value" radius={[4, 4, 0, 0]} maxBarSize={44} animationDuration={350}>
                {points.map((p, i) => <Cell key={i} fill={p.value < 0 ? FS.neg : color} fillOpacity={i === selected ? 1 : 0.42} />)}
              </Bar>
            )}
            {kind === 'balance' && points[selected] && <ReferenceLine x={points[selected].label} stroke={color} strokeWidth={1.5} />}
            {kind === 'balance' && (
                <Area type="monotone" dataKey="value" stroke={color} strokeWidth={2.25} fill={`url(#${gid})`} animationDuration={350}
                  dot={(d: { cx?: number; cy?: number; index?: number }) => <circle key={d.index} cx={d.cx} cy={d.cy} r={d.index === selected ? 6 : 3} fill={color} stroke="#fff" strokeWidth={2} />} />
            )}
            <Line type="monotone" dataKey="compare" stroke="#A3A3A3" strokeWidth={1.75} strokeDasharray="4 4" dot={false} activeDot={false} isAnimationActive={false} />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      {/* Pilihan bulan untuk keyboard & pembaca layar; tampilannya = penanda bulan terpilih. */}
      <div className="sr-only">
        {points.map((p, i) => <button key={p.label} type="button" aria-pressed={i === selected} onClick={() => onSelect(i)}>{p.label}: IDR {fmtAmount(p.value)}</button>)}
      </div>
    </div>
  );
}

// ── Waterfall ────────────────────────────────────────────────────────

export interface FallStep { key: string; label: string; delta: number; color?: string }

function wrap(text: string, max: number): string[] {
  const out: string[] = [];
  let cur = '';
  for (const w of text.split(/\s+/)) {
    if (!cur || `${cur} ${w}`.length <= max) cur = cur ? `${cur} ${w}` : w;
    else { out.push(cur); cur = w; }
  }
  if (cur) out.push(cur);
  const lines = out.length > 2 ? [out[0], out.slice(1).join(' ')] : out;
  return lines.map(l => (l.length > max + 1 ? `${l.slice(0, max)}…` : l));
}

/**
 * Nilai awal -> langkah naik/turun -> nilai akhir. Kalau saldo jauh lebih besar dari
 * perubahannya, batang saldo dipotong (ditandai garis patah) supaya langkahnya terbaca.
 */
export function Waterfall({ start, end, steps, selected, onSelect, height = 260 }: {
  start: { label: string; value: number; color?: string }; end: { label: string; value: number; color?: string };
  steps: FallStep[]; selected?: string | null; onSelect?: (key: string) => void; height?: number;
}) {
  const [ref, w] = useWidth<HTMLDivElement>();
  const [hover, setHover] = useState<string | null>(null);
  // Tidak ada nilai sama sekali -> keterangan, bukan deretan batang nol.
  const blank = [start.value, end.value, ...steps.map(s => s.delta)].every(v => Math.abs(v) < 0.5);
  let run = start.value;
  const mids = steps.map(s => { const a = run; run += s.delta; return { ...s, a, b: run }; });
  const n = steps.length + 2;
  const lv = [start.value, end.value, ...mids.flatMap(m => [m.a, m.b])];
  const lo = Math.min(...lv), hi = Math.max(...lv);
  const broken = lo > 0 && lo > hi * 0.45 && hi > lo;
  const baseV = broken ? lo - (hi - lo) * 0.45 : Math.min(0, lo);
  const topV = Math.max(broken ? hi : 0, hi);
  const span = topV - baseV || 1;
  const T = 24, B = 40;
  const y = (v: number) => T + ((topV - v) / span) * (height - T - B);
  const slot = w / n, bw = Math.min(72, slot * 0.62);
  const zero = broken ? height - B : y(0);
  const maxCh = Math.max(6, Math.floor(slot / 6.4));
  const x = (i: number) => slot * i + (slot - bw) / 2;

  const label = (i: number, text: string, strong?: boolean) => (
    <text x={slot * i + slot / 2} y={height - B + 16} textAnchor="middle" fontSize={11} fontWeight={strong ? 600 : 500} fill={strong ? FS.ink : '#525252'}>
      <title>{text}</title>{wrap(text, maxCh).map((l, k) => <tspan key={k} x={slot * i + slot / 2} dy={k ? 13 : 0}>{l}</tspan>)}
    </text>
  );
  const total = (i: number, t: { label: string; value: number; color?: string }) => {
    const yy = Math.min(y(t.value), zero), h = Math.max(2, Math.abs(zero - y(t.value)));
    return (
      <g>
        <rect x={x(i)} y={yy} width={bw} height={h} rx={4} fill={t.value < 0 ? FS.neg : t.color ?? FS.ink}><title>{`${t.label}: IDR ${fmtAmount(t.value)}`}</title></rect>
        {broken && <path d={`M${x(i) - 3},${height - B - 12} l${bw / 4 + 1.5},-6 l${bw / 4 + 1.5},6 l${bw / 4 + 1.5},-6 l${bw / 4 + 1.5},6`} stroke="#fff" strokeWidth={4} fill="none" />}
        <text x={x(i) + bw / 2} y={yy - 7} textAnchor="middle" fontSize={12} fontWeight={650} fill={FS.ink}>{fmtCompact(t.value)}</text>
        {label(i, t.label, true)}
      </g>
    );
  };

  return (
    <div ref={ref} style={{ height }} className="w-full">
      {blank && <p className="flex h-full items-center justify-center text-xs text-neutral-500">Nothing to show for this period.</p>}
      {w > 0 && !blank && (
        <svg width={w} height={height} role="group" aria-label={`From ${start.label} ${idr(start.value)} to ${end.label} ${idr(end.value)}`}>
          <line x1={0} x2={w} y1={zero} y2={zero} stroke="#D4D4D4" />
          {total(0, start)}
          {mids.map((m, k) => {
            const i = k + 1, on = selected === m.key;
            const top = Math.min(y(m.a), y(m.b)), h = Math.max(3, Math.abs(y(m.a) - y(m.b)));
            return (
              <g key={m.key} role={onSelect ? 'button' : undefined} tabIndex={onSelect ? 0 : undefined} aria-pressed={onSelect ? on : undefined} aria-label={`${m.label} ${signed(m.delta)}`}
                onClick={() => onSelect?.(m.key)} onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onSelect?.(m.key); } }}
                onPointerEnter={() => setHover(m.key)} onPointerLeave={() => setHover(null)} className={onSelect ? 'cursor-pointer outline-none [&:focus-visible>rect:first-child]:stroke-primary' : ''}>
                <rect x={slot * i + 2} y={4} width={slot - 4} height={height - 6} rx={8} fill={on ? '#F5F5F5' : hover === m.key ? '#FAFAFA' : 'transparent'} strokeWidth={1.5} />
                <line x1={x(i - 1) + bw} x2={x(i)} y1={y(m.a)} y2={y(m.a)} stroke="#A3A3A3" strokeDasharray="2 3" />
                <rect x={x(i)} y={top} width={bw} height={h} rx={Math.min(4, h / 2)} fill={m.color ?? (m.delta < 0 ? FS.neg : FS.own)}><title>{`${m.label}: ${m.delta < 0 ? '-' : '+'}IDR ${fmtAmount(Math.abs(m.delta))}`}</title></rect>
                <text x={x(i) + bw / 2} y={top - 7} textAnchor="middle" fontSize={12} fontWeight={600} fill={m.delta < -0.5 ? '#B91C1C' : FS.ink}>{Math.abs(m.delta) < 0.5 ? '–' : signed(m.delta)}</text>
                {label(i, m.label)}
              </g>
            );
          })}
          <line x1={x(n - 2) + bw} x2={x(n - 1)} y1={y(end.value)} y2={y(end.value)} stroke="#A3A3A3" strokeDasharray="2 3" />
          {total(n - 1, end)}
        </svg>
      )}
    </div>
  );
}
