'use client';

// Melengkapi rincian saldo awal AR / AP dari data yang ada: daftar invoice, buku besar akun piutang / hutang, atau pembayaran di jurnal.
// Tidak ada jurnal baru: nilainya sudah ada di jurnal Opening Balance. Data yang lebih lengkap menggantikan yang dibuat aplikasi.
// Backend: modules/finance/opening_items_v1.py.

import React, { useState } from 'react';
import { toast } from 'sonner';
import { CheckCircle2, Loader2, Sparkles } from 'lucide-react';
import ZafebSelect from '@/components/shared/ZafebSelect';
import { jamak, listThCls, peringatanCls, toneSelisih, UploadDrop, UploadFigures, UploadHistory, UploadProblems, UploadRule, useFilePicker } from '@/components/shared/ListUploadParts';
import {
  ControlError, fetchOpeningSummary, fetchOpeningUploads, openingTemplateUrl, previewFromJournals, previewOpening, removeOpeningUpload, saveOpening,
  type OpeningPreview, type OpeningSaved, type OpeningSource, type OpeningSummary, type OpeningUpload,
} from '@/lib/controlStore';
import { fmtDate, rupiah, useArApData, type SideConfig } from '@/lib/receivablesPayablesStore';
import LedgerCompareView from '@/components/control/LedgerCompareView';
import { btnOutline, btnPrimary, btnSmall, inputCls } from './arapSalesUi';
import { Dialog } from './JournalItemDialogs';
import DataToCheckDialog from './DataToCheckDialog';

const BATAS_TAMPIL = 300;
const angka = (n: number) => n.toLocaleString('id-ID');

