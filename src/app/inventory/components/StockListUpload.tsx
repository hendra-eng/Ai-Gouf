'use client';

// Upload daftar stok pada satu tanggal: kartu stok disamakan dengan daftarnya tanpa jurnal. Untuk perusahaan yang persediaannya sudah
// dijurnal lewat Journal Entry. Backend: modules/assets_and_equity/stock_import_v1.py.

import React, { useState } from 'react';
import { toast } from 'sonner';
import { CheckCircle2, Loader2, Sparkles } from 'lucide-react';
import ZafebSelect from '@/components/shared/ZafebSelect';
import { jamak, listThCls, peringatanCls, toneSelisih, UploadDrop, UploadFigures, UploadHistory, UploadProblems, UploadRule, useFilePicker } from '@/components/shared/ListUploadParts';
import { Dialog } from '@/components/arap/JournalItemDialogs';
import { btnOutline, btnPrimary, btnSmall, inputCls } from '@/components/arap/arapSalesUi';
import { LedgerLines } from '@/components/control/LedgerCompareView';
import { ControlError } from '@/lib/controlStore';
import { fmtDate, rupiah } from '@/lib/receivablesPayablesStore';
import { fetchStockUploads, fetchWarehouses, previewStockList, qty, saveStockList, stockTemplateUrl, useInvData, voidDocument, type StockLedger, type StockPreview, type StockRow, type StockSaved, type StockUpload, type Warehouse } from '@/lib/inventoryStore';

const BATAS_TAMPIL = 300;
const angka = (n: number) => n.toLocaleString('id-ID');
const AKSI: Record<StockRow['action'], string> = { new: 'New', update: 'Changed', same: 'The same', keep: 'Kept' };

/** Buku besar persediaan dari klien: dicocokkan per akun dengan jurnal. Tidak memuat jumlah barang, jadi tidak ada yang disimpan. */
function LedgerResult({ data }: { data: StockLedger }) {
  const [buka, setBuka] = useState<string | null>(null);
  const beda = data.accounts.filter(a => Math.abs(a.difference) >= 1 || a.only_file_count + a.only_journals_count > 0);
  return (
    <div className="space-y-4">
      <p className="flex items-start gap-2 text-sm font-semibold text-neutral-900">{!beda.length && <CheckCircle2 size={18} className="shrink-0 text-emerald-600" />}
        {beda.length ? `${beda.length} of ${jamak(data.accounts.length, 'account')} in ${data.file_name} are not the same as the journals` : `${data.file_name} is an inventory ledger, and it is the same as the journals in every account`}</p>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[720px]">
          <thead><tr>{['Account', 'Lines', 'Movement in the file', 'Movement in the journals', 'Difference', `Balance on ${fmtDate(data.to)}`].map((x, i) => <th key={i} className={`${listThCls} ${i ? 'text-right' : 'text-left'}`}>{x}</th>)}</tr></thead>
          <tbody>{data.accounts.map(a => {
            const n = a.only_file_count + a.only_journals_count;
            return (
              <React.Fragment key={a.code}>
                <tr className="border-b border-neutral-200 tabular-nums">
                  <td className="px-3 py-1.5"><span className="font-medium">{a.name}</span>{n > 0 && <button type="button" aria-expanded={buka === a.code} onClick={() => setBuka(b => (b === a.code ? null : a.code))} className="ml-2 font-semibold underline underline-offset-2">{buka === a.code ? 'Hide' : jamak(n, 'different line')}</button>}</td>
                  <td className="px-3 py-1.5 text-right">{a.lines.toLocaleString('id-ID')}</td><td className="whitespace-nowrap px-3 py-1.5 text-right">{rupiah(a.file)}</td><td className="whitespace-nowrap px-3 py-1.5 text-right">{rupiah(a.journals)}</td>
                  <td className={`whitespace-nowrap px-3 py-1.5 text-right font-semibold ${toneSelisih(a.difference)}`}>{rupiah(a.difference)}</td><td className="whitespace-nowrap px-3 py-1.5 text-right">{rupiah(a.balance)}</td>
                </tr>
                {buka === a.code && <tr><td colSpan={6} className="bg-neutral-50 px-3 py-3"><div className="grid grid-cols-1 gap-6 md:grid-cols-2"><LedgerLines title="Only in the file" lines={a.only_file} count={a.only_file_count} /><LedgerLines title="Only in the journals" lines={a.only_journals} count={a.only_journals_count} /></div></td></tr>}
              </React.Fragment>
            );
          })}
            <tr className="border-t border-neutral-800 font-semibold tabular-nums"><td className="px-3 py-1.5" colSpan={4}>Total</td><td className={`px-3 py-1.5 text-right ${toneSelisih(data.difference)}`}>{rupiah(data.difference)}</td><td className="whitespace-nowrap px-3 py-1.5 text-right">{rupiah(data.balance)}</td></tr>
          </tbody>
        </table>
      </div>
      <p className="max-w-[75ch] text-sm text-neutral-700">Nothing has to be saved. {beda.length ? 'Ask the client about the different lines, then correct the journals if needed.' : 'The values are already in the journals, and the Overview shows them per account for every month.'} A ledger has no quantities, so the item list still needs a stock list with the quantity and value per item. A list from any month works as the starting point.</p>
    </div>
  );
}

