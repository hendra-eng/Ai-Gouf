'use client';

// Top 10 Items by Value -- peta blok ala panel pasar crypto: LUAS blok = peringkat nilai stok (#1 terbesar), WARNA blok = arah perubahan nilai
// stok sejak titik pembanding yang dipilih (hijau naik, merah turun, makin pekat makin besar, abu tetap). Kalau di titik itu belum ada stok
// yang tercatat, bloknya netral tanpa persentase: tidak ada dasar untuk menyebutnya naik atau turun. Klik blok membuka detail item.

import React, { useEffect, useRef, useState } from 'react';
import { TrendingDown, TrendingUp } from 'lucide-react';
import { fmtDate } from '@/lib/receivablesPayablesStore';
import { fetchTopItems, itemQty, useInvData, type TopCompare, type TopItem, type TopItems } from '@/lib/inventoryStore';
import { FaCard } from './InvTable';

// Komposisi 10 blok ala heatmap crypto (landscape, lebar penuh), sengaja "berantakan": garis pemisah bergeser-geser,
// tidak ada kolom lurus penuh. Nomor peringkat = urutan LUAS: #1 terbesar -> #10 terkecil, selisih antar-peringkat jelas.
// Satuan persen (kiri, atas, lebar, tinggi). Luas (%): 26.4, 17.0, 13.2, 11.4, 8.4, 6.6, 5.3, 4.2, 4.0, 3.5.
const LAYOUT10: { l: number; t: number; w: number; h: number }[] = [
  { l: 0, t: 0, w: 40, h: 66 },     // #1  kiri atas
  { l: 0, t: 66, w: 50, h: 34 },    // #2  kiri bawah, lebih lebar dari #1
  { l: 40, t: 0, w: 30, h: 44 },    // #3
  { l: 70, t: 0, w: 30, h: 38 },    // #4
  { l: 70, t: 38, w: 30, h: 28 },   // #5
  { l: 40, t: 44, w: 30, h: 22 },   // #6
  { l: 50, t: 66, w: 28, h: 19 },   // #7
  { l: 50, t: 85, w: 28, h: 15 },   // #8
  { l: 78, t: 82, w: 22, h: 18 },   // #9
  { l: 78, t: 66, w: 22, h: 16 },   // #10
];

// Layar sempit (HP): baris bertumpuk, supaya tidak ada blok yang lebih sempit dari namanya.
const LAYOUT10_SEMPIT: typeof LAYOUT10 = [
  { l: 0, t: 0, w: 100, h: 25 }, { l: 0, t: 25, w: 54, h: 21 }, { l: 54, t: 25, w: 46, h: 21 }, { l: 0, t: 46, w: 52, h: 20 }, { l: 52, t: 46, w: 48, h: 20 },
  { l: 0, t: 66, w: 52, h: 18 }, { l: 52, t: 66, w: 48, h: 18 }, { l: 0, t: 84, w: 34, h: 16 }, { l: 34, t: 84, w: 33, h: 16 }, { l: 67, t: 84, w: 33, h: 16 },
];
const SEMPIT = 640;

