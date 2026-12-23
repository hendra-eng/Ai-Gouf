// Accept plain integer, up to 2 decimal digits, or Indonesian grouping.
export function parseCashAmount(raw:string):number {
  const s=raw.trim();
  if(!s)return 0;
  let normalized:string;
  if(/^\d{1,3}(\.\d{3})+(,\d{1,2})?$/.test(s))normalized=s.replace(/\./g,'').replace(',','.');
  else if(/^\d+(?:[.,]\d{1,2})?$/.test(s))normalized=s.replace(',','.');
  else return NaN;
  const n=Number(normalized);
  return Number.isFinite(n)&&n>=0&&n<=Number.MAX_SAFE_INTEGER/100?Math.round(n*100)/100:NaN;
}
