'use client';

// Sheet COA dan TB di file yang sama dengan jurnalnya: akun baru, saldo awal, dan pencocokan hasil upload.
// Keduanya tidak pernah menjadi jurnal. Backend: modules/transactions/je_companion_v1.py.

import React, { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { kodeAkun, useKodeAkun } from '@/lib/accountCode';
import { toast } from 'sonner';
import { AlertTriangle, CheckCircle2, ChevronDown, CircleDashed, Loader2 } from 'lucide-react';
import { btnOutline, btnPrimary } from '@/components/arap/arapSalesUi';
import { fmtDate, rupiah } from '@/lib/receivablesPayablesStore';
import { COA_CHANGED_EVENT } from '@/lib/coaStore';
import { addJeCompanionAccounts, alignJeCompanionTypes, matchJeCompanionAccounts, getJeCompanion, postJeCompanionOpening, type JeCompanion, type JeCompanionDiff } from '@/lib/journalEntryStore';

type Nada = 'ok' | 'todo' | 'idle';
const th = 'whitespace-nowrap border-y border-neutral-800 px-3 py-2 font-bold';
const td = 'whitespace-nowrap px-3 py-2 text-right tabular-nums';
const n = (x: number) => x.toLocaleString('id-ID');
const jamak = (x: number, s: string) => `${n(x)} ${s}${x === 1 ? '' : 's'}`;

function Bagian({ nada, judul, teks, aksi, rincian, labelRincian = 'Show details' }: {
  nada: Nada; judul: string; teks: React.ReactNode; aksi?: React.ReactNode; rincian?: React.ReactNode; labelRincian?: string;
}) {
  const [buka, setBuka] = useState(false);
  const Icon = nada === 'ok' ? CheckCircle2 : nada === 'todo' ? AlertTriangle : CircleDashed;
  return (
    <li className="px-4 py-3.5">
      <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
        <div className="flex min-w-0 flex-1 basis-72 items-start gap-2.5">
          <Icon size={17} className={`mt-0.5 shrink-0 ${nada === 'ok' ? 'text-emerald-600' : nada === 'todo' ? 'text-amber-600' : 'text-neutral-400'}`} />
          <div className="min-w-0"><p className="text-sm font-semibold text-neutral-900">{judul}</p><p className="mt-0.5 max-w-[80ch] text-xs text-neutral-600">{teks}</p></div>
        </div>
        <div className="flex shrink-0 flex-wrap items-center gap-2">
          {rincian && <button type="button" aria-expanded={buka} onClick={() => setBuka(v => !v)} className={btnOutline}>{buka ? 'Hide' : labelRincian} <ChevronDown size={14} className={`transition-transform ${buka ? 'rotate-180' : ''}`} /></button>}
          {aksi}
        </div>
      </div>
      {buka && rincian && <div className="mt-3 max-h-96 overflow-auto rounded-lg border border-neutral-300">{rincian}</div>}
    </li>
  );
}

/** `internal` = kodenya kode ZAFEB (saldo awal); tanpa itu kodenya persis seperti di file. */
function TabelBeda({ rows, label, internal }: { rows: JeCompanionDiff[]; label: string; internal?: boolean }) {
  return (
    <table className="w-full min-w-[560px] text-xs">
      <thead><tr className="bg-neutral-300 text-black"><th className={`${th} text-left`}>Account</th><th className={`${th} text-right`}>{label}</th><th className={`${th} text-right`}>In the app</th><th className={`${th} text-right`}>Difference</th></tr></thead>
      <tbody>{rows.map(d => (
        <tr key={d.code} className="border-b border-neutral-200">
          <td className="px-3 py-2"><span className="mr-2 text-neutral-500">{internal ? kodeAkun(d.code) : d.code}</span>{d.name}</td><td className={td}>{rupiah(d.file)}</td><td className={td}>{rupiah(d.app)}</td>
          <td className={`${td} font-semibold text-rose-600`}>{rupiah(d.difference ?? d.app - d.file)}</td>
        </tr>
      ))}</tbody>
    </table>
  );
}

export default function WorkbookCheckPanel({ fileId, version, canEdit, onShowUndecided }: {
  fileId: string;
  /** Berubah setiap baris file berubah, supaya pencocokannya dihitung ulang. */
  version: unknown; canEdit: boolean; onShowUndecided?: () => void;
}) {
  useKodeAkun();
  const [data, setData] = useState<JeCompanion | null>(null);
  const [gagal, setGagal] = useState<string | null>(null);
  const [sibuk, setSibuk] = useState<string | null>(null);
  const muat = useCallback(async (signal?: AbortSignal) => {
    try { setData(await getJeCompanion(fileId, signal)); setGagal(null); } catch (e) { if (!signal?.aborted) setGagal((e as Error).message); }
  }, [fileId]);
  useEffect(() => { const c = new AbortController(); void muat(c.signal); return () => c.abort(); }, [muat, version]);
  useEffect(() => { const f = () => void muat(); window.addEventListener(COA_CHANGED_EVENT, f); return () => window.removeEventListener(COA_CHANGED_EVENT, f); }, [muat]);

  const jalan = async (kunci: string, fn: () => Promise<unknown>, pesan: string) => {
    setSibuk(kunci);
    try { await fn(); toast.success(pesan); await muat(); } catch (e) { toast.error((e as Error).message); } finally { setSibuk(null); }
  };

  const kosong = data && !data.accounts && !data.opening && !data.check;
  if (kosong) return null;
  const { accounts: a, opening: o, check: c, types: y } = data ?? {};
  const bentrok = a?.missing.filter(m => m.conflict).length ?? 0;
  const jenis = (x: string, g: string | null) => `${x.charAt(0)}${x.slice(1).toLowerCase()}${g ? `, ${g.toLowerCase()}` : ''}`;
  const putar = <Loader2 size={13} className="animate-spin" />;

  return (
    <section aria-label="Chart of Accounts and Trial Balance in this file" className="relative rounded-lg border border-neutral-300 bg-white shadow-sm panel-top-line">
      <header className="rounded-t-lg border-b border-neutral-300 bg-neutral-50 px-4 py-3.5">
        <h3 data-zafeb-type="card-title" className="text-sm font-semibold text-neutral-900">Checked against this file</h3>
        <p className="mt-0.5 text-xs text-neutral-500">The COA and TB sheets are used to check your data. They never become journals.</p>
      </header>
      {!data ? (
        <p className="flex items-center gap-2 px-4 py-5 text-xs text-neutral-500">{gagal ? <>{gagal} <button type="button" onClick={() => void muat()} className="font-semibold text-neutral-900 underline">Try again</button></> : <>{putar} Reading the COA and TB sheets…</>}</p>
      ) : (
        <ul className="divide-y divide-neutral-200">
          {a && a.matched.length > 0 && (
            <Bagian nada="todo" judul={`${jamak(a.matched.length, 'account')} to match by code`} labelRincian="Show accounts"
              teks={<>The code and name are the same as in the Chart of Accounts. Only the writing differs, for example {a.matched[0].code}. Match them once, and the next files are recognised automatically.</>}
              aksi={<button type="button" disabled={!canEdit || !!sibuk} title={canEdit ? undefined : 'Only a Supervisor or above can match accounts.'} onClick={() => jalan('cocok', () => matchJeCompanionAccounts(fileId), `${jamak(a.matched.length, 'account')} matched`)} className={btnPrimary}>{sibuk === 'cocok' && putar} Match {jamak(a.matched.length, 'account')}</button>}
              rincian={
                <table className="w-full min-w-[520px] text-xs">
                  <thead><tr className="bg-neutral-300 text-left text-black"><th className={th}>In the file</th><th className={th}>In the Chart of Accounts</th></tr></thead>
                  <tbody>{a.matched.map(m => <tr key={m.code} className="border-b border-neutral-200"><td className="px-3 py-2"><span className="mr-2 text-neutral-500">{m.code}</span>{m.name}</td><td className="px-3 py-2"><span className="mr-2 text-neutral-500">{kodeAkun(m.acc_no)}</span>{m.account_name}</td></tr>)}</tbody>
                </table>} />)}
          {a && (a.matched.length === 0 || a.missing.length + a.no_type.length > 0) && (a.missing.length === 0 && a.no_type.length === 0
            ? <Bagian nada="ok" judul="All accounts exist" teks={`The ${n(a.total)} accounts on sheet ${a.sheet} are in the Chart of Accounts.`} />
            : <Bagian nada={a.no_type.length > 0 || a.missing.some(m => m.used) ? 'todo' : 'idle'} judul={`${jamak(a.missing.length + a.no_type.length, 'account')} not in the Chart of Accounts`} labelRincian="Show accounts"
                teks={<>{a.missing.some(m => m.used) ? 'Some of them have a balance in the Trial Balance. Add them so their journals and balances can be recorded.' : 'No balance in the Trial Balance. Add them only if you need them.'}{a.no_type.length > 0 && ` ${jamak(a.no_type.length, 'account')} without a type must be added by hand: ${a.no_type.slice(0, 6).join(', ')}.`}{bentrok > 0 && <> <b className="font-semibold">{jamak(bentrok, 'number')} {bentrok === 1 ? 'is' : 'are'} used by a different account in the app</b>, for example {a.missing.find(m => m.conflict)!.code} is “{a.missing.find(m => m.conflict)!.conflict}”. The journals wait until you add the right accounts.</>}{a.guessed && a.missing.length > 0 && ' The sheet has no account type, so the type was read from the account number and the Trial Balance. Open Show accounts to check it first.'}</>}
                aksi={a.missing.length > 0 && <button type="button" disabled={!canEdit || !!sibuk} title={canEdit ? undefined : 'Only a Supervisor or above can add accounts.'} onClick={() => jalan('akun', async () => { await addJeCompanionAccounts(fileId, a.missing.map(m => m.code)); window.dispatchEvent(new Event(COA_CHANGED_EVENT)); }, 'Accounts added')} className={a.missing.some(m => m.used) ? btnPrimary : btnOutline}>{sibuk === 'akun' && putar} Add {jamak(a.missing.length, 'account')}</button>}
                rincian={a.missing.length > 0 && (
                  <table className="w-full min-w-[420px] text-xs">
                    <thead><tr className="bg-neutral-300 text-left text-black"><th className={th}>Code</th><th className={th}>Name</th><th className={th}>Type</th><th className={th}>What happens</th></tr></thead>
                    <tbody>{a.missing.map(m => <tr key={m.code} className="border-b border-neutral-200"><td className="px-3 py-2 font-medium">{m.code}</td><td className="px-3 py-2">{m.name}</td><td className="px-3 py-2 text-neutral-600">{m.classification}</td><td className="px-3 py-2 text-neutral-600">{m.existing ? `Already in the app as ${m.existing.code}. Its number changes to ${m.code}.` : m.conflict ? `New account, kept apart from “${m.conflict}”` : 'New account'}</td></tr>)}</tbody>
                  </table>)} />)}

          {y && y.rows.length > 0 && (
            <Bagian nada="todo" judul={`${jamak(y.rows.length, 'account')} of a different type than in the file`} labelRincian="Show accounts"
              teks={<>The type decides where an account stands in the reports, for example in gross profit or in other expenses. Net profit does not change.{y.guessed && ' This sheet has no account type, so the type was read from the account number and the Trial Balance. Check the list first.'}</>}
              aksi={<button type="button" disabled={!canEdit || !!sibuk} title={canEdit ? undefined : 'Only a Supervisor or above can change accounts.'} className={btnOutline}
                onClick={() => { if (window.confirm(`Use the type from sheet ${y.sheet} for ${jamak(y.rows.length, 'account')}?\n\nJournals and net profit stay the same. Gross profit, operating profit and the groups in the Balance Sheet can change.`)) void jalan('jenis', async () => { await alignJeCompanionTypes(fileId, y.rows.map(r => r.code)); window.dispatchEvent(new Event(COA_CHANGED_EVENT)); }, 'Account types changed'); }}>{sibuk === 'jenis' && putar} Use the types in the file</button>}
              rincian={
                <table className="w-full min-w-[620px] text-xs">
                  <thead><tr className="bg-neutral-300 text-left text-black"><th className={th}>Account</th><th className={th}>In the app now</th><th className={th}>In the file</th></tr></thead>
                  <tbody>{y.rows.map(r => <tr key={r.code} className="border-b border-neutral-200"><td className="px-3 py-2"><span className="mr-2 text-neutral-500">{r.code}</span>{r.name}</td><td className="px-3 py-2 text-neutral-600">{jenis(r.app_type, r.app_group)}</td><td className="px-3 py-2 font-medium">{jenis(r.file_type, r.file_group)}</td></tr>)}</tbody>
                </table>} />)}

          {o && (() => {
            const tabel = (
              <table className="w-full min-w-[520px] text-xs">
                <thead><tr className="bg-neutral-300 text-black"><th className={`${th} text-left`}>Account</th><th className={`${th} text-right`}>Debit</th><th className={`${th} text-right`}>Credit</th></tr></thead>
                <tbody>
                  {o.lines.map(l => <tr key={l.acc_no} className="border-b border-neutral-200"><td className="px-3 py-2"><span className="mr-2 text-neutral-500">{kodeAkun(l.acc_no)}</span>{l.name}</td><td className={td}>{l.net > 0 ? rupiah(l.net) : ''}</td><td className={td}>{l.net < 0 ? rupiah(-l.net) : ''}</td></tr>)}
                  <tr className="bg-neutral-100 font-semibold"><td className="px-3 py-2">Total</td><td className={td}>{rupiah(o.total_debit)}</td><td className={td}>{rupiah(o.lines.reduce((t, l) => t + Math.max(0, -l.net), 0))}</td></tr>
                </tbody>
              </table>
            );
            const per = fmtDate(o.as_of);
            const halaman = <Link href="/coa/opening-balances" className={btnOutline}>Opening Balances</Link>;
            if (o.status === 'matched') return <Bagian nada="ok" judul="Opening balance is in the app" teks={`Every account matches sheet ${o.sheet} as of ${per}.`} rincian={tabel} />;
            if (o.status === 'has_history') return <Bagian nada="ok" judul="Opening balance is not needed" teks={`The app already has journals before ${o.fiscal_year}, so the balances continue from there.`} />;
            if (o.status === 'different') return <Bagian nada="todo" judul="Opening balance is different" teks={`${jamak(o.differences.length, 'account')} in the app ${o.differences.length === 1 ? 'does' : 'do'} not match sheet ${o.sheet}. Use Revise on the Opening Balances page to correct ${o.differences.length === 1 ? 'it' : 'them'}.`} aksi={halaman} rincian={<TabelBeda internal rows={o.differences} label="In the file" />} />;
            if (o.status === 'draft' && (o.differences.length > 0 || (o.existing && o.existing.as_of !== o.as_of))) return <Bagian nada="todo" judul="Another opening balance draft is in the way" labelRincian="Show differences"
              teks={`The app has a draft as of ${fmtDate(o.existing!.as_of)}, and it is not the same as sheet ${o.sheet} as of ${per}. Do not post it. Delete that draft on the Opening Balances page, then come back here to use the balances from this file.`} aksi={halaman} rincian={o.differences.length > 0 ? <TabelBeda internal rows={o.differences} label="In the file" /> : undefined} />;
            if (o.status === 'draft') return <Bagian nada="todo" judul="Opening balance is still a draft" teks="It is not counted in the statements until it is posted." aksi={halaman} rincian={tabel} />;
            if (o.status === 'mid_year') return <Bagian nada="todo" judul="Opening balance must be entered by hand" teks={`The first month on sheet ${o.sheet} is not January.`} aksi={halaman} rincian={tabel} />;
            const sebab = o.status === 'accounts_missing' && a?.matched.length ? 'Match the accounts above first.' : o.status === 'accounts_missing' ? `Add these accounts first: ${o.unknown.slice(0, 5).map(u => u.code).join(', ')}${o.unknown.length > 5 ? ` and ${o.unknown.length - 5} more` : ''}.`
              : o.status === 'no_retained_earnings' ? 'Add a Retained Earnings account to the Chart of Accounts first. Last year’s profit goes there.'
              : o.status === 'not_balanced' ? `Debit and credit on sheet ${o.sheet} differ by ${rupiah(Math.abs(o.difference))}. Correct the file, or enter the balance by hand.` : null;
            return <Bagian nada="todo" judul="Opening balance is not in the app yet" labelRincian="Show balances" rincian={tabel}
              teks={sebab ?? <>Sheet {o.sheet} has balances as of {per}, {rupiah(o.total_debit)} on each side. Without them, cash and the Balance Sheet are not correct.{Math.abs(o.moved) >= 1 && ` The ${o.fiscal_year - 1} ${o.moved > 0 ? 'profit' : 'loss'} of ${rupiah(Math.abs(o.moved))} is included in Retained Earnings.`}</>}
              aksi={o.status === 'ready' ? <button type="button" disabled={!canEdit || !!sibuk} title={canEdit ? undefined : 'Only a Supervisor or above can post it.'} className={btnPrimary}
                onClick={() => { if (window.confirm(`Post the opening balance as of ${per}?\n\n${o.lines.length} accounts, ${rupiah(o.total_debit)} on each side. You can correct it later with Revise on the Opening Balances page.`)) void jalan('awal', () => postJeCompanionOpening(fileId), 'Opening balance posted'); }}>{sibuk === 'awal' && putar} Post opening balance</button> : o.status === 'not_balanced' ? halaman : undefined} />;
          })()}

          {c && (() => {
            const catatan = [c.with_opening && 'The opening balance above is already counted here.', c.not_posted > 0 && `${jamak(c.not_posted, 'journal')} not posted yet ${c.not_posted === 1 ? 'is' : 'are'} included.`].filter(Boolean).join(' ');
            if (c.differences.length === 0) return <Bagian nada="ok" judul="Matches the Trial Balance" teks={<>{jamak(c.matched, 'account')} with a balance {c.matched === 1 ? 'is' : 'are'} the same as sheet {c.sheet} on {fmtDate(c.as_of)}. {catatan}</>} />;
            return <Bagian nada="todo" judul={`${jamak(c.differences.length, 'account')} different from the Trial Balance`} labelRincian="Show differences"
              teks={<>{jamak(c.matched, 'account')} {c.matched === 1 ? 'is' : 'are'} the same as sheet {c.sheet} on {fmtDate(c.as_of)}. {c.undecided > 0 && <b className="font-semibold">{jamak(c.undecided, 'journal')} in this file still {c.undecided === 1 ? 'needs' : 'need'} your decision, which may be the cause. </b>}{catatan}</>}
              rincian={<TabelBeda rows={c.differences} label="Trial Balance" />}
              aksi={c.undecided > 0 && onShowUndecided && <button type="button" onClick={onShowUndecided} className={btnPrimary}>Show {jamak(c.undecided, 'journal')}</button>} />;
          })()}
        </ul>
      )}
    </section>
  );
}
