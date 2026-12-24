'use client';

import ZafebSelect from '@/components/shared/ZafebSelect';
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { toast } from 'sonner';
import { X, Info, CheckCircle, RefreshCw, ExternalLink, Loader2, AlertTriangle, Undo2 } from 'lucide-react';
import {
  getJeAssetCheck, applyJeAssetLinks, undoJeAssetLinks,
  type BackendJeSourceFile, type JeAssetCheckResult, type JeAssetItem, type JeAssetDecision, type JeLinkedDisposal,
} from '@/lib/journalEntryStore';

// ============================================================
// Match to Fixed Assets (tahap 2 pencocokan file upload -> Asset Register)
//
// Dibuka dari banner di tab Source Data. Menampilkan baris jurnal di file yang menyentuh akun aset tetap
// (akun aset / akumulasi penyusutan dari kategori Fixed Assets), lalu user memilih per baris:
//   - hubungkan ke kartu aset yang ada (saran otomatis dari nominal / no. jurnal / nama),
//   - buat kartu aset baru berstatus DRAFT (hanya untuk pembelian; dilengkapi di Assets > Draft),
//   - atau tandai bukan aset tetap.
// Menghubungkan TIDAK membuat jurnal Fixed Assets (jurnal GL-nya sudah ada di file ini), jadi tidak ada posting ganda.
// Entry jurnal yang masih punya baris aset tetap belum dicocokkan TIDAK dibuat oleh Create Journal (backend melewatinya), kecuali
// server dikonfigurasi hanya-peringatan (match_required = false).
//
// Penyusutan: baris penyusutan dibandingkan dengan Depreciation Run Fixed Assets (per aset per bulan; peringatan per baris memakai
// total aset-aset yang memakai akun akumulasi yang sama). Memilih aset yang sudah punya penyusutan bulan itu menampilkan selisihnya.
//
// Disposal: menghubungkan baris disposal (kredit akun aset) ke aset yang dilepas juga MENANDAI kartu aset berstatus
// "disposed" (tanggal = tanggal jurnal) -- hanya kalau kredit = biaya perolehan penuh, aset bukan Draft, belum disposed, dan
// belum ada disposal di modul Fixed Assets. Selain itu hanya di-link (alasannya ditampilkan). Disposal yang sudah menandai
// aset tampil di bagian "Linked disposals" dan bisa dibatalkan (Undo) -> status aset dikembalikan.
// ============================================================

const fmtIDR = (n: number) => 'Rp ' + (n || 0).toLocaleString('id-ID');
const NOT_FA = 'skip';
const CREATE = 'create';

const JENIS: Record<JeAssetItem['type'], { label: string; cls: string }> = {
  acquisition: { label: 'Acquisition', cls: 'border-blue-300 bg-blue-50 text-blue-900' },
  depreciation: { label: 'Depreciation', cls: 'border-neutral-300 bg-neutral-100 text-neutral-800' },
  disposal: { label: 'Disposal', cls: 'border-violet-300 bg-violet-50 text-violet-900' },
};

