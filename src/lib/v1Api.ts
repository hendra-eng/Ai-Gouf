'use client';

// Helper fetch untuk endpoint backend berformat amplop
// {status, message, data, errors} (modules/api_response.py). Dipakai store
// Fixed Assets, Inventory, dan Tax Compliance: `createV1Api(base, event)`
// memberi get/send, dan setiap aksi tulis memancarkan `event` supaya hook
// `useV1Data` di halaman yang sama memuat ulang datanya.

import { useCallback, useEffect, useRef, useState } from 'react';

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || '';

export class ApiError extends Error {
  constructor(message: string, public code?: string, public detail?: unknown) {
    super(message);
  }
}

export type Params = Record<string, string | number | boolean | null | undefined>;

export function qs(params: Params = {}): string {
  const e = Object.entries(params).filter(([, v]) => v !== null && v !== undefined && v !== '');
  return e.length ? '?' + e.map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(String(v))}`).join('&') : '';
}

async function baca<T>(res: Response): Promise<{ data: T; message: string }> {
  const json = await res.json().catch(() => null);
  if (!res.ok || !json || json.status !== 'success') {
    const detail = json?.detail;
    const pesanDetail = typeof detail === 'string' ? detail : Array.isArray(detail) ? detail.map((d: { msg?: string }) => d?.msg).filter(Boolean).join('; ') : '';
    throw new ApiError(json?.message || pesanDetail || `Request failed (${res.status})`, json?.errors?.code, json?.errors?.detail);
  }
  return { data: json.data as T, message: json.message };
}

export function createV1Api(base: string, event: string) {
  const url = (path: string, params?: Params) => `${API_BASE_URL}${base}${path}${qs(params)}`;
  return {
    event,
    get: async <T,>(path: string, params: Params = {}, signal?: AbortSignal) =>
      (await baca<T>(await fetch(url(path, params), { cache: 'no-store', signal }))).data,
    send: async <T,>(method: 'POST' | 'PUT' | 'DELETE', path: string, body?: unknown, params: Params = {}, notify = true) => {
      const form = typeof FormData !== 'undefined' && body instanceof FormData;   // unggah file
      const res = await fetch(url(path, params), {
        method,
        headers: body === undefined || form ? undefined : { 'Content-Type': 'application/json' },
        body: body === undefined ? undefined : form ? body : JSON.stringify(body),
      });
      const hasil = await baca<T>(res);
      if (notify && typeof window !== 'undefined') window.dispatchEvent(new Event(event));
      return hasil;
    },
  };
}

const UUID = /[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}/gi;
/** Perusahaan (dan dokumen) yang disebut di key, mis. "docs:ar:<id>:2026-12-28" -> "<id>". */
const pemilik = (key: string | null) => (key ? (key.match(UUID) ?? [key]).join() : null);

/** Muat `fn` saat `key` berubah, dan muat ulang saat salah satu event modul dipancarkan. Selama key hanya berubah tanggal / filter, data lama
 *  tetap tampil sampai yang baru datang; kalau perusahaannya berganti, data lama langsung dibuang. */
export function useV1Data<T>(event: string | readonly string[], key: string | null, fn: (signal: AbortSignal) => Promise<T>, awal: T) {
  const [isi, setIsi] = useState<{ pemilik: string | null; data: T; error: string | null }>({ pemilik: null, data: awal, error: null });
  const [loading, setLoading] = useState(false);
  const [versi, setVersi] = useState(0);
  const fnRef = useRef(fn);
  fnRef.current = fn;
  const awalRef = useRef(awal);
  const refresh = useCallback(() => setVersi(v => v + 1), []);
  const daftarEvent = typeof event === 'string' ? event : event.join('|');

  useEffect(() => {
    const semua = daftarEvent.split('|');
    semua.forEach(e => window.addEventListener(e, refresh));
    return () => semua.forEach(e => window.removeEventListener(e, refresh));
  }, [daftarEvent, refresh]);

  useEffect(() => {
    if (!key) {
      setIsi({ pemilik: null, data: awalRef.current, error: null });
      setLoading(false);
      return;
    }
    const ctrl = new AbortController();
    const punya = pemilik(key);
    setLoading(true);
    fnRef.current(ctrl.signal)
      .then(data => { if (!ctrl.signal.aborted) setIsi({ pemilik: punya, data, error: null }); })
      .catch(e => {
        if (ctrl.signal.aborted || (e as Error).name === 'AbortError') return;
        setIsi(x => ({ pemilik: punya, data: x.pemilik === punya ? x.data : awalRef.current, error: (e as Error).message || 'Failed to load data.' }));
      })
      .finally(() => { if (!ctrl.signal.aborted) setLoading(false); });
    return () => ctrl.abort();
  }, [key, versi]);

  const cocok = isi.pemilik === pemilik(key);
  return { data: cocok ? isi.data : awalRef.current, loading: !!key && (loading || !cocok), error: cocok ? isi.error : null, refresh };
}
