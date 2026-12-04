import { CleaningServiceExceptions } from './CleaningServiceExceptions';
import { useState } from 'react';
import type { FormEvent } from 'react';
import type { Property, Row, Task, User } from './api';
import { useTaskAction } from './TaskActionRecovery';
import { InspectionRecoveryPanel,useInspectionRecovery } from './InspectionRecovery';
import { Field, Message, useLoad, useMutation } from './ui';
import { InspectionForm, InspectionRecordContent } from './Inspections';
import { RoomSupplies } from './RoomSupplies';
import type { InspectionTemplate } from './Inspections';

type Job={cleaning_type:string;source_reference:string;round_number:number;started_at:string|null;started_by:string|null;active:boolean;self_template_snapshot:InspectionTemplate;spot_template_snapshot:InspectionTemplate;acceptance_snapshot:{reviewerName:string;acceptedAt:string;note:string}|null};
type State={job:Job|null;checks:Row[];acceptanceBlockers:string[];submissionBlockers:string[];findings:Row[];historyTruncated?:boolean};
const types:Record<string,string>={CHECKOUT:'退房清洁',STAYOVER:'续住清洁',DEEP:'深度清洁',PUBLIC:'公区清洁'};
const time=(v:unknown)=>v?new Date(String(v)).toLocaleString('zh-CN'):'—';

