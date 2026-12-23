export type TxModule = 'sales'|'purchase'|'bank-cash'|'journal-entry'|'other'|'bank-feed';
export type TxRecord={module:TxModule;id:string;number:string;journal_voucher_no?:string|null;reversal_voucher_no?:string|null;day:string|null;reference:string|null;party:string|null;description:string|null;amount:number;currency:string;status:string};
export type Preference={id:string;name:string;payload:Record<string,unknown>;updated_at:string};
export type SharedLayout={id:string;name:string;accounts:string[];created_by:string};
export async function advanced<T>(path:string,method='GET',body?:unknown,signal?:AbortSignal):Promise<T>{
 const res=await fetch((process.env.NEXT_PUBLIC_API_BASE_URL||'')+'/api/v1/transactions/advanced'+path,{method,body:body===undefined?undefined:JSON.stringify(body),headers:body===undefined?undefined:{'Content-Type':'application/json'},credentials:'include',cache:'no-store',signal});
 const json=await res.json().catch(()=>null);
 if(!res.ok||json?.status!=='success')throw new Error(typeof json?.detail==='string'?json.detail:json?.message||'Transaction workspace request failed');
 return json.data as T;
}
export const companyQuery=(id:string)=>'?'+new URLSearchParams({management_client_id:id});
