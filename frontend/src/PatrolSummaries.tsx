import { useState } from 'react';
import type { FormEvent } from 'react';
import type { Property, Row } from './api';
import { Empty, Field, Message, useLoad, useMutation } from './ui';

const states:Record<string,string>={PREPARED:'来源已保存，待生成',RUNNING:'正在生成',DRAFT:'待人工核对',CONFIRMED:'已人工确认',DISCARDED:'已弃用'};
const failures:Record<string,string>={NOT_CONFIGURED:'模型未配置',TIMEOUT:'模型响应超时',GATEWAY_BUSY:'模型调用繁忙',INPUT_TOO_LARGE:'模型输入超过上限',OUTPUT_TOO_LARGE:'模型响应超过上限',INVALID_OUTPUT:'模型格式不符合约定',INVALID_CITATION:'模型引用无法核对',PROVIDER_RATE_LIMIT:'模型供应商限流',PROVIDER_HTTP_ERROR:'模型供应商返回失败',PROVIDER_UNAVAILABLE:'模型暂不可用',INTERRUPTED:'模型调用中断',ATTEMPT_INTERRUPTED:'上次调用未完成，已恢复规则草稿',STORE_LIMIT:'本店24小时AI尝试额度已用完'};
const time=(v:unknown)=>v?new Date(String(v)).toLocaleString('zh-CN'):'—';
type History={records:Row[];total:number;pageSize:number};
export function PatrolSummaries({property,planId,onPoint}:{property:Property;planId:string;onPoint:(id:string)=>void}){
  const base=`/properties/${property.id}/patrol-summaries`,[open,setOpen]=useState(false),[page,setPage]=useState(0),[revision,setRevision]=useState(0),[selected,setSelected]=useState<string|null>(null),[useAi,setUseAi]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState(''),mutate=useMutation();
  const {data:capability}=useLoad<{configured:boolean;canUseAi:boolean}>(open?base+'/capability':null),{data,error:loadError}=useLoad<History>(open?`${base}?planId=${planId}&page=${page}`:null,revision);
  const refresh=()=>setRevision(v=>v+1);
  async function create(){setBusy(true);setError('');try{const row=await mutate<{id:string}>(base,{planId,useAi:!!capability?.configured&&!!capability.canUseAi&&useAi});setPage(0);refresh();setSelected(row.id)}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
  return <details className="patrol-summaries" open={open} onToggle={e=>setOpen(e.currentTarget.open)}><summary>带来源的巡视管理摘要</summary><p className="form-note">汇集本计划已保存的状态、问题和最新异常，保留来源与生成时刻。摘要需人工核对，不能代替检查、整改或独立复核。</p>{open&&<>
    {capability?.configured&&capability.canUseAi?<label className="summary-consent"><input type="checkbox" checked={useAi} disabled={busy} onChange={e=>setUseAi(e.target.checked)}/>本次将点位名称、状态及原因摘录交给已配置模型辅助筛选重点</label>:<p className="form-note">{capability?.configured?'当前岗位使用规则摘要；模型辅助需店长/HQ确认。':'当前使用规则摘要，模型未配置。语音录入尚未接入。'}</p>}
    <button className="secondary" disabled={busy} onClick={create}>保存当前来源并准备摘要</button><Message error={error||loadError}/>
    {selected&&<SummaryDraft key={selected} base={base} id={selected} onChange={refresh} onPoint={onPoint}/>}
    <h4>摘要历史</h4>{data?.records.map(row=><article className="patrol-summary-history" key={String(row.id)}><p>{states[String(row.status)]} · {time(row.as_of)} · {String(row.creator_name)}</p><p className="form-note">{row.result_mode==='AI_SELECTION'?'模型辅助选取来源':row.result_mode==='RULE_BASED'?'规则摘要':'未生成'}</p><button className="secondary compact" onClick={()=>setSelected(String(row.id))}>查看摘要与来源</button></article>)}{data&&!data.records.length&&<Empty>尚未保存管理摘要</Empty>}<div className="section-actions"><span>共{data?.total??0}份 · 第{page+1}页</span><div className="action-buttons"><button className="secondary compact" disabled={page===0} onClick={()=>setPage(v=>v-1)}>上一页摘要</button><button className="secondary compact" disabled={!data||(page+1)*data.pageSize>=data.total} onClick={()=>setPage(v=>v+1)}>下一页摘要</button></div></div>
  </>}</details>;
}
function SummaryDraft({base,id,onChange,onPoint}:{base:string;id:string;onChange:()=>void;onPoint:(id:string)=>void}){
  const [revision,setRevision]=useState(0),[busy,setBusy]=useState(false),[error,setError]=useState(''),mutate=useMutation(),{data:row,error:loadError}=useLoad<Row>(`${base}/${id}`,revision);
  const refresh=()=>{setRevision(v=>v+1);onChange()};
  async function generate(){setBusy(true);setError('');try{await mutate(`${base}/${id}/generate`,{});refresh()}catch(e){setError((e as Error).message);refresh()}finally{setBusy(false)}}
  async function confirm(event:FormEvent<HTMLFormElement>){event.preventDefault();if(!row)return;const form=new FormData(event.currentTarget);setBusy(true);setError('');try{await mutate(`${base}/${id}/confirm`,{version:row.version,finalText:form.get('text'),note:form.get('note')});refresh()}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
  async function discard(){if(!row)return;const note=window.prompt('请填写弃用原因，原来源及生成记录继续保留。');if(!note?.trim())return;setBusy(true);setError('');try{await mutate(`${base}/${id}/discard`,{version:row.version,note});refresh()}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
  return <section className="patrol-summary-draft"><h4>摘要与人工核对</h4><Message error={error||loadError}/>{row&&<>
    <p>{states[String(row.status)]} · 截至 {time(row.as_of)} · 创建人 {String(row.creator_name)}</p><p className="form-note">{row.result_mode==='AI_SELECTION'?'模型辅助选取来源；数字与引用文字由系统按原记录组装。':row.result_mode==='RULE_BASED'?'规则摘要，未采用模型结果。':'当前来源已固定，生成后仍需人工核对。'}</p>
    {row.failure_code!=null&&<p className="form-note">{failures[String(row.failure_code)]||'模型未完成'}，已回退规则摘要。</p>}
    {row.sourceCurrent!==true&&<p className="message">原巡视记录已有变化。这是历史来源，不能确认成当前摘要；请重新保存当前来源。</p>}
    {row.canEdit===true&&row.status==='PREPARED'&&row.sourceCurrent===true&&<button className="primary" disabled={busy} onClick={generate}>生成待核对摘要</button>}
    {row.status==='RUNNING'&&<p className="form-note">调用正在处理，请稍后刷新。超过30秒未完成可恢复规则草稿，不重复调用模型。</p>}
    {row.canEdit===true&&row.status==='RUNNING'&&<button className="secondary" disabled={busy} onClick={generate}>核对生成状态或恢复草稿</button>}
    {row.original_text!=null&&<details open><summary>原始生成草稿</summary><pre className="summary-text">{String(row.original_text)}</pre></details>}
    {row.canEdit===true&&row.status==='DRAFT'&&row.sourceCurrent===true&&<form onSubmit={confirm}><Field label="核对后的巡视摘要"><textarea name="text" rows={7} required maxLength={10000} defaultValue={String(row.original_text)}/></Field><Field label="摘要核对与修正说明"><textarea name="note" rows={2} required maxLength={2000} placeholder="说明核对了哪些原记录，以及修改或保留的依据"/></Field><button className="primary" disabled={busy}>确认保存人工摘要</button></form>}
    {row.status==='CONFIRMED'&&<><h5>人工确认版本</h5><pre className="summary-text">{String(row.final_text)}</pre><p>确认人：{String(row.creator_name)} · {time(row.decided_at)}</p></>}
    {row.correction_note!=null&&<p className="patrol-receipt">核对 / 弃用说明：{String(row.correction_note)}</p>}
    <details><summary>核对固定来源清单</summary><p className="form-note">来源校验值：{String(row.source_sha256)}</p>{(row.sources as Row[]).map(source=><article className="patrol-summary-source" key={String(source.id)}><button className="row-link" onClick={()=>onPoint(String(source.id))}>查看原点位记录</button><p>{String(source.text)}</p><small>来源 {String(source.id)}</small></article>)}</details>
    {row.provider_model!=null&&<p className="form-note">模型：{String(row.provider_model)} · 规则版本：{String(row.prompt_version)} · 调用耗时：{row.latency_ms==null?'待完成':`${String(row.latency_ms)}ms`} · 供应商报告用量：{row.input_tokens==null?'未知':String(row.input_tokens)} / {row.output_tokens==null?'未知':String(row.output_tokens)} tokens。未核算实际费用。</p>}
    <div className="action-buttons"><button className="secondary compact" disabled={busy} onClick={refresh}>刷新摘要记录</button>{row.canEdit===true&&['PREPARED','DRAFT'].includes(String(row.status))&&<button className="secondary compact" disabled={busy} onClick={discard}>弃用本摘要</button>}</div>
  </>}</section>;
}