// Fallback bila item < 10: squarify dengan bobot menurun sesuai peringkat (#1 paling besar).
const RANK_WEIGHT = [10, 6, 4, 3, 2.5, 2, 1.7, 1.4, 1.2, 1];
function fallbackLayout(n: number) {
  const W = 300, H = 100;
  const weights = Array.from({ length: n }, (_, i) => RANK_WEIGHT[i] ?? RANK_WEIGHT[RANK_WEIGHT.length - 1]);
  const total = weights.reduce((x, y) => x + y, 0);
  const areas = weights.map(v => (v / total) * W * H);
  const out: { l: number; t: number; w: number; h: number }[] = new Array(n);
  const sum = (a: number[]) => a.reduce((x, y) => x + y, 0);
  const worst = (row: number[], side: number) => {
    const s = sum(row);
    return Math.max((side * side * Math.max(...row)) / (s * s), (s * s) / (side * side * Math.min(...row)));
  };
  let x = 0, y = 0, w = W, h = H, i = 0;
  const put = (k: number, rx: number, ry: number, rw: number, rh: number) => { out[k] = { l: (rx / W) * 100, t: (ry / H) * 100, w: (rw / W) * 100, h: (rh / H) * 100 }; };
  while (i < n) {
    const side = Math.min(w, h);
    const row = [areas[i]];
    let j = i + 1;
    while (j < n && worst([...row, areas[j]], side) <= worst(row, side)) { row.push(areas[j]); j++; }
    const s = sum(row);
    if (w >= h) {
      const cw = s / h; let cy = y;
      row.forEach((a, k) => { const ch = a / cw; put(i + k, x, cy, cw, ch); cy += ch; });
      x += cw; w -= cw;
    } else {
      const rh = s / w; let cx = x;
      row.forEach((a, k) => { const cw = a / rh; put(i + k, cx, y, cw, rh); cx += cw; });
      y += rh; h -= rh;
    }
    i = j;
  }
  return out;
}

// Rupiah selalu ditulis penuh dan tanpa angka di belakang koma: 12623571.43 -> "Rp 12.623.571".
const rupiah = (n: number) => `${n < 0 ? '−' : ''}Rp ${Math.round(Math.abs(n)).toLocaleString('id-ID')}`;
const rupiahArah = (n: number) => `${n > 0 ? '+' : ''}${rupiah(n)}`;

// Empat tingkat warna, bukan gradasi: dua blok bisa langsung dibandingkan. Teks putih terbaca di semuanya.
const BATAS = [0, 5, 15, 30];
const HIJAU = ['#2F855A', '#15803D', '#166534', '#14532D'];
const MERAH = ['#D14343', '#B91C1C', '#991B1B', '#7F1D1D'];
const TETAP = '#6B7280', TANPA = '#52525B';
const tingkat = (p: number) => BATAS.filter(b => Math.abs(p) >= b).length - 1;
const berubah = (p: number | null): p is number => p !== null && Math.abs(p) >= 0.05;

function warna(i: TopItem) {
  if (i.is_new) return HIJAU[1];
  if (i.change_pct === null) return TANPA;
  if (!berubah(i.change_pct)) return TETAP;
  return (i.change_pct > 0 ? HIJAU : MERAH)[tingkat(i.change_pct)];
}

function persen(p: number) {
  const a = Math.abs(p);
  const isi = a >= 1000 ? '999+' : a.toLocaleString('id-ID', { minimumFractionDigits: a >= 100 ? 0 : 1, maximumFractionDigits: a >= 100 ? 0 : 1 });
  return `${berubah(p) ? (p > 0 ? '+' : '−') : ''}${isi}%`;
}

