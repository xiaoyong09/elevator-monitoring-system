import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { CalendarClock, Plus } from 'lucide-react';
import type { Property } from './api';
import { Empty, Field, Message, Modal, useLoad, useMutation } from './ui';

type Member={id:string;display_name:string;role_code:string;eligible:boolean};
type Shift={id:string;title:string;starts_at:string;ends_at:string;status:string;version:number;current:boolean;primary_name:string;secondary_name:string;approved_by_name:string;approval_note:string;cancellation_note:string|null;members:Member[]};
type Data={records:Shift[];manager:boolean;canConfigure:boolean;truncated:boolean};
type Candidate={id:string;display_name:string;role_code:string;valid_until:string|null};
const roles:Record<string,string>={STAFF:'员工',ENGINEER:'工程',STOREKEEPER:'库管',SUPERVISOR:'主管',MANAGER:'店长',HQ:'总部'};
const local=(date:Date)=>new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false}).format(date).replace(' ','T');
const day=(date:Date)=>local(date).slice(0,10);
const time=(value:string)=>new Date(value).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false});

export function DutyShifts({property}:{property:Property}){
  const base=`/properties/${property.id}/duty-shifts`;
  const [start,setStart]=useState(()=>day(new Date())),[end,setEnd]=useState(()=>day(new Date(Date.now()+7*86400000))),[revision,setRevision]=useState(0),[create,setCreate]=useState(false),[cancel,setCancel]=useState<Shift|null>(null);
  const {data,error}=useLoad<Data>(`${base}?start=${start}&end=${end}`,revision);
  useEffect(()=>{const timer=setInterval(()=>{if(!document.hidden)setRevision(v=>v+1)},30000);return()=>clearInterval(timer)},[]);
  function done(){setCreate(false);setCancel(null);setRevision(v=>v+1)}
  return <>
    <div className="info-banner"><CalendarClock size={19}/><span>班次按北京时间记录。排班表示已批准的工作安排，不代表实际签到；紧急事项仍需按酒店预案联系。普通员工仅查看本人班次。</span></div>
    <Message error={error}/>
    <div className="report-filters"><Field label="班次开始日期"><input type="date" value={start} onChange={e=>setStart(e.target.value)}/></Field><Field label="班次结束日期"><input type="date" value={end} onChange={e=>setEnd(e.target.value)}/></Field><button className="secondary" onClick={()=>setRevision(v=>v+1)}>刷新班次</button>{data?.canConfigure&&<button className="primary" onClick={()=>setCreate(true)}><Plus size={16}/>批准新班次</button>}</div>
    <p className="inbox-policy-note">每店同一时段只保留一个有效值班组，组内可安排多个岗位。未接单/逾期提醒需在“待办与通知 → 提醒规则”另行批准按班次接收。取消班次保留历史，不会改派未完工单。</p>
    <div className="duty-grid">{data?.records.map(shift=><article className="panel duty-card" key={shift.id}>
      <div className="duty-heading"><h2>{shift.title}</h2><span className={`tag ${shift.status==='CANCELLED'?'cancelled':shift.current?'in_progress':'review'}`}>{shift.status==='CANCELLED'?'已撤销':shift.current?'当前班次':'已批准'}</span></div>
      <p className="duty-time">{time(shift.starts_at)} — {time(shift.ends_at)}</p>
      <dl className="duty-contacts"><div><dt>一级责任人</dt><dd>{shift.primary_name}</dd></div><div><dt>二级责任人</dt><dd>{shift.secondary_name}</dd></div></dl>
      <h3>{data.manager?'班次成员':'我的安排'}</h3><div className="duty-members">{shift.members.map(m=><span key={m.id}>{m.display_name} · {roles[m.role_code]||m.role_code||'已撤权'}{!m.eligible&&<strong>（当前授权失效）</strong>}</span>)}</div>
      <p className="form-note">批准人：{shift.approved_by_name} · {shift.approval_note}</p>{shift.cancellation_note&&<p className="form-note">撤销原因：{shift.cancellation_note}</p>}
      {data.canConfigure&&shift.status==='APPROVED'&&<button className="secondary compact" onClick={()=>setCancel(shift)}>撤销班次</button>}
    </article>)}</div>
    {data?.truncated&&<p className="message">超过200条，请缩小日期范围查看剩余班次。</p>}
    {!data?.records.length&&<Empty>{data?'当前日期范围没有可查看的班次':'正在读取班次安排…'}</Empty>}
    {create&&<ShiftForm base={base} onClose={()=>setCreate(false)} onDone={done}/>}
    {cancel&&<CancelForm base={base} shift={cancel} onClose={()=>setCancel(null)} onDone={done}/>}
  </>;
}

