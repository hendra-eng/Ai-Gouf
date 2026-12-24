'use client';

import React from 'react';
import { fmtAmount } from '../fsFormat';
import { fmtCompact, type Merged } from './bsData';
import { FS, focusCls } from '../ui/tokens';

// Neraca sebagai dua tumpukan yang selalu sama tinggi: kiri = yang dimiliki, kanan =
// dari mana dananya (utang + pemilik). Tinggi memakai satu skala untuk 12 bulan, jadi
// saat bulan digeser tumpukannya ikut tumbuh / menyusut.

export type BlockKey = 'current_assets' | 'non_current_assets' | 'current_liabilities' | 'non_current_liabilities' | 'equity';
export const BLOCKS: Record<BlockKey, { label: string; color: string; ink: string; help: string }> = {
  current_assets: { label: 'Current assets', color: FS.own, ink: '#fff', help: 'Cash and items expected to turn into cash within a year' },
  non_current_assets: { label: 'Non-current assets', color: '#8CC7A8', ink: '#0B3B27', help: 'Buildings, equipment and other long-term items' },
  current_liabilities: { label: 'Current liabilities', color: FS.owe, ink: '#171717', help: 'Bills and debts due within a year' },
  non_current_liabilities: { label: 'Non-current liabilities', color: '#F3C27F', ink: '#4A2A03', help: 'Loans and debts due after a year' },
  equity: { label: 'Equity', color: FS.keep, ink: '#fff', help: 'What belongs to the owners' },
};

const H = 300;
const ASSETS: BlockKey[] = ['current_assets', 'non_current_assets'];
const FUNDING: BlockKey[] = ['current_liabilities', 'non_current_liabilities', 'equity'];

// Seksi bernilai negatif (mis. ekuitas minus, kas minus) dipindah ke sisi seberang sebagai
// blok bergaris. Dengan begitu kedua sisi tetap sama tinggi: A + |E-| = L, dst.
const sides = (m: Merged, i: number) => {
  const val = (k: BlockKey) => m.sec(k).v[i];
  const build = (own: BlockKey[], other: BlockKey[]) => [
    ...own.filter(k => val(k) > 0.5).map(k => ({ k, v: val(k), minus: false })),
    ...other.filter(k => val(k) < -0.5).map(k => ({ k, v: -val(k), minus: true })),
  ];
  return { left: build(ASSETS, FUNDING), right: build(FUNDING, ASSETS) };
};
/** Tinggi satu sisi (Rupiah) termasuk blok bergaris; dipakai untuk skala bersama 12 bulan. */
export const sideTotal = (m: Merged, i: number) => { const s = sides(m, i); const t = (x: { v: number }[]) => x.reduce((a, b) => a + b.v, 0); return Math.max(t(s.left), t(s.right)); };

export default function BalanceColumns({ m, i, scale, selected, onSelect }: { m: Merged; i: number; /** Sisi terbesar dalam rentang waktu. */ scale: number; selected: BlockKey; onSelect: (k: BlockKey) => void }) {
  const { left, right } = sides(m, i);

  const column = (title: string, total: number, blocks: typeof left) => {
    const all = blocks.reduce((t, b) => t + b.v, 0);
    const h = Math.min(H, Math.max(24, (all / scale) * H));
    return (
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="mb-2 flex flex-wrap items-baseline justify-between gap-x-2">
          <span className="text-xs font-medium text-neutral-600">{title}</span>
          <span className="text-sm font-semibold tabular-nums text-neutral-900" title={`IDR ${fmtAmount(total)}`}>{fmtCompact(total)}</span>
        </div>
        <div className="flex flex-col justify-end" style={{ height: H }}>
          {blocks.length === 0 && <p className="flex h-full items-center justify-center rounded-lg border border-dashed border-neutral-300 text-xs text-neutral-500">No balances</p>}
          {blocks.length > 0 && (
            <div className="flex flex-col gap-0.5 overflow-hidden rounded-lg motion-safe:transition-[height] motion-safe:duration-500" style={{ height: h }}>
              {blocks.map(({ k, v, minus }) => {
                const b = BLOCKS[k], px = (v / all) * h, on = selected === k;
                const label = minus ? `Negative ${b.label.toLowerCase()}` : b.label;
                return (
                  <button key={k} type="button" aria-pressed={on} onClick={() => onSelect(k)} title={`${label}: IDR ${fmtAmount(minus ? -v : v)}. ${b.help}.`}
                    className={`relative min-h-[6px] overflow-hidden px-3 text-left motion-safe:transition-[flex-grow,filter] motion-safe:duration-500 hover:brightness-110 ${focusCls}`}
                    style={{ flex: `${Math.max(px, 6)} 1 0`, background: minus ? 'repeating-linear-gradient(45deg,#FEE2E2 0 6px,#FECACA 6px 12px)' : b.color, color: minus ? '#991B1B' : b.ink, boxShadow: on ? 'inset 0 0 0 3px rgba(23,23,23,0.85)' : undefined }}>
                    {px >= 24 && (
                      <span className={`flex h-full ${px >= 54 ? 'flex-col justify-center' : 'items-center justify-between gap-2'}`}>
                        <span className="truncate text-xs font-medium">{label}</span>
                        <span className={`shrink-0 font-semibold tabular-nums ${px >= 54 ? 'text-lg' : 'text-xs'}`}>{fmtCompact(minus ? -v : v)}{!minus && total > 0 && v <= total && <span className="ml-1.5 text-[11px] font-medium opacity-85">{((v / total) * 100).toFixed(0)}%</span>}</span>
                      </span>
                    )}
                  </button>
                );
              })}
            </div>
          )}
        </div>
      </div>
    );
  };

  return (
    <div>
      <div className="flex gap-3 sm:gap-5">
        {column('Owns (assets)', m.assets[i], left)}
        {column('Funded by (liabilities + equity)', m.le[i], right)}
      </div>
      {/* Blok yang terlalu tipis untuk diberi teks tetap bisa dipilih dari legenda. */}
      <div className="mt-3 flex flex-wrap gap-1.5">
        {[...ASSETS, ...FUNDING].map(k => (
          <button key={k} type="button" aria-pressed={selected === k} onClick={() => onSelect(k)}
            className={`inline-flex items-center gap-1.5 rounded-md px-2 py-1 text-[11px] font-medium transition-colors ${selected === k ? 'bg-neutral-200 text-neutral-900' : 'text-neutral-600 hover:bg-neutral-100'} ${focusCls}`}>
            <span className="h-2 w-2 rounded-sm" style={{ background: BLOCKS[k].color }} />{BLOCKS[k].label}
          </button>
        ))}
      </div>
    </div>
  );
}
