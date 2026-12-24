'use client';

import React, { useCallback, useMemo, useState } from 'react';
import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';
import { AlertTriangle, Loader2, Pencil, RotateCcw, Search, Wand2, X } from 'lucide-react';
import { useActiveClient } from '@/lib/activeClient';
import {
  applyFsMappingDefaults, fetchFsMapping, fetchMappingHistory, resetFsMapping, saveFsMapping, type FsMapping, type MappedAccount, type MappingFields,
} from '@/lib/fsStore';
import FsShell, { ErrorBlock, LoadingBlock, NoClient } from './FsShell';
import { Field, Select } from './PeriodPicker';
import { Segmented, inputCls, thCls, thRowCls, trCls } from './bs/BsMono';
import { Card, FsActions, StatementSummary } from './ui/kit';
import { FS, btnGhost, btnPrimary, cardCls, focusCls } from './ui/tokens';

// Font gaya Sales: input teks text-xs neutral-900, label kecil neutral-500, tabel text-xs (header bold hitam).
const fieldCls = inputCls;
import { kodeAkun, useKodeAkun } from '@/lib/accountCode';

// Master mapping laporan keuangan per klien (Task Plan 16-19): seksi &
// baris laporan, komponen ekuitas, kategori cash flow, note CALK -- per
// akun COA. Default dari head/sub COA + aturan standard_account_code;
// override disimpan di management_client_fs_mappings.

const SOURCE: Record<MappedAccount['mapping_source'], { label: string; cls: string }> = {
  client: { label: 'Client', cls: 'bg-emerald-50 text-emerald-700' },
  default: { label: 'Default', cls: 'bg-neutral-100 text-neutral-700' },
  none: { label: 'Unmapped', cls: 'bg-amber-50 text-amber-800' },
};

