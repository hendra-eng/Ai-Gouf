'use client';

import React from 'react';
import Link from 'next/link';
import { ExternalLink } from 'lucide-react';
import type { Category, Lang } from '@/lib/psak118Store';
import { fmtAmount, glHref } from '../fsFormat';
import { TbCode } from '../TbLink';
import { FS } from '../ui/tokens';

/** Warna kategori sama dengan arti warna di halaman Cash Flow: operasi hijau, investasi ungu, pendanaan kuning. */
export const CAT_COLOR: Record<Category, string> = { operating: FS.own, investing: FS.alt, financing: FS.owe, income_tax: '#64748B', discontinued: FS.neg };
export const CAT_LABEL: Record<Category, string> = { operating: 'Operating', investing: 'Investing', financing: 'Financing', income_tax: 'Income tax', discontinued: 'Discontinued' };
export const NATURE_LABEL: Record<string, string> = { depreciation: 'Depreciation', amortisation: 'Amortisation', employee: 'Employee benefits', impairment: 'Impairment losses', inventory: 'Write-down of inventories' };
export const SECTION_LABEL: Record<string, string> = { revenue: 'Revenue', cost_of_sales: 'Cost of sales', operating_expenses: 'Operating expenses', other_income: 'Other income', other_expense: 'Other expenses', income_tax: 'Income tax' };

export function CatDot({ c }: { c: Category }) {
  return <span className="inline-block h-2.5 w-2.5 shrink-0 rounded-sm" style={{ background: CAT_COLOR[c] }} aria-hidden />;
}

export function Money({ v, bold, className = '' }: { v: number | null | undefined; bold?: boolean; className?: string }) {
  return <td className={`whitespace-nowrap px-3 py-2 text-right tabular-nums ${bold ? 'font-semibold' : ''} ${(v ?? 0) < -0.004 ? 'text-red-700' : 'text-neutral-900'} ${className}`}>{fmtAmount(v)}</td>;
}

/** Kode & nama akun dengan tautan ke Trial Balance dan General Ledger. */
export function AccountName({ code, name, range }: { code: string; name: string; range: { start: string; end: string } }) {
  return (
    <span className="inline-flex min-w-0 items-baseline gap-2">
      <TbCode code={code} className="shrink-0 text-neutral-500" /><span className="min-w-0 break-words">{name}</span>
      <Link href={glHref(code, range.start, range.end)} target="_blank" title="Open in General Ledger" className="shrink-0 self-center text-neutral-400 hover:text-primary print:hidden"><ExternalLink size={11} /></Link>
    </span>
  );
}

/** Teks tetap laporan dalam dua bahasa. */
export const TX = {
  opdai: { en: 'Operating profit before depreciation, amortisation and impairment', id: 'Laba operasi sebelum penyusutan, amortisasi, dan penurunan nilai' },
  statement: { en: 'Statement of Profit or Loss (PSAK 118)', id: 'Laporan Laba Rugi (PSAK 118)' },
  position: { en: 'Statement of Financial Position (PSAK 118)', id: 'Laporan Posisi Keuangan (PSAK 118)' },
  oci: { en: 'Other comprehensive income', id: 'Penghasilan komprehensif lain' }, noOci: { en: 'No other comprehensive income in this period', id: 'Tidak ada penghasilan komprehensif lain pada periode ini' },
  totalOci: { en: 'Total other comprehensive income', id: 'Jumlah penghasilan komprehensif lain' }, comprehensive: { en: 'Total comprehensive income', id: 'Jumlah penghasilan komprehensif' },
  transition: { en: 'Reconciliation with the previous presentation', id: 'Rekonsiliasi dengan penyajian sebelumnya' },
  current_assets: { en: 'Current assets', id: 'Aset lancar' }, non_current_assets: { en: 'Non-current assets', id: 'Aset tidak lancar' }, current_liabilities: { en: 'Current liabilities', id: 'Liabilitas jangka pendek' },
  non_current_liabilities: { en: 'Non-current liabilities', id: 'Liabilitas jangka panjang' }, equity: { en: 'Equity', id: 'Ekuitas' },
  assets: { en: 'Total assets', id: 'Jumlah aset' }, liabilities: { en: 'Total liabilities', id: 'Jumlah liabilitas' }, liabilities_and_equity: { en: 'Total liabilities and equity', id: 'Jumlah liabilitas dan ekuitas' },
  beforeFx: { en: 'Net change in cash before exchange rate effects', id: 'Perubahan neto kas sebelum dampak kurs' }, fxCash: { en: 'Effect of exchange rate changes on cash', id: 'Dampak perubahan kurs atas kas' },
  cash: { en: 'Statement of Cash Flows (PSAK 118)', id: 'Laporan Arus Kas (PSAK 118)' },
  nature: { en: 'Expenses by Nature (PSAK 118)', id: 'Beban Menurut Sifat (PSAK 118)' },
  measures: { en: 'Management-defined Performance Measures', id: 'Ukuran Kinerja Tetapan Manajemen' },
  opCash: { en: 'Operating activities', id: 'Aktivitas operasi' }, invCash: { en: 'Investing activities', id: 'Aktivitas investasi' }, finCash: { en: 'Financing activities', id: 'Aktivitas pendanaan' },
  op: { en: 'Operating profit or loss', id: 'Laba (rugi) operasi' }, fromOps: { en: 'Cash generated from operations', id: 'Kas yang dihasilkan dari operasi' },
  netOp: { en: 'Net cash from operating activities', id: 'Kas neto dari aktivitas operasi' }, netInv: { en: 'Net cash from investing activities', id: 'Kas neto dari aktivitas investasi' },
  netFin: { en: 'Net cash from financing activities', id: 'Kas neto dari aktivitas pendanaan' }, net: { en: 'Net increase or decrease in cash', id: 'Kenaikan (penurunan) neto kas' },
  open: { en: 'Cash at the start of the period', id: 'Kas pada awal periode' }, end: { en: 'Cash at the end of the period', id: 'Kas pada akhir periode' },
  total: { en: 'Total', id: 'Jumlah' }, thisPeriod: { en: 'This period', id: 'Periode ini' }, lastYear: { en: 'Last year', id: 'Tahun lalu' }, change: { en: 'Change', id: 'Perubahan' }, description: { en: 'Description', id: 'Uraian' },
} as const;
export const monthLabel = (ym: string, lang: Lang) => new Date(`${ym}-01T00:00:00`).toLocaleDateString(lang === 'id' ? 'id-ID' : 'en-GB', { month: 'short', year: '2-digit' });
export const tx = (k: keyof typeof TX, lang: Lang) => TX[k][lang];
export const BASE_LABEL = {
  operating_profit: { en: 'Operating profit or loss', id: 'Laba (rugi) operasi' }, profit_before_financing_tax: { en: 'Profit or loss before financing and income taxes', id: 'Laba (rugi) sebelum pendanaan dan pajak penghasilan' },
  profit_before_tax: { en: 'Profit or loss before income taxes', id: 'Laba (rugi) sebelum pajak penghasilan' }, profit: { en: 'Profit or loss', id: 'Laba (rugi)' },
} as const;
