'use client';

// Aktivitas Journal Entry satu klien untuk tab Activity (GET /api/v1/intelligence/getAuditTrail).

import { useEffect, useState } from 'react';
import { jejakAuditClient } from '@/app/zafeb-ai/lib/api';
import { fmtDateTime } from '@/lib/receivablesPayablesStore';

export interface ClientActivityItem { id: string; action: string; user: string; date: string }

export function useClientActivity(clientId: string | null) {
  const [state, setState] = useState<{ loading: boolean; error: string | null; activity: ClientActivityItem[] }>({ loading: false, error: null, activity: [] });
  useEffect(() => {
    if (!clientId) return;
    let batal = false;
    setState({ loading: true, error: null, activity: [] });
    jejakAuditClient(clientId, 20)
      .then((r: { trail: { id: string; user: string; action: string; record: string; at: string | null }[] }) => {
        if (!batal) setState({ loading: false, error: null, activity: r.trail.map(t => ({ id: t.id, action: `${t.action} journal ${t.record}`, user: t.user, date: fmtDateTime(t.at) })) });
      })
      .catch((e: Error) => { if (!batal) setState({ loading: false, error: e.message, activity: [] }); });
    return () => { batal = true; };
  }, [clientId]);
  return state;
}
