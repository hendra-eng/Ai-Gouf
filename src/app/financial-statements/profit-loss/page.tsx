import React from 'react';
import ProfitLossClient from '../components/fs/ProfitLossClient';

export const metadata = {
  title: 'Profit & Loss — zafeb',
  description: 'Statement of profit or loss from the General Ledger (Actual · posted only).',
};

export default function ProfitLossPage() {
  return <ProfitLossClient />;
}
