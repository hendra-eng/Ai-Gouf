'use client';

// Baris AR / AP yang tidak bisa dipasangkan sendiri oleh aplikasi: kelebihan bayar, pembayaran tanpa tagihan, dan tagihan yang sangat lama.
// Usulan dari nilai yang sama selalu ada; saran AI hanya kalau diminta, dan baru berlaku sesudah disetujui. Backend: opening_items_v1.py.

import React, { useMemo, useState } from 'react';
import { toast } from 'sonner';
import { Loader2, Sparkles } from 'lucide-react';
import { jamak, listThCls } from '@/components/shared/ListUploadParts';
import { applySuggestions, askAiSuggestions, fetchOpenBills, fetchToCheck, markChecked, matchJournalPayment, updateJournalItems, type AiSuggestion, type CheckBill, type CheckLine, type CheckList } from '@/lib/controlStore';
import { fmtDate, rupiah, useArApData, type SideConfig } from '@/lib/receivablesPayablesStore';
import { btnOutline, btnPrimary, btnSmall, inputCls } from './arapSalesUi';
import { Dialog } from './JournalItemDialogs';

/** Pilih tagihan sendiri, mis. untuk cicilan: tagihannya lebih besar dari pembayarannya. */
function BillPicker({ cfg, clientId, line, busy, onPick, onCancel }: { cfg: SideConfig; clientId: string; line: CheckLine; busy: boolean; onPick: (b: CheckBill) => void; onCancel: () => void }) {
  const { data, error } = useArApData<CheckBill[] | null>(`open-bills:${cfg.side}:${clientId}`, s => fetchOpenBills(cfg.side, clientId, s), null);
  const [cari, setCari] = useState('');
  const n = -line.amount, banyak = cfg.docs.toLowerCase();
  const pilihan = useMemo(() => {
    const kata = cari.toLowerCase().split(/\s+/).filter(Boolean);
    const teks = (b: CheckBill) => `${b.number} ${b.party} ${b.notes ?? ''} ${Math.round(b.open)}`.toLowerCase();
    // Yang cukup untuk pembayaran ini dan sudah ada saat dibayar lebih dulu, lalu yang tanggalnya terdekat.
    const jarak = (b: CheckBill) => Math.abs(new Date(b.date).getTime() - new Date(line.date).getTime());
    return (data ?? []).filter(b => (!line.party || !b.party || b.party === line.party) && kata.every(k => teks(b).includes(k)))
      .sort((a, b) => Number(b.open >= n - 1) - Number(a.open >= n - 1) || Number(a.date > line.date) - Number(b.date > line.date) || jarak(a) - jarak(b));
  }, [data, cari, line, n]);
  return (
    <div className="rounded-lg border border-neutral-400 bg-white p-3">
      <div className="flex gap-2"><input autoFocus aria-label={`Search the open ${banyak}`} placeholder="Number, description, or amount" value={cari} onChange={e => setCari(e.target.value)} className={inputCls} />
        <button type="button" onClick={onCancel} className={btnSmall}>Cancel</button></div>
      {error ? <p className="mt-2 text-rose-700">{error}</p> : !data ? <p className="mt-2 flex items-center gap-2 text-neutral-500"><Loader2 size={12} className="animate-spin" /> Loading the open {banyak}…</p>
        : !pilihan.length ? <p className="mt-2 text-neutral-500">No open {banyak} found.</p> : (
          <ul className="mt-2 max-h-56 divide-y divide-neutral-200 overflow-y-auto border-y border-neutral-200">{pilihan.slice(0, 50).map(b => (
            <li key={b.id}><button type="button" disabled={busy} onClick={() => onPick(b)} className="block w-full px-2 py-1.5 text-left hover:bg-neutral-100 focus-visible:bg-neutral-100 disabled:opacity-60">
              <span className="flex justify-between gap-3"><span className="min-w-0 truncate"><b className="font-semibold text-neutral-900">{b.number}</b> <span className="text-neutral-500">{fmtDate(b.date)}</span></span><span className="whitespace-nowrap tabular-nums">{rupiah(b.open)} open</span></span>
              <span className="block truncate text-neutral-500" title={b.notes}>{[b.party, b.notes].filter(Boolean).join(', ') || 'No description'}</span></button></li>
          ))}</ul>
        )}
      {data && pilihan.length > 50 && <p className="mt-1.5 text-neutral-500">Showing 50 of {pilihan.length.toLocaleString('id-ID')}. Type to narrow it down.</p>}
    </div>
  );
}

