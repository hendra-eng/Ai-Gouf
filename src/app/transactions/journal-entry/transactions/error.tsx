"use client";

import Link from "next/link";
export default function JeTransactionsError({ reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return <div role="alert" className="card p-6 space-y-3">
    <h2 data-zafeb-type="section-heading" className="font-semibold">Unable to display journal transactions</h2>
    <p data-zafeb-type="section-description" className="text-sm text-muted-foreground">Your saved journals have not been changed. Retry the list or return to Journal Preview.</p>
    <div className="flex gap-3">
      <button onClick={reset} className="rounded-lg border px-3 py-2 text-sm">Retry</button>
      <Link href="/transactions/journal-entry/preview" className="rounded-lg border px-3 py-2 text-sm">Journal Preview</Link>
    </div>
  </div>;
}
