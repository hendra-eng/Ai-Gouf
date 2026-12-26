'use client';

// AI Financial Analyst: pilih pertanyaan di kiri, jawabannya di kanan. Pilihan tersimpan di URL (?analysis=...), jadi
// tautan dari halaman lain dan tombol kembali browser tetap jalan.

import React from 'react';
import Link from 'next/link';
import { usePathname, useRouter, useSearchParams } from 'next/navigation';
import { Banknote, BarChart3, Columns3, FileText, ReceiptText, Wallet } from 'lucide-react';
import ExportMenu from '@/components/shared/ExportMenu';
import PageHeading from '@/components/shared/PageHeading';
import { useMonthlyFigures } from '@/lib/monthlyFigures';
import APRiskAnalysis from './analyses/APRiskAnalysis';
import ARRiskAnalysis from './analyses/ARRiskAnalysis';
import FigureAnalysis, { figureExport, type FigureKind } from './analyses/FigureAnalyses';

const PERTANYAAN: { id: string; label: string; hint: string; icon: React.ElementType; kind?: FigureKind }[] = [
  { id: 'profit-decrease', label: 'Why did profit change?', hint: 'Latest month against the one before', icon: BarChart3, kind: 'profit' },
  { id: 'expense-anomaly', label: 'Where does the money go?', hint: 'Largest costs and unusual entries', icon: ReceiptText, kind: 'expenses' },
  { id: 'cash-flow', label: 'How healthy is our cash?', hint: 'Cash in, cash out, and how long it lasts', icon: Wallet, kind: 'cash' },
  { id: 'q-comparison', label: 'How does this quarter compare?', hint: 'Current quarter against the previous one', icon: Columns3, kind: 'quarters' },
  { id: 'ar-risk', label: 'Which customers are a risk?', hint: 'Late and large receivables', icon: Banknote },
  { id: 'ap-risk', label: 'Who do we owe the most?', hint: 'Late and large payables', icon: FileText },
];

export default function AIAnalystLayout() {
  const router = useRouter(); const path = usePathname(); const params = useSearchParams();
  const aktif = PERTANYAAN.find(p => p.id === params.get('analysis')) ?? PERTANYAAN[0];
  const { data, loading, error, companyName, clientId, refresh } = useMonthlyFigures();
  return (
    <div className="mx-auto max-w-screen-2xl space-y-4 px-6 py-5 pb-24 lg:px-8 xl:px-10">
      <PageHeading title="AI Financial Analyst" description={`${companyName}. Answers come from your posted journals.`}
        actions={aktif.kind && data && <ExportMenu spec={() => figureExport(aktif.kind!, data, companyName)} />} />
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-[260px_minmax(0,1fr)]">
        <nav aria-label="Questions" className="panel-top-line relative h-fit rounded-lg border border-neutral-300 bg-white p-2 shadow-sm lg:sticky lg:top-20">
          <ul className="flex gap-1 overflow-x-auto lg:block lg:space-y-1">
            {PERTANYAAN.map(p => {
              const on = p.id === aktif.id;
              return (
                <li key={p.id} className="shrink-0"><button type="button" aria-current={on ? 'page' : undefined} onClick={() => router.replace(`${path}?analysis=${p.id}`, { scroll: false })}
                  className={`flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-left transition-colors ${on ? 'bg-neutral-800 text-white' : 'text-neutral-800 hover:bg-neutral-100'}`}>
                  <p.icon size={16} className="shrink-0" /><span><span className="block whitespace-nowrap text-[13px] font-semibold lg:whitespace-normal">{p.label}</span><span className={`hidden text-[11px] lg:block ${on ? 'text-neutral-300' : 'text-neutral-500'}`}>{p.hint}</span></span>
                </button></li>
              );
            })}
          </ul>
        </nav>
        <div className="min-w-0">
          {!aktif.kind ? (aktif.id === 'ar-risk' ? <ARRiskAnalysis /> : <APRiskAnalysis />)
            : loading ? <div className="space-y-4"><div className="h-24 animate-pulse rounded-lg bg-neutral-100" /><div className="h-64 animate-pulse rounded-lg bg-neutral-100" /></div>
              : error ? <p role="alert" className="rounded-lg border border-red-300 bg-red-50 px-4 py-3 text-sm text-red-700">{error} <button type="button" onClick={refresh} className="font-semibold underline">Try again</button></p>
                : !data ? <p className="rounded-lg border border-neutral-300 bg-white px-4 py-10 text-center text-sm text-neutral-600">{clientId ? <>No journal has been posted this year, so there is nothing to analyze yet. <Link href="/transactions/journal-entry" className="font-semibold text-neutral-900 underline underline-offset-2">Open Journal Entry</Link></> : 'Choose a company first.'}</p>
                  : <FigureAnalysis key={`${clientId}-${aktif.id}`} kind={aktif.kind} f={data} />}
        </div>
      </div>
    </div>
  );
}
