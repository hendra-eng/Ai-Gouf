'use client';

import ZafebSelect from '@/components/shared/ZafebSelect';
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { toast } from 'sonner';
import { X, AlertTriangle, CheckCircle, RefreshCw, ExternalLink, Loader2, Bookmark, Trash2, ChevronDown } from 'lucide-react';
import { useActiveClient } from '@/lib/activeClient';
import { useClientCoa } from '@/lib/coaStore';
import {
  getJeCoaCheck, applyJeCoaMapping, getJeCoaAliases, deleteJeCoaAlias,
  type BackendJeSourceFile, type JeCoaCheckResult, type JeCoaUnmatchedAccount, type JeCoaAlias,
} from '@/lib/journalEntryStore';

// ============================================================
// Match Accounts (tahap 1 pencocokan file upload -> Chart of Accounts)
//
// Dibuka dari banner di tab Source Data. Menampilkan setiap kode akun di file yang tidak ada / nonaktif di COA
// company aktif, lalu user memilih akun COA tujuan per kode (saran otomatis dari kemiripan nama akun).
// "Apply" mengirim pemetaan ke backend (POST /source-files/{id}/coa-map): kode di baris staging diganti, semua
// baris divalidasi ulang, lalu baris yang sudah bersih bisa di-Create Journal. Kalau akunnya memang belum ada,
// buka halaman COA (tab baru), tambah akunnya, lalu klik "Re-check".
//
// Pemetaan permanen: dengan opsi "Remember these mappings" (default aktif), pemetaan yang diterima disimpan per company
// dan dipakai OTOMATIS di file berikutnya (saat upload, Re-check, dan Create Journal) -- kode yang sama tidak ditanya lagi.
// Daftar "Saved mappings" di bawah tabel dipakai untuk melihat / menghapus pemetaan yang salah.
// ============================================================

const fmtIDR = (n: number) => 'Rp ' + (n || 0).toLocaleString('id-ID');

