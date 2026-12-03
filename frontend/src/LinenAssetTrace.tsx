import { useState } from 'react';
import { Empty, Field, Message, Modal, useLoad } from './ui';

type TraceRow={event_key:string;category:string;event_type:string;source_kind:string;source_id:string;batch_id:string|null;batch_reference:string|null;uid:string|null;reference:string|null;event_time:string;business_day:string|null;actor_id:string;actor_name:string|null;note:string|null;status:string};
type Trace={asset:{id:string;asset_code:string;asset_status:string;version:number;current_uid:string|null;current_state:string};records:TraceRow[];hasMore:boolean;observedAt:string};
const categories:Record<string,string>={ALL:'全部记录',ASSET:'建档与换卡',LAUNDRY:'原送洗与实收',QUALITY:'独立质量复核',REWASH:'逐件返洗',DISPOSAL:'逐件报损处置',SHORTAGE:'缺失与找回登记',FOUND:'找回验收与实物处理',RECOGNITION:'历史合格份额身份补认'};
const states:Record<string,string>={DISPOSED:'已实际处置，永久停用',FOUND_REWASH:'找回隔离实物返洗在途',FOUND_DISPOSAL:'找回隔离实物报损跟进中',ISOLATED:'缺失/找回隔离停用',RETIRED:'已停用',IN_LAUNDRY:'原送洗在途',IN_REWASH:'逐件返洗在途',QUALITY_HELD:'现场质量待处理',AVAILABLE:'已启用，当前无洗涤占用'};
const sources:Record<string,string>={IDENTITY_RECOGNITION:'历史身份补认单',ASSET:'资产建档',AUDIT:'状态操作记录',TAG_HISTORY:'换卡记录',BATCH:'送洗单',RECEIPT:'原实收单',QUALITY:'质量复核单',REWASH:'返洗单',REWASH_RECEIPT:'返洗实收单',DISPOSAL:'报损处置单',SHORTAGE:'缺失找回单',FOUND_ACCEPTANCE:'找回验收单',FOUND_REWASH:'找回实物返洗单',FOUND_DISPOSAL:'找回实物报损单'};
const results:Record<string,string>={VOID_RECOGNITION:'该次历史补认后来已作废',ACTIVE:'启用',RETIRED:'停用',OUT:'在途',ACCEPTED:'现场合格',HELD:'现场质量待处理',RESTORE:'恢复使用',ISOLATE:'继续隔离',BOUND:'已绑定',UNBOUND:'已解绑'};
const labels:Record<string,string>={ASSET_CREATED:'单件建档',ASSET_STATE:'调整资产状态',TAG_BOUND:'绑定NFC卡',TAG_UNBOUND:'解绑NFC卡',DISPATCHED:'原单件实际送洗',RECEIVED_ACCEPTED:'原单件实收合格',RECEIVED_HELD:'原单件实收待处理',REWASH_SENT:'逐件实际返洗',REWASH_RECEIVED_ACCEPTED:'逐件返洗实收合格',REWASH_RECEIVED_HELD:'逐件返洗实收待处理',SHORTAGE_FOUND:'找到原实物并隔离',FOUND_REWASH_SENT:'找回隔离实物实际返洗',FOUND_REWASH_RETURNED:'找回实物返洗收回，仍隔离'};
for(const [prefix,name] of Object.entries({QUALITY:'单件质量复核',DISPOSAL:'单件报损',SHORTAGE:'单件缺失结案',FOUND_ACCEPTANCE:'找回实物验收',FOUND_DISPOSAL:'找回实物报损',RECOGNITION:'历史身份补认'})){
  for(const [phase,verb] of Object.entries({REQUESTED:'申请',APPROVED:'独立批准',REJECTED:'驳回',CANCELLED:'撤回',DISPOSED:'实际处置',VOID:'独立作废'}))labels[prefix+'_'+phase]=name+' · '+verb;
}
const time=(v:string)=>new Date(v).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai'});

export function LinenAssetTrace({base,assetId,onClose}:{base:string;assetId:string;onClose:()=>void}){
  const [category,setCategory]=useState('ALL'),[offset,setOffset]=useState(0),[revision,setRevision]=useState(0);
  const {data,error}=useLoad<Trace>(base+'/'+assetId+'/trace?category='+category+'&offset='+offset+'&limit=20',revision);
  return <Modal title="单件布草流转追溯" onClose={onClose}>
    <p>按原资产连续查看建档、换卡、洗涤和处置。每条保留当次记录的UID；时间为系统登记时间，现场业务日期另列。</p>
    <div className="form-grid"><Field label="单件追溯记录类别"><select value={category} onChange={e=>{setCategory(e.target.value);setOffset(0)}}>{Object.entries(categories).map(([v,label])=><option key={v} value={v}>{label}</option>)}</select></Field><button className="secondary compact" onClick={()=>{setOffset(0);setRevision(v=>v+1)}}>刷新单件追溯</button></div>
    <Message error={error}/>
    {data&&<><div className="linen-receipt trace-current" data-trace-current><strong>{data.asset.asset_code} · 当前：{states[data.asset.current_state]||data.asset.current_state}</strong><p>当前UID：{data.asset.current_uid||'未绑定'}<br/>资产版本：{data.asset.version}<br/>查询时间：{time(data.observedAt)}</p></div>
      <p className="form-note">历史结论只代表当次操作。姓名为当前名称，身份以账号ID为准；数量记录不能推定为该单件的经历。翻页期间如有新操作，请刷新后重新核对。</p>
      {data.records.map(e=><article className="linen-receipt linen-trace-event" key={e.event_key} data-trace-event={e.event_type}>
        <strong>{labels[e.event_type]||e.event_type}</strong><p>{time(e.event_time)}<br/>当次UID：{e.uid||'本记录未记载'}{e.business_day&&<><br/>现场业务日期：{e.business_day}</>}{results[e.status]&&<><br/>{e.event_type==='FOUND_ACCEPTANCE_REQUESTED'?'建议结论':'当次结果'}：{results[e.status]}</>}{e.reference&&<><br/>原编号/凭单：{e.reference}</>}{e.batch_reference&&<><br/>原送洗批次：{e.batch_reference}</>}<br/>操作人：{e.actor_name||'未记录姓名'}<br/>操作账号：{e.actor_id}<br/>来源单据：{sources[e.source_kind]||e.source_kind} · {e.source_id}<br/>依据：{e.note||'本记录未记载原始说明'}</p>
      </article>)}
      {!data.records.length&&<Empty>此类别暂无该单件记录。</Empty>}
    </>}
    <div className="modal-actions"><button className="secondary" disabled={!data||!offset} onClick={()=>setOffset(v=>Math.max(0,v-20))}>追溯上一页</button><span>第 {offset/20+1} 页</span><button className="secondary" disabled={!data?.hasMore||offset>=10000} onClick={()=>setOffset(v=>v+20)}>追溯下一页</button></div>
  </Modal>;
}
