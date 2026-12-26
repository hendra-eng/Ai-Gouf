'use client';

// Kartu KPI standar aplikasi. Ini desain kartu di halaman Accounts Receivable / Payable
// (ArApWorkspace) dan dipakai semua halaman, supaya ukuran font, tinggi, jarak dan tebal
// garis atas tidak pernah berbeda antar halaman. Ubah desain KPI cukup di file ini.
//
// Aturan isi:
//   - value : nominal LENGKAP ("Rp 271.141.133"), bukan singkatan. Singkatan T/M/Jt hanya untuk grafik.
//   - danger: angka merah (jatuh tempo, exception, minus). Bila tidak diisi, ditentukan isKpiDanger().
//   - Jangan beri atribut data-zafeb-type="kpi-*": aturan font globalnya mengubah ukuran kartu.

import React from 'react';
import Link from 'next/link';
import { ArrowDown, ArrowUp, BarChart3 } from 'lucide-react';

const CARD = 'relative overflow-hidden rounded-[10px] border bg-white p-4 pt-5 shadow-sm transition-[border-color,box-shadow] duration-200 hover:border-neutral-700 hover:ring-1 hover:ring-neutral-700';
const CLICKABLE = 'block w-full cursor-pointer text-left focus:outline-none focus-visible:border-neutral-700 focus-visible:ring-2 focus-visible:ring-neutral-700';

/** Label yang berarti "ada masalah" bila angkanya lebih dari nol. */
const PROBLEM_LABEL = /overdue|jatuh tempo|terlambat|exception|unbalanced|not balanced|tidak balance|high risk|high priority|berisiko|duplicate|duplikat|failed|gagal|rejected|ditolak|\berrors?\b|blocked|blockers?\b|issues?\b|mismatch|not matched|unmatched|unreconciled|needs? attention|perlu perhatian|out of stock|low stock|missing|past due|difference|selisih/i;
const NOT_PROBLEM = /not overdue|not yet due|belum jatuh tempo|resolved|selesai/i;

/** Merah bila nominal minus, atau kartu masalah yang angkanya tidak nol. */
export function isKpiDanger(label: string, value: unknown): boolean {
  const s = String(value ?? '').trim();
  if (/^[-−(]\s?(Rp|\$|S\$|\d)/.test(s) && /[1-9]/.test(s)) return true;
  return PROBLEM_LABEL.test(label) && !NOT_PROBLEM.test(label) && /[1-9]/.test(s);
}

/** "Rp 350.000,00" -> "Rp 350.000", sama dengan penulisan di AR/AP; sen yang tidak nol tetap tampil. */
const tanpaSenNol = (s: string) => s.replace(/(Rp\s?[\d.]+),00(?!\d)/g, '$1');

export interface SimpleKpiCardProps {
  label: string;
  value: React.ReactNode;
  icon?: React.ElementType;
  /** Baris kecil di bawah angka: teks atau <KpiDelta>. */
  note?: React.ReactNode;
  danger?: boolean;
  loading?: boolean;
  /** Kartu bisa diklik (filter / pilih grafik). `active` memberi bingkai hitam. */
  onClick?: () => void;
  href?: string;
  active?: boolean;
  title?: string;
}

export default function SimpleKpiCard({ label, value, icon, note, danger, loading, onClick, href, active, title }: SimpleKpiCardProps) {
  const Icon = icon ?? BarChart3;
  const teks = typeof value === 'number' ? value.toLocaleString('id-ID') : typeof value === 'string' ? tanpaSenNol(value) : value;
  const merah = danger ?? isKpiDanger(label, teks);
  const catatan = typeof note === 'string' ? tanpaSenNol(note) : note;
  const cls = `${CARD} ${active ? 'border-neutral-700 ring-1 ring-neutral-700' : 'border-neutral-300'}`;
  const isi = (
    <>
      <span className="absolute inset-x-0 top-0 h-0.5 bg-neutral-800" />
      <span className="flex items-start justify-between gap-2">
        <span className="line-clamp-2 min-w-0 break-words text-xs font-semibold uppercase leading-4 tracking-wide text-neutral-600" title={label}>{label}</span>
        <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-neutral-100 text-neutral-700 ring-1 ring-neutral-200"><Icon size={16} /></span>
      </span>
      {loading ? <span className="mt-2 block h-6 w-28 animate-pulse rounded bg-neutral-100" /> : (
        <span
          className={`mt-1 block truncate text-lg font-semibold tabular-nums tracking-tight ${merah ? 'text-rose-600' : 'text-neutral-900'}`}
          title={typeof teks === 'string' ? teks : undefined}
        >{teks}</span>
      )}
      <span className="mt-1 line-clamp-2 min-h-5 text-[11px] leading-[1.35] text-neutral-500" title={typeof catatan === 'string' ? catatan : undefined}>{catatan}</span>
    </>
  );
  if (href) return <Link href={href} title={title} className={`${cls} ${CLICKABLE}`}>{isi}</Link>;
  if (onClick) return <button type="button" onClick={onClick} aria-pressed={active} title={title} className={`${cls} ${CLICKABLE}`}>{isi}</button>;
  return <div className={cls} title={title}>{isi}</div>;
}

/** Kolom grid seperti AR/AP. Enam kartu dibuat 3 kolom agar nominal lengkap tetap muat. */
export function kpiGridClass(n: number): string {
  const xl = n === 1 ? 'xl:grid-cols-1' : n === 2 ? 'xl:grid-cols-2' : n % 5 === 0 ? 'xl:grid-cols-5' : n % 4 === 0 ? 'xl:grid-cols-4' : n % 3 === 0 ? 'xl:grid-cols-3' : 'xl:grid-cols-4';
  return `grid grid-cols-1 gap-4 sm:grid-cols-2 ${xl}`;
}

/** Gabungkan keterangan dan persentase menjadi satu baris kecil: "Rp 1.000 · 40% of total". */
export function kpiNote(detail?: React.ReactNode, pct?: number, pctLabel?: string): string {
  const p = Math.min(100, Math.max(0, Math.round(Number.isFinite(pct) ? (pct as number) : 0)));
  const kiri = typeof detail === 'string' || typeof detail === 'number' ? String(detail).trim() : '';
  const kanan = pct === undefined ? (pctLabel ?? '') : pctLabel ? `${p}% ${pctLabel}` : '';
  return [kiri, kanan].filter(Boolean).join(' · ');
}

/** Perubahan dibanding periode lalu; `value` sudah berupa selisih/persen, `good` = warna hijau. */
export function KpiDelta({ value, text, good, suffix }: { value: number | null | undefined; text?: string; good?: boolean; suffix?: React.ReactNode }) {
  if (value === null || value === undefined || !Number.isFinite(value)) return <span className="text-[11px] text-neutral-500">{suffix}</span>;
  if (Math.abs(value) < 0.05) return <span className="text-[11px] text-neutral-500">No change {suffix}</span>;
  const naik = value > 0;
  const Ikon = naik ? ArrowUp : ArrowDown;
  return (
    <span className="inline-flex items-center gap-2 align-top text-[11px]">
      <span className={`inline-flex items-center gap-0.5 font-semibold ${(good ?? naik) ? 'text-emerald-600' : 'text-rose-600'}`}><Ikon size={12} /> {text ?? `${Math.abs(value).toLocaleString('en-US', { maximumFractionDigits: 1 })}%`}</span>
      {suffix && <span className="text-neutral-500">{suffix}</span>}
    </span>
  );
}
