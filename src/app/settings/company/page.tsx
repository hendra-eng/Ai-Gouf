import React from 'react';
import CompanySettings from '../components/CompanySettings';
import JournalApprovalSetting from '../components/JournalApprovalSetting';

export const metadata = { title: 'Company — Settings — zafeb' };

export default function CompanySettingsPage() {
  return (
    <>
      <CompanySettings />
      <JournalApprovalSetting />
    </>
  );
}
