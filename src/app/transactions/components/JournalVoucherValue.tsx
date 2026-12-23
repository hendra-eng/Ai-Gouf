import React from 'react';

/** A missing draft voucher is normal; a missing posted voucher is an integrity finding.
 * Never substitute a source transaction number for an issued voucher.
 */
export default function JournalVoucherValue({
  value, status, reversalValue, showReversal = false,
}: {
  value?: string | null;
  status: string;
  reversalValue?: string | null;
  showReversal?: boolean;
}) {
  const state = status.trim().toLowerCase();
  const posted = ['posted', 'partial', 'paid', 'reversed'].includes(state);
  const original = value?.trim();
  const reversal = reversalValue?.trim();
  return (
    <span className="inline-flex flex-col items-start gap-0.5 whitespace-nowrap">
      {original ? (
        <span className="font-medium text-blue-700">{original}</span>
      ) : posted ? (
        <span className="font-medium text-rose-700" title="Posted transaction has no issued Journal No. Check the voucher register.">Missing voucher</span>
      ) : (
        <span className="font-normal text-neutral-500" title="Journal No. is automatically issued when this transaction is posted.">Not posted</span>
      )}
      {showReversal && state === 'reversed' && (
        reversal ? <span className="text-neutral-600" title="Reversal Journal No.">{reversal}</span>
          : <span className="font-medium text-rose-700" title="Check the reversal voucher register.">Missing reversal</span>
      )}
    </span>
  );
}
