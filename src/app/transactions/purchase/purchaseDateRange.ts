'use client';

// Rentang tanggal Purchase = rentang modul 'purchase' di lib/txDateRange.
import { useTxDateRange, type TxDateRange } from '@/lib/txDateRange';

export type PurchaseDateRange = TxDateRange;

export function usePurchaseDateRange(): [PurchaseDateRange] {
  return [useTxDateRange('purchase')];
}

/** Tanggal 'YYYY-MM-DD' (atau diawali itu) berada dalam rentang, inklusif. */
export function inPurchaseDateRange(date: string | null | undefined, r: PurchaseDateRange): boolean {
  const d = (date || '').slice(0, 10);
  if (!d) return true; // tanpa tanggal: jangan disembunyikan diam-diam
  if (r.from && d < r.from) return false;
  if (r.to && d > r.to) return false;
  return true;
}