export default function AssetMatchModal({
  file, onClose, onChanged,
}: {
  file: BackendJeSourceFile;
  onClose: () => void;
  /** Dipanggil setiap kali keputusan tersimpan (supaya halaman induk memuat ulang datanya). */
  onChanged?: () => void;
}) {
  const [check, setCheck] = useState<JeAssetCheckResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  // key baris -> 'link:<assetId>' | 'create' | 'skip' | '' (belum dipilih)
  const [choices, setChoices] = useState<Record<string, string>>({});
  const [undoingKey, setUndoingKey] = useState<string | null>(null);

  const muat = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const hasil = await getJeAssetCheck(file.id);
      setCheck(hasil);
      setChoices(prev => {
        const next: Record<string, string> = {};
        for (const it of hasil.items) next[it.key] = prev[it.key] ?? (it.suggested_asset_id ? `link:${it.suggested_asset_id}` : '');
        return next;
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to check fixed assets');
    } finally {
      setLoading(false);
    }
  }, [file.id]);

  useEffect(() => { muat(); }, [muat]);

  const items = useMemo(() => check?.items ?? [], [check]);
  const jumlahDipilih = items.filter(i => choices[i.key]).length;
  const terpotong = (check?.total_items ?? 0) > items.length;

  const setSemua = (aksi: (i: JeAssetItem) => string) =>
    setChoices(c => { const n = { ...c }; items.forEach(i => { if (!n[i.key]) n[i.key] = aksi(i); }); return n; });

  const handleApply = async () => {
    const decisions: JeAssetDecision[] = [];
    for (const it of items) {
      const v = choices[it.key];
      if (!v) continue;
      if (v === NOT_FA) decisions.push({ row_id: it.row_id, line_index: it.line_index, action: 'skip' });
      else if (v === CREATE) decisions.push({ row_id: it.row_id, line_index: it.line_index, action: 'create' });
      else if (v.startsWith('link:')) decisions.push({ row_id: it.row_id, line_index: it.line_index, action: 'link', asset_id: v.slice(5) });
    }
    if (decisions.length === 0) {
      toast.info('Choose an option for at least one line first');
      return;
    }
    setSaving(true);
    try {
      const hasil = await applyJeAssetLinks(file.id, decisions);
      onChanged?.();
      if (hasil.rejected.length > 0) {
        toast.error(`${hasil.rejected.length} line(s) could not be saved`, { description: 'The line or asset changed in the meantime. Reload and try again.' });
      }
      const ringkas = [
        hasil.linked ? `${hasil.linked} linked` : '',
        hasil.created ? `${hasil.created} new draft asset${hasil.created > 1 ? 's' : ''} (${hasil.created_assets.map(a => a.code).join(', ')})` : '',
        hasil.skipped ? `${hasil.skipped} marked as not a fixed asset` : '',
        hasil.disposed ? `${hasil.disposed} asset${hasil.disposed > 1 ? 's' : ''} marked as disposed` : '',
      ].filter(Boolean).join(', ');
      const catatanDep = hasil.depreciation_notes ?? [];
      if (catatanDep.length > 0) {
        // Penyusutan yang di-link ke aset yang sudah punya penyusutan Fixed Assets bulan itu -- tampil lama supaya sempat dibaca.
        toast.warning(`${catatanDep.length} depreciation total${catatanDep.length > 1 ? 's' : ''} overlap with Fixed Assets depreciation`, {
          description: catatanDep.join('\n'), duration: 30000,
        });
      }
      const catatan = hasil.disposal_notes ?? [];
      if (catatan.length > 0) {
        // Disposal yang di-link tapi aset TIDAK ditandai disposed (atau perlu dicek) -- tampil lama supaya sempat dibaca.
        toast.warning(`${catatan.length} disposal line${catatan.length > 1 ? 's' : ''} need your attention`, {
          description: catatan.join('\n'), duration: 30000,
        });
      }
      if (hasil.remaining === 0) {
        toast.success('All fixed asset lines matched', { description: ringkas || undefined });
        if (catatan.length === 0 && catatanDep.length === 0) onClose();   // ada catatan -> modal tetap terbuka supaya Undo masih terjangkau
        else await muat();
        return;
      }
      toast.success('Saved', { description: `${ringkas}. ${hasil.remaining} line(s) still need matching.` });
      await muat();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to save the asset matching');
    } finally {
      setSaving(false);
    }
  };

  const adaYangDibuat = useMemo(() => items.some(i => choices[i.key] === CREATE), [items, choices]);
  const linkedDisposals = check?.linked_disposals ?? [];

  // Penyusutan dibandingkan sebagai total per aset per bulan: baris yang sudah di-link + yang sedang dipilih.
  const totalDep = (it: (typeof items)[number]) => {
    const v = choices[it.key] ?? '';
    const bulan = it.date?.slice(0, 7);
    if (it.type !== 'depreciation' || !bulan || !v.startsWith('link:')) return it.amount;
    const tersimpan = check?.dep_linked?.[bulan]?.[v.slice(5)] ?? 0;
    return tersimpan + items
      .filter(i => i.type === 'depreciation' && i.date?.slice(0, 7) === bulan && choices[i.key] === v)
      .reduce((n, i) => n + i.amount, 0);
  };

  const handleUndo = async (d: Pick<JeLinkedDisposal, 'key' | 'row_id' | 'line_index' | 'je_number' | 'asset_code'>) => {
    setUndoingKey(d.key);
    try {
      const hasil = await undoJeAssetLinks(file.id, [{ row_id: d.row_id, line_index: d.line_index }]);
      onChanged?.();
      if (hasil.rejected.length > 0) {
        toast.error('Could not undo this decision', { description: hasil.rejected[0].reason, duration: 15000 });
      } else {
        toast.success('Decision undone', { description: `${d.je_number} is open for matching again.` });
      }
      await muat();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to undo');
    } finally {
      setUndoingKey(null);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
      <div className="flex max-h-[90vh] w-full max-w-6xl flex-col overflow-hidden rounded-xl border border-neutral-300 bg-white shadow-xl">
        <div className="relative flex items-start justify-between gap-3 border-b border-neutral-300 bg-neutral-50 px-5 pb-3 pt-5">
          <span className="absolute inset-x-0 top-0 h-0.5 bg-neutral-800" />
          <div className="min-w-0">
            <h3 data-zafeb-type="card-title" className="text-base font-semibold text-neutral-900">Match Journal Lines to Fixed Assets</h3>
            <p className="mt-0.5 truncate text-xs text-neutral-500">{file.file_name}</p>
          </div>
          <button onClick={onClose} className="rounded p-1 hover:bg-neutral-200" aria-label="Close"><X size={16} /></button>
        </div>

        <div className="flex-1 space-y-3 overflow-y-auto p-5">
          {loading && (
            <p className="flex items-center gap-2 py-10 text-sm text-neutral-500"><Loader2 size={16} className="animate-spin" /> Checking fixed asset lines…</p>
          )}
          {error && !loading && (
            <div className="flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-red-700">
              <AlertTriangle size={14} className="mt-0.5 shrink-0" /> {error}
            </div>
          )}

          {!loading && !error && check && !check.has_asset_accounts && (
            <div className="rounded-lg border border-neutral-300 bg-neutral-50 p-3 text-xs text-neutral-700">
              This company has no fixed asset categories with COA accounts yet, so nothing can be matched. Set up categories in Fixed Assets first.
            </div>
          )}

          {!loading && !error && check?.has_asset_accounts && items.length === 0 && (
            <div className="flex flex-col items-center gap-2 py-10 text-center">
              <span className="flex h-14 w-14 items-center justify-center rounded-full bg-emerald-100 text-emerald-600"><CheckCircle size={32} /></span>
              <p className="text-sm font-semibold text-emerald-700">No fixed asset lines left to match</p>
              <p className="max-w-sm text-xs text-neutral-500">
                {check.linked_count} linked, {check.skipped_count} marked as not a fixed asset.
              </p>
            </div>
          )}

          {!loading && !error && items.length > 0 && (
            <>
              <div className="flex items-start gap-2 rounded-lg border border-blue-200 bg-blue-50 p-3 text-xs text-blue-900">
                <Info size={14} className="mt-0.5 shrink-0" />
                <span>
                  <strong>{check?.total_items}</strong> line{(check?.total_items ?? 0) > 1 ? 's' : ''} in <strong>{check?.rows_affected}</strong> journal entr{check?.rows_affected === 1 ? 'y' : 'ies'} touch
                  fixed asset accounts. Link each one to its asset card so the journal and the asset register stay in sync.
                  {(check?.warning_count ?? 0) > 0 && (
                    <> <strong>{check?.warning_count}</strong> line{(check?.warning_count ?? 0) > 1 ? 's' : ''} may duplicate journals already posted by Fixed Assets (see the amber notes).</>
                  )}
                  This does not create Fixed Assets journals (the GL entry is already in this file).{' '}
                  {check?.match_required === false
                    ? 'It does not block Create Journal.'
                    : <strong>Create Journal skips journal entries until all their fixed asset lines are matched.</strong>}
                </span>
              </div>

              <div className="flex flex-wrap gap-2 text-[11px]">
                <button onClick={() => setSemua(i => (i.suggested_asset_id ? `link:${i.suggested_asset_id}` : ''))}
                  className="rounded-lg border border-neutral-300 bg-white px-2.5 py-1 font-semibold text-neutral-800 hover:bg-neutral-100">Use suggestions for blanks</button>
                <button onClick={() => setSemua(i => (i.type === 'acquisition' ? CREATE : ''))}
                  className="rounded-lg border border-neutral-300 bg-white px-2.5 py-1 font-semibold text-neutral-800 hover:bg-neutral-100">Create draft assets for blank acquisitions</button>
                <button onClick={() => setSemua(() => NOT_FA)}
                  className="rounded-lg border border-neutral-300 bg-white px-2.5 py-1 font-semibold text-neutral-800 hover:bg-neutral-100">Mark blanks as not a fixed asset</button>
              </div>

              <div className="overflow-x-auto rounded-lg border border-neutral-300">
                <table className="w-full min-w-[980px] text-xs">
                  <thead>
                    <tr className="bg-neutral-200 text-left">
                      <th className="px-3 py-2 font-bold text-black">Date</th>
                      <th className="px-3 py-2 font-bold text-black">Journal</th>
                      <th className="px-3 py-2 font-bold text-black">Account</th>
                      <th className="px-3 py-2 font-bold text-black">Type</th>
                      <th className="px-3 py-2 font-bold text-black">Description</th>
                      <th className="px-3 py-2 text-right font-bold text-black">Amount</th>
                      <th className="min-w-[280px] px-3 py-2 font-bold text-black">Fixed asset</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-neutral-200">
                    {items.map(it => (
                      <AssetRow
                        key={it.key}
                        it={it}
                        value={choices[it.key] ?? ''}
                        assets={check?.assets ?? []}
                        faDep={check?.fa_depreciation}
                        depTotal={totalDep(it)}
                        onChange={v => setChoices(c => ({ ...c, [it.key]: v }))}
                      />
                    ))}
                  </tbody>
                </table>
              </div>
              {terpotong && (
                <p className="text-[11px] text-neutral-500">Showing the first {items.length} of {check?.total_items} lines. Save these, then reopen to continue.</p>
              )}
              {adaYangDibuat && (
                <p className="text-[11px] text-neutral-500">
                  New assets are saved as <strong>Draft</strong> with the cost, date and account from the journal line. Complete the useful life and depreciation settings in Assets &gt; Draft.
                </p>
              )}
            </>
          )}

          {!loading && !error && (check?.decisions?.length ?? 0) > 0 && (
            <div className="rounded-lg border border-neutral-300">
              <p className="px-3 py-2 text-xs font-semibold text-neutral-900">Saved decisions ({check?.decisions?.length})</p>
              <table data-zafeb-table="data" className="w-full text-xs">
                <tbody className="divide-y divide-neutral-200 border-t border-neutral-200">
                  {check?.decisions?.map(d => (
                    <tr key={d.key}>
                      <td className="px-3 py-1.5 whitespace-nowrap">{d.date ?? '-'}</td>
                      <td className="px-3 py-1.5 font-mono font-semibold whitespace-nowrap">{d.je_number}</td>
                      <td className="px-3 py-1.5 font-mono">{d.account_code}</td>
                      <td className="px-3 py-1.5">{d.action === 'skipped' ? 'Not a fixed asset' : `${d.action === 'created' ? 'Created' : 'Linked to'} ${d.asset_code}`}</td>
                      <td className="px-3 py-1.5 text-right tabular-nums whitespace-nowrap">{fmtIDR(d.amount)}</td>
                      <td className="px-3 py-1.5 text-right">
                        <button onClick={() => handleUndo(d)} disabled={undoingKey !== null || saving}
                          className="inline-flex items-center gap-1 rounded-lg border border-neutral-300 bg-white px-2 py-1 text-[11px] font-semibold hover:border-neutral-700 disabled:opacity-50">
                          {undoingKey === d.key ? <Loader2 size={11} className="animate-spin" /> : <Undo2 size={11} />} Undo
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {!loading && !error && linkedDisposals.length > 0 && (
            <div className="rounded-lg border border-violet-300 bg-violet-50/50">
              <p className="px-3 pt-2.5 text-xs font-semibold text-violet-900">Linked disposals — assets marked as disposed ({linkedDisposals.length})</p>
              <p className="px-3 pb-2 text-[11px] text-neutral-600">
                These assets were set to <strong>Disposed</strong> from this file (no Fixed Assets journal was created; the GL entry is in the file).
                Undo restores the asset&apos;s previous status and reopens the line. Undo is refused if the asset was changed in Fixed Assets afterwards.
              </p>
              <table data-zafeb-table="data" className="w-full text-xs">
                <tbody className="divide-y divide-violet-200 border-t border-violet-200">
                  {linkedDisposals.map(d => (
                    <tr key={d.key}>
                      <td className="px-3 py-1.5 whitespace-nowrap text-neutral-700">{d.disposal_date ?? d.date ?? '-'}</td>
                      <td className="px-3 py-1.5 font-mono font-semibold text-neutral-900 whitespace-nowrap">{d.je_number}</td>
                      <td className="px-3 py-1.5 text-neutral-800">{d.asset_code || '-'}</td>
                      <td className="px-3 py-1.5 text-right tabular-nums whitespace-nowrap">{fmtIDR(d.amount)}</td>
                      <td className="px-3 py-1.5 text-right">
                        <button
                          onClick={() => handleUndo(d)}
                          disabled={undoingKey !== null || saving}
                          className="inline-flex items-center gap-1 rounded-lg border border-neutral-300 bg-white px-2 py-1 text-[11px] font-semibold text-neutral-800 hover:border-neutral-700 disabled:cursor-not-allowed disabled:opacity-50"
                        >
                          {undoingKey === d.key ? <Loader2 size={11} className="animate-spin" /> : <Undo2 size={11} />} Undo
                        </button>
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
              href="/assets"
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1.5 rounded-lg border border-neutral-300 bg-white px-3 py-1.5 text-xs font-semibold text-neutral-800 shadow-sm hover:border-neutral-700 hover:bg-neutral-50"
            >
              <ExternalLink size={13} /> Open Fixed Assets
            </a>
            <button
              onClick={muat}
              disabled={saving || loading}
              className="inline-flex items-center gap-1.5 rounded-lg border border-neutral-300 bg-white px-3 py-1.5 text-xs font-semibold text-neutral-800 shadow-sm hover:border-neutral-700 hover:bg-neutral-50 disabled:cursor-not-allowed disabled:opacity-50"
            >
              <RefreshCw size={13} className={loading ? 'animate-spin' : ''} /> Re-check
            </button>
          </div>
          <div className="flex items-center gap-2">
            <button onClick={onClose} className="rounded-lg border border-neutral-300 bg-white px-3 py-1.5 text-xs font-semibold text-neutral-800 hover:bg-neutral-100">Close</button>
            <button
              onClick={handleApply}
              disabled={saving || loading || jumlahDipilih === 0}
              className="rounded-lg border border-blue-600 bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white shadow-sm hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {saving ? 'Saving…' : `Apply ${jumlahDipilih > 0 ? `(${jumlahDipilih})` : ''}`.trim()}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

function AssetRow({
  it, value, assets, faDep, depTotal, onChange,
}: {
  it: JeAssetItem;
  value: string;
  assets: JeAssetCheckResult['assets'];
  faDep?: JeAssetCheckResult['fa_depreciation'];
  depTotal: number;
  onChange: (v: string) => void;
}) {
  const saranId = new Set(it.suggestions.map(s => s.id));
  const jenis = JENIS[it.type];
  // Petunjuk efek di register untuk baris disposal yang dihubungkan ke aset (sama dengan syarat backend).
  const asetDipilih = value.startsWith('link:') ? assets.find(a => a.id === value.slice(5)) : undefined;
  let petunjukDisposal: { teks: string; aman: boolean } | null = null;
  if (it.type === 'disposal' && asetDipilih) {
    if (asetDipilih.is_draft) petunjukDisposal = { teks: 'Draft asset — will only be linked, not marked as disposed.', aman: false };
    else if (Math.abs(asetDipilih.cost - it.amount) >= 0.01) petunjukDisposal = { teks: `Credit differs from asset cost (${fmtIDR(asetDipilih.cost)}) — partial disposal, will only be linked.`, aman: false };
    else petunjukDisposal = { teks: `Will mark ${asetDipilih.code} as Disposed${it.date ? ` on ${it.date}` : ''} (you can undo it).`, aman: true };
  }
  // Penyusutan Fixed Assets (Depreciation Run) aset itu di bulan baris ini -- dibandingkan dengan nominal baris.
  const bulan = it.date ? it.date.slice(0, 7) : '';
  const depAset = (id: string) => (it.type === 'depreciation' && bulan ? faDep?.[bulan]?.[id] : undefined);
  const depDipilih = asetDipilih ? depAset(asetDipilih.id) : undefined;
  let petunjukDep: { teks: string; sama: boolean } | null = null;
  if (depDipilih && asetDipilih) {
    const selisih = Math.round((depTotal - depDipilih.amount) * 100) / 100;
    petunjukDep = Math.abs(selisih) < 0.01
      ? { teks: `${asetDipilih.code} already has Fixed Assets depreciation of the same amount for ${bulan} (${depDipilih.journals.join(', ')}) — likely the same transaction.`, sama: true }
      : { teks: `${asetDipilih.code} already has Fixed Assets depreciation of ${fmtIDR(depDipilih.amount)} for ${bulan} (${depDipilih.journals.join(', ')}). The file total for this asset (${fmtIDR(depTotal)}) is ${fmtIDR(Math.abs(selisih))} ${selisih > 0 ? 'higher' : 'lower'}.`, sama: false };
  }
  const labelAset = (a: { id: string; code: string; name: string; cost: number; is_draft: boolean }) =>
    `${a.code} — ${a.name} (${fmtIDR(a.cost)})${a.is_draft ? ' [Draft]' : ''}${'fa_journals' in a && (a as { fa_journals?: string[] }).fa_journals?.length ? ' ⚠ FA journal exists' : ''}${depAset(a.id) ? ` ⚠ FA depreciation ${fmtIDR(depAset(a.id)!.amount)}` : ''}`;
  return (
    <tr className="align-top">
      <td className="px-3 py-2 whitespace-nowrap text-neutral-700">{it.date ?? '-'}</td>
      <td className="px-3 py-2 font-mono font-semibold text-neutral-900 whitespace-nowrap">{it.je_number}</td>
      <td className="px-3 py-2 text-neutral-800">
        <span className="font-mono font-semibold">{it.account_code}</span>
        {it.account_name && <span className="block text-[11px] text-neutral-500">{it.account_name}</span>}
      </td>
      <td className="px-3 py-2 whitespace-nowrap">
        <span className={`inline-flex rounded-full border px-2 py-0.5 text-[11px] font-medium ${jenis.cls}`}>{jenis.label}</span>
      </td>
      <td className="max-w-[260px] px-3 py-2 text-neutral-700">
        {it.description || <span className="text-neutral-400">-</span>}
        {it.warnings.map((w, i) => (
          <span key={i} className="mt-1 flex items-start gap-1 rounded border border-amber-300 bg-amber-50 px-1.5 py-1 text-[11px] text-amber-900">
            <AlertTriangle size={11} className="mt-0.5 shrink-0" /> {w}
          </span>
        ))}
      </td>
      <td className="px-3 py-2 text-right tabular-nums whitespace-nowrap">{fmtIDR(it.amount)}</td>
      <td className="px-3 py-2">
        <ZafebSelect
          value={value}
          onChange={e => onChange(e.target.value)}
          className="w-full rounded-lg border border-neutral-300 bg-white px-2 py-1.5 text-xs text-neutral-900 focus:outline-none focus:ring-2 focus:ring-blue-600/30"
        >
          <option value="">— Decide later —</option>
          {it.suggestions.length > 0 && (
            <optgroup label="Suggested assets">
              {it.suggestions.map(s => <option key={`s-${s.id}`} value={`link:${s.id}`}>{labelAset(s)}</option>)}
            </optgroup>
          )}
          {assets.filter(a => !saranId.has(a.id)).length > 0 && (
            <optgroup label="Link to another asset">
              {assets.filter(a => !saranId.has(a.id)).map(a => <option key={a.id} value={`link:${a.id}`}>{labelAset(a)}</option>)}
            </optgroup>
          )}
          <optgroup label="Other">
            {it.type === 'acquisition' && <option value={CREATE}>+ Create new asset (Draft)</option>}
            <option value={NOT_FA}>Not a fixed asset / ignore</option>
          </optgroup>
        </ZafebSelect>
        {petunjukDep && (
          <span className="mt-1 flex items-start gap-1 rounded border border-amber-300 bg-amber-50 px-1.5 py-1 text-[11px] text-amber-900">
            <AlertTriangle size={11} className="mt-0.5 shrink-0" /> {petunjukDep.teks}
          </span>
        )}
        {petunjukDisposal && (
          <span className={`mt-1 block text-[11px] ${petunjukDisposal.aman ? 'font-medium text-violet-800' : 'text-neutral-500'}`}>{petunjukDisposal.teks}</span>
        )}
      </td>
    </tr>
  );
}
