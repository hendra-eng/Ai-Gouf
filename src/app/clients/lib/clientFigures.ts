'use client';

// Angka keuangan dan skor kesehatan tiap klien dari buku besar (GET .../client-figures). Diambil bertahap, 4 sekaligus.
// Skor -1 = belum bisa dihitung; tidak ada nilai bawaan.

import { useEffect, useMemo, useState } from 'react';
import type { Client } from '@/lib/clientsMockData';
import { useLedgerVersion } from '@/lib/ledgerSync';
import { fmtDate, rupiah } from '@/lib/receivablesPayablesStore';
import { createV1Api } from '@/lib/v1Api';

interface Figures {
  has_data: boolean; as_of?: string; revenue?: number; net_profit?: number; cash?: number; ar?: number; ap?: number; gross_margin?: number;
  revenue_change?: number | null; trend?: number[];
  scores?: { liquidity: number | null; profitability: number | null; cash_flow: number | null; solvency: number | null; overall: number | null };
}
const api = createV1Api('/api/v1/reports/financial-statements', 'gouf-fs-changed');

/** Kalimat penilaian dari skor yang ada. */
export function penilaian(f: Figures): string {
  const s = f.scores!;
  const lemah = ([['paying short-term debts', s.liquidity], ['profit margin', s.profitability], ['cash reserves', s.cash_flow], ['debt compared with equity', s.solvency]] as [string, number | null][]).filter(([, v]) => v !== null && v < 40).map(([n]) => n);
  const laba = f.net_profit! >= 0 ? `a profit of ${rupiah(f.net_profit)}` : `a loss of ${rupiah(Math.abs(f.net_profit!))}`;
  return `Revenue this year is ${rupiah(f.revenue)} with ${laba}, and ${rupiah(f.cash)} in cash and bank as of ${fmtDate(f.as_of)}. ${lemah.length ? `Weak points: ${lemah.join(', ')}.` : 'No ratio is in the weak range.'}`;
}

export function useClientsWithFigures(clients: Client[]): { clients: Client[]; loading: boolean } {
  const [angka, setAngka] = useState<Record<string, Figures | null>>({});
  const [sisa, setSisa] = useState(0);
  const versi = useLedgerVersion();
  const ids = clients.map(c => c.id).join(',');
  useEffect(() => {
    const daftar = ids ? ids.split(',') : [];
    const ctl = new AbortController();
    setSisa(daftar.length);
    let i = 0;
    const pekerja = async () => {
      while (i < daftar.length && !ctl.signal.aborted) {
        const id = daftar[i++];
        const f = await api.get<Figures>('/client-figures', { management_client_id: id }, ctl.signal).catch(() => null);
        if (ctl.signal.aborted) return;
        setAngka(a => ({ ...a, [id]: f })); setSisa(n => n - 1);
      }
    };
    for (let n = 0; n < 4; n++) void pekerja();
    return () => ctl.abort();
  }, [ids, versi]);
  const hasil = useMemo(() => clients.map((c): Client => {
    const f = angka[c.id];
    if (!f) return c;
    if (!f.has_data) return { ...c, accountingStatus: 'No journals this year', aiInsight: 'No journal has been posted this year, so there is nothing to assess yet.' } as unknown as Client;
    const s = f.scores!; const skor = (v: number | null) => v ?? -1;
    return {
      ...c, accountingStatus: `Posted to ${fmtDate(f.as_of)}`, aiInsight: penilaian(f),
      financials: { revenue: f.revenue!, netProfit: f.net_profit!, cash: f.cash!, ar: f.ar!, ap: f.ap!, grossMargin: f.gross_margin!, revenueGrowth: f.revenue_change ?? 0, trendData: f.trend! },
      healthScore: { overall: skor(s.overall), liquidity: skor(s.liquidity), profitability: skor(s.profitability), cashFlow: skor(s.cash_flow), solvency: skor(s.solvency), compliance: -1 },
    } as unknown as Client;
  }), [clients, angka]);
  return { clients: hasil, loading: sisa > 0 };
}
