'use client';

import React from 'react';
import { Select as BsSelect } from './bs/BsMono';
import { fieldLabelCls } from './ui/tokens';

// Field & dropdown form bersama (Notes, Mapping). Pemilih periode halaman sekarang ada
// di ui/PeriodFilter.tsx dan dipakai semua laporan.

export function Field({ label, children, className = '' }: { label: string; children: React.ReactNode; className?: string; salesFont?: boolean }) {
  return (
    <label className={`block ${className}`}>
      <span className={fieldLabelCls}>{label}</span>
      {children}
    </label>
  );
}

/** Dropdown kustom bertema mono (bukan <select> bawaan browser); tetap menerima anak <option>. */
export function Select({ value, onChange, children }: { value: string | number; onChange: (v: string) => void; children: React.ReactNode; salesFont?: boolean; mono?: boolean }) {
  return <BsSelect value={value} onChange={onChange}>{children}</BsSelect>;
}
