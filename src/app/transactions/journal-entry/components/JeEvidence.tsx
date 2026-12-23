'use client';
import { useEffect,useState,useRef } from 'react';
import { Paperclip, Download } from 'lucide-react';
import { attachmentUrl,jeControl,type JeEvidence as Evidence } from '@/lib/jeControls';
import { useAuth } from '@/lib/auth';
import { jeRoleLevel } from '@/lib/journalEntryStore';
import { toast } from 'sonner';

export default function JeEvidence({id}:{id:string}) {
  const {user}=useAuth();
  const [rows,setRows]=useState<Evidence[]>([]);
  const [error,setError]=useState('');
  const [loading,setLoading]=useState(true);
  const [busy,setBusy]=useState(false);
  const fileRef=useRef<HTMLInputElement>(null);
  useEffect(()=>{
    let live=true;setRows([]);setLoading(true);setError('');
    jeControl<Evidence[]>('/attachments/'+id).then(r=>{if(live)setRows(r);}).catch(e=>{if(live)setError(e.message);}).finally(()=>{if(live)setLoading(false);});
    return ()=>{live=false;};
  },[id]);
  async function upload(file:File) {
    setBusy(true);setError('');
    try{
      const form=new FormData();form.append('file',file);
      await jeControl('/attachments/'+id,'POST',form);
      setRows(await jeControl<Evidence[]>('/attachments/'+id));toast.success('Evidence attached.');
    }catch(e){setError(e instanceof Error?e.message:'Upload failed.');}
    finally{setBusy(false);if(fileRef.current)fileRef.current.value='';}
  }
  return <section className="mt-3 rounded-lg border border-neutral-200 bg-white p-3 text-xs">
    <div className="flex items-center justify-between gap-2">
      <h4 data-zafeb-type="subsection-title" className="flex items-center gap-1.5 font-semibold text-neutral-900"><Paperclip size={14}/> Supporting evidence ({rows.length})</h4>
      {jeRoleLevel(user?.role)>=3 && <button disabled={busy} onClick={()=>fileRef.current?.click()} className="rounded border px-2 py-1 font-semibold hover:bg-neutral-100 disabled:opacity-50">{busy?'Uploading…':'Attach file'}</button>}
      <input ref={fileRef} type="file" className="hidden" accept=".pdf,.png,.jpg,.jpeg,.xlsx,.docx" onChange={e=>{const f=e.target.files?.[0];if(f)void upload(f);}}/>
    </div>
    {error && <p className="mt-2 text-red-700">{error}</p>}
    {loading ? <p className="mt-2 text-neutral-500">Loading…</p> : !rows.length && <p className="mt-2 text-neutral-500">No invoice, contract or supporting document attached.</p>}
    {rows.map(r=><a key={r.id} href={attachmentUrl(r.id)} className="mt-2 flex items-center justify-between gap-2 rounded border border-neutral-200 px-2 py-2 hover:bg-neutral-50"><span className="min-w-0 break-all">{r.filename}<span className="ml-2 text-neutral-500">{Math.ceil(r.size/1024)} KB</span></span><Download size={14} className="shrink-0"/></a>)}
    <p className="mt-2 text-[10px] text-neutral-500">PDF, images, Excel or Word · max 10 MB per file</p>
  </section>;
}
