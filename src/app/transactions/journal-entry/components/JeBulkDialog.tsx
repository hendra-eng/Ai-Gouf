'use client';

// Satu dialog untuk Approve dan Post banyak jurnal: pilih bulan, lihat jumlah dan total, jalankan, lalu baca hasilnya.
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { toast } from 'sonner';
import { AlertTriangle, CheckCircle, Send, X } from 'lucide-react';
import { salesFont } from '@/app/transactions/sales/components/salesFont';
import Link from 'next/link';
import { useAuth } from '@/lib/auth';
import { useActiveClient } from '@/lib/activeClient';
import { fetchJournalSetting } from '@/lib/settingsStore';
import { formatAccountingDate } from '@/lib/transactionTime';
import { JE_ACTION_LEVEL, jeRoleLevel, runJeDraftAction, type JeStatusActionResult, type JeUiEntry } from '@/lib/journalEntryStore';

const angka = (n: number) => n.toLocaleString('id-ID');
const jurnal = (n: number) => `${angka(n)} ${n === 1 ? 'journal' : 'journals'}`;
const bulanDari = (e: JeUiEntry) => (e.date || '').slice(0, 7);
const namaBulan = (k: string) => (k ? new Date(`${k}-01T00:00:00`).toLocaleDateString('en-GB', { month: 'long', year: 'numeric' }) : 'No date');

type Peringatan = { id: string; je_number: string; warnings: string[] };
type Dilewati = JeStatusActionResult['skipped'];

