'use client';

// Tombol Export yang benar-benar mengunduh file. Dipakai halaman yang tabelnya cukup diekspor apa adanya.

import { GREEN } from '@/lib/buttonStyles';
import React, { useState } from 'react';
import { Download } from 'lucide-react';
import { toast } from 'sonner';
import { btnOutline, Menu, MenuItem } from '@/components/arap/arapSalesUi';
import { downloadTable, type ExportFormat, type ExportSpec } from '@/lib/tableExport';

const PILIHAN: [ExportFormat, string][] = [['xlsx', 'Excel'], ['pdf', 'PDF'], ['csv', 'CSV']];

export default function ExportMenu<T>({ spec, disabled }: { spec: () => ExportSpec<T> | null; disabled?: boolean }) {
  const [sibuk, setSibuk] = useState(false);
  const unduh = async (format: ExportFormat) => {
    const s = spec();
    if (!s || !s.rows.length) { toast.info('There is nothing to export yet.'); return; }
    setSibuk(true);
    try { await downloadTable(format, s); } catch { toast.error('The file could not be created. Try again.'); } finally { setSibuk(false); }
  };
  return (
    <Menu width="w-32" button={() => <button type="button" disabled={disabled || sibuk} className={`${btnOutline} ${GREEN}`}><Download size={13} /> {sibuk ? 'Preparing…' : 'Export'}</button>}>
      {tutup => PILIHAN.map(([f, label]) => <MenuItem key={f} onClick={() => { tutup(); void unduh(f); }}>{label}</MenuItem>)}
    </Menu>
  );
}
