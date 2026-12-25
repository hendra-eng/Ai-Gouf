'use client';

import React, { useState } from 'react';
import { bacaNominal, tulisNominal } from '@/lib/jeAmount';

/** Kolom nominal: boleh diketik dengan atau tanpa titik ribuan, dan selalu tampil rapi (1.500.000) setelah selesai diketik. */
export default function JeAmountInput({ value, onChange, className, ariaLabel, placeholder = '0' }: {
  value: string; onChange: (v: string) => void; className?: string; ariaLabel: string; placeholder?: string;
}) {
  const [ketik, setKetik] = useState<string | null>(null);
  return (
    <input
      type="text" inputMode="decimal" autoComplete="off" aria-label={ariaLabel} placeholder={placeholder} className={className}
      value={ketik ?? tulisNominal(value)}
      onFocus={e => { setKetik(tulisNominal(value)); e.currentTarget.select(); }}
      onChange={e => { setKetik(e.target.value); onChange(bacaNominal(e.target.value)); }}
      onBlur={() => setKetik(null)}
    />
  );
}
