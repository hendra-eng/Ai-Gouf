import React, { Suspense } from 'react';
import TrialBalanceClient from '@/app/reports/trial-balance/components/TrialBalanceClient';

export const metadata = {
  title: 'Trial Balance — zafeb',
  description: 'Every account balance that feeds the financial statements.',
};

export default function TrialBalancePage() {
  return <Suspense><TrialBalanceClient /></Suspense>;
}
