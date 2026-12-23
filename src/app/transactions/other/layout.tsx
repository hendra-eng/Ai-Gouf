'use client';

import React from 'react';
import { usePathname } from 'next/navigation';
import { DateScope } from '@/lib/txDateRange';
import { salesFont } from '@/app/transactions/sales/components/salesFont';

// Tab daftar memakai salesFont seperti sebelumnya. Form create/edit memakai
// font dashboard bawaan dan padding TransactionEditor yang sama dengan Sales/Purchase.
export default function OtherLayout({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const isEditor = pathname?.replace(/\/$/, '') === '/transactions/other/create';
  return (
    <DateScope module="other">
      {isEditor ? children : <div className={salesFont.className}>{children}</div>}
    </DateScope>
  );
}