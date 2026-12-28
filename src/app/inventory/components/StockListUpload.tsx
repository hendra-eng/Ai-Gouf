'use client';

// Upload daftar stok pada satu tanggal: kartu stok disamakan dengan daftarnya tanpa jurnal. Untuk perusahaan yang persediaannya sudah
// dijurnal lewat Journal Entry. Backend: modules/assets_and_equity/stock_import_v1.py.

import React, { useState } from 'react';
import { toast } from 'sonner';
import { CheckCircle2, Loader2 } from 'lucide-react';
import ZafebSelect from '@/components/shared/ZafebSelect';
import { jamak, listThCls, peringatanCls, toneSelisih, UploadDrop, UploadFigures, UploadHistory, UploadProblems, useFilePicker } from '@/components/shared/ListUploadParts';
import { Dialog } from '@/components/arap/JournalItemDialogs';
import { btnOutline, btnPrimary, btnSmall, inputCls } from '@/components/arap/arapSalesUi';
import { fmtDate, rupiah } from '@/lib/receivablesPayablesStore';
import { fetchStockUploads, fetchWarehouses, previewStockList, qty, saveStockList, stockTemplateUrl, useInvData, voidDocument, type StockPreview, type StockUpload, type Warehouse } from '@/lib/inventoryStore';

const BATAS_TAMPIL = 300;

