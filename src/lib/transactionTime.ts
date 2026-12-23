// Accounting dates are calendar dates; audit times are instants. Never parse
// a YYYY-MM-DD as a UTC midnight and then display it in another timezone.
const months=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
export function formatAccountingDate(iso?: string|null):string {
  const m=/^(\d{4})-(\d{2})-(\d{2})$/.exec(iso||'');
  if (!m) return '—';
  const mo=Number(m[2]), day=Number(m[3]);
  if(mo<1||mo>12||day<1||day>31)return '—';
  return `${m[3]} ${months[mo-1]} ${m[1]}`;
}
// Explicit offset is required for audit times; do not guess legacy naive data.
export function formatAuditTime(iso?:string|null, zone?:string):string {
  if(!iso)return '—';
  if(!/(?:Z|[+-]\d{2}:?\d{2})$/i.test(iso))return iso.replace('T',' ').slice(0,19)+' (timezone unknown)';
  const d=new Date(iso);
  if(!Number.isFinite(d.getTime()))return '—';
  return new Intl.DateTimeFormat('en-GB',{day:'2-digit',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit',hourCycle:'h23',timeZoneName:'short',...(zone?{timeZone:zone}:{})}).format(d);
}
