// Nominal di form jurnal. Nilai disimpan polos ("1500000.5"); tampilan memakai format Indonesia ("1.500.000,5").
// Jurnal maksimal 2 desimal, jadi satu pemisah yang diikuti tepat 3 angka pasti pemisah ribuan, bukan desimal.

/** "1.500.000", "1,500,000.50", "Rp 1.000,5", "1500000.5" -> "1500000.5". Teks yang bukan angka dikembalikan apa adanya. */
export function bacaNominal(teks: string): string {
  const asli = teks.trim();
  let s = asli.replace(/^Rp\.?\s*/i, '').replace(/\s/g, '');
  if (s === '' || s === '-') return '';
  if (!/^\d[\d.,]*$/.test(s)) return asli;
  const titik = s.lastIndexOf('.');
  const koma = s.lastIndexOf(',');
  let desimal = -1;
  if (titik >= 0 && koma >= 0) desimal = Math.max(titik, koma);
  else {
    const p = Math.max(titik, koma);
    if (p >= 0) {
      const banyak = s.split(s[p]).length > 2;
      const ribuan = banyak || (s.length - p - 1 === 3 && !/^0+$/.test(s.slice(0, p)));
      if (!ribuan) desimal = p;
    }
  }
  const bulat = (desimal >= 0 ? s.slice(0, desimal) : s).replace(/[.,]/g, '').replace(/^0+(?=\d)/, '');
  s = desimal >= 0 ? s.slice(desimal + 1).replace(/[.,]/g, '') : '';
  return s ? `${bulat || '0'}.${s}` : bulat;
}

/** "1500000.5" -> "1.500.000,5" */
export function tulisNominal(nilai: string): string {
  if (!/^\d+(\.\d+)?$/.test(nilai)) return nilai;
  const [b, d] = nilai.split('.');
  return b.replace(/\B(?=(\d{3})+(?!\d))/g, '.') + (d ? ',' + d : '');
}