export default function CoaMatchModal({
  file, onClose, onChanged,
}: {
  file: BackendJeSourceFile;
  onClose: () => void;
  /** Dipanggil setiap kali pemetaan / cek ulang selesai (supaya halaman induk memuat ulang datanya). */
  onChanged?: () => void;
}) {
  const { activeClientId } = useActiveClient();
  const { accounts } = useClientCoa(activeClientId, { activeOnly: true });

  const [check, setCheck] = useState<JeCoaCheckResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  // kode di file -> acc_no tujuan ('' = belum dipilih)
  const [choices, setChoices] = useState<Record<string, string>>({});
  // simpan pemetaan yang diterima secara permanen (company) -- dipakai otomatis di file berikutnya
  const [remember, setRemember] = useState(true);
  const [aliases, setAliases] = useState<JeCoaAlias[]>([]);
  const [showAliases, setShowAliases] = useState(false);

  const muatAlias = useCallback(async () => {
    try {
      setAliases(await getJeCoaAliases(file.id));
    } catch {
      setAliases([]); // daftar hanya pelengkap; kegagalannya tidak boleh menghalangi pemetaan
    }
  }, [file.id]);

  const muat = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const hasil = await getJeCoaCheck(file.id);
      setCheck(hasil);
      // Isi awal: pilihan yang sudah dibuat dipertahankan, sisanya pakai saran pertama (kalau ada).
      setChoices(prev => {
        const next: Record<string, string> = {};
        for (const u of hasil.unmatched) next[u.code] = prev[u.code] ?? u.saved_mapping?.acc_no ?? u.suggestions[0]?.acc_no ?? '';
        return next;
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to check accounts');
    } finally {
      setLoading(false);
    }
  }, [file.id]);

  useEffect(() => { muat(); muatAlias(); }, [muat, muatAlias]);

  const handleHapusAlias = async (a: JeCoaAlias) => {
    try {
      await deleteJeCoaAlias(file.id, a.id);
      toast.success(`Saved mapping for ${a.source_code} removed`, { description: 'Journals already matched are not changed.' });
      await Promise.all([muatAlias(), muat()]);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to remove the saved mapping');
    }
  };

  const sortedAccounts = useMemo(
    () => [...accounts].sort((a, b) => (a.source_acc_no || a.acc_no).localeCompare(b.source_acc_no || b.acc_no, undefined, { numeric: true })),
    [accounts],
  );

  const unmatched = check?.unmatched ?? [];
  const jumlahDipilih = unmatched.filter(u => choices[u.code]).length;

  const handleRecheck = async () => {
    setSaving(true);
    try {
      const hasil = await applyJeCoaMapping(file.id, [], false);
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
      const hasil = await applyJeCoaMapping(file.id, mappings, remember);
      onChanged?.();
      if ((hasil.saved_aliases ?? 0) > 0) {
        toast.info(`${hasil.saved_aliases} mapping${(hasil.saved_aliases ?? 0) > 1 ? 's' : ''} saved`, { description: 'They will be applied automatically to future files with the same codes.' });
        muatAlias();
      }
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
                      />
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="text-[11px] text-neutral-500">
                Account missing from the COA? Add it in the COA page, then press <strong>Re-check</strong>.
              </p>
            </>
          )}

          {!loading && aliases.length > 0 && (
            <div className="rounded-lg border border-neutral-300">
              <button
                onClick={() => setShowAliases(v => !v)}
                className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-xs font-semibold text-neutral-800 hover:bg-neutral-50"
              >
                <span className="inline-flex items-center gap-1.5"><Bookmark size={13} /> Saved mappings ({aliases.length})</span>
                <ChevronDown size={14} className={showAliases ? 'rotate-180 transition-transform' : 'transition-transform'} />
              </button>
              {showAliases && (
                <div className="border-t border-neutral-200">
                  <p className="px-3 py-2 text-[11px] text-neutral-500">
                    Applied automatically to new files (upload, Re-check, Create Journal) for codes that are not in the COA. Removing one does not change journals that were already matched.
                  </p>
                  <table data-zafeb-table="data" className="w-full text-xs">
                    <tbody className="divide-y divide-neutral-200">
                      {aliases.map(a => (
                        <tr key={a.id}>
                          <td className="px-3 py-1.5 font-mono font-semibold text-neutral-900 whitespace-nowrap">{a.source_code}</td>
                          <td className="px-3 py-1.5 text-neutral-500">{a.source_name || '-'}</td>
                          <td className="px-3 py-1.5 text-neutral-800">
                            → <span className="font-mono">{a.acc_no}</span> {a.target_name}
                            {!a.target_active && <span className="ml-1.5 rounded-full border border-amber-300 bg-amber-100 px-1.5 py-0.5 text-[10px] font-medium text-amber-900">Target inactive — ignored</span>}
                          </td>
                          <td className="px-3 py-1.5 text-right">
                            <button onClick={() => handleHapusAlias(a)} className="rounded p-1 text-neutral-500 hover:bg-red-50 hover:text-red-600" aria-label={`Remove saved mapping ${a.source_code}`}>
                              <Trash2 size={13} />
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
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
          <div className="flex items-center gap-3">
            {unmatched.length > 0 && (
              <label className="inline-flex cursor-pointer items-center gap-1.5 text-xs text-neutral-700" title="Save the accepted mappings for this company so future files with the same codes are matched automatically.">
                <input type="checkbox" checked={remember} onChange={e => setRemember(e.target.checked)} className="h-3.5 w-3.5 accent-blue-600" />
                Remember these mappings
              </label>
            )}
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
  u, value, accounts, onChange,
}: {
  u: JeCoaUnmatchedAccount;
  value: string;
  accounts: { acc_no: string; source_acc_no: string | null; account_name: string }[];
  onChange: (accNo: string) => void;
}) {
  const saved = u.saved_mapping ?? null;
  const saranNo = new Set([...u.suggestions.map(s => s.acc_no), ...(saved ? [saved.acc_no] : [])]);
  return (
    <tr className="align-top">
      <td className="px-3 py-2 font-mono font-semibold text-neutral-900 whitespace-nowrap">{u.code}</td>
      <td className="px-3 py-2 text-neutral-700">{u.name || <span className="text-neutral-400">-</span>}</td>
      <td className="px-3 py-2 whitespace-nowrap">
        <span className={`inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[11px] font-medium ${u.reason === 'inactive' ? 'border-neutral-300 bg-neutral-100 text-neutral-700' : 'border-amber-300 bg-amber-100 text-amber-900'}`}>
          <span className={`h-1.5 w-1.5 rounded-full ${u.reason === 'inactive' ? 'bg-neutral-500' : 'bg-amber-600'}`} />
          {u.reason === 'inactive' ? 'Inactive in COA' : 'Not in COA'}
        </span>
        {saved && (
          <span className="mt-1 flex items-center gap-1 text-[10px] font-medium text-blue-700" title="Saved mapping — applied automatically on Re-check / Create Journal">
            <Bookmark size={10} /> Saved mapping
          </span>
        )}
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
          {saved && (
            <optgroup label="Saved mapping">
              <option value={saved.acc_no}>{saved.code} — {saved.name}</option>
            </optgroup>
          )}
          {u.suggestions.filter(s => s.acc_no !== saved?.acc_no).length > 0 && (
            <optgroup label="Suggested (similar name)">
              {u.suggestions.filter(s => s.acc_no !== saved?.acc_no).map(s => (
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
      </td>
    </tr>
  );
}
