'use client';

import React, { useState } from 'react';
import { fmtAmount } from '../fsFormat';
import { fmtCompact } from '../bs/bsData';
import { idr, useWidth } from '../ui/kit';
import { FS } from '../ui/tokens';

// Aliran laba: pendapatan masuk dari kiri, beban "terlepas" satu per satu, sisanya
// jadi laba bersih di kanan. Tebal pita = nilai Rupiah sebenarnya (satu skala).

export type FlowKey = 'revenue' | 'cost_of_sales' | 'gross_profit' | 'operating_expenses' | 'operating_profit' | 'other_net' | 'income_tax' | 'net_profit';
export interface FlowValues { revenue: number; cogs: number; gross: number; opex: number; operating: number; other: number; tax: number; net: number }

/** Aliran hanya bisa digambar kalau setiap tahap masih untung; selain itu pakai waterfall. */
export const canFlow = (f: FlowValues) => f.revenue > 0 && f.cogs >= 0 && f.opex >= 0 && f.gross > 0 && f.operating > 0 && f.net > 0 && f.tax >= 0;

const H = 356, NW = 12, GAP = 34, GAP_OPEX = 62, LABEL_W = 156, MIN_LABEL = 36;

interface Node { key: FlowKey; label: string; v: number; col: number; y: number; h: number; color: string }
interface Link { from: FlowKey; to: FlowKey; y0: number; y1: number; h: number; color: string }

