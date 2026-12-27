'use client';

// Upload daftar aset (Excel) ke Asset Register sekaligus. Tidak membuat jurnal: harga dan penyusutannya sudah ada di
// pembukuan, jadi yang ditampilkan sebelum menyimpan adalah perbandingannya dengan Trial Balance.
// Backend: modules/assets_and_equity/asset_import_v1.py.

import React, { useMemo, useRef, useState } from 'react';
import { toast } from 'sonner';
import { CheckCircle2, FileSpreadsheet, Loader2, Trash2 } from 'lucide-react';
import ZafebSelect from '@/components/shared/ZafebSelect';
import { Dialog } from '@/components/arap/JournalItemDialogs';
import { btnOutline, btnPrimary, btnSmall, inputCls } from '@/components/arap/arapSalesUi';
import { AccountSelect, isAccumAccount, isDepExpense } from '@/components/shared/moduleUi';
import { fmtDate, rupiah } from '@/lib/receivablesPayablesStore';
import { kodeAkun, useKodeAkun } from '@/lib/accountCode';
import {
  fetchAssetListUploads, fetchFaAccounts, lifeLabel, previewAssetList, removeAssetListUpload, saveAssetList, useFaData,
  type AssetListGroup, type AssetListPreview, type AssetListResult, type AssetListRow, type AssetListUploadLog, type CoaAccount, type GroupAccounts,
} from '@/lib/fixedAssetsStore';

const jamak = (n: number, s = 'asset') => `${n.toLocaleString('id-ID')} ${s}${n === 1 ? '' : 's'}`;
const thCls = 'border-y border-neutral-800 bg-neutral-300 px-3 py-2 font-bold text-black';
const AKSI: Record<AssetListRow['action'], string> = { new: 'New', update: 'Updated', same: 'No change', keep: 'Kept as is' };
const beda = (file: number, tb: number | null) => (tb === null ? null : Math.round((file - tb) * 100) / 100);

function Selisih({ v }: { v: number | null }) {
  if (v === null) return <span className="text-neutral-500">—</span>;
  return <span className={Math.abs(v) >= 1 ? 'text-rose-600' : 'text-emerald-700'}>{Math.abs(v) < 1 ? 'Rp 0' : rupiah(v)}</span>;
}