// ---- Ukuran huruf mengikuti kotaknya ----
// Lebar teks diukur sungguhan, lalu dipilih isi terlengkap yang muat dengan huruf yang nyaman dibaca. Kalau kotaknya kecil, yang dilepas
// isinya dulu (porsi, selisih, jumlah, lalu nilai), bukan hurufnya yang dipaksakan. Yang selalu ada: nama dan persentase (atau nilainya).
const JARAK = 12, JARAK_Y = 8, SELA = 4, TERKECIL = 11;      // px
const UTAMA_X = 1.4, KECIL_X = 0.86;                         // angka utama dan keterangan, dibanding ukuran nama
let kanvas: CanvasRenderingContext2D | null = null;
function lebar(teks: string, px: number, tebal: number, font: string) {
  kanvas ??= document.createElement('canvas').getContext('2d');
  if (!kanvas) return teks.length * px * 0.6;
  kanvas.font = `${tebal} ${px}px ${font}`;
  return kanvas.measureText(teks).width;
}
/** Bagi nama ke paling banyak `maks` baris yang muat, atau null. */
function pecah(nama: string, px: number, w: number, maks: number, font: string, diGaris = false): string[] | null {
  const baris: string[] = [];
  for (const kata of nama.split(diGaris ? /\s+|(?<=\/)/ : /\s+/)) {
    const akhir = baris[baris.length - 1] ?? '', gabung = `${akhir}${akhir && !akhir.endsWith('/') ? ' ' : ''}${kata}`;
    if (baris.length && lebar(gabung, px, 600, font) <= w) baris[baris.length - 1] = gabung;
    else if (lebar(kata, px, 600, font) <= w) baris.push(kata);
    else return diGaris || !nama.includes('/') ? null : pecah(nama, px, w, maks, font, true);      // baru dipenggal di "/" kalau katanya memang tidak muat
    if (baris.length > maks) return null;
  }
  return baris;
}
interface Susunan { px: number; kecil: number; utama: number; nama: string[]; meta: boolean; bawah: string[]; nomor: boolean }
/** `bawah` = keterangan di bawah angka utama, dari yang paling penting. */
function susun(w: number, h: number, nama: string, utama: string, panah: boolean, meta: string, bawah: string[], font: string): Susunan {
  const lw = w - 2 * JARAK - 2, lh = h - 2 * JARAK_Y, terbesar = Math.min(16, Math.max(12, Math.sqrt(w * h) / 23));
  const coba = (px: number, pakaiMeta: boolean, n: number, sisaNomor: number, kali = UTAMA_X): Susunan | null => {
    const kecil = Math.max(TERKECIL, px * KECIL_X), besar = px * kali;
    const baris = pecah(nama, px, lw - sisaNomor, 4, font), isi = bawah.slice(0, n);
    if (!baris || lebar(utama, besar, 700, font) + (panah ? besar * 1.2 : 0) > lw) return null;
    if ([...(pakaiMeta ? [meta] : []), ...isi].some(t => lebar(t, kecil, 500, font) > lw)) return null;
    const tinggi = px * 1.25 * baris.length + (pakaiMeta ? kecil * 1.4 : 0) + SELA + besar * 1.25 + kecil * 1.4 * isi.length;
    return tinggi <= lh ? { px, kecil, utama: besar, nama: baris, meta: pakaiMeta, bawah: isi, nomor: sisaNomor > 0 } : null;
  };
  // Nomor peringkat di pojok kanan atas hanya kalau namanya masih punya tempat.
  for (const nomor of [22, 0]) {
    for (let n = bawah.length; n >= 0; n--) for (const m of n ? [true, false] : [false]) {
      const x = coba(terbesar, m, n, nomor) ?? coba(12, m, n, nomor);
      if (x && (nomor === 0 || n > 0 || x.nama.length < 3)) return x;
    }
  }
  for (const kali of [UTAMA_X, 1.15]) for (const px of [11.5, 11, 10.5, 10]) { const x = coba(px, false, 0, 0, kali); if (x) return x; }
  return { px: 10, kecil: 10, utama: 14, nama: [nama], meta: false, bawah: [], nomor: false };
}

const PILIHAN: { value: TopCompare; label: string }[] = [
  { value: 'update', label: 'Last update' }, { value: '1m', label: '1 month' }, { value: '3m', label: '3 months' }, { value: 'ytd', label: 'This year' },
];

function Ringkas({ d }: { d: TopItems }) {
  if (!d.compare_date || d.total.change === null) {
    return (
      <p className="max-w-[90ch] text-sm text-neutral-700">{d.compare === 'update'
        ? 'Stock has been recorded only once, so there is nothing to compare yet. The colours appear after the next stock list or stock document.'
        : 'No stock was recorded yet at that time, so there is nothing to compare. Choose a shorter period.'}</p>
    );
  }
  const naik = d.total.change > 0, tetap = Math.abs(d.total.change) < 1;
  return (
    <div className="flex flex-wrap items-baseline justify-between gap-x-8 gap-y-2 text-sm text-neutral-700">
      <p>Total stock value <b className={`tabular-nums ${tetap ? 'text-neutral-900' : naik ? 'text-emerald-700' : 'text-rose-700'}`}>{tetap ? 'did not change' : `${rupiahArah(d.total.change)}${d.total.change_pct === null ? '' : ` (${persen(d.total.change_pct)})`}`}</b> since {fmtDate(d.compare_date)}</p>
      <p className="flex gap-4 tabular-nums"><span className="text-emerald-700"><b>{d.counts.up.toLocaleString('id-ID')}</b> up</span><span className="text-rose-700"><b>{d.counts.down.toLocaleString('id-ID')}</b> down</span><span><b>{d.counts.same.toLocaleString('id-ID')}</b> the same</span></p>
    </div>
  );
}