export function CleaningTask({task,property,user,onDone,onOpenTask}:{task:Task;property:Property;user:User;onDone:()=>Promise<void>;onOpenTask:(id:string)=>void}){
  const base=`/properties/${property.id}/tasks/${task.id}/cleaning`,manager=['MANAGER','SUPERVISOR','HQ'].includes(property.role_code);
  const {data,error}=useLoad<State>(base,task.version);
  const {data:templates,error:templateError}=useLoad<(InspectionTemplate&{state:string})[]>(manager&&data&&!data.job?`/properties/${property.id}/catalog/templates`:null);
  const [errorMessage,setError]=useState(''),[busy,setBusy]=useState(false),[mode,setMode]=useState<'SELF'|'SPOT'|null>(null);
  const mutate=useMutation(),job=data?.job,ended=['CLOSED','CANCELLED'].includes(task.status);
  async function setup(event:FormEvent<HTMLFormElement>){
    event.preventDefault();const form=new FormData(event.currentTarget);setBusy(true);setError('');
    try{await mutate(base,{version:task.version,cleaningType:form.get('type'),sourceReference:form.get('source'),selfTemplateId:form.get('self'),spotTemplateId:form.get('spot')});await onDone()}catch(e){setError((e as Error).message)}finally{setBusy(false)}
  }
  const recovery=useTaskAction(user,property,task.id,onDone),inspectionRecovery=useInspectionRecovery();
  async function start(){setBusy(true);setError('');try{await recovery.execute('CLEANING_START',{version:task.version})}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
  async function review(id:string){const note=window.prompt('请填写本次现场复核依据和结论。');if(!note?.trim())return;setBusy(true);setError('');try{await inspectionRecovery.execute('REVIEW',{note},'清洁检查独立复核',id);await onDone()}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
  const choices=(kind:string)=>(templates||[]).filter(t=>t.state==='PUBLISHED'&&t.kind==='QUALITY'&&t.applicability.modes.includes(kind));
  const current=data?.checks.filter(c=>Number(c.cleaning_round)===job?.round_number)||[];
  return <section className="cleaning-task" aria-label="本次清洁作业"><h4>本次清洁作业</h4>{data?.job&&<CleaningServiceExceptions user={user} property={property} task={task} onDone={onDone}/>}{!mode&&<InspectionRecoveryPanel onDone={()=>{setMode(null);void onDone()}}/>}<Message error={error||templateError||errorMessage}/>{!data?<p>正在读取清洁记录…</p>:!job?<>{ended?<p>历史任务未登记清洁作业，保留原验收记录。</p>:manager?<form onSubmit={setup}><p className="form-note">确定本次来源与检查标准。登记后保留原标准，本轮需完成员工自检及主管抽检。</p><div className="form-grid"><Field label="清洁类型"><select name="type">{Object.entries(types).map(([id,label])=><option key={id} value={id}>{label}</option>)}</select></Field><Field label="来源凭据 / 前台确认"><input name="source" required maxLength={200} placeholder="前台确认时间、交接单号等"/></Field><Field label="员工自检标准"><select name="self" required defaultValue=""><option value="" disabled>选择已发布品质标准</option>{choices('SELF').map(t=><option key={t.id} value={t.id}>{t.title} · v{t.version}</option>)}</select></Field><Field label="主管抽检标准"><select name="spot" required defaultValue=""><option value="" disabled>选择已发布品质标准</option>{choices('SPOT').map(t=><option key={t.id} value={t.id}>{t.title} · v{t.version}</option>)}</select></Field></div><button className="secondary" disabled={busy}>登记本次清洁</button></form>:<p>请联系管理者确定本次清洁来源、类型和检查标准，再登记实际开工。</p>}</>:<><p><strong>{types[job.cleaning_type]} · 第{job.round_number}轮</strong></p><p>来源：{job.source_reference}</p><p>本轮实际开工：{time(job.started_at)}</p><p className="form-note">自检：{job.self_template_snapshot.title} v{job.self_template_snapshot.version}<br/>抽检：{job.spot_template_snapshot.title} v{job.spot_template_snapshot.version}</p>
    {job.cleaning_type!=='PUBLIC'&&<RoomSupplies task={task} property={property} round={job.round_number} cleaningType={job.cleaning_type} started={job.started_by===task.assignee_id&&!!job.started_at} onDone={onDone}/>}
    {!ended&&!recovery.pending&&<>{data.acceptanceBlockers.length>0?<div className="cleaning-blockers"><strong>验收前待完成</strong><ul>{data.acceptanceBlockers.map(reason=><li key={reason}>{reason}</li>)}</ul></div>:<p className="cleaning-ready">本轮必要检查已复核，可由独立管理人员验收。</p>}<div className="action-buttons">{task.assignee_id===user.id&&job.started_by!==user.id&&['IN_PROGRESS','REWORK'].includes(task.status)&&<button className="secondary" disabled={busy} onClick={start}>登记实际开工</button>}{task.assignee_id===user.id&&job.started_by===user.id&&['IN_PROGRESS','REWORK'].includes(task.status)&&!current.some(c=>c.mode==='SELF')&&<button className="secondary" disabled={busy||!!mode||!!inspectionRecovery.pending} onClick={()=>setMode('SELF')}>开始本轮自检</button>}{manager&&job.started_by!==user.id&&task.status==='REVIEW'&&!current.some(c=>c.mode==='SPOT')&&<button className="secondary" disabled={busy||!!mode||!!inspectionRecovery.pending} onClick={()=>setMode('SPOT')}>开始本轮抽检</button>}</div></>}
    {mode&&!ended&&<InspectionForm key={`${task.id}-${job.round_number}-${mode}`} template={mode==='SELF'?job.self_template_snapshot:job.spot_template_snapshot} property={property} cleaning={{taskId:task.id,round:job.round_number,version:task.version,locationId:task.location_id,mode}} onClose={()=>setMode(null)} onDone={()=>{setMode(null);void onDone()}}/>}
    {data.findings.length>0&&<div className="space-top"><strong>待消除问题</strong>{data.findings.map(f=><p key={String(f.id)}><button className="row-link" onClick={()=>onOpenTask(String(f.id))}>{String(f.title)}</button> · {String(f.severity)}</p>)}</div>}
    <div className="cleaning-history"><h4>本次清洁检查与复核</h4>{data.checks.map(c=><article key={String(c.id)}><p><strong>第{String(c.cleaning_round)}轮 · {c.mode==='SELF'?'员工自检':'主管抽检'}</strong> · {String(c.inspector)} · {c.status==='ACCEPTED'?'已复核':'待复核'}</p><details><summary>查看逐项结果与复核依据</summary><InspectionRecordContent record={c} propertyId={property.id}/></details>{manager&&c.status==='REVIEW'&&Number(c.cleaning_round)===job.round_number&&c.inspector_id!==user.id&&!ended&&<button className="secondary compact" disabled={busy||!!inspectionRecovery.pending} onClick={()=>review(String(c.id))}>复核本次检查</button>}</article>)}{!data.checks.length&&<p className="form-note">尚未提交与本次作业关联的检查。</p>}{data.historyTruncated&&<p className="form-note">显示最近100条检查，完整历史仍保留。</p>}</div>
    {job.acceptance_snapshot&&<section className="inspection-review"><h4>本轮清洁验收记录</h4><p>{job.acceptance_snapshot.reviewerName} · {time(job.acceptance_snapshot.acceptedAt)}</p><p>{job.acceptance_snapshot.note}</p><p className="form-note">入住安排由前台确认。</p></section>}</>}</section>;
}