export default function StockListUpload({ clientId, onClose, onOpenItems }: { clientId: string; onClose: () => void; onOpenItems: () => void }) {
  const riwayat = useInvData<StockUpload[]>(`stock-uploads:${clientId}`, s => fetchStockUploads(clientId, s), []);
  const gudang = useInvData<Warehouse[]>(`wh:${clientId}`, s => fetchWarehouses(clientId, s), []);
  const [file, setFile] = useState<File | null>(null);
  const [data, setData] = useState<StockPreview | null>(null);
  const [sheets, setSheets] = useState<string[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [hasil, setHasil] = useState<{ document_no: string; items: number; created: number; warehouse: string; as_of: string } | null>(null);
  const [daftar, setDaftar] = useState(false);

  const baca = async (f: File, o: { sheet?: string; asOf?: string; warehouseId?: string } = {}) => {
    setBusy('read'); setError(null); setFile(f);
    try {
      const d = await previewStockList(clientId, f, o);
      if (d.sheets) setSheets(d.sheets);
      setData(d);
    } catch (e) { setError((e as Error).message); if (!Object.keys(o).length) setData(null); } finally { setBusy(null); }
  };
  const ulang = (o: { sheet?: string; asOf?: string; warehouseId?: string }) => file && data && void baca(file, { sheet: data.sheet, asOf: data.as_of_detected ? undefined : data.as_of ?? undefined, warehouseId: data.warehouse?.id, ...o });
  const pilih = useFilePicker(f => void baca(f), 'Stock list file');
  const berubah = data ? data.counts.new + data.counts.update + data.out_of_stock : 0;
  const simpan = async () => {
    if (!data) return;
    setBusy('save');
    try { setHasil((await saveStockList(clientId, data)).data); } catch (e) { toast.error((e as Error).message); } finally { setBusy(null); }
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
          Stock of {jamak(hasil.items, 'item')} recorded in {hasil.warehouse} on {fmtDate(hasil.as_of)} ({hasil.document_no})</p>
        <p className="mt-3 max-w-[75ch] text-sm text-neutral-700">No journal was made. At the end of the next month, upload the new list: only the changes are recorded.</p>
      </Dialog>
    );
  }

  return (
    <Dialog wide={!!data} title="Upload stock list" onClose={onClose}
      description="Sets the quantity and value of every item on one date. No journal is made, because the inventory value is already recorded."
      footer={data && <>
        <button type="button" disabled={!!busy} onClick={pilih.open} className={btnOutline}>Choose another file</button>
        <button type="button" disabled={!!busy || !data.as_of || !!data.later_movement || !berubah} onClick={simpan} className={btnPrimary}>{busy === 'save' && <Loader2 size={14} className="animate-spin" />} {berubah ? `Save stock of ${jamak(berubah, 'item')}` : 'Nothing to save'}</button>
      </>}>
      {pilih.input}
      {error && <p role="alert" className="mb-3 rounded-lg border border-rose-300 bg-rose-50 px-3 py-2 text-rose-800">{error}</p>}
      {!data ? (
        <div className="space-y-5">
          <UploadDrop busy={!!busy} reading={busy === 'read' ? file?.name ?? 'the file' : null} onOpen={pilih.open} onFile={f => void baca(f)} templateUrl={stockTemplateUrl()}
            hint="The client's full workbook is fine. The app finds the stock sheet by itself and shows the result before anything is saved." />
          <UploadHistory busyId={busy} disabled={!!busy} onRemove={id => void batalkan(id)}
            items={riwayat.data.map(u => ({ id: u.id, name: u.file_name, detail: `Stock on ${fmtDate(u.as_of)}, ${u.document_no}`, created_at: u.created_at, created_by_name: u.created_by_name }))} />
        </div>
      ) : (
        <div className={`space-y-4 ${busy === 'read' ? 'pointer-events-none opacity-50' : ''}`}>
          <div className="flex flex-wrap items-end gap-x-6 gap-y-3">
            <div className="min-w-[14rem] flex-1">
              <p className="text-sm font-semibold text-neutral-900">{jamak(data.items.length, 'item')} in stock found in {data.file_name}</p>
              <p className="text-neutral-600">{[data.counts.new && `${data.counts.new.toLocaleString('id-ID')} new`, data.counts.update && `${data.counts.update.toLocaleString('id-ID')} changed`, data.counts.same && `${data.counts.same.toLocaleString('id-ID')} the same`].filter(Boolean).join(', ')}</p>
            </div>
            {sheets.length > 1 && (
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
          {!data.as_of && <p className={peringatanCls}>The file does not say on which date the stock was counted. Choose the date.</p>}
          {data.later_movement && <p className={peringatanCls}>{data.warehouse?.name} already has stock movements up to {fmtDate(data.later_movement)}, so a list with an earlier date cannot be saved.</p>}
          <UploadFigures items={[
            { label: data.as_of ? `Trial Balance on ${fmtDate(data.as_of)}` : 'Trial Balance', value: data.ledger === null ? '—' : rupiah(data.ledger) },
            { label: data.other_warehouses ? 'This file and other warehouses' : 'Stock value in this file', value: rupiah(data.total + data.other_warehouses) },
            { label: 'Difference', value: data.difference === null ? '—' : rupiah(data.difference), tone: data.difference === null ? undefined : toneSelisih(data.difference) },
          ]} />
          {data.difference !== null && Math.abs(data.difference) >= 1 && <p className={peringatanCls}>The stock value is not the same as the Trial Balance. Check that the list is for the right date before you save it.</p>}
          {data.out_of_stock > 0 && <p className="text-neutral-700">{jamak(data.out_of_stock, 'item')} in the app {data.out_of_stock === 1 ? 'is' : 'are'} not in this list, so the stock becomes zero.</p>}
          {data.zero_value > 0 && <p className="text-neutral-700">{jamak(data.zero_value, 'item')} {data.zero_value === 1 ? 'has' : 'have'} a quantity but no value.</p>}
          <UploadProblems problems={data.problems} count={data.problem_count}>Their quantity is zero or below{data.problem_value ? `, together ${rupiah(data.problem_value)}` : ''}.</UploadProblems>
          <button type="button" aria-expanded={daftar} onClick={() => setDaftar(x => !x)} className={btnSmall}>{daftar ? 'Hide the items' : 'Show the items'}</button>
          {daftar && (
            <div className="max-h-80 overflow-auto">
              <table className="w-full min-w-[760px]">
                <thead className="sticky top-0"><tr>{['Item Code', 'Item Name', 'Category', 'Quantity', 'Value', ''].map((x, i) => <th key={i} className={`${listThCls} ${i === 3 || i === 4 ? 'text-right' : 'text-left'}`}>{x}</th>)}</tr></thead>
                <tbody>{data.items.slice(0, BATAS_TAMPIL).map(i => (
                  <tr key={i.row} className="border-b border-neutral-200">
                    <td className="whitespace-nowrap px-3 py-1.5">{i.code || '—'}</td><td className="max-w-[260px] truncate px-3 py-1.5" title={i.name}>{i.name}</td><td className="px-3 py-1.5">{i.category || '—'}</td>
                    <td className="whitespace-nowrap px-3 py-1.5 text-right tabular-nums">{qty(i.qty)} {i.unit}</td><td className="whitespace-nowrap px-3 py-1.5 text-right tabular-nums">{rupiah(i.value)}</td>
                    <td className="px-3 py-1.5 text-neutral-600">{i.action === 'new' ? 'New' : i.action === 'update' ? 'Changed' : 'The same'}</td>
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
