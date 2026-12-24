'use client';

import React, { useMemo, useState } from 'react';
import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query';
import { useSearchParams } from 'next/navigation';
import { toast } from 'sonner';
import { ChevronLeft, ChevronRight, Loader2, Lock, Search, X } from 'lucide-react';
import { useActiveClient } from '@/lib/activeClient';
import { kodeAkun, useKodeAkun } from '@/lib/accountCode';
import { DimensionInput } from '@/components/shared/DimensionFields';
import {
  DIMENSION_KEYS, DIMENSION_LABEL, assignDimension, fetchDimensions, fetchTagHistory, fetchTagLines, saveDimensionValue,
  type DimensionKey, type TagFilter, type TagLine, type TagLines,
} from '@/lib/dimensionsStore';
import FsShell, { ErrorBlock, LoadingBlock, NoClient } from './FsShell';
import { Field, Select } from './PeriodPicker';
import { Segmented, inputCls, thCls, thRowCls, trCls } from './bs/BsMono';
import { fmtAmount, fmtDate } from './fsFormat';
import { Card, StatementSummary } from './ui/kit';
import { FS, btnGhost, btnIcon, btnPrimary, cardCls } from './ui/tokens';

// Menetapkan cabang / departemen / proyek / cost center pada transaksi laba rugi yang SUDAH posted. Dokumennya tidak
// diedit: penandaan disimpan terpisah, nominal & tanggal tidak berubah, dan semua perubahan tercatat.

const MODULE: Record<string, string> = {
  journal_entry: 'Journal Entry', sales: 'Sales', purchase: 'Purchase', cash_bank: 'Cash & Bank',
  fixed_asset: 'Fixed Assets', inventory: 'Inventory', other: 'Other Transactions',
};
const PAGE = 50;
const keyOf = (l: TagLine) => `${l.journal_key}|${l.line_key}`;
const n = (v: number) => v.toLocaleString('id-ID');
const plural = (v: number, one: string) => `${n(v)} ${one}${v === 1 ? '' : 's'}`;
const isDate = (s: string | null) => !!s && /^\d{4}-\d{2}-\d{2}$/.test(s);

export default function TaggingClient() {
  const { activeClientId, hydrated } = useActiveClient();
  return (
    <FsShell title="Branch Tagging" subtitle="Give posted income and costs a branch, department, project or cost center, so profit per segment is complete.">
      {!hydrated ? <LoadingBlock /> : !activeClientId ? <NoClient /> : <Body key={activeClientId} clientId={activeClientId} />}
    </FsShell>
  );
}

