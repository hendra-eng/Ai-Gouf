import React from 'react';
import ClosedYearsClient from '../components/fs/ClosedYearsClient';

export const metadata = {
  title: 'Closed Years — zafeb',
  description: 'Financial statements as published when each year was closed.',
};

export default function ClosedYearsPage() {
  return <ClosedYearsClient />;
}
