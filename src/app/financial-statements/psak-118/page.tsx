import React, { Suspense } from 'react';
import Psak118Client from '../components/fs/psak/Psak118Client';

export const metadata = {
  title: 'PSAK 118 — zafeb',
  description: 'Financial statements in the PSAK 118 (IFRS 18) layout.',
};

export default function Psak118Page() {
  return <Suspense><Psak118Client /></Suspense>;
}
