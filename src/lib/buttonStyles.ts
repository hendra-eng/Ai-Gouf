// Gaya tombol yang sama di semua halaman (contohnya halaman Balance Sheet):
//   hijau = tombol yang mengerjakan sesuatu: download, upload, tambah, simpan
//   putih = tombol yang hanya mengganti tampilan: tab, saringan, pilihan periode
// Tidak ada tombol berlatar hitam.

/** Ditambahkan di belakang gaya tombol putih supaya menjadi hijau dengan ukuran yang sama. */
export const GREEN = '!border-primary !bg-primary !text-white hover:!bg-blue-700';

/** Wadah abu-abu untuk sederet pilihan; pilihan yang aktif berwarna putih. */
export const switchBox = 'inline-flex w-fit max-w-full flex-wrap gap-0.5 rounded-lg border border-neutral-300 bg-neutral-100 p-[3px]';
export const switchItem = (active: boolean) =>
  `inline-flex items-center gap-1.5 whitespace-nowrap rounded-md px-3 py-1.5 text-xs transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/40 disabled:cursor-not-allowed disabled:opacity-40 ${active ? 'bg-white font-semibold text-neutral-900 shadow-sm' : 'font-medium text-neutral-600 hover:text-neutral-900'}`;
