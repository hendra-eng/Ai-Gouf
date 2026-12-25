'use client';

// Urutan kerja Journal Entry dalam satu panel: buat -> setujui -> posting -> selesai.
// Langkah yang harus dikerjakan berikutnya memakai tombol hijau, jadi pengguna tidak perlu menebak.
import React, { useContext, useMemo, useState } from 'react';
import Link from 'next/link';
import { BadgeCheck, CheckCircle, FilePlus2, Send } from 'lucide-react';
import { useAuth } from '@/lib/auth';
import { useActiveClient } from '@/lib/activeClient';
import { JE_ACTION_FROM, JE_ACTION_LEVEL, jeRoleLevel, useJeSourceFiles, type JeUiEntry } from '@/lib/journalEntryStore';
import JeBulkDialog from './JeBulkDialog';
import { JeUploadContext } from './JeUploadContext';

const BASE = '/transactions/journal-entry';
const angka = (n: number) => n.toLocaleString('id-ID');
const rupiah = (rows: JeUiEntry[]) => `Rp ${angka(Math.round(rows.reduce((s, e) => s + e.totalDebit, 0) * 100) / 100)}`;

export type JeStage = 'open' | 'approved' | 'posted';

export default function JeProgress({ entries, onCreate, creating, stage, onStage }: {
  entries: JeUiEntry[];
  /** Halaman Source Data: jurnal dibuat langsung di sini. Halaman lain: tombolnya membuka Source Data. */
  onCreate?: () => void;
  creating?: string;
  /** Halaman JE Transaction: angka bisa diklik untuk menyaring tabel. */
  stage?: string;
  onStage?: (s: JeStage) => void;
}) {
  const { user } = useAuth();
  const { activeClientId } = useActiveClient();
  const upload = useContext(JeUploadContext);
  const { files } = useJeSourceFiles(activeClientId);
  const level = jeRoleLevel(user?.role);
  const [dialog, setDialog] = useState<'approve' | 'post' | null>(null);

  const { buka, siap, posted, aktif } = useMemo(() => {
    const aktif = entries.filter(e => e.status !== 'rejected');
    return {
      aktif, posted: aktif.filter(e => e.status === 'posted'), siap: aktif.filter(e => e.status === 'approved'),
      buka: aktif.filter(e => JE_ACTION_FROM.approve.includes(e.status)),
    };
  }, [entries]);
  const belumDibuat = files.reduce((s, f) => s + (f.rows_pending ?? 0), 0);
  const persen = aktif.length ? Math.floor((posted.length / aktif.length) * 100) : 0;
  const berikut = belumDibuat ? 0 : buka.length ? 1 : siap.length ? 2 : 3;

  const tombol = (utama: boolean) => `inline-flex items-center gap-1.5 whitespace-nowrap rounded-lg px-3 py-1.5 text-xs font-semibold shadow-sm transition-colors disabled:cursor-not-allowed disabled:opacity-50 ${utama ? 'bg-[#0F7D4E] text-white hover:bg-[#0B653E]' : 'border border-neutral-300 bg-white text-neutral-800 hover:border-neutral-700'}`;
  const kosong = (t: string) => <span className="text-xs text-neutral-500">{t}</span>;

  const langkah: { label: string; n: number; note: string; icon: React.ElementType; stage?: JeStage; aksi: React.ReactNode }[] = [
    {
      label: 'To create', n: belumDibuat, icon: FilePlus2, note: belumDibuat ? 'Read from uploaded files' : 'All uploaded files are done',
      aksi: belumDibuat
        ? onCreate
          ? <button type="button" onClick={onCreate} disabled={!!creating} className={tombol(berikut === 0)}><FilePlus2 size={13} /> {creating || 'Create journals'}</button>
          : <Link href={`${BASE}/source-data`} className={tombol(berikut === 0)}><FilePlus2 size={13} /> Create journals</Link>
        : <button type="button" onClick={upload.open} disabled={upload.busy} className={tombol(false)}>{upload.busy ? 'Uploading…' : 'Upload a file'}</button>,
    },
    {
      label: 'To approve', n: buka.length, icon: CheckCircle, stage: 'open', note: rupiah(buka),
      aksi: !buka.length ? kosong('Nothing waiting') : level >= JE_ACTION_LEVEL.approve
        ? <button type="button" onClick={() => setDialog('approve')} className={tombol(berikut === 1)}><CheckCircle size={13} /> Approve</button> : kosong('A Supervisor approves these'),
    },
    {
      label: 'To post', n: siap.length, icon: Send, stage: 'approved', note: rupiah(siap),
      aksi: !siap.length ? kosong('Nothing waiting') : level >= JE_ACTION_LEVEL.post
        ? <button type="button" onClick={() => setDialog('post')} className={tombol(berikut === 2)}><Send size={13} /> Post to ledger</button> : kosong('A Manager posts these'),
    },
    {
      label: 'Posted', n: posted.length, icon: BadgeCheck, stage: 'posted', note: rupiah(posted),
      aksi: (
        <div className="flex w-full items-center gap-2">
          <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-neutral-200"><div className="h-full rounded-full bg-[#0F7D4E]" style={{ width: `${persen}%` }} /></div>
          <span className="text-xs font-semibold tabular-nums text-neutral-700">{persen}%</span>
        </div>
      ),
    },
  ];

  return (
    <section aria-label="Journal progress" className="relative overflow-hidden rounded-[10px] border border-neutral-300 bg-white shadow-sm">
      <span className="absolute inset-x-0 top-0 z-10 h-0.5 bg-neutral-800" />
      <ol className="grid grid-cols-2 gap-px bg-neutral-200 xl:grid-cols-4">
        {langkah.map((l, i) => {
          const Icon = l.icon;
          const terpilih = !!l.stage && stage === l.stage;
          const isi = (
            <>
              <span className="flex items-start justify-between gap-2">
                <span className="text-xs font-semibold uppercase tracking-wide text-neutral-600">{l.label}</span>
                <span className="hidden h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-neutral-100 text-neutral-700 ring-1 ring-neutral-200 sm:flex"><Icon size={16} /></span>
              </span>
              <span className={`mt-1 block text-lg font-semibold tabular-nums tracking-tight ${l.n ? 'text-neutral-900' : 'text-neutral-400'}`}>{angka(l.n)}</span>
              <span className="mt-0.5 block truncate text-[11px] text-neutral-500" title={l.note}>{l.note}</span>
            </>
          );
          return (
            <li key={l.label} aria-current={berikut === i ? 'step' : undefined} className={`flex flex-col gap-3 p-4 pt-5 ${terpilih ? 'bg-neutral-100' : 'bg-white'}`}>
              {l.stage && onStage
                ? <button type="button" aria-pressed={terpilih} title={terpilih ? 'Show all journals' : `Show only these ${angka(l.n)}`} onClick={() => onStage(l.stage!)} className="block w-full rounded text-left outline-none hover:opacity-70 focus-visible:ring-2 focus-visible:ring-neutral-700">{isi}</button>
                : l.stage ? <Link href={`${BASE}/transactions?status=${l.stage}`} className="block rounded outline-none hover:opacity-70 focus-visible:ring-2 focus-visible:ring-neutral-700">{isi}</Link> : <div>{isi}</div>}
              <div className="mt-auto flex min-h-[30px] items-center">{l.aksi}</div>
            </li>
          );
        })}
      </ol>
      {dialog && <JeBulkDialog action={dialog} entries={dialog === 'approve' ? buka : siap} onClose={() => setDialog(null)} />}
    </section>
  );
}
