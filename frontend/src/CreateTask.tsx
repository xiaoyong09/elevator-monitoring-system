import { useCallback, useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { FileClock, WifiOff } from 'lucide-react';
import { api, ApiError } from './api';
import type { Property, Reference, User } from './api';
import { Field, Message, Modal } from './ui';
import { draftWriterId, DraftConflict, freezeDraft, loadDraft, markDraftCommitted, removeDraft, reopenCancelledDraft, saveDraft, scopeKey, verifyPending } from './taskDraftStore';
import type { DraftFields, DraftScope, TaskDraft, TaskPayload } from './taskDraftStore';

const categories:Record<string,string>={SERVICE:'客需服务',CLEANING:'客房清洁',QUALITY:'品质问题',SAFETY:'安全巡查',MAINTENANCE:'工程维修'};
const priorities:Record<string,string>={LOW:'低',NORMAL:'普通',HIGH:'高',CRITICAL:'紧急'};
type Receipt={state:'NOT_FOUND'|'CANCELLED'|'COMMITTED';task?:{id:string;title:string;status:string;version:number}};
function emptyFields():DraftFields{const due=new Date(Date.now()+2*3600000);return {title:'',description:'',locationId:'',locationName:'',category:'SERVICE',priority:'NORMAL',dueLocal:new Date(due.getTime()-due.getTimezoneOffset()*60000).toISOString().slice(0,16)}}
const meaningful=(f:DraftFields)=>!!(f.title||f.description||f.locationId||f.category!=='SERVICE'||f.priority!=='NORMAL');
const scopeFor=(user:User,property:Property):DraftScope=>({tenantId:user.tenantId,userId:user.id,propertyId:property.id});
function useOnline(){const [online,setOnline]=useState(navigator.onLine);useEffect(()=>{const update=()=>setOnline(navigator.onLine);window.addEventListener('online',update);window.addEventListener('offline',update);return()=>{window.removeEventListener('online',update);window.removeEventListener('offline',update)}},[]);return online}

export function DraftNotice({user,property,onOpen}:{user:User;property:Property;onOpen:()=>void}){
  const [draft,setDraft]=useState<TaskDraft|null>(null),[error,setError]=useState('');const online=useOnline(),scope=scopeFor(user,property),key=scopeKey(scope);
  useEffect(()=>{let alive=true;const update=()=>{loadDraft(scope).then(d=>{if(alive){setDraft(d);setError('')}}).catch(e=>{if(alive)setError((e as Error).message)})};update();const changed=(e:Event)=>{if((e as CustomEvent).detail?.scope===key)update()};window.addEventListener('ops-draft-changed',changed);window.addEventListener('ops-draft-scrubbed',update);return()=>{alive=false;window.removeEventListener('ops-draft-changed',changed);window.removeEventListener('ops-draft-scrubbed',update)}},[key]);
  if(!draft&&online&&!error)return null;
  return <div className="draft-notice"><FileClock size={18}/><span>{draft?.pending?'本机有一条报事尚需核对服务器结果。':draft?'本机保存了一份尚未提交的报事草稿。':!online?'当前离线，已打开的报事表单可保存本机草稿。':error}{draft&&<small>草稿不会计入工单或隐患；仅在本浏览器保留正文24小时。</small>}</span>{draft&&<button className="secondary compact" onClick={onOpen}>{draft.pending?'核对报事请求':'继续本机草稿'}</button>}</div>;
}

export function CreateTask({user,property,onClose,onDone,onRecovered}:{user:User;property:Property;onClose:()=>void;onDone:()=>void;onRecovered:(id:string)=>void}){
  const scope=scopeFor(user,property),key=scopeKey(scope),base=`/properties/${property.id}`;
  const [model,setModel]=useState<TaskDraft|null>(null),[fields,setFields]=useState<DraftFields>(emptyFields),[reference,setReference]=useState<Reference|null>(null);
  const [loading,setLoading]=useState(true),[busy,setBusy]=useState(false),[saved,setSaved]=useState(''),[error,setError]=useState(''),[notice,setNotice]=useState(''),[conflict,setConflict]=useState(false),[denied,setDenied]=useState(false),[receipt,setReceipt]=useState<Receipt|null>(null);
  const alive=useRef(true),closing=useRef(false),generation=useRef(0),current=useRef<TaskDraft|null>(null),latest=useRef(fields),queue=useRef<Promise<unknown>>(Promise.resolve()),editing=useRef(false);
  const online=useOnline();latest.current=fields;
  const apply=useCallback((draft:TaskDraft|null,restoreFields=false)=>{current.current=draft;if(alive.current){setModel(draft);if(restoreFields){const value=draft?.fields||emptyFields();latest.current=value;setFields(value)}}},[]);

  async function context():Promise<Reference>{
    const me=await api<User>('/auth/me');
    if(me.id!==user.id||me.tenantId!==user.tenantId){window.dispatchEvent(new Event('ops-session-expired'));throw new Error('登录账号已改变，不能用新账号提交原草稿。')}
    if(!me.properties.some(p=>p.id===property.id&&p.role_code!=='ADMINISTRATION')){window.dispatchEvent(new Event('ops-permissions-changed'));throw new ApiError(403,'当前账号没有该店的有效业务授权。')}
    const ref=await api<Reference>(base+'/reference');if(alive.current){setReference(ref);setDenied(false)}return ref;
  }
  function rememberConflict(e:unknown){if(!alive.current)return;setError((e as Error).message);if(e instanceof DraftConflict)setConflict(true)}
  async function lookup(draft:TaskDraft,ticket=generation.current){
    if(!draft.pending)return;
    const result=await api<Receipt>(`${base}/task-commands/${draft.pending.key}`,{headers:{'X-Expected-Actor':user.id},signal:AbortSignal.timeout(12000)});
    if(!alive.current||ticket!==generation.current)return;
    setReceipt(result);
    if(result.state==='COMMITTED'&&result.task){
      if(draft.state!=='COMMITTED')apply(await markDraftCommitted(scope,draft,result.task.id));
      setNotice('服务器已保存这条报事。此处不会再次建单，请查看原工单。');
    }else if(result.state==='CANCELLED'){
      apply(await reopenCancelledDraft(scope,draft),true);setReceipt(null);setNotice('原请求已停止提交，迟到请求不能再创建旧工单；现在可以重新编辑。');
    }else setNotice('暂未查到已保存结果，这不代表此前请求一定失败。可用原内容安全重试，或先停止原请求再修改。');
  }
  async function restore(){
    const ticket=++generation.current;
    setLoading(true);setError('');setConflict(false);setReceipt(null);editing.current=false;
    try{
      if(navigator.onLine){try{await context()}catch(e){if(e instanceof ApiError){setDenied(true);throw e}setNotice('暂时无法联网核对权限，可先保存本机内容；联网核对后才能提交。')}}
      const draft=await loadDraft(scope);if(!alive.current||ticket!==generation.current)return;apply(draft,true);
      setSaved(draft?.fields?'已恢复本机草稿':'');
      if(draft?.pending&&navigator.onLine){try{await lookup(draft,ticket)}catch(e){if(ticket===generation.current)rememberConflict(e)}}
    }catch(e){if(ticket===generation.current)rememberConflict(e)}finally{if(alive.current&&ticket===generation.current)setLoading(false)}
  }
  useEffect(()=>{
    alive.current=true;void restore();
    const changed=(event:Event)=>{const detail=(event as CustomEvent).detail;if(detail?.scope===key&&detail.writerId!==draftWriterId&&alive.current){setConflict(true);setError('草稿在另一标签页更新。请重新读取本机草稿后操作，不会自动覆盖。')}};
    const scrubbed=(event:Event)=>{const detail=(event as CustomEvent).detail;if(detail?.userId===user.id&&(detail.logout||Array.isArray(detail.allowedProperties)&&!detail.allowedProperties.includes(property.id))){void loadDraft(scope).then(draft=>{if(alive.current){apply(draft,true);setDenied(true);setNotice('登录或授权已变更，已清除本机正文；未确认请求仅保留结果核对标识。')}}).catch(rememberConflict)}};
    window.addEventListener('ops-draft-changed',changed);window.addEventListener('ops-draft-scrubbed',scrubbed);
    return()=>{alive.current=false;generation.current++;window.removeEventListener('ops-draft-changed',changed);window.removeEventListener('ops-draft-scrubbed',scrubbed)};
  },[key]);

  function persist(snapshot:DraftFields):Promise<TaskDraft|null>{
    const work=queue.current.catch(()=>{}).then(async()=>{
      if(!alive.current)throw new Error('表单已关闭，停止保存。');
      if(current.current?.state&&current.current.state!=='EDITING')throw new DraftConflict();
      if(!current.current&&!meaningful(snapshot))return null;
      const result=await saveDraft(scope,current.current,snapshot);apply(result);if(alive.current)setSaved('已保存本机草稿');return result;
    });queue.current=work;return work;
  }
  useEffect(()=>{
    if(loading||busy||conflict||denied||model?.pending||!editing.current||JSON.stringify(fields)===JSON.stringify(model?.fields))return;
    setSaved('正在保存本机草稿…');const timer=setTimeout(()=>{void persist(fields).catch(rememberConflict)},200);return()=>clearTimeout(timer);
  },[fields,loading,busy,conflict,denied,model?.revision]);
  function change<K extends keyof DraftFields>(field:K,value:DraftFields[K]){editing.current=true;setSaved('尚未保存最新修改');setFields(old=>({...old,[field]:value,...(field==='locationId'?{locationName:reference?.locations.find(l=>l.id===value)?.name||''}:{})}));setError('')}
  async function save(){setError('');try{await persist(latest.current)}catch(e){rememberConflict(e)}}
  async function close(){closing.current=true;if(!current.current?.pending&&!conflict&&!denied){try{await persist(latest.current)}catch(e){closing.current=false;rememberConflict(e);return}}onClose()}
  async function clear(){setBusy(true);setError('');try{await queue.current.catch(()=>{});if(current.current)await removeDraft(scope,current.current);editing.current=false;apply(null,true);setSaved('本机草稿已清除');setNotice('')}catch(e){rememberConflict(e)}finally{if(alive.current)setBusy(false)}}

  async function send(draft:TaskDraft,retrying:boolean){
    const pending=await verifyPending(scope,draft);if(!pending.pending?.payload)throw new Error('本机正文已清除，不能重试原内容；请先核对结果或停止原请求后重新填写。');
    const result=await api<{id:string}>(base+'/tasks',{method:'POST',headers:{'Idempotency-Key':pending.pending.key,'X-Expected-Actor':user.id},body:JSON.stringify(pending.pending.payload),signal:AbortSignal.timeout(15000)});
    if(retrying){const committed=await markDraftCommitted(scope,pending,result.id);apply(committed);if(alive.current){setReceipt({state:'COMMITTED',task:{id:result.id,title:pending.fields?.title||'已保存报事',status:'',version:0}});setNotice('已核实服务器保存成功，原请求只产生一张工单。')}}
    else {await removeDraft(scope,pending);if(alive.current)onDone()}
  }
  async function submit(event:FormEvent){
    event.preventDefault();setError('');if(!navigator.onLine){await save();setNotice('当前离线，只保存本机草稿，尚未发送给酒店。');return}
    setBusy(true);try{
      const stored=await persist(latest.current);if(!stored)throw new Error('请先填写报事内容。');
      if(!alive.current||closing.current)return;
      const ref=await context();
      if(!alive.current||closing.current)return;
      if(!ref.locations.some(l=>l.id===fields.locationId))throw new Error('原位置已停用或不可用，请重新选择当前有效位置。');
      const due=new Date(fields.dueLocal);if(!Number.isFinite(due.getTime()))throw new Error('请填写有效承诺时间。');
      const payload:TaskPayload={locationId:fields.locationId,assetId:null,title:fields.title.trim(),description:fields.description.trim(),category:fields.category,priority:fields.priority,dueAt:due.toISOString()};
      const frozen=await freezeDraft(scope,stored,payload);if(!frozen)throw new Error('无法保存提交请求，尚未发送。');apply(frozen);setReceipt({state:'NOT_FOUND'});setNotice('请求已固定，正在等待服务器结果。');await send(frozen,false);
    }catch(e){rememberConflict(e);if(alive.current&&current.current?.pending)setNotice('尚未核实服务器结果。内容和请求编号已固定，刷新后仍可核对或用原请求重试。')}finally{if(alive.current)setBusy(false)}
  }
  async function reconcile(){setBusy(true);setError('');try{await context();if(current.current?.pending)await lookup(await verifyOrCommitted())}catch(e){rememberConflict(e)}finally{if(alive.current)setBusy(false)}}
  async function verifyOrCommitted(){const draft=await loadDraft(scope);if(!draft||draft.id!==current.current?.id||draft.revision!==current.current?.revision)throw new DraftConflict();return draft}
  async function retry(){setBusy(true);setError('');try{await context();if(current.current)await send(await verifyPending(scope,current.current),true)}catch(e){rememberConflict(e)}finally{if(alive.current)setBusy(false)}}
  async function cancelPending(){
    setBusy(true);setError('');try{
      await context();const draft=await verifyOrCommitted();if(!draft.pending)throw new DraftConflict();
      const result=await api<Receipt>(`${base}/task-commands/${draft.pending.key}/cancel`,{method:'POST',headers:{'X-Expected-Actor':user.id},body:JSON.stringify({note:'用户停止未确认报事请求后重新编辑；不取消已经存在的工单'}),signal:AbortSignal.timeout(15000)});
      if(result.state==='COMMITTED'&&result.task){apply(await markDraftCommitted(scope,draft,result.task.id));setReceipt(result);setNotice('原请求实际上已保存，不能作为未提交请求撤销。请查看原工单。')}
      else if(result.state==='CANCELLED'){apply(await reopenCancelledDraft(scope,draft),true);setReceipt(null);setNotice('服务器已停止原请求，迟到的旧请求不会再建单；可以重新编辑。');setSaved('本机草稿可继续编辑')}
    }catch(e){rememberConflict(e)}finally{if(alive.current)setBusy(false)}
  }
  async function finish(open:boolean){setBusy(true);setError('');try{const id=receipt?.task?.id;if(current.current)await removeDraft(scope,current.current);if(alive.current){if(open&&id)onRecovered(id);else onDone()}}catch(e){rememberConflict(e)}finally{if(alive.current)setBusy(false)}}
  const locked=busy||loading||conflict||denied||!!model?.pending;
  const missingLocation=fields.locationId&&!reference?.locations.some(l=>l.id===fields.locationId);
  return <Modal title="快速报事" onClose={()=>{void close()}}>
    {!online&&<div className="info-banner"><WifiOff size={17}/><span>当前离线，只能保存本机草稿，不能确认工单已生效。</span></div>}
    {saved&&<p className="draft-save-status" role="status">{saved}{model?.updatedAt&&` · ${new Date(model.updatedAt).toLocaleTimeString('zh-CN')}`}</p>}
    {notice&&<p className="draft-explanation">{notice}</p>}<Message error={error}/>
    {conflict&&<button className="secondary" disabled={busy} onClick={()=>{void restore()}}>重新读取本机草稿</button>}
    {model?.pending&&<section className="draft-resolution"><h3>{receipt?.state==='COMMITTED'?'服务器已保存报事':'请求结果待核对'}</h3><p>请求编号：<code>{model.pending.key}</code></p><p className="form-note">等待核对时保留原内容，不会自动发送新请求。核对不到结果时也不能直接认为失败。</p>{receipt?.state==='COMMITTED'?<><p>{receipt.task?.title}</p><div className="catalog-actions"><button className="primary" disabled={busy} onClick={()=>finish(true)}>查看已提交任务</button><button className="secondary" disabled={busy} onClick={()=>finish(false)}>完成核对</button></div></>:<div className="catalog-actions"><button className="secondary" disabled={busy||!online||conflict||denied} onClick={reconcile}>联网核对结果</button><button className="primary" disabled={busy||!online||conflict||denied||!model.pending.payload} onClick={retry}>按原请求安全重试</button><button className="secondary" disabled={busy||!online||conflict||denied} onClick={cancelPending}>停止原请求并重新编辑</button></div>}</section>}
    {loading?<p className="form-intro">正在恢复本机草稿并核对当前权限…</p>:<form onSubmit={submit}><fieldset disabled={locked} className="draft-fields"><Field label="问题标题"><input value={fields.title} required maxLength={200} onChange={e=>change('title',e.target.value)} placeholder="例如：308空调不制冷"/></Field><div className="form-grid"><Field label="位置"><select value={fields.locationId} required onChange={e=>change('locationId',e.target.value)}><option value="" disabled>请选择位置</option>{missingLocation&&<option value={fields.locationId}>{fields.locationName||'上次选择的位置'}（联网核对可用性）</option>}{reference?.locations.map(l=><option key={l.id} value={l.id}>{l.name}</option>)}</select></Field><Field label="类别"><select value={fields.category} onChange={e=>change('category',e.target.value)}>{Object.entries(categories).map(([id,label])=><option key={id} value={id}>{label}</option>)}</select></Field><Field label="优先级"><select value={fields.priority} onChange={e=>change('priority',e.target.value)}>{Object.entries(priorities).map(([id,label])=><option key={id} value={id}>{label}</option>)}</select></Field><Field label="承诺时间"><input type="datetime-local" required value={fields.dueLocal} onChange={e=>change('dueLocal',e.target.value)}/></Field></div><Field label="具体情况"><textarea rows={4} required maxLength={5000} value={fields.description} onChange={e=>change('description',e.target.value)}/></Field></fieldset>
      <p className="form-note">草稿仅在此浏览器保存，正文保留24小时，退出登录会清除正文；未确认请求仅保留不含正文的核对标识。不保存照片或证件资料。安全与品质报事只有经服务器确认后才建立问题记录。</p>
      {!model?.pending&&<div className="draft-form-actions"><button type="button" className="secondary" disabled={locked} onClick={save}>保存本机草稿</button><button type="button" className="secondary" disabled={locked||!model} onClick={clear}>清除本机草稿</button><button className="primary" disabled={locked||!online}>{busy?'正在提交…':'创建报事'}</button></div>}
    </form>}
  </Modal>;
}
