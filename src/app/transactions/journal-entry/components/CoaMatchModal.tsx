'use client';

import ZafebSelect from '@/components/shared/ZafebSelect';
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { toast } from 'sonner';
import { X, AlertTriangle, CheckCircle, RefreshCw, ExternalLink, Loader2 } from 'lucide-react';
import { useActiveClient } from '@/lib/activeClient';
import { ACCOUNT_CLASSIFICATIONS, createCoaAccount, useClientCoa, type AccountClassification, type CoaAccount } from '@/lib/coaStore';
import { useAuth } from '@/lib/auth';
import {
  jeRoleLevel, getJeCoaCheck, applyJeCoaMapping, revertJeCoaMapping,
  type BackendJeSourceFile, type JeCoaCheckResult, type JeCoaUnmatchedAccount,
} from '@/lib/journalEntryStore';

// ============================================================
// Match Accounts (tahap 1 pencocokan file upload -> Chart of Accounts)
//
// Dibuka dari banner di tab Source Data. Menampilkan setiap kode akun di file yang tidak ada / nonaktif di COA
// company aktif, lalu user memilih akun COA tujuan per kode (saran otomatis dari kemiripan nama akun).
// "Apply" mengirim pemetaan ke backend (POST /source-files/{id}/coa-map): kode di baris staging diganti, semua
// baris divalidasi ulang, lalu baris yang sudah bersih bisa di-Create Journal. Kalau akunnya memang belum ada,
// buka halaman COA (tab baru), tambah akunnya, lalu klik "Re-check".
// ============================================================

const fmtIDR = (n: number) => 'Rp ' + (n || 0).toLocaleString('id-ID');

const samaNama = (a: string, b: string) => a.trim().toLowerCase().replace(/\s+/g, ' ') === b.trim().toLowerCase().replace(/\s+/g, ' ');
const pilihanAman = (u: JeCoaUnmatchedAccount) => {
  if (u.saved_mapping) return u.saved_mapping.acc_no;
  const persis = u.name ? u.suggestions.filter(s => samaNama(s.name, u.name)) : [];
  return persis.length === 1 ? persis[0].acc_no : '';
};
const kodeTampil = (a: CoaAccount) => (a.source_acc_no || a.acc_no).trim();
const NILAI_AWAL: Record<string, AccountClassification> = { '1': 'ASSET', '2': 'LIABILITY', '3': 'EQUITY', '4': 'REVENUE', '5': 'COST OF SALES', '6': 'EXPENSE' };
/** Akun yang nomornya paling dekat (angka depan sama) menjadi contoh kelompok untuk akun baru. */
function akunTerdekat(kode: string, accounts: CoaAccount[]): CoaAccount | null {
  const n = Number(kode.replace(/\D/g, ''));
  const calon = accounts.filter(a => kodeTampil(a)[0] === kode[0] && kodeTampil(a).replace(/\D/g, '').length === kode.replace(/\D/g, '').length);
  // Akun yang sudah punya kelompok laporan didahulukan, supaya akun baru ikut masuk kelompok itu.
  const berkelompok = calon.filter(a => a.standard_account_code);
  return (berkelompok.length ? berkelompok : calon).sort((a, b) => Math.abs(Number(kodeTampil(a).replace(/\D/g, '')) - n) - Math.abs(Number(kodeTampil(b).replace(/\D/g, '')) - n))[0] ?? null;
}
/** Kode ZAFEB berikutnya setelah akun contoh yang belum dipakai akun mana pun. */
function kodeZafebBaru(kode: string, contoh: CoaAccount | null, terpakai: Set<string>, lompat = 0): string {
  let no = contoh && /^\d+$/.test(contoh.acc_no) && contoh.acc_no !== kodeTampil(contoh) ? contoh.acc_no : kode;
  if (!/^\d+$/.test(no)) return no;
  for (let i = 0; terpakai.has(no) || i < lompat; ) {
    if (!terpakai.has(no)) i += 1;
    no = String(Number(no) + 1).padStart(no.length, '0');
  }
  return no;
}

