export type ImportModule='sales'|'purchase'|'bank-cash'|'journal-entry'|'other';
export const templates:Record<ImportModule,string[]>={
 'sales':['reference','date','customer','amount'],
 'purchase':['reference','date','vendor','amount'],
 'bank-cash':['reference','date','account','money_in','money_out'],
 'journal-entry':['reference','date','account','description','debit','credit'],
 'other':['reference','date','account','description','debit','credit']
};
export type PreviewRow={line:number;values:Record<string,string>;issues:string[]};
export function parseCsv(source:string):string[][]{
 const rows:string[][]=[];let row:string[]=[],field='',quoted=false,closed=false;
 const s=source.replace(/^\uFEFF/,'');
 for(let i=0;i<s.length;i++){
  const ch=s[i];
  if(quoted){if(ch==='"'){if(s[i+1]==='"'){field+='"';i++;}else{quoted=false;closed=true;}}else field+=ch;continue;}
  if(ch==='"'&&!field&&!closed){quoted=true;continue;}
  if(ch===','){row.push(field);field='';closed=false;continue;}
  if(ch==='\n'||ch==='\r'){if(ch==='\r'&&s[i+1]==='\n')i++;row.push(field);rows.push(row);row=[];field='';closed=false;continue;}
  if(closed||ch==='"')throw new Error('Malformed quoted CSV field');
  field+=ch;
 }
 if(quoted)throw new Error('Unclosed quoted CSV field');
 if(field||row.length||closed){row.push(field);rows.push(row);}
 return rows.filter(r=>r.some(v=>v.trim()));
}
function cents(v:string):bigint|null{
 if(!/^\d{1,20}(\.\d{1,2})?$/.test(v||'0'))return null;
 const [a,b='']= (v||'0').split('.');return BigInt(a)*BigInt(100)+BigInt(b.padEnd(2,'0'));
}
function validDate(v:string){if(!/^\d{4}-\d{2}-\d{2}$/.test(v))return false;const d=new Date(v+'T00:00:00Z');return !isNaN(d.valueOf())&&d.toISOString().slice(0,10)===v;}
export function preflight(source:string,module:ImportModule):PreviewRow[]{
 const rows=parseCsv(source);if(rows.length<2)throw new Error('CSV needs a header and at least one data row');
 if(rows.length>2001)throw new Error('Maximum 2,000 rows per preview');
 const header=rows[0].map(v=>v.trim().toLowerCase());
 if(new Set(header).size!==header.length)throw new Error('Duplicate CSV header');
 const missing=templates[module].filter(c=>!header.includes(c));if(missing.length)throw new Error('Missing columns: '+missing.join(', '));
 const groups=new Map<string,{rows:PreviewRow[];d:bigint;c:bigint;dates:Set<string>}>();
 const result=rows.slice(1).map((r,index)=>{
  const values=Object.fromEntries(header.map((k,i)=>[k,(r[i]||'').trim()])),issues:string[]=[];
  if(r.length!==header.length)issues.push('Column count differs from header');
  if(!values.reference)issues.push('Reference is required');
  if(!validDate(values.date))issues.push('Use a valid YYYY-MM-DD date');
  const item={line:index+2,values,issues};
  if(module==='sales'||module==='purchase'){
   if(!values[module==='sales'?'customer':'vendor'])issues.push('Party is required');
   const a=cents(values.amount);if(a===null||a<=BigInt(0))issues.push('Amount must be positive; use decimal point without separators');
  }else{
   if(!values.account)issues.push('Account is required');
   const d=cents(values[module==='bank-cash'?'money_in':'debit']),c=cents(values[module==='bank-cash'?'money_out':'credit']);
   if(d===null||c===null||(d>BigInt(0))===(c>BigInt(0)))issues.push('Enter exactly one positive amount, maximum 2 decimals');
   const k=values.reference.toLowerCase();
   if(module!=='bank-cash'&&k){
    const g=groups.get(k)||{rows:[],d:BigInt(0),c:BigInt(0),dates:new Set<string>()};
    g.rows.push(item);g.d+=d??BigInt(0);g.c+=c??BigInt(0);g.dates.add(values.date);groups.set(k,g);
   }
  }
  return item;
 });
 if(module==='journal-entry'||module==='other'){
  groups.forEach(g=>{if(g.rows.length<2||g.d!==g.c||g.d===BigInt(0))g.rows.forEach(r=>r.issues.push('Journal reference does not balance'));if(g.dates.size>1)g.rows.forEach(r=>r.issues.push('Reference has inconsistent dates'));});
 }else{
  const seen=new Map<string,PreviewRow[]>();
  result.forEach(r=>{const v=r.values;const k=(module==='bank-cash'?[v.reference,v.date,v.account,v.money_in,v.money_out]:[v.reference,v[module==='sales'?'customer':'vendor']]).join('|').toLowerCase();seen.set(k,[...(seen.get(k)||[]),r]);});
  seen.forEach(g=>{if(g.length>1)g.forEach(r=>r.issues.push('Possible duplicate within this file'));});
 }
 return result;
}
