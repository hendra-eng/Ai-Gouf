'use client';

import React, { useEffect, useRef } from 'react';
import Link from 'next/link';
import { ArrowLeft, Paperclip } from 'lucide-react';
import styles from './TransactionFormLayout.module.css';
export const FORM_LINE_EDITOR = styles.lineEditor;

export const FORM_CONTAINER = 'mx-auto max-w-screen-2xl space-y-4 px-4 py-6 sm:px-6';
export const FORM_GRID = 'grid grid-cols-1 items-start gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(260px,32%)]';
export const FORM_MAIN = 'min-w-0 space-y-4';
export const FORM_ASIDE = 'min-w-0 space-y-4 lg:self-start';
export const FORM_CARD = 'min-w-0 rounded-xl border border-border bg-card p-4 sm:p-5';
export const FORM_BUTTON = 'inline-flex min-h-10 items-center justify-center gap-2 rounded-xl border border-border bg-card px-4 py-2.5 text-sm font-medium hover:bg-muted disabled:opacity-50';
export const FORM_PRIMARY = 'inline-flex min-h-10 items-center justify-center gap-2 rounded-xl bg-[#0F7D4E] px-4 py-2.5 text-sm font-semibold text-white hover:bg-[#0B653E] disabled:opacity-50';

export function FormHeader({ title, backHref, onBack, status, subtitle }: {
  title: React.ReactNode; backHref?: string; onBack?: () => void; status?: React.ReactNode; subtitle?: React.ReactNode;
}) {
  const back = <><ArrowLeft size={15} /> Back to Transactions</>;
  const cls = 'inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground';
  return <header className="space-y-2 border-b border-border pb-4">
    {backHref ? <Link href={backHref} className={cls}>{back}</Link> : <button type="button" onClick={onBack} className={cls}>{back}</button>}
    <div data-zafeb-header="true" className="flex flex-wrap items-start justify-between gap-2">
      <div className="min-w-0"><h1 data-zafeb-type="page-title" className="text-xl font-semibold tracking-tight text-foreground sm:text-2xl">{title}</h1>{subtitle && <div className="mt-1 text-sm text-muted-foreground">{subtitle}</div>}</div>
      {status ?? <span className="rounded-full bg-muted px-3 py-1 text-xs font-medium">Draft</span>}
    </div>
  </header>;
}

export function FormPanel({ title, children, subtitle }: { title: React.ReactNode; children: React.ReactNode; subtitle?: React.ReactNode }) {
  return <section className={FORM_CARD}><h2 data-zafeb-type="card-title" className="mb-3 text-base font-semibold text-[#0B5E5C]">{title}</h2>{subtitle && <p className="mb-3 text-xs text-muted-foreground">{subtitle}</p>}{children}</section>;
}

/** Only point to the existing evidence workflow; no upload before a source ID exists. */
export function FormDocumentsHint({ nativeJournal = false }: { nativeJournal?: boolean }) {
  return <FormPanel title="Supporting Documents">
    <div className="flex items-start gap-3 rounded-lg border border-dashed border-border p-3 text-sm text-muted-foreground">
      <Paperclip size={18} className="mt-0.5 shrink-0 text-[#0B5E5C]" />
      <div>{nativeJournal ? 'Save the draft first, then open the journal in JE Transaction to attach supporting documents.' : 'Save the transaction first, then register its documents in Evidence & Audit.'}
        {!nativeJournal && <a href="/transactions/evidence" target="_blank" rel="noopener noreferrer" className="mt-1 block font-medium text-[#0F7D4E] hover:underline">Open Evidence &amp; Audit (new tab)</a>}
      </div>
    </div>
  </FormPanel>;
}

export function FormActions({ children }: { children: React.ReactNode }) {
  return <footer className="sticky bottom-0 z-20 flex flex-wrap items-center justify-end gap-2 border-t border-border bg-background py-3">{children}</footer>;
}

export function JournalRows({ rows }: { rows: { label: string; description?: string | null; debit?: string; credit?: string }[] }) {
  if (!rows.length) return <p className="text-sm text-muted-foreground">Enter transaction details to preview the journal.</p>;
  return <div className="divide-y divide-border">{rows.map((r, i) => <div key={i} className="space-y-1 py-2 text-sm">
    <p className="break-words font-medium">{r.label}</p>
    {r.description && <p className="break-words text-xs text-muted-foreground">{r.description}</p>}
    <div className="flex flex-wrap justify-between gap-x-3 gap-y-1 text-xs tabular-nums">{r.debit && <span>Dr {r.debit}</span>}{r.credit && <span>Cr {r.credit}</span>}</div>
  </div>)}</div>;
}

type TransactionEditorProps = {
  children: React.ReactNode;
  label: string;
  onKeyDown?: React.KeyboardEventHandler<HTMLDivElement>;
  /** Render in the ordinary dashboard content slot, like Sales/Purchase. */
  inline?: boolean;
};

export function TransactionEditor({ inline = false, ...props }: TransactionEditorProps) {
  return inline ? <TransactionPageEditor {...props} /> : <TransactionModalEditor {...props} />;
}

function TransactionPageEditor({ children, label, onKeyDown }: TransactionEditorProps) {
  const root = useRef<HTMLDivElement>(null);
  useEffect(() => {
    // AppLayout scrolls its main element, not the window.
    const main = root.current?.closest('main');
    if (main) main.scrollTop = 0;
    root.current?.focus({ preventScroll: true });
  }, []);
  return <div ref={root} tabIndex={-1} role="region" aria-label={label}
    onKeyDown={onKeyDown} className="min-w-0 min-h-screen bg-background pb-16 outline-none">
    <div className={FORM_CONTAINER}>{children}</div>
  </div>;
}

/** Existing detail/edit dialogs keep their original focus and close behaviour. */
function TransactionModalEditor({ children, label, onKeyDown }: TransactionEditorProps) {
  const root = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const overflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    root.current?.focus();
    return () => { document.body.style.overflow = overflow; previous?.focus(); };
  }, []);
  return <div ref={root} tabIndex={-1} role="dialog" aria-modal="true" aria-label={label} onKeyDown={e => {
    onKeyDown?.(e);
    if (e.key !== 'Tab' || e.defaultPrevented) return;
    const items = Array.from(root.current?.querySelectorAll<HTMLElement>('button:not([disabled]),a[href],input:not([disabled]):not([type="hidden"]),select:not([disabled]),textarea:not([disabled]),[tabindex="0"],summary') ?? []).filter(el => el.getClientRects().length > 0);
    if (!items.length) { e.preventDefault(); return; }
    const first = items[0], last = items[items.length - 1];
    if (e.shiftKey && (document.activeElement === first || document.activeElement === root.current)) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
  }} className="fixed inset-0 z-[55] overflow-y-auto bg-background outline-none">
    <div className={FORM_CONTAINER}>{children}</div>
  </div>;
}
