'use client';

// Jejak Journal Entry perusahaan aktif: siapa membuat atau memposting jurnal apa (GET /api/v1/intelligence/getAuditTrail).

import { useQuery } from '@tanstack/react-query';
import { useActiveClient } from '@/lib/activeClient';
import { jejakAuditClient } from '@/app/zafeb-ai/lib/api';
import { fmtDateTime } from '@/lib/receivablesPayablesStore';

export interface AuditTrailRow { id: string; user: string; action: 'Created' | 'Posted' | 'Rejected'; module: string; record: string; amount: number; timestamp: string }

export function useAuditTrail() {
  const { activeClientId, hydrated } = useActiveClient();
  const kid = activeClientId ? String(activeClientId) : null;
  const q = useQuery({
    queryKey: ['fs', 'audit-trail', kid], enabled: hydrated && !!kid,
    queryFn: async () => ((await jejakAuditClient(kid, 200)) as { trail: (Omit<AuditTrailRow, 'timestamp'> & { at: string | null })[] }).trail
      .map((t): AuditTrailRow => ({ ...t, timestamp: fmtDateTime(t.at) })),
  });
  return { trail: q.data ?? [], loading: q.isPending, error: q.error instanceof Error ? q.error.message : null };
}
