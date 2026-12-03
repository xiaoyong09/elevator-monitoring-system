import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { api } from './api';
import { Empty, Field, Message, useLoad } from './ui';

type Photo={id:string;size_bytes:number;sha256:string;note:string;created_at:string;uploaded_by:string;uploader_name:string};
type Seal={id:string;version:number;status:string;photo_count:number;manifest_sha256:string};
type Data={records:Photo[];seals:Seal[];canUpload:boolean;ownerVersion:number;ownerStatus:string;manifestSha256:string};
type Props={base:string;kind:'found-acceptances'|'identity-reviews';ownerId:string;onManifest?:(hash:string|null)=>void;allowUpload?:boolean};
export function LinenEvidencePhotos({base,kind,ownerId,onManifest,allowUpload=true}:Props){
  const path=base+'/review-evidence/'+kind+'/'+ownerId;
  const [revision,setRevision]=useState(0),[error,setError]=useState(''),[busy,setBusy]=useState(false),[selected,setSelected]=useState<Photo|null>(null),[file,setFile]=useState<File|null>(null);
  const {data,error:loadError}=useLoad<Data>(path,revision),pending=useRef<{file:File;note:string;key:string}|null>(null);
  const callback=useRef(onManifest);callback.current=onManifest;
  useEffect(()=>{callback.current?.(data?.manifestSha256||null);return()=>callback.current?.(null)},[data]);
  async function upload(e:FormEvent<HTMLFormElement>){e.preventDefault();if(!file||!data)return;setBusy(true);setError('');const note=String(new FormData(e.currentTarget).get('note')||'');try{
    if(!pending.current||pending.current.file!==file||pending.current.note!==note)pending.current={file,note,key:crypto.randomUUID()};
    const form=new FormData();form.append('file',file);form.append('metadata',new Blob([JSON.stringify({version:data.ownerVersion,note})],{type:'application/json'}));
    await api(path,{method:'POST',headers:{'Idempotency-Key':pending.current.key},body:form});pending.current=null;setFile(null);setRevision(v=>v+1);
  }catch(e){setError((e as Error).message)}finally{setBusy(false)}}
  return <section className="space-top linen-photo-evidence" data-evidence-owner={ownerId}><h4>验收凭证照片</h4><p>每份申请最多12张JPEG/PNG，单张不超过8MB。保存为去除附带信息的照片副本；原文件名和原文件不保存。照片不能代替现场身份、质量核对或凭单验真。</p><button type="button" className="secondary compact" disabled={busy} onClick={()=>{setSelected(null);setRevision(v=>v+1)}}>刷新凭证照片</button><Message error={error||loadError}/>
    {data&&<><p className="linen-note">{data.ownerStatus==='REVIEW'?'待复核期间仅申请人可追加；决定时固定当前照片清单。':'原决定已结束，照片清单已固定，不能追加或覆盖。'}{data.seals.length>0?' 最终决定已保存附件清单。':''}</p>
      <div className="linen-photo-list">{data.records.map(p=><article className="linen-receipt" key={p.id} data-evidence-photo={p.id}><strong>{p.note}</strong><p>{new Date(p.created_at).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai'})} · {p.uploader_name}<br/>上传账号：{p.uploaded_by} · {Math.ceil(p.size_bytes/1024)} KB</p><button type="button" className="secondary compact" onClick={()=>setSelected(p)}>查看凭证照片</button></article>)}</div>
      {!data.records.length&&<Empty>本申请尚无凭证照片。</Empty>}
      {data.seals.map(s=><p className="form-note" key={s.id} data-evidence-seal={s.version}>第{s.version}次决定固定 {s.photo_count} 张照片。</p>)}
      {selected&&<PhotoPreview path={path+'/'+selected.id} note={selected.note} onClose={()=>setSelected(null)}/>}
      {allowUpload&&data.canUpload&&<form onSubmit={upload} className="panel space-top"><Field label="选择验收凭证照片"><input key={revision} type="file" accept="image/jpeg,image/png" required onChange={e=>{const f=e.target.files?.[0]||null;setFile(f);setError('');if(f&&f.size>8*1024*1024){setError('照片不超过8MB');setFile(null)}}}/></Field><Field label="凭证照片内容与来源说明"><textarea name="note" required maxLength={2000} rows={2}/></Field><p>保存后不能删除或替换；如传错，请撤回本申请后重新申请，原记录保留。</p><button type="submit" className="primary compact" disabled={busy||!file}>{busy?'正在保存照片…':'保存凭证照片'}</button></form>}
    </>}
  </section>;
}
function PhotoPreview({path,note,onClose}:{path:string;note:string;onClose:()=>void}){
  const [url,setUrl]=useState(''),[error,setError]=useState('');
  useEffect(()=>{const controller=new AbortController();let created='';setUrl('');setError('');(async()=>{try{const r=await fetch('/api'+path,{credentials:'same-origin',signal:controller.signal});if(!r.ok){if(r.status===403)window.dispatchEvent(new Event('ops-permissions-changed'));if(r.status===401)window.dispatchEvent(new Event('ops-session-expired'));throw new Error((await r.json()).message||'照片读取失败')}const blob=await r.blob();if(controller.signal.aborted)return;created=URL.createObjectURL(blob);setUrl(created)}catch(e){if(!controller.signal.aborted)setError((e as Error).message)}})();return()=>{controller.abort();if(created)URL.revokeObjectURL(created)}},[path]);
  return <div className="linen-photo-preview"><Message error={error}/>{url&&<img src={url} alt={'凭证照片：'+note}/>}<button type="button" className="secondary compact" onClick={onClose}>收起凭证照片</button></div>;
}
