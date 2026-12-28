import { printedByName } from './auth';
import { columnLetters, HEADER_ROW, ledgerRender, type Cell, type Column, type Kind, type Row } from './ledgerStyleExport';
import type { ExportSpec } from './tableExport';

// Excel bergaya General Ledger untuk Accounts Receivable, Accounts Payable, Inventory, dan Fixed Assets. Gayanya sendiri ada di
// ledgerStyleExport.ts (dipakai juga Trial Balance dan Financial Statements); di sini hanya isinya yang disusun.

export type LedgerValue = string | number | null | undefined;
export interface LedgerColumn { key: string; header: string; type: Column['type'] }
/** `detail`: baris rincian di bawah baris induknya; angka induk menjadi rumus jumlah rinciannya kalau memang sama. */
export interface LedgerRow { kind?: Kind; detail?: boolean; values: Record<string, LedgerValue> }

const LEBAR: Record<Column['type'], number> = { code: 14, text: 24, money: 17, percent: 12, number: 12, date: 14 };
const isUang = (c: Column) => c.type === 'money';
const bersih = (v: LedgerValue): string | number | null => (v === undefined || v === '' || (typeof v === 'string' && !v.trim()) ? null : v);
/** Desimal yang dibutuhkan kolom jumlah: bilangan bulat tanpa desimal, selain itu 2 sampai 4. */
function desimal(nilai: LedgerValue[]): number {
  const n = Math.max(0, ...nilai.map(v => (typeof v === 'number' ? (String(Number(v.toFixed(4))).split('.')[1] ?? '').length : 0)));
  return n === 0 ? 0 : Math.max(2, n);
}

/** `total`: baris TOTAL di akhir tabel. Angkanya ditulis sebagai rumus kalau memang jumlah baris di atasnya.
 *  Kalau ada baris rincian, kolom pertama harus nomor urut di baris induk saja, supaya rincian tidak terhitung dua kali. */
export function ledgerFile(o: { sheet: string; title: string; clientName: string; subtitle?: string; columns: LedgerColumn[]; rows: LedgerRow[]; total?: Record<string, LedgerValue> }): Promise<Blob> {
  const columns: Column[] = o.columns.map(c => ({ ...c, width: LEBAR[c.type], ...(c.type === 'number' ? { digits: desimal(o.rows.map(r => r.values[c.key])) } : {}) }));
  const huruf = columnLetters(columns);
  const awal = HEADER_ROW + 1, akhir = HEADER_ROW + o.rows.length;
  const jumlahkan = (baris: LedgerRow[], key: string) => baris.reduce((n, r) => n + (typeof r.values[key] === 'number' ? (r.values[key] as number) : 0), 0);
  const sama = (c: Column, v: unknown, baris: LedgerRow[]) => typeof v === 'number' && c.type !== 'percent' && baris.length > 0 && Math.abs(jumlahkan(baris, c.key) - v) < 0.005;
  const rows: Row[] = o.rows.map((r, i) => {
    let n = i + 1;
    while (!r.detail && o.rows[n]?.detail) n += 1;
    const rincian = o.rows.slice(i + 1, n);
    return { kind: r.kind ?? 'account', detail: r.detail, cells: Object.fromEntries(columns.map(c => {
      const v = bersih(r.values[c.key]);
      return [c.key, { v, ...(isUang(c) && sama(c, v, rincian) ? { f: `SUM(${huruf[c.key]}${awal + i + 1}:${huruf[c.key]}${awal + n - 1})` } : {}) }];
    })) };
  });
  const induk = o.rows.filter(r => !r.detail), adaRincian = induk.length < o.rows.length, nomor = huruf[columns[0].key];
  if (o.total) {
    const cells: Record<string, Cell> = {};
    for (const c of columns) {
      const v = bersih(o.total[c.key]);
      const daerah = `${huruf[c.key]}${awal}:${huruf[c.key]}${akhir}`;
      const f = adaRincian ? `SUMIF(${nomor}${awal}:${nomor}${akhir},">0",${daerah})` : `SUM(${daerah})`;
      cells[c.key] = { v, ...(sama(c, v, induk) ? { f } : {}) };
    }
    rows.push({ kind: 'grand', cells });
  }
  const sheet = o.sheet.replace(/[\\/?*[\]:]/g, ' ').slice(0, 31).trim() || 'Report';
  return ledgerRender({ sheet, columns, rows, pdfWidths: {} }, { title: o.title, fileBase: '', companyName: o.clientName, subtitle: o.subtitle, printedBy: printedByName(), table: { columns: [], rows: [] } }, { pdf: false }).excel();
}

// Kode, satuan, dan status di tengah seperti Account Code dan Journal Status di General Ledger; nomor dokumen dan nama di kiri.
const TENGAH = /( code|^unit|^status|^aging|^method|^type|^transaction type)$/i;
const TANGGAL = /date$/i;

/** Tabel ekspor biasa (tableExport.ts) menjadi Excel bergaya General Ledger. */
export function ledgerTableXlsx<T>(s: ExportSpec<T>): Promise<Blob> {
  const columns: LedgerColumn[] = s.columns.map((c, i) => ({
    key: `k${i}`, header: c.header,
    type: c.excel?.type ?? (c.type === 'money' || c.type === 'number' ? c.type : TANGGAL.test(c.header) ? 'date' : TENGAH.test(c.header) ? 'code' : 'text'),
  }));
  const persen = (v: LedgerValue) => (typeof v === 'string' && /^-?[\d.]+%$/.test(v) ? parseFloat(v) / 100 : v);
  return ledgerFile({
    sheet: s.title, title: s.title, clientName: s.clientName, columns,
    subtitle: [s.subtitle, ...(s.meta ?? []).map(([k, v]) => `${k}: ${v}`)].filter(Boolean).join(' · '),
    rows: s.rows.map(r => ({ values: Object.fromEntries(s.columns.map((c, i) => [`k${i}`, (c.excel?.value ?? c.value)(r)])) })),
    total: s.totals && Object.fromEntries(s.columns.map((c, i) => {
      const v = s.totals![c.header];
      return [`k${i}`, typeof v === 'string' && /^total$/i.test(v) ? 'TOTAL' : persen(v)];
    })),
  });
}
