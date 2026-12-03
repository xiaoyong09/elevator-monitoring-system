import { useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { api } from './api';
import type { Property, Row } from './api';
import { Empty, Field, Message, useLoad, useMutation } from './ui';

const names:Record<string,string>={DRAFT:'异常草稿，待补证提交',REVIEW:'待独立核实',CONFIRMED:'原因已核实，仍需实际检查',RETURNED:'核实未通过，需重新处理',WITHDRAWN:'报告已撤回'};
const time=(v:unknown)=>v?new Date(String(v)).toLocaleString('zh-CN'):'—';
type History={records:Row[];total:number;pageSize:number};
export function PatrolExceptions({property,point,userId,canReport,onChange}:{property:Property;point:Row;userId:string;canReport:boolean;onChange:()=>void}){
  const [open,setOpen]=useState(false),[creating,setCreating]=useState(false),[page,setPage]=useState(0),[revision,setRevision]=useState(0),[error,setError]=useState(''),[busy,setBusy]=useState(false);
  const base=`/properties/${property.id}/patrol-exceptions`,mutate=useMutation();
  const {data,error:loadError}=useLoad<History>(open?`${base}?itemId=${String(point.id)}&page=${page}`:null,revision);
  const refresh=()=>{setRevision(v=>v+1);onChange()};
  async function action(row:Row,action:string){
    const note=window.prompt(action==='submit'?'请确认原原因、凭证和全部照片后填写提交说明。':action==='confirm'?'请填写独立核实过程、证据及后续责任安排。确认原因不会豁免巡视。':action==='return'?'请填写证据不足或需重新处理的原因。':'请说明撤回原因，原报告与照片保留。');
    if(!note?.trim())return;setError('');setBusy(true);
    try{await mutate(`${base}/${String(row.id)}/${action}`,{version:row.version,note,manifestSha256:row.manifestSha256});refresh()}catch(e){setError((e as Error).message)}finally{setBusy(false)}
  }
  return <details className="patrol-exceptions" open={open} onToggle={e=>setOpen(e.currentTarget.open)}><summary>不可检查 / 不适用报告与证据</summary><p className="form-note">原因核实与实际检查分别记录。原应查、期限、问题整改和提醒继续保留；不适用报告不自动豁免任何检查项。</p><Message error={error||loadError}/>{open&&<>
    {canReport&&<button className="secondary compact" disabled={busy||creating} onClick={()=>setCreating(true)}>报告巡视异常</button>}
    {creating&&<ExceptionDraft base={base} point={point} onClose={()=>setCreating(false)} onDone={()=>{setCreating(false);setPage(0);refresh()}}/>}
    {data?.records.map(row=>{const own=row.requested_by===userId,admin=['MANAGER','HQ'].includes(property.role_code)&&!own&&point.assignee_id!==userId;return <article className="patrol-exception" key={String(row.id)}>
      <h5>{row.kind==='BLOCKED'?'暂时无法检查':'认为标准不适用'} · {names[String(row.status)]}</h5>
      <p>{String(row.reporter_name)} · 报告 {time(row.created_at)}{row.submitted_at!=null?` · 提交 ${time(row.submitted_at)}`:''}</p>
      <p>现场原因：{String(row.reason)}</p><p>凭证编号 / 联系来源：{String(row.reference)}</p><p>替代核实依据：{String(row.evidence)}</p><p>后续责任与安排：{String(row.follow_up)}</p>
      {row.no_photo_reason!==''&&<p>无法拍照原因：{String(row.no_photo_reason)}</p>}
      {row.inspected===true?<p className="form-note">该点位已有实际补查，原异常与核实历史保留；独立复核另见检查记录。</p>:row.sourceCurrent!==true&&<p className="form-note">原安排已变化或取消，此报告仅供追溯，不能再确认旧原因。</p>}
      <div className="cleaning-photo-gallery">{(row.photos as Row[]).map(photo=>{const url=`/api${base}/${String(row.id)}/photos/${String(photo.id)}`;return <figure key={String(photo.id)}><a href={url} target="_blank" rel="noreferrer"><img src={url} loading="lazy" alt="巡视异常凭证照片"/></a><figcaption>{String(photo.note)} · {time(photo.created_at)}</figcaption></figure>})}</div>
      {own&&row.status==='DRAFT'&&row.sourceCurrent===true&&<ExceptionPhoto base={`${base}/${String(row.id)}/photos`} onDone={refresh}/>}
      <div className="action-buttons">{own&&row.status==='DRAFT'&&row.sourceCurrent===true&&<button className="primary compact" disabled={busy} onClick={()=>action(row,'submit')}>提交异常核实</button>}{own&&['DRAFT','REVIEW'].includes(String(row.status))&&<button className="secondary compact" disabled={busy} onClick={()=>action(row,'withdraw')}>撤回异常报告</button>}{admin&&row.status==='REVIEW'&&<>{row.sourceCurrent===true&&<button className="primary compact" disabled={busy} onClick={()=>action(row,'confirm')}>独立确认原因</button>}<button className="secondary compact" disabled={busy} onClick={()=>action(row,'return')}>退回异常报告</button></>}</div>
      {row.decided_at!=null&&<p className="patrol-receipt">{String(row.decider_name)} · {time(row.decided_at)} · 核实 / 撤回说明：{String(row.decision_note)}</p>}
    </article>})}
    {data&&!data.records.length&&<Empty>暂无正式异常报告</Empty>}<div className="section-actions"><span>异常报告 {data?.total??0} 份 · 第{page+1}页</span><div className="action-buttons"><button className="secondary compact" disabled={page===0} onClick={()=>setPage(v=>v-1)}>上一页异常</button><button className="secondary compact" disabled={!data||(page+1)*data.pageSize>=data.total} onClick={()=>setPage(v=>v+1)}>下一页异常</button><button className="secondary compact" onClick={refresh}>刷新异常记录</button></div></div>
  </>}</details>;
}
function ExceptionDraft({base,point,onClose,onDone}:{base:string;point:Row;onClose:()=>void;onDone:()=>void}){
  const [busy,setBusy]=useState(false),[error,setError]=useState(''),mutate=useMutation();
  async function submit(event:FormEvent<HTMLFormElement>){event.preventDefault();const form=new FormData(event.currentTarget);setBusy(true);setError('');try{await mutate(base,{itemId:point.id,itemVersion:point.version,kind:form.get('kind'),reason:form.get('reason'),reference:form.get('reference'),evidence:form.get('evidence'),followUp:form.get('followUp'),noPhotoReason:form.get('noPhotoReason')});onDone()}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
  return <form className="patrol-exception-form" onSubmit={submit}><Field label="异常类型"><select name="kind"><option value="BLOCKED">暂时无法检查</option><option value="NOT_APPLICABLE">认为标准不适用，需独立核实</option></select></Field><Field label="巡视异常现场原因"><textarea name="reason" required maxLength={2000} rows={2}/></Field><Field label="异常凭证编号或联系来源"><input name="reference" required maxLength={200}/></Field><Field label="异常替代核实依据"><textarea name="evidence" required maxLength={2000} rows={2}/></Field><Field label="异常后续责任与安排"><textarea name="followUp" required maxLength={2000} rows={2}/></Field><Field label="无法拍照原因（有照片可留空）"><textarea name="noPhotoReason" maxLength={2000} rows={2}/></Field><p className="form-note">先保存原说明，再补充最多6张必要照片并提交。无法安全拍照时说明原因及替代凭证。原说明固定，填写有误请撤回另报；本入口不替代隐患报事或应急联系。</p><Message error={error}/><div className="action-buttons"><button type="button" className="secondary" onClick={onClose}>取消填写异常</button><button className="primary" disabled={busy}>保存异常草稿</button></div></form>;
}
function ExceptionPhoto({base,onDone}:{base:string;onDone:()=>void}){
  const [busy,setBusy]=useState(false),[error,setError]=useState(''),pending=useRef<{signature:string;key:string}|null>(null);
  async function submit(event:FormEvent<HTMLFormElement>){event.preventDefault();const element=event.currentTarget,form=new FormData(element),file=form.get('photo') as File,note=String(form.get('note'));if(!file.size)return;setBusy(true);setError('');try{
    const hash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',await file.arrayBuffer()))).map(x=>x.toString(16).padStart(2,'0')).join('');const signature=base+hash+note;if(pending.current?.signature!==signature)pending.current={signature,key:crypto.randomUUID()};
    const body=new FormData();body.append('metadata',new Blob([JSON.stringify({note})],{type:'application/json'}));body.append('file',file);await api(base,{method:'POST',headers:{'Idempotency-Key':pending.current.key},body});pending.current=null;element.reset();onDone();
  }catch(e){setError((e as Error).message)}finally{setBusy(false)}}
  return <form className="patrol-exception-photo" onSubmit={submit}><Field label="异常凭证照片"><input type="file" name="photo" accept="image/jpeg,image/png" capture="environment" required disabled={busy}/></Field><Field label="异常照片内容与来源说明"><input name="note" required maxLength={2000} disabled={busy}/></Field><Message error={error}/><button className="secondary compact" disabled={busy}>保存异常照片</button></form>;
}
