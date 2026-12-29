'use client';

import React, { useCallback, useEffect, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertTriangle, BarChart3, CheckCircle2, ChevronRight, CircleDashed, Printer, Scale, TrendingUp, Wallet } from 'lucide-react';
import SimpleKpiCard, { kpiGridClass } from '@/components/shared/SimpleKpiCard';
import { useActiveClient } from '@/lib/activeClient';
import { useAuth } from '@/lib/auth';
import { useKodeAkun } from '@/lib/accountCode';
import { fetchPsak118, type Lang, type Pair, type Presentation, type Psak118, type PsakView } from '@/lib/psak118Store';
import DownloadMenu from '../DownloadMenu';
import FsShell, { ErrorBlock, LoadingBlock, NoClient } from '../FsShell';
import { Segmented, filterLabelCls } from '../bs/BsMono';
import { useBsPeriod } from '../bs/BsPeriodFilter';
import { fmtDate, fmtRp, todayIso } from '../fsFormat';
import { PeriodFilter } from '../ui/PeriodFilter';
import { Change, FsActions, StatementSummary, idr } from '../ui/kit';
import { btnIcon } from '../ui/tokens';
import StatementView from './StatementView';
import PositionView from './PositionView';
import CashView from './CashView';
import NotesView from './NotesView';
import RulesView from './RulesView';
import { psakCashReport, psakMonthsReport, psakNotesReport, psakPositionReport, psakStatementReport, psakTransitionReport } from './psakExport';

// PSAK 118 (adopsi IFRS 18), berlaku 1 Januari 2027: laporan yang sama dengan pengelompokan baru. Jurnal dan laba tidak berubah.
// Lima bagian: laba rugi, posisi keuangan, arus kas, catatan, dan aturan (AI + pilihan per akun).

const VIEWS = [['statement', 'Profit or loss'], ['position', 'Financial position'], ['cash', 'Cash flow'], ['notes', 'Notes'], ['rules', 'Rules']] as const;
const LANG_KEY = 'fs.psak118.lang';

export default function Psak118Client() {
  useKodeAkun(); // re-render saat peta kode akun (Source Account Code) dimuat
  const { activeClientId, hydrated } = useActiveClient();
  const { user } = useAuth();
  const qc = useQueryClient();
  const period = useBsPeriod(todayIso());
  const { from, to } = period;
  const [view, setView] = useState<PsakView>('statement');
  const [lang, setLang] = useState<Lang>('en');
  const [layout, setLayout] = useState<{ client: string | null; show: Presentation } | null>(null); // pilihan sementara; bawaannya dari Rules
  useEffect(() => { try { if (localStorage.getItem(LANG_KEY) === 'id') setLang('id'); } catch { /* storage diblokir */ } }, []);
  const chooseLang = (v: Lang) => { setLang(v); try { localStorage.setItem(LANG_KEY, v); } catch { /* storage diblokir */ } };
  const q = useQuery({
    queryKey: ['fs', 'psak118', activeClientId, from, to],
    queryFn: ({ signal }) => fetchPsak118(activeClientId!, from, to, signal),
    enabled: hydrated && !!activeClientId && period.valid,
    placeholderData: (prev, last) => (last?.queryKey[2] === activeClientId ? prev : undefined),
  });
  const refresh = useCallback(() => qc.invalidateQueries({ queryKey: ['fs', 'psak118', activeClientId] }), [qc, activeClientId]);
  const d = q.data ?? null;
  const show: Presentation = layout && layout.client === activeClientId ? layout.show : d?.settings.profile.presentation ?? 'function';
  const out = d ? { d, lang, show, printedBy: user?.nama || user?.username } : null;

  return (
    <FsShell title="PSAK 118" subtitle="The new layout of financial statements, in force from 1 January 2027." actions={<Segmented value={view} onChange={setView} options={VIEWS} />}>
      {!hydrated ? <LoadingBlock /> : !activeClientId ? <NoClient /> : (
        <>
          <PeriodFilter p={period} loading={q.isFetching}>
            <div className={filterLabelCls}>Report language<Segmented value={lang} onChange={chooseLang} options={[['en', 'English'], ['id', 'Bahasa Indonesia']] as const} /></div>
          </PeriodFilter>
          <FsActions>
            <button type="button" onClick={() => window.print()} className={btnIcon} title="Print" aria-label="Print"><Printer size={15} /></button>
            <DownloadMenu variant="mono" disabled={!d?.has_data || q.isFetching} build={() => psakStatementReport(out!)} sections={out ? [
              { title: 'Profit or loss', build: () => psakStatementReport(out) }, ...(d?.months ? [{ title: 'Profit or loss per month', build: () => psakMonthsReport(out) }] : []), { title: 'Financial position', build: () => psakPositionReport(out) }, { title: 'Cash flow', build: () => psakCashReport(out) }, { title: 'Notes', note: 'Expenses by nature and management measures', build: () => psakNotesReport(out) },
              { title: 'Reconciliation', note: 'Old lines and their new place', build: () => psakTransitionReport(out) },
            ] : undefined} />
          </FsActions>
          {q.error && <ErrorBlock message={(q.error as Error).message} />}
          {!d && q.isFetching && <LoadingBlock />}
          {d && (
            <div className={`space-y-4 motion-safe:transition-opacity ${q.isPlaceholderData ? 'opacity-60' : ''}`}>
              <Summary d={d} view={view} onView={setView} />
              {view !== 'rules' && <Kpis d={d} />}
              {view === 'statement' && <StatementView d={d} lang={lang} show={show} onShow={v => setLayout({ client: activeClientId, show: v })} onRules={() => setView('rules')} />}
              {view === 'position' && <PositionView d={d} lang={lang} />}
              {view === 'cash' && <CashView d={d} lang={lang} />}
              {view === 'notes' && <NotesView d={d} lang={lang} clientId={activeClientId} onSaved={refresh} />}
              {view === 'rules' && <RulesView key={activeClientId} d={d} clientId={activeClientId} onSaved={refresh} />}
            </div>
          )}
        </>
      )}
    </FsShell>
  );
}

