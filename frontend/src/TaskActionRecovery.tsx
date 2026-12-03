import { useEffect,useState } from 'react';
import { api,ApiError } from './api';
import type { Property,User } from './api';

type Kind='TRANSITION'|'CLEANING_START';
type Pending={actor:string;tenant:string;property:string;task:string;kind:Kind;key:string;createdAt:number;body:Record<string,unknown>|null};
const prefix='hotel-task-action-pending-v1:';
const signal='ops-task-action-pending';
const lifetime=86400000;
const slot=(user:User,property:Property,task:string)=>prefix+[user.tenantId,user.id,property.id,task].join(':');
function read(user:User,property:Property,task:string):Pending|null{
  try{
    const key=slot(user,property,task),raw=sessionStorage.getItem(key);if(!raw)return null;
    const p=JSON.parse(raw) as Pending;
    if(p.actor!==user.id||p.tenant!==user.tenantId||p.property!==property.id||p.task!==task||!['TRANSITION','CLEANING_START'].includes(p.kind)||!/^[a-f0-9-]{36}$/.test(p.key)||!Number.isFinite(p.createdAt)||p.createdAt>Date.now()+60000) {sessionStorage.removeItem(key);return null;}
    if(Date.now()-p.createdAt>=lifetime&&p.body){p.body=null;sessionStorage.setItem(key,JSON.stringify(p))}
    return p;
  }catch{return null}
}
function publish(){window.dispatchEvent(new Event(signal))}
export function clearTaskActionPending(){try{Object.keys(sessionStorage).filter(key=>key.startsWith(prefix)).forEach(key=>sessionStorage.removeItem(key))}catch{/* Unavailable storage cannot retain a readable pending command. */}finally{publish()}}
export function useTaskAction(user:User,property:Property,taskId:string,onDone:()=>Promise<void>){
  const [pending,setPending]=useState(()=>read(user,property,taskId)),[busy,setBusy]=useState(false),[error,setError]=useState('');
  const root=`/properties/${property.id}/tasks/${taskId}`;
  useEffect(()=>{const update=()=>setPending(read(user,property,taskId));window.addEventListener(signal,update);return()=>window.removeEventListener(signal,update)},[user.id,user.tenantId,property.id,taskId]);
  useEffect(()=>{if(!pending?.body)return;const timer=window.setTimeout(()=>{const current=read(user,property,taskId);setPending(current)},Math.max(1,pending.createdAt+lifetime-Date.now()));return()=>window.clearTimeout(timer)},[pending,user.id,property.id,taskId]);
  function save(value:Pending){try{sessionStorage.setItem(slot(user,property,taskId),JSON.stringify(value))}catch{throw new Error('无法保存本机待确认请求，请检查浏览器存储后再操作。')}setPending(value);publish()}
  function clear(){try{sessionStorage.removeItem(slot(user,property,taskId))}finally{setPending(null);publish()}}
  async function send(value:Pending){
    if(!value.body)throw new Error('原请求正文已超过24小时保留期，请仅核对原结果和当前任务。');
    return api(`${root}/${value.kind==='TRANSITION'?'transitions':'cleaning/start'}`,{method:'POST',headers:{'Idempotency-Key':value.key,'X-Expected-Actor':user.id},body:JSON.stringify(value.body)});
  }
  async function execute(kind:Kind,body:Record<string,unknown>){
    if(read(user,property,taskId))throw new Error('本任务有结果待确认的请求，请先核对原请求。');
    const p:Pending={actor:user.id,tenant:user.tenantId,property:property.id,task:taskId,kind,key:crypto.randomUUID(),createdAt:Date.now(),body};save(p);setBusy(true);setError('');
    try{await send(p);clear();await onDone()}catch(e){if(e instanceof ApiError&&e.status>=400&&e.status<500)clear();setError((e as Error).message);throw e}finally{setBusy(false)}
  }
  async function recover(retry:boolean){
    const original=read(user,property,taskId);if(!original)return;setBusy(true);setError('');
    try{
      const receipt=await api<{state:string}>(`${root}/action-commands/${original.kind}/${original.key}`,{headers:{'X-Expected-Actor':user.id}});
      if(receipt.state==='COMMITTED'){clear();await onDone();return;}
      if(!retry){setError('尚未查到提交结果；请求可能仍在处理，可继续查询或使用原编号和原内容重试。');return;}
      await send(original);clear();await onDone();
    }catch(e){if(e instanceof ApiError&&e.status>=400&&e.status<500)clear();setError((e as Error).message)}finally{setBusy(false)}
  }
  return {pending,busy,error,execute,recover};
}
export function TaskActionRecovery({recovery}:{recovery:ReturnType<typeof useTaskAction>}){
  if(!recovery.pending)return null;
  return <section className="reception-pending" aria-label="任务操作结果待核对"><strong>本任务有结果待核对的操作</strong><p>{recovery.pending.kind==='CLEANING_START'?'实际开工':'任务流转'} · 原请求保存于本标签页。先核对原结果，避免重复操作。</p>{!recovery.pending.body&&<p>已清除超过24小时的正文，保留原编号供核对。</p>}<button className="secondary" disabled={recovery.busy} onClick={()=>recovery.recover(false)}>查询原任务操作结果</button><button className="secondary" disabled={recovery.busy||!recovery.pending.body} onClick={()=>recovery.recover(true)}>以原编号重试任务操作</button>{recovery.error&&<p role="alert" className="message">{recovery.error}</p>}</section>;
}