function Editor({ a, m, clientId, onDone }: { a: MappedAccount; m: FsMapping; clientId: string; onDone: (changed: boolean) => void }) {
  const s = a.saved;
  const [f, setF] = useState<MappingFields>({
    fs_section: s?.fs_section ?? null, fs_line: s?.fs_line ?? null, equity_component: s?.equity_component ?? null,
    cash_flow_category: s?.cash_flow_category ?? null, cash_flow_line: s?.cash_flow_line ?? null, cash_flow_direct: s?.cash_flow_direct ?? null, note_key: s?.note_key ?? null,
  });
  const [busy, setBusy] = useState(false);
  const bs = a.jenis === 'BS';
  const sections = bs ? m.options.balance_sheet_sections : m.options.profit_loss_sections;
  const effectiveSection = f.fs_section ?? a.section;
  // Baris metode langsung hanya untuk akun operasi; investasi, pendanaan, dan kas mengikuti kategorinya.
  const cat = f.cash_flow_category ?? a.cash_flow_category;
  const direct = a.cash_flow_direct_effective;
  const canDirect = (bs ? !!cat && !['CASH', 'INVESTING', 'FINANCING'].includes(cat) : true) || (bs && !cat && direct?.activity === 'operating');
  const set = (k: keyof MappingFields, v: string) => setF(p => ({ ...p, [k]: v || null }));

  const save = async () => {
    if (!a.coa_id) return;
    setBusy(true);
    try { await saveFsMapping(clientId, a.coa_id, canDirect ? f : { ...f, cash_flow_direct: null }); toast.success(`Mapping saved for ${kodeAkun(a.code)}`); onDone(true); }
    catch (e) { toast.error(e instanceof Error ? e.message : 'Save failed'); }
    finally { setBusy(false); }
  };
  const reset = async () => {
    if (!a.coa_id) return;
    setBusy(true);
    try { await resetFsMapping(clientId, a.coa_id); toast.success(`${kodeAkun(a.code)} back to default`); onDone(true); }
    catch (e) { toast.error(e instanceof Error ? e.message : 'Reset failed'); }
    finally { setBusy(false); }
  };

  return (
    <div className="border-t border-neutral-300 bg-neutral-50 px-5 py-4 space-y-3">
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Field salesFont label="Report section">
          <Select salesFont value={f.fs_section ?? ''} onChange={v => set('fs_section', v)}>
            <option value="">Default ({sections.find(x => x.key === a.section)?.label ?? a.section})</option>
            {sections.map(x => <option key={x.key} value={x.key}>{x.label}</option>)}
          </Select>
        </Field>
        <Field salesFont label="Report line">
          <input value={f.fs_line ?? ''} onChange={e => set('fs_line', e.target.value)} placeholder={`Default: ${a.line}`} className={fieldCls} />
        </Field>
        {effectiveSection === 'equity' && (
          <Field salesFont label="Equity component">
            <Select salesFont value={f.equity_component ?? ''} onChange={v => set('equity_component', v)}>
              <option value="">Default{a.equity_component ? ` (${m.options.equity_components.find(x => x.key === a.equity_component)?.label})` : ' (none)'}</option>
              {m.options.equity_components.map(x => <option key={x.key} value={x.key}>{x.label}</option>)}
            </Select>
          </Field>
        )}
        <Field salesFont label="CALK note">
          <Select salesFont value={f.note_key ?? ''} onChange={v => set('note_key', v)}>
            <option value="">Default{a.note_key ? ` (${m.options.notes.find(x => x.key === a.note_key)?.label ?? a.note_key})` : ' (none)'}</option>
            {m.options.notes.map(x => <option key={x.key} value={x.key}>{x.label}</option>)}
          </Select>
        </Field>
        {bs && (
          <>
            <Field salesFont label="Cash flow category">
              <Select salesFont value={f.cash_flow_category ?? ''} onChange={v => set('cash_flow_category', v)}>
                <option value="">Default{a.cash_flow_category ? ` (${m.options.cash_flow_categories.find(x => x.key === a.cash_flow_category)?.label})` : ' (unmapped)'}</option>
                {m.options.cash_flow_categories.map(x => <option key={x.key} value={x.key}>{x.label}</option>)}
              </Select>
            </Field>
            <Field salesFont label="Cash flow line" className="xl:col-span-2">
              <input value={f.cash_flow_line ?? ''} onChange={e => set('cash_flow_line', e.target.value)} placeholder={a.cash_flow_line ? `Default: ${a.cash_flow_line}` : 'e.g. (Increase)/decrease in trade receivables'} className={fieldCls} />
            </Field>
          </>
        )}
        {canDirect && (
          <Field salesFont label="Cash flow line, direct method">
            <Select salesFont value={f.cash_flow_direct ?? ''} onChange={v => set('cash_flow_direct', v)}>
              <option value="">Automatic{!a.cash_flow_direct && direct?.activity === 'operating' ? ` (${direct.label})` : ''}</option>
              {m.options.cash_flow_direct_lines.map(x => <option key={x.key} value={x.key}>{x.label}</option>)}
            </Select>
          </Field>
        )}
      </div>
      <div className="flex items-center gap-2">
        <button type="button" disabled={busy} onClick={save} className={btnPrimary}>
          {busy ? <Loader2 size={14} className="animate-spin" /> : 'Save mapping'}
        </button>
        {a.saved && (
          <button type="button" disabled={busy} onClick={reset} className={btnGhost}>
            <RotateCcw size={14} /> Reset to default
          </button>
        )}
        <button type="button" onClick={() => onDone(false)} className="rounded-lg px-3 py-2 text-xs font-medium text-neutral-500 transition-colors hover:bg-neutral-200 hover:text-neutral-900">Cancel</button>
        <span className="ml-auto text-[11px] font-medium text-neutral-500">Empty fields follow the COA head/sub and the default rule for <span className="font-mono">{a.standard_account_code ?? '—'}</span>.</span>
      </div>
    </div>
  );
}

type Issue = 'all' | 'saved' | 'warnings' | 'no_cf' | 'no_equity';
/** Sama dengan cara backend menghitung ringkasan (fs_mapping_v1.py), jadi angka kartu = isi tabel. */
const MATCH: Record<Issue, (a: MappedAccount) => boolean> = {
  all: () => true,
  saved: a => !!a.saved,
  warnings: a => a.warnings.length > 0,
  no_cf: a => a.warnings.includes('no_cash_flow_mapping'),
  no_equity: a => a.warnings.includes('no_equity_component'),
};
const SECTION_COLOR: Record<string, string> = {
  current_assets: FS.own, non_current_assets: FS.own, revenue: FS.own, other_income: FS.own,
  current_liabilities: FS.owe, non_current_liabilities: FS.owe, cost_of_sales: FS.owe, operating_expenses: FS.owe, other_expense: FS.owe, income_tax: FS.owe,
  equity: FS.keep,
};

