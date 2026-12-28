'use client';

// Tab Item List (Template UI/Inventory/2.jpeg): cari, filter kategori /
// status / lokasi, Import, Export, Add Item, tabel item + stok.

import { GREEN } from '@/lib/buttonStyles';
import React, { useMemo, useRef, useState } from 'react';
import { toast } from 'sonner';
import * as XLSX from 'xlsx';
import { ChevronDown, Download, Eye, Loader2, MoreHorizontal, Pencil, Plus, Upload } from 'lucide-react';
import { fmtDate, rupiah } from '@/lib/receivablesPayablesStore';
import {
  deleteItem, fetchItems, fetchWarehouses, importItems, itemMoney, itemQty, STOCK_STATUS_LABEL, STOCK_STATUS_STYLE, useInvData, type Item, type StockStatus, type Warehouse,
} from '@/lib/inventoryStore';
import { downloadTable, type ExportColumn, type ExportFormat } from '@/lib/tableExport';
import { Menu, MenuItem } from '@/components/arap/arapUi';
import { btnOutline, btnPrimary, btnSmall, InvSearch, InvSelect, showingText } from './invUi';
import { Modal } from '@/components/shared/moduleUi';
import type { InvActions } from './InventoryWorkspace';
import { faTableCls, faRow, tableHeadRow, thCls, tdCls, FaCard, FaPill, FaEmptyRow, FaPager } from './InvTable';

const KOLOM: ExportColumn<Item>[] = [
  { header: 'Item Code', value: i => i.code }, { header: 'Item Name', value: i => i.name }, { header: 'Category', value: i => i.category },
  { header: 'Unit', value: i => i.unit }, { header: 'Current Stock', value: i => (i.has_qty ? i.qty : '-'), type: 'number' },
  { header: 'Avg. Cost', value: i => (i.has_qty && i.has_value ? i.avg_cost : '-'), type: 'money' }, { header: 'Stock Value', value: i => (i.has_value ? i.value : '-'), type: 'money' },
  { header: 'Min. Stock', value: i => i.min_stock, type: 'number' }, { header: 'Barcode', value: i => i.barcode },
  { header: 'Status', value: i => STOCK_STATUS_LABEL[i.stock_status] },
];

