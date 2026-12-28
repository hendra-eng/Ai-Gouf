'use client';

// Nilai persediaan per akun per bulan, langsung dari jurnal. Selalu ada, juga sebelum klien punya daftar barang.
// Backend: modules/assets_and_equity/stock_import_v1.py (/stock-list/accounts).

import React from 'react';
import Link from 'next/link';
import { fetchInventoryAccounts, INVENTORY_EVENT, useInvData, type InventoryAccounts as Data } from '@/lib/inventoryStore';
import { fmtDate, rupiah } from '@/lib/receivablesPayablesStore';
import { kodeAkun, useKodeAkun } from '@/lib/accountCode';
import { glLink } from '@/components/control/RegisterCheckCard';
import { listenLedgerChanged } from '@/lib/ledgerSync';
import { faRow, faTableCls, FaCard, tableHeadRow, tdCls, thCls } from './InvTable';

const BULAN = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

export default function InventoryAccounts({ clientId, asOf }: { clientId: string; asOf: string }) {
  useKodeAkun();
  React.useEffect(() => listenLedgerChanged(() => window.dispatchEvent(new Event(INVENTORY_EVENT))), []);
  const { data: d } = useInvData<Data | null>(`inv-accounts:${clientId}:${asOf}`, s => fetchInventoryAccounts(clientId, asOf, s), null);
  if (!d || !d.accounts.length) return null;
  const jumlah = (i: number) => d.accounts.reduce((n, a) => n + a.months[i], 0);
  return (
    <FaCard title="Inventory value by account"
      subtitle={d.has_items ? `From the journals, at the end of each month. Quantities per item are recorded from ${fmtDate(d.first_items ?? d.as_of)}.` : 'From the journals, at the end of each month. Quantities per item appear after a stock list is uploaded.'}>
      <div className="overflow-x-auto scrollbar-thin">
        <table className={faTableCls} style={{ minWidth: 320 + (d.months.length + 1) * 118 }}>
          <thead><tr className={tableHeadRow}><th className={`${thCls} sticky left-0 z-10 bg-inherit`}>Account</th><th className={`${thCls} text-right`}>Opening</th>
            {d.months.map(m => <th key={m} className={`${thCls} text-right`}>{BULAN[Number(m.slice(5, 7)) - 1]}</th>)}</tr></thead>
          <tbody>
            {d.accounts.map(a => (
              <tr key={a.code} className={faRow}>
                <td className={`${tdCls} sticky left-0 z-10 max-w-[260px] bg-white`}><Link href={glLink(a.code, d.as_of)} className="font-medium text-blue-700 hover:underline">{kodeAkun(a.code)}</Link><span className="block truncate" title={a.name}>{a.name}</span></td>
                <td className={`${tdCls} whitespace-nowrap text-right tabular-nums`}>{rupiah(a.opening)}</td>
                {a.months.map((v, i) => <td key={d.months[i]} className={`${tdCls} whitespace-nowrap text-right tabular-nums`}>{rupiah(v)}</td>)}
              </tr>
            ))}
            <tr className="border-t border-neutral-800 font-semibold">
              <td className={`${tdCls} sticky left-0 z-10 bg-white`}>Total</td><td className={`${tdCls} whitespace-nowrap text-right tabular-nums`}>{rupiah(d.accounts.reduce((n, a) => n + a.opening, 0))}</td>
              {d.months.map((m, i) => <td key={m} className={`${tdCls} whitespace-nowrap text-right tabular-nums`}>{rupiah(jumlah(i))}</td>)}
            </tr>
          </tbody>
        </table>
      </div>
    </FaCard>
  );
}
