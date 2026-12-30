'use client';

import React, { useEffect, useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { useQuery } from '@tanstack/react-query';
import { AlertTriangle, CheckCircle2, ChevronDown, ChevronRight, CircleDashed, Clock, Database, ListTree, Printer, Search, TrendingUp, Wrench, X } from 'lucide-react';
import SimpleKpiCard, { kpiGridClass } from '@/components/shared/SimpleKpiCard';
import FsShell, { ErrorBlock, LoadingBlock, NoClient } from '@/app/financial-statements/components/fs/FsShell';
import DownloadMenu from '@/app/financial-statements/components/fs/DownloadMenu';
import { BsDropdown, Segmented, filterLabelCls, thCls, thRowCls, trCls } from '@/app/financial-statements/components/fs/bs/BsMono';
import { useBsPeriod } from '@/app/financial-statements/components/fs/bs/BsPeriodFilter';
import { PeriodFilter } from '@/app/financial-statements/components/fs/ui/PeriodFilter';
import { FsActions, StatementSummary } from '@/app/financial-statements/components/fs/ui/kit';
import { btnGhost, btnIcon, cardCls, controlCls, focusCls } from '@/app/financial-statements/components/fs/ui/tokens';
import { fmtAmount, fmtDate, fmtRp, glHref, todayIso } from '@/app/financial-statements/components/fs/fsFormat';
import { useTbCheck } from '@/app/financial-statements/components/fs/TbLink';
import { useActiveClient } from '@/lib/activeClient';
import { useActivePeriod } from '@/lib/activePeriod';
import { useAuth } from '@/lib/auth';
import { kodeAkun, useKodeAkun } from '@/lib/accountCode';
import { reportPeriodRange } from '@/lib/reportPeriodQuery';
import { PRIOR_LABEL, PROFIT_LABEL, accountValue, buildTrialBalanceReport, goesTo, groupLabel, groupTotal, hasAdj, hasMonthlyAdj, tbColumns, type TbCol, type TbDetail, type TbView } from '@/lib/trialBalanceExport';
import { fetchControlStatus, type ControlSummary } from '@/lib/controlStore';
import { fetchTrialBalance, type TbAccount, type TbCheck, type TbGoesTo, type TbInclude, type TbMonth, type TbStatusFilter, type TrialBalance } from '@/lib/trialBalanceStore';

// Trial Balance: semua saldo akun yang menjadi sumber laporan keuangan, sekaligus tempat memeriksa sebelum laporan dibuka.
//   Transaksi -> Post -> General Ledger -> Trial Balance -> Balance Sheet, P&L, Cash Flow, Changes in Equity
// Angka "Posted only" dibaca dari saldo per akun yang sama dengan laporan (backend tb_sumber.py).
// Tiga tampilan: Monthly (utama; seperti worksheet Excel, tiap bulan punya kolom debit, credit, saldo, dan penyesuaian sendiri),
// Summary (periode terpilih digabung), Adjustments (sebelum dan sesudah penyesuaian).

type View = TbView;
const VIEWS = [['monthly', 'Monthly'], ['summary', 'Summary'], ['adjustments', 'Adjustments']] as const;
const INCLUDE: { value: TbInclude; label: string }[] = [
  { value: 'non_zero', label: 'With a balance' }, { value: 'with_activity', label: 'With transactions' }, { value: 'all', label: 'All accounts' },
];
const STATUS: { value: TbStatusFilter; label: string }[] = [{ value: 'posted', label: 'Posted only' }, { value: 'all', label: 'Include not posted' }];
const STATEMENT_HREF: Record<string, string> = {
  balance_sheet: '/financial-statements/balance-sheet', profit_loss: '/financial-statements/profit-loss',
  cash_flow: '/financial-statements/cash-flow', changes_in_equity: '/financial-statements/changes-in-equity',
};
const NO_CODE = '(no code)';
const n = (v: number) => v.toLocaleString('id-ID');
/** Pengaruh penyesuaian: tandanya selalu tertulis, supaya jelas menambah atau mengurangi saldo. */
const fmtSigned = (v: number) => (v >= 0.5 ? `+${fmtAmount(v)}` : v <= -0.5 ? `−${fmtAmount(-v)}` : fmtAmount(0));
const cell = (c: TbCol, v: number) => (c.signed ? fmtSigned(v) : fmtAmount(v));
/** Rincian saat kursor diarahkan ke angka penyesuaian. */
const adjTitle = (m: TbMonth) => (Math.abs(m.adj_debit) >= 0.005 || Math.abs(m.adj_kredit) >= 0.005 ? `Adjustment debit ${fmtAmount(m.adj_debit)}, credit ${fmtAmount(m.adj_kredit)}` : undefined);
const plural = (v: number, s: string) => `${n(v)} ${s}${v === 1 ? '' : 's'}`;
const code = (c: string) => (c === NO_CODE ? c : kodeAkun(c));

export default function TrialBalanceClient() {
  useKodeAkun(); // re-render saat peta kode akun (Source Account Code) dimuat
  const { activeClientId, activeClientName, hydrated } = useActiveClient();
  const { user } = useAuth();
  const { setCustom } = useActivePeriod();
  const params = useSearchParams();
  const period = useBsPeriod(todayIso());
  const { from, to } = period;
  const [view, setView] = useState<View>('monthly');
  const [include, setInclude] = useState<TbInclude>('non_zero');
  const [status, setStatus] = useState<TbStatusFilter>('posted');
  const [search, setSearch] = useState('');

  // Tautan masuk: ?start=&end= atau ?year=&month= (halaman Reports), dan ?account= dari angka di laporan.
  const linkDone = useRef<string | null>(null);
  useEffect(() => {
    if (linkDone.current === params.toString()) return;
    linkDone.current = params.toString();
    const ok = (s: string | null): s is string => !!s && /^\d{4}-\d{2}-\d{2}$/.test(s);
    const s = params.get('start'), e = params.get('end'), y = Number(params.get('year')), m = Number(params.get('month'));
    if (ok(s) && ok(e) && s <= e) setCustom(s, e);
    else if (y >= 1900 && y <= 9999) { const r = reportPeriodRange(y, m >= 1 && m <= 12 ? m : 12); setCustom(r.start, r.end); }
    const v = params.get('view');
    if (v === 'adjustments' || v === 'summary') setView(v);
    const acc = params.get('account');
    if (acc) setSearch(acc);
  }, [params, setCustom]);

  const tbQuery = useQuery({
    queryKey: ['fs', 'trial-balance', activeClientId, from, to, include, status],
    queryFn: ({ signal }) => fetchTrialBalance({ managementClientId: activeClientId!, year: Number(to.slice(0, 4)), include, statusFilter: status, startDate: from, endDate: to }, signal),
    enabled: hydrated && !!activeClientId && period.valid,
    placeholderData: (prev, q) => (q?.queryKey[2] === activeClientId ? prev : undefined),
  });
  const check = useTbCheck(true);
  // AR, AP, Fixed Assets, dan Inventory dibandingkan dengan akunnya di sini, per tanggal akhir periode.
  const modules = useQuery({
    queryKey: ['fs', 'control-status', activeClientId, to],
    queryFn: ({ signal }) => fetchControlStatus(String(activeClientId), to, signal),
    enabled: hydrated && !!activeClientId && period.valid,
    placeholderData: (prev, q) => (q?.queryKey[2] === activeClientId ? prev : undefined),
  });
  const tb = tbQuery.data ?? null;
  const loading = tbQuery.isFetching;
  const company = activeClientName ?? '';
  const report = (v: View, full = false) => buildTrialBalanceReport(tb!, v, company, user?.nama || user?.username, code, full);
  const build = () => report(view);
  // Unduhan per bulan selalu lengkap dari Januari, apa pun tampilan dan tanggal mulai yang sedang dipilih.
  const months = tb?.periode.months ?? [];
  const byMonth = { title: 'Every month', note: `${months.length > 1 ? `${months[0]} to ${months[months.length - 1]}` : months[0] ?? ''} ${tb?.periode.year ?? ''}, then year to date`, build: () => report('monthly', true), pdfNote: 'balances only' };
  const thisView = { title: view === 'adjustments' ? 'Adjustments' : 'Summary', note: tb ? rangeLabel(tb) : undefined, build };
  const sections = view === 'monthly' ? [byMonth] : [thisView, byMonth];

  return (
    <FsShell title="Trial Balance" subtitle="Every account balance behind the financial statements." actions={<Segmented value={view} onChange={setView} options={VIEWS} />}>
      {!hydrated ? <LoadingBlock /> : !activeClientId ? <NoClient /> : (
        <>
          <PeriodFilter p={period} loading={loading}>
            <div className={filterLabelCls}>Accounts<BsDropdown value={include} onChange={v => setInclude(v as TbInclude)} options={INCLUDE} align="right" /></div>
            <div className={filterLabelCls}>Transactions<BsDropdown value={status} onChange={v => setStatus(v as TbStatusFilter)} options={STATUS} align="right" /></div>
          </PeriodFilter>
          <FsActions>
            <button type="button" onClick={() => window.print()} disabled={view === 'monthly'} className={`${btnIcon} disabled:cursor-not-allowed disabled:opacity-40`} title={view === 'monthly' ? 'Too wide for one page. Download the Excel file, which is already split into pages.' : 'Print'} aria-label="Print"><Printer size={15} /></button>
            <DownloadMenu variant="mono" disabled={!tb?.has_data || loading} build={build} sections={sections} />
          </FsActions>
          {!period.valid && <ErrorBlock message="The start date must be on or before the end date." />}
          {tbQuery.error && <ErrorBlock message={(tbQuery.error as Error).message} />}
          {!tb && loading && <LoadingBlock />}
          {tb && (
            <div className={`space-y-4 motion-safe:transition-opacity ${loading ? 'opacity-60' : ''}`}>
              <Summary tb={tb} check={check.data} modules={modules.data} to={to} checking={check.isFetching} failed={check.isError} />
              <Kpis tb={tb} check={check.data} to={to} />
              <Accounts key={activeClientId} tb={tb} view={view} search={search} setSearch={setSearch} />
              <Issues tb={tb} check={check.data} modules={modules.data} from={tb.periode.range_start} to={to} />
            </div>
          )}
        </>
      )}
    </FsShell>
  );
}

const rangeLabel = (tb: TrialBalance) => `${fmtDate(tb.periode.range_start)} – ${fmtDate(tb.periode.end_date)}`;

// ── Kesimpulan & pemeriksaan ─────────────────────────────────────────

const isBalanced = (tb: TrialBalance) => tb.balance_check.debit_equals_kredit && Math.abs(tb.range.debit - tb.range.kredit) < 1;

function Summary({ tb, check, modules, to, checking, failed }: { tb: TrialBalance; check?: TbCheck; modules?: ControlSummary[]; to: string; checking: boolean; failed: boolean }) {
  const working = tb.filter.status_filter === 'all';
  const count = tb.groups.reduce((s, g) => s + g.accounts.length, 0);
  const ok = isBalanced(tb);
  const diff = tb.balance_check.difference;
  return (
    <StatementSummary
      status={tb.has_data ? { ok, label: ok ? 'Balanced' : 'Not balanced' } : undefined}
      note={<>{rangeLabel(tb)}. {working ? 'Transactions that are not posted yet are included, so these figures differ from the financial statements.' : 'Only posted transactions are counted, the same as in the financial statements.'}</>}
      aside={working ? undefined : <Checks check={check} modules={modules} to={to} checking={checking} failed={failed} />}
    >
      {!tb.has_data ? 'There are no posted transactions up to this date.'
        : ok ? <>{plural(count, 'account')} in balance. Debits and credits in this period are both {fmtRp(tb.range.debit)}.</>
          : <>Debits and credits differ by {fmtRp(Math.abs(diff))}. Fix this before using the financial statements.</>}
    </StatementSummary>
  );
}

/** Jalur angka: General Ledger -> Trial Balance -> empat laporan, masing-masing dengan hasil pencocokan. */
const moduleHref = (m: ControlSummary, to: string) => (m.status === 'not_set' ? '/settings/control-accounts' : `${m.href}?as_of=${to}`);

function Checks({ check, modules, to, checking, failed }: { check?: TbCheck; modules?: ControlSummary[]; to: string; checking: boolean; failed: boolean }) {
  if (!check) return <p className="text-xs text-white/70">{failed ? 'The statements could not be compared just now. Reload the page to try again.' : checking ? 'Comparing the statements with these balances…' : null}</p>;
  const l = check.ledger;
  const items: { label: string; href: string; ok: boolean | null; text: string }[] = [
    { label: 'General Ledger', href: '/financial-statements/ledger', ok: l?.active ? !!l.matched : null, text: !l?.active ? 'Not checked' : l.matched ? 'Matches' : `${plural(l.different, 'balance')} differ` },
    ...check.statements.map(s => ({
      label: s.label, href: s.needs_mapping ? '/financial-statements/mapping' : STATEMENT_HREF[s.key], ok: s.needs_mapping || !check.has_data ? null : s.matched,
      text: !check.has_data ? 'No data' : s.needs_mapping ? 'Choose the cash accounts' : s.matched ? 'Matches' : `Differs by ${fmtRp(Math.abs(s.difference))}`,
    })),
    // Halaman yang memang tidak dipakai perusahaan (tanpa akun atau tanpa saldo) tidak perlu disebut.
    ...(modules ?? []).filter(m => m.status !== 'empty' && m.status !== 'not_set').map(m => ({
      label: m.label, href: moduleHref(m, to), ok: m.status === 'matched', text: m.status === 'matched' ? 'Matches' : m.status === 'no_details' ? 'No details yet' : `Differs by ${fmtRp(Math.abs(m.difference))}`,
    })),
  ];
  return (
    <div className="min-w-0">
      <p className="mb-1.5 text-xs font-medium text-white/70">Compared with this Trial Balance</p>
      <ul className="divide-y divide-white/10 text-xs">
        {items.map(i => (
          <li key={i.label}>
            <Link href={i.href} className="-mx-2 flex items-center gap-2.5 rounded-md px-2 py-1.5 transition-colors hover:bg-white/10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white/60">
              {i.ok === null ? <CircleDashed size={14} className="shrink-0 text-white/50" /> : i.ok ? <CheckCircle2 size={14} className="shrink-0 text-green-300" /> : <AlertTriangle size={14} className="shrink-0 text-red-300" />}
              <span className="font-medium text-white">{i.label}</span>
              <span className={`ml-auto text-right tabular-nums ${i.ok === false ? 'font-semibold text-red-200' : 'text-white/70'}`}>{i.text}</span>
              <ChevronRight size={13} className="shrink-0 text-white/40" />
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}

const unpostedHref = (to: string, module?: string) => `/transactions/workbench?${new URLSearchParams({ bucket: 'unposted', end: to, ...(module ? { module } : {}) })}`;

/** Saldo di sisi yang berlawanan dengan sifat akunnya (kas minus sudah punya baris sendiri). */
const unusual = (tb: TrialBalance) => tb.groups.flatMap(g => g.accounts.filter(a => a.unusual).map(a => ({ code: a.account_code, name: a.account_name, balance: a.range.ending })));

function Kpis({ tb, check, to }: { tb: TrialBalance; check?: TbCheck; to: string }) {
  const i = check?.issues;
  const unposted = i?.unposted.reduce((s, x) => s + x.count, 0) ?? 0;
  const accounts = new Set([...(i?.not_in_coa ?? []), ...(i?.mapping ?? []), ...(i?.negative_cash ?? []), ...unusual(tb)].map(a => a.code)).size;
  return (
    <div className={kpiGridClass(4)}>
      <SimpleKpiCard label="Total assets" value={fmtRp(tb.range.total_asset)} icon={Database} note={`At ${fmtDate(tb.periode.end_date)}`} href="/financial-statements/balance-sheet" />
      <SimpleKpiCard label={tb.current_year_profit.ytd < 0 ? 'Loss this year' : 'Profit this year'} value={fmtRp(tb.current_year_profit.ytd)} icon={TrendingUp} note={`1 Jan to ${fmtDate(tb.periode.end_date)}`} href="/financial-statements/profit-loss" />
      <SimpleKpiCard label="Not posted yet" value={i ? unposted : '–'} icon={Clock} note={!i ? 'Checking' : unposted ? 'Not in the statements' : 'Everything is posted'} href={unposted ? unpostedHref(to) : undefined} />
      <SimpleKpiCard label="Accounts to check" value={i ? accounts : '–'} icon={Wrench} danger={accounts > 0} note={!i ? 'Checking' : accounts ? 'Listed below' : 'Every account in use is set up'} />
    </div>
  );
}

function Issues({ tb, check, modules, from, to }: { tb: TrialBalance; check?: TbCheck; modules?: ControlSummary[]; from: string; to: string }) {
  const i = check?.issues;
  if (!i) return null;
  const unposted = i.unposted.reduce((s, x) => s + x.count, 0);
  const oldest = i.unposted.map(x => x.oldest).filter((x): x is string => !!x).sort()[0];
  const acc = (list: { code: string; name: string; balance: number }[], href: (c: string) => string) => (
    <>{list.slice(0, 6).map((a, x) => <React.Fragment key={a.code}>{x > 0 && ', '}<Link href={href(a.code)} title={fmtRp(a.balance)} className="font-medium text-neutral-900 underline-offset-2 hover:underline">{code(a.code)}{a.name !== a.code ? ` ${a.name}` : ''}</Link></React.Fragment>)}{list.length > 6 && ` and ${n(list.length - 6)} more`}</>
  );
  const gl = (c: string) => glHref(c, from, to);
  const rows: { key: string; title: string; body: React.ReactNode; href: string; action: string; red?: boolean }[] = [];
  if (i.unbalanced_journals.length) rows.push({ key: 'u', red: true, title: `${plural(i.unbalanced_journals.length, 'journal')} with different debit and credit`, href: '/financial-statements/ledger', action: 'Open Ledger Check',
    body: i.unbalanced_journals.slice(0, 5).map(j => `${j.number || 'No number'} (${fmtDate(j.date)}, ${fmtRp(j.difference)})`).join(', ') });
  if (check.ledger?.active && !check.ledger.matched) rows.push({ key: 'l', red: true, title: 'Balances differ from the General Ledger', body: 'Run Check now, then Sync, to rebuild them from the ledger.', href: '/financial-statements/ledger', action: 'Open Ledger Check' });
  if (i.negative_cash.length) rows.push({ key: 'c', red: true, title: `${plural(i.negative_cash.length, 'cash or bank account')} below zero`, body: <>{acc(i.negative_cash, gl)}. A receipt or an opening balance may be missing.</>, href: gl(i.negative_cash[0].code), action: 'Open General Ledger' });
  const odd = unusual(tb);
  if (odd.length) rows.push({ key: 'o', title: `${plural(odd.length, 'account')} with a balance on the opposite side`, body: <>{odd.slice(0, 6).map((a, x) => <React.Fragment key={a.code}>{x > 0 && ', '}<Link href={gl(a.code)} className="font-medium text-neutral-900 underline-offset-2 hover:underline">{code(a.code)} {a.name}</Link> {fmtRp(a.balance)}</React.Fragment>)}{odd.length > 6 && ` and ${n(odd.length - 6)} more`}. A bill, an expense or an opening balance may be missing.</>, href: gl(odd[0].code), action: 'Open General Ledger' });
  (modules ?? []).filter(m => m.status === 'difference' || m.status === 'no_details').forEach(m => rows.push({
    key: `m-${m.module}`, title: m.status === 'difference' ? `${m.label} differs by ${fmtRp(Math.abs(m.difference))}` : `${m.label} has no details yet`,
    body: m.status === 'difference' ? `${fmtRp(m.ledger)} here, ${fmtRp(m.subledger)} on the ${m.label} page.`
      : m.unnamed_lines ? `${fmtRp(m.ledger)} comes from journals that do not say which ${m.module === 'ar' ? 'customer' : 'vendor'} it belongs to.` : `${fmtRp(m.ledger)} here, but nothing is listed on the ${m.label} page.`,
    href: moduleHref(m, to), action: `Open ${m.label}`,
  }));
  if (unposted) rows.push({ key: 'p', title: `${plural(unposted, 'transaction')} not posted yet`, href: unpostedHref(to), action: 'Review and post',
    body: <>{i.unposted.map((x, k) => <React.Fragment key={x.module}>{k > 0 && ', '}<Link href={unpostedHref(to, x.module)} className="font-medium text-neutral-900 underline-offset-2 hover:underline">{x.label} {n(x.count)}</Link></React.Fragment>)}. They are not in the statements{oldest ? `; the oldest is from ${fmtDate(oldest)}` : ''}.</> });
  if (i.not_in_coa.length) rows.push({ key: 'n', title: `${plural(i.not_in_coa.length, 'account')} not in the Chart of Accounts`, body: <>{acc(i.not_in_coa, gl)}. They are placed by the first digit of the code.</>, href: '/coa', action: 'Open Chart of Accounts' });
  if (i.mapping.length) rows.push({ key: 'm', title: `${plural(i.mapping.length, 'account')} without a complete mapping`, body: <>{acc(i.mapping, gl)}. Some figures may sit on the wrong line.</>, href: '/financial-statements/mapping', action: 'Open Mapping' });
  if (!rows.length) return null;
  return (
    <section className={`${cardCls} print:hidden`}>
      <h2 data-zafeb-type="card-title" className="px-5 pt-4 text-neutral-900">Check before using the statements</h2>
      <ul className="divide-y divide-neutral-200 px-5 pb-2 pt-1">
        {rows.map(r => (
          <li key={r.key} className="flex flex-wrap items-center gap-x-4 gap-y-2 py-3">
            <AlertTriangle size={16} className={`shrink-0 ${r.red ? 'text-red-600' : 'text-amber-600'}`} />
            <div className="min-w-0 flex-1 basis-60 text-xs">
              <p className="font-semibold text-neutral-900">{r.title}</p>
              <p className="mt-0.5 text-neutral-600">{r.body}</p>
            </div>
            <Link href={r.href} className={btnGhost}>{r.action}</Link>
          </li>
        ))}
      </ul>
    </section>
  );
}

// ── Tabel akun ───────────────────────────────────────────────────────

const STICKY = 'sticky left-0 z-10';
const num = (v: number) => (v < -0.004 ? 'text-red-700' : 'text-neutral-900');
function Money({ v, bold, muted, signed, title, className = '' }: { v: number | null | undefined; bold?: boolean; muted?: boolean; signed?: boolean; title?: string; className?: string }) {
  return <td title={title} className={`whitespace-nowrap px-3 py-1.5 text-right tabular-nums ${bold ? 'font-semibold' : ''} ${signed ? 'text-neutral-900' : muted && (v ?? 0) >= 0 ? 'text-neutral-500' : num(v ?? 0)} ${className}`}>{signed ? fmtSigned(v ?? 0) : fmtAmount(v)}</td>;
}

/** Kolom data (trialBalanceExport.ts) ditambah gaya layar dan tautannya. */
interface Col extends TbCol { muted?: boolean; bold?: boolean; line?: boolean; href?: (a: TbAccount) => string }

function columns(tb: TrialBalance, view: View, detail: TbDetail): Col[] {
  const { range_start: s, end_date: e, year, months } = tb.periode;
  const gl = (from: string, to: string) => (a: TbAccount) => glHref(a.account_code, from, to).replace('status_filter=posted', `status_filter=${tb.filter.status_filter}`);
  return tbColumns(tb, view, detail).map(c => {
    if (c.month !== undefined) {
      const start = `${year}-${String(c.month + 1).padStart(2, '0')}-01`;
      const end = c.month === months.length - 1 ? e : `${start.slice(0, 8)}${new Date(year, c.month + 1, 0).getDate()}`;
      const last = c.key.startsWith('b'); // saldo akhir bulan itu
      return { ...c, muted: !c.balance, bold: last && detail === 'worksheet', line: c.key.startsWith('d'), href: last ? gl(start, end) : undefined };
    }
    const last = ['closing', 'after', 'ytd'].includes(c.key);
    return { ...c, muted: c.key === 'opening' || c.key.startsWith('ytd_'), bold: last, line: c.key === (detail === 'balance' ? 'ytd' : 'ytd_d'), href: last && c.key !== 'ytd' ? gl(s, e) : undefined };
  });
}

/** Kolom penyesuaian hanya berisi selisihnya, jadi bukti debit = kredit ditulis di bawah tabel. */
function AdjCheck({ tb, cols }: { tb: TrialBalance; cols: Col[] }) {
  const months = cols.filter(c => c.signed).map(c => c.month!);
  const sum = (k: 'adj_debit' | 'adj_kredit') => tb.groups.reduce((s, g) => s + months.reduce((t, i) => t + g.total.months[i][k], 0), 0);
  const d = sum('adj_debit'), k = sum('adj_kredit'), ok = Math.abs(d - k) < 1;
  return (
    <p className={`sticky left-0 w-fit px-3 pt-3 text-xs font-medium ${ok ? 'text-neutral-600' : 'text-red-700'}`}>
      {ok ? <>Adjustments are balanced: debit and credit are both {fmtRp(d)}.</> : <>Adjustments are not balanced: debit {fmtRp(d)}, credit {fmtRp(k)}.</>}
    </p>
  );
}

function GoesTo({ g }: { g: TbGoesTo | null }) {
  if (!g) return <span className="text-neutral-400">–</span>;
  return (
    <Link href={g.statement === 'Balance Sheet' ? STATEMENT_HREF.balance_sheet : STATEMENT_HREF.profit_loss} title={`${g.statement}: ${g.section_label}, ${g.line}`} className="group/g inline-flex max-w-72 items-baseline gap-1.5 text-neutral-600">
      <span className="shrink-0 text-neutral-500">{g.statement}</span><ChevronRight size={11} className="shrink-0 self-center text-neutral-400" />
      <span className="truncate text-neutral-900 underline-offset-2 group-hover/g:underline">{g.line}</span>
    </Link>
  );
}

function Accounts({ tb, view, search, setSearch }: { tb: TrialBalance; view: View; search: string; setSearch: (v: string) => void }) {
  const [closed, setClosed] = useState<Set<string>>(new Set());
  const [picked, setPicked] = useState<TbDetail | null>(null);
  const adjMonths = useMemo(() => hasMonthlyAdj(tb), [tb]);
  // Bawaannya selengkap worksheet Excel; kolom penyesuaian hanya muncul kalau periodenya memang punya jurnal penyesuaian.
  const detail: TbDetail = picked && (picked !== 'worksheet' || adjMonths) ? picked : adjMonths ? 'worksheet' : 'movement';
  const banded = view === 'monthly' && detail !== 'balance';
  const [allAdj, setAllAdj] = useState(false);
  const cols = useMemo(() => columns(tb, view, detail), [tb, view, detail]);
  const q = search.trim().toLowerCase();
  const onlyAdj = view === 'adjustments' && !allAdj;
  const match = (a: TbAccount) => (!onlyAdj || hasAdj(a)) && (!q || [a.account_code, code(a.account_code), a.account_name, a.goes_to?.line ?? ''].some(s => s.toLowerCase().includes(q)));
  const groups = tb.groups.map(g => ({ g, accounts: g.accounts.filter(match) })).filter(x => x.accounts.length || (!q && !onlyAdj && x.g.key === 'EQUITY'));
  const filtered = !!q || onlyAdj;
  const shown = groups.reduce((s, x) => s + x.accounts.length, 0);
  const allClosed = groups.length > 0 && groups.every(x => closed.has(x.g.key));
  const withPlace = view === 'summary';
  const prior = tb.carry_forward.prior_year_profit;
  const toggle = (k: string) => setClosed(p => { const s = new Set(p); if (s.has(k)) s.delete(k); else s.add(k); return s; });
  const adjusted = tb.groups.some(g => g.accounts.some(hasAdj));
  const month = `?year=${tb.periode.year}&month=${tb.periode.end_month}`;

  const calcRow = (key: string, label: string, title: string, value: (c: Col) => number | null) => (
    <tr key={key} className={trCls}>
      <td className={`${STICKY} bg-white py-1.5 pl-9 pr-3 text-neutral-600`} title={title}><span className="inline-flex items-center gap-2"><span className="rounded bg-neutral-200 px-1.5 text-[10px] font-semibold text-neutral-700">Auto</span>{label}</span></td>
      {withPlace && <td className="hidden px-3 text-neutral-500 lg:table-cell">Balance Sheet <ChevronRight size={11} className="inline text-neutral-400" /> <span className="text-neutral-900">Equity</span></td>}
      {cols.map(c => { const v = value(c); return v === null ? <td key={c.key} className="px-3" /> : <Money key={c.key} v={v} bold={c.bold} muted={c.muted} signed={c.signed} />; })}
    </tr>
  );
  const totalRow = (label: string, value: (c: Col) => number | null, strong?: boolean) => (
    <tr key={label} className={strong ? 'bg-neutral-800 text-xs font-semibold text-white' : `${trCls} font-semibold`}>
      <td className={`${STICKY} ${strong ? 'bg-neutral-800' : 'bg-neutral-100'} px-3 py-2`}>{label}</td>
      {withPlace && <td className={`hidden lg:table-cell ${strong ? '' : 'bg-neutral-100'}`} />}
      {cols.map(c => { const v = value(c); return <td key={c.key} className={`whitespace-nowrap px-3 py-2 text-right tabular-nums ${strong ? '' : `bg-neutral-100 ${c.signed ? '' : num(v ?? 0)}`}`}>{v === null ? '' : cell(c, v)}</td>; })}
    </tr>
  );
  const sum = (key: string, c: Col) => { const g = tb.groups.find(x => x.key === key); return g ? groupTotal(tb, g, c) : 0; };

  return (
    <section className={`${cardCls} min-w-0`}>
      <header className="flex flex-wrap items-center gap-3 px-5 pb-3 pt-4">
        <div className="min-w-0">
          <h2 data-zafeb-type="card-title" className="text-neutral-900">{view === 'summary' ? 'Accounts' : view === 'monthly' ? 'Accounts by month' : 'Balances before and after adjustments'}</h2>
          <p className="mt-0.5 text-xs text-neutral-500">{view === 'adjustments' ? <>Adjusting entries dated {rangeLabel(tb)}. <Link href={`/reports/adjustment${month}`} className="font-medium text-neutral-900 underline-offset-2 hover:underline">See the journals</Link></> : view === 'monthly' && detail === 'movement' && adjMonths ? 'Debit and credit include the adjusting entries. Click a balance to see its transactions.' : view === 'monthly' && detail === 'worksheet' ? 'Balance + Adjustment = After adj. Year to date debit and credit include adjustments. Click a balance to see its transactions.' : view === 'monthly' ? 'Revenue and expense balances are for that month only. Click a balance to see its transactions.' : 'Click an amount to see its transactions in the General Ledger.'}</p>
        </div>
        <div className="ml-auto flex flex-wrap items-center gap-2 print:hidden">
          {view === 'monthly' && <Segmented value={detail} onChange={setPicked} options={[...(adjMonths ? [['worksheet', 'With adjustments'] as const] : []), ['movement', 'Debit and credit'] as const, ['balance', 'Balance'] as const]} />}
          {view === 'adjustments' && adjusted && <Segmented value={allAdj ? 'a' : 't'} onChange={v => setAllAdj(v === 'a')} options={[['t', 'Adjusted only'], ['a', 'All accounts']] as const} />}
          <button type="button" onClick={() => setClosed(allClosed ? new Set() : new Set(groups.map(x => x.g.key)))} className={btnGhost}><ListTree size={14} /> {allClosed ? 'Expand all' : 'Collapse all'}</button>
          <label className="relative block w-52">
            <span className="sr-only">Find an account</span>
            <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-neutral-400" />
            <input value={search} onChange={e => setSearch(e.target.value)} placeholder="Find an account" className={`${controlCls} !pl-8 !pr-8`} />
            {search && <button type="button" onClick={() => setSearch('')} aria-label="Clear search" className={`absolute right-2 top-1/2 -translate-y-1/2 rounded p-0.5 text-neutral-500 hover:text-neutral-900 ${focusCls}`}><X size={13} /></button>}
          </label>
        </div>
      </header>
      {shown === 0 ? (
        <div className="px-5 pb-10 pt-6 text-center text-xs text-neutral-500">
          {q ? <>No account matches “{search}” in this period.</> : onlyAdj ? <>No adjusting entries in this period. Tick <b className="font-semibold text-neutral-900">Adjusting entry</b> when you <Link href="/transactions/journal-entry" className="font-medium text-neutral-900 underline">create a journal</Link> to see it here.</> : 'No accounts to show for this filter.'}
        </div>
      ) : (
        <div className={`max-h-[75vh] overflow-auto ${view === 'monthly' ? '' : 'px-3'} pb-3 scrollbar-thin print:max-h-none`}>
          <table className="w-full border-separate border-spacing-0 text-xs">
            <thead className="sticky top-0 z-20">
              {banded && (
                <tr className={thRowCls}>
                  <th className={`${thCls} ${STICKY} !z-30 bg-neutral-300 border-b-0`} /><th className={`${thCls} border-b-0`} />
                  {cols.filter(c => c.head === 'Debit').map(c => <th key={c.key} colSpan={cols.filter(x => x.group === c.group).length} className={`${thCls} border-l text-center`}>{c.group}{c.month === undefined ? '' : ` ${tb.periode.year}`}</th>)}
                </tr>
              )}
              <tr className={thRowCls}>
                <th className={`${thCls} ${STICKY} !z-30 min-w-44 bg-neutral-300 !text-left ${view === 'monthly' ? 'sm:min-w-72' : 'sm:min-w-64'} ${banded ? 'border-t-0' : ''}`}>Account</th>
                {withPlace && <th className={`${thCls} hidden !text-left lg:table-cell`}>Goes to</th>}
                {cols.map(c => <th key={c.key} className={`${thCls} !text-right ${banded ? 'border-t-0' : ''} ${c.line ? 'border-l' : ''}`}>{c.head}</th>)}
              </tr>
            </thead>
            <tbody>
              {groups.map(({ g, accounts }) => {
                const isClosed = closed.has(g.key) && !q;
                const label = groupLabel(g);
                return (
                  <React.Fragment key={g.key}>
                    <tr className="cursor-pointer text-xs font-semibold text-neutral-900" onClick={() => toggle(g.key)}>
                      <td className={`${STICKY} border-b border-neutral-300 bg-neutral-100 px-3 py-2`}>
                        <button type="button" aria-expanded={!isClosed} className={`inline-flex items-center gap-1.5 rounded ${focusCls}`}>{isClosed ? <ChevronRight size={14} className="text-neutral-500" /> : <ChevronDown size={14} className="text-neutral-500" />}{label}<span className="font-normal text-neutral-500">{n(accounts.length)}</span></button>
                      </td>
                      {withPlace && <td className="hidden border-b border-neutral-300 bg-neutral-100 lg:table-cell" />}
                      {cols.map(c => <td key={c.key} className={`whitespace-nowrap border-b border-neutral-300 bg-neutral-100 px-3 py-2 text-right tabular-nums ${filtered || c.signed ? '' : num(groupTotal(tb, g, c))}`}>{filtered ? '' : cell(c, groupTotal(tb, g, c))}</td>)}
                    </tr>
                    {!isClosed && accounts.map(a => (
                      <tr key={a.account_code} className={trCls}>
                        <td className={`${STICKY} max-w-44 bg-white py-1.5 pl-9 pr-3 ${view === 'monthly' ? 'sm:max-w-72' : 'sm:max-w-none'}`}>
                          <span className="flex items-baseline gap-2">
                            <span className="shrink-0 text-neutral-500">{code(a.account_code)}</span>
                            <span className="truncate text-neutral-900" title={a.account_name}>{a.account_name}</span>
                            {!a.in_coa && <span className="shrink-0 rounded bg-amber-100 px-1.5 text-[10px] font-semibold text-amber-900">Not in COA</span>}
                            {a.unusual && <span className="shrink-0 rounded bg-amber-100 px-1.5 text-[10px] font-semibold text-amber-900" title="The balance is on the opposite side of what this kind of account normally has.">Check balance</span>}
                            {a.unposted_lines > 0 && <span className="shrink-0 rounded bg-amber-100 px-1.5 text-[10px] font-semibold text-amber-900" title={`Not posted: debit ${fmtAmount(a.unposted_debit)}, credit ${fmtAmount(a.unposted_kredit)}`}>Not posted</span>}
                          </span>
                          {withPlace && a.goes_to && <span className="block truncate text-[11px] text-neutral-500 lg:hidden">{goesTo(a.goes_to)}</span>}
                        </td>
                        {withPlace && <td className="hidden px-3 py-1.5 lg:table-cell"><GoesTo g={a.goes_to} /></td>}
                        {cols.map(c => {
                          const v = accountValue(c, a, g);
                          return c.href && a.account_code !== NO_CODE && Math.abs(v) >= 0.005
                            ? <td key={c.key} className={`whitespace-nowrap px-3 py-1.5 text-right tabular-nums ${c.bold ? 'font-semibold' : ''} ${num(v)}`}><Link href={c.href(a)} prefetch={false} title="Open in General Ledger" className="underline-offset-2 hover:underline">{fmtAmount(v)}</Link></td>
                            : <Money key={c.key} v={v} bold={c.bold} muted={c.muted} signed={c.signed} title={c.signed && c.month !== undefined ? adjTitle(a.months[c.month]) : undefined} />;
                        })}
                      </tr>
                    ))}
                    {!isClosed && g.key === 'EQUITY' && !filtered && view !== 'adjustments' && (
                      <>
                        {Math.abs(prior) >= 0.005 && calcRow('prior', PRIOR_LABEL, 'Profit or loss of earlier years without a Year-End Closing journal.', c => (c.prior ? prior : null))}
                        {calcRow('cur', PROFIT_LABEL, 'Calculated from the revenue and expense accounts below.', c => (c.profit ? c.profit(tb) : null))}
                      </>
                    )}
                  </React.Fragment>
                );
              })}
            </tbody>
            <tfoot>
              {!filtered && banded && totalRow('Total debit and credit', c => (c.balance ? null : tb.groups.reduce((s, g) => s + c.total(g), 0)), true)}
              {!filtered && view === 'summary' && totalRow('Total debit and credit', c => (c.key === 'debit' ? tb.range.debit : c.key === 'credit' ? tb.range.kredit : null), true)}
              {view === 'adjustments' && !q && totalRow('Total adjustments', c => (c.key === 'adj_debit' ? tb.range.adj_debit : c.key === 'adj_credit' ? tb.range.adj_kredit : null), true)}
              {!filtered && view !== 'adjustments' && (
                <>
                  {totalRow('Total assets', c => (c.prior || c.signed ? sum('ASSET', c) : null))}
                  {totalRow('Total liabilities and equity', c => (c.prior || c.signed ? sum('LIABILITY', c) + sum('EQUITY', c) : null))}
                </>
              )}
            </tfoot>
          </table>
          {!filtered && view === 'monthly' && detail === 'worksheet' && <AdjCheck tb={tb} cols={cols} />}
          {!isBalanced(tb) && <p className="px-3 pt-2 text-xs font-medium text-red-700">Debit minus credit is {fmtRp(tb.balance_check.difference)}.</p>}
        </div>
      )}
    </section>
  );
}
