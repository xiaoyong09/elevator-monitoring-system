import { useRef, useState } from 'react';
import { api } from './api';
import { CleaningPhotoGallery } from './CleaningCheckPhotos';
import type { FormEvent } from 'react';
import { ArrowRight, ClipboardCheck, ShieldCheck } from 'lucide-react';
import type { Property, Reference, Row } from './api';
import { Empty, Field, Message, Modal, useLoad, useMutation } from './ui';
import { Pagination, DateRange } from './RecordQueries';
import type { RecordPage } from './RecordQueries';
import { inspectionModes, inspectionOutcomes, failurePriorities, ScopeSummary } from './InspectionPolicy';
import type { Applicability, CheckQuestion } from './InspectionPolicy';

export type InspectionTemplate={id:string;title:string;kind:string;version:number;items:CheckQuestion[];applicability:Applicability};
export type PatrolInspection={itemId:string;version:number;locationId:string;locationName:string;mode:'ROUTINE'|'SPOT'};
export type CleaningInspection={taskId:string;round:number;version:number;locationId:string;mode:'SELF'|'SPOT'};
const time=(v:unknown)=>v?new Date(String(v)).toLocaleString('zh-CN'):'—';
const manager=(p:Property)=>['MANAGER','SUPERVISOR','HQ'].includes(p.role_code);
export function Inspections({property,refresh}:{property:Property;refresh:()=>void}){
  const base=`/properties/${property.id}`;
  const [page,setPage]=useState(0),[search,setSearch]=useState(''),[status,setStatus]=useState('ALL'),[modeFilter,setModeFilter]=useState('ALL'),[start,setStart]=useState(''),[end,setEnd]=useState('');
  const query=new URLSearchParams({status,mode:modeFilter,search,page:String(page),...(start?{start}:{}),...(end?{end}:{})});
  const {data:templates,error}=useLoad<InspectionTemplate[]>(base+'/inspection-templates'),{data:recordPage,error:recordError}=useLoad<RecordPage<Row>>(base+'/inspection-records?'+query);
  const records=recordPage?.records;
  const [selected,setSelected]=useState<InspectionTemplate|null>(null),[view,setView]=useState<Row|null>(null),[err,setErr]=useState(''),[busy,setBusy]=useState(false);
  const mutate=useMutation();
  async function review(id:string){const note=window.prompt('请填写现场复核说明。仅在问题已消除后才能复核通过。');if(!note?.trim())return;setBusy(true);setErr('');try{await mutate(`${base}/inspections/${id}/review`,{note});refresh()}catch(e){setErr((e as Error).message)}finally{setBusy(false)}}
  return <><div className="info-banner"><ClipboardCheck size={18}/><span>逐项记录现场观察，不合格项目生成整改工单。属于本次清洁的自检和抽检，请从清洁任务进入。</span></div><Message error={error||recordError||err}/>
    <div className="template-grid">{templates?.map(t=><article className="panel template" key={t.id}><span className="template-icon">{t.kind==='SAFETY'?<ShieldCheck/>:<ClipboardCheck/>}</span><div><h3>{t.title}</h3><p>{t.items.length} 个检查项 · 版本 {t.version} · 人工检查</p><ScopeSummary rules={t.applicability}/></div><button className="secondary" onClick={()=>setSelected(t)}>开始检查<ArrowRight size={15}/></button></article>)}</div>
    {templates?.length===0&&<Empty>当前岗位没有适用的已发布标准，请联系管理者核对。</Empty>}
    <section className="panel space-top"><div className="panel-heading"><div><h2>检查记录</h2><p>日常、自检与主管抽检分别留痕；不代表自动抽样覆盖率</p></div></div><div className="record-filters"><Field label="筛选检查状态"><select value={status} onChange={e=>{setStatus(e.target.value);setPage(0)}}><option value="ALL">全部状态</option><option value="REVIEW">待复核</option><option value="ACCEPTED">已复核</option></select></Field><Field label="筛选检查方式"><select value={modeFilter} onChange={e=>{setModeFilter(e.target.value);setPage(0)}}><option value="ALL">全部方式</option>{Object.entries(inspectionModes).map(([id,label])=><option key={id} value={id}>{label}</option>)}</select></Field><Field label="搜索检查记录"><input value={search} maxLength={100} onChange={e=>{setSearch(e.target.value);setPage(0)}} placeholder="标准、位置或检查人"/></Field></div><DateRange start={start} end={end} onChange={(a,b)=>{setStart(a);setEnd(b);setPage(0)}}/><div className="table-wrap"><table><thead><tr><th>检查</th><th>位置 / 方式</th><th>检查人</th><th>结果</th><th>状态</th><th>复核</th></tr></thead><tbody>{records?.map(r=><tr key={String(r.id)}><td><button className="row-link" onClick={()=>setView(r)}>{String(r.title)}</button><small>{time(r.created_at)} · v{String(r.template_version)}</small>{r.patrol_plan_title!=null&&<small>巡视计划：{String(r.patrol_plan_title)}</small>}{r.cleaning_task_id!=null&&<small>{String(r.cleaning_task_title)} · 第{String(r.cleaning_round)}轮</small>}</td><td>{String(r.location_name)}<small>{inspectionModes[String(r.mode)]||'日常检查'}</small></td><td>{String(r.inspector)}</td><td>{(r.results as {passed:boolean}[]).filter(x=>!x.passed).length} 个不合格项</td><td><span className={`tag ${String(r.status).toLowerCase()}`}>{r.status==='ACCEPTED'?'已复核':'待复核'}</span></td><td>{r.status==='ACCEPTED'?<><strong>{String(r.reviewer||'历史复核人员')}</strong><small>{time(r.reviewed_at)}</small></>:manager(property)&&<button className="secondary compact" disabled={busy} onClick={()=>review(String(r.id))}>复核通过</button>}</td></tr>)}</tbody></table></div>{!records?.length&&<Empty>{recordPage?'没有符合条件的现场检查':'正在读取检查…'}</Empty>}<Pagination page={page} total={recordPage?.total} loading={!recordPage} onChange={setPage}/></section>
    {selected&&<InspectionForm template={selected} property={property} onClose={()=>setSelected(null)} onDone={()=>{setSelected(null);refresh()}}/>}{view&&<Modal title={`${String(view.title)} · 检查时版本 v${String(view.template_version)}`} onClose={()=>setView(null)}><InspectionRecordContent record={view} propertyId={property.id}/></Modal>}</>;
}
export function InspectionRecordContent({record,propertyId}:{record:Row;propertyId:string}){
  const snapshot=record.template_snapshot as {title:string;version:number;items:CheckQuestion[];applicability?:Applicability};
  const results=record.results as {key:string;passed:boolean;outcome?:string;reason?:string;note:string}[];
  return <><p className="form-intro">{String(record.location_name)} · {String(record.inspector)} · {time(record.created_at)} · {inspectionModes[String(record.mode)]||'日常检查'}</p>{snapshot.applicability&&<ScopeSummary rules={snapshot.applicability}/>} {snapshot.items.map(q=>{const result=results.find(r=>r.key===q.key);const outcome=result?.outcome|| (result?.passed?'PASS':'FAIL');return <div className="check-item" key={q.key}><strong>{q.label}</strong><p className="form-note">合格条件：{q.standard||q.label} · 不合格优先级：{failurePriorities[q.failurePriority||'HIGH']}{q.noteRequired?' · 每次须填观察说明':''}{q.photoRequired?' · 每次须留本轮照片':''}</p><span className={`tag ${outcome==='PASS'?'closed':outcome==='FAIL'?'high':'review'}`}>{inspectionOutcomes[outcome]||outcome}</span>{result?.reason&&<p className="reception-blocker">原因：{result.reason}</p>}{result?.note&&<p className="description">{result.note}</p>}<CleaningPhotoGallery propertyId={propertyId} photos={((record.photos||[]) as Row[]).filter(p=>p.item_key===q.key)}/></div>})}{record.status==='ACCEPTED'&&<section className="inspection-review"><h4>独立复核记录</h4><p>复核人：{String(record.reviewer||'历史复核人员')} · {time(record.reviewed_at)}</p><p className="description">{String(record.review_note||'未登记说明')}</p></section>}<p className="form-note">按提交时固定的标准快照展示，后续模板变更不会改写这次检查。</p></>;
}
export function InspectionForm({template,property,onClose,onDone,cleaning,patrol}:{template:InspectionTemplate;property:Property;onClose:()=>void;onDone:()=>void;cleaning?:CleaningInspection;patrol?:PatrolInspection}){
  const {data}=useLoad<Reference>(cleaning||patrol?null:`/properties/${property.id}/reference`),[error,setError]=useState(''),[busy,setBusy]=useState(false);
  const mutate=useMutation();
  const [photoRevision,setPhotoRevision]=useState(0),[excluded,setExcluded]=useState<string[]>([]),[outcomes,setOutcomes]=useState<Record<string,string>>({}),[reasons,setReasons]=useState<Record<string,string>>({});
  const pendingUploads=useRef<Record<string,{signature:string;key:string}>>({});
  const photoBase=cleaning?`/properties/${property.id}/tasks/${cleaning.taskId}/cleaning/photos`:null;
  const {data:uploaded,error:photoError}=useLoad<Row[]>(photoBase?`${photoBase}?round=${cleaning!.round}&mode=${cleaning!.mode}`:null,photoRevision);
  const selected=(key:string)=>(uploaded||[]).filter(p=>p.item_key===key&&!p.inspection_id&&!excluded.includes(String(p.id)));
  async function upload(itemKey:string,file:File){
    if(!cleaning||!photoBase)return;setBusy(true);setError('');
    try{
      const metadata={version:cleaning.version,round:cleaning.round,mode:cleaning.mode,itemKey};
      const digest=await crypto.subtle.digest('SHA-256',await file.arrayBuffer());
      const signature=JSON.stringify(metadata)+Array.from(new Uint8Array(digest)).map(b=>b.toString(16).padStart(2,'0')).join('');
      if(pendingUploads.current[itemKey]?.signature!==signature)pendingUploads.current[itemKey]={signature,key:crypto.randomUUID()};
      const body=new FormData();body.append('metadata',new Blob([JSON.stringify(metadata)],{type:'application/json'}));body.append('file',file);
      await api(photoBase,{method:'POST',headers:{'Idempotency-Key':pendingUploads.current[itemKey].key},body});
      delete pendingUploads.current[itemKey];setPhotoRevision(v=>v+1);
    }catch(e){setError((e as Error).message)}finally{setBusy(false)}
  }
  const modes=template.applicability.modes.filter(m=>m!=='SPOT'||manager(property));
  async function submit(event:FormEvent<HTMLFormElement>){
    event.preventDefault();const form=new FormData(event.currentTarget);
    if(template.items.some(i=>!outcomes[i.key])){setError('请逐项完成现场检查');return}
    if(template.items.some(i=>i.photoRequired&&(!cleaning||!selected(i.key).length))){setError('请为必要照片检查项上传并选择本轮证据');return}
    setBusy(true);setError('');
    try{await mutate(`/properties/${property.id}/inspections`,{templateId:template.id,templateVersion:template.version,locationId:cleaning?.locationId||patrol?.locationId||form.get('location'),mode:cleaning?.mode||patrol?.mode||form.get('mode'),results:template.items.map(i=>{const outcome=outcomes[i.key]||'PASS';return {key:i.key,passed:outcome==='PASS',outcome,reason:reasons[i.key]||'',note:form.get(i.key+'Note')||'',...(cleaning?{photoIds:selected(i.key).map(p=>String(p.id))}:{})}}),...(cleaning?{cleaningTaskId:cleaning.taskId,cleaningRound:cleaning.round,cleaningTaskVersion:cleaning.version}:{}),...(patrol?{patrolItemId:patrol.itemId,patrolItemVersion:patrol.version}:{})});onDone()}catch(e){setError((e as Error).message)}finally{setBusy(false)}
  }
  const locations=data?.locations.filter(l=>template.applicability.locationKinds.includes(l.kind));
  const form=<form onSubmit={submit}><ScopeSummary rules={template.applicability}/>{patrol?<p className="form-intro">计划点位：{patrol.locationName} · {inspectionModes[patrol.mode]} · 标准 v{template.version}</p>:cleaning?<p className="form-intro">已关联本次清洁第{cleaning.round}轮 · {inspectionModes[cleaning.mode]} · 标准 v{template.version}</p>:<div className="form-grid"><Field label="检查位置"><select name="location" required defaultValue=""><option value="" disabled>请选择本次检查位置</option>{locations?.map(l=><option key={l.id} value={l.id}>{l.name}</option>)}</select></Field><Field label="检查方式"><select name="mode" required>{modes.map(m=><option key={m} value={m}>{inspectionModes[m]}</option>)}</select></Field></div>}{data&&!locations?.length&&<p className="message">没有适用的有效位置，请联系管理者核对。</p>}
    {template.items.map((q,index)=>{const outcome=outcomes[q.key]||'PASS';return <div className="check-item" key={q.key}><strong><span>{String(index+1).padStart(2,'0')}</span>{q.label}</strong>{q.standard&&<p className="form-note">合格条件：{q.standard}</p>}<p className="form-note">不合格工单优先级：{failurePriorities[q.failurePriority||'HIGH']}{template.kind==='SAFETY'&&q.failurePriority==='CRITICAL'?' · 重大隐患须指定独立复核':''}</p><div className="check-options">{Object.entries(inspectionOutcomes).map(([v,label])=><label key={v}><input type="radio" name={q.key} value={v} checked={outcome===v} onChange={()=>setOutcomes(old=>({...old,[q.key]:v}))} required/>{label}</label>)}</div>{(outcome==='FAIL'||q.noteRequired)&&<Field label={`第${index+1}项现场说明`}><textarea name={q.key+'Note'} rows={2} maxLength={2000} required placeholder={outcome==='FAIL'?'具体问题与观察证据（必填）':'请记录本次实际观察或测量结果（必填）'}/></Field>}{(outcome==='NOT_CHECKABLE'||outcome==='NOT_APPLICABLE')&&<Field label={`第${index+1}项原因`}><textarea rows={2} maxLength={2000} required value={reasons[q.key]||''} onChange={e=>setReasons(old=>({...old,[q.key]:e.target.value}))} placeholder="说明为什么无法检查或为什么不适用，以及后续跟进安排"/></Field>}{cleaning&&<section className="cleaning-item-photos"><p className="form-note">{q.photoRequired?'本项必须留本轮照片':'本项照片选填'} · 每项最多3张，每次检查最多12张</p><Field label={`第${index+1}项现场照片`}><input type="file" accept="image/jpeg,image/png" capture="environment" disabled={busy||!uploaded} onChange={e=>{const file=e.target.files?.[0];if(file)void upload(q.key,file);e.target.value=''}}/></Field>{uploaded?.filter(p=>p.item_key===q.key&&!p.inspection_id).map(p=><label className="photo-choice" key={String(p.id)}><input type="checkbox" checked={!excluded.includes(String(p.id))} onChange={e=>setExcluded(old=>e.target.checked?old.filter(id=>id!==String(p.id)):[...old,String(p.id)])}/>采用这张照片作为本次证据</label>)}<CleaningPhotoGallery propertyId={property.id} photos={(uploaded||[]).filter(p=>p.item_key===q.key).map(p=>({...p,task_id:cleaning.taskId}))}/></section>}</div>})}
    <p className="form-note">只记录本次实际检查。紧急问题立即按预案联系人员，不等待系统审批。</p><Message error={error||photoError}/><div className="modal-actions"><button type="button" className="secondary" onClick={onClose}>取消</button><button className="primary" disabled={busy||(!!cleaning&&!uploaded)||(!cleaning&&!patrol&&(!locations?.length||!modes.length))}>{busy?'保存中…':'提交检查记录'}</button></div></form>;
  return cleaning||patrol?<section className="cleaning-check-form"><h4>{template.title}</h4>{form}</section>:<Modal title={template.title} onClose={onClose}>{form}</Modal>;
}