export default function ProfitFlow({ f, selected, onSelect }: { f: FlowValues; selected: FlowKey; onSelect: (k: FlowKey) => void }) {
  const [ref, w] = useWidth<HTMLDivElement>();
  const [hover, setHover] = useState<FlowKey | null>(null);
  const oi = Math.max(0, f.other), oe = Math.max(0, -f.other);
  const k = (H - GAP * 2 - 8) / (f.revenue + oi);
  const T = 4;
  const cx = (c: number) => ((w - LABEL_W - NW) / 3) * c;

  const gy = T + f.gross * k + GAP;
  const oy = T + f.operating * k + GAP_OPEX; // jarak lebih, supaya pita pajak tidak menimpa label beban
  const nodes: Node[] = [
    { key: 'revenue', label: 'Revenue', v: f.revenue, col: 0, y: T, h: f.revenue * k, color: FS.own },
    { key: 'gross_profit', label: 'Gross profit', v: f.gross, col: 1, y: T, h: f.gross * k, color: FS.own },
    { key: 'cost_of_sales', label: 'Cost of sales', v: f.cogs, col: 1, y: gy, h: f.cogs * k, color: FS.owe },
    { key: 'operating_profit', label: 'Operating profit', v: f.operating, col: 2, y: T, h: f.operating * k, color: FS.own },
    { key: 'operating_expenses', label: 'Operating expenses', v: f.opex, col: 2, y: oy, h: f.opex * k, color: FS.owe },
  ];
  const links: Link[] = [
    { from: 'revenue', to: 'gross_profit', y0: T, y1: T, h: f.gross * k, color: FS.own },
    { from: 'revenue', to: 'cost_of_sales', y0: T + f.gross * k, y1: gy, h: f.cogs * k, color: FS.owe },
    { from: 'gross_profit', to: 'operating_profit', y0: T, y1: T, h: f.operating * k, color: FS.own },
    { from: 'gross_profit', to: 'operating_expenses', y0: T + f.operating * k, y1: oy, h: f.opex * k, color: FS.owe },
  ];
  // Kolom terakhir: sumber (laba operasi + pendapatan lain) dibagi ke laba bersih, beban lain, pajak.
  const outs = [
    { key: 'net_profit' as const, label: 'Net profit', v: f.net, color: FS.keep },
    { key: 'other_net' as const, label: 'Other expense, net', v: oe, color: FS.owe },
    { key: 'income_tax' as const, label: 'Income tax', v: f.tax, color: FS.owe },
  ].filter(o => o.v > 0.5);
  if (oi > 0.5) nodes.push({ key: 'other_net', label: 'Other income, net', v: oi, col: 2, y: oy + f.opex * k + GAP, h: oi * k, color: FS.alt });
  const srcs = [{ key: 'operating_profit' as FlowKey, v: f.operating, y: T }, ...(oi > 0.5 ? [{ key: 'other_net' as FlowKey, v: oi, y: oy + f.opex * k + GAP }] : [])];
  let yy = T, acc = 0;
  outs.forEach(o => {
    nodes.push({ ...o, col: 3, y: yy, h: o.v * k });
    let base = 0;
    srcs.forEach(s => { // irisan interval sumber & tujuan
      const a = Math.max(base, acc), b = Math.min(base + s.v, acc + o.v);
      if (b - a > 0.5) links.push({ from: s.key, to: o.key, y0: s.y + (a - base) * k, y1: yy + (a - acc) * k, h: (b - a) * k, color: o.color });
      base += s.v;
    });
    acc += o.v; yy += o.v * k + 20;
  });
  // Label kecil didorong ke bawah supaya tidak bertumpuk.
  const labelY = new Map<Node, number>();
  [0, 1, 2, 3].forEach(c => {
    let last = -Infinity;
    nodes.filter(n => n.col === c).sort((a, b) => a.y - b.y).forEach(n => { const y = Math.max(last + MIN_LABEL, n.y + Math.min(n.h / 2, 60)); labelY.set(n, y); last = y; });
  });
  const height = Math.max(H, ...Array.from(labelY.values()).map(v => v + 22), ...nodes.map(n => n.y + n.h + 4));
  const focus = hover ?? selected;

  return (
    <div ref={ref} style={{ height }}>
      {w > 0 && (
        <svg width={w} height={height} role="group" aria-label={`Profit flow: revenue ${idr(f.revenue)} becomes net profit ${idr(f.net)}`}>
          {links.map(l => {
            const a = nodes.find(n => n.key === l.from)!, b = nodes.find(n => n.key === l.to)!;
            const x0 = cx(a.col) + NW, x1 = cx(b.col), mx = (x0 + x1) / 2, h = Math.max(1.5, l.h);
            const on = focus === l.from || focus === l.to;
            return <path key={`${l.from}-${l.to}`} fill={l.color} fillOpacity={on ? 0.3 : 0.12} className="cursor-pointer motion-safe:transition-[fill-opacity]"
              onPointerEnter={() => setHover(l.to)} onPointerLeave={() => setHover(null)} onClick={() => onSelect(l.to)}
              d={`M${x0},${l.y0} C${mx},${l.y0} ${mx},${l.y1} ${x1},${l.y1} L${x1},${l.y1 + h} C${mx},${l.y1 + h} ${mx},${l.y0 + h} ${x0},${l.y0 + h} Z`} />;
          })}
          {nodes.map(n => {
            const x = cx(n.col), ly = labelY.get(n)!, on = selected === n.key;
            return (
              <g key={n.key} role="button" tabIndex={0} aria-pressed={on} aria-label={`${n.label} IDR ${fmtAmount(n.v)}`} className="group cursor-pointer outline-none"
                onClick={() => onSelect(n.key)} onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onSelect(n.key); } }}
                onPointerEnter={() => setHover(n.key)} onPointerLeave={() => setHover(null)}>
                <title>{`${n.label}: IDR ${fmtAmount(n.v)}`}</title>
                <rect x={x} y={n.y} width={NW} height={Math.max(2, n.h)} rx={Math.min(3, n.h / 2)} fill={n.color} />
                <rect x={x + NW + 4} y={ly - 17} width={LABEL_W - 8} height={35} rx={6} fill={on ? '#fff' : 'transparent'} stroke={on ? n.color : 'transparent'} strokeWidth={1.5} className="group-focus-visible:stroke-neutral-900" />
                <text x={x + NW + 12} y={ly - 3} fontSize={11.5} fontWeight={500} fill="#404040">{n.label}</text>
                <text x={x + NW + 12} y={ly + 12} fontSize={12.5} fontWeight={650} fill={FS.ink}>{fmtCompact(n.v)}<tspan fontWeight={500} fill="#525252" fontSize={11}>{`  ${((n.v / f.revenue) * 100).toFixed(0)}%`}</tspan></text>
              </g>
            );
          })}
        </svg>
      )}
    </div>
  );
}
