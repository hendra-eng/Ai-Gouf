'use client';

import React, { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';
import { ChevronDown, ChevronRight, Loader2, RefreshCcw, ScanSearch } from 'lucide-react';
import { useActiveClient } from '@/lib/activeClient';
import { kodeAkun, useKodeAkun } from '@/lib/accountCode';
import {
  fetchLedgerCorrections, fetchLedgerDocument, fetchLedgerStatus, runLedgerCheck, setLedgerMode, syncLedger,
  type LedgerCorrection, type LedgerDiffDocument, type LedgerStatus,
} from '@/lib/ledgerStore';
import FsShell, { ErrorBlock, LoadingBlock, NoClient } from './FsShell';
import { fmtAmount, fmtDate } from './fsFormat';
import { thCls, thRowCls, trCls } from './bs/BsMono';
import { Card, FsActions, StatementSummary } from './ui/kit';
import { btnGhost, btnPrimary, focusCls } from './ui/tokens';

// Buku besar permanen (gl_entries): apakah isinya sama dengan modul transaksi, dan dari mana laporan membaca angkanya.
// Alur: Check -> (Sync kalau berbeda) -> Use the ledger. Backend menolak perpindahan kalau selisihnya belum nol.

const MODULE: Record<string, string> = {
  journal_entry: 'Journal Entry', sales: 'Sales', purchase: 'Purchase', cash_bank: 'Cash & Bank',
  fixed_asset: 'Fixed Assets', inventory: 'Inventory', other: 'Other Transactions',
};
const ISSUE: Record<LedgerDiffDocument['issue'], string> = {
  not_recorded: 'Not in the ledger yet', source_removed: 'No longer posted in its module', changed: 'Changed after posting',
};
const when = (iso?: string | null) => (iso ? new Date(iso).toLocaleString('en-GB', { day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : null);
const td = 'px-5 py-2.5';
const num = `${td} text-right tabular-nums`;

export default function LedgerClient() {
  const { activeClientId, hydrated } = useActiveClient();
  return (
    <FsShell title="Ledger Check" subtitle="Whether the permanent ledger holds the same journals as every transaction module.">
      {!hydrated ? <LoadingBlock /> : !activeClientId ? <NoClient /> : <Body key={activeClientId} clientId={activeClientId} />}
    </FsShell>
  );
}

function Body({ clientId }: { clientId: string }) {
  useKodeAkun();
  const qc = useQueryClient();
  const [busy, setBusy] = useState<'check' | 'sync' | 'mode' | null>(null);
  const [confirm, setConfirm] = useState(false);
  const status = useQuery({ queryKey: ['fs', 'ledger', clientId], queryFn: () => fetchLedgerStatus(clientId) });
  const fixes = useQuery({ queryKey: ['fs', 'ledger-corrections', clientId], queryFn: () => fetchLedgerCorrections(clientId), enabled: !!status.data?.available });

  const run = async (what: 'check' | 'sync' | 'mode', job: () => Promise<string>) => {
    setBusy(what);
    try { toast.success(await job()); }
    catch (e) { toast.error(e instanceof Error ? e.message : 'The request failed.'); }
    finally { setBusy(null); setConfirm(false); void qc.invalidateQueries({ queryKey: ['fs'] }); }
  };

  if (status.isPending) return <LoadingBlock />;
  if (status.error) return <ErrorBlock message={(status.error as Error).message} />;
  const s = status.data as LedgerStatus;
  if (!s.available) {
    return (
      <div className="rounded-xl border border-dashed border-neutral-300 bg-white p-12 text-center">
        <p className="text-sm font-semibold text-neutral-900">The ledger is not installed yet</p>
        <p className="mt-1 text-xs font-medium text-neutral-500">Run migration 82-gl-entries.py on the server. Reports keep working as before.</p>
      </div>
    );
  }

  const c = s.last_check;
  const active = s.mode === 'active';
  const pending = s.pending ?? 0;
  const ready = !!c && c.matched && c.unbalanced_documents === 0;
  const sentence = !c ? 'The ledger has not been compared with the modules yet.'
    : !c.matched && !c.different_documents && c.different_months ? 'The documents match, but the monthly balances used by reports need rebuilding. Run Sync.'
    : !c.matched ? `${c.different_documents.toLocaleString('id-ID')} document${c.different_documents === 1 ? ' does' : 's do'} not match the ledger.`
    : `All ${c.module_documents.toLocaleString('id-ID')} posted documents match the ledger.`;

  return (
    <>
      <FsActions>
        <button type="button" disabled={!s.permissions.check || !!busy} title={s.permissions.check ? undefined : 'Supervisor access is needed'} className={btnGhost}
          onClick={() => run('check', async () => ((await runLedgerCheck(clientId)).matched ? 'The ledger matches every module.' : 'Differences found.'))}>
          {busy === 'check' ? <Loader2 size={14} className="animate-spin" /> : <ScanSearch size={14} />} Check now
        </button>
      </FsActions>

      <StatementSummary
        status={!c ? { ok: false, todo: true, label: 'Not checked' } : { ok: ready, label: ready ? 'Matches' : c.matched ? 'Unbalanced journals' : 'Differences found' }}
        note={<>{s.last_check_at ? `Last checked ${when(s.last_check_at)}. ` : ''}Reports read from {active ? 'the permanent ledger' : 'the transaction modules'}{active && s.changed_by ? `, switched by ${s.changed_by} on ${when(s.changed_at)}` : ''}.</>}
        meterTitle="Journal lines in effect"
        bars={c ? [
          { label: 'Modules', value: c.module_lines, color: '#CBD5E1', text: c.module_lines.toLocaleString('id-ID') },
          { label: 'Ledger', value: c.ledger_lines, color: c.matched ? '#0F7D4E' : '#D97706', text: c.ledger_lines.toLocaleString('id-ID') },
        ] : undefined}
      >
        {sentence}
      </StatementSummary>

      {pending > 0 && (
        <div role="status" className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-900">
          <span className="font-semibold">{pending.toLocaleString('id-ID')} change{pending === 1 ? '' : 's'} waiting to be recorded.</span>{' '}
          Reports read from the modules until this is done, so their figures stay correct. Run Check now; if it stays, one of the journals below is unbalanced.
        </div>
      )}

      <Card title="Where reports get their figures"
        hint={active ? 'Reports read journals exactly as they were posted. Changing a default account or template no longer alters past figures.'
          : 'Every posting is already recorded in the ledger. Reports switch to it only when nothing differs.'}>
        <div className="flex flex-wrap items-center gap-3">
          {!c?.matched && c && (
            <button type="button" disabled={!s.permissions.manage || !!busy} className={btnGhost}
              onClick={() => run('sync', async () => {
                const r = await syncLedger(clientId);
                return `${r.posted} document${r.posted === 1 ? '' : 's'} recorded${r.skipped_locked ? `, ${r.skipped_locked} skipped in closed periods` : ''}.`;
              })}>
              {busy === 'sync' ? <Loader2 size={14} className="animate-spin" /> : <RefreshCcw size={14} />} Sync ledger with modules
            </button>
          )}
          {!active && (
            <button type="button" disabled={!ready || !s.permissions.manage || !!busy} className={btnPrimary}
              onClick={() => run('mode', async () => { await setLedgerMode(clientId, 'active'); return 'Reports now read from the ledger.'; })}>
              {busy === 'mode' && <Loader2 size={14} className="animate-spin" />} Use the ledger for reports
            </button>
          )}
          {active && !confirm && <button type="button" disabled={!s.permissions.manage || !!busy} className={btnGhost} onClick={() => setConfirm(true)}>Go back to the modules</button>}
          {active && confirm && (
            <>
              <span className="text-xs text-neutral-700">Reports will be rebuilt from the modules again. The ledger keeps recording.</span>
              <button type="button" disabled={!!busy} className={btnPrimary}
                onClick={() => run('mode', async () => { await setLedgerMode(clientId, 'shadow'); return 'Reports read from the modules again.'; })}>Go back</button>
              <button type="button" className={btnGhost} onClick={() => setConfirm(false)}>Cancel</button>
            </>
          )}
          {!s.permissions.manage && <span className="text-xs text-neutral-500">Manager access is needed to change this.</span>}
          {s.permissions.manage && !active && !ready && <span className="text-xs text-neutral-500">{c ? 'Available once there are no differences and no unbalanced journals.' : 'Run Check now first.'}</span>}
        </div>
      </Card>

      {c && c.unbalanced_documents > 0 && (
        <Card title={`${c.unbalanced_documents} unbalanced journal${c.unbalanced_documents === 1 ? '' : 's'}`} hint="Fix these in their own module. Debit and credit must be equal.">
          <ul className="space-y-1 text-xs text-neutral-800">{c.unbalanced.map(u => <li key={u}>{u}</li>)}</ul>
        </Card>
      )}

      {c && c.different_documents > 0 && (
        <Card title="Documents that differ" hint={c.different_documents > c.documents.length ? `Showing the first ${c.documents.length} of ${c.different_documents}.` : undefined} bodyClass="pt-3">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[640px] text-xs">
              <thead><tr className={thRowCls}><th className={`${thCls} px-5 text-left`}>Document</th><th className={`${thCls} px-5 text-left`}>Date</th><th className={`${thCls} px-5 text-left`}>What happened</th><th className={`${thCls} px-5 text-right`}>In the module</th><th className={`${thCls} px-5 text-right`}>In the ledger</th></tr></thead>
              <tbody>{c.documents.map(d => (
                <tr key={d.source_kind + d.source_id} className={trCls}>
                  <td className={td}><span className="font-medium text-neutral-900">{d.document_no}</span> <span className="text-neutral-500">{MODULE[d.source_kind]}</span></td>
                  <td className={td}>{fmtDate(d.date)}</td><td className={td}>{ISSUE[d.issue]}</td><td className={num}>{fmtAmount(d.module_amount)}</td><td className={num}>{fmtAmount(d.ledger_amount)}</td>
                </tr>))}
              </tbody>
            </table>
          </div>
          {c.accounts.length > 0 && (
            <div className="mt-4 border-t border-neutral-200 px-5 py-4">
              <p className="text-xs font-semibold text-neutral-900">Effect on account balances</p>
              <ul className="mt-2 grid gap-x-8 gap-y-1.5 text-xs sm:grid-cols-2">{c.accounts.map(a => (
                <li key={a.account_code} className="flex justify-between gap-3"><span className="text-neutral-700">{kodeAkun(a.account_code)}</span><span className="tabular-nums font-medium text-neutral-900">{fmtAmount(a.difference)}</span></li>))}
              </ul>
            </div>
          )}
        </Card>
      )}

      <Card title="Corrections" hint="A posted journal is never overwritten. The old lines are cancelled and the new ones added, so both stay visible here." bodyClass="pt-3">
        {fixes.error ? <p className="px-5 pb-5 text-xs text-red-700">{(fixes.error as Error).message}</p>
          : !fixes.data ? <p className="px-5 pb-5 text-xs text-neutral-500">Loading…</p>
          : fixes.data.items.length === 0 ? <p className="px-5 pb-5 text-xs text-neutral-500">No posted journal has been corrected.</p>
          : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[640px] text-xs">
                <thead><tr className={thRowCls}><th className={`${thCls} px-5 text-left`}>Document</th><th className={`${thCls} px-5 text-left`}>Journal date</th><th className={`${thCls} px-5 text-left`}>Corrected</th><th className={`${thCls} px-5 text-right`}>Before</th><th className={`${thCls} px-5 text-right`}>After</th></tr></thead>
                <tbody>{fixes.data.items.map(x => <CorrectionRow key={`${x.source_id}-${x.revision}-${x.corrected_at}`} x={x} clientId={clientId} />)}</tbody>
              </table>
            </div>
          )}
      </Card>
    </>
  );
}

function CorrectionRow({ x, clientId }: { x: LedgerCorrection; clientId: string }) {
  const [open, setOpen] = useState(false);
  const trail = useQuery({ queryKey: ['fs', 'ledger-document', clientId, x.source_kind, x.source_id], queryFn: () => fetchLedgerDocument(clientId, x.source_kind, x.source_id), enabled: open });
  return (
    <>
      <tr className={trCls}>
        <td className={td}>
          <button type="button" aria-expanded={open} onClick={() => setOpen(o => !o)} className={`inline-flex items-center gap-1.5 rounded text-left ${focusCls}`}>
            {open ? <ChevronDown size={14} /> : <ChevronRight size={14} />}<span className="font-medium text-neutral-900">{x.document_no}</span> <span className="text-neutral-500">{MODULE[x.source_kind]}</span>
          </button>
        </td>
        <td className={td}>{fmtDate(x.date)}</td><td className={td}>{when(x.corrected_at)}</td>
        <td className={num}>{fmtAmount(x.old_amount)}</td><td className={num}>{x.new_amount ? fmtAmount(x.new_amount) : 'Removed'}</td>
      </tr>
      {open && (
        <tr><td colSpan={5} className="bg-neutral-50 px-5 py-3">
          {trail.error ? <p className="text-xs text-red-700">{(trail.error as Error).message}</p> : !trail.data ? <p className="text-xs text-neutral-500">Loading…</p> : (
            <table className="w-full text-[11px]">
              <thead><tr className="text-left text-neutral-500"><th className="py-1 font-medium">Recorded</th><th className="font-medium">Entry</th><th className="font-medium">Account</th><th className="text-right font-medium">Debit</th><th className="text-right font-medium">Credit</th></tr></thead>
              <tbody>{trail.data.entries.map(e => (
                <tr key={e.id} className={`border-t border-neutral-200 ${e.entry_type === 'cancel' ? 'text-neutral-500' : 'text-neutral-900'}`}>
                  <td className="py-1">{when(e.created_at)}</td><td>{e.entry_type === 'cancel' ? `Cancels version ${e.revision}` : `Version ${e.revision}`}</td>
                  <td>{kodeAkun(e.account_code)} {e.account_name}</td><td className="text-right tabular-nums">{fmtAmount(e.debit)}</td><td className="text-right tabular-nums">{fmtAmount(e.credit)}</td>
                </tr>))}
              </tbody>
            </table>
          )}
        </td></tr>
      )}
    </>
  );
}
