'use client';

import React from 'react';
import SimpleKpiCard, { kpiNote } from '@/components/shared/SimpleKpiCard';

// Kartu KPI halaman Posted -- salinan persis PostedKpiTile di Sales > Posted
// (garis aksen hitam tipis di atas, ikon netral, bar proporsi netral).
export default function JePostedKpiTile({ label, value, sub, pct, pctLabel, icon: Icon }: {
  label: string;
  value: string;
  sub?: string;
  pct: number;
  pctLabel: string;
  icon: React.ElementType;
}) {
  return <SimpleKpiCard label={label} value={value} icon={Icon} note={kpiNote(sub, pct, pctLabel)} />;
}