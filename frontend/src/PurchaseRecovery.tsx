import { createContext,useContext,useEffect,useRef,useState } from 'react';
import type { ReactNode } from 'react';
import { api } from './api';
import type { Property,User } from './api';
import { Message,useLoad } from './ui';

type Pending={actor:string;tenant:string;property:string;action:string;target:string|null;key:string;created:number;path:string;body:unknown|null};
const prefix='hotel-purchase-pending-v1:',ttl=86400000;
const actions=['create','edit','submit','return','approve','receive','end'];
const uuid=/^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/;
const Ctx=createContext<null|((path:string,body:unknown)=>Promise<unknown>)>(null);
export function clearPurchasePending(){try{Object.keys(sessionStorage).filter(k=>k.startsWith(prefix)).forEach(k=>sessionStorage.removeItem(k))}catch{/* unavailable storage */}}
function read(slot:string,user:User,property:Property):Pending|null{
  try{const raw=sessionStorage.getItem(slot);if(!raw)return null;const p=JSON.parse(raw) as Pending;
    if(p.actor!==user.id||p.tenant!==user.tenantId||p.property!==property.id||!actions.includes(p.action)||!uuid.test(p.key)||p.target!==null&&!uuid.test(p.target)||!Number.isFinite(p.created)||p.created>Date.now()+60000)throw Error();
    const base=`/properties/${property.id}/purchases`,path=p.action==='create'?base:`${base}/${p.target}/${p.action}`;
    if(p.path!==path||p.action==='create'&&p.target!==null||p.action!=='create'&&p.target===null)throw Error();
    if(Date.now()-p.created>=ttl){p.body=null;sessionStorage.setItem(slot,JSON.stringify(p))}return p;
  }catch{try{sessionStorage.removeItem(slot)}catch{/* unavailable storage */}return null}
}
export function PurchaseRecovery({property,onRecovered,children}:{property:Property;onRecovered:()=>void;children:ReactNode}){
  const {data:user,error}=useLoad<User>('/auth/me');
  return user?<Provider key={`${user.tenantId}:${user.id}:${property.id}`} user={user} property={property} onRecovered={onRecovered}>{children}</Provider>:<Message error={error||'正在核对采购操作账号…'}/>;
}
function Provider({user,property,onRecovered,children}:{user:User;property:Property;onRecovered:()=>void;children:ReactNode}){
  const slot=prefix+[user.tenantId,user.id,property.id].join(':'),base=`/properties/${property.id}/purchases`;
  const [pending,setPending]=useState(()=>read(slot,user,property)),[busy,setBusy]=useState(false),[error,setError]=useState(''),[result,setResult]=useState('');
  const sending=useRef(false);
  useEffect(()=>{const clear=()=>{clearPurchasePending();setPending(null)};window.addEventListener('ops-session-expired',clear);window.addEventListener('ops-permissions-changed',clear);return()=>{window.removeEventListener('ops-session-expired',clear);window.removeEventListener('ops-permissions-changed',clear)}},[]);
  useEffect(()=>{if(!pending?.body)return;const timer=setTimeout(()=>setPending(read(slot,user,property)),Math.max(1,pending.created+ttl-Date.now()));return()=>clearTimeout(timer)},[pending,slot,user,property]);
  function clear(){sessionStorage.removeItem(slot);setPending(null)}
  async function send(p:Pending){if(!p.body)throw Error('原请求正文已清除，请查询原结果或停止原请求。');return api(p.path,{method:'POST',headers:{'Idempotency-Key':p.key,'X-Expected-Actor':p.actor},body:JSON.stringify(p.body)})}
  async function execute(path:string,body:unknown){
    if(sending.current||read(slot,user,property))throw Error('有采购操作结果待核对，请先处理上方原请求。');
    const tail=path.slice(base.length),parts=tail.split('/'),action=tail===''?'create':parts[2],target=tail===''?null:parts[1];
    if(!path.startsWith(base)||!actions.includes(action)||target!==null&&!uuid.test(target))throw Error('无效采购请求');
    const p:Pending={actor:user.id,tenant:user.tenantId,property:property.id,action,target,key:crypto.randomUUID(),created:Date.now(),path,body};
    sessionStorage.setItem(slot,JSON.stringify(p));setPending(p);sending.current=true;setBusy(true);setResult('');
    try{const out=await send(p);clear();return out}finally{sending.current=false;setBusy(false)}
  }
  async function recover(mode:'query'|'retry'|'cancel'){
    const p=read(slot,user,property);if(!p||sending.current)return;setPending(p);sending.current=true;setBusy(true);setError('');
    try{const url=`${base}/commands/${p.action}/${p.key}${mode==='cancel'?'/cancel':''}${p.target?'?target='+p.target:''}`;
      if(mode==='retry'){await send(p);clear();setResult('已按原编号核对并提交，未创建新请求。');onRecovered();return}
      const receipt=await api<{state:string}>(url,{method:mode==='cancel'?'POST':'GET',headers:{'X-Expected-Actor':p.actor},...(mode==='cancel'?{body:'{}'}:{})});
      if(receipt.state==='COMMITTED'||receipt.state==='CANCELLED'){clear();setResult(receipt.state==='COMMITTED'?'原请求已生效，请核对采购进度和收货凭单。':'原请求已在服务端停止，可重新填写。');onRecovered()}else setError('尚未查到已生效结果；可按原内容重试，或在服务端停止原请求。')
    }catch(e){setError((e as Error).message)}finally{sending.current=false;setBusy(false)}
  }
  return <Ctx.Provider value={execute}>{pending&&<section className="panel" aria-label="采购原请求恢复"><h3>采购操作结果待核对</h3><p>原请求编号：{pending.key}</p><p>请先核对原结果，避免重复收货或重复审批。{!pending.body&&'原正文已超过24小时保留期，只能查询或停止。'}</p><div className="catalog-actions"><button className="secondary" disabled={busy} onClick={()=>recover('query')}>查询采购原结果</button><button className="secondary" disabled={busy||!pending.body} onClick={()=>recover('retry')}>按原编号重试采购</button><button className="secondary" disabled={busy} onClick={()=>recover('cancel')}>停止采购原请求</button></div><Message error={error}/></section>}{result&&<p role="status">{result}</p>}{children}</Ctx.Provider>;
}
export function usePurchaseMutation(){const execute=useContext(Ctx);if(!execute)throw Error('Purchase recovery provider is missing');return execute}
