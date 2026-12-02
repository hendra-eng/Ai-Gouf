// Pengisi kolom tambahan sheet GL dari data transaksi yang SUDAH ADA di aplikasi (tanpa AI, tanpa menebak):
//   N  Bank              nama akun, hanya untuk baris akun bank
//   O  Payment ID        hanya bila tertulis eksplisit di keterangan ("Payment ID: ...", "Pay No ...")
//   P  Order ID          hanya bila tertulis eksplisit ("Order ID: ...", "Order #...")
//   Q  Refund            "Refund" bila keterangan menyebut refund / pengembalian dana / retur penjualan
//   R  Room No./Recon No. hanya bila tertulis ("Kamar 205", "Room 12B")
// Kolom rekonsiliasi (rekon, selisih, Rekon Pendapatan, NOMINAL, LOOKUP, Check) sengaja TIDAK diisi: datanya dari luar
// aplikasi (rekening koran / laporan PMS). Kolom reklass (AB-AD) butuh keputusan akuntan.
// Semua sel hasil ekstraksi diberi latar kuning (sama seperti Isi AI) supaya direview.

/** `sys` = nilai dari data sistem (pasti, tidak perlu ditandai review); tanpa `sys` = hasil ekstraksi teks. */
export interface GlExtra { idx: number; col: number; value: string; sys?: boolean }

export const GL_COL_BANK = 14;
export const GL_COL_PAYMENT = 15;
export const GL_COL_ORDER = 16;
export const GL_COL_REFUND = 17;
export const GL_COL_ROOM = 18;

// ID harus mengandung minimal 1 angka supaya kata biasa ("Payment for ...") tidak ikut terambil.
const ID = String.raw`(?=[A-Z0-9\-\/_]*\d)([A-Z0-9][A-Z0-9\-\/_]{2,})`;
const PAYMENT_RE = new RegExp(String.raw`\b(?:payment|pay|pmt)\b\s*(?:id|no|number|ref)?\s*[:#.\-]?\s*${ID}`, 'i');
const ORDER_RE = new RegExp(String.raw`\border\b\s*(?:id|no|number)?\s*[:#.\-]?\s*${ID}`, 'i');
const ROOM_RE = /\b(?:no\.?\s*kamar|kamar|room|rm)\s*[:#.\-]?\s*(\d{1,4}[A-Z]?)\b/i;
const REFUND_RE = /\b(refund|pengembalian\s+dana|retur\s+penjualan|chargeback)\b/i;
const BANK_NAME_RE = /\b(bank|bca|bni|bri|mandiri|cimb|permata|danamon|ocbc|maybank|btn|btpn)\b/i;
const NOT_BANK_RE = /piutang|receivable|utang|hutang|payable|biaya|beban|expense|fee|charge/i;

const first = (re: RegExp, text: string): string | null => {
  const m = re.exec(text);
  return m ? m[1].toUpperCase() : null;
};

// Payment ID untuk baris Cash & Bank yang nomor referensi banknya kosong (mis. Mandiri): kode yang TERTULIS di uraian,
// disalin apa adanya (tanpa AI, tanpa menebak): kode berawalan 3 huruf + angka panjang ("UBP602123998028000008")
// atau angka 16-22 digit. Bukan nomor referensi resmi bank, jadi sel diberi latar kuning untuk direview.
const KODE_URAIAN_RE = /\b(UBP[A-Z0-9]{12,30}|\d{8}[A-Z]{4}ID[A-Z]{2}[A-Z0-9]{3,}|[A-Z]{3}\d{15,22}|\d{16,22})\b/;

/** Kode transaksi yang tertulis di uraian (null = tidak ada). */
export function kodeDariUraian(uraian: string | null | undefined): string | null {
  const m = KODE_URAIAN_RE.exec(bersihkanKeterangan(uraian));
  return m ? m[1] : null;
}

/** Sel tambahan untuk satu baris GL. `idx` = indeks baris di array rows (diisi pemanggil). */
export function extrasForLine(idx: number, accountName: string, description: string): GlExtra[] {
  const out: GlExtra[] = [];
  const text = description ?? '';
  const name = (accountName ?? '').trim();
  if (name && BANK_NAME_RE.test(name) && !NOT_BANK_RE.test(name)) out.push({ idx, col: GL_COL_BANK, value: name });
  const pay = first(PAYMENT_RE, text);
  if (pay) out.push({ idx, col: GL_COL_PAYMENT, value: pay });
  const order = first(ORDER_RE, text);
  if (order) out.push({ idx, col: GL_COL_ORDER, value: order });
  if (REFUND_RE.test(text)) out.push({ idx, col: GL_COL_REFUND, value: 'Refund' });
  const room = first(ROOM_RE, text);
  if (room) out.push({ idx, col: GL_COL_ROOM, value: room });
  return out;
}

// ── Nama pihak & pembersihan keterangan untuk transaksi rekening koran ───────────────────────────────────────
// Uraian transfer antarbank memuat kode BIC bank lawan + "/" + nama, mis. "... CENAIDJA/ASEP SURYONO 2026061814239344".
// Pola yang SAMA dipakai backend (backend/modules/transactions/pihak_uraian.py) dan SQL backfill.
const PIHAK_RE = /[A-Z]{4}ID[A-Z]{2}\/([A-Z][A-Za-z .,'&-]{1,80})/;

// BNI: "PEMINDAHAN DARI 502438160 Bpk JOERG ALEXANDER MANFRED 944981" / "PEMINDAHAN KE 223682820 Ibu NI PUTU SRI MULIANI 973023".
// Nama = teks sesudah nomor rekening (sapaan Bpk/Ibu dibuang), berhenti di nomor jurnal di ujung atau tanda "|".
const PIHAK_BNI_RE = /PEMINDAHAN\s+(?:DARI|KE)\s+\d+\s+(?:(?:Bpk|Ibu|Sdr|Sdri|Tn|Ny|Bp)\.?\s+)?([A-Za-z][A-Za-z .'&-]{2,60}?)(?=\s+\d{5,}\s*$|\s*\||\s*$)/i;

/** Nama pihak yang tertulis eksplisit di uraian (null = tidak ada, tidak menebak). */
export function pihakDariUraian(uraian: string | null | undefined): string | null {
  const teks = bersihkanKeterangan(uraian);
  const m = PIHAK_RE.exec(teks) ?? PIHAK_BNI_RE.exec(teks);
  if (!m) return null;
  const nama = m[1].replace(/\s+/g, ' ').replace(/^[ .,&-]+|[ .,&-]+$/g, '');
  return nama.length >= 3 ? nama.slice(0, 255) : null;
}

/** Buang sisipan sistem "[Auto rule: ...]" dari keterangan (tetap tersimpan di database, hanya tidak ikut ke Excel). */
export function bersihkanKeterangan(ket: string | null | undefined): string {
  return (ket ?? '').replace(/\s*\[Auto rule:[^\]]*\]?\s*$/i, '').trim();
}

