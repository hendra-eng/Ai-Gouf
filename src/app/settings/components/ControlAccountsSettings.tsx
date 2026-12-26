'use client';

// Settings > Control Accounts: akun Trial Balance yang totalnya harus sama dengan halaman AR, AP, Fixed Assets, dan Inventory.
// Satu akun hanya untuk satu halaman. Sebelum disimpan pertama kali, isinya usulan aplikasi. Backend: control_v1.py.

import React, { useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { toast } from 'sonner';
import { AlertTriangle, CheckCircle2, Loader2, Plus, Save, Scale, X } from 'lucide-react';
import ZafebSelect from '@/components/shared/ZafebSelect';
import { useActiveClient } from '@/lib/activeClient';
import { useAuth } from '@/lib/auth';
import { kodeAkun, useKodeAkun } from '@/lib/accountCode';
import { LEVEL_POST, roleLevel, rupiah, useArApData } from '@/lib/receivablesPayablesStore';
import { fetchControlAccounts, saveControlAccounts, type ControlAccounts, type ControlRole } from '@/lib/controlStore';

const BAGIAN: { role: ControlRole; label: string; hint: string; klas: 'ASSET' | 'LIABILITY' }[] = [
  { role: 'ar', label: 'Accounts Receivable', hint: 'Amounts customers still owe. Leave out loans to shareholders or employees.', klas: 'ASSET' },
  { role: 'ap', label: 'Accounts Payable', hint: 'Amounts still owed to vendors. Leave out taxes, salaries, and dividends.', klas: 'LIABILITY' },
  { role: 'fa_cost', label: 'Fixed Assets, cost', hint: 'Purchase cost of equipment, vehicles, and buildings.', klas: 'ASSET' },
  { role: 'fa_accum', label: 'Fixed Assets, accumulated depreciation', hint: 'Depreciation recorded so far.', klas: 'ASSET' },
  { role: 'inventory', label: 'Inventory', hint: 'Value of goods in stock. Leave empty if the company keeps no stock.', klas: 'ASSET' },
];
const tgl = new Intl.DateTimeFormat('en-GB', { day: '2-digit', month: 'short', year: 'numeric' });

export default function ControlAccountsSettings() {
  useKodeAkun();
  const { activeClientId } = useActiveClient();
  const { user } = useAuth();
  const { data, loading, error } = useArApData<ControlAccounts | null>(activeClientId ? `ctl:${activeClientId}` : null, s => fetchControlAccounts(String(activeClientId), s), null);
  const [form, setForm] = useState<Record<string, ControlRole>>({});
  const [saving, setSaving] = useState(false);
  const awal = useMemo(() => Object.fromEntries((data?.accounts ?? []).filter(a => a.role).map(a => [a.account_code, a.role!])), [data]);
  useEffect(() => { setForm(awal); }, [awal]);
  const boleh = roleLevel(user?.role) >= LEVEL_POST;
  const berubah = JSON.stringify(Object.entries(form).sort()) !== JSON.stringify(Object.entries(awal).sort());

  if (error && !data) return <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>;
  if (!data) return <div className="space-y-4">{[0, 1, 2].map(i => <div key={i} className="h-28 animate-pulse rounded-lg bg-neutral-100" />)}</div>;

  const simpan = async () => {
    setSaving(true);
    try {
      await saveControlAccounts(String(activeClientId), form);
      toast.success('Control accounts saved');
    } catch (e) {
      toast.error('Not saved', { description: (e as Error).message });
    } finally { setSaving(false); }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-center gap-3">
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-neutral-100 text-neutral-700 ring-1 ring-neutral-300"><Scale size={18} /></span>
          <div>
            <h2 data-zafeb-type="card-title" className="text-base font-bold text-neutral-900">Control accounts</h2>
            <p className="text-xs text-neutral-500">The total of these accounts in the Trial Balance must be the same as the total on each page.</p>
          </div>
        </div>
        <button type="button" onClick={simpan} disabled={!boleh || saving || loading || (!berubah && !!data.confirmed)}
          className="flex h-9 items-center gap-1.5 self-start rounded-lg border border-neutral-800 bg-neutral-800 px-4 text-sm font-semibold text-white shadow-sm hover:bg-neutral-700 disabled:opacity-50 sm:self-auto">
          {saving ? <Loader2 size={14} className="animate-spin" /> : <Save size={14} />} {data.confirmed || berubah ? 'Save' : 'Confirm and save'}
        </button>
      </div>

      {!data.confirmed ? (
        <div className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
          <AlertTriangle size={16} className="mt-0.5 shrink-0" />
          <span>These accounts were suggested from your Chart of Accounts. Remove the ones that do not belong, add any that are missing, then save.</span>
        </div>
      ) : (
        <p className="flex items-center gap-1.5 text-xs text-neutral-500"><CheckCircle2 size={14} className="text-emerald-600" /> Checked{data.confirmed.by ? ` by ${data.confirmed.by}` : ''} on {tgl.format(new Date(data.confirmed.at))}.{berubah && <b className="font-semibold text-amber-700"> You have unsaved changes.</b>}</p>
      )}
      {!boleh && <p className="text-xs text-neutral-500">Only a Manager or Partner can change these accounts.</p>}

      {BAGIAN.map(b => {
        const isi = data.accounts.filter(a => form[a.account_code] === b.role);
        const sisa = data.accounts.filter(a => a.account_classification === b.klas && !form[a.account_code]);
        const jumlah = isi.reduce((n, a) => n + (a.balance ?? 0), 0) * (b.role === 'fa_accum' ? -1 : 1);
        return (
          <section key={b.role} className="relative rounded-lg border border-neutral-400 bg-white shadow-sm panel-top-line">
            <header className="flex flex-wrap items-start justify-between gap-3 rounded-t-lg border-b border-neutral-300 bg-neutral-50 px-5 py-3.5">
              <div className="min-w-0"><h3 data-zafeb-type="card-title" className="text-sm font-semibold text-neutral-900">{b.label}</h3><p className="mt-0.5 text-xs text-neutral-500">{b.hint}</p></div>
              <p className="text-right text-xs text-neutral-500">Balance today<span className="block text-sm font-semibold tabular-nums text-neutral-900">{rupiah(jumlah)}</span></p>
            </header>
            <ul className="divide-y divide-neutral-200 text-xs">
              {isi.length === 0 && <li className="px-5 py-3 text-neutral-500">No account chosen.</li>}
              {isi.map(a => (
                <li key={a.account_code} className="flex items-center justify-between gap-3 px-5 py-2.5">
                  <span className="min-w-0"><span className="mr-2 text-neutral-500">{kodeAkun(a.account_code)}</span><span className="font-medium text-neutral-900">{a.account_name}</span></span>
                  <span className="flex shrink-0 items-center gap-3 tabular-nums">{rupiah((a.balance ?? 0) * (b.role === 'fa_accum' ? -1 : 1))}
                    <button type="button" disabled={!boleh} onClick={() => setForm(f => { const n = { ...f }; delete n[a.account_code]; return n; })} aria-label={`Remove ${a.account_name}`} className="rounded p-1 text-neutral-500 hover:bg-neutral-100 hover:text-neutral-900 disabled:opacity-40"><X size={14} /></button></span>
                </li>
              ))}
              {boleh && (
                <li className="flex items-center gap-2 px-5 py-3">
                  <Plus size={14} className="shrink-0 text-neutral-500" />
                  <ZafebSelect aria-label={`Add an account to ${b.label}`} value="" onChange={e => { const k = e.target.value; if (k) setForm(f => ({ ...f, [k]: b.role })); }}
                    className="w-full max-w-md rounded-lg border border-neutral-300 bg-white px-2.5 py-1.5 text-xs text-neutral-900 focus:border-neutral-700 focus:outline-none">
                    <option value="">Add an account</option>
                    {sisa.map(a => <option key={a.account_code} value={a.account_code}>{kodeAkun(a.account_code)} {a.account_name}</option>)}
                  </ZafebSelect>
                </li>
              )}
            </ul>
          </section>
        );
      })}
      <p className="text-xs text-neutral-500">An account is missing? Add it in <Link href="/coa" className="font-semibold text-neutral-900 underline underline-offset-2">Chart of Accounts</Link>. Changing this page never changes journals or balances.</p>
    </div>
  );
}
