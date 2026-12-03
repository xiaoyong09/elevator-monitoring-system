import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import type { Property } from './api';
import { Empty, Field, Message, Modal, useLoad, useMutation } from './ui';

type Snapshot={title:string;description:string;location_name:string;priority:string;due_at:number;status:string;waiting_reason:string|null;finding_status?:string;severity?:string;control_note?:string};
type Handover={id:string;task_id:string;task_snapshot:string;status:string;version:number;task_version:number;current_task_version:number;current_assignee_id:string;sender_id:string;recipient_id:string;sender_name:string;recipient_name:string;offered_by_name:string;shift_title:string;starts_at:string;ends_at:string;shift_status:string;offer_note:string;decision_note:string|null;offered_at:string;decided_at:string|null};
type Data={records:Handover[];actorId:string;manager:boolean;truncated:boolean};
type Task={id:string;title:string;status:string;version:number;category:string;priority:string;due_at:string;waiting_reason:string|null;assignee_id:string|null;assignee_name:string|null;location_name:string;finding_status:string|null;severity:string|null;control_note:string|null;pending_handover_id:string|null};
type Candidate={shift_id:string;shift_title:string;starts_at:string;ends_at:string;user_id:string;display_name:string;role_code:string};
type Context={tasks:Task[];candidates:Candidate[];truncated:boolean};
const states:Record<string,string>={PENDING:'待承接',ACCEPTED:'已承接',DECLINED:'已退回',WITHDRAWN:'已撤回',IN_PROGRESS:'处理中',WAITING:'等待条件',REWORK:'需返工',REVIEW:'待验收',OPEN:'待分派',TEMPORARY_CONTROL:'临时控制',RESOLVED:'已消除'};
const findings:Record<string,string>={OPEN:'未消除',TEMPORARY_CONTROL:'临时控制',RESOLVED:'已消除'};
const severities:Record<string,string>={LOW:'低',MEDIUM:'中',HIGH:'高',CRITICAL:'重大'};
const priorities:Record<string,string>={CRITICAL:'紧急',HIGH:'高',NORMAL:'普通',LOW:'低'};
const time=(v:string|number|null)=>v?new Date(v).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false}):'—';
const transferable=(t:Task)=>!!t.assignee_id&&['IN_PROGRESS','WAITING','REWORK'].includes(t.status)&&!t.pending_handover_id;

