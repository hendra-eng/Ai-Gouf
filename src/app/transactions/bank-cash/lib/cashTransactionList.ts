import type { BcTransaction } from '@/lib/bankCashStore';
export function cashListFilter(rows:BcTransaction[], f:{search:string;status:string;direction:string;account:string;descending:boolean}) {
  const q=f.search.trim().toLowerCase();
  return rows.filter(t=>(f.status==='all'||t.status===f.status)&&(f.direction==='all'||t.direction===f.direction)&&(f.account==='all'||t.bank_coa_id===f.account)&&(!q||[t.tx_number,t.journal_voucher_no,t.reversal_voucher_no,t.counterparty,t.description,t.reference,t.bank_account_name,t.bank_account_code,...t.lines.map(l=>l.invoice_no)].some(v=>(v||'').toLowerCase().includes(q))))
    .sort((a,b)=>(f.descending?-1:1)*(a.tx_date.localeCompare(b.tx_date)||a.tx_number.localeCompare(b.tx_number)));
}
export function cashListCsv(rows:BcTransaction[]) {
  // Protect text cells from spreadsheet formula injection, without modifying numeric amounts.
  const cell=(v:unknown)=>{let s=String(v??'');if(typeof v==='string'&&/^[\s]*[=+@-]/.test(s))s="'"+s;return '"'+s.replace(/"/g,'""')+'"'};
  return [['Transaction No.','Journal No.','Reversal Journal No.','Date','Direction','Party','Reference','Bank Account','Amount (IDR)','Status','Created By','Created At (ISO)','Approved By','Approved At (ISO)','Posted By','Posted At (ISO)','Reversal Date'],
    ...rows.map(t=>[t.tx_number,t.journal_voucher_no,t.reversal_voucher_no,t.tx_date,t.direction,t.counterparty,t.reference,t.bank_account_name,t.amount,t.status,t.created_by_name,t.created_at,t.approved_by_name,t.approved_at,t.posted_by_name,t.posted_at,t.reversal_date])].map(r=>r.map(cell).join(',')).join('\r\n');
}
