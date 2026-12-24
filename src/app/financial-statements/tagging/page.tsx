import React, { Suspense } from 'react';
import TaggingClient from '../components/fs/TaggingClient';

export const metadata = {
  title: 'Branch Tagging — zafeb',
  description: 'Give posted income and costs a branch, department, project or cost center.',
};

export default function TaggingPage() {
  return <Suspense><TaggingClient /></Suspense>;
}
