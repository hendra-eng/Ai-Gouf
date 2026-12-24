import React from 'react';
import LedgerClient from '../components/fs/LedgerClient';

export const metadata = {
  title: 'Ledger Check — zafeb',
  description: 'Compares the permanent ledger with every transaction module.',
};

export default function LedgerCheckPage() {
  return <LedgerClient />;
}
