import { useState } from 'react';
import type { Property,Row } from './api';
import { Field,Message,Empty,useLoad } from './ui';
import { Pagination,DateRange } from './RecordQueries';
export function AuditHistory({property}:{property:Property}){
  const [page,setPage]=useState(0),[search,setSearch]=useState(''),[start,setStart]=useState(''),[end,setEnd]=useState('');
  const query=new URLSearchParams({page:String(page),search,...(start?{start}:{}),...(end?{end}:{})});
  const {data,error}=useLoad<{records:Row[];total:number}>(`/properties/${property.id}/audit-records?${query}`);
  return <section className="panel"><h2>操作审计</h2><Field label="搜索审计动作、对象编号或操作人"><input value={search} maxLength={100} onChange={e=>{setSearch(e.target.value);setPage(0)}}/></Field><DateRange start={start} end={end} onChange={(a,b)=>{setStart(a);setEnd(b);setPage(0)}}/><Message error={error}/><div className="table-wrap"><table><thead><tr><th>时间</th><th>操作人</th><th>动作</th><th>对象编号</th><th>记录</th></tr></thead><tbody>{data?.records.map(r=><tr key={String(r.id)}><td>{new Date(String(r.created_at)).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai'})}</td><td>{String(r.actor)}</td><td>{String(r.action)}</td><td>{String(r.object_id)}</td><td className="audit-detail">{JSON.stringify(r.details)}</td></tr>)}</tbody></table></div>{data&&!data.records.length&&<Empty>当前筛选下没有操作记录</Empty>}<Pagination page={page} total={data?.total} loading={!data} onChange={setPage}/><p className="form-note">按登记时间及编号稳定分页；受限内容按当前岗位隐藏，审计原记录保留。</p></section>;
}
