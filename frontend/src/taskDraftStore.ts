// Browser-only task drafts. IndexedDB transactions protect revisions across tabs; server remains authoritative.
export type DraftScope={tenantId:string;userId:string;propertyId:string};
export type DraftFields={title:string;description:string;locationId:string;locationName:string;category:string;priority:string;dueLocal:string};
export type TaskPayload={locationId:string;assetId:null;title:string;description:string;category:string;priority:string;dueAt:string};
export type TaskDraft={scope:string;tenantId:string;userId:string;propertyId:string;id:string;revision:number;updatedAt:number;state:'EDITING'|'PENDING'|'COMMITTED';fields:DraftFields|null;pending:{key:string;payload:TaskPayload|null}|null;taskId?:string};
type Expected={id:string;revision:number}|null;
export class DraftConflict extends Error{constructor(){super('本机草稿已在另一标签页更新，请先重新读取，避免覆盖或重复提交。')}}
export const draftLifetime=24*60*60*1000;
export const scopeKey=(s:DraftScope)=>`${s.tenantId}/${s.userId}/${s.propertyId}`;
const channel=typeof BroadcastChannel!=='undefined'?new BroadcastChannel('hotel-ops-task-drafts-v1'):null;
const writerId=crypto.randomUUID();
let database:Promise<IDBDatabase>|null=null;
const blockedUsers=new Set<string>();
const allowedScopes=new Map<string,Set<string>>();
function publish(scope:string){window.dispatchEvent(new CustomEvent('ops-draft-changed',{detail:{scope,writerId}}));channel?.postMessage({scope,writerId});}
channel?.addEventListener('message',event=>{if(event.data?.scrubUser){void scrubDrafts(event.data.scrubUser,event.data.allowedProperties,false).catch(()=>{});return}window.dispatchEvent(new CustomEvent('ops-draft-changed',{detail:event.data}));});
export const draftWriterId=writerId;
function open():Promise<IDBDatabase>{
  if(!database)database=new Promise((resolve,reject)=>{
    const request=indexedDB.open('hotel-ops-task-drafts',1);
    request.onupgradeneeded=()=>request.result.createObjectStore('tasks',{keyPath:'scope'});
    request.onsuccess=()=>{request.result.onversionchange=()=>{request.result.close();database=null};resolve(request.result)};
    request.onerror=()=>{database=null;reject(new Error('无法打开本机草稿存储，请检查浏览器存储空间与权限。'))};
  });return database;
}
async function transaction<T>(action:(store:IDBObjectStore,set:(value:T)=>void,fail:(error:Error)=>void)=>void):Promise<T>{
  const db=await open();return new Promise((resolve,reject)=>{
    const tx=db.transaction('tasks','readwrite');let value:T,error:Error|undefined;
    tx.oncomplete=()=>resolve(value);tx.onerror=()=>reject(error||new Error('本机草稿保存失败；没有以此错误宣称服务器已接收。'));tx.onabort=()=>reject(error||new Error('本机草稿操作未完成。'));
    try{action(tx.objectStore('tasks'),v=>{value=v},e=>{error=e;tx.abort()})}catch(e){error=e as Error;tx.abort()}
  });
}
export function allowDraftUser(userId:string){blockedUsers.delete(userId)}
export async function loadDraft(scope:DraftScope):Promise<TaskDraft|null>{
  return transaction((store,set)=>{const request=store.get(scopeKey(scope));request.onsuccess=()=>{
    const value=request.result as TaskDraft|undefined;
    if(!value){set(null);return}
    if(Date.now()-value.updatedAt>draftLifetime){
      if(value.state==='EDITING'){store.delete(value.scope);set(null);return}
      if(value.fields||value.pending?.payload){value.fields=null;if(value.pending)value.pending.payload=null;value.revision++;store.put(value);}
    }
    set(value);
  }});
}
async function mutate(scope:DraftScope,expected:Expected,change:(old:TaskDraft|null)=>TaskDraft|null):Promise<TaskDraft|null>{
  assertAllowed(scope);
  const key=scopeKey(scope);
  const result=await transaction<TaskDraft|null>((store,set,fail)=>{const request=store.get(key);request.onsuccess=()=>{
    try{
      assertAllowed(scope);
      const current=(request.result||null) as TaskDraft|null;
      if(expected?(!current||current.id!==expected.id||current.revision!==expected.revision):current!==null)throw new DraftConflict();
      const next=change(current);if(next)store.put(next);else store.delete(key);set(next);
    }catch(e){fail(e as Error)}
  }});publish(key);return result;
}
export function saveDraft(scope:DraftScope,expected:Expected,fields:DraftFields):Promise<TaskDraft|null>{
  return mutate(scope,expected,current=>{
    if(current&&current.state!=='EDITING')throw new DraftConflict();
    return {scope:scopeKey(scope),...scope,id:current?.id||crypto.randomUUID(),revision:(current?.revision||0)+1,updatedAt:Date.now(),state:'EDITING',fields:{...fields},pending:null};
  });
}
export function freezeDraft(scope:DraftScope,current:TaskDraft,payload:TaskPayload):Promise<TaskDraft|null>{
  return mutate(scope,current,old=>{
    if(!old||old.state!=='EDITING')throw new DraftConflict();
    return {...old,revision:old.revision+1,updatedAt:Date.now(),state:'PENDING',pending:{key:crypto.randomUUID(),payload:{...payload}}};
  });
}
export async function verifyPending(scope:DraftScope,current:TaskDraft):Promise<TaskDraft>{
  assertAllowed(scope);
  const latest=await loadDraft(scope);
  if(!latest||latest.id!==current.id||latest.revision!==current.revision||!latest.pending||latest.state!=='PENDING')throw new DraftConflict();return latest;
}
export function markDraftCommitted(scope:DraftScope,current:TaskDraft,taskId:string):Promise<TaskDraft|null>{return mutate(scope,current,old=>old?{...old,revision:old.revision+1,updatedAt:Date.now(),state:'COMMITTED',taskId}:null)}
export function reopenCancelledDraft(scope:DraftScope,current:TaskDraft):Promise<TaskDraft|null>{return mutate(scope,current,old=>old?{...old,id:crypto.randomUUID(),revision:old.revision+1,updatedAt:Date.now(),state:'EDITING',pending:null,taskId:undefined}:null)}
export function removeDraft(scope:DraftScope,current:TaskDraft):Promise<TaskDraft|null>{return mutate(scope,current,()=>null)}
/** Remove content on logout/revocation; retain only an opaque command key until its outcome is resolved. */
export async function scrubDrafts(userId:string,allowedProperties?:string[],broadcast=true):Promise<void>{
  if(allowedProperties===undefined)blockedUsers.add(userId);
  else allowedScopes.set(userId,new Set(allowedProperties));
  await transaction<void>((store,set)=>{const cursor=store.openCursor();cursor.onsuccess=()=>{
    const row=cursor.result;if(!row){set(undefined);return}const draft=row.value as TaskDraft;
    if(draft.userId===userId&&(!allowedProperties||!allowedProperties.includes(draft.propertyId))){
      if(draft.state==='EDITING')row.delete();else row.update({...draft,fields:null,pending:draft.pending?{key:draft.pending.key,payload:null}:null,revision:draft.revision+1});
    }
    row.continue();
  }});
  window.dispatchEvent(new CustomEvent('ops-draft-scrubbed',{detail:{userId,logout:allowedProperties===undefined,allowedProperties}}));
  if(broadcast)channel?.postMessage({scrubUser:userId,allowedProperties});
}
function assertAllowed(scope:DraftScope){if(blockedUsers.has(scope.userId)||allowedScopes.has(scope.userId)&&!allowedScopes.get(scope.userId)!.has(scope.propertyId))throw new Error('登录或门店授权已变更，已停止写入这份草稿。')}
