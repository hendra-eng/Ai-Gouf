'use client';

import React, { useMemo, useState } from 'react';
import { ArrowRight, Copy, Loader2, NotebookText, Pencil, Plus, Search, Trash2 } from 'lucide-react';
import { toast } from 'sonner';
import { Modal } from '@/components/shared/moduleUi';
import { createNote } from '@/lib/fsStore';
import { kodeAkun } from '@/lib/accountCode';
import { L, savePsakSettings, type Lang, type Measure, type MeasureBase, type MeasureInput, type Psak118 } from '@/lib/psak118Store';
import { fmtAmount, fmtDate } from '../fsFormat';
import { thCls, thRowCls, trCls } from '../bs/BsMono';
import { Card } from '../ui/kit';
import { btnGhost, btnPrimary, controlCls, fieldLabelCls } from '../ui/tokens';
import { BASE_LABEL, CAT_LABEL, CatDot, Money, tx } from './psakUi';

// Catatan yang diminta PSAK 118: rekonsiliasi dengan penyajian lama (par. C3), beban menurut sifat (par. 83), ukuran kinerja tetapan manajemen (par. 122), dan teks kebijakan.

export default function NotesView({ d, lang, clientId, onSaved }: { d: Psak118; lang: Lang; clientId: string; onSaved: () => Promise<unknown> }) {
  const [edit, setEdit] = useState<MeasureInput | null>(null);
  const cmp = d.has_compare, n = d.natures;
  const save = async (list: MeasureInput[], pesan: string) => { await savePsakSettings(clientId, { measures: list }); await onSaved(); toast.success(pesan); };
  const remove = async (id: string) => { try { await save(d.settings.measures.filter(m => m.id !== id), 'Measure removed'); } catch (e) { toast.error((e as Error).message); } };

  return (
    <div className="space-y-4">
      <Card bodyClass="pt-3" title={tx('nature', lang)} hint={d.settings.profile.presentation === 'nature' ? 'This company shows its expenses by type of cost, so this note is not required. It is shown to compare.' : 'When expenses are shown by function, the notes must show how much of these five is inside each line.'}>
        <div className="overflow-x-auto scrollbar-thin">
          <table className="w-full border-separate border-spacing-0 text-xs">
            <thead><tr className={thRowCls}><th className={`${thCls} !text-left`}>{tx('description', lang)}</th>{n.columns.map(c => <th key={c.key} className={`${thCls} !text-right`}>{L(c, lang)}</th>)}<th className={`${thCls} !text-right`}>{tx('total', lang)}</th></tr></thead>
            <tbody>
              {n.rows.map(r => (
                <React.Fragment key={r.key}><tr className={trCls} title={r.accounts.map(a => `${kodeAkun(a.code)} ${a.name}: ${fmtAmount(a.amount)}`).join('\n')}>
                  <td className="px-3 py-2 text-neutral-900">{L(r, lang)}</td>{n.columns.map(c => <Money key={c.key} v={r.columns[c.key] ?? 0} />)}<Money v={r.amount} bold />
                </tr>
                {cmp && <tr className={trCls}><td className="py-1.5 pl-[30px] pr-3 text-neutral-500">{tx('lastYear', lang)}</td>{n.columns.map(c => <Money key={c.key} v={r.compare_columns[c.key] ?? 0} className="!py-1.5" />)}<Money v={r.compare} className="!py-1.5" /></tr>}</React.Fragment>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <Transition d={d} lang={lang} />

      <Card title={tx('measures', lang)} hint="Only needed when the company tells the public its own version of profit, such as “adjusted profit”. Every such figure must be reconciled here."
        right={d.can_edit && <button type="button" className={btnPrimary} onClick={() => setEdit({ id: `m${Date.now()}`, name: '', reason: '', base: 'operating_profit', adjustments: [{ label: '', codes: [], tax_rate: 0 }] })}><Plus size={14} /> Add measure</button>}>
        {!d.measures.length ? <p className="py-3 text-xs text-neutral-600">No measures yet. If the company does not publish one, leave this empty.</p> : (
          <div className="grid gap-4 xl:grid-cols-2">{d.measures.map(m => <MeasureCard key={m.id} m={m} lang={lang} cmp={cmp} canEdit={d.can_edit} onEdit={() => setEdit(d.settings.measures.find(x => x.id === m.id)!)} onRemove={() => remove(m.id)} />)}</div>
        )}
      </Card>

      <PolicyText d={d} lang={lang} clientId={clientId} />
      {edit && <MeasureEditor d={d} value={edit} onClose={() => setEdit(null)} onSave={async v => { await save([...d.settings.measures.filter(m => m.id !== v.id), v], 'Measure saved'); setEdit(null); }} />}
    </div>
  );
}

/** Baris lama di Profit & Loss dan baris barunya di PSAK 118 (par. C3). Wajib untuk tahun pembanding di laporan pertama. */
function Transition({ d, lang }: { d: Psak118; lang: Lang }) {
  const t = d.transition, sum = t.rows.reduce((a, r) => a + r.amount, 0), p = t.period === 'compare' ? d.compare_period : d.period;
  const [all, setAll] = useState(false);
  const rows = all ? t.rows : t.rows.filter(r => r.to.length > 1 || r.to[0].moved || r.to[0].label !== r.label);
  return (
    <Card bodyClass="pt-3" title={tx('transition', lang)} right={rows.length < t.rows.length || all ? <button type="button" onClick={() => setAll(!all)} className={btnGhost}>{all ? 'Only what changed' : 'Show every line'}</button> : undefined}
      hint={`${fmtDate(p.start)} – ${fmtDate(p.end)}. ${t.period === 'compare' ? 'The first PSAK 118 report must show this for last year, line by line.' : 'The first PSAK 118 report must show this for last year. There are no figures for last year yet, so this period is used.'}`}>
      <div className="overflow-x-auto scrollbar-thin">
        <table className="w-full min-w-[720px] border-separate border-spacing-0 text-xs">
          <thead><tr className={thRowCls}>{['Line on the Profit & Loss page', 'Amount', 'Line under PSAK 118', 'Amount'].map((h, i) => <th key={i} className={`${thCls} ${i % 2 ? '!text-right' : '!text-left'}`}>{h}</th>)}</tr></thead>
          <tbody>
            {!rows.length && <tr className={trCls}><td colSpan={4} className="px-3 py-3 text-neutral-600">No line changed.</td></tr>}
            {rows.map(r => r.to.map((x, i) => (
              <tr key={`${r.section}-${r.label}-${x.category}-${x.label}`} className={`${trCls} align-top`} title={x.accounts.map(a => `${kodeAkun(a.code)} ${a.name}: ${fmtAmount(a.amount)}`).join('\n')}>
                <td className="px-3 py-2 text-neutral-900">{i === 0 && <>{L(r, lang)}<span className="block text-[11px] text-neutral-500">{lang === 'id' ? r.section_label_id : r.section_label}</span></>}</td>
                {i === 0 ? <Money v={r.amount} /> : <td />}
                <td className="px-3 py-2 text-neutral-900"><span className="flex items-start gap-2">{x.moved ? <ArrowRight size={12} className="mt-0.5 shrink-0 text-neutral-500" /> : <span className="w-3 shrink-0" />}<span>{L(x, lang)}<span className="mt-0.5 flex items-center gap-1.5 text-[11px] text-neutral-500"><CatDot c={x.category} />{CAT_LABEL[x.category]}</span></span></span></td>
                <Money v={x.amount} bold={x.moved} />
              </tr>
            )))}
            <tr className="font-semibold text-neutral-900"><td className="border-y border-neutral-400 bg-neutral-200 px-3 py-2.5">{BASE_LABEL.profit[lang]}</td><Money v={sum} bold className="border-y border-neutral-400 bg-neutral-200" /><td className="border-y border-neutral-400 bg-neutral-200 px-3 py-2.5">{BASE_LABEL.profit[lang]}</td><Money v={sum} bold className="border-y border-neutral-400 bg-neutral-200" /></tr>
          </tbody>
        </table>
      </div>
    </Card>
  );
}

function MeasureCard({ m, lang, cmp, canEdit, onEdit, onRemove }: { m: Measure; lang: Lang; cmp: boolean; canEdit: boolean; onEdit: () => void; onRemove: () => void }) {
  const row = (label: React.ReactNode, a: number, b: number | null, bold = false) => <tr className={trCls}><td className={`px-0 py-2 pr-3 text-neutral-900 ${bold ? 'font-semibold' : ''}`}>{label}</td><Money v={a} bold={bold} />{cmp && <Money v={b} bold={bold} />}</tr>;
  return (
    <div className="min-w-0 rounded-lg border border-neutral-300 p-4">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0"><p className="text-sm font-semibold text-neutral-900">{m.name}</p>{m.reason && <p className="mt-0.5 text-xs text-neutral-600">{m.reason}</p>}</div>
        {canEdit && <div className="flex shrink-0 gap-1 print:hidden"><button type="button" onClick={onEdit} aria-label={`Edit ${m.name}`} className={`${btnGhost} !h-8 w-8 !px-0`}><Pencil size={13} /></button><button type="button" onClick={onRemove} aria-label={`Remove ${m.name}`} className={`${btnGhost} !h-8 w-8 !px-0`}><Trash2 size={13} /></button></div>}
      </div>
      <table className="mt-3 w-full border-separate border-spacing-0 text-xs"><tbody>
        {row(BASE_LABEL[m.base][lang], m.base_amount, m.base_compare)}
        {m.adjustments.map((a, i) => <React.Fragment key={i}>{row(a.label, a.amount, a.compare)}{a.tax_rate > 0 && row(<span className="pl-4 text-neutral-600">{lang === 'id' ? 'Dampak pajak' : 'Tax effect'} ({a.tax_rate}%){!m.after_tax && ` ${lang === 'id' ? '(hanya diungkapkan)' : '(disclosed only)'}`}</span>, a.tax_effect, a.compare_tax_effect)}</React.Fragment>)}
        {row(m.name, m.amount, m.compare, true)}
      </tbody></table>
    </div>
  );
}

function MeasureEditor({ d, value, onClose, onSave }: { d: Psak118; value: MeasureInput; onClose: () => void; onSave: (v: MeasureInput) => Promise<void> }) {
  const [v, setV] = useState(value);
  const [busy, setBusy] = useState(false);
  const [cari, setCari] = useState('');
  const [aktif, setAktif] = useState(0);
  const adj = v.adjustments[Math.min(aktif, v.adjustments.length - 1)];
  const setAdj = (i: number, p: Partial<MeasureInput['adjustments'][number]>) => setV(x => ({ ...x, adjustments: x.adjustments.map((a, k) => (k === i ? { ...a, ...p } : a)) }));
  const used = new Set(v.adjustments.flatMap(a => a.codes));
  const list = useMemo(() => d.accounts.filter(a => Math.abs(a.amount) >= 0.005 || Math.abs(a.compare ?? 0) >= 0.005 || used.has(a.code)), [d]); // eslint-disable-line react-hooks/exhaustive-deps
  const q = cari.trim().toLowerCase();
  const ok = v.name.trim() && v.adjustments.every(a => a.label.trim() && a.codes.length);
  const submit = async () => { setBusy(true); try { await onSave({ ...v, name: v.name.trim(), adjustments: v.adjustments.map(a => ({ ...a, label: a.label.trim() })) }); } catch (e) { toast.error((e as Error).message); setBusy(false); } };
  return (
    <Modal open onClose={onClose} width="max-w-2xl" title={value.name ? 'Edit measure' : 'Add measure'} subtitle="Start from a figure in the statement, then leave out the accounts that management does not count."
      footer={<><button type="button" onClick={onClose} className={btnGhost}>Cancel</button><button type="button" onClick={submit} disabled={!ok || busy} className={btnPrimary}>{busy && <Loader2 size={14} className="animate-spin" />} Save measure</button></>}>
      <div className="grid gap-3 sm:grid-cols-2">
        <label><span className={fieldLabelCls}>Name</span><input autoFocus value={v.name} maxLength={120} onChange={e => setV({ ...v, name: e.target.value })} placeholder="Adjusted operating profit" className={controlCls} /></label>
        <label><span className={fieldLabelCls}>Start from</span><select value={v.base} onChange={e => setV({ ...v, base: e.target.value as MeasureBase })} className={controlCls}>{Object.entries(BASE_LABEL).map(([k, x]) => <option key={k} value={k}>{x.en}</option>)}</select></label>
      </div>
      <label className="block"><span className={fieldLabelCls}>Why management uses it</span><input value={v.reason} maxLength={1000} onChange={e => setV({ ...v, reason: e.target.value })} placeholder="Shows the result without costs that will not happen again" className={controlCls} /></label>
      <p className={fieldLabelCls}>Left out</p>
      {v.adjustments.map((a, i) => (
        <div key={i} className={`rounded-lg border p-3 ${i === aktif ? 'border-primary' : 'border-neutral-300'}`} onFocus={() => setAktif(i)}>
          <div className="flex flex-wrap items-end gap-2">
            <label className="min-w-40 flex-1"><span className={fieldLabelCls}>What it is</span><input value={a.label} maxLength={120} onChange={e => setAdj(i, { label: e.target.value })} placeholder="Restructuring costs" className={controlCls} /></label>
            <label className="w-24"><span className={fieldLabelCls}>Tax rate %</span><input type="number" min={0} max={100} value={a.tax_rate} onChange={e => setAdj(i, { tax_rate: Math.min(100, Math.max(0, Number(e.target.value) || 0)) })} className={controlCls} /></label>
            {v.adjustments.length > 1 && <button type="button" onClick={() => { setV({ ...v, adjustments: v.adjustments.filter((_, k) => k !== i) }); setAktif(0); }} aria-label="Remove" className={`${btnGhost} w-9 !px-0`}><Trash2 size={13} /></button>}
          </div>
          <button type="button" onClick={() => setAktif(i)} className="mt-2 text-left text-xs text-neutral-600">{a.codes.length ? a.codes.map(c => list.find(x => x.code === c)?.name ?? c).join(', ') : 'Choose its accounts below'}</button>
        </div>
      ))}
      <button type="button" className={btnGhost} onClick={() => { setV({ ...v, adjustments: [...v.adjustments, { label: '', codes: [], tax_rate: 0 }] }); setAktif(v.adjustments.length); }}><Plus size={13} /> Another item</button>
      <div>
        <p className={fieldLabelCls}>Accounts in “{adj.label || 'this item'}”</p>
        <label className="relative block"><Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-neutral-400" /><input value={cari} onChange={e => setCari(e.target.value)} placeholder="Find an account" className={`${controlCls} !pl-8`} /></label>
        <ul className="mt-2 max-h-52 overflow-y-auto rounded-lg border border-neutral-300 scrollbar-thin">
          {list.filter(a => !q || `${kodeAkun(a.code)} ${a.name}`.toLowerCase().includes(q)).map(a => {
            const on = adj.codes.includes(a.code), taken = !on && used.has(a.code);
            return (
              <li key={a.code}><label className={`flex items-center gap-2.5 px-3 py-1.5 text-xs ${taken ? 'text-neutral-400' : 'cursor-pointer text-neutral-900 hover:bg-neutral-100'}`}>
                <input type="checkbox" checked={on} disabled={taken} className="accent-primary" onChange={() => setAdj(v.adjustments.indexOf(adj), { codes: on ? adj.codes.filter(c => c !== a.code) : [...adj.codes, a.code], ...(!on && !adj.label ? { label: a.name } : {}) })} />
                <span className="text-neutral-500">{kodeAkun(a.code)}</span><span className="min-w-0 flex-1 truncate">{a.name}</span><span className="tabular-nums">{fmtAmount(a.amount)}</span>
              </label></li>
            );
          })}
        </ul>
      </div>
    </Modal>
  );
}

// ── Teks kebijakan untuk CALK ────────────────────────────────────────

function policyText(d: Psak118, lang: Lang): string {
  const p = d.settings.profile, name = d.client.company_name ?? (lang === 'id' ? 'Entitas' : 'The entity');
  const main = [p.invest_financial && (lang === 'id' ? 'berinvestasi pada aset keuangan' : 'investing in financial assets'), p.invest_property && (lang === 'id' ? 'menyewakan properti investasi' : 'renting out investment property'), p.customer_financing && (lang === 'id' ? 'memberikan pendanaan kepada pelanggan' : 'providing financing to customers')].filter(Boolean) as string[];
  const { old, new: now, moved } = d.bridge, rp = (v: number) => `Rp ${fmtAmount(v)}`, range = `${fmtDate(d.period.start)} – ${fmtDate(d.period.end)}`;
  const early = d.period.end < '2027-01-01' || d.period.start < '2027-01-01';
  if (lang === 'id') return [
    `${name} menyajikan laporan keuangan sesuai PSAK 118: Penyajian dan Pengungkapan dalam Laporan Keuangan, yang menggantikan PSAK 201 dan berlaku efektif untuk periode tahun buku yang dimulai pada atau setelah 1 Januari 2027.${early ? ' Angka untuk periode sebelum tanggal tersebut disusun kembali dengan dasar yang sama sebagai informasi komparatif.' : ''}`,
    'Penghasilan dan beban diklasifikasikan ke dalam kategori operasi, investasi, pendanaan, pajak penghasilan, dan operasi yang dihentikan. Kategori operasi mencakup seluruh penghasilan dan beban yang tidak termasuk dalam kategori lain.',
    main.length ? `Aktivitas bisnis utama entitas mencakup ${main.join(' dan ')}. Penghasilan dan beban terkait disajikan dalam kategori operasi.${p.customer_financing ? (p.financing_policy === 'all' ? ' Entitas memilih menyajikan seluruh beban atas liabilitas pendanaan dalam kategori operasi.' : ' Hanya beban atas pinjaman yang terkait dengan pendanaan kepada pelanggan yang disajikan dalam kategori operasi.') : ''}`
      : 'Entitas tidak memiliki aktivitas bisnis utama berupa investasi pada aset atau pemberian pendanaan kepada pelanggan.',
    'Penghasilan bunga dari kas dan setara kas disajikan dalam kategori investasi, sedangkan beban bunga atas pinjaman dan liabilitas sewa disajikan dalam kategori pendanaan, kecuali dinyatakan lain di atas. Selisih kurs mengikuti kategori pos yang menimbulkannya.',
    p.presentation === 'nature' ? 'Beban operasi disajikan menurut sifatnya.' : 'Beban operasi disajikan menurut fungsinya. Jumlah penyusutan, amortisasi, imbalan kerja, rugi penurunan nilai, dan penurunan nilai persediaan diungkapkan dalam catatan.',
    'Arus kas dari aktivitas operasi disajikan dengan metode tidak langsung yang dimulai dari laba (rugi) operasi.',
    moved.length ? `Untuk periode ${range}, laba (rugi) operasi menurut PSAK 118 adalah ${rp(now)}, dibandingkan ${rp(old)} menurut penyajian sebelumnya. Laba (rugi) periode tidak berubah.` : '',
  ].filter(Boolean).join('\n\n');
  return [
    `${name} presents its financial statements in accordance with PSAK 118: Presentation and Disclosure in Financial Statements, which replaces PSAK 201 and is effective for annual periods beginning on or after 1 January 2027.${early ? ' Figures for earlier periods have been restated on the same basis as comparative information.' : ''}`,
    'Income and expenses are classified as operating, investing, financing, income taxes or discontinued operations. Operating covers all income and expenses that do not belong in another category.',
    main.length ? `The main business activities of the entity include ${main.join(' and ')}. The related income and expenses are presented in operating.${p.customer_financing ? (p.financing_policy === 'all' ? ' The entity chose to present the cost of all its financing liabilities in operating.' : ' Only the cost of borrowings related to financing customers is presented in operating.') : ''}`
      : 'Investing in assets and providing financing to customers are not main business activities of the entity.',
    'Interest income on cash and cash equivalents is presented in investing. Interest expense on borrowings and lease liabilities is presented in financing, unless stated otherwise above. Exchange differences follow the item that gave rise to them.',
    p.presentation === 'nature' ? 'Operating expenses are presented by nature.' : 'Operating expenses are presented by function. Depreciation, amortisation, employee benefits, impairment losses and write-downs of inventories are disclosed in the notes.',
    'Cash flows from operating activities are presented using the indirect method, starting from operating profit or loss.',
    moved.length ? `For the period ${range}, operating profit or loss under PSAK 118 is ${rp(now)}, compared with ${rp(old)} in the previous presentation. Profit or loss for the period is unchanged.` : '',
  ].filter(Boolean).join('\n\n');
}

function PolicyText({ d, lang, clientId }: { d: Psak118; lang: Lang; clientId: string }) {
  const [busy, setBusy] = useState(false);
  const text = useMemo(() => policyText(d, lang), [d, lang]);
  // Teks ini menyatakan perusahaan menerapkan PSAK 118, jadi hanya untuk pemakai SAK Indonesia.
  const applies = d.settings.profile.framework === 'sak_indonesia';
  const copy = async () => { try { await navigator.clipboard.writeText(text); toast.success('Text copied'); } catch { toast.error('The browser did not allow copying. Select the text and copy it by hand.'); } };
  const add = async () => {
    setBusy(true);
    try { await createNote(clientId, { title: lang === 'id' ? 'Penerapan PSAK 118' : 'Application of PSAK 118', statement: 'GENERAL', note_type: 'policy', narrative: text }); toast.success('Added to Notes (CALK)'); }
    catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <Card title={lang === 'id' ? 'Teks untuk catatan atas laporan keuangan' : 'Text for the notes to the financial statements'} hint="A draft based on the rules you chose. Have your accountant read it before it is used."
      right={<><button type="button" onClick={copy} className={btnGhost}><Copy size={14} /> Copy</button>{d.can_edit && <button type="button" onClick={add} disabled={busy || !applies} className={btnPrimary}>{busy ? <Loader2 size={14} className="animate-spin" /> : <NotebookText size={14} />} Add to Notes (CALK)</button>}</>}>
      {!applies && <p className="mb-3 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs font-medium text-amber-900">{d.settings.profile.framework ? 'This company does not use SAK Indonesia, so this text does not belong in its report. It is only an example.' : 'This text says the company applies PSAK 118. Choose the accounting standard under Rules first.'}</p>}
      <div className="max-w-[80ch] space-y-3 text-xs leading-relaxed text-neutral-800">{text.split('\n\n').map((p, i) => <p key={i}>{p}</p>)}</div>
    </Card>
  );
}