export default function CoaMatchModal({
  file, onClose, onChanged,
}: {
  file: BackendJeSourceFile;
  onClose: () => void;
  /** Dipanggil setiap kali pemetaan / cek ulang selesai (supaya halaman induk memuat ulang datanya). */
  onChanged?: () => void;
}) {
  const { activeClientId } = useActiveClient();
  const { user } = useAuth();
  const { accounts: semuaAkun } = useClientCoa(activeClientId);
  const accounts = useMemo(() => semuaAkun.filter(a => a.is_active), [semuaAkun]);
  const bolehTambah = jeRoleLevel(user?.role) >= 3;

  const [check, setCheck] = useState<JeCoaCheckResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  // kode di file -> acc_no tujuan ('' = belum dipilih)
  const [choices, setChoices] = useState<Record<string, string>>({});

  const muat = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const hasil = await getJeCoaCheck(file.id);
      setCheck(hasil);
      // Isi awal: pilihan yang sudah dibuat, pemetaan tersimpan, atau akun yang namanya persis sama. Nama yang hanya mirip tidak dipilihkan.
      setChoices(prev => {
        const next: Record<string, string> = {};
        for (const u of hasil.unmatched) next[u.code] = prev[u.code] ?? pilihanAman(u);
        return next;
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to check accounts');
    } finally {
      setLoading(false);
    }
  }, [file.id]);

  useEffect(() => { muat(); }, [muat]);

  const sortedAccounts = useMemo(
    () => [...accounts].sort((a, b) => (a.source_acc_no || a.acc_no).localeCompare(b.source_acc_no || b.acc_no, undefined, { numeric: true })),
    [accounts],
  );

  const unmatched = check?.unmatched ?? [];
  const jumlahDipilih = unmatched.filter(u => choices[u.code]).length;

  const handleRecheck = async () => {
    setSaving(true);
    try {
      const hasil = await applyJeCoaMapping(file.id, []);
      onChanged?.();
      toast.success('Re-checked against the latest COA', {
        description: hasil.remaining_unmatched.length === 0
          ? `All accounts match. ${hasil.rows_valid} of ${hasil.rows_total} journal entries are valid.`
          : `${hasil.remaining_unmatched.length} account code(s) still need matching.`,
      });
      await muat();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to re-check');
    } finally {
      setSaving(false);
    }
  };

  const tambahAkun = async (u: JeCoaUnmatchedAccount, nama: string, klas: AccountClassification, contoh: CoaAccount | null): Promise<boolean> => {
    setSaving(true);
    const terpakai = new Set(semuaAkun.flatMap(a => [a.acc_no, kodeTampil(a)]));
    try {
      for (let coba = 0; ; coba += 1) {
        try {
          await createCoaAccount(activeClientId, {
            acc_no: kodeZafebBaru(u.code, contoh, terpakai, coba), source_acc_no: u.code, account_name: nama.trim(), account_classification: klas,
            normal_balance: contoh?.normal_balance ?? (['ASSET', 'EXPENSE', 'COST OF SALES', 'OTHER EXPENSE', 'INCOME TAX'].includes(klas) ? 'DEBIT' : 'CREDIT'),
            account_head: contoh?.account_head ?? null, account_sub: contoh?.account_sub ?? null, standard_account_code: contoh?.standard_account_code ?? null,
            international_standard_group: contoh?.international_standard_group ?? null, ifrs_taxonomy_reference: contoh?.ifrs_taxonomy_reference ?? null, is_active: true,
          });
          break;
        } catch (err) {
          // Kode ZAFEB dipakai akun yang sudah dihapus: coba nomor berikutnya.
          if (coba >= 20 || !/^ACC NO /i.test(err instanceof Error ? err.message : '')) throw err;
        }
      }
      await applyJeCoaMapping(file.id, []);
      toast.success(`${u.code} ${nama.trim()} added to the Chart of Accounts`);
      onChanged?.();
      await muat();
      return true;
    } catch (err) {
      toast.error('The account was not added', { description: err instanceof Error ? err.message : undefined });
      return false;
    } finally { setSaving(false); }
  };

  const handleReset = async (code: string) => {
    setSaving(true);
    try {
      const hasil = await revertJeCoaMapping(file.id, [code]);
      setChoices(c => ({ ...c, [code]: '' }));
      onChanged?.();
      if (hasil.lines_blocked > 0) {
        toast.warning(`${hasil.lines_blocked} line(s) were not reset`, { description: 'They created a draft asset or marked an asset as disposed. Undo that first (Match Assets or Assets > Draft).', duration: 15000 });
      } else {
        toast.success(`Mapping for ${code} reset`, { description: 'Choose the correct account. Asset decisions on those lines were cleared.' });
      }
      await muat();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to reset the mapping');
    } finally {
      setSaving(false);
    }
  };

  const handleApply = async () => {
    const mappings = unmatched
      .filter(u => choices[u.code])
      .map(u => ({ from_code: u.code, to_acc_no: choices[u.code] }));
    if (mappings.length === 0) {
      toast.info('Choose a COA account for at least one code first');
      return;
    }
    setSaving(true);
    try {
      const hasil = await applyJeCoaMapping(file.id, mappings);
      onChanged?.();
      if (hasil.rejected_mappings.length > 0) {
        toast.error('Some mappings were rejected', { description: `${hasil.rejected_mappings.join(', ')} -- the target account must be active in this company's COA.` });
      }
      if (hasil.remaining_unmatched.length === 0) {
        toast.success('All accounts matched', {
          description: `${hasil.rows_valid} of ${hasil.rows_total} journal entries are valid. Click Create Journal to continue.`,
        });
        onClose();
        return;
      }
      toast.success(`${hasil.rows_remapped} journal entries updated`, {
        description: `${hasil.remaining_unmatched.length} account code(s) still need matching.`,
      });
      await muat();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to apply mapping');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
      <div className="flex max-h-[90vh] w-full max-w-5xl flex-col overflow-hidden rounded-xl border border-neutral-300 bg-white shadow-xl">
        <div className="relative flex items-start justify-between gap-3 border-b border-neutral-300 bg-neutral-50 px-5 pb-3 pt-5">
          <span className="absolute inset-x-0 top-0 h-0.5 bg-neutral-800" />
          <div className="min-w-0">
            <h3 data-zafeb-type="card-title" className="text-base font-semibold text-neutral-900">Match Accounts to Chart of Accounts</h3>
            <p className="mt-0.5 truncate text-xs text-neutral-500">{file.file_name}</p>
          </div>
          <button onClick={onClose} className="rounded p-1 hover:bg-neutral-200" aria-label="Close"><X size={16} /></button>
        </div>

        <div className="flex-1 space-y-3 overflow-y-auto p-5">
          {loading && (
            <p className="flex items-center gap-2 py-10 text-sm text-neutral-500"><Loader2 size={16} className="animate-spin" /> Checking accounts…</p>
          )}
          {error && !loading && (
            <div className="flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-red-700">
              <AlertTriangle size={14} className="mt-0.5 shrink-0" /> {error}
            </div>
          )}

          {!loading && !error && check?.coa_empty && (
            <div className="rounded-lg border border-neutral-300 bg-neutral-50 p-3 text-xs text-neutral-700">
              This company has no accounts in its Chart of Accounts yet, so account matching is skipped. Add accounts in the COA page first.
            </div>
          )}

          {!loading && !error && !check?.coa_empty && unmatched.length === 0 && (
            <div className="flex flex-col items-center gap-2 py-10 text-center">
              <span className="flex h-14 w-14 items-center justify-center rounded-full bg-emerald-100 text-emerald-600"><CheckCircle size={32} /></span>
              <p className="text-sm font-semibold text-emerald-700">All accounts in this file match the Chart of Accounts</p>
              <p className="max-w-sm text-xs text-neutral-500">Close this window and click Create Journal to create the journal entries.</p>
            </div>
          )}

          {!loading && !error && unmatched.length > 0 && (
            <>
              <div className="flex items-start gap-2 rounded-lg border border-amber-300 bg-amber-50 p-3 text-xs text-amber-900">
                <AlertTriangle size={14} className="mt-0.5 shrink-0" />
                <span>
                  <strong>{unmatched.length}</strong> account code{unmatched.length > 1 ? 's' : ''} in this file {unmatched.length > 1 ? 'are' : 'is'} not usable in the
                  Chart of Accounts, affecting <strong>{check?.rows_affected}</strong> journal entr{check?.rows_affected === 1 ? 'y' : 'ies'}.
                  Pick the matching COA account for each code. Journals that use these codes cannot be created until this is resolved.
                </span>
              </div>

              <div className="overflow-x-auto rounded-lg border border-neutral-300">
                <table className="w-full min-w-[820px] text-xs">
                  <thead>
                    <tr className="bg-neutral-200 text-left">
                      <th className="px-3 py-2 font-bold text-black">Code in file</th>
                      <th className="px-3 py-2 font-bold text-black">Name in file</th>
                      <th className="px-3 py-2 font-bold text-black">Issue</th>
                      <th className="px-3 py-2 text-right font-bold text-black">Journals</th>
                      <th className="px-3 py-2 text-right font-bold text-black">Debit</th>
                      <th className="px-3 py-2 text-right font-bold text-black">Credit</th>
                      <th className="min-w-[260px] px-3 py-2 font-bold text-black">Map to COA account</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-neutral-200">
                    {unmatched.map(u => (
                      <UnmatchedRow
                        key={u.code}
                        u={u}
                        value={choices[u.code] ?? ''}
                        accounts={sortedAccounts}
                        onChange={v => setChoices(c => ({ ...c, [u.code]: v }))}
                        busy={saving}
                        onAdd={bolehTambah && u.reason === 'missing' ? tambahAkun : undefined}
                      />
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="text-[11px] text-neutral-500">
                Choose the same account under another number, or add the account if the company does not have it yet. Similar names are only suggestions, so check them before you apply.
              </p>
            </>
          )}

          {!loading && !error && (check?.applied?.length ?? 0) > 0 && (
            <div className="rounded-lg border border-neutral-300">
              <p className="px-3 py-2 text-xs font-semibold text-neutral-900">Mappings applied to this file</p>
              <table data-zafeb-table="data" className="w-full text-xs">
                <tbody className="divide-y divide-neutral-200 border-t border-neutral-200">
                  {check?.applied?.map(m => (
                    <tr key={m.code}>
                      <td className="px-3 py-1.5"><span className="font-mono font-semibold">{m.code}</span> {m.name}</td>
                      <td className="px-3 py-1.5">→ <span className="font-mono font-semibold">{m.acc_no}</span> {m.account_name}</td>
                      <td className="px-3 py-1.5 text-right whitespace-nowrap">{m.line_count} line(s)</td>
                      <td className="px-3 py-1.5 text-right">
                        <button onClick={() => handleReset(m.code)} disabled={saving}
                          className="rounded-lg border border-neutral-300 bg-white px-2 py-1 text-[11px] font-semibold hover:border-neutral-700 disabled:opacity-50">Reset</button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-neutral-300 bg-neutral-50 px-5 py-3">
          <div className="flex items-center gap-2">
            <a
              href="/coa"
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1.5 rounded-lg border border-neutral-300 bg-white px-3 py-1.5 text-xs font-semibold text-neutral-800 shadow-sm hover:border-neutral-700 hover:bg-neutral-50"
            >
              <ExternalLink size={13} /> Open COA
            </a>
            <button
              onClick={handleRecheck}
              disabled={saving || loading}
              className="inline-flex items-center gap-1.5 rounded-lg border border-neutral-300 bg-white px-3 py-1.5 text-xs font-semibold text-neutral-800 shadow-sm hover:border-neutral-700 hover:bg-neutral-50 disabled:cursor-not-allowed disabled:opacity-50"
            >
              <RefreshCw size={13} className={saving ? 'animate-spin' : ''} /> Re-check
            </button>
          </div>
          <div className="flex items-center gap-2">
            <button onClick={onClose} className="rounded-lg border border-neutral-300 bg-white px-3 py-1.5 text-xs font-semibold text-neutral-800 hover:bg-neutral-100">Close</button>
            <button
              onClick={handleApply}
              disabled={saving || loading || jumlahDipilih === 0}
              className="rounded-lg border border-blue-600 bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white shadow-sm hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {saving ? 'Applying…' : `Apply ${jumlahDipilih > 0 ? `(${jumlahDipilih})` : ''}`.trim()}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

function UnmatchedRow({
  u, value, accounts, onChange, busy, onAdd,
}: {
  u: JeCoaUnmatchedAccount;
  value: string;
  accounts: CoaAccount[];
  onChange: (accNo: string) => void;
  busy: boolean;
  onAdd?: (u: JeCoaUnmatchedAccount, nama: string, klas: AccountClassification, contoh: CoaAccount | null) => Promise<boolean>;
}) {
  const [baru, setBaru] = useState<{ nama: string; klas: AccountClassification; contoh: string } | null>(null);
  const buka = () => {
    const dekat = akunTerdekat(u.code, accounts);
    setBaru({ nama: u.name, klas: dekat?.account_classification ?? NILAI_AWAL[u.code[0]] ?? 'EXPENSE', contoh: dekat?.acc_no ?? '' });
  };
  const contoh = accounts.find(a => a.acc_no === baru?.contoh) ?? null;
  const isian = 'mt-1 w-full rounded-lg border border-neutral-300 bg-white px-2 py-1.5 text-xs text-neutral-900 focus:border-neutral-700 focus:outline-none focus:ring-2 focus:ring-neutral-300';
  const saranNo = new Set(u.suggestions.map(s => s.acc_no));
  return (
    <>
    <tr className="align-top">
      <td className="px-3 py-2 font-mono font-semibold text-neutral-900 whitespace-nowrap">{u.code}</td>
      <td className="px-3 py-2 text-neutral-700">{u.name || <span className="text-neutral-400">-</span>}</td>
      <td className="px-3 py-2 whitespace-nowrap">
        <span className={`inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[11px] font-medium ${u.reason === 'inactive' ? 'border-neutral-300 bg-neutral-100 text-neutral-700' : 'border-amber-300 bg-amber-100 text-amber-900'}`}>
          <span className={`h-1.5 w-1.5 rounded-full ${u.reason === 'inactive' ? 'bg-neutral-500' : 'bg-amber-600'}`} />
          {u.reason === 'inactive' ? 'Inactive in COA' : u.reason === 'conflict' ? 'Number used by another account' : 'Not in COA'}
        </span>
      </td>
      <td className="px-3 py-2 text-right tabular-nums whitespace-nowrap" title={u.je_numbers.join(', ')}>{u.je_count}</td>
      <td className="px-3 py-2 text-right tabular-nums whitespace-nowrap">{fmtIDR(u.debit)}</td>
      <td className="px-3 py-2 text-right tabular-nums whitespace-nowrap">{fmtIDR(u.credit)}</td>
      <td className="px-3 py-2">
        <ZafebSelect
          value={value}
          onChange={e => onChange(e.target.value)}
          className="w-full rounded-lg border border-neutral-300 bg-white px-2 py-1.5 text-xs text-neutral-900 focus:outline-none focus:ring-2 focus:ring-blue-600/30"
        >
          <option value="">— Not mapped —</option>
          {u.suggestions.length > 0 && (
            <optgroup label="Suggested (similar name)">
              {u.suggestions.map(s => (
                <option key={`s-${s.acc_no}`} value={s.acc_no}>{s.code} — {s.name}</option>
              ))}
            </optgroup>
          )}
          <optgroup label="All active accounts">
            {accounts.filter(a => !saranNo.has(a.acc_no)).map(a => (
              <option key={a.acc_no} value={a.acc_no}>{a.source_acc_no || a.acc_no} — {a.account_name}</option>
            ))}
          </optgroup>
        </ZafebSelect>
        {onAdd && !baru && !value && <button type="button" disabled={busy} onClick={buka} className="mt-1.5 text-[11px] font-semibold text-neutral-900 underline underline-offset-2 hover:text-neutral-600 disabled:opacity-50">Add {u.code} to the Chart of Accounts</button>}
      </td>
    </tr>
    {baru && onAdd && (
      <tr className="bg-neutral-50">
        <td colSpan={7} className="px-3 py-3">
          <div className="grid gap-3 sm:grid-cols-[1fr_170px_1.3fr_auto]">
            <label className="text-[11px] font-semibold text-neutral-700">Account name
              <input value={baru.nama} onChange={e => setBaru({ ...baru, nama: e.target.value })} className={isian} />
            </label>
            <label className="text-[11px] font-semibold text-neutral-700">Classification
              <ZafebSelect value={baru.klas} onChange={e => setBaru({ ...baru, klas: e.target.value as AccountClassification, contoh: '' })} className={isian}>
                {ACCOUNT_CLASSIFICATIONS.map(c => <option key={c} value={c}>{c}</option>)}
              </ZafebSelect>
            </label>
            <label className="text-[11px] font-semibold text-neutral-700">Same report group as
              <ZafebSelect value={baru.contoh} onChange={e => setBaru({ ...baru, contoh: e.target.value })} className={isian}>
                <option value="">Choose an account</option>
                {accounts.filter(a => a.account_classification === baru.klas).map(a => <option key={a.acc_no} value={a.acc_no}>{kodeTampil(a)} — {a.account_name}</option>)}
              </ZafebSelect>
            </label>
            <div className="flex items-end gap-2">
              <button type="button" onClick={() => setBaru(null)} disabled={busy} className="rounded-lg border border-neutral-300 bg-white px-3 py-1.5 text-xs font-semibold text-neutral-800 hover:border-neutral-700">Cancel</button>
              <button type="button" disabled={busy || !baru.nama.trim() || !contoh} onClick={async () => { if (await onAdd(u, baru.nama, baru.klas, contoh)) setBaru(null); }}
                className="rounded-lg bg-[#0F7D4E] px-3 py-1.5 text-xs font-semibold text-white shadow-sm hover:bg-[#0B653E] disabled:opacity-50">{busy ? 'Adding…' : 'Add account'}</button>
            </div>
          </div>
          <p className="mt-2 text-[11px] text-neutral-600">{contoh ? `It will appear in the statements under ${[contoh.account_head, contoh.account_sub].filter(Boolean).join(', ') || contoh.account_classification}.` : 'Choose an account that belongs to the same group in the financial statements.'}</p>
        </td>
      </tr>
    )}
    </>
  );
}
