'use client';

// Merapikan rincian AR / AP yang berasal dari jurnal: nama yang kosong, nama yang ejaannya berbeda, jatuh tempo, dan
// pembayaran yang belum punya tagihan. Backend: modules/finance/control_v1.py. Jurnalnya sendiri tidak diubah.

import React, { useEffect, useMemo, useRef, useState } from 'react';
import { toast } from 'sonner';
import { Loader2, X } from 'lucide-react';
import ZafebSelect from '@/components/shared/ZafebSelect';
import { fmtDate, rupiah, useArApData, type ArApDoc, type SideConfig } from '@/lib/receivablesPayablesStore';
import {
  fetchNameFiles, fetchPartyNames, keepNamesApart, matchJournalPayment, mergeNames, readNamesFromFiles, splitName, updateJournalItems, type NameFile, type PartyNames,
} from '@/lib/controlStore';
import { btnOutline, btnPrimary, btnSmall, inputCls } from './arapSalesUi';

export const NO_NAME = '(NO NAME)';
const jamak = (n: number, s: string) => `${n.toLocaleString('id-ID')} ${s}${n === 1 ? '' : 's'}`;

export function Dialog({ title, description, onClose, children, footer, wide }: {
  title: string; description?: React.ReactNode; onClose: () => void; children: React.ReactNode; footer?: React.ReactNode; wide?: boolean;
}) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', esc);
    ref.current?.focus();
    return () => window.removeEventListener('keydown', esc);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-neutral-900/40 p-4" onMouseDown={e => { if (e.target === e.currentTarget) onClose(); }}>
      <div ref={ref} tabIndex={-1} role="dialog" aria-modal="true" aria-label={title} className={`relative flex max-h-[88vh] w-full ${wide ? 'max-w-5xl' : 'max-w-3xl'} flex-col rounded-lg bg-white shadow-2xl panel-top-line focus:outline-none`}>
        <div className="flex items-start justify-between gap-3 border-b border-neutral-300 px-5 py-4">
          <div><h3 data-zafeb-type="section-heading" className="text-base font-semibold text-neutral-900">{title}</h3>{description && <p className="mt-0.5 text-xs text-neutral-500">{description}</p>}</div>
          <button type="button" onClick={onClose} aria-label="Close" className="rounded-lg p-1.5 text-neutral-500 hover:bg-neutral-100"><X size={18} /></button>
        </div>
        <div className="flex-1 overflow-y-auto px-5 py-4 text-xs text-neutral-800">{children}</div>
        <div className="flex flex-wrap justify-end gap-2 border-t border-neutral-300 px-5 py-3">{footer}<button type="button" onClick={onClose} className={btnOutline}>Close</button></div>
      </div>
    </div>
  );
}

/** Jalankan aksi simpan: satu per satu, pesan berhasil / gagal lewat toast. */
function useAksi() {
  const [busy, setBusy] = useState<string | null>(null);
  const jalan = async (key: string, fn: () => Promise<{ message: string } | void>): Promise<boolean> => {
    if (busy) return false;
    setBusy(key);
    try {
      const r = await fn();
      if (r?.message) toast.success(r.message);
      return true;
    } catch (e) {
      toast.error((e as Error).message || 'Not saved.');
      return false;
    } finally { setBusy(null); }
  };
  return { busy, jalan };
}

const thCls = 'border-y border-neutral-800 px-3 py-2 text-left font-bold';