export default function StockListUpload({ clientId, onClose, onOpenItems }: { clientId: string; onClose: () => void; onOpenItems: () => void }) {
  const riwayat = useInvData<StockUpload[]>(`stock-uploads:${clientId}`, s => fetchStockUploads(clientId, s), []);
  const gudang = useInvData<Warehouse[]>(`wh:${clientId}`, s => fetchWarehouses(clientId, s), []);
  const [file, setFile] = useState<File | null>(null);
  const [data, setData] = useState<StockPreview | null>(null);
  const [sheets, setSheets] = useState<string[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<{ text: string; ai: boolean } | null>(null);
  const [buku, setBuku] = useState<StockLedger | null>(null);
  const [hasil, setHasil] = useState<StockSaved | null>(null);
  const [habis, setHabis] = useState(false);
  const [daftar, setDaftar] = useState(false);

  const baca = async (f: File, o: { sheet?: string; asOf?: string; warehouseId?: string; ai?: boolean } = {}) => {
    setBusy(o.ai ? 'ai' : 'read'); setError(null); setBuku(null); setFile(f);
    try {
      const d = await previewStockList(clientId, f, o);
      if (d.kind === 'ledger') { setData(null); setBuku(d); return; }
      if (d.sheets) setSheets(d.sheets);
      setData(d); setHabis(d.zero_suggested);
    } catch (e) { setError({ text: (e as Error).message, ai: e instanceof ControlError && e.code === 'NO_LIST' && !!e.detail?.ai }); if (!Object.keys(o).length) setData(null); } finally { setBusy(null); }
  };
  const ulang = (o: { sheet?: string; asOf?: string; warehouseId?: string }) => file && data && void baca(file, { sheet: data.sheet, asOf: data.as_of_detected ? undefined : data.as_of ?? undefined, warehouseId: data.warehouse?.id, ...o });
  const pilih = useFilePicker(f => void baca(f), 'Stock list file');
  const berubah = data ? data.counts.new + data.counts.update + (habis ? data.not_listed : 0) : 0;
  const kosong = data ? data.items.filter(i => i.use.qty === null || i.use.value === null) : [];
  const lain = data && !habis ? data.not_listed_value : 0, selisih = data?.difference == null ? null : Math.round((data.difference - lain) * 100) / 100;
  const simpan = async () => {
    if (!data) return;
    setBusy('save');
    try { setHasil((await saveStockList(clientId, data, habis)).data); } catch (e) { toast.error((e as Error).message); } finally { setBusy(null); }
  };
  const batalkan = async (id: string) => {
    const u = riwayat.data.find(x => x.id === id);
    if (!u || !window.confirm(`Remove the stock list of ${fmtDate(u.as_of)} (${u.document_no})? The items stay in the item list.`)) return;
    setBusy(id);
    try { await voidDocument(clientId, id, 'Stock list upload removed', u.as_of); toast.success('Upload removed.'); } catch (e) { toast.error((e as Error).message); } finally { setBusy(null); }
  };

  if (hasil) {
    return (
      <Dialog title="Stock list saved" onClose={onClose} footer={<button type="button" onClick={onOpenItems} className={btnPrimary}>Open Item List</button>}>
        <p className="flex items-center gap-2 text-sm font-semibold text-neutral-900"><CheckCircle2 size={18} className="shrink-0 text-emerald-600" />
          {[hasil.created && `${jamak(hasil.created, 'item')} added`, hasil.updated && `${angka(hasil.updated)} replaced with the new data`, hasil.zeroed && `${angka(hasil.zeroed)} set to zero`, hasil.unchanged && `${angka(hasil.unchanged)} unchanged`, hasil.kept && `${angka(hasil.kept)} kept, the saved data is more complete`].filter(Boolean).join(', ')}</p>
        {hasil.document_no && <p className="mt-3 max-w-[75ch] text-sm text-neutral-700">Recorded in {hasil.warehouse} on {fmtDate(hasil.as_of)} ({hasil.document_no}). No journal was made.</p>}
        {hasil.empty > 0 && <p className="mt-2 max-w-[75ch] text-sm text-neutral-700">{jamak(hasil.empty, 'item')} still {hasil.empty === 1 ? 'has' : 'have'} no quantity or value, shown as (-). Fill {hasil.empty === 1 ? 'it' : 'them'} in the Excel file and upload it again: the same items are replaced, not added twice.</p>}
      </Dialog>
    );
  }

  return (
    <Dialog wide={!!data || !!buku} title="Upload stock list" onClose={onClose}
      description="Sets the quantity and value of every item on one date. No journal is made, because the inventory value is already recorded."
      footer={buku ? <button type="button" disabled={!!busy} onClick={pilih.open} className={btnPrimary}>Choose another file</button> : data && <>
        <button type="button" disabled={!!busy} onClick={pilih.open} className={btnOutline}>Choose another file</button>
        <button type="button" disabled={!!busy || !data.as_of || !berubah} onClick={simpan} className={btnPrimary}>{busy === 'save' && <Loader2 size={14} className="animate-spin" />} {berubah ? `Save ${jamak(berubah, 'item')}` : 'Nothing to save'}</button>
      </>}>
      {pilih.input}
      {error && (
        <div role="alert" className="mb-3 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-rose-300 bg-rose-50 px-3 py-2 text-rose-800">
          <span className="min-w-0 flex-1 basis-72">{error.text}</span>
          {error.ai && file && <button type="button" disabled={!!busy} onClick={() => void baca(file, { ai: true })} className={btnSmall}>{busy === 'ai' ? <Loader2 size={13} className="animate-spin" /> : <Sparkles size={13} />} Let AI find the columns</button>}
        </div>
      )}
      {buku ? <LedgerResult data={buku} /> : !data ? (
        <div className="space-y-5">
          <UploadDrop busy={!!busy} reading={busy === 'read' || busy === 'ai' ? file?.name ?? 'the file' : null} onOpen={pilih.open} onFile={f => void baca(f)} templateUrl={stockTemplateUrl()}
            hint="A stock list from any month, or the inventory ledger to compare it with the journals. The client's full workbook is fine: the app finds the right sheet and shows the result before anything is saved." />
          <UploadRule />
          <UploadHistory busyId={busy} disabled={!!busy} onRemove={id => void batalkan(id)}
            items={riwayat.data.map(u => ({ id: u.id, name: u.file_name, detail: `Stock on ${fmtDate(u.as_of)}, ${u.document_no}`, created_at: u.created_at, created_by_name: u.created_by_name }))} />
        </div>
      ) : (
        <div className={`space-y-4 ${busy === 'read' ? 'pointer-events-none opacity-50' : ''}`}>
          <div className="flex flex-wrap items-end gap-x-6 gap-y-3">
            <div className="min-w-[14rem] flex-1">
              <p className="text-sm font-semibold text-neutral-900">{jamak(data.items.length, 'item')} found in {data.file_name}</p>
              <p className="text-neutral-600">{[data.counts.new && `${data.counts.new.toLocaleString('id-ID')} new`, data.counts.update && `${data.counts.update.toLocaleString('id-ID')} changed`, data.counts.same && `${angka(data.counts.same)} the same`, data.counts.keep && `${angka(data.counts.keep)} kept, the saved data is more complete`].filter(Boolean).join(', ')}</p>
            </div>
            {sheets.length > 1 && !data.ai && (
              <label className="block w-48"><span className="mb-1 block font-medium">Sheet</span>
                <ZafebSelect value={data.sheet} onChange={e => ulang({ sheet: e.target.value, asOf: undefined })} className={inputCls}>{sheets.map(s => <option key={s} value={s}>{s}</option>)}</ZafebSelect></label>
            )}
            {gudang.data.length > 1 && (
              <label className="block w-48"><span className="mb-1 block font-medium">Warehouse</span>
                <ZafebSelect value={data.warehouse?.id ?? ''} onChange={e => ulang({ warehouseId: e.target.value })} className={inputCls}>{gudang.data.filter(w => w.is_active).map(w => <option key={w.id} value={w.id}>{w.name}</option>)}</ZafebSelect></label>
            )}
            <label className="block"><span className="mb-1 block font-medium">Stock on</span>
              {data.as_of_detected ? <span className="block py-1.5 font-semibold text-neutral-900">{fmtDate(data.as_of ?? '')}</span>
                : <input type="date" value={data.as_of ?? ''} onChange={e => e.target.value && ulang({ asOf: e.target.value })} className={inputCls} />}</label>
          </div>
          {data.ai && <p className={peringatanCls}>AI chose the sheet and the columns of this file. Compare a few lines with the file before you save.</p>}
          {!data.as_of && <p className={peringatanCls}>The file does not say on which date the stock was counted. Choose the date.</p>}
          {data.older > 0 && <p className={peringatanCls}>{jamak(data.older, 'item')} already {data.older === 1 ? 'has' : 'have'} newer stock data than {fmtDate(data.as_of ?? '')}. The newer data is kept.</p>}
          <UploadFigures items={[
            { label: data.as_of ? `Trial Balance on ${fmtDate(data.as_of)}` : 'Trial Balance', value: data.ledger === null ? '—' : rupiah(data.ledger) },
            { label: data.other_warehouses || lain ? 'Stock value after saving' : 'Stock value in this file', value: rupiah(data.total + data.other_warehouses + lain) },
            { label: 'Difference', value: selisih === null ? '—' : rupiah(selisih), tone: selisih === null ? undefined : toneSelisih(selisih) },
          ]} />
          {kosong.length > 0 && <p className="text-sm text-neutral-800"><b>{jamak(kosong.length, 'item')}</b> {kosong.length === 1 ? 'has' : 'have'} no {[data.empty.qty && 'quantity', data.empty.value && 'value'].filter(Boolean).join(' or ')} yet. {kosong.length === 1 ? 'It is' : 'They are'} saved with (-), and a later file can fill {kosong.length === 1 ? 'it' : 'them'} in.</p>}
          {selisih !== null && Math.abs(selisih) >= 1 && <p className={peringatanCls}>The stock value is not the same as the Trial Balance{data.empty.value > 0 ? '. Part of the difference comes from the items without a value' : ''}. You can save it now and upload a more complete list later.</p>}
          {data.not_listed > 0 && (
            <fieldset className="rounded-lg border border-neutral-400 px-4 py-3">
              <legend className="px-1 text-sm font-semibold text-neutral-900">{jamak(data.not_listed, 'item')} in the app {data.not_listed === 1 ? 'is' : 'are'} not in this file, {rupiah(data.not_listed_value)}</legend>
              <div className="flex flex-wrap gap-x-6 gap-y-2">{([[false, 'Leave them as they are'], [true, 'They are out of stock, set them to zero']] as const).map(([v, l]) => (
                <label key={l} className="flex cursor-pointer items-center gap-1.5"><input type="radio" name="tidak-ada" checked={habis === v} onChange={() => setHabis(v)} className="accent-neutral-800" /> {l}</label>
              ))}</div>
            </fieldset>
          )}
          <UploadProblems problems={data.problems} count={data.problem_count}>Their quantity is zero or below{data.problem_value ? `, together ${rupiah(data.problem_value)}` : ''}.</UploadProblems>
          <button type="button" aria-expanded={daftar} onClick={() => setDaftar(x => !x)} className={btnSmall}>{daftar ? 'Hide the items' : 'Show the items'}</button>
          {daftar && (
            <div className="max-h-80 overflow-auto">
              <table className="w-full min-w-[760px]">
                <thead className="sticky top-0"><tr>{['Item Code', 'Item Name', 'Category', 'Quantity', 'Value', ''].map((x, i) => <th key={i} className={`${listThCls} ${i === 3 || i === 4 ? 'text-right' : 'text-left'}`}>{x}</th>)}</tr></thead>
                <tbody>{data.items.slice(0, BATAS_TAMPIL).map(i => (
                  <tr key={i.row} className="border-b border-neutral-200">
                    <td className="whitespace-nowrap px-3 py-1.5">{i.code || '-'}</td><td className="max-w-[260px] truncate px-3 py-1.5" title={i.name}>{i.name}</td><td className="px-3 py-1.5">{i.use.category || '-'}</td>
                    <td className="whitespace-nowrap px-3 py-1.5 text-right tabular-nums">{i.use.qty === null ? '-' : `${qty(i.use.qty)} ${i.use.unit}`}</td><td className="whitespace-nowrap px-3 py-1.5 text-right tabular-nums">{i.use.value === null ? '-' : rupiah(i.use.value)}</td>
                    <td className="px-3 py-1.5 text-neutral-600">{AKSI[i.action]}</td>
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
