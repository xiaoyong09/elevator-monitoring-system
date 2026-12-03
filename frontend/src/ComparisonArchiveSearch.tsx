import { useState } from 'react';
import type { FormEvent } from 'react';
import type { Property } from './api';
import { Empty, Field, Message, Modal, useLoad } from './ui';

type SearchRow={archive_id:string;scope_id:string;scope_code:string;scope_name:string;scope_status:string;input_state:string;scope_current_version:number;created_at:string;creator_name:string;note:string;evidence_sha256:string;payload_sha256:string;html_sha256:string;start_date:string;end_date:string;criteria:string;source_reference:string};
type ScopeRef={id:string;name:string;status:string;inputState:string;version:number};

export function ComparisonArchiveSearch({property,onOpen,onClose}:{property:Property;onOpen:(scope:ScopeRef)=>void;onClose:()=>void}){
  const [query,setQuery]=useState(''),[revision,setRevision]=useState(0),[offset,setOffset]=useState(0);
  const base='/properties/'+property.id+'/comparison-archives';
  const {data,error}=useLoad<{records:SearchRow[];hasMore:boolean;query:string}>(base+'?offset='+offset+'&limit=20&q='+encodeURIComponent(query),revision);
  function submit(e:FormEvent){e.preventDefault();setOffset(0);setRevision(v=>v+1)}
  return <Modal title="检索范围比较留档" onClose={onClose}><p>只检索您当前对全部成员店均有店长/HQ岗位的留档。结果仅显示元数据；打开后仍按当前权限检查下载。</p><form onSubmit={submit}><Field label="范围编码、名称、留档说明或留档人"><input value={query} maxLength={100} onChange={e=>setQuery(e.target.value)} placeholder="例如：月度、ARCHIVE、陈店长"/></Field><div className="modal-actions"><button className="primary">检索留档</button><button type="button" className="secondary" onClick={()=>{setQuery('');setOffset(0);setRevision(v=>v+1)}}>清空</button></div></form><Message error={error}/>{data?.records.map(row=><article className="linen-receipt scope-archive" key={row.archive_id}><strong>{row.scope_code} · {row.scope_name}</strong><p>{row.start_date} 至 {row.end_date} · {row.scope_status==='RETIRED'?'已撤销保留历史':row.input_state==='STALE'?'当前依据已变化':'保存时已批准'}<br/>留档说明：{row.note}<br/>生成于 {new Date(row.created_at).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai'})} · {row.creator_name}<br/>留档ID：{row.archive_id}<br/>原范围依据SHA256：{row.evidence_sha256}</p><button className="secondary compact" onClick={()=>onOpen({id:row.scope_id,name:row.scope_name,status:row.scope_status,inputState:row.input_state,version:row.scope_current_version})}>打开该范围留档</button></article>)}{data&&data.records.length===0&&<Empty>没有找到当前可访问的范围留档。</Empty>}<div className="modal-actions"><button className="secondary" disabled={!offset} onClick={()=>setOffset(v=>Math.max(0,v-20))}>检索上一页</button><span>第 {offset/20+1} 页</span><button className="secondary" disabled={!data?.hasMore||offset>=10000} onClick={()=>setOffset(v=>v+20)}>检索下一页</button></div></Modal>
}