export default function AssetListUpload({ clientId, onClose, onOpenRegister }: { clientId: string; onClose: () => void; onOpenRegister: () => void }) {
  useKodeAkun();
  const input = useRef<HTMLInputElement>(null);
  const akun = useFaData<CoaAccount[]>(`acc:${clientId}`, s => fetchFaAccounts(clientId, s), []);
  const riwayat = useFaData<AssetListUploadLog[]>(`uploads:${clientId}`, s => fetchAssetListUploads(clientId, s), []);
  const [file, setFile] = useState<File | null>(null);
  const [data, setData] = useState<AssetListPreview | null>(null);
  const [sheets, setSheets] = useState<string[]>([]);
  const [pilih, setPilih] = useState<Record<string, GroupAccounts>>({});
  const [busy, setBusy] = useState<'read' | 'save' | string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [hasil, setHasil] = useState<AssetListResult | null>(null);
  const [ubahAkun, setUbahAkun] = useState(false);
  const [daftar, setDaftar] = useState(false);

  const baca = async (f: File, sheet?: string, asOf?: string) => {
    setBusy('read'); setError(null); setFile(f);
    try {
      const d = await previewAssetList(clientId, f, sheet, asOf);
      if (d.sheets) setSheets(d.sheets);
      setData(d);
      setPilih(Object.fromEntries(d.groups.map(g => [g.key, {
        asset_coa_id: g.asset_account?.id ?? null, accum_coa_id: g.accum_account?.id ?? null, expense_coa_id: g.expense_account?.id ?? null,
      }])));
    } catch (e) { setError((e as Error).message); if (!sheet && !asOf) setData(null); } finally { setBusy(null); }
  };

  const kurang = (g: AssetListGroup) => { const p = pilih[g.key]; return !p?.asset_coa_id || (g.depreciable && (!p.accum_coa_id || !p.expense_coa_id)); };
  const adaKurang = !!data?.groups.some(kurang);
  const total = useMemo(() => {
    const g = data?.groups ?? [];
    const jml = (f: (x: AssetListGroup) => number | null) => (g.some(x => f(x) === null) ? null : g.reduce((n, x) => n + (f(x) ?? 0), 0));
    return { cost: jml(x => x.cost) ?? 0, tbCost: jml(x => x.ledger_cost), accum: jml(x => x.accumulated) ?? 0, tbAccum: jml(x => x.ledger_accumulated) };
  }, [data]);
  const isi = (data?.counts.new ?? 0) + (data?.counts.update ?? 0);

  const simpan = async () => {
    if (!data?.as_of) return;
    setBusy('save');
    try {
      setHasil((await saveAssetList(clientId, data, data.as_of, pilih)).data);
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(null); }
  };
  const batalkan = async (u: AssetListUploadLog) => {
    if (!window.confirm(`Remove ${jamak(u.assets)} added from ${u.file_name}? Journals are not affected.`)) return;
    setBusy(u.id);
    try { toast.success((await removeAssetListUpload(clientId, u.id)).message); } catch (e) { toast.error((e as Error).message); } finally { setBusy(null); }
  };
  const setAkun = (key: string, k: keyof GroupAccounts, v: string | null) => setPilih(p => ({ ...p, [key]: { ...p[key], [k]: v } }));

  if (hasil) {
    return (
      <Dialog title="Asset list saved" onClose={onClose} footer={<button type="button" onClick={onOpenRegister} className={btnPrimary}>Open Asset Register</button>}>
        <p className="flex items-center gap-2 text-sm font-semibold text-neutral-900"><CheckCircle2 size={18} className="shrink-0 text-emerald-600" />
          {[hasil.created && `${jamak(hasil.created)} added`, hasil.updated && `${jamak(hasil.updated)} updated`, hasil.unchanged && `${jamak(hasil.unchanged)} unchanged`, hasil.kept && `${jamak(hasil.kept)} kept as is`].filter(Boolean).join(', ')}
        </p>
        <p className="mt-3 max-w-[75ch] text-sm text-neutral-700">Depreciation up to {fmtDate(hasil.as_of)} is already included, so the app will not depreciate those months again.</p>
        <p className="mt-2 max-w-[75ch] text-sm text-neutral-700">Record each following month once: with Run Depreciation here, or in the journal file you upload in Journal Entry. If it is in the journal file, upload the updated asset list again afterwards.</p>
      </Dialog>
    );
  }

  return (
    <Dialog wide={!!data} title="Upload asset list" onClose={onClose}
      description="Fills the Asset Register from an Excel file. No journal is made, because the cost and depreciation are already recorded."
      footer={data && (
        <>
          <button type="button" disabled={!!busy} onClick={() => input.current?.click()} className={btnOutline}>Choose another file</button>
          <button type="button" disabled={!!busy || !data.as_of || adaKurang || !isi} onClick={simpan} className={btnPrimary}>
            {busy === 'save' && <Loader2 size={14} className="animate-spin" />} {isi ? `Save ${jamak(isi)}` : 'Nothing to save'}
          </button>
        </>
      )}>
      <input ref={input} type="file" accept=".xlsx,.xlsm" className="hidden" aria-label="Asset list file"
        onChange={e => { const f = e.target.files?.[0]; e.target.value = ''; if (f) void baca(f); }} />
      {error && <p role="alert" className="mb-3 rounded-lg border border-rose-300 bg-rose-50 px-3 py-2 text-rose-800">{error}</p>}

      {!data ? (
        <div className="space-y-5">
          <button type="button" disabled={!!busy} onClick={() => input.current?.click()} onDragOver={e => e.preventDefault()}
            onDrop={e => { e.preventDefault(); const f = e.dataTransfer.files?.[0]; if (f && !busy) void baca(f); }}
            className="flex w-full flex-col items-center gap-2 rounded-lg border-2 border-dashed border-neutral-400 px-4 py-9 text-center transition-colors hover:border-neutral-800 hover:bg-neutral-50">
            {busy === 'read' ? <Loader2 size={24} className="animate-spin text-neutral-700" /> : <FileSpreadsheet size={24} className="text-neutral-700" />}
            <span className="text-sm font-semibold text-neutral-900">{busy === 'read' ? `Reading ${file?.name ?? 'the file'}…` : 'Choose the Excel file, or drop it here'}</span>
            <span className="max-w-[60ch] text-neutral-600">The client&apos;s full workbook is fine. The app finds the asset list sheet by itself and shows the result before anything is saved.</span>
          </button>
          {riwayat.data.length > 0 && (
            <div>
              <h4 className="mb-1 text-xs font-semibold text-neutral-900">Earlier uploads</h4>
              <ul className="divide-y divide-neutral-200 border-y border-neutral-200">
                {riwayat.data.map(u => (
                  <li key={u.id} className="flex flex-wrap items-center justify-between gap-3 py-2">
                    <span className="min-w-0"><span className="font-medium text-neutral-900">{u.file_name}</span>
                      <span className="block text-neutral-500">{jamak(u.assets)}, {rupiah(u.cost)}, {fmtDate(u.created_at.slice(0, 10))}{u.created_by_name ? ` by ${u.created_by_name}` : ''}</span></span>
                    <button type="button" disabled={!!busy} onClick={() => batalkan(u)} className={`${btnSmall} text-rose-700`}>
                      {busy === u.id ? <Loader2 size={13} className="animate-spin" /> : <Trash2 size={13} />} Remove</button>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      ) : (
        <div className={`space-y-4 ${busy === 'read' ? 'pointer-events-none opacity-50' : ''}`}>
          <div className="flex flex-wrap items-end gap-x-6 gap-y-3">
            <div className="min-w-[14rem] flex-1">
              <p className="text-sm font-semibold text-neutral-900">{jamak(data.assets.length)} found in {data.file_name}</p>
              <p className="text-neutral-600">{(Object.keys(AKSI) as AssetListRow['action'][]).filter(k => data.counts[k]).map(k => `${data.counts[k].toLocaleString('id-ID')} ${AKSI[k].toLowerCase()}`).join(', ')}</p>
            </div>
            {sheets.length > 1 && (
              <label className="block w-52"><span className="mb-1 block font-medium">Sheet</span>
                <ZafebSelect value={data.sheet} onChange={e => file && baca(file, e.target.value)} className={inputCls}>{sheets.map(s => <option key={s} value={s}>{s}</option>)}</ZafebSelect></label>
            )}
            <label className="block"><span className="mb-1 block font-medium">Depreciation recorded up to</span>
              {data.as_of_detected ? <span className="block py-1.5 font-semibold text-neutral-900">{fmtDate(data.as_of ?? '')}</span>
                : <input type="date" value={data.as_of ?? ''} onChange={e => e.target.value && file && baca(file, data.sheet, e.target.value)} className={inputCls} />}</label>
          </div>
          {!data.as_of && <p className="rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-amber-900">The file does not say up to which month the depreciation is counted. Choose the last day of that month.</p>}
          {!data.has_accumulated && <p className="rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-amber-900">The sheet has no accumulated depreciation column, so accumulated depreciation is saved as Rp 0.</p>}

          <div className="overflow-x-auto">
            <table className="w-full min-w-[860px] tabular-nums">
              <thead><tr className="text-right">
                <th className={`${thCls} text-left`}>Account</th><th className={thCls}>Assets</th><th className={thCls}>Cost in file</th><th className={thCls}>Difference</th>
                <th className={thCls}>Depreciation in file</th><th className={thCls}>Difference</th>
              </tr></thead>
              <tbody>
                {data.groups.map(g => (
                  <React.Fragment key={g.key}>
                    <tr className="border-b border-neutral-200 text-right">
                      <td className="px-3 py-2 text-left font-medium text-neutral-900">{g.asset_account ? `${kodeAkun(g.asset_account.code)} ${g.asset_account.name}` : <span className="text-rose-700">{g.key} {g.type}: choose the account</span>}</td>
                      <td className="px-3 py-2">{g.count.toLocaleString('id-ID')}</td>
                      <td className="whitespace-nowrap px-3 py-2">{rupiah(g.cost)}</td><td className="whitespace-nowrap px-3 py-2"><Selisih v={pilih[g.key]?.asset_coa_id === g.asset_account?.id ? beda(g.cost, g.ledger_cost) : null} /></td>
                      <td className="whitespace-nowrap px-3 py-2">{rupiah(g.accumulated)}</td><td className="whitespace-nowrap px-3 py-2"><Selisih v={pilih[g.key]?.accum_coa_id === g.accum_account?.id ? beda(g.accumulated, g.ledger_accumulated) : null} /></td>
                    </tr>
                    {(ubahAkun || kurang(g)) && (
                      <tr className="border-b border-neutral-300 bg-neutral-50"><td colSpan={6} className="px-3 py-2.5">
                        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                          <label className="block"><span className="mb-1 block font-medium">Asset account</span>
                            <AccountSelect accounts={akun.data} value={pilih[g.key]?.asset_coa_id} onChange={v => setAkun(g.key, 'asset_coa_id', v)} filter={a => (a.classification || '').toUpperCase() === 'ASSET' && !isAccumAccount(a)} /></label>
                          <label className="block"><span className="mb-1 block font-medium">Accumulated depreciation</span>
                            <AccountSelect accounts={akun.data} value={pilih[g.key]?.accum_coa_id} onChange={v => setAkun(g.key, 'accum_coa_id', v)} filter={a => isAccumAccount(a) && (a.classification || '').toUpperCase() === 'ASSET'} /></label>
                          <label className="block"><span className="mb-1 block font-medium">Depreciation expense</span>
                            <AccountSelect accounts={akun.data} value={pilih[g.key]?.expense_coa_id} onChange={v => setAkun(g.key, 'expense_coa_id', v)} filter={isDepExpense} /></label>
                        </div>
                      </td></tr>
                    )}
                  </React.Fragment>
                ))}
                <tr className="border-b-2 border-neutral-800 text-right font-bold text-neutral-900">
                  <td className="px-3 py-2 text-left">Total</td><td className="px-3 py-2">{data.assets.length.toLocaleString('id-ID')}</td>
                  <td className="whitespace-nowrap px-3 py-2">{rupiah(total.cost)}</td><td className="whitespace-nowrap px-3 py-2"><Selisih v={beda(total.cost, total.tbCost)} /></td>
                  <td className="whitespace-nowrap px-3 py-2">{rupiah(total.accum)}</td><td className="whitespace-nowrap px-3 py-2"><Selisih v={beda(total.accum, total.tbAccum)} /></td>
                </tr>
              </tbody>
            </table>
          </div>
          <p className="text-neutral-600">Difference compares the file with the Trial Balance{data.as_of ? ` on ${fmtDate(data.as_of)}` : ''}. You can save even when it is not zero.</p>

          <ul className="space-y-1 text-neutral-700">
            {data.groups.filter(g => g.name_mismatch).map(g => <li key={g.key}>{jamak(g.name_mismatch)} use account number {g.key}, but the type name in the file belongs to another account. The account number is used.</li>)}
            {data.counts.keep > 0 && <li>{jamak(data.counts.keep)} already have depreciation, a journal, or a disposal in the app, so they are not changed.</li>}
            {data.not_in_file > 0 && <li>{jamak(data.not_in_file)} in the Asset Register are not in this file. They stay in the register.</li>}
            {data.problem_count > 0 && (
              <li className="text-rose-800"><b>{jamak(data.problem_count, 'row')} cannot be saved.</b> Fix them in Excel and upload again:
                <ul className="mt-1 max-h-32 overflow-y-auto pl-4">{data.problems.map(p => <li key={p.row}>Row {p.row}, {p.name}: {p.reason}</li>)}</ul></li>
            )}
          </ul>
          <div className="flex flex-wrap gap-2">
            <button type="button" aria-expanded={daftar} onClick={() => setDaftar(x => !x)} className={btnSmall}>{daftar ? 'Hide the assets' : 'Show the assets'}</button>
            <button type="button" aria-expanded={ubahAkun} onClick={() => setUbahAkun(x => !x)} className={btnSmall}>{ubahAkun ? 'Hide the accounts' : 'Check the accounts'}</button>
          </div>
          {daftar && (
            <div className="max-h-80 overflow-auto border-y border-neutral-300">
              <table className="w-full min-w-[860px]">
                <thead className="sticky top-0 bg-white text-left"><tr className="border-b border-neutral-800">{['Asset', 'Location', 'Purchased', 'Useful life', 'Cost', 'Depreciation', ''].map((x, i) => <th key={i} className={`px-3 py-2 ${i === 4 || i === 5 ? 'text-right' : ''}`}>{x}</th>)}</tr></thead>
                <tbody>{data.assets.map(a => (
                  <tr key={a.row} className="border-b border-neutral-200">
                    <td className="max-w-[260px] truncate px-3 py-1.5" title={a.name}>{a.name}</td><td className="max-w-[150px] truncate px-3 py-1.5">{a.location || '—'}</td>
                    <td className="whitespace-nowrap px-3 py-1.5">{fmtDate(a.purchase_date)}</td><td className="whitespace-nowrap px-3 py-1.5">{lifeLabel(a.life_months)}</td>
                    <td className="whitespace-nowrap px-3 py-1.5 text-right tabular-nums">{rupiah(a.cost)}</td><td className="whitespace-nowrap px-3 py-1.5 text-right tabular-nums">{rupiah(a.accumulated)}</td>
                    <td className="whitespace-nowrap px-3 py-1.5 text-neutral-600">{AKSI[a.action]}</td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </Dialog>
  );
}
