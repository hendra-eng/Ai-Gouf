'use client';

// Upload invoice / bill yang belum lunas per saldo awal. Tidak ada jurnal baru: nilainya sudah ada di jurnal Opening Balance.
// Pembayaran di jurnal yang menyebut nomornya terpasang sendiri. Backend: modules/finance/opening_items_v1.py.

import React, { useState } from 'react';
import { toast } from 'sonner';
import { CheckCircle2, Loader2 } from 'lucide-react';
import ZafebSelect from '@/components/shared/ZafebSelect';
import { jamak, listThCls, peringatanCls, toneSelisih, UploadDrop, UploadFigures, UploadHistory, UploadProblems, useFilePicker } from '@/components/shared/ListUploadParts';
import { fetchOpeningUploads, openingTemplateUrl, previewOpening, removeOpeningUpload, saveOpening, type OpeningPreview, type OpeningUpload } from '@/lib/controlStore';
import { fmtDate, rupiah, useArApData, type SideConfig } from '@/lib/receivablesPayablesStore';
import { btnOutline, btnPrimary, btnSmall, inputCls } from './arapSalesUi';
import { Dialog } from './JournalItemDialogs';

const BATAS_TAMPIL = 300;

export default function OpeningListUpload({ cfg, clientId, onClose }: { cfg: SideConfig; clientId: string; onClose: () => void }) {
  const satu = cfg.doc.toLowerCase(), banyak = cfg.docs.toLowerCase();
  const riwayat = useArApData<OpeningUpload[]>(`opening:${cfg.side}:${clientId}`, s => fetchOpeningUploads(cfg.side, clientId, s), []);
  const [file, setFile] = useState<File | null>(null);
  const [data, setData] = useState<OpeningPreview | null>(null);
  const [sheets, setSheets] = useState<string[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selesai, setSelesai] = useState<{ created: number; updated: number; unchanged: number } | null>(null);
  const [daftar, setDaftar] = useState(false);

  const baca = async (f: File, sheet?: string) => {
    setBusy('read'); setError(null); setFile(f);
    try {
      const d = await previewOpening(cfg.side, clientId, f, sheet);
      if (d.sheets) setSheets(d.sheets);
      setData(d);
    } catch (e) { setError((e as Error).message); if (!sheet) setData(null); } finally { setBusy(null); }
  };
  const pilih = useFilePicker(f => void baca(f), `Opening ${banyak} file`);
  const isi = (data?.counts.new ?? 0) + (data?.counts.update ?? 0);
  const simpan = async () => {
    if (!data) return;
    setBusy('save');
    try { setSelesai((await saveOpening(cfg.side, clientId, data)).data); } catch (e) { toast.error((e as Error).message); } finally { setBusy(null); }
  };
  const batalkan = async (id: string) => {
    const u = riwayat.data.find(x => x.id === id);
    if (!u || !window.confirm(`Remove ${jamak(u.count, satu)} added from ${u.file_name}? Journals are not affected.`)) return;
    setBusy(id);
    try { toast.success((await removeOpeningUpload(clientId, id)).message); } catch (e) { toast.error((e as Error).message); } finally { setBusy(null); }
  };

  if (selesai && data) {
    return (
      <Dialog title={`Opening ${banyak} saved`} onClose={onClose}>
        <p className="flex items-center gap-2 text-sm font-semibold text-neutral-900"><CheckCircle2 size={18} className="shrink-0 text-emerald-600" />
          {[selesai.created && `${jamak(selesai.created, satu)} added`, selesai.updated && `${jamak(selesai.updated, satu)} updated`, selesai.unchanged && `${jamak(selesai.unchanged, satu)} unchanged`].filter(Boolean).join(', ')}</p>
        <p className="mt-3 max-w-[75ch] text-sm text-neutral-700">{data.matched_payments ? `${jamak(data.matched_payments, cfg.settle.toLowerCase())} from journals, ${rupiah(data.matched_amount)}, matched to these ${banyak} automatically.` : `No ${cfg.settle.toLowerCase()} in the journals mentions these ${satu} numbers yet.`}</p>
        {Math.abs(data.difference) >= 1 && <p className="mt-2 max-w-[75ch] text-sm text-neutral-700">{rupiah(data.difference)} of the opening balance still has no {banyak}. Upload the rest whenever you have it.</p>}
      </Dialog>
    );
  }

  return (
    <Dialog wide={!!data} title={`Upload opening ${banyak}`} onClose={onClose}
      description={`The ${banyak} that were not fully paid when the opening balance was made. No journal is made, because the total is already recorded.`}
      footer={data && <>
        <button type="button" disabled={!!busy} onClick={pilih.open} className={btnOutline}>Choose another file</button>
        <button type="button" disabled={!!busy || !isi} onClick={simpan} className={btnPrimary}>{busy === 'save' && <Loader2 size={14} className="animate-spin" />} {isi ? `Save ${jamak(isi, satu)}` : 'Nothing to save'}</button>
      </>}>
      {pilih.input}
      {error && <p role="alert" className="mb-3 rounded-lg border border-rose-300 bg-rose-50 px-3 py-2 text-rose-800">{error}</p>}
      {!data ? (
        <div className="space-y-5">
          <UploadDrop busy={!!busy} reading={busy === 'read' ? file?.name ?? 'the file' : null} onOpen={pilih.open} onFile={f => void baca(f)} templateUrl={openingTemplateUrl(cfg.side)}
            hint={`One row per ${satu}: ${cfg.party.toLowerCase()} name, ${satu} number, date, and the amount still unpaid. You see the result before anything is saved.`} />
          <UploadHistory busyId={busy} disabled={!!busy} onRemove={id => void batalkan(id)}
            items={riwayat.data.map(u => ({ id: u.id, name: u.file_name, detail: `${jamak(u.count, satu)}, ${rupiah(u.amount)}`, created_at: u.created_at, created_by_name: u.created_by_name }))} />
        </div>
      ) : (
        <div className={`space-y-4 ${busy === 'read' ? 'pointer-events-none opacity-50' : ''}`}>
          <div className="flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
            <div>
              <p className="text-sm font-semibold text-neutral-900">{jamak(data.items.length, satu)} found in {data.file_name}</p>
              <p className="text-neutral-600">{[data.counts.new && `${data.counts.new.toLocaleString('id-ID')} new`, data.counts.update && `${data.counts.update.toLocaleString('id-ID')} changed`, data.counts.same && `${data.counts.same.toLocaleString('id-ID')} already saved`].filter(Boolean).join(', ')}</p>
            </div>
            {sheets.length > 1 && (
              <label className="block w-52"><span className="mb-1 block font-medium">Sheet</span>
                <ZafebSelect value={data.sheet} onChange={e => file && void baca(file, e.target.value)} className={inputCls}>{sheets.map(s => <option key={s} value={s}>{s}</option>)}</ZafebSelect></label>
            )}
          </div>
          <UploadFigures items={[
            { label: `Opening balance on ${fmtDate(data.as_of)}`, value: rupiah(data.ledger) },
            { label: data.already_there_count ? `This file and ${data.already_there_count.toLocaleString('id-ID')} saved before` : `${cfg.docs} in this file`, value: rupiah(data.total + data.already_there) },
            { label: 'Difference', value: rupiah(data.difference), tone: toneSelisih(data.difference) },
          ]} />
          <p className="text-sm text-neutral-800">{data.matched_payments ? <><b>{jamak(data.matched_payments, cfg.settle.toLowerCase())}</b> already in the journals, {rupiah(data.matched_amount)}, will be matched to these {banyak}.</> : `No ${cfg.settle.toLowerCase()} in the journals mentions these ${satu} numbers.`}</p>
          {Math.abs(data.difference) >= 1 && <p className={peringatanCls}>The list does not add up to the opening balance. You can save it now and upload the missing {banyak} later, but ask the client what the difference is.</p>}
          {data.no_name > 0 && <p className="text-neutral-700">{jamak(data.no_name, satu)} {data.no_name === 1 ? 'has' : 'have'} no {cfg.party.toLowerCase()} name. You can add the names later.</p>}
          <UploadProblems problems={data.problems} count={data.problem_count}>Fix them in Excel and upload the file again.</UploadProblems>
          <button type="button" aria-expanded={daftar} onClick={() => setDaftar(x => !x)} className={btnSmall}>{daftar ? `Hide the ${banyak}` : `Show the ${banyak}`}</button>
          {daftar && (
            <div className="max-h-80 overflow-auto">
              <table className="w-full min-w-[720px]">
                <thead className="sticky top-0"><tr>{[cfg.party, `${cfg.doc} No.`, 'Date', 'Due date', 'Unpaid', ''].map((x, i) => <th key={i} className={`${listThCls} ${i === 4 ? 'text-right' : 'text-left'}`}>{x}</th>)}</tr></thead>
                <tbody>{data.items.slice(0, BATAS_TAMPIL).map(i => (
                  <tr key={i.row} className="border-b border-neutral-200">
                    <td className="max-w-[240px] truncate px-3 py-1.5" title={i.party}>{i.party || '—'}</td><td className="px-3 py-1.5">{i.number}</td>
                    <td className="whitespace-nowrap px-3 py-1.5">{fmtDate(i.date)}</td><td className="whitespace-nowrap px-3 py-1.5">{i.due_date ? fmtDate(i.due_date) : '—'}</td>
                    <td className="whitespace-nowrap px-3 py-1.5 text-right tabular-nums">{rupiah(i.amount)}</td><td className="px-3 py-1.5 text-neutral-600">{i.action === 'new' ? 'New' : i.action === 'update' ? 'Changed' : 'Saved'}</td>
                  </tr>
                ))}</tbody>
              </table>
              {data.items.length > BATAS_TAMPIL && <p className="py-2 text-neutral-600">Showing the first {BATAS_TAMPIL} of {data.items.length.toLocaleString('id-ID')}.</p>}
            </div>
          )}
        </div>
      )}
    </Dialog>
  );
}