export default function OpeningListUpload({ cfg, clientId, onClose }: { cfg: SideConfig; clientId: string; onClose: () => void }) {
  const satu = cfg.doc.toLowerCase(), banyak = cfg.docs.toLowerCase(), bayar = cfg.settle.toLowerCase(), akunnya = cfg.side === 'ar' ? 'receivable' : 'payable';
  const ASAL: Record<OpeningSource, string> = { file: 'from a list', ledger: 'from the ledger', journal: 'from the journals' };
  const riwayat = useArApData<OpeningUpload[]>(`opening:${cfg.side}:${clientId}`, s => fetchOpeningUploads(cfg.side, clientId, s), []);
  const ringkas = useArApData<OpeningSummary | null>(`opening-sum:${cfg.side}:${clientId}`, s => fetchOpeningSummary(cfg.side, clientId, s), null);
  const [file, setFile] = useState<File | null>(null);
  const [data, setData] = useState<OpeningPreview | null>(null);
  const [sheets, setSheets] = useState<string[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<{ text: string; ai: boolean } | null>(null);
  const [selesai, setSelesai] = useState<OpeningSaved | null>(null);
  const [daftar, setDaftar] = useState(false);
  const [cek, setCek] = useState(false);
  const [sama, setSama] = useState<Record<number, boolean>>({});
  /** Tagihan yang nilainya kosong ikut disimpan sebagai (-), atau ditinggalkan karena sebenarnya sudah lunas. */
  const [tanpaNilai, setTanpaNilai] = useState(true);

  const tampilkan = (d: OpeningPreview) => { setData(d); setTanpaNilai(true); setSama({}); setDaftar(false); };
  const baca = async (f: File, o: { sheet?: string; ai?: boolean } = {}) => {
    setBusy(o.ai ? 'ai' : 'read'); setError(null); setFile(f);
    try {
      const d = await previewOpening(cfg.side, clientId, f, o);
      if (!o.sheet) setSheets(d.sheets ?? []);
      tampilkan(d);
    } catch (e) {
      setError({ text: (e as Error).message, ai: e instanceof ControlError && e.code === 'NO_LIST' && !!e.detail?.ai });
      if (!o.sheet) setData(null);
    } finally { setBusy(null); }
  };
  const dariJurnal = async () => {
    setBusy('journal'); setError(null); setSheets([]); setFile(null);
    try { tampilkan(await previewFromJournals(cfg.side, clientId)); } catch (e) { setError({ text: (e as Error).message, ai: false }); } finally { setBusy(null); }
  };
  const pilih = useFilePicker(f => void baca(f), `Opening ${banyak} file`);
  const c = data?.counts, tinggal = (i: OpeningPreview['items'][number]) => !tanpaNilai && i.amount === null,
    isi = data?.items.filter(i => ['new', 'update', 'ask'].includes(i.action) && !tinggal(i)).length ?? 0, tanya = data?.items.map((i, n) => ({ i, n })).filter(x => x.i.action === 'ask') ?? [];
  const kosong = data?.items.filter(i => i.action !== 'keep' && (!i.number || !i.date || i.amount === null)).length ?? 0;
  const simpan = async () => {
    if (!data) return;
    setBusy('save');
    try { setSelesai((await saveOpening(cfg.side, clientId, data, sama, i => !tinggal(i))).data); } catch (e) { toast.error((e as Error).message); } finally { setBusy(null); }
  };
  const batalkan = async (id: string) => {
    const u = riwayat.data.find(x => x.id === id);
    if (!u || !window.confirm(`Remove ${jamak(u.count, satu)} added from ${u.file_name}? Journals are not affected.`)) return;
    setBusy(id);
    try { toast.success((await removeOpeningUpload(clientId, id)).message); } catch (e) { toast.error((e as Error).message); } finally { setBusy(null); }
  };

  if (cek) return <DataToCheckDialog cfg={cfg} clientId={clientId} onClose={onClose} onBack={selesai ? undefined : () => setCek(false)} />;

  if (selesai && data) {
    const perlu = data.reading?.to_check ?? 0;
    return (
      <Dialog title={`Opening ${banyak} saved`} onClose={onClose} footer={perlu > 0 && <button type="button" onClick={() => setCek(true)} className={btnPrimary}>Check {jamak(perlu, 'line')}</button>}>
        <p className="flex items-center gap-2 text-sm font-semibold text-neutral-900"><CheckCircle2 size={18} className="shrink-0 text-emerald-600" />
          {[selesai.created && `${jamak(selesai.created, satu)} added`, selesai.updated && `${jamak(selesai.updated, satu)} replaced with the new data`, selesai.removed && `${angka(selesai.removed)} no longer needed`,
            selesai.unchanged && `${angka(selesai.unchanged)} unchanged`, selesai.kept && `${angka(selesai.kept)} kept, the saved data is more complete`].filter(Boolean).join(', ')}</p>
        <p className="mt-3 max-w-[75ch] text-sm text-neutral-700">{data.matched_payments ? `${jamak(data.matched_payments, bayar)} from journals, ${rupiah(data.matched_amount)}, matched to these ${banyak} automatically.` : `No ${bayar} in the journals mentions these ${satu} numbers yet.`}</p>
        {Math.abs(data.difference) < 1 ? <p className="mt-2 max-w-[75ch] text-sm text-neutral-700">The {banyak} now add up to the opening balance.</p>
          : data.difference > 0 && <p className="mt-2 max-w-[75ch] text-sm text-neutral-700">{rupiah(data.difference)} of the opening balance still has no {banyak}. Upload more data whenever you have it. {cfg.docs} with the same number are replaced, not added twice.</p>}
      </Dialog>
    );
  }

  const r = ringkas.data;
  const sumber = data?.source === 'journal' && data.balances === data.items.length ? `${jamak(data.items.length, 'opening balance')}, one for each ${cfg.party.toLowerCase()}` : data?.source === 'journal' ? `${jamak(data.items.length, satu)} found in the ${bayar}s` : data?.source === 'ledger' ? `${jamak(data.items.length, 'open line')} worked out from the ledger in ${data.file_name}` : `${jamak(data?.items.length ?? 0, satu)} found in ${data?.file_name}`;
  return (
    <Dialog wide={!!data} title={data ? `Check the opening ${banyak}` : `Complete the ${cfg.title.toLowerCase()} data`} onClose={onClose}
      description={`The ${banyak} that were not fully paid when the opening balance was made. No journal is made, because the total is already recorded.`}
      footer={data && <>
        <button type="button" disabled={!!busy} onClick={() => { setData(null); setError(null); }} className={btnOutline}>Back</button>
        <button type="button" disabled={!!busy || !isi} onClick={simpan} className={btnPrimary}>{busy === 'save' && <Loader2 size={14} className="animate-spin" />} {isi ? `Save ${jamak(isi, data.balances && data.balances === data.items.length ? 'balance' : satu)}` : 'Nothing to save'}</button>
      </>}>
      {pilih.input}
      {error && (
        <div role="alert" className="mb-3 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-rose-300 bg-rose-50 px-3 py-2 text-rose-800">
          <span className="min-w-0 flex-1 basis-72">{error.text}</span>
          {error.ai && file && <button type="button" disabled={!!busy} onClick={() => void baca(file, { ai: true })} className={btnSmall}>{busy === 'ai' ? <Loader2 size={13} className="animate-spin" /> : <Sparkles size={13} />} Let AI find the columns</button>}
        </div>
      )}
      {!data ? (
        <div className="space-y-5">
          {r ? <>
            <UploadFigures items={[
              { label: `Opening balance on ${fmtDate(r.as_of)}`, value: rupiah(r.ledger) },
              { label: r.sources.length ? `Listed, ${r.sources.map(s => `${angka(s.count)} ${ASAL[s.source]}`).join(', ')}` : `${cfg.docs} listed`, value: rupiah(r.listed) },
              { label: r.difference < -1 ? 'Listed more than the balance' : 'Not listed yet', value: rupiah(Math.abs(r.difference)), tone: toneSelisih(r.difference) },
            ]} />
            {r.from_journals.count > 0 && (
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-neutral-300 bg-neutral-50 px-4 py-3">
                <p className="min-w-0 flex-1 basis-72"><b className="text-sm text-neutral-900">{jamak(r.from_journals.count, r.from_journals.balances === r.from_journals.count ? `opening balance` : `older ${satu}`)} can be filled in now, {rupiah(r.from_journals.amount)}</b>
                  <span className="mt-0.5 block text-neutral-600">{r.from_journals.balances === r.from_journals.count ? `This company has one account for each ${cfg.party.toLowerCase()}, so the balance of each one is already known. No file needed.` : `Their numbers are written in the ${bayar}s of the journals you already have. No file needed.`}</span></p>
                <button type="button" disabled={!!busy} onClick={dariJurnal} className={btnPrimary}>{busy === 'journal' && <Loader2 size={14} className="animate-spin" />} {r.from_journals.balances === r.from_journals.count ? `Fill in per ${cfg.party.toLowerCase()}` : 'Fill in from the journals'}</button>
              </div>
            )}
            {r.to_check > 0 && (r.sources.length > 0) && (
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-neutral-300 px-4 py-3">
                <p className="min-w-0 flex-1 basis-72"><b className="text-sm text-neutral-900">{jamak(r.to_check, 'line')} to check</b><span className="mt-0.5 block text-neutral-600">{cfg.settle}s without {/^[aeiou]/.test(satu) ? 'an' : 'a'} {satu}, overpayments, and very old {banyak}.</span></p>
                <button type="button" disabled={!!busy} onClick={() => setCek(true)} className={btnOutline}>Check them</button>
              </div>
            )}
          </> : ringkas.error ? <p className={peringatanCls}>{ringkas.error}</p> : <p className="flex items-center gap-2 py-2 text-neutral-600"><Loader2 size={14} className="animate-spin" /> Checking which data is missing…</p>}
          <UploadDrop busy={!!busy} reading={busy === 'read' || busy === 'ai' ? file?.name ?? 'the file' : null} onOpen={pilih.open} onFile={f => void baca(f)} templateUrl={openingTemplateUrl(cfg.side)}
            hint={`Upload what the client has: a list of unpaid ${banyak}, or the ${akunnya} account ledger with debit and credit. The app works out what was unpaid, and you see the result before anything is saved.`} />
          <UploadRule />
          <UploadHistory busyId={busy} disabled={!!busy} onRemove={id => void batalkan(id)}
            items={riwayat.data.map(u => ({ id: u.id, name: u.file_name, detail: `${jamak(u.count, satu)}, ${rupiah(u.amount)}`, created_at: u.created_at, created_by_name: u.created_by_name }))} />
        </div>
      ) : (
        <div className={`space-y-4 ${busy === 'read' ? 'pointer-events-none opacity-50' : ''}`}>
          <div className="flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
            <div>
              <p className="text-sm font-semibold text-neutral-900">{sumber}</p>
              <p className="text-neutral-600">{[c!.new && `${angka(c!.new)} new`, c!.update && `${angka(c!.update)} replace what is saved`, c!.ask && `${angka(c!.ask)} to answer`, c!.same && `${angka(c!.same)} already saved`, c!.keep && `${angka(c!.keep)} kept, the saved data is more complete`].filter(Boolean).join(', ')}</p>
            </div>
            {sheets.length > 1 && data.source !== 'journal' && !data.ai && (
              <label className="block w-60"><span className="mb-1 block font-medium">Sheet</span>
                <ZafebSelect value={data.sheet ?? ''} onChange={e => file && void baca(file, { sheet: e.target.value })} className={inputCls}>{sheets.map(s => <option key={s} value={s}>{s}</option>)}</ZafebSelect></label>
            )}
          </div>
          {data.ai && <p className={peringatanCls}>AI chose the sheet and the columns of this file. Compare a few lines with the file before you save.</p>}
          <UploadFigures items={[
            { label: `Opening balance on ${fmtDate(data.as_of)}`, value: rupiah(data.ledger) },
            { label: data.already_there_count ? `These and ${angka(data.already_there_count)} saved before` : 'These add up to', value: rupiah(data.total + data.already_there) },
            { label: 'Difference', value: rupiah(data.difference), tone: toneSelisih(data.difference) },
          ]} />
          {data.reading && <p className="text-sm text-neutral-800">The ledger has <b>{angka(data.reading.documents)} {banyak}</b> up to {fmtDate(data.as_of)}. {angka(data.reading.settled)} were already settled, and the rest is listed here.{data.reading.to_check ? ` ${jamak(data.reading.to_check, 'line')} ${data.reading.to_check === 1 ? 'needs' : 'need'} a check after saving.` : ''}</p>}
          <p className="text-sm text-neutral-800">{data.matched_payments ? <><b>{jamak(data.matched_payments, bayar)}</b> already in the journals, {rupiah(data.matched_amount)}, will be matched to these {banyak}.</> : `No ${bayar} in the journals mentions these ${satu} numbers.`}</p>
          {!!data.balances && <p className="text-neutral-700">{data.balances === data.items.length ? 'Each line' : jamak(data.balances, 'line')} is the balance of one {cfg.party.toLowerCase()} account, not a single {satu}, so its age is not exact. A list of unpaid {banyak} you upload later replaces it.</p>}
          {data.source === 'journal' && data.balances !== data.items.length && <p className="text-neutral-700">These are only the {banyak} that were paid later. {cfg.docs} that are still unpaid do not appear in the {bayar}s, and the dates are estimated from the numbers. A list or ledger you upload later replaces these lines.</p>}
          {data.unclear > 0 && <p className="text-neutral-700">{jamak(data.unclear, bayar)} {data.unclear === 1 ? 'mentions' : 'mention'} several {banyak} at once, so the amount of each one is not known. They are left out.</p>}
          {data.removed.count > 0 && <p className="text-neutral-700">This data covers the whole opening balance, so {jamak(data.removed.count, `other ${satu}`)} saved before, {rupiah(data.removed.amount)}, will be taken out.</p>}
          {data.difference >= 1 && data.source !== 'journal' && <p className={peringatanCls}>These do not add up to the opening balance yet. You can save them now and add the missing {banyak} later, but ask the client what the difference is.</p>}
          {data.difference <= -1 && <p className={peringatanCls}>These add up to {rupiah(-data.difference)} more than the opening balance. The balance may also hold prepayments or overpayments that are not in this data. You can save them, and the difference stays visible until it is explained.</p>}
          {tanya.length > 0 && (
            <fieldset className="rounded-lg border border-neutral-400 px-4 py-3">
              <legend className="px-1 text-sm font-semibold text-neutral-900">Are these the same {satu}?</legend>
              <ul className="max-h-56 divide-y divide-neutral-200 overflow-y-auto">{tanya.map(({ i, n }) => (
                <li key={n} className="flex flex-wrap items-center justify-between gap-3 py-2">
                  <span className="min-w-0 flex-1 basis-72"><b className="font-semibold">{i.number}</b> in the new data, <b className="font-semibold">{i.maybe?.number}</b> already saved. Both {rupiah(i.amount)}.</span>
                  <span className="flex gap-4">{([[true, 'Same, replace it'], [false, 'Different']] as const).map(([v, l]) => (
                    <label key={l} className="flex cursor-pointer items-center gap-1.5"><input type="radio" name={`sama-${n}`} checked={(sama[n] ?? true) === v} onChange={() => setSama(s => ({ ...s, [n]: v }))} className="accent-primary" /> {l}</label>
                  ))}</span>
                </li>
              ))}</ul>
            </fieldset>
          )}
          {data.no_name > 0 && <p className="text-neutral-700">{jamak(data.no_name, satu)} {data.no_name === 1 ? 'has' : 'have'} no {cfg.party.toLowerCase()} name. You can add the names later.</p>}
          {kosong > 0 && <p className="text-sm text-neutral-800"><b>{jamak(kosong, satu)}</b> {kosong === 1 ? 'has' : 'have'} no {([['number', 'number'], ['date', 'date'], ['amount', 'amount']] as const).filter(([k]) => data.empty[k]).map(([k, l]) => `${l} (${angka(data.empty[k])})`).join(', ')} in the file. {kosong === 1 ? 'It is' : 'They are'} saved with (-), and a later file can fill {kosong === 1 ? 'it' : 'them'} in.</p>}
          {data.empty.amount > 0 && (
            <label className="flex cursor-pointer items-center gap-2"><input type="checkbox" checked={!tanpaNilai} onChange={e => setTanpaNilai(!e.target.checked)} className="accent-primary" /> The {banyak} without an amount are already paid, leave them out</label>
          )}
          <UploadProblems problems={data.problems} count={data.problem_count}>Fix them in Excel and upload the file again.</UploadProblems>
          {data.compare && <LedgerCompareView data={data.compare} />}
          <button type="button" aria-expanded={daftar} onClick={() => setDaftar(x => !x)} className={btnSmall}>{daftar ? `Hide the ${banyak}` : `Show the ${banyak}`}</button>
          {daftar && (
            <div className="max-h-80 overflow-auto">
              <table className="w-full min-w-[760px]">
                <thead className="sticky top-0"><tr>{[`${cfg.doc} No.`, cfg.party, 'Date', 'Description', 'Unpaid', ''].map((x, i) => <th key={i} className={`${listThCls} ${i === 4 ? 'text-right' : 'text-left'}`}>{x}</th>)}</tr></thead>
                <tbody>{data.items.slice(0, BATAS_TAMPIL).map((i, n) => (
                  <tr key={n} className="border-b border-neutral-200">
                    <td className="px-3 py-1.5 font-medium">{i.number || '-'}</td><td className="max-w-[180px] truncate px-3 py-1.5" title={i.party}>{i.party || '-'}</td>
                    <td className="whitespace-nowrap px-3 py-1.5">{i.date ? fmtDate(i.date) : '-'}{i.estimated && <span className="block text-neutral-500">estimated</span>}</td>
                    <td className="max-w-[240px] truncate px-3 py-1.5 text-neutral-600" title={i.notes}>{data.source === 'journal' ? '—' : i.notes || '—'}</td>
                    <td className="whitespace-nowrap px-3 py-1.5 text-right tabular-nums">{i.amount === null ? '-' : rupiah(i.amount)}</td>
                    <td className="whitespace-nowrap px-3 py-1.5 text-neutral-600">{{ new: 'New', update: 'Replaces', same: 'Saved', keep: 'Kept', ask: 'To answer' }[i.action]}{i.review && <span className="block text-amber-800">to check</span>}</td>
                  </tr>
                ))}</tbody>
              </table>
              {data.items.length > BATAS_TAMPIL && <p className="py-2 text-neutral-600">Showing the first {BATAS_TAMPIL} of {angka(data.items.length)}.</p>}
            </div>
          )}
        </div>
      )}
    </Dialog>
  );
}
