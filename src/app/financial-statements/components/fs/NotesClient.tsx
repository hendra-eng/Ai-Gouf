'use client';

import React, { useEffect, useMemo, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import Link from 'next/link';
import { toast } from 'sonner';
import {
  AlertTriangle, CheckCircle2, Download, ExternalLink, FileText, History, Loader2, Pencil, Plus, RotateCcw, Search, Trash2, X,
} from 'lucide-react';
import { useActiveClient } from '@/lib/activeClient';
import { useAuth } from '@/lib/auth';
import {
  createNote, deleteNote, fetchNoteAudit, fetchNotes, notesDocxUrl, removeNoteOverride, saveNoteContent, setNoteOverride, updateNote,
  type FsNote, type FsNotes, type NoteAudit, type NoteRow, type PeriodQuery,
} from '@/lib/fsStore';
import { MappingNotice } from './CheckBanner';
import FsShell, { ErrorBlock, LoadingBlock, NoClient } from './FsShell';
import { Field, Select } from './PeriodPicker';
import { BsDropdown, Segmented, filterLabelCls, inputCls as monoInputCls, thCls, thRowCls, trCls } from './bs/BsMono';
import { useBsPeriod } from './bs/BsPeriodFilter';
import { PeriodFilter } from './ui/PeriodFilter';
import { FsActions, StatementSummary } from './ui/kit';
import { FS, btnGhost, btnPrimary, cardCls, focusCls } from './ui/tokens';

// Font gaya Sales: input teks text-xs neutral-900 (tanpa medium), label kecil neutral-500, tabel text-xs.
const fieldCls = monoInputCls;
import { fmtAmount, fmtDate, glHref, startOfYear, todayIso } from './fsFormat';
import { kodeAkun, useKodeAkun } from '@/lib/accountCode';

// Task Plan 20 -- framework CALK: template note -> note klien -> isi per
// periode. Tabel angka ditarik dari GL (read-only); override angka hanya
// untuk Manager+ dengan alasan & audit trail. Narasi bisa diedit Supervisor+.

const STATEMENT_LABEL: Record<string, string> = {
  GENERAL: 'General', BALANCE_SHEET: 'Balance Sheet', PROFIT_LOSS: 'Profit & Loss', EQUITY: 'Equity', CASH_FLOW: 'Cash Flow',
};
const SOURCE_LABEL: Record<FsNote['narrative_source'], string> = {
  period: 'Text for this period', client: 'Client standard text', template: 'Template text',
};
const AUDIT_LABEL: Record<string, string> = {
  narrative_update: 'Narrative changed', status_update: 'Status changed', note_update: 'Note settings changed',
  override_set: 'Override set', override_remove: 'Override removed', note_create: 'Note created', note_delete: 'Note deleted',
};

function errMsg(e: unknown) {
  return e instanceof Error ? e.message : 'Request failed';
}

// ── Override 1 baris ─────────────────────────────────────────────────

function OverrideEditor({ row, onSave, onCancel }: { row: NoteRow; onSave: (v: number, reason: string) => Promise<void>; onCancel: () => void }) {
  const [value, setValue] = useState(String(row.override?.override_value ?? row.system_amount));
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const num = Number(value.replace(/\./g, '').replace(',', '.'));
  const valid = value.trim() !== '' && Number.isFinite(num) && reason.trim().length >= 3;
  return (
    <div className="mt-1 flex flex-wrap items-end gap-2 rounded-lg border border-amber-200 bg-amber-50 p-3">
      <Field salesFont label={`Override value (system ${fmtAmount(row.system_amount)})`} className="w-56">
        <input value={value} onChange={e => setValue(e.target.value)} inputMode="decimal" className={fieldCls} />
      </Field>
      <Field salesFont label="Reason (required, kept in audit trail)" className="flex-1 min-w-[16rem]">
        <input value={reason} onChange={e => setReason(e.target.value)} className={fieldCls} placeholder="e.g. Audit adjustment not yet journaled" />
      </Field>
      <button type="button" disabled={!valid || busy} onClick={async () => { setBusy(true); try { await onSave(num, reason.trim()); } finally { setBusy(false); } }}
        className={btnPrimary}>
        {busy ? <Loader2 size={14} className="animate-spin" /> : 'Save override'}
      </button>
      <button type="button" onClick={onCancel} className={btnGhost}>Cancel</button>
    </div>
  );
}

// ── 1 note ───────────────────────────────────────────────────────────

const Tag = ({ cls, children }: { cls: string; children: React.ReactNode }) => <span className={`rounded-md px-2 py-0.5 text-[11px] font-medium ${cls}`}>{children}</span>;

function NoteCard({ note, d, clientId, onChanged }: { note: FsNote; d: FsNotes; clientId: string; onChanged: () => void }) {
  const perms = d.permissions;
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(note.narrative_raw);
  const [scope, setScope] = useState<'period' | 'client'>(note.narrative_source === 'client' ? 'client' : 'period');
  const [busy, setBusy] = useState(false);
  const [overrideRow, setOverrideRow] = useState<string | null>(null);
  const [audit, setAudit] = useState<NoteAudit[] | null>(null);
  const [renaming, setRenaming] = useState(false);
  const [title, setTitle] = useState(note.title);

  useEffect(() => { setText(note.narrative_raw); setTitle(note.title); }, [note.narrative_raw, note.title]);

  const run = async (fn: () => Promise<unknown>, ok: string) => {
    setBusy(true);
    try { await fn(); toast.success(ok); onChanged(); if (audit) setAudit(await fetchNoteAudit(clientId, note.id)); } catch (e) { toast.error(errMsg(e)); } finally { setBusy(false); }
  };

  const saveNarrative = () => run(async () => {
    if (scope === 'period') await saveNoteContent(clientId, note.id, { period_end: d.as_of, narrative: text });
    else await updateNote(clientId, note.id, { narrative: text });
    setEditing(false);
  }, 'Narrative saved');

  const toggleAudit = async () => {
    if (audit) { setAudit(null); return; }
    try { setAudit(await fetchNoteAudit(clientId, note.id)); } catch (e) { toast.error(errMsg(e)); }
  };

  const glStart = (statement: string) => (statement === 'BALANCE_SHEET' ? startOfYear(d.as_of) : d.period.start);

  return (
    <section id={`note-${note.id}`} className={`${cardCls} scroll-mt-4 p-5`}>
      <div className="flex flex-wrap items-start gap-2">
        <div className="flex-1 min-w-0">
          {renaming ? (
            <div className="flex items-center gap-2">
              <input value={title} onChange={e => setTitle(e.target.value)} className={`${fieldCls} max-w-md`} />
              <button type="button" disabled={!title.trim() || busy} onClick={() => run(async () => { await updateNote(clientId, note.id, { title: title.trim() }); setRenaming(false); }, 'Title updated')}
                className={btnPrimary}>Save</button>
              <button type="button" onClick={() => { setRenaming(false); setTitle(note.title); }} className="p-2 text-neutral-500"><X size={14} /></button>
            </div>
          ) : (
            <h2 data-zafeb-type="card-title" className="text-base font-semibold tracking-tight text-neutral-900">{note.no}. {note.title}</h2>
          )}
          <div className="flex flex-wrap items-center gap-1.5 mt-1">
            <Tag cls="bg-neutral-100 text-neutral-700">{STATEMENT_LABEL[note.statement] ?? note.statement}</Tag>
            <Tag cls={note.status === 'final' ? 'bg-emerald-50 text-emerald-700' : 'bg-amber-50 text-amber-800'}>{note.status === 'final' ? 'Final' : 'Draft'}</Tag>
            {note.is_custom && <Tag cls="bg-violet-50 text-violet-700">Custom</Tag>}
            {note.has_override && <Tag cls="bg-red-50 text-red-700">Figures overridden</Tag>}
          </div>
        </div>
        <div className="flex items-center gap-1.5 flex-wrap">
          {perms.edit_narrative && (
            <>
              <button type="button" disabled={busy} onClick={() => run(() => saveNoteContent(clientId, note.id, { period_end: d.as_of, status: note.status === 'final' ? 'draft' : 'final' }), note.status === 'final' ? 'Marked as draft' : 'Marked as final')}
                className={btnGhost}>
                <CheckCircle2 size={13} /> {note.status === 'final' ? 'Reopen draft' : 'Mark final'}
              </button>
              <button type="button" onClick={() => setRenaming(true)} className={btnGhost}>
                <Pencil size={13} /> Rename
              </button>
              <button type="button" disabled={busy} onClick={() => run(() => (note.is_custom ? deleteNote(clientId, note.id) : updateNote(clientId, note.id, { is_enabled: false })), note.is_custom ? 'Note deleted' : 'Note hidden')}
                className={`${btnGhost} !text-red-700 hover:!border-red-300 hover:!bg-red-50`}>
                <Trash2 size={13} /> {note.is_custom ? 'Delete' : 'Hide'}
              </button>
            </>
          )}
          <button type="button" onClick={toggleAudit} className={btnGhost}>
            <History size={13} /> Audit trail
          </button>
        </div>
      </div>

      {/* Narasi */}
      <div className="mt-3">
        {editing ? (
          <div className="space-y-2">
            <textarea value={text} onChange={e => setText(e.target.value)} rows={6} className={`${fieldCls} !h-auto py-2 leading-relaxed`} />
            <p className="text-[11px] font-medium text-neutral-500">Placeholders: {'{company}'} {'{period_start}'} {'{period_end}'} {'{year}'}</p>
            <div className="flex flex-wrap items-center gap-2">
              <Select mono value={scope} onChange={v => setScope(v as 'period' | 'client')}>
                <option value="period">Save for this period only (as at {fmtDate(d.as_of)})</option>
                <option value="client">Save as client standard text (all periods)</option>
              </Select>
              <button type="button" disabled={busy} onClick={saveNarrative} className={btnPrimary}>
                {busy ? <Loader2 size={14} className="animate-spin" /> : 'Save narrative'}
              </button>
              <button type="button" onClick={() => { setEditing(false); setText(note.narrative_raw); }} className={btnGhost}>Cancel</button>
            </div>
          </div>
        ) : (
          <div className="group">
            <p className="text-sm text-neutral-800 leading-relaxed whitespace-pre-line">{note.narrative || <span className="italic text-neutral-500">No narrative yet.</span>}</p>
            <div className="flex flex-wrap items-center gap-3 mt-1.5 text-[11px] font-medium text-neutral-500">
              <span>{SOURCE_LABEL[note.narrative_source]}</span>
              {perms.edit_narrative && (
                <>
                  <button type="button" onClick={() => setEditing(true)} className="inline-flex items-center gap-1 font-semibold text-neutral-900 hover:underline"><Pencil size={11} /> Edit narrative</button>
                  {note.narrative_source === 'period' && (
                    <button type="button" disabled={busy} onClick={() => run(() => saveNoteContent(clientId, note.id, { period_end: d.as_of, narrative: '' }), 'Period text removed')} className="inline-flex items-center gap-1 hover:underline">
                      <RotateCcw size={11} /> Use standard text
                    </button>
                  )}
                  {note.narrative_source === 'client' && !note.is_custom && (
                    <button type="button" disabled={busy} onClick={() => run(() => updateNote(clientId, note.id, { narrative: '' }), 'Back to template text')} className="inline-flex items-center gap-1 hover:underline">
                      <RotateCcw size={11} /> Reset to template
                    </button>
                  )}
                </>
              )}
            </div>
          </div>
        )}
      </div>

      {/* Tabel angka dari GL */}
      {note.note_type === 'account' && note.groups.length === 0 && (
        <p className="mt-3 text-xs italic text-neutral-500">No balances for accounts mapped to this note in the selected period.</p>
      )}
      {note.groups.map(g => (
        <div key={g.label} className="mt-4 overflow-x-auto scrollbar-thin">
          <table className="w-full min-w-[560px] border-separate border-spacing-0 text-xs">
            <thead>
              <tr className={thRowCls}>
                <th className={`${thCls} text-left`}>{g.label}</th>
                <th className={`${thCls} w-40 text-right`}>{fmtDate(d.as_of)}</th>
                {d.compare_period && <th className={`${thCls} w-40 text-right`}>{fmtDate(d.compare_period.end)}</th>}
                {perms.override && <th className={`${thCls} w-28`} />}
              </tr>
            </thead>
            <tbody>
              {g.rows.map(r => (
                <React.Fragment key={r.code}>
                  <tr className={`${trCls} ${r.override ? '[&>td]:bg-amber-50' : ''}`}>
                    <td className="px-3 py-2">
                      <span className="inline-flex items-center gap-2">
                        <span className="font-mono text-[11px] text-neutral-500">{kodeAkun(r.code)}</span>
                        <span className="text-neutral-700">{r.name}</span>
                        <Link href={glHref(r.code, glStart(g.statement), d.as_of)} target="_blank" title="Open in General Ledger" className="text-neutral-500 hover:text-neutral-900"><ExternalLink size={12} /></Link>
                        {r.override && (
                          <span title={`System: ${fmtAmount(r.system_amount)}\nReason: ${r.override.reason ?? ''}\nBy: ${r.override.created_by_name ?? '-'}`} className="inline-flex items-center gap-1 text-[10px] font-semibold uppercase text-amber-700">
                            <AlertTriangle size={12} /> override
                          </span>
                        )}
                      </span>
                    </td>
                    <td className="px-3 py-2 text-right tabular-nums text-neutral-900">{fmtAmount(r.amount)}</td>
                    {d.compare_period && <td className="px-3 py-2 text-right tabular-nums text-neutral-500">{fmtAmount(r.compare_amount)}</td>}
                    {perms.override && (
                      <td className="px-3 py-2 text-right whitespace-nowrap">
                        {r.override ? (
                          <button type="button" disabled={busy} onClick={() => run(() => removeNoteOverride(clientId, note.id, r.override!.id, 'Reverted to system value'), 'Override removed')}
                            className="text-[11px] font-semibold text-red-700 hover:underline">Remove override</button>
                        ) : (
                          <button type="button" onClick={() => setOverrideRow(overrideRow === r.code ? null : r.code)} className="text-[11px] font-semibold text-neutral-900 hover:underline">Override</button>
                        )}
                      </td>
                    )}
                  </tr>
                  {overrideRow === r.code && (
                    <tr><td colSpan={4}>
                      <OverrideEditor
                        row={r}
                        onCancel={() => setOverrideRow(null)}
                        onSave={async (v, reason) => {
                          await run(() => setNoteOverride(clientId, note.id, { period_end: d.as_of, row_key: r.code, override_value: v, system_value: r.system_amount, reason }), 'Override saved');
                          setOverrideRow(null);
                        }}
                      />
                    </td></tr>
                  )}
                </React.Fragment>
              ))}
              <tr className="text-xs font-bold text-neutral-900 [&>td]:bg-neutral-200 [&>td]:shadow-[inset_0_-1px_0_#171717,inset_0_1px_0_#171717]">
                <td className="px-3 py-2.5">Total</td>
                <td className="px-3 py-2.5 text-right tabular-nums">{fmtAmount(g.total)}</td>
                {d.compare_period && <td className="px-3 py-2.5 text-right tabular-nums text-neutral-600">{fmtAmount(g.compare_total)}</td>}
                {perms.override && <td />}
              </tr>
            </tbody>
          </table>
          <p className={`mt-1 text-[11px] font-medium ${g.reconciled ? 'text-neutral-600' : 'text-amber-700'}`}>
            {g.reconciled
              ? `Reconciles to ${g.statement === 'BALANCE_SHEET' ? 'Balance Sheet' : 'Profit & Loss'} (${fmtAmount(g.system_total)})`
              : `Differs from ${g.statement === 'BALANCE_SHEET' ? 'Balance Sheet' : 'Profit & Loss'} (${fmtAmount(g.system_total)}) by ${fmtAmount(g.difference)} because of overrides`}
          </p>
        </div>
      ))}

      {audit && (
        <div className="mt-4 border-t border-neutral-300 pt-3">
          <p className="text-xs font-semibold text-neutral-900 mb-2">Audit trail</p>
          {audit.length === 0 ? <p className="text-xs italic text-neutral-500">No changes recorded yet.</p> : (
            <ul className="space-y-1.5 text-xs">
              {audit.map(a => (
                <li key={a.id} className="flex flex-wrap gap-x-2">
                  <span className="text-neutral-500">{new Date(a.created_at).toLocaleString('en-GB', { day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })}</span>
                  <span className="font-semibold text-neutral-900">{a.user_name || '—'}</span>
                  <span>{AUDIT_LABEL[a.action] ?? a.action}{a.field ? ` (${a.field})` : ''}{a.period_end ? ` · period ${fmtDate(a.period_end)}` : ''}</span>
                  {(a.old_value || a.new_value) && a.field !== 'narrative' && <span className="text-neutral-500">{a.old_value ?? '∅'} → {a.new_value ?? '∅'}</span>}
                  {a.reason && <span className="italic text-neutral-500">“{a.reason}”</span>}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </section>
  );
}

// ── Kelola note (aktifkan lagi / tambah custom) ──────────────────────

function ManageNotes({ d, clientId, onChanged }: { d: FsNotes; clientId: string; onChanged: () => void }) {
  const [title, setTitle] = useState('');
  const [statement, setStatement] = useState('GENERAL');
  const [type, setType] = useState<'policy' | 'account'>('policy');
  const [key, setKey] = useState('');
  const [busy, setBusy] = useState(false);
  const add = async () => {
    setBusy(true);
    try {
      await createNote(clientId, { title: title.trim(), statement, note_type: type, note_key: type === 'account' ? key.trim() : undefined });
      toast.success('Note added');
      setTitle(''); setKey('');
      onChanged();
    } catch (e) { toast.error(errMsg(e)); } finally { setBusy(false); }
  };
  return (
    <section className="rounded-xl border border-dashed border-neutral-300 bg-white p-5 space-y-4">
      <p className="text-sm font-semibold text-neutral-900">Manage notes</p>
      {d.disabled_notes.length > 0 && (
        <div>
          <p className="text-xs font-medium text-neutral-500 mb-1.5">Hidden notes</p>
          <div className="flex flex-wrap gap-2">
            {d.disabled_notes.map(n => (
              <button key={n.id} type="button" onClick={async () => { try { await updateNote(clientId, n.id, { is_enabled: true }); toast.success('Note shown'); onChanged(); } catch (e) { toast.error(errMsg(e)); } }}
                className={btnGhost}>
                <Plus size={12} /> {n.title}
              </button>
            ))}
          </div>
        </div>
      )}
      <div className="flex flex-wrap items-end gap-3">
        <Field salesFont label="New note title" className="flex-1 min-w-[14rem]">
          <input value={title} onChange={e => setTitle(e.target.value)} className={fieldCls} placeholder="e.g. Commitments and Contingencies" />
        </Field>
        <Field salesFont label="Statement" className="w-40">
          <Select mono value={statement} onChange={setStatement}>
            {Object.entries(STATEMENT_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </Select>
        </Field>
        <Field salesFont label="Type" className="w-44">
          <Select mono value={type} onChange={v => setType(v as 'policy' | 'account')}>
            <option value="policy">Narrative only</option>
            <option value="account">Narrative + GL table</option>
          </Select>
        </Field>
        {type === 'account' && (
          <Field salesFont label="Note key (map accounts to it)" className="w-52">
            <input value={key} onChange={e => setKey(e.target.value)} className={fieldCls} placeholder="e.g. commitments" />
          </Field>
        )}
        <button type="button" disabled={busy || !title.trim() || (type === 'account' && !key.trim())} onClick={add}
          className={btnPrimary}>
          <Plus size={15} /> Add note
        </button>
      </div>
      <p className="text-[11px] font-medium text-neutral-500">
        A GL table note shows every account whose mapping note key equals the note key (set it per account in the <Link href="/financial-statements/mapping" className="underline">Mapping tab</Link>).
      </p>
    </section>
  );
}

// ── Halaman ──────────────────────────────────────────────────────────

type Filter = 'all' | 'draft' | 'final' | 'override';
type Compare = 'previous_year' | 'previous_period' | 'custom' | 'none';

export default function NotesClient() {
  useKodeAkun(); // re-render saat peta kode akun (Source Account Code) dimuat
  const { activeClientId, hydrated } = useActiveClient();
  const { user } = useAuth();
  const period = useBsPeriod(todayIso());
  const [compare, setCompare] = useState<Compare>('previous_year');
  const [custom, setCustom] = useState({ start: '', end: '' });
  const customOk = !!custom.start && !!custom.end && custom.start <= custom.end;
  const query = useMemo<PeriodQuery>(() => ({
    period_type: 'custom', start_date: period.from, end_date: period.to, compare,
    ...(compare === 'custom' ? { compare_start: custom.start, compare_end: custom.end } : {}),
  }), [period.from, period.to, compare, custom]);
  const queryClient = useQueryClient();

  const notesQuery = useQuery({
    queryKey: ['fs', 'notes', activeClientId, query],
    queryFn: ({ signal }) => fetchNotes(activeClientId!, query, signal),
    enabled: hydrated && !!activeClientId && period.valid && (compare !== 'custom' || customOk),
  });
  const data: FsNotes | null = notesQuery.data ?? null;
  const loading = notesQuery.isFetching && !notesQuery.data;
  const error = notesQuery.error ? errMsg(notesQuery.error) : null;

  // Setelah edit catatan/override, segarkan semua cache laporan.
  const refresh = () => { queryClient.invalidateQueries({ queryKey: ['fs'] }); };

  return (
    <FsShell title="Notes to Financial Statements" subtitle="The explanations behind the figures (CALK), linked to the General Ledger.">
      {!hydrated ? <LoadingBlock /> : !activeClientId ? <NoClient /> : (
        <>
          <PeriodFilter p={period} loading={loading}>
            <div className={filterLabelCls}>
              Compare with
              <BsDropdown align="right" className="!w-44" fullWidth value={compare} onChange={v => setCompare(v as Compare)} options={[
                { value: 'previous_year', label: 'Last year' }, { value: 'previous_period', label: 'Previous period' }, { value: 'custom', label: 'Custom dates' }, { value: 'none', label: 'No comparison' },
              ]} />
            </div>
            {compare === 'custom' && (
              <>
                <label className={filterLabelCls}>Compare start<input type="date" value={custom.start} max={custom.end || undefined} onChange={e => setCustom(c => ({ ...c, start: e.target.value }))} className={`${fieldCls} !w-36`} /></label>
                <label className={filterLabelCls}>Compare end<input type="date" value={custom.end} min={custom.start || undefined} onChange={e => setCustom(c => ({ ...c, end: e.target.value }))} className={`${fieldCls} !w-36`} /></label>
              </>
            )}
          </PeriodFilter>
          {data && (
            <FsActions>
              <button type="button" onClick={async () => { const { downloadNotesPdf } = await import('./notesPdf'); downloadNotesPdf(data, user?.nama || user?.username); }} className={btnGhost}><FileText size={14} /> PDF</button>
              <a href={notesDocxUrl(activeClientId, query)} className={btnPrimary}><Download size={14} /> Word (.docx)</a>
            </FsActions>
          )}
          {error && <ErrorBlock message={error} />}
          <MappingNotice meta={data?.client} />
          {compare === 'custom' && !customOk && <p className="rounded-xl border border-dashed border-neutral-300 px-4 py-6 text-center text-xs text-neutral-500">Choose the start and end date to compare with.</p>}
          {loading && <LoadingBlock />}
          {data && <NotesBody d={data} clientId={activeClientId} onChanged={refresh} />}
        </>
      )}
    </FsShell>
  );
}

function NotesBody({ d, clientId, onChanged }: { d: FsNotes; clientId: string; onChanged: () => void }) {
  const [filter, setFilter] = useState<Filter>('all');
  const [search, setSearch] = useState('');
  const [current, setCurrent] = useState<string | null>(null);
  const count: Record<Filter, number> = {
    all: d.notes.length, draft: d.notes.filter(n => n.status !== 'final').length,
    final: d.notes.filter(n => n.status === 'final').length, override: d.notes.filter(n => n.has_override).length,
  };
  const q = search.trim().toLowerCase();
  const shown = d.notes.filter(n =>
    (filter === 'all' || (filter === 'override' ? n.has_override : (n.status === 'final') === (filter === 'final')))
    && (!q || n.title.toLowerCase().includes(q) || n.narrative.toLowerCase().includes(q) || n.groups.some(g => g.rows.some(r => r.name.toLowerCase().includes(q) || kodeAkun(r.code).toLowerCase().includes(q)))));
  const ids = shown.map(n => n.id).join(',');

  // Daftar isi menandai note yang sedang dibaca.
  useEffect(() => {
    const els = ids.split(',').filter(Boolean).map(id => document.getElementById(`note-${id}`)).filter((e): e is HTMLElement => !!e);
    const io = new IntersectionObserver(es => {
      const top = es.filter(e => e.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top)[0];
      if (top) setCurrent(top.target.id.slice(5));
    }, { rootMargin: '-64px 0px -65% 0px' });
    els.forEach(e => io.observe(e));
    return () => io.disconnect();
  }, [ids]);
  const go = (id: string) => { setFilter('all'); setSearch(''); setTimeout(() => document.getElementById(`note-${id}`)?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 0); };
  const next = d.notes.find(n => n.status !== 'final');

  return (
    <>
      <StatementSummary
        status={{ todo: true, ok: count.draft === 0, label: count.draft === 0 ? 'Ready to publish' : `${count.draft} still in draft` }}
        note={<>As at {fmtDate(d.as_of)}{d.compare_period ? `, compared with ${fmtDate(d.compare_period.end)}` : ''}.{!d.permissions.edit_narrative && ' You can read these notes; editing requires Supervisor or above.'}</>}
        meterTitle="Progress"
        segments={[{ label: 'Final', value: count.final, color: FS.own, text: String(count.final) }, { label: 'Draft', value: count.draft, color: FS.owe, text: String(count.draft) }]}
      >
        {d.notes.length === 0 ? 'There are no notes for this company yet.' : <>{count.final} of {count.all} notes are final.</>}
        {next && <> <button type="button" onClick={() => go(next.id)} className={`rounded text-left font-semibold text-green-300 underline decoration-green-300/40 underline-offset-4 hover:decoration-green-300 print:hidden ${focusCls}`}>Continue with {next.title}</button></>}
      </StatementSummary>

      {d.accounts_without_note.length > 0 && (
        <div className="flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 px-4 py-2.5 text-xs text-amber-900">
          <AlertTriangle size={15} className="mt-px shrink-0 text-amber-600" />
          <span>
            {d.accounts_without_note.length} account{d.accounts_without_note.length > 1 ? 's' : ''} with balances {d.accounts_without_note.length > 1 ? 'are' : 'is'} not shown in any note:{' '}
            {d.accounts_without_note.slice(0, 6).map(a => `${kodeAkun(a.code)} ${a.name}`).join(', ')}{d.accounts_without_note.length > 6 ? ' …' : ''}.{' '}
            <Link href="/financial-statements/mapping" className="font-semibold underline">Open Mapping</Link>
          </span>
        </div>
      )}

      <div className="grid gap-4 lg:grid-cols-[16rem_minmax(0,1fr)]">
        <aside className="hidden lg:block print:hidden">
          <nav aria-label="Notes" className={`${cardCls} sticky top-4 max-h-[calc(100vh-6rem)] overflow-y-auto p-2 scrollbar-thin`}>
            {shown.map(n => {
              const on = current === n.id;
              return (
                <button key={n.id} type="button" onClick={() => document.getElementById(`note-${n.id}`)?.scrollIntoView({ behavior: 'smooth', block: 'start' })} aria-current={on ? 'true' : undefined}
                  className={`flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-xs transition-colors ${on ? 'bg-primary/10 font-semibold text-primary' : 'font-medium text-neutral-700 hover:bg-neutral-100'} ${focusCls}`}>
                  <span className="w-5 tabular-nums opacity-70">{n.no}.</span>
                  <span className="flex-1 truncate" title={n.title}>{n.title}</span>
                  {n.has_override && <AlertTriangle size={12} className="text-red-600" />}
                  <span title={n.status === 'final' ? 'Final' : 'Draft'} className={`h-2 w-2 shrink-0 rounded-full ${n.status === 'final' ? 'bg-emerald-600' : 'bg-amber-500'}`} />
                </button>
              );
            })}
          </nav>
        </aside>
        <div className="min-w-0 space-y-4">
          <div className="flex flex-wrap items-center gap-3 print:hidden">
            <Segmented value={filter} onChange={setFilter} options={([['all', 'All'], ['draft', 'Draft'], ['final', 'Final'], ['override', 'Overridden']] as const).map(([k, l]) => [k, `${l} ${count[k]}`] as const)} />
            <div className="relative ml-auto w-full sm:w-64">
              <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-neutral-500" />
              <input value={search} onChange={e => setSearch(e.target.value)} placeholder="Search notes and accounts" aria-label="Search notes and accounts" className={`${fieldCls} !pl-9`} />
            </div>
          </div>
          {shown.length === 0 && <p className="rounded-xl border border-dashed border-neutral-300 px-4 py-10 text-center text-xs text-neutral-500">No notes match. <button type="button" onClick={() => { setFilter('all'); setSearch(''); }} className="font-semibold text-primary underline">Show all notes</button></p>}
          {shown.map(n => <NoteCard key={n.id} note={n} d={d} clientId={clientId} onChanged={onChanged} />)}
          {d.permissions.edit_narrative && <ManageNotes d={d} clientId={clientId} onChanged={onChanged} />}
        </div>
      </div>
    </>
  );
}