export default function JeBulkDialog({ action, entries, onClose }: { action: 'approve' | 'post'; entries: JeUiEntry[]; onClose: (selesai: boolean) => void }) {
  // Daftar dibekukan saat dibuka: data di halaman berubah selama proses berjalan.
  // Urut tanggal lalu nomor JE, supaya nomor jurnal buku besar juga urut waktu.
  const [semua] = useState(() => [...entries].sort((a, b) => (a.date || '').localeCompare(b.date || '') || a.jeNumber.localeCompare(b.jeNumber, undefined, { numeric: true })));
  const { user } = useAuth();
  const { activeClientId } = useActiveClient();
  // Perusahaan yang mewajibkan pemeriksa berbeda: beri tahu sebelum dijalankan, bukan setelah semuanya ditolak.
  const [bolehSendiri, setBolehSendiri] = useState(true);
  useEffect(() => {
    if (action !== 'approve' || !activeClientId) return;
    let batal = false;
    fetchJournalSetting(activeClientId).then(s => { if (!batal) setBolehSendiri(s.allow_self_approval); }).catch(() => { /* server tetap memeriksa */ });
    return () => { batal = true; };
  }, [action, activeClientId]);
  const bisaPost = action === 'approve' && jeRoleLevel(user?.role) >= JE_ACTION_LEVEL.post;
  const [bulan, setBulan] = useState('all');
  const [lanjutPost, setLanjutPost] = useState(false);
  const [jalan, setJalan] = useState<{ label: string; done: number; total: number } | null>(null);
  const [cek, setCek] = useState<{ rows: Peringatan[]; jawab: (ya: boolean) => void } | null>(null);
  const [hasil, setHasil] = useState<{ approved: number; posted: number; skipped: Dilewati; error: string } | null>(null);
  const kotak = useRef<HTMLDivElement>(null);

  const perBulan = useMemo(() => {
    const m = new Map<string, number>();
    semua.forEach(e => m.set(bulanDari(e), (m.get(bulanDari(e)) ?? 0) + 1));
    return [...m].sort(([a], [b]) => a.localeCompare(b));
  }, [semua]);
  const pilih = useMemo(() => (bulan === 'all' ? semua : semua.filter(e => bulanDari(e) === bulan)), [semua, bulan]);
  const buatanSendiri = bolehSendiri ? 0 : pilih.filter(e => e.creatorId === user?.id).length;
  const total = pilih.reduce((s, e) => s + e.totalDebit, 0);
  const tanggal = pilih.map(e => (e.date || '').slice(0, 10)).filter(Boolean).sort();

  const tutup = () => { if (jalan && !cek) return; cek?.jawab(false); onClose(!!hasil); };
  useEffect(() => { kotak.current?.focus(); }, []);
  useEffect(() => {
    const k = (e: KeyboardEvent) => { if (e.key === 'Escape') { e.stopPropagation(); tutup(); } };
    document.addEventListener('keydown', k, true);
    return () => document.removeEventListener('keydown', k, true);
  });

  const mulai = async () => {
    const skipped: Dilewati = [];
    let approved = 0, posted = 0, error = '', batal = false;
    const kerja = async (aksi: 'approve' | 'post', ids: string[]) => {
      const label = aksi === 'approve' ? 'Approving' : 'Posting to the ledger';
      setJalan({ label: aksi === 'post' ? 'Checking before posting' : label, done: 0, total: ids.length });
      const r = await runJeDraftAction(aksi, ids, {
        onProgress: (done, tot) => setJalan({ label, done, total: tot }),
        onWarnings: rows => new Promise<boolean>(jawab => setCek({ rows, jawab: ya => { setCek(null); batal = !ya; if (ya) setJalan({ label, done: 0, total: ids.length }); jawab(ya); } })),
      });
      skipped.push(...r.skipped);
      return r.done.map(d => String(d.id));
    };
    try {
      let ids = pilih.map(e => e.id);
      if (action === 'approve') {
        ids = await kerja('approve', ids);
        approved = ids.length;
      }
      if ((action === 'post' || (lanjutPost && bisaPost)) && ids.length) posted = (await kerja('post', ids)).length;
    } catch (e) {
      if (!batal) error = e instanceof Error ? e.message : 'The process stopped before it finished.';
    }
    setJalan(null);
    if (batal && !skipped.length) {
      toast.info(approved ? `${jurnal(approved)} approved, nothing posted yet` : 'Nothing was posted');
      onClose(approved > 0);
      return;
    }
    if (!error && !skipped.length) {
      toast.success(posted ? `${jurnal(posted)} posted to the ledger` : `${jurnal(approved)} approved`);
      onClose(true);
      return;
    }
    setHasil({ approved, posted, skipped, error });
  };

  const alasan = useMemo(() => {
    const m = new Map<string, string[]>();
    hasil?.skipped.forEach(s => m.set(s.reason, [...(m.get(s.reason) ?? []), s.je_number ?? s.id]));
    return [...m].sort((a, b) => b[1].length - a[1].length);
  }, [hasil]);

  const judul = action === 'approve' ? 'Approve journals' : 'Post journals to the ledger';
  const btn = 'inline-flex items-center justify-center gap-1.5 rounded-lg px-4 py-2 text-sm font-semibold shadow-sm disabled:opacity-50';
  const kedua = `${btn} border border-neutral-300 bg-white text-neutral-800 hover:border-neutral-700`;
  const utama = `${btn} bg-[#0F7D4E] text-white hover:bg-[#0B653E]`;

  return createPortal(
    <div className={`${salesFont.className} fixed inset-0 z-[70] flex items-center justify-center bg-black/40 p-4`} onMouseDown={e => { if (e.target === e.currentTarget) tutup(); }}>
      <div ref={kotak} tabIndex={-1} role="dialog" aria-modal="true" aria-label={judul} className="relative flex max-h-[85vh] w-full max-w-lg flex-col overflow-hidden rounded-[10px] border border-neutral-300 bg-white shadow-xl outline-none">
        <span className="absolute inset-x-0 top-0 h-0.5 bg-neutral-800" />
        <div className="flex items-center justify-between gap-3 border-b border-neutral-200 px-5 pb-3 pt-4">
          <h2 className="text-base font-semibold text-neutral-900">{hasil ? 'Finished with notes' : cek ? 'Please check these first' : judul}</h2>
          <button type="button" onClick={tutup} disabled={!!jalan && !cek} aria-label="Close" className="rounded p-1 text-neutral-500 hover:bg-neutral-100 disabled:opacity-40"><X size={16} /></button>
        </div>

        <div className="min-h-0 flex-1 overflow-y-auto px-5 py-4 text-sm text-neutral-700">
          {cek ? (
            <>
              <p>{jurnal(cek.rows.length)} may need a closer look. This does not mean they are wrong.</p>
              <ul className="mt-3 divide-y divide-neutral-200 border-y border-neutral-200 text-xs">
                {cek.rows.slice(0, 100).map(r => (
                  <li key={r.id} className="py-2"><span className="font-semibold text-neutral-900">{r.je_number}</span>{r.warnings.map(w => <span key={w} className="block text-neutral-600">{w}</span>)}</li>
                ))}
              </ul>
              {cek.rows.length > 100 && <p className="mt-2 text-xs text-neutral-500">And {angka(cek.rows.length - 100)} more.</p>}
            </>
          ) : jalan ? (
            <div className="py-4" aria-live="polite">
              <div className="flex justify-between text-sm font-semibold text-neutral-900"><span>{jalan.label}…</span><span className="tabular-nums">{angka(jalan.done)} of {angka(jalan.total)}</span></div>
              <div className="mt-2 h-2 overflow-hidden rounded-full bg-neutral-200"><div className="h-full rounded-full bg-[#0F7D4E] transition-[width]" style={{ width: `${jalan.total ? (jalan.done / jalan.total) * 100 : 0}%` }} /></div>
              <p className="mt-3 text-xs text-neutral-500">Keep this page open until it finishes.</p>
            </div>
          ) : hasil ? (
            <>
              {(hasil.approved > 0 || hasil.posted > 0) && <p className="flex items-center gap-2 font-semibold text-emerald-800"><CheckCircle size={16} /> {[hasil.approved ? `${jurnal(hasil.approved)} approved` : '', hasil.posted ? `${jurnal(hasil.posted)} posted` : ''].filter(Boolean).join(', ')}</p>}
              {hasil.error && <p className="mt-2 rounded-lg border border-red-200 bg-red-50 p-3 text-red-800">{hasil.error}</p>}
              {alasan.length > 0 && <p className="mt-3 font-semibold text-neutral-900">{jurnal(hasil.skipped.length)} not processed</p>}
              <ul className="mt-2 divide-y divide-neutral-200 border-y border-neutral-200 text-xs empty:hidden">
                {alasan.map(([r, no]) => <li key={r} className="py-2"><span className="block text-neutral-900">{r}</span><span className="text-neutral-500">{no.slice(0, 5).join(', ')}{no.length > 5 ? ` and ${angka(no.length - 5)} more` : ''}</span></li>)}
              </ul>
            </>
          ) : (
            <div className="space-y-4">
              {perBulan.length > 1 && (
                <label className="block text-xs font-semibold text-neutral-700">Month
                  <select value={bulan} onChange={e => setBulan(e.target.value)} className="mt-1 block w-full rounded-lg border border-neutral-300 bg-white px-3 py-2 text-sm font-medium text-neutral-900 focus:border-neutral-700 focus:outline-none focus:ring-2 focus:ring-neutral-300">
                    <option value="all">All months ({angka(semua.length)})</option>
                    {perBulan.map(([k, n]) => <option key={k} value={k}>{namaBulan(k)} ({angka(n)})</option>)}
                  </select>
                </label>
              )}
              <dl className="divide-y divide-neutral-200 rounded-lg border border-neutral-200 bg-neutral-50 px-3">
                {[['Journals', angka(pilih.length)], ['Total', `Rp ${angka(total)}`], ['Dates', tanggal.length ? (tanggal[0] === tanggal[tanggal.length - 1] ? formatAccountingDate(tanggal[0]) : `${formatAccountingDate(tanggal[0])} to ${formatAccountingDate(tanggal[tanggal.length - 1])}`) : 'No date']].map(([k, v]) => (
                  <div key={k} className="flex justify-between gap-3 py-2"><dt>{k}</dt><dd className="font-semibold tabular-nums text-neutral-900">{v}</dd></div>
                ))}
              </dl>
              {buatanSendiri > 0 && (
                <div className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-xs text-amber-900">
                  <p className="font-semibold">You created {buatanSendiri === pilih.length ? (pilih.length === 1 ? 'this journal' : 'all of these journals') : `${angka(buatanSendiri)} of these journals`}</p>
                  <p className="mt-1">This company requires someone else to approve them. Ask a colleague with Supervisor access or higher to do it.
                    {jeRoleLevel(user?.role) >= 5 && <> If you work alone, you can change this rule in <Link href="/settings/company" className="font-semibold underline">Settings, Company</Link>.</>}</p>
                </div>
              )}
              {bisaPost && (
                <label className="flex cursor-pointer items-start gap-2.5">
                  <input type="checkbox" checked={lanjutPost} onChange={e => setLanjutPost(e.target.checked)} className="mt-0.5 accent-neutral-800" />
                  <span><span className="font-semibold text-neutral-900">Also post them to the ledger</span><span className="block text-xs text-neutral-500">Posted journals appear in the General Ledger and financial statements.</span></span>
                </label>
              )}
              {action === 'post' && <p className="text-xs text-neutral-500">Posted journals appear in the General Ledger and financial statements. After that they can only be corrected with a reversal.</p>}
            </div>
          )}
        </div>

        {!(jalan && !cek) && (
          <div className="flex flex-wrap justify-end gap-2 border-t border-neutral-200 px-5 py-3">
            {cek ? <>
              <button type="button" className={kedua} onClick={() => cek.jawab(false)}>Stop here</button>
              <button type="button" className={utama} onClick={() => cek.jawab(true)}><AlertTriangle size={14} /> Post anyway</button>
            </> : hasil ? <button type="button" className={utama} onClick={() => onClose(true)}>Close</button> : <>
              <button type="button" className={kedua} onClick={() => onClose(false)}>Cancel</button>
              <button type="button" className={utama} disabled={!pilih.length || (buatanSendiri === pilih.length)} onClick={mulai}>
                {action === 'post' || lanjutPost ? <Send size={14} /> : <CheckCircle size={14} />} {action === 'post' ? 'Post' : lanjutPost ? 'Approve and post' : 'Approve'} {jurnal(pilih.length)}
              </button>
            </>}
          </div>
        )}
      </div>
    </div>, document.body);
}
