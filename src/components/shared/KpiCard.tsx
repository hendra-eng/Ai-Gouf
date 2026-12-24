'use client';

import React, { useMemo } from 'react';
import Icon from '@/components/ui/AppIcon';
import { formatIDR } from '@/lib/transactionData';
import SimpleKpiCard, { KpiDelta } from './SimpleKpiCard';

interface KpiCardProps {
  title?: string;
  /** Alias for `title`. */
  label?: string;
  /** Number = rupiah, ditulis lengkap; string dipakai apa adanya. */
  value: number | string;
  /** Persentase perubahan, atau teks siap pakai. */
  change?: number | string;
  changeLabel?: string;
  /** Baris kecil di bawah angka. */
  subLabel?: string;
  /** Tampilkan `change` sebagai teks abu-abu tanpa panah. */
  changeNeutral?: boolean;
  /** Angka merah. */
  alert?: boolean;
  /** Nama ikon heroicons (mis. "UsersIcon"). */
  icon?: string;
}

/** Kartu KPI dengan nama ikon heroicons; tampilannya memakai kartu standar aplikasi (sama dengan AR/AP). */
export default function KpiCard({ title, label, value, change, changeLabel = 'vs prev period', subLabel, changeNeutral, alert, icon }: KpiCardProps) {
  const Ikon = useMemo(() => {
    if (!icon) return undefined;
    return function KpiIcon({ size }: { size?: number }) { return <Icon name={icon} size={size} />; };
  }, [icon]);
  const perubahan = typeof change === 'number' && !changeNeutral
    ? <KpiDelta value={change} suffix={changeLabel} />
    : change !== undefined ? <span>{typeof change === 'number' ? `${change.toFixed(1)}%` : change}</span> : null;
  return (
    <SimpleKpiCard
      label={title ?? label ?? ''} value={typeof value === 'number' ? formatIDR(value) : value} icon={Ikon} danger={alert || undefined}
      note={<>{perubahan}{perubahan && subLabel ? ' · ' : ''}{subLabel}</>}
    />
  );
}