function Legenda({ adaBaru }: { adaBaru: boolean }) {
  const kotak = (c: string, judul: string) => <span key={c} title={judul} className="h-2.5 w-7 first:rounded-l last:rounded-r" style={{ background: c }} />;
  const rentang = (i: number) => (i === 3 ? 'more than 30%' : `${BATAS[i]} to ${BATAS[i + 1]}%`);
  return (
    <div className="flex flex-wrap items-center gap-x-6 gap-y-2 text-xs text-neutral-600">
      <span className="flex items-center gap-2">Down 30%
        <span className="flex gap-px">{[...MERAH].reverse().map((c, n) => kotak(c, `Down ${rentang(3 - n)}`))}{kotak(TETAP, 'No change')}{HIJAU.map((c, n) => kotak(c, `Up ${rentang(n)}`))}</span>
        Up 30%</span>
      {adaBaru && <span>New: no stock value at that time</span>}
      <span>A larger tile has a higher stock value</span>
    </div>
  );
}

function Blok({ i, n, b, luas, font, d, onOpen }: {
  i: TopItem; n: number; b: { l: number; t: number; w: number; h: number }; luas: { w: number; h: number }; font: string; d: TopItems; onOpen: (id: string) => void;
}) {
  const pct = i.is_new ? 'New' : i.change_pct === null ? null : persen(i.change_pct);
  const value = rupiah(i.value), selisih = i.change !== null && berubah(i.change_pct) ? rupiahArah(i.change) : null;
  const porsi = d.total.value > 0 ? `${((i.value / d.total.value) * 100).toLocaleString('id-ID', { maximumFractionDigits: 1 })}% of total stock` : null;
  const stok = i.has_qty ? itemQty(i) + (i.unit && i.unit !== '-' ? ` ${i.unit}` : '') : null;
  const Panah = !i.is_new && berubah(i.change_pct) ? (i.change_pct > 0 ? TrendingUp : TrendingDown) : null;
  const meta = [i.category, stok].filter(Boolean).join(', ');
  const u = susun((b.w / 100) * luas.w - 3, (b.h / 100) * luas.h - 3, i.name, pct ?? value, !!Panah, meta, [pct ? value : null, selisih, porsi].filter((x): x is string => !!x), font);
  const tip = [`${i.name} (${i.code})`, ...(meta ? [meta] : []), `Now: ${value}`, ...(d.compare_date ? [`${fmtDate(d.compare_date)}: ${i.value_before > 0 ? rupiah(i.value_before) : 'no stock value'}`] : []), ...(i.change !== null ? [`Change: ${rupiahArah(i.change)}`] : [])].join('\n');
  return (
    <div className="absolute p-[1.5px]" style={{ left: `${b.l}%`, top: `${b.t}%`, width: `${b.w}%`, height: `${b.h}%` }}>
      <button type="button" title={tip} aria-label={tip} onClick={() => onOpen(i.id)} style={{ background: warna(i), padding: `${JARAK_Y}px ${JARAK}px` }}
        className="relative flex h-full w-full min-w-0 flex-col justify-between overflow-hidden rounded-md text-left tabular-nums text-white transition-[filter] duration-200 hover:brightness-110 focus:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-white">
        {u.nomor && <span className="absolute text-[11px] leading-[1.4] text-white/80" style={{ right: JARAK, top: JARAK_Y }}>{n + 1}</span>}
        <span className="block max-w-full">
          <span className="block font-medium" style={{ fontSize: u.px, lineHeight: 1.25 }}>{u.nama.map((x, k) => <span key={k} className="block truncate">{x}</span>)}</span>
          {u.meta && meta && <span className="block whitespace-nowrap text-white/85" style={{ fontSize: u.kecil, lineHeight: 1.4 }}>{meta}</span>}
        </span>
        <span className="block max-w-full">
          <span className="flex items-center whitespace-nowrap font-semibold" style={{ fontSize: u.utama, lineHeight: 1.25, gap: '0.25em' }}>{Panah && <Panah size="0.85em" aria-hidden />}{pct ?? value}</span>
          {u.bawah.map((x, k) => <span key={k} className={`block whitespace-nowrap ${k ? 'text-white/85' : ''}`} style={{ fontSize: u.kecil, lineHeight: 1.4 }}>{x}</span>)}
        </span>
      </button>
    </div>
  );
}

