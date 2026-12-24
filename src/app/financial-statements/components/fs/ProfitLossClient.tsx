'use client';

import React, { useEffect, useState } from 'react';
import { useActiveClient } from '@/lib/activeClient';
import { useAuth } from '@/lib/auth';
import FsShell, { LoadingBlock, NoClient } from './FsShell';
import PlDefaultView from './pl/PlDefaultView';
import PlTrendView from './pl/PlTrendView';
import PlComparisonView from './pl/PlComparisonView';
import PlGrossNetView from './pl/PlGrossNetView';
import { SegmentFilter } from './pl/PlUi';
import { Segmented } from './bs/BsMono';
import type { Segment } from './pl/plData';

// Task Plan 17 -- Profit & Loss dari posted GL + mapping COA, dengan 4
// tampilan (pilihan di kanan judul): default bulanan, trend 12 bulan, comparison
// kuartalan, dan gross profit vs net profit. Semua angka dari /profit-loss/series.
// Filter segment berlaku untuk semua tampilan.

type View = 'default' | 'trend' | 'comparison' | 'gross_net';

const VIEWS = [
  ['default', 'Overview'],
  ['trend', 'Monthly'],
  ['comparison', 'Quarterly'],
  ['gross_net', 'Gross vs net'],
] as const;

const STORAGE_KEY = 'fs.profitLoss.view';

export default function ProfitLossClient() {
  const { activeClientId, hydrated } = useActiveClient();
  const { user } = useAuth();
  const [view, setView] = useState<View>('default');
  const [segment, setSegment] = useState<Segment | null>(null);

  // Tampilan terakhir diingat per browser (kenyamanan saja).
  useEffect(() => {
    try {
      const v = localStorage.getItem(STORAGE_KEY) as View | null;
      if (v && VIEWS.some(x => x[0] === v)) setView(v);
    } catch { /* storage diblokir */ }
  }, []);
  useEffect(() => { setSegment(null); }, [activeClientId]);
  const choose = (v: View) => {
    setView(v);
    try { localStorage.setItem(STORAGE_KEY, v); } catch { /* storage diblokir */ }
  };

  const clientId = activeClientId ?? '';
  const props = {
    clientId,
    segment,
    printedBy: user?.nama || user?.username,
    filters: <SegmentFilter key={clientId} clientId={clientId} value={segment} onChange={setSegment} />,
    onSegmentChange: setSegment,
  };

  return (
    <FsShell
      title="Profit & Loss"
      subtitle="What the company earned, what it spent, and what was left."
      actions={<Segmented value={view} onChange={choose} options={VIEWS} />}
    >
      {!hydrated ? <LoadingBlock /> : !activeClientId ? <NoClient /> : (
        <>
          {view === 'default' && <PlDefaultView key={activeClientId} {...props} />}
          {view === 'trend' && <PlTrendView key={activeClientId} {...props} />}
          {view === 'comparison' && <PlComparisonView key={activeClientId} {...props} />}
          {view === 'gross_net' && <PlGrossNetView key={activeClientId} {...props} />}
        </>
      )}
    </FsShell>
  );
}