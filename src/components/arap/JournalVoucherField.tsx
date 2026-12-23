'use client';

import { inputCls } from './arapUi';

/**
 * A journal voucher number is an output of posting, not the editable transaction
 * reference. Do not send this value as part of create/update payloads.
 */
export default function JournalVoucherField({ value }: { value?: string | null }) {
  const issued = !!value?.trim();
  return (
    <label className="block min-w-0">
      <span className="block text-xs font-medium text-foreground">Journal No.</span>
      <input
        type="text"
        value={issued ? value! : ''}
        placeholder="AUTO"
        readOnly
        aria-label="Journal No."
        title={issued ? 'System-issued journal voucher number' : 'Automatically assigned when posted'}
        className={`${inputCls} mt-1 bg-muted/40 text-neutral-600 cursor-default`}
      />
      {!issued && <span className="mt-1 block text-xs text-muted-foreground">Automatically assigned when posted.</span>}
    </label>
  );
}
