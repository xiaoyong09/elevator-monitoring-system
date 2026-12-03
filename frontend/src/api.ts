export class ApiError extends Error { status: number; code?:string; constructor(status:number,message:string,code?:string){ super(message);this.status=status;this.code=code; } }
let csrf:{token:string;header:string}|null=null;
export async function refreshCsrf(){const r=await fetch('/api/auth/csrf',{credentials:'same-origin'});if(!r.ok)throw new ApiError(r.status,'无法连接服务');csrf=await r.json();}
export async function api<T=unknown>(path:string,options:RequestInit={}):Promise<T>{
  const headers=new Headers(options.headers);
  const mutation=options.method&&!['GET','HEAD','OPTIONS'].includes(options.method);
  if(mutation){if(!csrf)await refreshCsrf();headers.set(csrf!.header,csrf!.token);if(!(options.body instanceof FormData)&&!headers.has('Content-Type'))headers.set('Content-Type','application/json');}
  const r=await fetch('/api'+path,{...options,headers,credentials:'same-origin'});
  if(r.status===204)return undefined as T;
  const body=await r.json().catch(()=>({message:'服务响应异常'}));
  if(!r.ok){if(r.status===401&&!path.startsWith('/auth/login')||body.code==='ACTOR_CHANGED')window.dispatchEvent(new Event('ops-session-expired'));if(r.status===403)window.dispatchEvent(new Event('ops-permissions-changed'));throw new ApiError(r.status,body.message||'请求失败',body.code);}
  return body as T;
}
export const command=<T=unknown>(path:string,body:unknown)=>api<T>(path,{method:'POST',headers:{'Idempotency-Key':crypto.randomUUID()},body:JSON.stringify(body)});
export async function download(path:string,body:unknown):Promise<Blob>{
  if(!csrf)await refreshCsrf();
  const r=await fetch('/api'+path,{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json',[csrf!.header]:csrf!.token},body:JSON.stringify(body)});
  if(!r.ok){const e=await r.json().catch(()=>({message:'导出失败'}));throw new ApiError(r.status,e.message||'导出失败');}
  return r.blob();
}
export type Row=Record<string,unknown>;
export type Property={id:string;name:string;code:string;room_count:number;role_code:string;cleaning_reception?:boolean};
export type User={id:string;tenantId:string;name:string;username:string;development:boolean;tenantAdmin:boolean;passwordChangeRequired:boolean;properties:Property[]};
export type Task={id:string;title:string;description:string;category:string;priority:string;status:string;version:number;location_id:string;location_name:string;assignee_id:string|null;assignee_name:string|null;created_by:string|null;creation_executor?:string;maintenance?:{plan_id:string;scheduled_at:string;plan_snapshot:string};submitted_by:string|null;created_at:string;due_at:string;severity?:string;safety_reviewer_id?:string|null;safety_reviewer_name?:string|null;inspection_inspector_id?:string|null;events?:{actor:string;action:string;note:string;created_at:string;to_status:string}[]};
export type Location={id:string;name:string;kind:string};
export type Reference={locations:Location[];people:{id:string;display_name:string;role_code:string}[]};
