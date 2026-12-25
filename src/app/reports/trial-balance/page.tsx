import { redirect } from 'next/navigation';

// Trial Balance pindah ke Financial Statements. Tautan dan bookmark lama tetap berfungsi, termasuk periodenya.
export default async function OldTrialBalancePage({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const p = new URLSearchParams();
  Object.entries(await searchParams).forEach(([k, v]) => { if (typeof v === 'string') p.set(k, v); });
  redirect(`/financial-statements/trial-balance${p.size ? `?${p}` : ''}`);
}