export function Handovers({property,open}:{property:Property;open:(id:string)=>void}){
  const base=`/properties/${property.id}/handovers`;
  const [revision,setRevision]=useState(0),[tab,setTab]=useState<'incoming'|'queue'|'history'>('incoming'),[offer,setOffer]=useState<Task|null>(null),[decision,setDecision]=useState<{handover:Handover;action:string}|null>(null);
  const {data,error}=useLoad<Data>(base,revision),{data:context,error:contextError}=useLoad<Context>(base+'/context',revision);
  useEffect(()=>{const timer=setInterval(()=>{if(!document.hidden)setRevision(v=>v+1)},30000);return()=>clearInterval(timer)},[]);
  function done(){setOffer(null);setDecision(null);setRevision(v=>v+1)}
  const records=data?.records.filter(h=>tab==='incoming'?h.status==='PENDING'&&h.recipient_id===data.actorId:true)||[];
  return <>
    <div className="info-banner"><span>交接前原处理人继续负责。接班人逐项确认后才转移责任，原期限、等待条件和整改状态保留；紧急隐患请同时按预案现场联系。</span></div>
    <div className="section-actions"><div className="tabs"><button className={tab==='incoming'?'active':''} onClick={()=>setTab('incoming')}>待我承接（{data?.records.filter(h=>h.status==='PENDING'&&h.recipient_id===data.actorId).length||0}）</button><button className={tab==='queue'?'active':''} onClick={()=>setTab('queue')}>交班清单</button><button className={tab==='history'?'active':''} onClick={()=>setTab('history')}>交接记录</button></div><button className="secondary" onClick={()=>setRevision(v=>v+1)}>刷新交班</button></div>
    <Message error={error||contextError}/>
    {tab==='queue'?<>
      <p className="inbox-policy-note">{data?.manager?'本店未完任务':'本人负责的未完任务'}按紧急程度及原期限聚合。待料、隐患和临时措施需逐项核对；未分派任务先在工单中分派，待验收任务继续独立复核。</p>
      <div className="handover-grid">{context?.tasks.map(t=><article className="panel handover-card" key={t.id}>
        <div className="duty-heading"><button className="row-link" onClick={()=>open(t.id)}>{t.title}</button><span className={`tag ${t.priority==='CRITICAL'?'critical':'review'}`}>{states[t.status]||t.status}</span></div>
        <p>{t.location_name} · {priorities[t.priority]}优先级 · {t.assignee_name||'尚未分派'}</p><p>原期限：{time(t.due_at)}{new Date(t.due_at).getTime()<Date.now()?' · 已逾期':''}</p>
        {t.waiting_reason&&<p className="handover-risk">等待条件：{t.waiting_reason}</p>}{t.finding_status&&<p className="handover-risk">隐患：{findings[t.finding_status]||t.finding_status} · {t.severity?severities[t.severity]||t.severity:''}<br/>临时措施：{t.control_note||'尚未记录'}</p>}
        {t.pending_handover_id?<p className="form-note">已有待承接交接，原处理人仍负责。</p>:transferable(t)?<button className="primary compact" onClick={()=>setOffer(t)}>提出交接</button>:<p className="form-note">{t.status==='REVIEW'?'请完成独立验收或退回整改后再交接':'请先明确处理责任人'}</p>}
      </article>)}</div>{!context?.tasks.length&&<Empty>暂无有权交接的未完任务</Empty>}{context?.truncated&&<p className="message">仅显示优先级及原期限排序前200条未完任务，请结合工单清单继续核对。</p>}
    </>:<>
      <p className="inbox-policy-note">交接请求在本页待承接清单查看，每30秒刷新。查看、退回或撤回均不转移任务；每条承接需要记录核对结果。</p>
      <div className="handover-grid">{records.map(h=>{const t=JSON.parse(h.task_snapshot) as Snapshot,stale=h.current_task_version!==h.task_version||h.current_assignee_id!==h.sender_id;return <article className="panel handover-card" key={h.id}>
        <div className="duty-heading"><h2>{t.title}</h2><span className={`tag ${h.status==='ACCEPTED'?'closed':'review'}`}>{states[h.status]}</span></div>
        <p>{h.sender_name} → {h.recipient_name} · 提出人：{h.offered_by_name}</p><p>{h.shift_title} · {time(h.starts_at)} — {time(h.ends_at)}{h.shift_status!=='APPROVED'?' · 班次已撤销':''}</p>
        <p>{t.location_name} · {priorities[t.priority]}优先级 · 原状态：{states[t.status]}<br/>原期限：{time(t.due_at)}</p><p className="handover-description">{t.description}</p>
        {t.waiting_reason&&<p className="handover-risk">等待条件：{t.waiting_reason}</p>}{t.finding_status&&<p className="handover-risk">隐患：{findings[t.finding_status]||t.finding_status} · {t.severity?severities[t.severity]||t.severity:''}<br/>临时措施：{t.control_note||'尚未记录'}</p>}
        <p className="handover-description">交班说明：{h.offer_note}</p><p className="form-note">提出于 {time(h.offered_at)}</p>
        {h.status==='PENDING'&&stale&&<p className="message">任务已变化，请退回或撤回后重新交接。</p>}
        {h.decision_note&&<p className="handover-description">处理记录：{h.decision_note} · {time(h.decided_at)}</p>}
        <div className="catalog-actions">{h.status==='PENDING'&&h.recipient_id===data?.actorId&&<><button className="primary compact" onClick={()=>setDecision({handover:h,action:'accept'})}>核对并承接</button><button className="secondary compact" onClick={()=>setDecision({handover:h,action:'decline'})}>退回交接</button></>}{h.status==='PENDING'&&(data?.manager||h.sender_id===data?.actorId)&&<button className="secondary compact" onClick={()=>setDecision({handover:h,action:'withdraw'})}>撤回交接</button>}{(data?.manager||h.current_assignee_id===data?.actorId)&&<button className="secondary compact" onClick={()=>open(h.task_id)}>查看当前任务</button>}</div>
      </article>})}</div>{!records.length&&<Empty>{tab==='incoming'?'暂无待您承接的任务':'暂无有权查看的交接记录'}</Empty>}{data?.truncated&&<p className="message">仅显示待承接优先、时间倒序的前200条交接。历史记录保留，更多记录查询待补齐。</p>}
    </>}
    {offer&&context&&<OfferForm base={base} task={offer} candidates={context.candidates} onClose={()=>setOffer(null)} onDone={done}/>}
    {decision&&<DecisionForm base={base} {...decision} onClose={()=>setDecision(null)} onDone={done}/>}
  </>;
}
function OfferForm({base,task,candidates,onClose,onDone}:{base:string;task:Task;candidates:Candidate[];onClose:()=>void;onDone:()=>void}){
  const [selected,setSelected]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState(''),mutate=useMutation();
  const choices=candidates.filter(c=>c.user_id!==task.assignee_id&&(task.category!=='MAINTENANCE'||['ENGINEER','MANAGER','SUPERVISOR','HQ'].includes(c.role_code)));
  async function submit(e:FormEvent<HTMLFormElement>){e.preventDefault();const f=new FormData(e.currentTarget),c=choices.find(c=>`${c.shift_id}/${c.user_id}`===selected);if(!c)return;setBusy(true);setError('');try{await mutate(base,{taskId:task.id,taskVersion:task.version,shiftId:c.shift_id,recipientId:c.user_id,note:f.get('note')});onDone()}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
  return <Modal title="提出逐项交班" onClose={onClose}><form onSubmit={submit}><p className="form-intro">{task.title} · {task.assignee_name}<br/>原期限 {time(task.due_at)} · {states[task.status]}</p><Field label="接班人及已批准班次"><select required value={selected} onChange={e=>setSelected(e.target.value)}><option value="">请选择接班安排</option>{choices.map(c=><option key={`${c.shift_id}/${c.user_id}`} value={`${c.shift_id}/${c.user_id}`}>{c.display_name} · {c.shift_title} · {time(c.starts_at)}</option>)}</select></Field><Field label="交班重点与待办条件"><textarea name="note" required rows={4} maxLength={2000} placeholder="记录现场进展、物料条件、未消除风险及需继续跟进事项"/></Field><p className="form-note">接班人须在该班次开始后、结束前本人确认。确认前原责任不变；已批准班次须覆盖接班人授权。当前没有候选人时，请管理者先核对班次。</p><Message error={error}/><div className="modal-actions"><button type="button" className="secondary" onClick={onClose}>取消</button><button className="primary" disabled={busy||!selected}>提交交接待承接</button></div></form></Modal>;
}
function DecisionForm({base,handover:h,action,onClose,onDone}:{base:string;handover:Handover;action:string;onClose:()=>void;onDone:()=>void}){
  const [busy,setBusy]=useState(false),[error,setError]=useState(''),mutate=useMutation(),t=JSON.parse(h.task_snapshot) as Snapshot;
  async function submit(e:FormEvent<HTMLFormElement>){e.preventDefault();const f=new FormData(e.currentTarget);setBusy(true);setError('');try{await mutate(`${base}/${h.id}/${action}`,{version:h.version,note:f.get('note')});onDone()}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
  return <Modal title={action==='accept'?'核对并承接任务':action==='decline'?'退回交班请求':'撤回交班请求'} onClose={onClose}><form onSubmit={submit}><p className="form-intro">{t.title} · {h.sender_name} → {h.recipient_name}<br/>原期限：{time(t.due_at)} · {states[t.status]}</p><p className="handover-description">{h.offer_note}</p>{t.waiting_reason&&<p className="handover-risk">等待条件：{t.waiting_reason}</p>}{t.finding_status&&<p className="handover-risk">隐患：{findings[t.finding_status]||t.finding_status} · {t.severity?severities[t.severity]||t.severity:''}<br/>临时措施：{t.control_note||'尚未记录'}</p>}<Field label={action==='accept'?'逐项核对与承接说明':'退回 / 撤回原因'}><textarea name="note" required rows={4} maxLength={2000}/></Field><p className="form-note">{action==='accept'?'请核对现场、原期限、等待条件与隐患措施。确认后由您继续负责，任务不会因此完成或解除等待；期间变化会阻止旧交接。':'原处理人继续负责，交接历史与原因保留。'}</p><Message error={error}/><div className="modal-actions"><button type="button" className="secondary" onClick={onClose}>取消</button><button className="primary" disabled={busy}>{action==='accept'?'确认本人承接':action==='decline'?'确认退回':'确认撤回'}</button></div></form></Modal>;
}
