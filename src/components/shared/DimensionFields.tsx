'use client';

import React, { useId } from 'react';
import { DIMENSION_LABEL, useDimensions, type DimensionKey, type Dimensions } from '@/lib/dimensionsStore';

// Isian cabang / departemen / proyek / cost center untuk formulir transaksi. Nilainya boleh diketik bebas; nilai yang
// sudah dikenal ditawarkan supaya ejaannya sama (backend juga merapikan ejaan).

export function DimensionInput({ clientId, dimension, value, onChange, disabled, className, placeholder, ariaLabel }: {
  clientId: string | null; dimension: DimensionKey; value: string; onChange: (v: string) => void;
  disabled?: boolean; className?: string; placeholder?: string; ariaLabel?: string;
}) {
  const id = useId();
  const { data } = useDimensions(clientId);
  const values = data?.dimensions.find(d => d.key === dimension)?.values ?? [];
  const typed = value.trim().replace(/\s+/g, ' ').toLowerCase();
  const baru = !!data && !!typed && !values.some(v => v.name.toLowerCase() === typed);
  return (
    <>
      <input list={id} value={value} disabled={disabled} maxLength={150} placeholder={placeholder} aria-label={ariaLabel ?? DIMENSION_LABEL[dimension]}
        onChange={e => onChange(e.target.value)} className={className} autoComplete="off" title={baru ? `New ${DIMENSION_LABEL[dimension].toLowerCase()}: it is added to the list when you save` : undefined} />
      <datalist id={id}>{values.filter(v => v.is_active).map(v => <option key={v.name} value={v.name} />)}</datalist>
      {baru && !disabled && <span className="mt-1 block text-[11px] text-amber-700">New {DIMENSION_LABEL[dimension].toLowerCase()}. Added to the list when you save.</span>}
    </>
  );
}

export default function DimensionFields({ clientId, value, onChange, disabled, keys = ['branch', 'department', 'project', 'cost_center'], inputClassName, labelClassName = 'text-[11px] text-neutral-500', placeholder }: {
  clientId: string | null; value: Dimensions; onChange: (v: Dimensions) => void; disabled?: boolean; keys?: DimensionKey[];
  inputClassName?: string; labelClassName?: string; placeholder?: string;
}) {
  return (
    <>
      {keys.map(k => (
        <label key={k} className="block min-w-0">
          <span className={labelClassName}>{DIMENSION_LABEL[k]}</span>
          <DimensionInput clientId={clientId} dimension={k} value={value[k]} onChange={v => onChange({ ...value, [k]: v })} disabled={disabled} className={inputClassName} placeholder={placeholder} />
        </label>
      ))}
    </>
  );
}
