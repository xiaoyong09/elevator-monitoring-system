import { createContext,useContext,useEffect,useState } from 'react';
import type { ReactNode } from 'react';
import { api,ApiError } from './api';
import type { Property,User } from './api';

type Pending={actor:string;tenant:string;property:string;key:string;kind:'SUBMIT'|'REVIEW';inspection?:string;label:string;createdAt:number;body:Record<string,unknown>|null};
const prefix='hotel-inspection-pending-v1:',signal='ops-inspection-pending',lifetime=86400000;
const slot=(user:User,property:Property)=>prefix+[user.tenantId,user.id,property.id].join(':');
function read(user:User,property:Property):Pending|null{
  try{
    const raw=sessionStorage.getItem(slot(user,property));if(!raw)return null;const p=JSON.parse(raw) as Pending;
    if(p.actor!==user.id||p.tenant!==user.tenantId||p.property!==property.id||!['SUBMIT','REVIEW'].includes(p.kind)||typeof p.label!=='string'||!/^[-a-f0-9]{36}$/.test(p.key)||p.kind==='REVIEW'&&!/^[-a-f0-9]{36}$/.test(p.inspection||'')||!Number.isFinite(p.createdAt)||p.createdAt>Date.now()+60000)throw new Error('Invalid cached command');
    if(Date.now()-p.createdAt>=lifetime&&p.body){p.body=null;sessionStorage.setItem(slot(user,property),JSON.stringify(p))}
    return p;
  }catch{return null}
}
export function clearInspectionPending(){try{Object.keys(sessionStorage).filter(k=>k.startsWith(prefix)).forEach(k=>sessionStorage.removeItem(k))}catch{/* Storage may already be unavailable. */}finally{window.dispatchEvent(new Event(signal))}}
function useRecovery(user:User,property:Property,onRecovered:()=>void){
  const [pending,setPending]=useState(()=>read(user,property)),[busy,setBusy]=useState(false),[error,setError]=useState(''),[result,setResult]=useState('');
  const base=`/properties/${property.id}`;
  useEffect(()=>{const update=()=>setPending(read(user,property));window.addEventListener(signal,update);return()=>window.removeEventListener(signal,update)},[user.id,user.tenantId,property.id]);
  useEffect(()=>{if(!pending?.body)return;const timer=window.setTimeout(()=>setPending(read(user,property)),Math.max(1,pending.createdAt+lifetime-Date.now()));return()=>window.clearTimeout(timer)},[pending,user,property]);
  function clear(){sessionStorage.removeItem(slot(user,property));setPending(null);window.dispatchEvent(new Event(signal))}
  function send(p:Pending){
    if(!p.body)throw new Error('原请求正文已超过24小时保留期，只能查询原结果。');
    return api<{id:string;status:string}>(p.kind==='SUBMIT'?`${base}/inspections`:`${base}/inspections/${p.inspection}/review`,{method:'POST',headers:{'Idempotency-Key':p.key,'X-Expected-Actor':p.actor},body:JSON.stringify(p.body)});
  }
  async function execute(kind:Pending['kind'],body:Record<string,unknown>,label:string,inspection?:string){
    if(read(user,property))throw new Error('本店有检查操作结果待核对，请先核对原请求。');
    const p:Pending={actor:user.id,tenant:user.tenantId,property:property.id,key:crypto.randomUUID(),kind,inspection,label:label.slice(0,200),createdAt:Date.now(),body};
    try{sessionStorage.setItem(slot(user,property),JSON.stringify(p))}catch{throw new Error('无法保存待确认检查请求，请检查浏览器存储后再操作。')}
    setPending(p);window.dispatchEvent(new Event(signal));setBusy(true);setError('');setResult('');
    try{const response=await send(p);clear();return response}catch(e){if(e instanceof ApiError&&e.status>=400&&e.status<500)clear();throw e}finally{setBusy(false)}
  }
  async function recover(retry:boolean,cancel=false){
    const p=read(user,property);if(!p)return false;setBusy(true);setError('');setResult('');
    let resending=false;
    try{
      const path=p.kind==='SUBMIT'?`${base}/inspection-commands/${p.key}`:`${base}/inspections/${p.inspection}/review-commands/${p.key}`;
      const receipt=await api<{state:string;result?:{id:string;status:string}}>(path+(cancel?'/cancel':''),{...(cancel?{method:'POST'}:{}),headers:{'X-Expected-Actor':p.actor}});
      if(receipt.state==='CANCELLED'){clear();setResult('原请求已停止提交，延迟到达的原请求也不会执行。可按当前现场重新填写。');onRecovered();return true}
      let committed=receipt.result;
      if(receipt.state!=='COMMITTED'){
        if(!retry){setError('尚未查到原结果，请求可能仍在处理。可继续查询，或在24小时内使用原编号及原内容重试。');return false}
        resending=true;committed=await send(p);
      }
      clear();setResult(`原${p.kind==='SUBMIT'?'提交':'复核'}已确认 · 检查编号 ${committed?.id}。请查看当前记录，原回执不代表当前仍可放行。`);onRecovered();return true;
    }catch(e){if(e instanceof ApiError&&([401,403,404].includes(e.status)||e.code==='ACTOR_CHANGED'||resending&&e.status>=400&&e.status<500))clear();setError((e as Error).message);return false}finally{setBusy(false)}
  }
  return {pending,busy,error,result,execute,recover};
}
const Context=createContext<ReturnType<typeof useRecovery>|null>(null);
export function InspectionRecoveryProvider({user,property,onRecovered,children}:{user:User;property:Property;onRecovered:()=>void;children:ReactNode}){
  const value=useRecovery(user,property,onRecovered);
  const permissions=JSON.stringify(user.properties.map(p=>[p.id,p.role_code]));
  useEffect(()=>{try{for(const key of Object.keys(sessionStorage).filter(k=>k.startsWith(prefix))){
    try{const p=JSON.parse(sessionStorage.getItem(key)||'null') as Pending|null,grant=user.properties.find(g=>g.id===p?.property);
    if(!p||p.actor!==user.id||p.tenant!==user.tenantId||!grant||grant.role_code==='ADMINISTRATION'||p.kind==='REVIEW'&&!['MANAGER','SUPERVISOR','HQ'].includes(grant.role_code))sessionStorage.removeItem(key);
    }catch{sessionStorage.removeItem(key)}
  }}catch{/* No readable cache. */}finally{window.dispatchEvent(new Event(signal))}},[user.id,user.tenantId,permissions]);
  return <Context.Provider value={value}>{children}</Context.Provider>;
}
export function useInspectionRecovery(){const value=useContext(Context);if(!value)throw new Error('Inspection recovery is unavailable');return value}
export function InspectionRecoveryPanel({onDone}:{onDone?:()=>void}){
  const recovery=useInspectionRecovery();
  if(!recovery.pending)return recovery.result?<p role="status">{recovery.result}</p>:recovery.error?<p role="alert" className="message">{recovery.error}</p>:null;
  return <section className="reception-pending" aria-label="检查操作结果待核对"><strong>本店有检查操作结果待核对</strong><p>{recovery.pending.kind==='SUBMIT'?'提交检查':'独立复核'} · {recovery.pending.label}</p><p>先核对原结果。关闭窗口或刷新会保留本标签页待确认请求。</p>{!recovery.pending.body&&<p>已清除超过24小时的正文，只保留原编号供查询。</p>}<button className="secondary" disabled={recovery.busy} onClick={async()=>{if(await recovery.recover(false))onDone?.()}}>查询原检查操作结果</button><button className="secondary" disabled={recovery.busy||!recovery.pending.body} onClick={async()=>{if(await recovery.recover(true))onDone?.()}}>以原编号重试检查操作</button><button className="secondary" disabled={recovery.busy} onClick={async()=>{if(await recovery.recover(false,true))onDone?.()}}>停止原检查请求并核对结果</button>{recovery.error&&<p role="alert" className="message">{recovery.error}</p>}</section>;
}
