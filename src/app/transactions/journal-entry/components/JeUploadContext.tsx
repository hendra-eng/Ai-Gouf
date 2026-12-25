'use client';

import React, { createContext, useContext } from 'react';
import Link from 'next/link';
import { Plus, Upload } from 'lucide-react';

/** Membuka pilihan file milik header Journal Entry, supaya tab mana pun memakai jalur upload yang sama. */
export const JeUploadContext = createContext<{ open: () => void; busy: boolean }>({ open: () => {}, busy: false });

/** Tampilan saat perusahaan belum punya data: langsung menunjukkan apa yang harus dilakukan. */
export function JeEmptyState({ title = 'No journals yet' }: { title?: string }) {
  const { open, busy } = useContext(JeUploadContext);
  return (
    <div className="flex flex-col items-center gap-3 rounded-[10px] border-2 border-dashed border-neutral-300 bg-neutral-50 px-6 py-14 text-center">
      <span className="flex h-12 w-12 items-center justify-center rounded-lg bg-white text-neutral-700 ring-1 ring-neutral-300"><Upload size={22} /></span>
      <div>
        <p className="text-base font-semibold text-neutral-900">{title}</p>
        <p className="mx-auto mt-1 max-w-md text-sm text-neutral-600">Drop the company’s Excel or CSV file here. Dates, accounts and amounts are read automatically, and every transaction gets its own journal number.</p>
      </div>
      <div className="flex flex-wrap justify-center gap-2">
        <button type="button" onClick={open} disabled={busy} className="inline-flex items-center gap-1.5 rounded-lg bg-[#0F7D4E] px-4 py-2 text-sm font-semibold text-white shadow-sm hover:bg-[#0B653E] disabled:opacity-50"><Upload size={14} /> {busy ? 'Uploading…' : 'Choose file'}</button>
        <Link href="/transactions/journal-entry/new" className="inline-flex items-center gap-1.5 rounded-lg border border-neutral-300 bg-white px-4 py-2 text-sm font-semibold text-neutral-800 shadow-sm hover:border-neutral-700"><Plus size={14} /> Enter one manually</Link>
      </div>
    </div>
  );
}
