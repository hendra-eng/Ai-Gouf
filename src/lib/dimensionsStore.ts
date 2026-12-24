// Data layer dimensi (cabang, departemen, proyek, cost center): backend/modules/financial_statements/dimensi_v1.py

import { useQuery } from '@tanstack/react-query';

const URL_DIM = `${process.env.NEXT_PUBLIC_API_BASE_URL || ''}/api/v1/management/dimensions`;

export type DimensionKey = 'branch' | 'department' | 'project' | 'cost_center';
export type Dimensions = Record<DimensionKey, string>;
export const DIMENSION_LABEL: Dimensions = { branch: 'Branch', department: 'Department', project: 'Project', cost_center: 'Cost center' };
export const DIMENSION_KEYS = Object.keys(DIMENSION_LABEL) as DimensionKey[];
export const emptyDimensions = (): Dimensions => ({ branch: '', department: '', project: '', cost_center: '' });
type Source = { [K in DimensionKey]?: string | null };
/** Dimensi dokumen yang sudah tersimpan -> isian formulir. */
export const dimensionsFrom = (x?: Source | null): Dimensions =>
  ({ branch: x?.branch ?? '', department: x?.department ?? '', project: x?.project ?? '', cost_center: x?.cost_center ?? '' });
/** Isian formulir -> payload (kosong = null). */
export const dimensionsPayload = (d: Dimensions) =>
  Object.fromEntries(DIMENSION_KEYS.map(k => [k, d[k].trim() || null])) as Record<DimensionKey, string | null>;

export interface DimensionValue { name: string; is_active: boolean }
export interface DimensionType { key: DimensionKey; label: string; values: DimensionValue[] }

export interface TagFilter {
  dimension: DimensionKey; start: string; end: string; state: 'untagged' | 'tagged' | 'all';
  value?: string; source?: string; account?: string; search?: string;
}
export interface TagTotals { lines: number; income: number; expense: number; sources: { source: string; lines: number; amount: number }[] }
export interface TagLine {
  journal_key: string; line_key: string; source: string; number: string | null; date: string; description: string | null; party: string | null;
  account_code: string; account_name: string; section: string; amount: number; locked: boolean; dimensions: Record<DimensionKey, string | null>;
}
export interface TagLines {
  period: TagTotals; untagged: TagTotals; matched: TagTotals; locked_lines: number; accounts: { code: string; name: string }[];
  page: number; page_size: number; can_edit: boolean; items: TagLine[];
}
export interface TagResult { changed: number; unchanged: number; skipped_locked: number; value: string | null }
export interface TagHistory { batch_id: string; dimension: DimensionKey; value: string | null; lines: number; documents: number; reason: string | null; by_name: string | null; created_at: string }

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${URL_DIM}${path}`, { cache: 'no-store', ...init });
  const json = await res.json().catch(() => null);
  if (!res.ok || json?.status !== 'success') throw new Error(json?.message || (typeof json?.detail === 'string' ? json.detail : `Request failed (${res.status})`));
  return json.data as T;
}
const send = <T,>(path: string, method: 'POST' | 'PUT', body: object) => call<T>(path, { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
const q = (p: object) => `?${new URLSearchParams(Object.entries(p).filter(([, v]) => v !== undefined && v !== '' && v !== null).map(([k, v]) => [k, String(v)]))}`;

export const fetchDimensions = (id: string) => call<{ dimensions: DimensionType[]; can_edit: boolean }>(q({ management_client_id: id }));
export const saveDimensionValue = (id: string, dimension: DimensionKey, name: string, is_active: boolean) =>
  send<{ dimensions: DimensionType[] }>('', 'PUT', { management_client_id: id, dimension, name, is_active });
export const fetchTagLines = (id: string, f: TagFilter, page: number, page_size: number) => call<TagLines>(`/lines${q({ management_client_id: id, ...f, page, page_size })}`);
export const assignDimension = (id: string, body: { filter: TagFilter; value: string | null; lines: { journal_key: string; line_key: string }[] | null; expected_lines: number; skip_locked: boolean; reason?: string | null }) =>
  send<TagResult>('/assign', 'POST', { management_client_id: id, ...body, filter: { ...body.filter, value: body.filter.value || null, source: body.filter.source || null, account: body.filter.account || null, search: body.filter.search || null } });
export const fetchTagHistory = (id: string) => call<{ items: TagHistory[] }>(`/history${q({ management_client_id: id })}`);

/** Pilihan dimensi klien; dipakai semua formulir (satu permintaan bersama). */
export function useDimensions(clientId: string | null | undefined) {
  return useQuery({ queryKey: ['dimensions', clientId], queryFn: () => fetchDimensions(clientId!), enabled: !!clientId, staleTime: 60_000, retry: false });
}
