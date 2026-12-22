'use client';

import React from 'react';
import JournalEntryTabs from './JournalEntryTabs';
import JournalEntryOverview from './overview/JournalEntryOverview';

export default function JournalEntryPage() {
  return (
    <div>
      <JournalEntryTabs activeTab="overview" />
      <div>
        <JournalEntryOverview />
      </div>
    </div>
  );
}
