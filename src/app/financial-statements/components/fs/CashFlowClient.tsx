'use client';

import React, { useEffect, useState } from 'react';
import { Segmented } from './bs/BsMono';
import { useActiveClient } from '@/lib/activeClient';
import { useAuth } from '@/lib/auth';
import FsShell, { LoadingBlock, NoClient } from './FsShell';
import CashFlowView from './cf/CashFlowView';
import type { Method } from './cf/cfData';

// Task Plan 19 -- Cash Flow Statement dari GL + mapping COA, dengan 2
// tampilan (pilihan di kanan judul): metode langsung & tidak langsung. Kategori
// tiap akun neraca (Operating / Non-cash / Investing / Financing / Cash) dari
// mapping per klien. Semua angka dari /cash-flow/series.

const VIEWS = [
  ['direct', 'Direct method', 'Where cash came in, where it went out, and how much is left.'],
  ['indirect', 'Indirect method', 'How net profit turned into cash, and how much cash is left.'],
] as const;
const OPTS = VIEWS.map(v => [v[0], v[1]] as const);

const STORAGE_KEY = 'fs.cashFlow.view';

export default function CashFlowClient() {
  const { activeClientId, hydrated } = useActiveClient();
  const { user } = useAuth();
  const [view, setView] = useState<Method>('direct');

  // Tampilan terakhir diingat per browser (kenyamanan saja).
  useEffect(() => {
    try {
      const v = localStorage.getItem(STORAGE_KEY) as Method | null;
      if (v && VIEWS.some(x => x[0] === v)) setView(v);
    } catch { /* storage diblokir */ }
  }, []);
  const choose = (v: Method) => {
    setView(v);
    try { localStorage.setItem(STORAGE_KEY, v); } catch { /* storage diblokir */ }
  };

  const cur = VIEWS.find(v => v[0] === view)!;

  return (
    <FsShell
      title="Cash Flow"
      subtitle={cur[2]}
      actions={<Segmented value={view} onChange={choose} options={OPTS} />}
    >
      {!hydrated ? <LoadingBlock /> : !activeClientId ? <NoClient /> : (
        <CashFlowView key={activeClientId} clientId={activeClientId} method={view} printedBy={user?.nama || user?.username} />
      )}
    </FsShell>
  );
}