'use client';

import React from 'react';

// Banner error bersama halaman Journal Entry -- gaya sama dengan Sales
// (merah lembut, tombol "Retry" bergaris bawah).
export function JeErrorBanner({ message, onRetry }: { message: string; onRetry?: () => void }) {
  const pesan = /tidak memiliki akses ke klien/i.test(message)
    ? 'Your account does not have access to this company. Ask a Partner or Admin to give you access, or choose another company in the header.'
    : /not found/i.test(message) ? `${message} (the server does not have this endpoint)` : message;
  return (
    <div
      role="alert"
      className="rounded-lg border border-red-200 bg-red-50 px-4 py-2.5 text-xs text-red-700 flex items-center justify-between"
    >
      <span>{pesan}</span>
      {onRetry && (
        <button onClick={onRetry} className="underline font-medium">
          Retry
        </button>
      )}
    </div>
  );
}