/** Ukuran area peta di layar, ikut berubah saat jendela diperbesar / diperkecil. */
function Peta({ d, onOpen }: { d: TopItems; onOpen: (id: string) => void }) {
  const ref = useRef<HTMLDivElement>(null);
  const [luas, setLuas] = useState<{ w: number; h: number; font: string } | null>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ukur = () => setLuas({ w: el.clientWidth, h: el.clientHeight, font: getComputedStyle(el).fontFamily });
    const ro = new ResizeObserver(ukur);
    ro.observe(el);
    let hidup = true;
    void document.fonts?.ready.then(() => { if (hidup) ukur(); });      // lebar huruf baru benar setelah fontnya termuat
    return () => { hidup = false; ro.disconnect(); };
  }, []);
  const kotak = d.items.length !== 10 ? fallbackLayout(d.items.length) : luas && luas.w < SEMPIT ? LAYOUT10_SEMPIT : LAYOUT10;
  return (
    <div ref={ref} className="relative h-[700px] w-full overflow-hidden rounded-[10px] bg-white sm:h-[460px]">
      {luas && luas.w > 0 && d.items.map((i, n) => <Blok key={i.id} i={i} n={n} b={kotak[n]} luas={luas} font={luas.font} d={d} onOpen={onOpen} />)}
    </div>
  );
}

export default function InvTopTreemap({ clientId, asOf, onOpen }: { clientId: string; asOf: string; onOpen: (id: string) => void }) {
  const [banding, setBanding] = useState<TopCompare>('update');
  const muat = useInvData<TopItems | null>(`top:${clientId}:${asOf}:${banding}`, s => fetchTopItems(clientId, asOf, banding, s), null);
  const d = muat.data, items = d?.items ?? [];
  return (
    <FaCard title="Top 10 Items by Value" subtitle={d?.last_update ? `Green went up, red went down. Stock last recorded on ${fmtDate(d.last_update)}` : 'Green went up, red went down'} className="space-y-4"
      action={
        <div role="group" aria-label="Compare with" className="flex rounded-lg border border-neutral-300 bg-neutral-100 p-[3px]">
          {PILIHAN.map(p => (
            <button key={p.value} type="button" aria-pressed={banding === p.value} onClick={() => setBanding(p.value)}
              className={`whitespace-nowrap rounded-md px-3 py-1 text-xs font-medium focus:outline-none focus-visible:ring-2 focus-visible:ring-neutral-800 ${banding === p.value ? 'bg-white font-semibold text-neutral-900 shadow-sm' : 'text-neutral-600 hover:text-neutral-900'}`}>{p.label}</button>
          ))}
        </div>
      }>
      {muat.error && !d ? <p className="text-sm text-rose-700">{muat.error}</p>
        : !d ? <div className="h-[700px] animate-pulse rounded-[10px] sm:h-[460px] bg-neutral-100" />
        : !items.length ? <div className="rounded-[10px] border border-dashed border-neutral-300 px-4 py-10 text-center text-sm text-neutral-500">No stock value yet.</div>
        : (
          <div className={`space-y-3 transition-opacity ${muat.loading ? 'opacity-60' : ''}`}>
            <Ringkas d={d} />
            <Peta d={d} onOpen={onOpen} />
            {d.compare_date && <Legenda adaBaru={items.some(i => i.is_new)} />}
          </div>
        )}
    </FaCard>
  );
}