/** Nama yang ejaannya berbeda untuk vendor / customer yang sama. */
export function NamesDialog({ cfg, clientId, onClose }: { cfg: SideConfig; clientId: string; onClose: () => void }) {
  const { data, error, loading } = useArApData<PartyNames | null>(`names:${cfg.side}:${clientId}`, s => fetchPartyNames(cfg.side, clientId, s), null);
  const { busy, jalan } = useAksi();
  const [pilihan, setPilihan] = useState<Record<string, string>>({});
  const [dari, setDari] = useState('');
  const [ke, setKe] = useState('');
  const satu = cfg.party.toLowerCase();
  const nama = (data?.parties ?? []).filter(p => p.name !== NO_NAME);
  const saldo = useMemo(() => new Map((data?.parties ?? []).map(p => [p.name, p])), [data]);
  const info = (n: string) => { const p = saldo.get(n); return p ? `${jamak(p.documents, 'entry').replace('entrys', 'entries')}, ${rupiah(p.balance)}` : ''; };
  return (
    <Dialog title={`${cfg.party} names`} onClose={onClose}
      description={`Combine names that belong to the same ${satu}, so payments are matched with the right ${cfg.docs.toLowerCase()}. Journals and amounts do not change, and you can separate the names again.`}>
      {error && <p className="mb-3 rounded-lg bg-rose-50 px-3 py-2 text-rose-700">{error}</p>}
      {!data ? <p className="flex items-center gap-2 py-6 text-neutral-500">{loading && <Loader2 size={14} className="animate-spin" />} Loading names…</p> : (
        <div className="space-y-6">
          <section>
            <h4 className="mb-2 text-sm font-semibold text-neutral-900">Names that look the same</h4>
            {data.suggestions.length === 0 ? <p className="text-neutral-500">No similar names found.</p> : (
              <ul className="divide-y divide-neutral-200 rounded-lg border border-neutral-300">
                {data.suggestions.map(s => {
                  const k = s.names.join('|'), pakai = pilihan[k] ?? s.suggested;
                  return (
                    <li key={k} className="flex flex-wrap items-center justify-between gap-3 px-3 py-3">
                      <fieldset className="min-w-0 flex-1 basis-72 space-y-1.5">
                        <legend className="sr-only">Name to keep</legend>
                        {s.names.map(n => (
                          <label key={n} className="flex cursor-pointer items-start gap-2">
                            <input type="radio" name={k} checked={pakai === n} onChange={() => setPilihan(p => ({ ...p, [k]: n }))} className="mt-0.5 accent-neutral-800" />
                            <span><span className="font-medium text-neutral-900">{n}</span><span className="block text-neutral-500">{info(n)}</span></span>
                          </label>
                        ))}
                      </fieldset>
                      <div className="flex gap-2">
                        <button type="button" disabled={!!busy} onClick={() => jalan(k, () => mergeNames(cfg.side, clientId, s.names, pakai))} className={btnPrimary}>{busy === k && <Loader2 size={13} className="animate-spin" />} Combine</button>
                        <button type="button" disabled={!!busy} onClick={() => jalan(`x${k}`, () => keepNamesApart(cfg.side, clientId, s.names))} className={btnOutline}>Not the same</button>
                      </div>
                    </li>
                  );
                })}
              </ul>
            )}
          </section>
          <section>
            <h4 className="mb-2 text-sm font-semibold text-neutral-900">Combine other names</h4>
            <div className="flex flex-wrap items-end gap-3">
              <label className="min-w-0 flex-1 basis-56">Change this name
                <ZafebSelect aria-label="Name to change" value={dari} onChange={e => setDari(e.target.value)} className={`${inputCls} mt-1`}><option value="">Choose a name</option>{nama.map(p => <option key={p.name} value={p.name}>{p.name}</option>)}</ZafebSelect></label>
              <label className="min-w-0 flex-1 basis-56">to
                <ZafebSelect aria-label="Name to keep" value={ke} onChange={e => setKe(e.target.value)} className={`${inputCls} mt-1`}><option value="">Choose a name</option>{nama.filter(p => p.name !== dari).map(p => <option key={p.name} value={p.name}>{p.name}</option>)}</ZafebSelect></label>
              <button type="button" disabled={!dari || !ke || !!busy} className={btnPrimary}
                onClick={async () => { if (await jalan('manual', () => mergeNames(cfg.side, clientId, [dari], ke))) { setDari(''); setKe(''); } }}>Combine</button>
            </div>
          </section>
          {data.merged.length > 0 && (
            <section>
              <h4 className="mb-2 text-sm font-semibold text-neutral-900">Combined names</h4>
              <ul className="divide-y divide-neutral-200 rounded-lg border border-neutral-300">
                {data.merged.map(m => (
                  <li key={m.name} className="flex items-center justify-between gap-3 px-3 py-2">
                    <span className="min-w-0">{m.name} is shown as <b className="font-semibold">{m.party}</b></span>
                    <button type="button" disabled={!!busy} onClick={() => jalan(`s${m.name}`, () => splitName(cfg.side, clientId, m.name))} className={btnSmall}>Separate</button>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>
      )}
    </Dialog>
  );
}

/** Baris jurnal yang belum punya nama: baca dari file Excel aslinya, sisanya diisi sendiri. */
export function MissingNamesDialog({ cfg, clientId, docs, onClose }: { cfg: SideConfig; clientId: string; docs: ArApDoc[]; onClose: () => void }) {
  const file = useArApData<NameFile[] | null>(`namefiles:${clientId}`, s => fetchNameFiles(clientId, s), null);
  const { busy, jalan } = useAksi();
  const input = useRef<HTMLInputElement>(null);
  const [isi, setIsi] = useState<Record<string, string>>({});
  const satu = cfg.party.toLowerCase();
  const kosong = docs.filter(d => d.party === NO_NAME && d.source && d.source !== 'document' && d.outstanding !== 0);
  const nama = useMemo(() => Array.from(new Set(docs.map(d => d.party))).filter(p => p !== NO_NAME).sort(), [docs]);
  const baca = (f?: File) => jalan('file', async () => {
    const { data: r } = await readNamesFromFiles(clientId, f);
    if (r.filled) {
      if (r.filled >= r.lines) onClose();   // semuanya terisi, tidak ada lagi yang perlu dikerjakan di sini
      return { message: `${jamak(r.filled, 'name')} filled in from the file.` };
    }
    throw new Error(r.failed_files.length ? `${r.failed_files.join(', ')} could not be read.` : r.missing_files.length ? `The original file ${r.missing_files.join(', ')} is not stored anymore. Choose it from your computer.`
      : `No ${satu} name was found for these journals in the file.`);
  });
  const ada = file.data ?? [], hilang = ada.filter(f => !f.available);
  return (
    <Dialog title={`Journals without a ${satu} name`} onClose={onClose}
      description={`Files uploaded earlier did not keep the ${satu} name separately. The app can read it again from the original file. Journals and amounts do not change.`}>
      <div className="space-y-5">
        {ada.length > 0 && (
          <section className="rounded-lg border border-neutral-300 bg-neutral-50 px-4 py-3">
            <ul className="mb-3 space-y-1">{ada.map(f => <li key={f.id}><b className="font-semibold">{f.file_name}</b>, {jamak(f.lines, 'line')} without a name{f.available ? '' : '. The stored copy was not found.'}</li>)}</ul>
            <div className="flex flex-wrap gap-2">
              {ada.length > hilang.length && <button type="button" disabled={!!busy} onClick={() => baca()} className={btnPrimary}>{busy === 'file' && <Loader2 size={13} className="animate-spin" />} {busy === 'file' ? 'Reading the file…' : 'Read names from the original file'}</button>}
              <button type="button" disabled={!!busy} onClick={() => input.current?.click()} className={btnOutline}>Choose the file myself</button>
              <input ref={input} type="file" accept=".xlsx,.xlsm,.xls,.csv" className="hidden" onChange={e => { const f = e.target.files?.[0]; e.target.value = ''; if (f) void baca(f); }} />
            </div>
          </section>
        )}
        {kosong.length === 0 ? <p className="text-neutral-500">Every journal here has a name.</p> : (
          <section>
            <h4 className="mb-2 text-sm font-semibold text-neutral-900">Or type the name</h4>
            <datalist id="arap-names">{nama.map(n => <option key={n} value={n} />)}</datalist>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[620px]">
                <thead><tr className="bg-neutral-300 text-black"><th className={thCls}>Date</th><th className={thCls}>Journal</th><th className={`${thCls} text-right`}>Amount</th><th className={thCls}>{cfg.party} name</th></tr></thead>
                <tbody>{kosong.slice(0, 100).map(d => (
                  <tr key={d.id} className="border-b border-neutral-200 align-top">
                    <td className="whitespace-nowrap px-3 py-2 text-neutral-500">{fmtDate(d.date)}</td>
                    <td className="px-3 py-2"><span className="font-medium">{d.no}</span><span className="block max-w-[34ch] truncate text-neutral-500" title={d.description ?? ''}>{d.description}</span></td>
                    <td className="whitespace-nowrap px-3 py-2 text-right tabular-nums">{rupiah(d.outstanding || d.total)}</td>
                    <td className="px-3 py-2"><div className="flex gap-2">
                      <input list="arap-names" aria-label={`${cfg.party} name for ${d.no}`} value={isi[d.id] ?? ''} onChange={e => setIsi(s => ({ ...s, [d.id]: e.target.value }))} className={inputCls} />
                      <button type="button" disabled={!isi[d.id]?.trim() || !!busy} onClick={() => jalan(d.id, () => updateJournalItems(cfg.side, clientId, [d.id], { party: isi[d.id] }))} className={btnSmall}>Save</button>
                    </div></td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
            {kosong.length > 100 && <p className="pt-2 text-neutral-500">Showing 100 of {kosong.length}.</p>}
          </section>
        )}
      </div>
    </Dialog>
  );
}

/** Jatuh tempo untuk tagihan dari jurnal: tanggal jurnal + sekian hari. */
export function DueDatesDialog({ cfg, clientId, docs, onClose }: { cfg: SideConfig; clientId: string; docs: ArApDoc[]; onClose: () => void }) {
  const { busy, jalan } = useAksi();
  const [hari, setHari] = useState('30');
  const [pihak, setPihak] = useState('');
  const semua = docs.filter(d => d.no_due_date && d.outstanding > 0);
  const kena = semua.filter(d => !pihak || d.party === pihak);
  const daftar = Array.from(new Set(semua.map(d => d.party))).sort();
  const n = Number(hari), sah = /^\d+$/.test(hari) && n <= 3650;
  return (
    <Dialog title="Set due dates" onClose={onClose} description={`Journals have no due date, so the age of these ${cfg.docs.toLowerCase()} is not known yet. Use the payment terms you agreed with the ${cfg.party.toLowerCase()}.`}
      footer={<button type="button" disabled={!sah || !kena.length || !!busy} className={btnPrimary}
        onClick={async () => { if (await jalan('due', () => updateJournalItems(cfg.side, clientId, kena.map(d => d.id), { due_days: n }))) onClose(); }}>
        {busy && <Loader2 size={13} className="animate-spin" />} Set for {jamak(kena.length, cfg.doc.toLowerCase())}</button>}>
      <div className="flex flex-wrap gap-4">
        <label className="flex-1 basis-56">{cfg.party}
          <ZafebSelect aria-label={cfg.party} value={pihak} onChange={e => setPihak(e.target.value)} className={`${inputCls} mt-1`}><option value="">All {cfg.parties.toLowerCase()} without a due date</option>{daftar.map(p => <option key={p} value={p}>{p}</option>)}</ZafebSelect></label>
        <label className="w-52">Days after the journal date
          <input inputMode="numeric" value={hari} onChange={e => setHari(e.target.value.trim())} aria-invalid={!sah} className={`${inputCls} mt-1`} /></label>
      </div>
      {!sah && <p className="mt-1 text-rose-700">Enter a number from 0 to 3650.</p>}
      <p className="mt-3 text-neutral-500">To set one {cfg.doc.toLowerCase()} only, open it from the list and change its due date there.</p>
    </Dialog>
  );
}

/** Pembayaran dari jurnal yang belum punya tagihan. */
export function PaymentsDialog({ cfg, clientId, docs, onClose, onNames }: { cfg: SideConfig; clientId: string; docs: ArApDoc[]; onClose: () => void; onNames: () => void }) {
  const { busy, jalan } = useAksi();
  const [pilih, setPilih] = useState<Record<string, string>>({});
  const bayar = docs.filter(d => d.status === 'unapplied');
  return (
    <Dialog title={`${cfg.settle}s without ${/^[aeiou]/i.test(cfg.doc) ? 'an' : 'a'} ${cfg.doc.toLowerCase()}`} onClose={onClose}
      description={`These ${cfg.settle.toLowerCase()}s already reduce the total. Matching them shows which ${cfg.docs.toLowerCase()} are settled.`}>
      {bayar.length === 0 ? <p className="py-4 text-neutral-500">Every {cfg.settle.toLowerCase()} is matched.</p> : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[640px]">
            <thead><tr className="bg-neutral-300 text-black"><th className={thCls}>{cfg.party}</th><th className={thCls}>Journal</th><th className={`${thCls} text-right`}>Not matched</th><th className={thCls}>{cfg.doc}</th></tr></thead>
            <tbody>{bayar.map(b => {
              const buka = docs.filter(d => d.party === b.party && d.source && d.source !== 'document' && d.outstanding > 0);
              return (
                <tr key={b.id} className="border-b border-neutral-200 align-top">
                  <td className="px-3 py-2 font-medium text-neutral-900">{b.party}</td>
                  <td className="px-3 py-2">{b.no}<span className="block text-neutral-500">{fmtDate(b.date)}</span></td>
                  <td className="whitespace-nowrap px-3 py-2 text-right font-semibold tabular-nums">{rupiah(-b.outstanding)}</td>
                  <td className="px-3 py-2">
                    {buka.length ? (
                      <div className="flex gap-2">
                        <ZafebSelect aria-label={`${cfg.doc} for ${b.no}`} value={pilih[b.id] ?? ''} onChange={e => setPilih(p => ({ ...p, [b.id]: e.target.value }))} className={inputCls}>
                          <option value="">Choose {/^[aeiou]/i.test(cfg.doc) ? 'an' : 'a'} {cfg.doc.toLowerCase()}</option>
                          {buka.map(d => <option key={d.id} value={d.id}>{d.no}, {fmtDate(d.date)}, {rupiah(d.outstanding)}</option>)}
                        </ZafebSelect>
                        <button type="button" disabled={!pilih[b.id] || !!busy} onClick={() => jalan(b.id, () => matchJournalPayment(cfg.side, clientId, b.id, 'bill', pilih[b.id]))} className={btnSmall}>Match</button>
                        <button type="button" disabled={!!busy} title="Same amount first, then the oldest" onClick={() => jalan(b.id, () => matchJournalPayment(cfg.side, clientId, b.id, 'auto'))} className={btnSmall}>Automatic</button>
                      </div>
                    ) : <span className="text-neutral-500">No open {cfg.doc.toLowerCase()} for this name. {b.party !== NO_NAME && <button type="button" onClick={onNames} className="font-semibold text-neutral-900 underline underline-offset-2">Check for a different spelling</button>}</span>}
                  </td>
                </tr>
              );
            })}</tbody>
          </table>
        </div>
      )}
    </Dialog>
  );
}
