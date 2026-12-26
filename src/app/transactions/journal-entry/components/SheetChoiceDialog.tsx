'use client';

// Muncul hanya kalau file tidak punya sheet GL / ADJ dan ada lebih dari satu sheet yang berisi jurnal.

import React, { useEffect, useState } from 'react';
import { Upload } from 'lucide-react';
import { Dialog } from '@/components/arap/JournalItemDialogs';
import { btnPrimary } from '@/components/arap/arapSalesUi';
import { rupiah } from '@/lib/receivablesPayablesStore';
import { selesaiPilihSheet, usePilihSheet } from '@/lib/jeSheetChoice';
import { mulaiBatch } from '@/lib/uploadBatch';
import { buatHandlerJournal } from '@/lib/uploadBatchHandlers';

export default function SheetChoiceDialog({ clientId, busy }: { clientId: string | null; busy: boolean }) {
  const p = usePilihSheet(clientId);
  const [pilih, setPilih] = useState<string[]>([]);
  useEffect(() => { setPilih([]); }, [p]);
  if (!p || busy) return null;
  const tutup = () => selesaiPilihSheet(p);
  const kirim = () => { selesaiPilihSheet(p); mulaiBatch('journal', p.clientId, [p.file], buatHandlerJournal(p.clientId, pilih)); };
  return (
    <Dialog title="Which sheets hold the journals?" onClose={tutup}
      description={<>{p.file.name} has no sheet named GL or ADJ. Choose only the sheets with original journals. Reports and copies would count the same amounts twice.</>}
      footer={<button type="button" disabled={!pilih.length} onClick={kirim} className={btnPrimary}><Upload size={13} /> Read {pilih.length || ''} {pilih.length === 1 ? 'sheet' : 'sheets'}</button>}>
      <ul className="divide-y divide-neutral-200 rounded-lg border border-neutral-300">
        {p.sheets.map(s => (
          <li key={s.sheet}>
            <label className="flex cursor-pointer items-center gap-3 px-3 py-2.5 hover:bg-neutral-50">
              <input type="checkbox" checked={pilih.includes(s.sheet)} onChange={e => setPilih(v => (e.target.checked ? [...v, s.sheet] : v.filter(x => x !== s.sheet)))} className="accent-neutral-800" />
              <span className="min-w-0 flex-1"><span className="font-semibold text-neutral-900">{s.sheet}</span>
                <span className="block text-neutral-500">{s.rows.toLocaleString('id-ID')} rows, debit {rupiah(s.debit)}, credit {rupiah(s.credit)}</span></span>
            </label>
          </li>
        ))}
      </ul>
    </Dialog>
  );
}
