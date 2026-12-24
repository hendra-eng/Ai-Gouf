'use client';

// [BARU] Sumber data BERSAMA untuk halaman Assets, Liabilities, Equity
// (dan nanti Financial Analytics) -- pola & sumber backend-nya SAMA PERSIS
// dengan yang sudah dipakai halaman Balance Sheet
// (src/app/financial-statements/lib/useBalanceSheetData.ts):
//   - GET/POST /api/client/{id}/laporan-bulanan/{tahun} -> trial_balance_bulanan
//     (saldo tiap akun ASET/LIABILITAS/EKUITAS per bulan, kumulatif) +
//     laba_rugi_bulanan.laba_bersih_ytd
//   - GET /api/client/{id}/coa -> "sub_kategori" per akun, dipakai untuk
//     kelompokkan akun (Cash & Bank, Fixed Assets, Tax Payable, dst).
//
// Dibuat sebagai modul TERPISAH (bukan mengubah useBalanceSheetData.ts yang
// sudah jalan) supaya Assets/Liabilities/Equity bisa pakai fetch+klasifikasi
// yang sama tanpa risiko mengubah perilaku halaman Balance Sheet yang sudah
// tersambung duluan.
//
// Sama seperti Balance Sheet: kalau client belum aktif / belum ada jurnal
// tahun ini / fetch gagal, pemanggil (hook per halaman) yang memutuskan
// fallback ke data contoh -- modul ini cukup mengembalikan `null`.

import { useEffect, useRef, useState } from 'react';
import { useActiveClient } from '@/lib/activeClient';
import { useLedgerVersion } from '@/lib/ledgerSync';
import { ambilLaporanBulanan, generateLaporanBulanan } from '@/app/zafeb-ai/lib/api';

export interface AkunNeraca {
  noAkun: string;
  namaAkun: string;
  subKategori: string | null;
  perBulan: number[];
  /** Teks baku hasil mapping COA dari backend (ringkasan_core.py). */
  kataKunci?: string | null;
}

export interface NeracaAccounts {
  tahun: number;
  lastIdx: number; // index bulan terakhir yang sudah ada datanya (0 = Jan)
  aset: AkunNeraca[];
  liabilitas: AkunNeraca[];
  ekuitas: AkunNeraca[];
  labaBersihYtd: number[];
  /** Aset vs liabilitas + ekuitas di bulan terakhir, dari buku besar. */
  validasi: { aset: number; liabilitas: number; ekuitas: number; selisih: number; seimbang: boolean };
}

export const NAMA_BULAN = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

export function teksAkun(a: AkunNeraca): string {
  // Kalau backend mengirim teks baku, pakai itu saja: penggolongan mengikuti mapping, bukan nama akun klien.
  return (a.kataKunci || `${a.subKategori || ''} ${a.namaAkun || ''}`).toLowerCase();
}

export function bulatkanJuta(v: number | null | undefined): number {
  return Math.round(((v || 0) / 1_000_000) * 100) / 100;
}

function hitungAccounts(hasil: any, tahun: number): NeracaAccounts | null {
  if (!hasil?.trial_balance_bulanan) return null;

  const { trial_balance_bulanan, laba_rugi_bulanan } = hasil;
  const labaBersihYtd: number[] = laba_rugi_bulanan?.laba_bersih_ytd || [];

  let lastIdx = -1;
  const aset: AkunNeraca[] = [];
  const liabilitas: AkunNeraca[] = [];
  const ekuitas: AkunNeraca[] = [];

  for (const [noAkun, infoRaw] of Object.entries<any>(trial_balance_bulanan)) {
    const subKategori: string | null = infoRaw.sub_kategori || null;
    const perBulan: number[] = infoRaw.per_bulan || [];
    const namaAkun: string = infoRaw.nama_akun || noAkun;
    const entri: AkunNeraca = { noAkun, namaAkun, subKategori, perBulan, kataKunci: infoRaw.kata_kunci || null };
    if (infoRaw.kategori === 'ASET') aset.push(entri);
    else if (infoRaw.kategori === 'LIABILITAS') liabilitas.push(entri);
    else if (infoRaw.kategori === 'EKUITAS') ekuitas.push(entri);
    for (let i = 0; i < 12; i++) {
      if (Math.abs(perBulan[i] || 0) > 0.01) lastIdx = Math.max(lastIdx, i);
    }
  }
  for (let i = 0; i < 12; i++) {
    if (Math.abs(labaBersihYtd[i] || 0) > 0.01) lastIdx = Math.max(lastIdx, i);
  }
  if (lastIdx === -1) return null; // belum ada jurnal sama sekali tahun ini

  const bs = hasil.balance_sheet_bulanan || {};
  const total = (k: string): number => bs[k]?.[lastIdx] || 0;
  const selisih = total('total_aset') - total('total_liabilitas') - total('total_ekuitas');
  const validasi = {
    aset: total('total_aset'), liabilitas: total('total_liabilitas'), ekuitas: total('total_ekuitas'),
    selisih, seimbang: Math.abs(selisih) < 1,
  };

  return { tahun, lastIdx, aset, liabilitas, ekuitas, labaBersihYtd, validasi };
}

export interface UseNeracaAccountsResult {
  loading: boolean;
  isSampleData: boolean;
  companyName: string | null;
  data: NeracaAccounts | null;
}

/** Hook fetch mentah -- dipakai oleh useAssetsData/useLiabilitiesData/useEquityData. */
export function useNeracaAccounts(): UseNeracaAccountsResult {
  const { activeClientId, activeClientName, hydrated } = useActiveClient();
  // [FIX flash-ke-0] Default true -- lihat penjelasan di useProfitLossData.ts.
  // Hook ini dipakai bersama oleh useAssetsData/useLiabilitiesData/
  // useEquityData, jadi perbaikan di sini otomatis berlaku utk 3 halaman itu.
  const [loading, setLoading] = useState(true);
  const [computed, setComputed] = useState<NeracaAccounts | null>(null);
  const requestIdRef = useRef(0);
  const ledgerVersion = useLedgerVersion();

  useEffect(() => {
    if (!hydrated) return;
    if (!activeClientId) {
      setComputed(null);
      setLoading(false);
      return;
    }
    const requestId = ++requestIdRef.current;
    setLoading(true);
    const tahun = new Date().getFullYear();

    (async () => {
      try {
        const [laporanRes] = await Promise.all([
          ambilLaporanBulanan(activeClientId, tahun).catch(() => generateLaporanBulanan(activeClientId, tahun)),
        ]);
        if (requestIdRef.current !== requestId) return;
        const hasil = (laporanRes as any)?.hasil;
        setComputed(hitungAccounts(hasil, tahun));
      } catch {
        if (requestIdRef.current !== requestId) return;
        setComputed(null);
      } finally {
        if (requestIdRef.current === requestId) setLoading(false);
      }
    })();
  }, [hydrated, activeClientId, ledgerVersion]);

  return { loading, isSampleData: !computed, companyName: activeClientName, data: computed };
}