function Summary({ d, view, onView }: { d: Psak118; view: PsakView; onView: (v: PsakView) => void }) {
  const op = d.statement.summary.operating_profit.amount, net = d.statement.summary.profit.amount;
  const left = d.checks.filter(c => c.status !== 'ok'), bad = left.some(c => c.status === 'error');
  const f = d.settings.profile.framework;
  return (
    <StatementSummary
      status={{ ok: !left.length, todo: !bad, label: !left.length ? 'Ready for PSAK 118' : bad ? 'Some figures do not agree' : `${left.length} thing${left.length === 1 ? '' : 's'} left to prepare` }}
      note={<>{fmtDate(d.period.start)} – {fmtDate(d.period.end)}, posted transactions only. {f === 'sak_ep' || f === 'sak_emkm' ? `This company uses ${f === 'sak_ep' ? 'SAK EP' : 'SAK EMKM'}, so PSAK 118 is not required for it.` : 'PSAK 118 changes how the report is grouped. It does not change the profit.'}</>}
      aside={
        <ul className="min-w-0 divide-y divide-white/10 text-xs">
          {(view === 'rules' ? d.checks : left).map(c => (
            <li key={c.key}>
              <button type="button" onClick={() => onView(c.view)} title={c.text} className="-mx-2 flex w-[calc(100%+1rem)] items-center gap-2.5 rounded-md px-2 py-1.5 text-left transition-colors hover:bg-white/10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white/60">
                {c.status === 'ok' ? <CheckCircle2 size={14} className="shrink-0 text-green-300" /> : c.status === 'error' ? <AlertTriangle size={14} className="shrink-0 text-red-300" /> : <CircleDashed size={14} className="shrink-0 text-amber-200" />}
                <span className="min-w-0 flex-1"><span className={c.status === 'ok' ? 'text-white/80' : 'font-medium text-white'}>{c.title}</span>{c.status !== 'ok' && view === 'rules' && <span className="block text-[11px] leading-snug text-white/65">{c.text}</span>}</span>
                <ChevronRight size={13} className="shrink-0 text-white/40" />
              </button>
            </li>
          ))}
          {view !== 'rules' && <li className="pt-2 text-[11px] text-white/65">{d.checks.length - left.length} of {d.checks.length} checks done</li>}
        </ul>
      }
    >
      {!d.has_data ? 'There is no income or expense in this period yet.' : <>The business itself {op < 0 ? 'lost' : 'earned'} {idr(Math.abs(op))} before investments, borrowing costs and tax. After them, the {net < 0 ? 'loss' : 'profit'} is {idr(Math.abs(net))}.</>}
    </StatementSummary>
  );
}

function Kpis({ d }: { d: Psak118 }) {
  const s = d.statement.summary;
  const card = (label: string, v: Pair, icon: React.ElementType, note: string) => (
    <SimpleKpiCard label={label} value={fmtRp(v.amount)} icon={icon} note={d.has_compare ? <Change cur={v.amount} prev={v.compare} suffix="vs last year" /> : note} />
  );
  return (
    <div className={kpiGridClass(4)}>
      {card('Operating profit', s.operating_profit, TrendingUp, 'From the business itself')}
      {card('Before financing and tax', s.profit_before_financing_tax, Scale, 'Plus the result of investments')}
      {card('Profit or loss', s.profit, Wallet, 'Same as the Profit & Loss page')}
      {card('Before depreciation', s.opdai, BarChart3, 'Operating profit without depreciation')}
    </div>
  );
}
