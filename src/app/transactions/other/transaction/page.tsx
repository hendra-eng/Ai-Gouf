import { redirect } from 'next/navigation';

// Halaman lama. Transaksinya tampil di halaman Other yang sekarang.
export default function Page() {
  redirect('/transactions/other?tab=transaction');
}