export default function MappingClient() {
  useKodeAkun(); // re-render saat peta kode akun (Source Account Code) dimuat
  const { activeClientId, hydrated } = useActiveClient();
  const queryClient = useQueryClient();
  const [search, setSearch] = useState('');
  const [statement, setStatement] = useState<'all' | 'BS' | 'PL'>('all');
  const [issue, setIssue] = useState<Issue>('all');
  const [section, setSection] = useState<string | null>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const [applying, setApplying] = useState(false);

  const mapQuery = useQuery({
    queryKey: ['fs', 'mapping', activeClientId],
    queryFn: () => fetchFsMapping(activeClientId!),
    enabled: hydrated && !!activeClientId,
    placeholderData: keepPreviousData,
  });
  const data: FsMapping | null = mapQuery.data ?? null;
  const loading = mapQuery.isFetching && (mapQuery.isPlaceholderData || !mapQuery.data);
  const error = mapQuery.error ? (mapQuery.error instanceof Error ? mapQuery.error.message : 'Failed to load mapping') : null;
  // Mapping berubah -> semua laporan (BS/P&L/CF/dst) ikut dimuat ulang.
  const load = () => { queryClient.invalidateQueries({ queryKey: ['fs'] }); };

  const label = useCallback((list: { key: string; label: string }[] | undefined, key: string | null) => (key ? list?.find(x => x.key === key)?.label ?? key : '—'), []);

  const rows = useMemo(() => {
    if (!data) return [];
    const q = search.trim().toLowerCase();
    return data.accounts.filter(a =>
      (statement === 'all' || a.jenis === statement)
      && MATCH[issue](a)
      && (!section || a.section === section)
      && (!q || a.code.toLowerCase().includes(q) || kodeAkun(a.code).toLowerCase().includes(q) || a.name.toLowerCase().includes(q) || a.line.toLowerCase().includes(q)));
  }, [data, search, statement, issue, section]);

  const applyDefaults = async (overwrite: boolean) => {
    if (!activeClientId) return;
    setApplying(true);
    try {
      const r = await applyFsMappingDefaults(activeClientId, overwrite);
      toast.success(`Defaults applied: ${r.created} created, ${r.updated} updated, ${r.skipped} kept, ${r.without_rule} without a rule`);
      load();
    } catch (e) { toast.error(e instanceof Error ? e.message : 'Failed'); } finally { setApplying(false); }
  };

  const o = data?.options;
  const sectionLabel = (a: MappedAccount) => label(a.jenis === 'BS' ? o?.balance_sheet_sections : o?.profit_loss_sections, a.section);

  return (
    <FsShell
      title="Statement Mapping"
      subtitle="Decides which line of each statement an account belongs to."
    >
      {!hydrated ? <LoadingBlock /> : !activeClientId ? <NoClient /> : (
        <>
          {error && <ErrorBlock message={error} />}
          {loading && !data && <LoadingBlock />}
          {data && (
            <div className="space-y-4">
              <FsActions>
                <button type="button" disabled={applying} onClick={() => applyDefaults(true)} className={btnGhost} title="Re-apply default rules to every account, replacing saved cash flow, equity and note values">Re-apply &amp; overwrite</button>
                <button type="button" disabled={applying} onClick={() => applyDefaults(false)} className={btnPrimary} title="Copy the default rules into this client’s mapping. Values you have already saved are kept.">
                  {applying ? <Loader2 size={14} className="animate-spin" /> : <Wand2 size={14} />} Apply defaults
                </button>
              </FsActions>

              <Overview d={data} issue={issue} onIssue={k => { setIssue(k); setSection(null); }} section={section} onSection={(k, jenis) => { setSection(p => (p === k ? null : k)); setIssue('all'); if (statement !== 'all' && statement !== jenis) setStatement('all'); }} />

              <div className={`${cardCls} flex flex-wrap items-center gap-3 px-4 py-3 print:hidden`}>
                <div className="relative w-full sm:w-64">
                  <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-neutral-500" />
                  <input value={search} onChange={e => setSearch(e.target.value)} placeholder="Search code, name or line" aria-label="Search accounts" className={`${fieldCls} !pl-9`} />
                </div>
                <Segmented value={statement} onChange={v => { setStatement(v); setSection(null); }} options={[['all', 'All accounts'], ['BS', 'Balance sheet'], ['PL', 'Profit & loss']] as const} />
                <span className="text-xs text-neutral-500">{rows.length} of {data.accounts.length} shown</span>
                {(search || statement !== 'all' || issue !== 'all' || section) && (
                  <button type="button" onClick={() => { setSearch(''); setStatement('all'); setIssue('all'); setSection(null); }} className={`${btnGhost} ml-auto`}><X size={13} /> Clear filters</button>
                )}
              </div>

              <section className={cardCls}>
                <div className="overflow-x-auto scrollbar-thin p-3">
                <table className="w-full min-w-[1100px] border-separate border-spacing-0 text-xs">
                  <thead>
                    <tr className={thRowCls}>
                      <th className={`${thCls} pl-4 text-left`}>Account</th>
                      <th className={`${thCls} text-left`}>Report section / line</th>
                      <th className={`${thCls} text-left`}>Equity</th>
                      <th className={`${thCls} text-left`}>Cash flow</th>
                      <th className={`${thCls} text-left`}>CALK note</th>
                      <th className={`${thCls} text-left`}>Source</th>
                      <th className={`${thCls} w-20`} />
                    </tr>
                  </thead>
                  <tbody>
                    {rows.length === 0 && <tr><td colSpan={7} className="px-4 py-10 text-center text-xs text-neutral-500">No accounts match these filters.</td></tr>}
                    {rows.map(a => {
                      const k = a.coa_id ?? a.code;
                      return (
                        <React.Fragment key={k}>
                          <tr className={`${trCls} ${editing === k ? '[&>td]:bg-neutral-200' : ''}`}>
                            <td className="px-4 py-2">
                              <div className="flex items-center gap-2">
                                <span className="font-mono text-[11px] text-neutral-500">{kodeAkun(a.code)}</span>
                                <span className="text-neutral-900">{a.name}</span>
                                {a.warnings.length > 0 && (
                                  <span title={a.warnings.map(w => o?.warnings[w] ?? w).join('\n')}><AlertTriangle size={13} className="text-amber-500" /></span>
                                )}
                                {!a.is_active && <span className="text-[10px] uppercase bg-neutral-200 text-neutral-600 rounded px-1">inactive</span>}
                              </div>
                              <div className="text-[11px] font-medium text-neutral-500">{a.classification ?? 'not in COA'}{a.account_head ? ` · ${a.account_head}` : ''}</div>
                            </td>
                            <td className="px-3 py-2">
                              <div className="flex items-center gap-1.5 text-neutral-900"><span className="h-2 w-2 shrink-0 rounded-sm" style={{ background: SECTION_COLOR[a.section] ?? FS.rest }} />{sectionLabel(a)}</div>
                              <div className="pl-3.5 text-[11px] font-medium text-neutral-500">{a.line}</div>
                            </td>
                            <td className="px-3 py-2 text-neutral-700">{a.section === 'equity' ? label(o?.equity_components, a.equity_component) : <span className="text-neutral-500">—</span>}</td>
                            <td className="px-3 py-2 text-neutral-700">
                              {a.jenis === 'BS' ? (
                                a.cash_flow_category
                                  ? <><div>{label(o?.cash_flow_categories, a.cash_flow_category)}</div><div className="text-[11px] font-medium text-neutral-500">{a.cash_flow_line}</div></>
                                  : <span className="text-red-700 font-medium">Not mapped</span>
                              ) : <span className="text-neutral-500">Via net profit</span>}
                              {a.cash_flow_direct && <div className="text-[11px] font-medium text-neutral-500">Direct method: {a.cash_flow_direct_effective?.label}</div>}
                            </td>
                            <td className="px-3 py-2 text-neutral-700">{label(o?.notes, a.note_key)}</td>
                            <td className="px-3 py-2"><span className={`rounded-md px-2 py-0.5 text-[11px] font-medium ${SOURCE[a.mapping_source].cls}`}>{SOURCE[a.mapping_source].label}</span></td>
                            <td className="px-3 py-2 text-right">
                              {a.coa_id && (
                                <button type="button" onClick={() => setEditing(editing === k ? null : k)} className={`${btnGhost} !h-7 !px-2.5`}>
                                  <Pencil size={12} /> Edit
                                </button>
                              )}
                            </td>
                          </tr>
                          {editing === k && (
                            <tr><td colSpan={7} className="p-0">
                              <Editor a={a} m={data} clientId={activeClientId} onDone={changed => { setEditing(null); if (changed) load(); }} />
                            </td></tr>
                          )}
                        </React.Fragment>
                      );
                    })}
                  </tbody>
                </table>
                </div>
              </section>
              <p className="text-xs font-medium text-neutral-500">
                “Default” means the account follows its COA head/sub and the standard rule for its standard account code — new COA accounts are picked up
                automatically. “Apply defaults” copies those rules into this client&apos;s own mapping so they can be reviewed and edited.
                Editing requires Supervisor (Tahap 3) or above.
              </p>
              <Changes clientId={activeClientId} options={data.options} />
            </div>
          )}
        </>
      )}
    </FsShell>
  );
}

