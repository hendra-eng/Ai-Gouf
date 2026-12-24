// Token desain bersama 6 halaman Financial Statements (P&L, Balance Sheet, Cash Flow,
// Changes in Equity, Notes, Mapping). Ubah di sini -> semua halaman ikut.
//
// Arti warna SAMA di semua halaman supaya pengguna cukup belajar sekali:
//   own  (hijau)  = yang dihasilkan / dimiliki : pendapatan, aset, arus kas operasi
//   owe  (amber)  = yang dikeluarkan / terutang : beban, liabilitas, arus kas pendanaan
//   keep (biru)   = yang tersisa untuk pemilik  : laba bersih, ekuitas, perubahan kas bersih
//   alt  (ungu)   = kategori tambahan           : arus kas investasi
//   neg  (merah)  = hanya untuk nilai negatif / penurunan, tidak pernah untuk kategori
// Urutan own-owe-keep-alt sudah lolos uji kontras & buta warna (deutan/protan/tritan).

export const FS = {
  own: '#0F7D4E',
  owe: '#D97706',
  keep: '#0284C7',
  alt: '#7C3AED',
  neg: '#DC2626',
  rest: '#CBD5E1',
  ink: '#171717',
  grid: '#E5E5E5',
  axis: '#737373',
} as const;

/** Versi terang untuk dipakai di atas panel hijau gelap (StatementSummary). */
export const FS_ON_DARK: Record<string, string> = {
  [FS.own]: '#4ADE80',
  [FS.owe]: '#FBBF24',
  [FS.keep]: '#38BDF8',
  [FS.alt]: '#C4B5FD',
  [FS.neg]: '#FCA5A5',
  [FS.rest]: 'rgba(255,255,255,0.35)',
};

/** Urutan kategori untuk donut / komposisi (slot terakhir = "Other"). */
export const FS_SERIES = [FS.own, FS.owe, FS.keep, FS.alt, '#DB2777', FS.rest];

// ── Permukaan & kontrol ──────────────────────────────────────────────

export const cardCls = 'card-elevated-md rounded-xl';
const focusCls = 'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/40';
export const btnGhost = `inline-flex h-9 items-center justify-center gap-1.5 whitespace-nowrap rounded-lg border border-neutral-300 bg-white px-3 text-xs font-medium text-neutral-900 transition-colors hover:border-neutral-500 hover:bg-neutral-50 disabled:cursor-not-allowed disabled:opacity-50 ${focusCls}`;
export const btnPrimary = `inline-flex h-9 items-center justify-center gap-1.5 whitespace-nowrap rounded-lg border border-primary bg-primary px-3.5 text-xs font-semibold text-white transition-colors hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-50 ${focusCls}`;
export const btnIcon = `${btnGhost} w-9 !px-0`;
export const controlCls = 'h-9 w-full rounded-lg border border-neutral-300 bg-white px-3 text-xs text-neutral-900 transition-colors hover:border-neutral-500 focus:border-primary focus:outline-none focus:ring-2 focus:ring-primary/20';
export const fieldLabelCls = 'mb-1 block text-[11px] font-medium text-neutral-500';
export { focusCls };
