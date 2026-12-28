'use client';

// Buku besar dari klien dibandingkan dengan jurnal di aplikasi: total keduanya dan baris yang hanya ada di salah satunya.

import React, { useState } from 'react';
import { btnSmall } from '@/components/arap/arapSalesUi';
import { fmtDate, rupiah } from '@/lib/receivablesPayablesStore';
import type { LedgerCompare, LedgerLine } from '@/lib/controlStore';

export function LedgerLines({ title, lines, count }: { title: string; lines: LedgerLine[]; count: number }) {
  return (
    <div className="min-w-0">
      <h5 className="mb-1 font-semibold text-neutral-900">{title}</h5>
      {!lines.length ? <p className="text-neutral-500">Nothing.</p> : (
        <ul className="max-h-60 divide-y divide-neutral-200 overflow-y-auto border-y border-neutral-200">{lines.map((l, i) => (
          <li key={i} className="flex items-start justify-between gap-3 py-1.5">
            <span className="min-w-0"><span className="font-medium text-neutral-900">{l.number || '—'}</span> <span className="text-neutral-500">{fmtDate(l.date)}</span><span className="block truncate text-neutral-500" title={l.description}>{l.description}</span></span>
            <span className="whitespace-nowrap font-medium tabular-nums">{rupiah(l.amount)}</span>
          </li>
        ))}</ul>
      )}
      {count > lines.length && <p className="pt-1 text-neutral-500">Showing the {lines.length} largest of {count.toLocaleString('id-ID')}.</p>}
    </div>
  );
}

export default function LedgerCompareView({ data }: { data: LedgerCompare }) {
  const [buka, setBuka] = useState(false);
  const beda = data.only_file_count + data.only_journals_count;
  return (
    <section className="rounded-lg border border-neutral-300 px-4 py-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="min-w-0 flex-1 basis-72">
          <b className="text-sm text-neutral-900">{beda ? `After the opening balance, ${beda.toLocaleString('id-ID')} lines are not the same as the journals` : 'After the opening balance, the ledger is the same as the journals'}</b>
          <span className="mt-0.5 block text-neutral-600">{fmtDate(data.from)} to {fmtDate(data.to)}: {rupiah(data.file)} in the ledger, {rupiah(data.journals)} in the journals.{beda ? ` Difference ${rupiah(data.difference)}. This does not change what you save here.` : ''}</span>
        </p>
        {beda > 0 && <button type="button" aria-expanded={buka} onClick={() => setBuka(x => !x)} className={btnSmall}>{buka ? 'Hide the lines' : 'Show the lines'}</button>}
      </div>
      {buka && (
        <div className="mt-3 grid grid-cols-1 gap-6 md:grid-cols-2">
          <LedgerLines title={`Only in the ledger, ${rupiah(data.only_file_total)}`} lines={data.only_file} count={data.only_file_count} />
          <LedgerLines title={`Only in the journals, ${rupiah(data.only_journals_total)}`} lines={data.only_journals} count={data.only_journals_count} />
        </div>
      )}
    </section>
  );
}