export default function ItemListTab({ clientId, clientName, asOf, actions }: { clientId: string; clientName: string; asOf: string; actions: InvActions }) {
  const data = useInvData(`items:${clientId}:${asOf}`, s => fetchItems(clientId, asOf, s), null as Awaited<ReturnType<typeof fetchItems>> | null);
  const gudang = useInvData<Warehouse[]>(`wh:${clientId}`, s => fetchWarehouses(clientId, s), []);
  const [cari, setCari] = useState('');
  const [kategori, setKategori] = useState('');
  const [status, setStatus] = useState<'' | StockStatus>('');
  const [lokasi, setLokasi] = useState('');
  const [page, setPage] = useState(0);
  const [pageSize, setPageSize] = useState(10);
  const [importOpen, setImportOpen] = useState(false);
  const items = useMemo(() => data.data?.items ?? [], [data.data]);
  const opsiKategori = useMemo(() => Array.from(new Set(items.map(i => i.category).filter(Boolean))) as string[], [items]);

  const baris = useMemo(() => {
    const q = cari.trim().toLowerCase();
    return items.filter(i => (!q || [i.code, i.name, i.barcode].some(x => (x || '').toLowerCase().includes(q)))
      && (!kategori || i.category === kategori) && (!status || i.stock_status === status)
      && (!lokasi || i.stock_by_warehouse.some(w => w.warehouse_id === lokasi)));
  }, [items, cari, kategori, status, lokasi]);

  const reset = () => { setCari(''); setKategori(''); setStatus(''); setLokasi(''); setPage(0); };
  const ekspor = async (f: ExportFormat) => {
    try {
      await downloadTable(f, { title: 'Inventory Item List', excelStyle: 'ledger', clientName, subtitle: `Per ${fmtDate(asOf)}`, columns: KOLOM, rows: baris,
        totals: { 'Item Code': 'Total', 'Stock Value': baris.reduce((n, i) => n + i.value, 0) }, fileName: `Inventory-Items-${asOf}` });
    } catch (e) {
      toast.error((e as Error).message || 'Export failed.');
    }
  };
  const hapus = async (i: Item) => {
    if (!window.confirm(`Delete item ${i.code} - ${i.name}? Only items without stock documents can be deleted.`)) return;
    try { toast.success((await deleteItem(clientId, i.id)).message); } catch (e) { toast.error((e as Error).message); }
  };

  return (
    <FaCard
      title="Item List"
      subtitle={showingText(page, pageSize, baris.length, items.length, 'items')}
      action={<>
        <button type="button" onClick={reset} className={btnOutline}>Reset</button>
        <button type="button" onClick={() => setImportOpen(true)} className={`${btnOutline} ${GREEN}`}><Upload size={14} /> Import</button>
        <Menu elegant width="w-40" button={open => <button type="button" className={`${btnOutline} ${GREEN}`}><Download size={14} /> Export <ChevronDown size={13} className={open ? 'rotate-180' : ''} /></button>}>
          {close => <>
            <MenuItem strong onClick={() => { close(); ekspor('xlsx'); }}>Excel</MenuItem>
            <MenuItem strong onClick={() => { close(); ekspor('csv'); }}>CSV</MenuItem>
            <MenuItem strong onClick={() => { close(); ekspor('pdf'); }}>PDF</MenuItem>
          </>}
        </Menu>
        <button type="button" onClick={actions.addItem} className={btnPrimary}><Plus size={14} /> Add Item</button>
      </>}
      toolbar={
        <div className="flex flex-wrap items-center gap-2">
          <InvSelect value={kategori} onChange={v => { setKategori(v); setPage(0); }} allLabel="All Categories"
            options={opsiKategori.map(k => ({ value: k, label: k }))} />
          <InvSelect value={status} onChange={v => { setStatus(v as '' | StockStatus); setPage(0); }} allLabel="All Status"
            options={(Object.keys(STOCK_STATUS_LABEL) as StockStatus[]).map(s => ({ value: s, label: STOCK_STATUS_LABEL[s] }))} />
          <InvSelect value={lokasi} onChange={v => { setLokasi(v); setPage(0); }} allLabel="All Locations"
            options={gudang.data.map(w => ({ value: w.id, label: w.name }))} />
          <InvSearch value={cari} onChange={v => { setCari(v); setPage(0); }} placeholder="Search item code, name, barcode..." className="ml-auto w-full sm:w-[400px]" />
        </div>
      }
    >
      {data.error && <p className="mb-3 rounded-xl bg-rose-50 px-3 py-2 text-sm text-rose-700">{data.error}</p>}
      <div className="overflow-x-auto scrollbar-thin">
        <table className={`${faTableCls} min-w-[1000px]`}>
          <thead><tr className={tableHeadRow}>
            {['No.', 'Item Code', 'Item Name', 'Category', 'Unit'].map(h => <th key={h} className={thCls}>{h}</th>)}
            {['Current Stock', 'Avg. Cost (Rp)', 'Stock Value (Rp)'].map(h => <th key={h} className={`${thCls} text-right`}>{h}</th>)}
            <th className={thCls}>Status</th><th className={`${thCls} text-center`}>Action</th>
          </tr></thead>
          <tbody>
            {(data.loading && !data.data) || !baris.length ? (
              <FaEmptyRow cols={10} loading={data.loading && !data.data} text={items.length ? 'No items match the filters.' : 'No items yet. Add items or import them from Excel/CSV.'} />
            ) : baris.slice(page * pageSize, (page + 1) * pageSize).map((i, n) => (
              <tr key={i.id} className={faRow}>
                <td className={tdCls}>{page * pageSize + n + 1}</td>
                <td className={`${tdCls} font-medium text-blue-700`}>{i.code}</td>
                <td className={tdCls}>{i.name}</td>
                <td className={tdCls}>{i.category ?? '-'}</td>
                <td className={tdCls}>{i.unit}</td>
                <td className={`${tdCls} text-right`}>{itemQty(i)}</td>
                <td className={`${tdCls} text-right`}>{itemMoney(i, 'avg_cost').replace('Rp ', '')}</td>
                <td className={`${tdCls} text-right`}>{itemMoney(i, 'value').replace('Rp ', '')}</td>
                <td className={tdCls}><FaPill label={STOCK_STATUS_LABEL[i.stock_status]} style={STOCK_STATUS_STYLE[i.stock_status]} /></td>
                <td className={tdCls}>
                  <div className="flex items-center justify-center gap-1">
                    <button type="button" onClick={() => actions.openItem(i.id)} className="rounded p-1.5 text-neutral-600 transition-colors hover:bg-neutral-300" aria-label="View"><Eye size={15} /></button>
                    <button type="button" onClick={() => actions.editItem(i)} className="rounded p-1.5 text-neutral-600 transition-colors hover:bg-neutral-300" aria-label="Edit"><Pencil size={15} /></button>
                    <Menu elegant width="w-48" button={() => <button type="button" className="rounded p-1.5 text-neutral-600 transition-colors hover:bg-neutral-300" aria-label="More"><MoreHorizontal size={15} /></button>}>
                      {close => <>
                        <MenuItem strong onClick={() => { close(); actions.newDocument('receipt', { itemId: i.id }); }}>Goods Receipt</MenuItem>
                        <MenuItem strong onClick={() => { close(); actions.newDocument('issue', { itemId: i.id }); }}>Goods Issue</MenuItem>
                        <MenuItem strong onClick={() => { close(); actions.newDocument('adjustment', { itemId: i.id }); }}>Adjust Stock</MenuItem>
                        <MenuItem strong onClick={() => { close(); actions.newDocument('transfer', { itemId: i.id }); }}>Transfer</MenuItem>
                        <MenuItem strong danger onClick={() => { close(); hapus(i); }}>Delete</MenuItem>
                      </>}
                    </Menu>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <FaPager page={page} pageSize={pageSize} total={baris.length} onPage={setPage} onPageSize={n => { setPageSize(n); setPage(0); }} noun="items" />
      {importOpen && <ImportModal clientId={clientId} onClose={() => setImportOpen(false)} />}
    </FaCard>
  );
}

// Kolom file -> field item (header dicocokkan tanpa beda huruf besar/kecil).
const PETA_HEADER: Record<string, string> = {
  'item code': 'code', code: 'code', 'kode item': 'code', kode: 'code', sku: 'code',
  'item name': 'name', name: 'name', 'nama item': 'name', nama: 'name',
  category: 'category', kategori: 'category', unit: 'unit', satuan: 'unit', barcode: 'barcode',
  'min stock': 'min_stock', 'minimum stock': 'min_stock', 'stok minimum': 'min_stock',
  'purchase price': 'purchase_price', 'harga beli': 'purchase_price', 'sale price': 'sale_price', 'harga jual': 'sale_price',
};
const ANGKA = new Set(['min_stock', 'purchase_price', 'sale_price']);

function ImportModal({ clientId, onClose }: { clientId: string; onClose: () => void }) {
  const ref = useRef<HTMLInputElement>(null);
  const [rows, setRows] = useState<Record<string, unknown>[]>([]);
  const [namaFile, setNamaFile] = useState('');
  const [update, setUpdate] = useState(true);
  const [busy, setBusy] = useState(false);

  const baca = async (f: File) => {
    try {
      const wb = XLSX.read(await f.arrayBuffer(), { type: 'array' });
      const json = XLSX.utils.sheet_to_json<Record<string, unknown>>(wb.Sheets[wb.SheetNames[0]], { defval: '' });
      const hasil = json.map(r => {
        const o: Record<string, unknown> = {};
        for (const [k, v] of Object.entries(r)) {
          const f2 = PETA_HEADER[k.trim().toLowerCase()];
          if (!f2 || v === '') continue;
          o[f2] = ANGKA.has(f2) ? Number(String(v).replace(/[^0-9.-]/g, '')) || 0 : String(v).trim();
        }
        return o;
      }).filter(r => r.name);
      setRows(hasil);
      setNamaFile(f.name);
      if (!hasil.length) toast.error('No rows with an item name were found. Use the template columns.');
    } catch {
      toast.error('Could not read the file. Use .xlsx or .csv.');
    }
  };
  const template = () => {
    const ws = XLSX.utils.aoa_to_sheet([['Item Code', 'Item Name', 'Category', 'Unit', 'Barcode', 'Min Stock', 'Purchase Price', 'Sale Price'],
      ['RM-001', 'Raw Material A', 'Raw Materials', 'Kg', '', 100, 25000, '']]);
    const wb = XLSX.utils.book_new();
    XLSX.utils.book_append_sheet(wb, ws, 'Items');
    XLSX.writeFile(wb, 'inventory-item-import-template.xlsx');
  };
  const kirim = async () => {
    setBusy(true);
    try {
      toast.success((await importItems(clientId, rows, update)).message);
      onClose();
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal open onClose={onClose} width="max-w-2xl" title="Import Items" subtitle="Excel or CSV with columns: Item Code, Item Name, Category, Unit, Barcode, Min Stock, Purchase Price, Sale Price. New categories are created automatically."
      footer={<>
        <button type="button" onClick={template} className={btnSmall}>Download Template</button>
        <button type="button" onClick={onClose} className={btnOutline}>Cancel</button>
        <button type="button" onClick={kirim} disabled={busy || !rows.length} className={btnPrimary}>{busy && <Loader2 size={14} className="animate-spin" />} Import {rows.length || ''} Items</button>
      </>}>
      <input ref={ref} type="file" accept=".xlsx,.xls,.csv" className="hidden" onChange={e => e.target.files?.[0] && baca(e.target.files[0])} />
      <button type="button" onClick={() => ref.current?.click()} className="flex w-full flex-col items-center gap-1 rounded-xl border-2 border-dashed border-border px-4 py-6 text-sm text-muted-foreground hover:bg-slate-50">
        <Upload size={20} /> {namaFile || 'Choose a file'}
      </button>
      <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={update} onChange={e => setUpdate(e.target.checked)} /> Update items whose code already exists</label>
      {rows.length > 0 && (
        <div className="max-h-60 overflow-auto rounded-xl border border-border">
          <table className={faTableCls}>
            <thead className="sticky top-0"><tr className={tableHeadRow}>{['Code', 'Name', 'Category', 'Unit', 'Min'].map(h => <th key={h} className={thCls}>{h}</th>)}</tr></thead>
            <tbody>
              {rows.slice(0, 50).map((r, i) => (
                <tr key={i} className={faRow}><td className={tdCls}>{String(r.code ?? '(auto)')}</td><td className={tdCls}>{String(r.name)}</td>
                  <td className={tdCls}>{String(r.category ?? '')}</td><td className={tdCls}>{String(r.unit ?? '')}</td><td className={tdCls}>{String(r.min_stock ?? '')}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Modal>
  );
}
