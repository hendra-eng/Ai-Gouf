// File Journal Entry tanpa sheet GL / ADJ menunggu pengguna memilih sheet. Disimpan di sini supaya tidak hilang kalau upload
// selesai saat pengguna sedang di halaman lain; dialognya (SheetChoiceDialog) tampil begitu halaman Journal Entry dibuka.

import { useSyncExternalStore } from 'react';
import { toast } from 'sonner';
import type { JeSheetOption } from '@/lib/journalEntryStore';

export interface SheetChoice { file: File; clientId: string; sheets: JeSheetOption[] }

let antrean: SheetChoice[] = [];
const pendengar = new Set<() => void>();
const kabari = () => pendengar.forEach(f => f());

export function mintaPilihSheet(p: SheetChoice) {
  antrean = [...antrean, p];
  kabari();
  if (!window.location.pathname.startsWith('/transactions/journal-entry')) {
    toast.warning(`${p.file.name} is waiting for you`, { description: 'Open Journal Entry and choose which sheets hold the journals.', duration: 20000 });
  }
}

export function selesaiPilihSheet(p: SheetChoice) {
  antrean = antrean.filter(x => x !== p);
  kabari();
}

const langganan = (f: () => void) => { pendengar.add(f); return () => { pendengar.delete(f); }; };
const kosong: SheetChoice[] = [];

export function usePilihSheet(clientId: string | null): SheetChoice | null {
  const semua = useSyncExternalStore(langganan, () => antrean, () => kosong);
  return semua.find(x => x.clientId === clientId) ?? null;
}
