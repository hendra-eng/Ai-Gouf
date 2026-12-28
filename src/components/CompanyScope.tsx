'use client';

// Isi halaman dibuat ulang setiap perusahaan aktif berganti. Tanpa ini tabel, dialog, dan pilihan milik perusahaan sebelumnya masih
// tampil di bawah nama perusahaan yang baru sampai datanya selesai dimuat -- dan bisa ikut diekspor.

import React, { useState } from 'react';
import { usePathname } from 'next/navigation';
import { useActiveClient } from '@/lib/activeClient';

// Halaman yang menampilkan banyak perusahaan, atau yang mengganti perusahaan sebagai bagian dari kerjanya sendiri: isinya tidak dibuang.
// /transactions sudah punya CompanyTransactionScope.
const LINTAS_PERUSAHAAN = ['/clients', '/year-end-closing', '/coa/opening-balances', '/agentic-ai', '/zafeb-ai', '/transactions'];
const lintas = (path: string) => path === '/reports' || LINTAS_PERUSAHAAN.some(p => path === p || path.startsWith(`${p}/`));

export default function CompanyScope({ children }: { children: React.ReactNode }) {
  const { activeClientId } = useActiveClient();
  const path = usePathname() ?? '';
  // Perusahaan pertama yang terpilih saat aplikasi dibuka bukan pergantian: halamannya tidak perlu dibuat dua kali.
  const [milik, setMilik] = useState({ id: activeClientId, ganti: 0 });
  if (activeClientId !== milik.id) setMilik({ id: activeClientId, ganti: milik.ganti + (milik.id === null ? 0 : 1) });
  return <React.Fragment key={lintas(path) ? 'semua' : milik.ganti}>{children}</React.Fragment>;
}
