'use client';

import React, { useEffect, useState } from 'react';
import { useActiveClient } from '@/lib/activeClient';
import { useAuth } from '@/lib/auth';
import FsShell, { LoadingBlock, NoClient } from './FsShell';
import BsDefaultView from './bs/BsDefaultView';
import BsTrendView from './bs/BsTrendView';
import BsComparisonView from './bs/BsComparisonView';
import BsAssetsLiabView from './bs/BsAssetsLiabView';
import { salesFont } from '@/app/transactions/sales/components/salesFont';
import { Segmented } from './bs/BsMono';

// Statement of Financial Position dari GL + mapping COA, dengan 4 tampilan
// (pilihan di kanan judul): default, trend bulanan, comparison kuartalan, dan
// assets vs liabilities. Semua angka dari /balance-sheet/series.

type View = 'default' | 'trend' | 'comparison' | 'assets_liabilities';

const VIEWS = [
  ['default', 'Overview'],
  ['trend', 'Monthly'],
  ['comparison', 'Quarterly'],
  ['assets_liabilities', 'Assets vs liabilities'],
] as const;

const STORAGE_KEY = 'fs.balanceSheet.view';

export default function BalanceSheetClient() {
  const { activeClientId, hydrated } = useActiveClient();
  const { user } = useAuth();
  const [view, setView] = useState<View>('default');

  // Tampilan terakhir diingat per browser (kenyamanan saja).
  useEffect(() => {
    try {
      const v = localStorage.getItem(STORAGE_KEY) as View | null;
      if (v && VIEWS.some(x => x[0] === v)) setView(v);
    } catch { /* storage diblokir */ }
  }, []);
  const choose = (v: View) => {
    setView(v);
    try { localStorage.setItem(STORAGE_KEY, v); } catch { /* storage diblokir */ }
  };

  const props = { clientId: activeClientId ?? '', printedBy: user?.nama || user?.username };

  return (
    <FsShell
      title="Balance Sheet"
      subtitle="What the company owns, what it owes, and what belongs to the owners."
      actions={<Segmented value={view} onChange={choose} options={VIEWS} />}
    >
      {!hydrated ? <LoadingBlock /> : !activeClientId ? <NoClient /> : (
        <div className={salesFont.className}>
          {view === 'default' && <BsDefaultView key={activeClientId} {...props} />}
          {view === 'trend' && <BsTrendView key={activeClientId} {...props} />}
          {view === 'comparison' && <BsComparisonView key={activeClientId} {...props} />}
          {view === 'assets_liabilities' && <BsAssetsLiabView key={activeClientId} {...props} />}
        </div>
      )}
    </FsShell>
  );
}
