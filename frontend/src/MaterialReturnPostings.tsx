import { ReturnReinstatements } from './ReturnReinstatements';
import { CorrectionReviewers } from './CorrectionReviewers';
import { useState } from 'react';
import type { FormEvent } from 'react';
import type { Property,Row } from './api';
import { Field,Message,useLoad,useMutation } from './ui';

const states:Record<string,string>={REVIEW:'待独立批准入账',POSTED:'已调整本站库存',REJECTED:'已退回入账',CANCELLED:'已撤回入账'};
export function MaterialReturnPostings({property,caseId}:{property:Property;caseId:string}){
  const base=`/properties/${property.id}/material-return-postings`,[revision,setRevision]=useState(0),[preview,setPreview]=useState(false),[linkCounts,setLinkCounts]=useState(false),[singleCount,setSingleCount]=useState(false),[error,setError]=useState(''),[busy,setBusy]=useState(false),mutate=useMutation();
  const {data,error:loadError}=useLoad<{records:Row[];total:number;canRequest:boolean;actorId:string}>(`${base}?caseId=${caseId}`,revision);
  const {data:source,error:sourceError}=useLoad<{source:Row;sourceSha256:string}>(preview?`${base}/source/${caseId}${linkCounts?'?linkCounts=true':singleCount?'?singleCount=true':''}`:null,revision);
  async function reload(){setPreview(false);setRevision(v=>v+1)}
  async function request(event:FormEvent<HTMLFormElement>){event.preventDefault();if(!data||!source)return;const form=new FormData(event.currentTarget);setBusy(true);setError('');try{await mutate(base,{caseId,sourceSha256:source.sourceSha256,reason:form.get('reason'),ledgerReference:form.get('reference'),confirmedInternalPosting:form.get('confirmed')==='on',...(linkCounts?{debitCountId:(source.source.debitCount as Row)?.id,creditCountId:(source.source.creditCount as Row)?.id,confirmedCountsRebased:form.get('confirmed')==='on'}:singleCount?{singleCountId:(source.source.singleCount as Row)?.id,singleCountSide:source.source.singleCountSide,confirmedCountsRebased:form.get('confirmed')==='on'}:{})},data.actorId);await reload()}catch(e){setError((e as Error).message+'；结果不明时先刷新入账记录核对。')}finally{setBusy(false)}}
  async function decide(row:Row,action:string){if(!data)return;const note=window.prompt(action==='approve'?(row.posting_mode==='SINGLE_COUNT'?'请独立核对单端实盘和未实盘另一端的补差。已实盘端余额和版本不变，另一端按原误记量补差；酒店主账另行核对。请填写依据。':row.posting_mode==='COUNT_LINKED'?'请独立核对两端最新实盘已重定余额和原事实。本次仅纠正有效退库量，不增减库存、不生成实物流转；酒店主账另行核对。请填写核对依据。':'本次将按原价格和原路径调整本站库存，酒店主账须另行核对。请填写独立核对依据；有后续实盘或来源变化时仍会阻断。'):'请填写退回或撤回入账依据。');if(!note?.trim())return;setBusy(true);setError('');try{await mutate(`${base}/${String(row.id)}/${action}`,{version:row.version,note,confirmedOriginalPath:true},data.actorId);await reload()}catch(e){setError((e as Error).message+'；请刷新入账记录核对当前状态。')}finally{setBusy(false)}}
  return <section className="return-postings" aria-label="原退库受控入账"><h4>原退库多记 · 受控入账</h4><p className="form-note">事实核对与入账分别留痕。直接入账由独立批准后调整本站库存；两端已实盘时另行关联核对，不重复增减库存；仅一端实盘时须另选单端补差。原退库原文保留。酒店现有主账须按凭单另行处理。</p><Message error={error||loadError||sourceError}/>
    {data?.canRequest&&!data.records.some(r=>['REVIEW','POSTED'].includes(String(r.status)))&&<button className="secondary" disabled={busy} onClick={()=>{setLinkCounts(false);setSingleCount(false);setPreview(v=>!v)}}>预览原退库入账影响</button>}
    {preview&&source&&data&&<form className="return-posting-form" onSubmit={request}>
      <p>{String(source.source.itemName)} · 本次纠正 {String(source.source.quantity)} {String(source.source.unit)}</p>
      {singleCount?<>
        <SingleCountFacts source={source.source}/>
        {source.source.singleCountReady!==true&&<p role="alert" className="message">尚未具备唯一一端的最新后续实盘。两端都有实盘时须改用两端关联。</p>}
      </>:linkCounts?<>
        <p>两端实盘关联：已批准的实盘已重定两端余额，本次仅纠正原退库有效量，不增减库存、不增加耗用、不生成新实物移动。</p>
        <CountFacts source={source.source}/>
        {source.source.countLinkReady!==true&&<p role="alert" className="message">尚未具备两端最新后续实盘。须先分别实际清点并独立批准，单端实盘不能沿用本流程。</p>}
      </>:<p>减少 {String(source.source.debitLocationName)}，增加 {String(source.source.creditLocationName)}；原参考单价 {String(source.source.referencePrice)}。</p>}
      <p>当前余额：原接收端 {String(source.source.debitBalance)}；原发出端 {String(source.source.creditBalance)}。原退库有效量 {String(source.source.effectiveReturnQuantity)}。</p>
      {!linkCounts&&!singleCount&&source.source.countBlocked===true?<>
        <p role="alert" className="message">已有后续批准实盘，本入口禁止直接调整。请核对两端实盘与原凭单，不重复增减已重定的库存。</p>
        <button type="button" className="secondary" onClick={()=>{setLinkCounts(true);setSingleCount(false)}}>核对两端实盘关联</button>
        <button type="button" className="secondary" onClick={()=>{setSingleCount(true);setLinkCounts(false)}}>核对单端实盘补差</button>
      </>:(singleCount?source.source.singleCountReady===true:!linkCounts||source.source.countLinkReady===true)&&<>
        <Field label="原退库入账处理原因"><textarea name="reason" required maxLength={2000}/></Field>
        <Field label="酒店主账处理或待处理凭单编号"><input name="reference" required maxLength={200}/></Field>
        <label><input name="confirmed" type="checkbox" required/>{singleCount?'已核对唯一一端实盘已重定余额，该端不再调整；本次只对未实盘另一端补差，不增加耗用，酒店主账另行核对':linkCounts?'已逐端核对实盘凭单和原误记，两端余额均已由实盘重定；本次不再调整库存，只纠正有效退库量，酒店主账另行核对':'已核对本次会调整本站库存，酒店主账另行核对；原退库未发生的数量不是新实物移动'}</label>
        <button className="primary" disabled={busy}>{singleCount?'申请单端实盘补差':linkCounts?'申请两端实盘关联核对':'申请原退库受控入账'}</button>
      </>}
    </form>}
    {data?.records.map(r=><article className="supply-receipt" key={String(r.id)}><strong>{r.posting_mode==='SINGLE_COUNT'&&r.status==='POSTED'?'已完成单端补差 · 已实盘端未变':r.posting_mode==='COUNT_LINKED'&&r.status==='POSTED'?'已关联两端实盘 · 未重复调库存':states[String(r.status)]}</strong><p>申请：{String(r.requester_name)} · {String(r.reason)}</p><p>原退库编号 {String((r.source as Row).returnId)} · 纠正量 {String((r.source as Row).quantity)} · 酒店主账凭单 {String(r.ledger_reference)}</p>{r.posting_mode==='COUNT_LINKED'&&<CountFacts source={r.source as Row}/>}{r.posting_mode==='SINGLE_COUNT'&&<SingleCountFacts source={r.source as Row}/>}<p>{r.posting_mode==='COUNT_LINKED'?'仅纠正有效退库量，不增减库存；原实盘和退库保留。':''}</p>{r.decision_note!=null&&<p>决定：{String(r.decider_name)} · {String(r.decision_note)}{r.movement_id!=null?` · 本站流水 ${String(r.movement_id)}`:''}</p>}{r.status==='REVIEW'&&data.canRequest&&<div className="action-buttons">{data.canRequest&&<CorrectionReviewers base={base} kind="return" id={String(r.id)}/>}{r.canDecide===true&&<><button className="primary" disabled={busy} onClick={()=>decide(r,'approve')}>独立批准原退库入账</button><button className="secondary" disabled={busy} onClick={()=>decide(r,'reject')}>退回原退库入账</button></>}<button className="secondary" disabled={busy} onClick={()=>decide(r,'cancel')}>撤回待处理入账</button></div>}{r.status==='POSTED'&&data.canRequest&&<ReturnReinstatements property={property} postingId={String(r.id)}/>}</article>)}
    <p className="form-note">原退库登记人、事实申请／核对人、入账申请人及两端实盘参与人均不能批准本次入账。刷新可核对原申请和最终结果，避免重复申请。</p><button className="secondary" disabled={busy} onClick={()=>{setPreview(false);setError('');setRevision(v=>v+1)}}>刷新原退库入账记录</button>
  </section>;
}