// ── Riwayat perubahan ────────────────────────────────────────────────

const FIELD: Record<keyof MappingFields, string> = {
  fs_section: 'Report section', fs_line: 'Report line', equity_component: 'Equity component', cash_flow_category: 'Cash flow category',
  cash_flow_line: 'Cash flow line', cash_flow_direct: 'Direct method line', note_key: 'CALK note',
};

function Changes({ clientId, options: o }: { clientId: string; options: FsMapping['options'] }) {
  const q = useQuery({ queryKey: ['fs', 'mapping-history', clientId], queryFn: () => fetchMappingHistory(clientId) });
  if (!q.data) return null;
  const { items, frozen_years: frozen } = q.data;
  const all = [...o.balance_sheet_sections, ...o.profit_loss_sections, ...o.equity_components, ...o.cash_flow_categories, ...o.cash_flow_direct_lines, ...o.notes];
  const text = (v: string | null) => (v ? all.find(x => x.key === v)?.label ?? v : 'Default');
  return (
    <Card title="Mapping changes" hint={frozen.length ? `Reports for FY ${frozen.map(v => v.fiscal_year).join(', ')} keep the mapping from when ${frozen.length === 1 ? 'that year was' : 'those years were'} closed. Changes here apply to open periods only.` : 'When a year is closed, its mapping is kept with it. Until then, changes here apply to every period.'}>
      {items.length === 0 ? <p className="text-xs text-neutral-500">No changes recorded yet.</p> : (
        <ul className="max-h-80 divide-y divide-neutral-200 overflow-y-auto text-xs">
          {items.map(x => (
            <li key={x.id} className="grid gap-x-6 gap-y-1 py-2 sm:grid-cols-[minmax(0,1fr)_auto]">
              <div className="min-w-0"><span className="font-mono text-[11px] text-neutral-500">{kodeAkun(x.account_code ?? '')}</span> <span className="font-medium text-neutral-900">{x.account_name}</span>
                <span className="block text-neutral-600">{Object.entries(x.changes).map(([k, [a, b]]) => `${FIELD[k as keyof MappingFields] ?? k}: ${text(a)} to ${text(b)}`).join('; ')}</span></div>
              <span className="text-[11px] text-neutral-500 sm:text-right">{x.created_by_name || 'Unknown user'}<br />{new Date(x.created_at).toLocaleString('en-GB', { day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })}</span>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

// ── Ringkasan & penyaring cepat ──────────────────────────────────────

function Overview({ d, issue, onIssue, section, onSection }: { d: FsMapping; issue: Issue; onIssue: (k: Issue) => void; section: string | null; onSection: (k: string, jenis: 'BS' | 'PL') => void }) {
  const total = d.accounts.length;
  const attention = d.accounts.filter(MATCH.warnings).length;
  const ready = total - attention;
  const tiles: { id: Issue; label: string; n: number; bad?: boolean; help: string }[] = [
    { id: 'all', label: 'All accounts', n: d.summary.accounts, help: 'In this company’s chart of accounts' },
    { id: 'saved', label: 'Saved for this client', n: d.summary.saved, help: 'Reviewed, no longer only a default' },
    { id: 'warnings', label: 'With warnings', n: d.summary.with_warnings, bad: true, help: 'May sit on the wrong line' },
    { id: 'no_cf', label: 'No cash flow mapping', n: d.summary.no_cash_flow_mapping, bad: true, help: 'Shown under Operating for now' },
    { id: 'no_equity', label: 'No equity component', n: d.summary.no_equity_component, bad: true, help: 'Missing from a column in Changes in Equity' },
  ];
  const groups = [
    { jenis: 'BS' as const, title: 'Balance Sheet', list: d.options.balance_sheet_sections },
    { jenis: 'PL' as const, title: 'Profit & Loss', list: d.options.profit_loss_sections },
  ].map(g => ({ ...g, list: g.list.map(x => ({ ...x, n: d.accounts.filter(a => a.section === x.key && a.jenis === g.jenis).length })).filter(x => x.n > 0) }));
  const max = Math.max(1, ...groups.flatMap(g => g.list.map(x => x.n)));
  return (
    <>
      <StatementSummary
        status={{ todo: true, ok: attention === 0, label: attention === 0 ? 'Mapping complete' : `${attention} need${attention === 1 ? 's' : ''} attention` }}
        note="Every figure in the statements depends on this mapping. New accounts are picked up automatically with the default rules."
        meterTitle="Accounts"
        segments={[{ label: 'Ready', value: ready, color: FS.own, text: String(ready) }, { label: 'Needs attention', value: attention, color: FS.owe, text: String(attention) }]}
      >
        {total === 0 ? 'This company has no accounts to map yet.' : <>{ready} of {total} accounts are ready to use in the statements.</>}
      </StatementSummary>

      <div className={`${cardCls} grid grid-cols-2 gap-px overflow-hidden !bg-neutral-200 md:grid-cols-3 xl:grid-cols-5`} role="group" aria-label="Filter accounts by status">
        {tiles.map(t => {
          const on = issue === t.id && !section, color = t.bad ? (t.n ? FS.owe : FS.rest) : FS.own;
          return (
            <button key={t.id} type="button" aria-pressed={on} onClick={() => onIssue(t.id)} className={`relative flex min-w-0 flex-col items-start px-4 py-4 last:col-span-2 sm:px-5 xl:last:col-span-1 text-left transition-colors ${on ? 'bg-white' : 'bg-neutral-50 hover:bg-white'} focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-primary/50`}>
              <span className="absolute inset-x-0 bottom-0 h-[3px]" style={{ background: color, opacity: on ? 1 : 0 }} />
              <span className="flex max-w-full items-center gap-2 text-xs font-medium text-neutral-600"><span className="h-2.5 w-2.5 shrink-0 rounded-sm" style={{ background: color }} /><span className="truncate">{t.label}</span></span>
              <span data-zafeb-type="kpi-hero" className={`mt-1.5 block ${t.bad && t.n ? 'text-amber-700' : 'text-neutral-900'}`}>{t.n}</span>
              <span className="mt-0.5 block text-[11px] leading-snug text-neutral-500">{t.help}</span>
            </button>
          );
        })}
      </div>

      <Card title="Where the accounts go" hint="Number of accounts in each section. Click a section to list only those accounts.">
        <div className="grid gap-x-10 gap-y-5 md:grid-cols-2">
          {groups.map(g => (
            <div key={g.jenis}>
              <p className="mb-1.5 text-xs font-semibold text-neutral-900">{g.title}</p>
              <ul className="-mx-2">
                {g.list.map(x => (
                  <li key={x.key}>
                    <button type="button" aria-pressed={section === x.key} onClick={() => onSection(x.key, g.jenis)} className={`grid w-full grid-cols-[9.5rem_minmax(0,1fr)_1.75rem] items-center gap-3 rounded-lg px-2 py-1.5 text-left text-xs transition-colors ${section === x.key ? 'bg-neutral-200/70 font-semibold' : 'hover:bg-neutral-100'} ${focusCls}`}>
                      <span className="truncate text-neutral-800" title={x.label}>{x.label}</span>
                      <span className="h-2 rounded-sm bg-neutral-100"><span className="block h-full rounded-sm" style={{ width: `${(x.n / max) * 100}%`, background: SECTION_COLOR[x.key] ?? FS.rest }} /></span>
                      <span className="text-right font-semibold tabular-nums text-neutral-900">{x.n}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      </Card>
    </>
  );
}
