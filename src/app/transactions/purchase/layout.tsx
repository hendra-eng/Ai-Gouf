import React from 'react';
import { DateScope } from '@/lib/txDateRange';

export default function PurchaseLayout({ children }: { children: React.ReactNode }) {
  return <DateScope module="purchase">{children}</DateScope>;
}
