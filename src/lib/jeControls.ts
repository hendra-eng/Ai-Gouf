const base = (process.env.NEXT_PUBLIC_API_BASE_URL || '') + '/api/v1/transactions/journal-entries/controls';
export const attachmentUrl = (id:string) => base+'/attachment/'+encodeURIComponent(id);
export async function jeControl<T>(path:string, method='GET', data?:unknown):Promise<T> {
  const isFile = data instanceof FormData;
  const res=await fetch(base+path,{method,cache:'no-store',headers:data && !isFile ? {'Content-Type':'application/json'}:undefined,
    body:data ? isFile ? data : JSON.stringify(data):undefined});
  const json=await res.json().catch(()=>null);
  if(!res.ok || json?.status!=='success') throw new Error(json?.message || (typeof json?.detail==='string' ? json.detail : 'Journal control request failed.'));
  return json.data as T;
}
export interface JeEvidence {id:string;filename:string;size:number;created_at:string}
export interface JeMonth {month:string;locked:boolean;reason:string;updated_at:string}
export interface JeSchedule {id:string;name:string;kind:'recurring'|'reversal';source:string;next_date:string;end_date:string;enabled:boolean;error:string|null}
