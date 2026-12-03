import { useState } from 'react';
import type { FormEvent } from 'react';
import type { Property, Reference, Task } from './api';
import { Field, Message, useMutation } from './ui';

export function SafetyReviewer({task,property,reference,onDone}:{task:Task;property:Property;reference:Reference|null;onDone:()=>Promise<void>}){
  const [reviewer,setReviewer]=useState(''),[note,setNote]=useState(''),[error,setError]=useState(''),[busy,setBusy]=useState(false),mutate=useMutation();
  if(task.category!=='SAFETY'||task.severity!=='CRITICAL')return null;
  const canAssign=['MANAGER','HQ'].includes(property.role_code)&&task.status==='REVIEW';
  const candidates=reference?.people.filter(p=>['MANAGER','SUPERVISOR','HQ'].includes(p.role_code)&&![task.assignee_id,task.submitted_by,task.inspection_inspector_id].includes(p.id));
  async function submit(event:FormEvent){event.preventDefault();setBusy(true);setError('');try{await mutate(`/properties/${property.id}/tasks/${task.id}/safety-reviewer`,{version:task.version,reviewerId:reviewer,note});setNote('');await onDone()}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
  return <section className="safety-review-panel"><h4>重大安全隐患独立复核</h4><p>指定复核人：<strong>{task.safety_reviewer_name||'尚未指定'}</strong></p><p className="form-note">需独立于处理人、实际提交人及原检查人。待验收时由店长或总部确认专业适任性并指定；返工后需重新指定。系统岗位授权不代替专业资质核验。</p>{canAssign&&<form onSubmit={submit}>{candidates?.length===0&&<p className="message">当前没有符合独立条件的管理人员，请先核对人员授权与现场责任。</p>}<Field label="指定独立复核人"><select required value={reviewer} onChange={e=>setReviewer(e.target.value)}><option value="">请选择有权的独立管理人员</option>{candidates?.map(p=><option key={p.id} value={p.id}>{p.display_name}</option>)}</select></Field><Field label="复核人指定依据"><textarea required maxLength={2000} rows={2} value={note} onChange={e=>setNote(e.target.value)} placeholder="记录资格核对、现场责任与指定依据"/></Field><Message error={error}/><button className="secondary" disabled={busy||!reviewer||!note.trim()}>确认指定复核人</button></form>}</section>;
}