export default function DataToCheckDialog({ cfg, clientId, onClose, onBack }: { cfg: SideConfig; clientId: string; onClose: () => void; onBack?: () => void }) {
  const satu = cfg.doc.toLowerCase(), pihak = cfg.party.toLowerCase(), se = /^[aeiou]/.test(satu) ? 'an' : 'a';
  const { data, error } = useArApData<CheckList | null>(`to-check:${cfg.side}:${clientId}`, s => fetchToCheck(cfg.side, clientId, s), null);
  const [busy, setBusy] = useState<string | null>(null);
  const [saran, setSaran] = useState<Record<string, AiSuggestion> | null>(null);
  const [nama, setNama] = useState<Record<string, string>>({});
  const [semua, setSemua] = useState(false);
  const [pilih, setPilih] = useState<string | null>(null);
  const [gagal, setGagal] = useState<{ number: string; reason: string }[]>([]);

  const jalan = async (key: string, fn: () => Promise<string>) => {
    if (busy) return;
    setBusy(key);
    try { toast.success(await fn()); } catch (e) { toast.error((e as Error).message); } finally { setBusy(null); }
  };
  const lepas = (id: string) => setSaran(s => { if (!s) return s; const { [id]: _buang, ...sisa } = s; return sisa; });
  const pakai = async (s: AiSuggestion) => {
    if (s.kind === 'match' && s.bill) await matchJournalPayment(cfg.side, clientId, s.id, 'bill', s.bill.id);
    else if (s.party) await updateJournalItems(cfg.side, clientId, [s.id], { party: s.party });
    lepas(s.id);
  };
  const tanyaAi = () => jalan('ai', async () => {
    const r = await askAiSuggestions(cfg.side, clientId);
    setSaran(Object.fromEntries(r.items.map(i => [i.id, i])));
    return r.items.length ? `AI has a suggestion for ${jamak(r.items.length, 'line')}. Check each one before you use it.` : 'AI found nothing it was sure enough about.';
  });
  const terima = () => jalan('all', async () => {
    setGagal([]);
    const r = (await applySuggestions(cfg.side, clientId, Object.values(saran ?? {}).map(i => ({ id: i.id, ...(i.kind === 'match' && i.bill ? { bill_id: i.bill.id } : { party: i.party ?? '' }) })))).data;
    const sisa = new Set(r.failed.map(x => x.id));
    setSaran(s => Object.fromEntries(Object.entries(s ?? {}).filter(([id]) => sisa.has(id))));
    setGagal(r.failed);
    if (!r.used) throw new Error('None of the suggestions could be used. The reasons are listed at the top.');
    return `${jamak(r.used, 'suggestion')} used.${r.failed.length ? ` ${r.failed.length} could not be used, the reasons are listed at the top.` : ''}`;
  });
  const ket = (l: CheckLine) => l.reason === 'overpaid' ? 'Paid more than its amount' : l.reason === 'old' ? 'More than a year old at the opening balance' : l.amount < 0 ? `${cfg.settle} without ${se} ${satu}` : 'No match';
  const urut = [...(data?.items ?? [])].sort((a, b) => Number(!!saran?.[b.id]) - Number(!!saran?.[a.id]));
  const tampil = semua ? urut : urut.slice(0, 40);
  const jumlahSaran = Object.keys(saran ?? {}).length;

  return (
    <Dialog wide title="Lines to check" onClose={onClose}
      description={`The app could not settle these by number or amount. They already count in the total, so the balance is right. Checking them shows which ${cfg.docs.toLowerCase()} are really open.`}
      footer={<>{onBack && <button type="button" disabled={!!busy} onClick={onBack} className={btnOutline}>Back</button>}
        {jumlahSaran > 1 && <button type="button" disabled={!!busy} onClick={terima} className={btnPrimary}>{busy === 'all' && <Loader2 size={13} className="animate-spin" />} Use all {jumlahSaran} suggestions</button>}</>}>
      {error && <p role="alert" className="mb-3 rounded-lg bg-rose-50 px-3 py-2 text-rose-700">{error}</p>}
      {!data ? !error && <p className="flex items-center gap-2 py-6 text-neutral-500"><Loader2 size={14} className="animate-spin" /> Loading…</p> : !data.count ? <p className="py-6 text-sm text-neutral-700">Everything is checked.</p> : (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-sm text-neutral-800"><b>{jamak(data.count, 'line')}</b>, largest first</p>
            {data.ai && (
              <div className="flex flex-wrap items-center gap-3">
                <span className="max-w-[46ch] text-neutral-500">The descriptions, amounts, and names of the largest 60 lines are sent to Claude.</span>
                <button type="button" disabled={!!busy} onClick={tanyaAi} className={btnOutline}>{busy === 'ai' ? <Loader2 size={14} className="animate-spin" /> : <Sparkles size={14} />} {busy === 'ai' ? 'Reading the lines…' : saran ? 'Ask AI again' : 'Ask AI for suggestions'}</button>
              </div>
            )}
          </div>
          {gagal.length > 0 && (
            <div role="alert" className="rounded-lg border border-rose-300 bg-rose-50 px-3 py-2 text-rose-800"><p className="font-semibold">{jamak(gagal.length, 'suggestion')} could not be used</p>
              <ul className="mt-1 space-y-0.5">{gagal.map((g, i) => <li key={i}>{g.number || 'Line'}: {g.reason}</li>)}</ul></div>
          )}
          <div className="overflow-x-auto">
            <table className="w-full min-w-[820px]">
              <thead><tr>{['Document', 'Description', 'Amount', 'What to do'].map((h, i) => <th key={h} className={`${listThCls} ${i === 2 ? 'text-right' : 'text-left'}`}>{h}</th>)}</tr></thead>
              <tbody>{tampil.map(l => {
                const s = saran?.[l.id], b = l.same_amount[0];
                return (
                  <tr key={l.id} className={`border-b border-neutral-200 align-top ${s ? 'bg-neutral-50' : ''}`}>
                    <td className="px-3 py-2.5"><span className="font-medium text-neutral-900">{l.number}</span><span className="block whitespace-nowrap text-neutral-500">{fmtDate(l.date)}</span>{l.party && <span className="block text-neutral-700">{l.party}</span>}</td>
                    <td className="max-w-[300px] px-3 py-2.5"><span className="block text-neutral-800">{ket(l)}</span><span className="line-clamp-2 break-words text-neutral-500" title={l.notes}>{l.notes}</span></td>
                    <td className="whitespace-nowrap px-3 py-2.5 text-right font-semibold tabular-nums">{rupiah(l.amount)}</td>
                    <td className={`space-y-2 px-3 py-2.5 ${pilih === l.id ? 'min-w-[340px]' : ''}`}>
                      {s ? (
                        <div>
                          <p className="text-neutral-900"><Sparkles size={12} className="mr-1 inline text-neutral-600" />{s.kind === 'match' && s.bill ? <>Match with <b>{s.bill.number}</b>, {fmtDate(s.bill.date)}, {rupiah(s.bill.open)} open</> : <>{cfg.party} name <b>{s.party}</b></>}</p>
                          {s.reason && <p className="text-neutral-500">{s.reason}</p>}
                          <span className="mt-1.5 flex gap-2"><button type="button" disabled={!!busy} onClick={() => jalan(l.id, async () => { await pakai(s); return 'Saved.'; })} className={btnSmall}>{busy === l.id && <Loader2 size={12} className="animate-spin" />} Use this</button>
                            <button type="button" disabled={!!busy} onClick={() => lepas(l.id)} className={btnSmall}>Ignore</button></span>
                        </div>
                      ) : <>
                        <div className="flex flex-wrap gap-2">{b && <button type="button" disabled={!!busy} onClick={() => jalan(l.id, async () => (await matchJournalPayment(cfg.side, clientId, l.id, 'bill', b.id)).message)} className={btnSmall}>Match with {b.number}, same amount{b.date > l.date ? `, dated later (${fmtDate(b.date)})` : ''}</button>}
                        {l.amount < 0 && (pilih === l.id
                          ? <BillPicker cfg={cfg} clientId={clientId} line={l} busy={!!busy} onCancel={() => setPilih(null)} onPick={t => jalan(l.id, async () => { const m = (await matchJournalPayment(cfg.side, clientId, l.id, 'bill', t.id)).message; setPilih(null); return m; })} />
                          : <button type="button" disabled={!!busy} onClick={() => setPilih(l.id)} className={btnSmall}>Choose {se} {satu}</button>)}</div>
                        {!l.party && (
                          <span className="flex max-w-[280px] gap-2"><input aria-label={`${cfg.party} name for ${l.number}`} placeholder={`${cfg.party} name`} maxLength={200} value={nama[l.id] ?? ''} onChange={e => setNama(n => ({ ...n, [l.id]: e.target.value }))} className={inputCls} />
                            <button type="button" disabled={!nama[l.id]?.trim() || !!busy} onClick={() => jalan(l.id, async () => (await updateJournalItems(cfg.side, clientId, [l.id], { party: nama[l.id] })).message)} className={btnSmall}>Save</button></span>
                        )}
                        {l.origin ? <button type="button" disabled={!!busy} onClick={() => jalan(l.id, async () => (await markChecked(cfg.side, clientId, [l.id])).message)} className={btnSmall}>This is correct</button>
                          : <button type="button" disabled={!!busy} title={`Leave it as ${se === 'an' ? 'an' : 'a'} ${cfg.settle.toLowerCase()} without ${se} ${satu}`} onClick={() => jalan(l.id, async () => (await matchJournalPayment(cfg.side, clientId, l.id, 'none')).message)} className={btnSmall}>This is correct</button>}
                      </>}
                    </td>
                  </tr>
                );
              })}</tbody>
            </table>
          </div>
          {!semua && urut.length > 40 && <button type="button" onClick={() => setSemua(true)} className={btnSmall}>Show {urut.length - 40} more</button>}
          {data.count > data.items.length && semua && <p className="text-neutral-500">Showing the {data.items.length} largest of {data.count.toLocaleString('id-ID')}. The next ones appear when these are done.</p>}
        </div>
      )}
    </Dialog>
  );
}
