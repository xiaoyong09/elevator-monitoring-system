import { useEffect } from 'react';
import { Field } from './ui';

export type RecordPage<T>={records:T[];total:number;page:number;pageSize:number};
export function Pagination({page,total,pageSize=20,onChange,loading=false}:{page:number;total?:number;pageSize?:number;onChange:(page:number)=>void;loading?:boolean}){
  const pages=Math.max(1,Math.ceil((total||0)/pageSize));
  useEffect(()=>{if(total!==undefined&&page>=pages)onChange(pages-1)},[page,total,pages,onChange]);
  return <div className="record-pagination" role="navigation" aria-label="记录分页"><span>{total===undefined?'正在读取记录…':`共 ${total} 项 · 第 ${page+1} / ${pages} 页`}</span><div><button className="secondary compact" disabled={loading||page===0} onClick={()=>onChange(page-1)}>上一页</button><button className="secondary compact" disabled={loading||total===undefined||page+1>=pages} onClick={()=>onChange(page+1)}>下一页</button></div></div>;
}
export function DateRange({start,end,onChange}:{start:string;end:string;onChange:(start:string,end:string)=>void}){
  return <div className="record-date-range"><Field label="登记起始日期"><input type="date" value={start} onChange={e=>onChange(e.target.value,end)}/></Field><Field label="登记结束日期"><input type="date" value={end} onChange={e=>onChange(start,e.target.value)}/></Field><span className="form-note">按北京时间登记日期筛选</span></div>;
}