function Body({ clientId }: { clientId: string }) {
  useKodeAkun();
  const qc = useQueryClient();
  const params = useSearchParams();
  const year = new Date().getFullYear();
  const [f, setF] = useState<TagFilter>(() => {
    const d = params.get('dimension') as DimensionKey, a = params.get('start'), b = params.get('end');
    return { dimension: DIMENSION_KEYS.includes(d) ? d : 'branch', start: isDate(a) ? a! : `${year}-01-01`, end: isDate(b) ? b! : `${year}-12-31`, state: 'untagged' };
  });
  const [typed, setTyped] = useState('');
  const [page, setPage] = useState(1);
  const [picked, setPicked] = useState<Map<string, TagLine>>(new Map());
  const [allMatching, setAllMatching] = useState(false);
  const [target, setTarget] = useState('');
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const label = DIMENSION_LABEL[f.dimension].toLowerCase();

  const set = (p: Partial<TagFilter>) => { setF(x => ({ ...x, ...p })); setPage(1); clear(); };
  const clear = () => { setPicked(new Map()); setAllMatching(false); };
  const valid = isDate(f.start) && isDate(f.end) && f.start <= f.end;
  const q = useQuery({ queryKey: ['fs', 'tagging', clientId, f, page], queryFn: () => fetchTagLines(clientId, f, page, PAGE), enabled: valid, placeholderData: keepPreviousData });
  const d: TagLines | undefined = q.data;

  const open = (d?.items ?? []).filter(l => !l.locked);
  const allOnPage = open.length > 0 && open.every(l => picked.has(keyOf(l)));
  const togglePage = () => { setAllMatching(false); setPicked(p => { const m = new Map(p); open.forEach(l => (allOnPage ? m.delete(keyOf(l)) : m.set(keyOf(l), l))); return m; }); };
  const toggle = (l: TagLine) => { setAllMatching(false); setPicked(p => { const m = new Map(p); if (!m.delete(keyOf(l))) m.set(keyOf(l), l); return m; }); };
  const count = allMatching && d ? d.matched.lines - d.locked_lines : picked.size;
  const pages = Math.max(1, Math.ceil((d?.matched.lines ?? 0) / PAGE));

  const save = async (value: string | null) => {
    if (!d || !count) return;
    setBusy(true);
    try {
      const r = await assignDimension(clientId, {
        filter: f, value, lines: allMatching ? null : [...picked.values()].map(l => ({ journal_key: l.journal_key, line_key: l.line_key })),
        expected_lines: allMatching ? d.matched.lines : picked.size, skip_locked: allMatching, reason: reason.trim() || null,
      });
      toast.success(r.changed ? `${plural(r.changed, 'line')} ${r.value ? `now ${r.changed === 1 ? 'has' : 'have'} ${label} "${r.value}"` : `no longer ${r.changed === 1 ? 'has' : 'have'} a ${label}`}.` : 'Nothing to change: these lines already had that value.',
        r.skipped_locked ? { description: `${plural(r.skipped_locked, 'line')} in locked periods left as they were.` } : undefined);
      clear(); setTarget(''); setReason('');
      void qc.invalidateQueries({ queryKey: ['fs'] });
      void qc.invalidateQueries({ queryKey: ['dimensions'] });
    } catch (e) { toast.error(e instanceof Error ? e.message : 'The request failed.'); void q.refetch(); }
    finally { setBusy(false); }
  };

  const total = d ? d.period.sources.reduce((t, s) => t + s.amount, 0) : 0;
  const missing = d ? d.untagged.sources.reduce((t, s) => t + s.amount, 0) : 0;
  return (
    <>
      <div className={`${cardCls} grid gap-3 px-4 py-4 sm:grid-cols-2 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_minmax(0,1fr)_auto] lg:items-end`}>
        <Field label="Assign">
          <Select value={f.dimension} onChange={v => set({ dimension: v as DimensionKey, value: undefined })}>
            {DIMENSION_KEYS.map(k => <option key={k} value={k}>{DIMENSION_LABEL[k]}</option>)}
          </Select>
        </Field>
        <Field label="From"><input type="date" value={f.start} max="2999-12-31" onChange={e => set({ start: e.target.value })} className={inputCls} /></Field>
        <Field label="To"><input type="date" value={f.end} max="2999-12-31" onChange={e => set({ end: e.target.value })} className={inputCls} /></Field>
        <Segmented value={f.state} onChange={v => set({ state: v, value: undefined })} options={[['untagged', `Without ${label}`], ['tagged', `With ${label}`], ['all', 'All']] as const} />
      </div>
      {!valid && <ErrorBlock message="The start date must be on or before the end date." />}
      {q.error && <ErrorBlock message={(q.error as Error).message} />}
      {valid && !d && !q.error && <LoadingBlock />}
      {d && (
        <>
          <StatementSummary
            status={{ ok: d.untagged.lines === 0, todo: true, label: d.untagged.lines === 0 ? 'Complete' : `${plural(d.untagged.lines, 'line')} without ${label}` }}
            note={<>Only posted income and cost lines count here. Amounts, accounts and dates never change; the ledger records the new {label} as a correction.</>}
            meterTitle="Income and costs in this period"
            segments={total > 0 ? [{ label: `With ${label}`, value: Math.max(0, total - missing), color: FS.own, text: `${(((total - missing) / total) * 100).toFixed(0)}%` }, { label: `Without ${label}`, value: missing, color: FS.owe, text: `${((missing / total) * 100).toFixed(0)}%` }] : undefined}
          >
            {d.period.lines === 0 ? 'No income or costs were posted in this period.'
              : d.untagged.lines === 0 ? `Every income and cost line has a ${label}, so profit per ${label} adds up to the company total.`
              : `Income of IDR ${fmtAmount(d.untagged.income)} and costs of IDR ${fmtAmount(d.untagged.expense)} are missing from profit per ${label}.`}
          </StatementSummary>

          <section className={`${cardCls} ${q.isPlaceholderData ? 'opacity-60' : ''}`}>
            <div className="flex flex-wrap items-end gap-3 px-4 pt-4">
              <form className="relative w-full sm:w-64" onSubmit={e => { e.preventDefault(); set({ search: typed.trim() || undefined }); }}>
                <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-neutral-500" />
                <input value={typed} onChange={e => setTyped(e.target.value)} onBlur={() => typed.trim() !== (f.search ?? '') && set({ search: typed.trim() || undefined })}
                  placeholder="Number, party, description" aria-label="Search lines" className={`${inputCls} !pl-9`} />
              </form>
              <div className="w-full sm:w-44"><Select value={f.source ?? ''} onChange={v => set({ source: v || undefined })}>
                <option value="">All modules</option>{d.period.sources.map(s => <option key={s.source} value={s.source}>{MODULE[s.source] ?? s.source}</option>)}
              </Select></div>
              <div className="w-full sm:w-64"><Select value={f.account ?? ''} onChange={v => set({ account: v || undefined })}>
                <option value="">All accounts</option>{d.accounts.map(a => <option key={a.code} value={a.code}>{`${kodeAkun(a.code)} ${a.name}`}</option>)}
              </Select></div>
              {(f.search || f.source || f.account || f.value) && <button type="button" className={btnGhost} onClick={() => { setTyped(''); set({ search: undefined, source: undefined, account: undefined, value: undefined }); }}><X size={13} /> Clear filters</button>}
              <span className="ml-auto text-xs text-neutral-500">{plural(d.matched.lines, 'line')}{d.locked_lines ? `, ${n(d.locked_lines)} locked` : ''}</span>
            </div>

            <div className="overflow-x-auto scrollbar-thin p-3">
              <table className="w-full min-w-[980px] border-separate border-spacing-0 text-xs">
                <thead>
                  <tr className={thRowCls}>
                    <th className={`${thCls} w-10 pl-4 text-left`}><input type="checkbox" checked={allOnPage} disabled={!open.length || !d.can_edit} onChange={togglePage} aria-label="Select every line on this page" className="h-4 w-4 accent-[#0F7D4E]" /></th>
                    <th className={`${thCls} text-left`}>Date</th><th className={`${thCls} text-left`}>Document</th><th className={`${thCls} text-left`}>Account</th>
                    <th className={`${thCls} text-left`}>Description</th><th className={`${thCls} text-left`}>{DIMENSION_LABEL[f.dimension]}</th><th className={`${thCls} text-right`}>Amount</th>
                  </tr>
                </thead>
                <tbody>
                  {d.items.length === 0 && <tr><td colSpan={7} className="px-4 py-10 text-center text-xs text-neutral-500">{f.state === 'untagged' && !f.search && !f.source && !f.account ? `Nothing left to tag in this period.` : 'No lines match these filters.'}</td></tr>}
                  {d.items.map(l => {
                    const on = picked.has(keyOf(l)) || (allMatching && !l.locked);
                    return (
                      <tr key={keyOf(l)} className={`${trCls} ${on ? '[&>td]:bg-emerald-50' : ''}`}>
                        <td className="py-2 pl-4">{l.locked ? <span title="This period is locked. Reopen it to change the tag."><Lock size={14} className="text-neutral-500" aria-label="Locked period" /></span>
                          : <input type="checkbox" checked={on} disabled={!d.can_edit} onChange={() => toggle(l)} aria-label={`Select ${l.number ?? 'line'} ${l.account_name}`} className="h-4 w-4 accent-[#0F7D4E]" />}</td>
                        <td className="whitespace-nowrap px-3 py-2">{fmtDate(l.date)}</td>
                        <td className="px-3 py-2"><span className="font-medium text-neutral-900">{l.number}</span><span className="block text-[11px] text-neutral-500">{MODULE[l.source] ?? l.source}</span></td>
                        <td className="px-3 py-2"><span className="text-neutral-900">{l.account_name}</span><span className="block text-[11px] text-neutral-500">{kodeAkun(l.account_code)}</span></td>
                        <td className="max-w-[280px] px-3 py-2"><span className="block truncate text-neutral-800" title={l.description ?? ''}>{l.description || '–'}</span>{l.party && <span className="block truncate text-[11px] text-neutral-500">{l.party}</span>}</td>
                        <td className="px-3 py-2">{l.dimensions[f.dimension] ?? <span className="text-amber-700">None</span>}</td>
                        <td className="whitespace-nowrap px-3 py-2 text-right tabular-nums text-neutral-900">{fmtAmount(l.amount)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            {pages > 1 && (
              <div className="flex items-center justify-end gap-2 px-4 pb-4 text-xs text-neutral-600">
                <button type="button" className={btnIcon} disabled={page <= 1} onClick={() => setPage(p => p - 1)} aria-label="Previous page"><ChevronLeft size={15} /></button>
                Page {page} of {n(pages)}
                <button type="button" className={btnIcon} disabled={page >= pages} onClick={() => setPage(p => p + 1)} aria-label="Next page"><ChevronRight size={15} /></button>
              </div>
            )}
          </section>

          {!d.can_edit && <p className="text-xs text-neutral-500">Supervisor access is needed to change tags.</p>}
          {d.can_edit && count > 0 && (
            <div className="sticky bottom-3 z-20 rounded-xl border border-neutral-300 bg-white px-4 py-3 shadow-xl" role="region" aria-label="Assign to selected lines">
              <div className="flex flex-wrap items-start gap-3 sm:pr-16">
                <div className="mr-2 text-xs sm:mt-7"><span className="font-semibold text-neutral-900">{plural(count, 'line')} selected</span>
                  {!allMatching && allOnPage && d.matched.lines - d.locked_lines > count && (
                    <button type="button" onClick={() => setAllMatching(true)} className="ml-2 font-semibold text-primary hover:underline">Select all {n(d.matched.lines - d.locked_lines)}</button>
                  )}
                </div>
                <label className="w-full sm:w-56"><span className="mb-1 block text-[11px] font-medium text-neutral-500">{DIMENSION_LABEL[f.dimension]}</span>
                  <DimensionInput clientId={clientId} dimension={f.dimension} value={target} onChange={setTarget} className={inputCls} placeholder="Choose or type" /></label>
                <label className="w-full sm:w-64"><span className="mb-1 block text-[11px] font-medium text-neutral-500">Reason (optional)</span>
                  <input value={reason} onChange={e => setReason(e.target.value)} maxLength={300} className={inputCls} placeholder="Kept in the history" /></label>
                <button type="button" className={`${btnPrimary} sm:mt-5`} disabled={busy || !target.trim()} onClick={() => save(target.trim())}>{busy && <Loader2 size={14} className="animate-spin" />} Assign {label}</button>
                {f.state !== 'untagged' && <button type="button" className={`${btnGhost} sm:mt-5`} disabled={busy} onClick={() => save(null)}>Remove {label}</button>}
                <button type="button" className={`${btnGhost} sm:mt-5`} onClick={clear}>Clear selection</button>
              </div>
            </div>
          )}
          <div className="grid gap-4 lg:grid-cols-2">
            <Values clientId={clientId} dimension={f.dimension} onShow={v => { setTyped(''); set({ state: 'tagged', value: v, search: undefined, source: undefined, account: undefined }); }} />
            <History clientId={clientId} />
          </div>
        </>
      )}
    </>
  );
}

/** Daftar nilai yang ditawarkan di formulir. Menonaktifkan tidak mengubah laporan lama. */
function Values({ clientId, dimension, onShow }: { clientId: string; dimension: DimensionKey; onShow: (v: string) => void }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ['dimensions', clientId], queryFn: () => fetchDimensions(clientId), staleTime: 60_000, retry: false });
  const [name, setName] = useState('');
  const label = DIMENSION_LABEL[dimension];
  const values = useMemo(() => q.data?.dimensions.find(d => d.key === dimension)?.values ?? [], [q.data, dimension]);
  const put = async (v: string, active: boolean) => {
    try { await saveDimensionValue(clientId, dimension, v, active); setName(''); void qc.invalidateQueries({ queryKey: ['dimensions'] }); }
    catch (e) { toast.error(e instanceof Error ? e.message : 'Save failed'); }
  };
  return (
    <Card title={`${label} list`} hint="Offered in every transaction form. Hiding a value stops it being offered; reports keep it.">
      {q.data?.can_edit && (
        <form className="mb-3 flex gap-2" onSubmit={e => { e.preventDefault(); if (name.trim()) void put(name.trim(), true); }}>
          <input value={name} onChange={e => setName(e.target.value)} maxLength={150} placeholder={`New ${label.toLowerCase()}`} aria-label={`New ${label.toLowerCase()}`} className={inputCls} />
          <button type="submit" disabled={!name.trim()} className={btnGhost}>Add</button>
        </form>
      )}
      {values.length === 0 ? <p className="text-xs text-neutral-500">No {label.toLowerCase()} yet. Values typed in a transaction form appear here.</p> : (
        <ul className="max-h-72 divide-y divide-neutral-200 overflow-y-auto text-xs">
          {values.map(v => (
            <li key={v.name} className="flex items-center gap-2 py-2">
              <span className={v.is_active ? 'text-neutral-900' : 'text-neutral-500 line-through'}>{v.name}</span>
              <button type="button" onClick={() => onShow(v.name)} className="ml-auto font-medium text-primary hover:underline">Show lines</button>
              {q.data?.can_edit && <button type="button" onClick={() => put(v.name, !v.is_active)} className="font-medium text-neutral-600 hover:underline">{v.is_active ? 'Hide' : 'Offer again'}</button>}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

function History({ clientId }: { clientId: string }) {
  const q = useQuery({ queryKey: ['fs', 'tagging-history', clientId], queryFn: () => fetchTagHistory(clientId) });
  return (
    <Card title="Recent changes" hint="Who tagged what. This history cannot be edited.">
      {q.error ? <p className="text-xs text-red-700">{(q.error as Error).message}</p> : !q.data ? <p className="text-xs text-neutral-500">Loading…</p>
        : q.data.items.length === 0 ? <p className="text-xs text-neutral-500">Nothing has been tagged after posting.</p> : (
          <ul className="max-h-72 divide-y divide-neutral-200 overflow-y-auto text-xs">
            {q.data.items.map(h => (
              <li key={h.batch_id} className="py-2">
                <p className="text-neutral-900">{plural(h.lines, 'line')}: {DIMENSION_LABEL[h.dimension].toLowerCase()} {h.value ? <span className="font-semibold">{h.value}</span> : 'removed'}</p>
                <p className="text-[11px] text-neutral-500">{h.by_name || 'Unknown user'}, {new Date(h.created_at).toLocaleString('en-GB', { day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })}{h.reason ? `. ${h.reason}` : ''}</p>
              </li>
            ))}
          </ul>
        )}
    </Card>
  );
}