function ShiftForm({base,onClose,onDone}:{base:string;onClose:()=>void;onDone:()=>void}){
  const {data:people,error:loadError}=useLoad<Candidate[]>(base+'/candidates'),mutate=useMutation();
  const [members,setMembers]=useState<string[]>([]),[primary,setPrimary]=useState(''),[secondary,setSecondary]=useState(''),[error,setError]=useState(''),[busy,setBusy]=useState(false);
  function contact(value:string,level:number){if(level===1)setPrimary(value);else setSecondary(value);if(value)setMembers(old=>old.includes(value)?old:[...old,value])}
  async function submit(event:FormEvent<HTMLFormElement>){event.preventDefault();const form=new FormData(event.currentTarget);setBusy(true);setError('');try{
    await mutate(base,{title:form.get('title'),startsAt:new Date(String(form.get('start'))+':00+08:00').toISOString(),endsAt:new Date(String(form.get('end'))+':00+08:00').toISOString(),memberIds:members,primaryContact:primary,secondaryContact:secondary,note:form.get('note')});onDone();
  }catch(e){setError((e as Error).message)}finally{setBusy(false)}}
  const managers=people?.filter(p=>['MANAGER','SUPERVISOR','HQ'].includes(p.role_code));
  return <Modal title="批准并发布班次" onClose={onClose}><form onSubmit={submit}><Field label="班次名称"><input name="title" required maxLength={120} placeholder="例如：夜班值班组"/></Field>
    <div className="form-grid"><Field label="开始时间（北京时间）"><input name="start" type="datetime-local" required defaultValue={local(new Date())}/></Field><Field label="结束时间（北京时间）"><input name="end" type="datetime-local" required defaultValue={local(new Date(Date.now()+8*3600000))}/></Field></div>
    <div className="form-grid"><Field label="一级责任人"><select required value={primary} onChange={e=>contact(e.target.value,1)}><option value="">请选择</option>{managers?.map(p=><option key={p.id} value={p.id}>{p.display_name} · {roles[p.role_code]}</option>)}</select></Field><Field label="二级责任人"><select required value={secondary} onChange={e=>contact(e.target.value,2)}><option value="">请选择不同的负责人</option>{managers?.map(p=><option key={p.id} value={p.id}>{p.display_name} · {roles[p.role_code]}</option>)}</select></Field></div>
    <fieldset className="duty-picker"><legend>班次成员</legend>{people?.map(p=><label key={p.id}><input type="checkbox" checked={members.includes(p.id)} disabled={p.id===primary||p.id===secondary} onChange={e=>setMembers(old=>e.target.checked?[...old,p.id]:old.filter(id=>id!==p.id))}/><span>{p.display_name} · {roles[p.role_code]}{p.valid_until&&<small>授权到期 {time(p.valid_until)}</small>}</span></label>)}</fieldset>
    <Field label="批准依据与联系安排"><textarea name="note" rows={3} required maxLength={1000} placeholder="确认当班人员、两级责任人与线下替代联系安排"/></Field>
    <p className="form-note">单班最长24小时，两级责任人必须不同且具有本店管理权限；所有成员授权需覆盖班次结束。发布后不能原地修改，需撤销后另行批准。班次本身不发送外部消息。</p>
    <Message error={error||loadError}/><div className="modal-actions"><button type="button" className="secondary" onClick={onClose}>取消</button><button className="primary" disabled={busy||!people||primary===secondary||!members.length}>批准并发布班次</button></div>
  </form></Modal>;
}
function CancelForm({base,shift,onClose,onDone}:{base:string;shift:Shift;onClose:()=>void;onDone:()=>void}){
  const mutate=useMutation(),[error,setError]=useState(''),[busy,setBusy]=useState(false);
  async function submit(event:FormEvent<HTMLFormElement>){event.preventDefault();const form=new FormData(event.currentTarget);setBusy(true);setError('');try{await mutate(`${base}/${shift.id}/cancel`,{version:shift.version,note:form.get('note')});onDone()}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
  return <Modal title="撤销已批准班次" onClose={onClose}><form onSubmit={submit}><p className="form-intro">{shift.title} · {time(shift.starts_at)} — {time(shift.ends_at)}</p><Field label="撤销原因"><textarea name="note" required maxLength={1000} rows={3}/></Field><p className="form-note">历史安排与投递记录保留。撤销后该班次不再用于新提醒；请及时安排替代班次，并人工交接未完工单。</p><Message error={error}/><div className="modal-actions"><button type="button" className="secondary" onClick={onClose}>返回</button><button className="primary" disabled={busy}>确认撤销班次</button></div></form></Modal>;
}
