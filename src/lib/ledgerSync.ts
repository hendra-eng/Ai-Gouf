'use client';

// Satu tempat untuk "buku besar berubah, muat ulang laporan".
//
// Tiap modul transaksi sudah memancarkan event sendiri setelah menyimpan / posting. Halaman laporan dan
// Overview cukup memakai `useLedgerVersion()` (angka naik = ambil data lagi) atau, untuk data react-query,
// <LedgerQuerySync /> di AppLayout. Perubahan dari tab atau pengguna lain tertangkap saat tab dibuka lagi.

import { useEffect, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';

export const LEDGER_EVENTS = [
  'gouf-journal-entry-changed', 'gouf-sales-changed', 'gouf-purchase-changed', 'gouf-bank-cash-changed',
  'gouf-fixed-assets-changed', 'gouf-inventory-changed', 'gouf-other-transaction-changed', 'gouf-arap-changed',
  'gouf-fx-bank-changed', 'gouf-fx-revaluation-changed', 'gouf-tax-changed', 'gouf-coa-changed', 'gouf-client-data-changed', 'gouf-control-changed',
] as const;

const JEDA_MS = 400;          // simpan massal memancarkan banyak event berturut-turut -> cukup sekali muat
const BASI_MS = 60 * 1000;    // kembali ke tab setelah selama ini -> muat ulang

/** Panggil `fn` saat buku besar mungkin berubah. Return: fungsi berhenti mendengarkan. */
export function listenLedgerChanged(fn: () => void): () => void {
  if (typeof window === 'undefined') return () => {};
  let timer: ReturnType<typeof setTimeout> | undefined;
  let hiddenAt = 0;
  const jadwalkan = () => { clearTimeout(timer); timer = setTimeout(fn, JEDA_MS); };
  const tampak = () => {
    if (document.visibilityState === 'hidden') hiddenAt = Date.now();
    else if (hiddenAt && Date.now() - hiddenAt >= BASI_MS) jadwalkan();
  };
  LEDGER_EVENTS.forEach(e => window.addEventListener(e, jadwalkan));
  document.addEventListener('visibilitychange', tampak);
  return () => {
    clearTimeout(timer);
    LEDGER_EVENTS.forEach(e => window.removeEventListener(e, jadwalkan));
    document.removeEventListener('visibilitychange', tampak);
  };
}

/** Angka yang naik tiap buku besar berubah -- taruh di dependency effect yang mengambil data. */
export function useLedgerVersion(): number {
  const [v, setV] = useState(0);
  useEffect(() => listenLedgerChanged(() => setV(x => x + 1)), []);
  return v;
}

const KUNCI_LAPORAN = new Set(['fs', 'profit-loss', 'cash-flow']);

/** Tandai cache react-query milik laporan sebagai basi saat buku besar berubah. */
export function LedgerQuerySync() {
  const qc = useQueryClient();
  useEffect(() => listenLedgerChanged(() => {
    void qc.invalidateQueries({ predicate: q => KUNCI_LAPORAN.has(String(q.queryKey[0])) });
  }), [qc]);
  return null;
}
