'use client';

import React, { useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { ArrowRight, Check, ChevronDown, Loader2, Search, Sparkles } from 'lucide-react';
import { toast } from 'sonner';
import { Modal } from '@/components/shared/moduleUi';
import { kodeAkun } from '@/lib/accountCode';
import { askPsakAi, fetchPsakHistory, savePsakAccounts, savePsakSettings, type AiResult, type Category, type HistoryItem, type Nature, type Profile, type Psak118, type PsakAccount } from '@/lib/psak118Store';
import { Segmented, thCls, thRowCls, trCls } from '../bs/BsMono';
import { Card } from '../ui/kit';
import { btnGhost, btnPrimary, controlCls } from '../ui/tokens';
import { fmtAmount } from '../fsFormat';
import { AccountName, CAT_LABEL, CatDot, Money, NATURE_LABEL, SECTION_LABEL } from './psakUi';

// Aturan PSAK 118 perusahaan: bantuan AI, pertanyaan aktivitas bisnis utama, dan kategori tiap akun laba rugi.

/** Hanya yang diubah: kategori yang tidak disentuh tidak ikut tersimpan, supaya aturan bawaan (dan pembagian kurs otomatis) tetap berjalan. */
type Draft = Record<string, { category?: Category; nature?: Nature | null; report_name?: string }>;
type Show = 'review' | 'moved' | 'used' | 'all';
const COST = ['cost_of_sales', 'operating_expenses', 'other_expense'];
const isMoved = (a: PsakAccount) => (a.parts ? a.parts.some(p => p.category !== 'operating') : a.category !== 'operating') || ['other_income', 'other_expense'].includes(a.section);
const inUse = (a: PsakAccount) => Math.abs(a.amount) >= 0.005 || Math.abs(a.compare ?? 0) >= 0.005;

export default function RulesView({ d, clientId, onSaved }: { d: Psak118; clientId: string; onSaved: () => Promise<unknown> }) {
  const locked = !d.can_edit || !d.settings.ready;
  return (
    <div className="space-y-4">
      {!d.settings.ready && <p className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-2.5 text-xs font-medium text-amber-900">Changes cannot be saved yet. Migration 94-psak-118.py still has to be run on the server. The report already works with the built-in rules.</p>}
      <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <CompanyCard key={JSON.stringify(d.settings.profile)} d={d} clientId={clientId} locked={locked} onSaved={onSaved} />
        <AiCard d={d} clientId={clientId} locked={locked} onSaved={onSaved} />
      </div>
      {d.mixed.length > 0 && <MixedCard d={d} />}
      <AccountsCard d={d} clientId={clientId} locked={locked} onSaved={onSaved} />
      <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <GuideCard />
        <HistoryCard d={d} clientId={clientId} />
      </div>
    </div>
  );
}

// ── Pertanyaan tentang perusahaan ────────────────────────────────────

const QUESTIONS: { key: 'invest_financial' | 'invest_property' | 'customer_financing'; q: string; help: string }[] = [
  { key: 'invest_financial', q: 'Is investing money its main business?', help: 'For example an investment company, a fund, an insurer or a bank.' },
  { key: 'invest_property', q: 'Is renting out property its main business?', help: 'A hotel, villa or restaurant is not, because it sells a service.' },
  { key: 'customer_financing', q: 'Is lending to customers its main business?', help: 'For example a bank, a leasing company or a pawnshop.' },
];
const YES_NO = [['no', 'No'], ['yes', 'Yes']] as const;

function CompanyCard({ d, clientId, locked, onSaved }: { d: Psak118; clientId: string; locked: boolean; onSaved: () => Promise<unknown> }) {
  const saved = d.settings.profile;
  const [p, setP] = useState<Profile>(saved);
  const [busy, setBusy] = useState(false);
  const changed = JSON.stringify({ ...p, confirmed: true }) !== JSON.stringify(saved);
  const save = async () => {
    setBusy(true);
    try { await savePsakSettings(clientId, { profile: { ...p, confirmed: true } }); await onSaved(); toast.success('Company answers saved'); }
    catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <Card title="About the company" hint="The answers decide where interest, rent and borrowing costs belong.">
      <fieldset disabled={locked} className="divide-y divide-neutral-200">
        <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 py-3 first:pt-0">
          <div className="min-w-0 flex-1 basis-52 text-xs"><p className="font-semibold text-neutral-900">Which accounting standard does it use?</p>
            <p className="mt-0.5 text-neutral-600">{p.framework === null ? 'Ask the accountant or auditor if you are not sure.' : p.framework === 'sak_indonesia' ? 'PSAK 118 is required from 1 January 2027.' : 'PSAK 118 is not required, because this standard has its own layout. You can still use this page to prepare or compare.'}</p></div>
          <Segmented value={p.framework ?? 'none'} onChange={v => v !== 'none' && setP({ ...p, framework: v })} options={[['sak_indonesia', 'SAK Indonesia'], ['sak_ep', 'SAK EP'], ['sak_emkm', 'SAK EMKM']] as readonly (readonly ['sak_indonesia' | 'sak_ep' | 'sak_emkm' | 'none', string])[]} />
        </div>
        <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 py-3">
          <div className="min-w-0 flex-1 basis-52 text-xs"><p className="font-semibold text-neutral-900">How are operating expenses shown?</p><p className="mt-0.5 text-neutral-600">{p.presentation === 'nature' ? 'By type of cost: materials, wages, rent, depreciation. There is no gross profit in this layout.' : 'By function: cost of sales, selling, general and administrative. The notes then show the type of cost.'}</p></div>
          <Segmented value={p.presentation} onChange={v => setP({ ...p, presentation: v })} options={[['function', 'By function'], ['nature', 'By type of cost']] as const} />
        </div>
        {QUESTIONS.map(x => (
          <div key={x.key} className="flex items-center justify-between gap-4 py-3">
            <div className="min-w-0 text-xs"><p className="font-semibold text-neutral-900">{x.q}</p><p className="mt-0.5 text-neutral-600">{x.help}</p></div>
            <Segmented value={p[x.key] ? 'yes' : 'no'} onChange={v => setP({ ...p, [x.key]: v === 'yes' })} options={YES_NO} />
          </div>
        ))}
        {p.customer_financing && (
          <div className="flex flex-wrap items-center justify-between gap-3 py-3">
            <div className="min-w-0 flex-1 basis-52 text-xs"><p className="font-semibold text-neutral-900">Which borrowing costs go in operating?</p><p className="mt-0.5 text-neutral-600">With “All loans”, the subtotal before financing and tax is no longer shown.</p></div>
            <Segmented value={p.financing_policy} onChange={v => setP({ ...p, financing_policy: v })} options={[['related', 'Only for customers'], ['all', 'All loans']] as const} />
          </div>
        )}
      </fieldset>
      {!locked && <button type="button" onClick={save} disabled={busy || !changed} className={`${btnPrimary} mt-3`}>{busy && <Loader2 size={14} className="animate-spin" />} {saved.confirmed && !changed ? 'Saved' : 'Save answers'}</button>}
    </Card>
  );
}

// ── Bantuan AI ───────────────────────────────────────────────────────

function AiCard({ d, clientId, locked, onSaved }: { d: Psak118; clientId: string; locked: boolean; onSaved: () => Promise<unknown> }) {
  const [busy, setBusy] = useState(false);
  const [r, setR] = useState<AiResult | null>(null);
  const ask = async () => { setBusy(true); try { setR(await askPsakAi(clientId)); } catch (e) { toast.error((e as Error).message); } finally { setBusy(false); } };
  const by = (s: PsakAccount['source']) => d.accounts.filter(a => a.source === s).length;
  return (
    <Card title="Let AI set the rules" hint="The AI reads the name of every income and expense account and suggests where it belongs. You see each suggestion first. Nothing changes until you accept it.">
      <button type="button" onClick={ask} disabled={busy || locked || !d.ai} className={btnPrimary}>{busy ? <Loader2 size={14} className="animate-spin" /> : <Sparkles size={14} />} {busy ? 'Reading the accounts…' : 'Set the rules with AI'}</button>
      <p className="mt-2 text-xs text-neutral-600" aria-live="polite">{!d.ai ? 'The AI is not connected on this server. The built-in rules are used instead, and you can still change every account below.' : busy ? 'This usually takes less than a minute.' : 'Only account names are sent, never amounts.'}</p>
      <dl className="mt-4 grid grid-cols-3 gap-3 border-t border-neutral-200 pt-4 text-xs">
        {([['Built-in rules', by('rule')], ['Accepted from AI', by('ai')], ['Set by your team', by('user')]] as const).map(([k, v]) => <div key={k}><dt className="text-neutral-600">{k}</dt><dd className="mt-0.5 text-base font-semibold tabular-nums text-neutral-900">{v}</dd></div>)}
      </dl>
      {r && <AiDialog r={r} d={d} clientId={clientId} onClose={() => setR(null)} onSaved={onSaved} />}
    </Card>
  );
}

const PROFILE_KEYS = ['invest_financial', 'invest_property', 'customer_financing'] as const;

function AiDialog({ r, d, clientId, onClose, onSaved }: { r: AiResult; d: Psak118; clientId: string; onClose: () => void; onSaved: () => Promise<unknown> }) {
  // Berlawanan dengan aturan yang sudah pasti: ditampilkan, tetapi tidak dicentang sendiri.
  const clear = useMemo(() => new Set(d.accounts.filter(a => !a.review).map(a => a.code)), [d]);
  const against = (s: AiResult['suggestions'][number]) => s.category !== s.from && clear.has(s.code);
  const [on, setOn] = useState<Set<string>>(() => new Set(r.suggestions.filter(s => s.sure && !against(s)).map(s => s.code)));
  const now = d.settings.profile;
  const profileDiffers = !!r.profile && (!now.confirmed || PROFILE_KEYS.some(k => r.profile![k] !== now[k]));
  const [withProfile, setWithProfile] = useState(profileDiffers);
  const [busy, setBusy] = useState(false);
  const count = on.size + (withProfile ? 1 : 0);
  const amount = useMemo(() => new Map(d.accounts.map(a => [a.code, a.amount])), [d]);
  const apply = async () => {
    setBusy(true);
    try {
      if (withProfile && r.profile) await savePsakSettings(clientId, { profile: { ...now, ...Object.fromEntries(PROFILE_KEYS.map(k => [k, r.profile![k]])), confirmed: true } });
      const list = r.suggestions.filter(s => on.has(s.code));
      if (list.length) await savePsakAccounts(clientId, list.map(s => ({ code: s.code, category: s.category, nature: s.nature ?? 'none', source: 'ai', reason: s.reason || null })));
      await onSaved();
      toast.success(`${count} suggestion${count === 1 ? '' : 's'} accepted`);
      onClose();
    } catch (e) { toast.error((e as Error).message); setBusy(false); }
  };
  const item = 'flex cursor-pointer items-start gap-3 px-3 py-2.5 hover:bg-neutral-50';
  return (
    <Modal open onClose={busy ? () => {} : onClose} width="max-w-3xl" title="Suggestions from the AI"
      subtitle={`${r.checked} accounts read. ${r.agreed} already in the right place.${r.missing ? ` ${r.missing} could not be read this time; you can ask again.` : ''} Tick what you agree with.`}
      footer={<><button type="button" onClick={onClose} disabled={busy} className={btnGhost}>Cancel</button><button type="button" onClick={apply} disabled={busy || !count} className={btnPrimary}>{busy && <Loader2 size={14} className="animate-spin" />} Accept {count}</button></>}>
      {!r.suggestions.length && !profileDiffers ? <p className="text-sm text-neutral-700">The AI agrees with every rule. There is nothing to change.</p> : (
        <ul className="max-h-[55vh] divide-y divide-neutral-200 overflow-y-auto rounded-lg border border-neutral-300 text-xs scrollbar-thin">
          {profileDiffers && r.profile && (
            <li><label className={item}><input type="checkbox" checked={withProfile} onChange={e => setWithProfile(e.target.checked)} className="mt-0.5 accent-primary" />
              <span className="min-w-0"><span className="font-semibold text-neutral-900">Main business: {PROFILE_KEYS.filter(k => r.profile![k]).map(k => ({ invest_financial: 'investing money', invest_property: 'renting out property', customer_financing: 'lending to customers' }[k])).join(', ') || 'none of the three special kinds'}</span><span className="mt-0.5 block text-neutral-600">{r.profile.reason}</span></span></label></li>
          )}
          {r.suggestions.map(s => (
            <li key={s.code}><label className={item}><input type="checkbox" checked={on.has(s.code)} className="mt-0.5 accent-primary" onChange={() => setOn(p => { const n = new Set(p); if (n.has(s.code)) n.delete(s.code); else n.add(s.code); return n; })} />
              <span className="min-w-0 flex-1">
                <span className="flex flex-wrap items-baseline gap-x-2"><span className="text-neutral-500">{kodeAkun(s.code)}</span><span className="font-semibold text-neutral-900">{s.name}</span>{(!s.sure || against(s)) && <span className="rounded bg-amber-100 px-1.5 text-[10px] font-semibold text-amber-900">{s.sure ? 'Differs from the built-in rule' : 'Not sure'}</span>}</span>
                <span className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-neutral-700">
                  {s.category !== s.from ? <><span>{CAT_LABEL[s.from]}</span><ArrowRight size={11} className="text-neutral-400" /><span className="inline-flex items-center gap-1.5 font-medium text-neutral-900"><CatDot c={s.category} />{CAT_LABEL[s.category]}</span></>
                    : <span className="inline-flex items-center gap-1.5"><CatDot c={s.category} />{s.confirm ? `Stays in ${CAT_LABEL[s.category]}` : CAT_LABEL[s.category]}</span>}
                  {s.nature !== s.from_nature && <span className="font-medium text-neutral-900">Expense type: {s.nature ? NATURE_LABEL[s.nature] : 'none'}</span>}
                </span>
                {s.reason && <span className="mt-0.5 block text-neutral-600">{s.reason}</span>}
              </span>
              <span className={`shrink-0 tabular-nums ${(amount.get(s.code) ?? 0) < 0 ? 'text-red-700' : 'text-neutral-900'}`}>{Math.abs(amount.get(s.code) ?? 0) < 0.5 ? '–' : Math.round(amount.get(s.code)!).toLocaleString('id-ID')}</span></label></li>
          ))}
        </ul>
      )}
    </Modal>
  );
}

// ── Kategori per akun ────────────────────────────────────────────────

function AccountsCard({ d, clientId, locked, onSaved }: { d: Psak118; clientId: string; locked: boolean; onSaved: () => Promise<unknown> }) {
  const used = useMemo(() => d.accounts.filter(inUse), [d]);
  const todo = used.filter(a => a.review).length;
  const moved = used.filter(isMoved).length;
  const [picked, setShow] = useState<Show | null>(null);
  const show: Show = picked ?? (todo ? 'review' : 'used');
  const [cari, setCari] = useState('');
  const [draft, setDraft] = useState<Draft>({});
  const [busy, setBusy] = useState(false);
  const q = cari.trim().toLowerCase();
  const rows = d.accounts.filter(a => (q ? `${kodeAkun(a.code)} ${a.name}`.toLowerCase().includes(q)
    : show === 'all' ? true : !inUse(a) ? false : show === 'review' ? a.review : show === 'moved' ? isMoved(a) : true) || !!draft[a.code]);
  const set = (a: PsakAccount, p: Partial<Draft[string]>) => setDraft(x => ({ ...x, [a.code]: { ...x[a.code], ...p } }));
  const n = Object.keys(draft).length;
  const save = async () => {
    setBusy(true);
    try {
      const by = new Map(d.accounts.map(a => [a.code, a]));
      await savePsakAccounts(clientId, Object.entries(draft).map(([code, v]) => {
        const a = by.get(code)!, same = v.category === undefined;
        return {
          code, category: v.category ?? (a.chosen ? a.category : null), nature: v.nature !== undefined ? v.nature ?? 'none' : a.nature !== a.rule_nature ? a.nature ?? 'none' : null,
          report_name: v.report_name !== undefined ? v.report_name.trim() || null : a.report_name, source: same && a.source === 'ai' ? 'ai' as const : 'user' as const, reason: same && a.chosen ? a.reason : null,
        };
      }));
      await onSaved(); setDraft({}); toast.success(`${n} account${n === 1 ? '' : 's'} saved`);
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  };
  const reset = async (a: PsakAccount) => { setBusy(true); try { await savePsakAccounts(clientId, [{ code: a.code, category: null, nature: null, report_name: null }]); await onSaved(); toast.success('Back to the built-in rule'); } catch (e) { toast.error((e as Error).message); } finally { setBusy(false); } };
  const sel = `${controlCls} !h-8 !px-2`;

  return (
    <Card bodyClass="pt-3" title="Category of each account" hint="Every income and expense account belongs to one category. Only exchange differences can be divided, because they follow what caused them."
      right={<>
        <Segmented value={show} onChange={setShow} options={[['review', `To check (${todo})`], ['moved', `Not everyday business (${moved})`], ['used', `In use (${used.length})`], ['all', 'All']] as const} />
        <label className="relative block w-48"><span className="sr-only">Find an account</span><Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-neutral-400" /><input value={cari} onChange={e => setCari(e.target.value)} placeholder="Find an account" className={`${controlCls} !pl-8`} /></label>
      </>}>
      {!rows.length ? <p className="px-5 pb-8 pt-5 text-center text-xs text-neutral-600">{q ? `No account matches “${cari}”.` : show === 'review' ? 'Every account has a clear category.' : 'No accounts to show.'}</p> : (
        <div className="max-h-[70vh] overflow-auto scrollbar-thin">
          <table className="w-full min-w-[1080px] border-separate border-spacing-0 text-xs">
            <thead className="sticky top-0 z-10"><tr className={thRowCls}>{['Account', 'This period', 'Category', 'Expense type', 'Name in the report', 'Why'].map((h, i) => <th key={h} className={`${thCls} bg-neutral-300 ${i === 1 ? '!text-right' : '!text-left'}`}>{h}</th>)}</tr></thead>
            <tbody>
              {rows.map(a => {
                const e = draft[a.code], changed = !!e, auto = !!a.parts && !e?.category;
                const cat = e?.category ?? a.category, nature = e?.nature !== undefined ? e.nature : a.nature;
                return (
                  <tr key={a.code} className={`${trCls} align-top ${changed ? '[&>td]:bg-emerald-50' : ''}`}>
                    <td className="px-3 py-2.5 text-neutral-900"><AccountName code={a.code} name={a.name} range={d.period} /><span className="mt-0.5 block text-[11px] text-neutral-500">{SECTION_LABEL[a.section] ?? a.section} in Profit &amp; Loss</span></td>
                    <Money v={a.amount} className="!py-2.5" />
                    <td className="w-44 px-3 py-2"><span className="flex items-center gap-2">{!auto && <CatDot c={cat} />}<select disabled={locked} aria-label={`Category of ${a.name}`} value={auto ? '' : cat} onChange={e => set(a, { category: e.target.value as Category })} className={sel}>{auto && <option value="">Divided by journal</option>}{d.categories.map(c => <option key={c.key} value={c.key}>{CAT_LABEL[c.key]}</option>)}</select></span>
                      {auto && <span className="mt-1.5 block space-y-0.5 text-[11px] text-neutral-600">{a.parts!.map(p => <span key={p.category} className="flex items-center gap-1.5"><CatDot c={p.category} />{CAT_LABEL[p.category]}<span className="ml-auto tabular-nums">{fmtAmount(p.amount)}</span></span>)}</span>}</td>
                    <td className="w-48 px-3 py-2">{COST.includes(a.section) ? <select disabled={locked} aria-label={`Expense type of ${a.name}`} value={nature ?? ''} onChange={e => set(a, { nature: (e.target.value || null) as Nature | null })} className={sel}><option value="">Other</option>{d.nature_options.map(c => <option key={c.key} value={c.key}>{NATURE_LABEL[c.key]}</option>)}</select> : <span className="leading-8 text-neutral-400">–</span>}</td>
                    <td className="w-52 px-3 py-2"><input disabled={locked} aria-label={`Name in the report of ${a.name}`} value={e?.report_name ?? a.report_name ?? ''} maxLength={120} placeholder="Built-in name" onChange={x => set(a, { report_name: x.target.value })} className={sel} /></td>
                    <td className="max-w-md px-3 py-2.5 text-neutral-600">
                      {a.review && !changed && <span className="mr-1.5 rounded bg-amber-100 px-1.5 text-[10px] font-semibold text-amber-900">Check</span>}{a.reason}{a.paragraph && <span className="text-neutral-500"> Par. {a.paragraph}.</span>}
                      <span className="mt-1 flex flex-wrap items-center gap-x-3 text-[11px]">
                        <span className="text-neutral-500">{a.source === 'rule' ? 'Built-in rule' : a.source === 'ai' ? 'Accepted from AI' : 'Set by your team'}</span>
                        {!locked && a.review && !changed && <button type="button" onClick={() => set(a, { category: a.category })} className="inline-flex items-center gap-1 font-semibold text-primary hover:underline"><Check size={12} /> This is right</button>}
                        {!locked && changed && <button type="button" onClick={() => setDraft(({ [a.code]: _, ...x }) => x)} className="font-semibold text-neutral-700 hover:underline">Undo</button>}
                        {!locked && !changed && a.source !== 'rule' && <button type="button" disabled={busy} onClick={() => reset(a)} className="font-semibold text-neutral-700 hover:underline">Use the built-in rule</button>}
                      </span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {n > 0 && (
        <div className="sticky bottom-0 z-20 flex items-center justify-between gap-3 rounded-b-xl border-t border-neutral-300 bg-white px-5 py-3 text-xs">
          <span className="font-semibold text-neutral-900">{n} account{n === 1 ? '' : 's'} changed, not saved yet</span>
          <span className="flex gap-2"><button type="button" onClick={() => setDraft({})} disabled={busy} className={btnGhost}>Discard</button><button type="button" onClick={save} disabled={busy} className={btnPrimary}>{busy && <Loader2 size={14} className="animate-spin" />} Save changes</button></span>
        </div>
      )}
    </Card>
  );
}

// ── Akun campuran, panduan, riwayat ──────────────────────────────────

function MixedCard({ d }: { d: Psak118 }) {
  return (
    <Card title="Accounts with mixed contents" hint="The journal descriptions suggest that part of these accounts belongs in another category. Move that part to its own account with a journal entry.">
      <ul className="divide-y divide-neutral-200 text-xs">
        {d.mixed.map(m => (
          <li key={`${m.code}-${m.kind}`} className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 py-2.5">
            <span className="min-w-0 text-neutral-900"><AccountName code={m.code} name={m.name} range={d.period} />
              <span className="mt-0.5 block text-neutral-600">{m.count} journal line{m.count === 1 ? '' : 's'} about {m.kind === 'interest' ? 'interest' : 'bank charges'}, in an account that is {CAT_LABEL[m.category].toLowerCase()}. For example “{m.sample}”.</span></span>
            <span className="shrink-0 font-semibold tabular-nums text-neutral-900">{fmtAmount(m.amount)}</span>
          </li>
        ))}
      </ul>
    </Card>
  );
}

const GUIDE: { c: Category; what: string; eg: string; par: string }[] = [
  { c: 'operating', what: 'The business itself, and everything that fits nowhere else.', eg: 'Sales, wages, rent, depreciation, bank charges, fines, sale of a used machine, final tax', par: '52' },
  { c: 'investing', what: 'Money that earns something on its own.', eg: 'Interest on bank balances, dividends, gains on shares, rent from investment property', par: '53–54' },
  { c: 'financing', what: 'The cost of borrowing.', eg: 'Loan interest and provision, interest on leases, margin on Islamic financing', par: '59–61' },
  { c: 'income_tax', what: 'Tax charged on the profit.', eg: 'Corporate income tax and deferred tax. Not PPh 21, PPh final or VAT', par: '67' },
  { c: 'discontinued', what: 'A part of the business that has been closed or sold.', eg: 'The result of an outlet chain that was sold', par: '68' },
];

function GuideCard() {
  return (
    <Card title="How the categories work" hint="Each one is a part of the profit or loss statement.">
      <ul className="divide-y divide-neutral-200 text-xs">
        {GUIDE.map(g => (
          <li key={g.c} className="grid gap-x-4 gap-y-0.5 py-2.5 sm:grid-cols-[7.5rem_minmax(0,1fr)]">
            <span className="inline-flex items-center gap-2 self-start font-semibold text-neutral-900"><CatDot c={g.c} />{CAT_LABEL[g.c]}</span>
            <span className="text-neutral-800">{g.what}<span className="mt-0.5 block text-neutral-600">{g.eg}. <span className="text-neutral-500">Par. {g.par}.</span></span></span>
          </li>
        ))}
      </ul>
      <p className="mt-1 border-t border-neutral-200 pt-3 text-xs text-neutral-600">An exchange difference follows what caused it: a loan is financing, a bank balance is investing, sales and purchases are operating. The app reads this from each journal.</p>
    </Card>
  );
}

const PROFILE_LABEL: Record<string, string> = { framework: 'accounting standard', invest_financial: 'investing money', invest_property: 'renting out property', customer_financing: 'lending to customers', financing_policy: 'borrowing costs', presentation: 'layout of expenses' };

function describe(h: HistoryItem): string {
  if (h.what === 'settings') {
    if ('measures' in h.after) return 'Changed the management measures';
    const a = (h.before.profile ?? {}) as Record<string, unknown>, b = (h.after.profile ?? {}) as Record<string, unknown>;
    const diff = Object.keys(PROFILE_LABEL).filter(k => (a[k] ?? null) !== (b[k] ?? null) && !(a[k] === undefined && (b[k] === false || b[k] === 'related' || b[k] === 'function')));
    return `Answered the company questions${diff.length ? `: ${diff.map(k => PROFILE_LABEL[k]).join(', ')}` : ''}`;
  }
  if (!Object.keys(h.after).length) return 'Back to the built-in rule';
  const parts = [
    (h.after.category ?? null) !== (h.before.category ?? null) && (h.after.category ? `category ${CAT_LABEL[h.after.category]}` : 'category by the built-in rule'),
    (h.after.nature ?? null) !== (h.before.nature ?? null) && h.after.nature && `expense type ${h.after.nature === 'none' ? 'other' : NATURE_LABEL[h.after.nature]}`,
    (h.after.report_name ?? null) !== (h.before.report_name ?? null) && (h.after.report_name ? `name “${h.after.report_name}”` : 'built-in name'),
  ].filter(Boolean).join(', ');
  return `${h.after.source === 'ai' ? 'Accepted from AI' : 'Set'}: ${parts || 'confirmed'}`;
}

function HistoryCard({ d, clientId }: { d: Psak118; clientId: string }) {
  const [open, setOpen] = useState(false);
  const q = useQuery({ queryKey: ['fs', 'psak118', clientId, 'history'], queryFn: ({ signal }) => fetchPsakHistory(clientId, signal), enabled: open && d.settings.ready });
  const name = useMemo(() => new Map(d.accounts.map(a => [a.code, a.name])), [d]);
  const items = q.data?.items ?? [];
  return (
    <Card title="Changes to the rules" hint={d.settings.updated_at || d.accounts.some(a => a.source !== 'rule') ? 'Who changed what, newest first.' : 'Nothing has been changed yet. The built-in rules are used.'}
      right={<button type="button" onClick={() => setOpen(!open)} aria-expanded={open} className={btnGhost}><ChevronDown size={13} className={open ? 'rotate-180' : ''} /> {open ? 'Hide' : 'Show'}</button>}>
      {!open ? null : q.isLoading ? <p className="py-2 text-xs text-neutral-600">Loading…</p> : q.error ? <p className="py-2 text-xs text-red-700">{(q.error as Error).message}</p> : !items.length ? <p className="py-2 text-xs text-neutral-600">No changes recorded.</p> : (
        <ul className="max-h-80 divide-y divide-neutral-200 overflow-y-auto text-xs scrollbar-thin">
          {items.map((h, i) => (
            <li key={i} className="py-2.5"><p className="text-neutral-900">{h.code && <span className="font-semibold">{kodeAkun(h.code)} {name.get(h.code) ?? ''}. </span>}{describe(h)}</p>
              <p className="mt-0.5 text-[11px] text-neutral-500">{h.by || 'Unknown user'}, {new Date(h.at).toLocaleString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })}</p></li>
          ))}
        </ul>
      )}
    </Card>
  );
}