function CountFacts({source}:{source:Row}){
  return <div className="count-facts">{(['debitCount','creditCount'] as const).map((side,index)=>{
    const count=source[side] as Row|null|undefined;
    return <article className="supply-receipt" key={side}><strong>{index===0?'原接收端':'原发出端'} · {String(source[index===0?'debitLocationName':'creditLocationName'])}</strong>
      {count?<><p>实盘编号 {String(count.id)} · {String(count.counterName)}清点／{String(count.approverName)}批准</p>
        <p>原账面 {String(count.bookQuantity)} → 实盘 {String(count.countedQuantity)} {String(source.unit)} · 批准 {new Date(String(count.approvedAt)).toLocaleString('zh-CN')}</p>
        <p>清点依据：{String(count.countNote)}；批准依据：{String(count.approvalNote)}</p></>:<p>尚无已批准后续实盘</p>}
    </article>;
  })}</div>;
}

function SingleCountFacts({source}:{source:Row}){
  const count=source.singleCount as Row|null|undefined,debit=source.singleCountSide==='DEBIT';
  return <div className="count-facts">{source.singleCountReady===true&&<p>单端实盘补差：{String(source[debit?'debitLocationName':'creditLocationName'])}已实盘，该端库存量和版本不变；{String(source[debit?'creditLocationName':'debitLocationName'])}未实盘，{debit?'增加':'减少'} {String(source.quantity)} {String(source.unit)}。不增加耗用，不是新的实物调拨。</p>}
    {count&&<article className="supply-receipt"><strong>原{debit?'接收':'发出'}端实盘 {String(count.id)}</strong><p>{String(count.counterName)}清点／{String(count.approverName)}批准 · 原账面 {String(count.bookQuantity)} → 实盘 {String(count.countedQuantity)} {String(source.unit)}</p><p>清点 {new Date(String(count.countedAt)).toLocaleString('zh-CN')} · 批准 {new Date(String(count.approvedAt)).toLocaleString('zh-CN')}</p><p>清点依据：{String(count.countNote)}；批准依据：{String(count.approvalNote)}</p></article>}
  </div>;
}
