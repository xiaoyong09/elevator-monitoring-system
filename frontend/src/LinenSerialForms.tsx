import { useState } from 'react';
import type { FormEvent } from 'react';
import { Field, Message, Modal, useLoad, useMutation } from './ui';
import { FoundTreatments } from './LinenFoundTreatments';
import type { FoundRewash, FoundDisposal } from './LinenFoundTreatments';
import { FoundAcceptances } from './LinenFoundAcceptances';
import type { FoundAcceptance } from './LinenFoundAcceptances';
import { SerialShortages } from './LinenSerialShortages';
import type { SerialShortage, ShortageCandidate } from './LinenSerialShortages';
import { SerialDisposals } from './LinenSerialDisposals';
import type { SerialDisposal } from './LinenSerialDisposals';
import { SerialRewashes } from './LinenSerialRewashForms';
import type { SerialRewash } from './LinenSerialRewashForms';

export type SerialPiece={asset_id:string;asset_code:string;uid:string;asset_version:number;tag_version:number;spec_id:string;spec_name:string};
const today=()=>new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai'}).format(new Date());

export function SerialDispatch({assetBase,pieces,onClose,onDone}:{assetBase:string;pieces:SerialPiece[];onClose:()=>void;onDone:()=>void}){
  const [error,setError]=useState(''),[busy,setBusy]=useState(false),[untagged,setUntagged]=useState('0');
  const mutate=useMutation(),base=assetBase.replace(/\/linen-assets$/,'/linen/serial-batches');
  async function submit(e:FormEvent<HTMLFormElement>){
    e.preventDefault();setBusy(true);setError('');const f=new FormData(e.currentTarget);
    try{await mutate(base,{specId:pieces[0].spec_id,batchReference:f.get('reference'),laundryName:f.get('laundry'),laundryContact:f.get('contact'),counterparty:f.get('counterparty'),expectedDate:f.get('expected'),note:f.get('note'),untaggedQuantity:Number(untagged),untaggedConfirmed:f.get('confirmed')==='on',assets:pieces.map(p=>({assetId:p.asset_id,version:p.asset_version,uid:p.uid,tagVersion:p.tag_version}))});onDone();}
    catch(e){setError((e as Error).message);}finally{setBusy(false);}
  }
  return <Modal title="确认单件与混合送洗" onClose={onClose}><form onSubmit={submit}>
    <h3>{pieces[0]?.spec_name} · 已识别 {pieces.length} 件</h3>
    <p>本次只包含下列同规格单件。总送洗件数由单件清单加未标识件数计算，不能将已识别单件再算入未标识数量。</p>
    <details><summary>查看固定单件清单</summary>{pieces.map(p=><p key={p.asset_id}>{p.asset_code} · UID {p.uid}</p>)}</details>
    <Field label="另外清点的未标识件数"><input type="number" min="0" max={1000000000-pieces.length} step="1" value={untagged} onChange={e=>setUntagged(e.target.value)} required/></Field>
    <p>合计送洗：{pieces.length+Number(untagged||0)} 件</p>
    {Number(untagged)>0&&<label className="group-price-option"><input name="confirmed" type="checkbox" required/><span>我已单独清点未标识实物，确认不包含上列单件</span></label>}
    <Field label="单件送洗交接编号"><input name="reference" required maxLength={100}/></Field>
    <Field label="单件送洗洗涤方"><input name="laundry" required maxLength={200}/></Field>
    <Field label="单件送洗联系安排"><input name="contact" required maxLength={300}/></Field>
    <Field label="单件送洗对方交接人"><input name="counterparty" required maxLength={200}/></Field>
    <Field label="单件预计收回日期"><input name="expected" type="date" required defaultValue={today()}/></Field>
    <Field label="单件送洗原单与去重依据"><textarea name="note" required maxLength={2000} rows={3}/></Field>
    <p className="form-note">确认会登记已实际发生的送洗。服务端再次检查版本、绑定及在洗占用，任何冲突整笔拒绝；此清单不证明硬件已读卡。</p>
    <Message error={error}/><div className="modal-actions"><button type="button" className="secondary" onClick={onClose}>返回核对</button><button className="primary" disabled={busy}>确认清单并登记实际送洗</button></div>
  </form></Modal>;
}

export type OriginalPiece={shortage_release_id:string|null;shortage_reserved:boolean;disposal_release_id:string|null;current_quality_lot_id:string|null;active_rewash_id:string|null;rewash_release_return_id:string|null;asset_id:string;asset_code:string;uid:string;receipt_status:string;quality_release_id:string|null;current_asset_version:number};
type SerialRelease={original_receiver_id:string;id:string;asset_id:string;status:string;version:number;note:string;decision_note:string|null;requested_by:string;receiver_id:string;requester_name:string;decider_name:string|null};
type Detail={foundRewashes:FoundRewash[];foundDisposals:FoundDisposal[];foundAcceptances:FoundAcceptance[];shortages:SerialShortage[];disposals:SerialDisposal[];rewashes:SerialRewash[];id:string;version:number;batch_reference:string;identification_mode:string;untagged_remaining:number;assets:OriginalPiece[];qualityReleases:SerialRelease[];actorId:string;canApprove:boolean};
export function SerialList({base,id,onChanged}:{base:string;id:string;onChanged?:()=>void}){
  const [revision,setRevision]=useState(0),[action,setAction]=useState<{piece:OriginalPiece;kind:string;release?:SerialRelease}|null>(null);
  const {data,error}=useLoad<Detail>(base+'/serial-batches/'+id,revision);
  function done(){setAction(null);setRevision(v=>v+1);onChanged?.()}
  const reserved=(asset:string)=>data?.disposals.some(d=>d.asset_id===asset&&['REVIEW','APPROVED','DISPOSED'].includes(d.status));
  const shortageCandidates:ShortageCandidate[]=data?[...data.assets.filter(a=>a.receipt_status==='OUT'&&!a.shortage_reserved).map(a=>({...a,rewash_id:null,source_version:data.version,source_label:'原送洗未收'})),...data.rewashes.flatMap(r=>r.assets.filter(a=>a.receipt_status==='OUT'&&!a.shortage_reserved).map(a=>({...a,rewash_id:r.id,source_version:r.version,source_label:r.reference+' · 返洗未收'})))]:[];
  return <section><h4>原单件送出及当前实收记录</h4><Message error={error}/><button className="secondary compact" onClick={done}>刷新单件质量记录</button>{data&&<><p>未标识尚未收回：{data.untagged_remaining} 件</p>{data.assets.map(a=>{
    const history=data.qualityReleases.filter(r=>r.asset_id===a.asset_id),pending=history.some(r=>r.status==='REVIEW'||r.status==='APPROVED');
    return <article className="linen-receipt" key={a.asset_id} data-serial-asset={a.asset_code}><strong>{a.asset_code} · 原UID {a.uid}</strong><p>{a.receipt_status==='OUT'?'尚未收回':a.receipt_status==='ACCEPTED'?'合格实收':'质量待处理实收'}</p>
      {a.quality_release_id&&<p className="message">已独立复核合格并解除本次占用，原待处理验收保留</p>}
      {a.receipt_status==='HELD'&&!a.quality_release_id&&!a.rewash_release_return_id&&!a.disposal_release_id&&!a.active_rewash_id&&!reserved(a.asset_id)&&!pending&&<button className="primary compact" onClick={()=>setAction({piece:a,kind:'request'})}>申请单件恢复使用</button>}
      {a.rewash_release_return_id&&<p className="message">已返洗合格实收并解除本次占用，原待处理验收保留</p>}
      {a.disposal_release_id&&<p className="message">已实际处置并永久停用，原验收和UID保留</p>}
      {a.active_rewash_id&&!a.shortage_release_id&&<p>单件返洗在途，继续保持占用</p>}{a.shortage_release_id&&<p className="message">已逐件缺失结案，原未收保留；{data.shortages.some(s=>s.id===a.shortage_release_id&&s.found_restored)?'找回后另记独立验收恢复，后续状态以当前资产为准。':'该件隔离停用。'}</p>}
      {history.map(r=><div className="space-top" key={r.id}><strong>{r.status==='REVIEW'?'待独立复核':r.status==='APPROVED'?'复核合格 · 已解除占用':'已取消申请'}</strong><p>申请人：{r.requester_name} · {r.note}<br/>复核人：{r.decider_name||'待独立复核'}{r.decision_note&&' · '+r.decision_note}</p>{r.status==='REVIEW'&&<div className="catalog-actions">{data.canApprove&&data.actorId!==r.requested_by&&data.actorId!==r.receiver_id&&data.actorId!==r.original_receiver_id&&<button className="primary compact" onClick={()=>setAction({piece:a,kind:'approve',release:r})}>独立复核并解除占用</button>}{(data.canApprove||data.actorId===r.requested_by)&&<button className="secondary compact" onClick={()=>setAction({piece:a,kind:'cancel',release:r})}>取消单件恢复申请</button>}</div>}</div>)}
    </article>;
  })}<SerialRewashes base={base} eligible={data.assets.filter(a=>a.receipt_status==='HELD'&&!a.quality_release_id&&!a.rewash_release_return_id&&!a.disposal_release_id&&!a.active_rewash_id&&!reserved(a.asset_id)&&!data.qualityReleases.some(r=>r.asset_id===a.asset_id&&(r.status==='REVIEW'||r.status==='APPROVED')))} records={data.rewashes} onDone={done}/><SerialDisposals base={base} batchId={id} eligible={data.assets.filter(a=>a.receipt_status==='HELD'&&!a.quality_release_id&&!a.rewash_release_return_id&&!a.disposal_release_id&&!a.active_rewash_id&&!reserved(a.asset_id)&&!data.qualityReleases.some(r=>r.asset_id===a.asset_id&&(r.status==='REVIEW'||r.status==='APPROVED')))} records={data.disposals} actorId={data.actorId} canApprove={data.canApprove} onDone={done}/><SerialShortages base={base} batchId={id} candidates={shortageCandidates} records={data.shortages} actorId={data.actorId} canApprove={data.canApprove} onDone={done}/><FoundAcceptances base={base} shortages={data.shortages} records={data.foundAcceptances} actorId={data.actorId} canApprove={data.canApprove} onDone={done}/><FoundTreatments base={base} shortages={data.shortages} acceptances={data.foundAcceptances} rewashes={data.foundRewashes} disposals={data.foundDisposals} actorId={data.actorId} canApprove={data.canApprove} onDone={done}/>{action&&<SerialQualityForm key={action.piece.asset_id+action.kind+(action.release?.id||'')} base={base} batchId={id} {...action} onClose={()=>setAction(null)} onDone={done}/>}</>}</section>;
}
function SerialQualityForm({base,batchId,piece,kind,release,onClose,onDone}:{base:string;batchId:string;piece:OriginalPiece;kind:string;release?:SerialRelease;onClose:()=>void;onDone:()=>void}){
  const [error,setError]=useState(''),[busy,setBusy]=useState(false),mutate=useMutation();
  async function submit(e:FormEvent<HTMLFormElement>){e.preventDefault();setError('');setBusy(true);const f=new FormData(e.currentTarget);try{
    await mutate(base+'/serial-quality'+(release?'/'+release.id+'/'+kind:''),{...(release?{version:release.version}:{batchId,assetId:piece.asset_id}),assetVersion:piece.current_asset_version,note:f.get('note')});onDone();
  }catch(e){setError((e as Error).message)}finally{setBusy(false)}}
  return <form className="panel space-top" onSubmit={submit}><h3>{kind==='request'?'申请单件恢复使用':kind==='approve'?'独立复核并解除占用':'取消单件恢复申请'} · {piece.asset_code}</h3><p>原UID {piece.uid}。原待处理验收保留，申请与取消均保持占用；其他店长/HQ现场核对合格后解除本次占用。</p><Field label="单件现场质量依据与后续安排"><textarea name="note" required rows={3} maxLength={2000}/></Field><Message error={error}/><div className="modal-actions"><button type="button" className="secondary" onClick={onClose}>返回单件清单</button><button className="primary" disabled={busy}>{kind==='request'?'提交单件恢复申请':kind==='approve'?'确认单件合格并解除占用':'确认取消单件申请'}</button></div></form>;
}
export function SerialReceipt({base,id,onClose,onDone}:{base:string;id:string;onClose:()=>void;onDone:()=>void}){
  const {data,error:loadError}=useLoad<Detail>(base+'/serial-batches/'+id);
  const [choices,setChoices]=useState<Record<string,string>>({}),[error,setError]=useState(''),[busy,setBusy]=useState(false);
  const mutate=useMutation();
  async function submit(e:FormEvent<HTMLFormElement>){
    e.preventDefault();if(!data)return;setError('');setBusy(true);const f=new FormData(e.currentTarget);
    try{await mutate(base+'/serial-batches/'+id+'/return',{version:data.version,returnReference:f.get('reference'),assets:data.assets.filter(a=>a.receipt_status==='OUT'&&!a.shortage_reserved&&choices[a.asset_id]).map(a=>({assetId:a.asset_id,status:choices[a.asset_id]})),untaggedAccepted:Number(f.get('accepted')||0),untaggedHeld:Number(f.get('held')||0),untaggedConfirmed:f.get('confirmed')==='on',counterparty:f.get('counterparty'),qualityNote:f.get('note')});onDone();}
    catch(e){setError((e as Error).message);}finally{setBusy(false);}
  }
  return <Modal title="按原单件清单登记收回" onClose={onClose}><Message error={loadError||error}/>{data&&<form onSubmit={submit}>
    <h3>{data.batch_reference}</h3><p>逐件核对原送出清单。未选择的保持未收；已实收项目不重复计数。质量待处理单件保持隔离，暂不能再次送洗。</p>
    {data.assets.map(a=><article className="linen-receipt" key={a.asset_id}><strong>{a.asset_code} · 原UID {a.uid}</strong>{a.receipt_status==='OUT'&&!a.shortage_reserved?<Field label={'本次实收 '+a.asset_code}><select value={choices[a.asset_id]||''} onChange={e=>setChoices(v=>({...v,[a.asset_id]:e.target.value}))}><option value="">本次未收</option><option value="ACCEPTED">合格实收</option><option value="HELD">质量待处理实收</option></select></Field>:<p>{a.receipt_status==='OUT'?'缺失待复核或已结案，原未收保留':a.receipt_status==='ACCEPTED'?'原记录：合格实收':'原记录：质量待处理'}</p>}</article>)}
    <p>本次已选单件：{Object.values(choices).filter(Boolean).length} 件 · 未标识尚未收回：{data.untagged_remaining} 件</p>
    {data.untagged_remaining>0&&<><div className="form-grid"><Field label="本次未标识合格件数"><input name="accepted" type="number" min="0" max={data.untagged_remaining} step="1" defaultValue="0" required/></Field><Field label="本次未标识待处理件数"><input name="held" type="number" min="0" max={data.untagged_remaining} step="1" defaultValue="0" required/></Field></div><label className="group-price-option"><input name="confirmed" type="checkbox"/><span>已单独清点未标识实收，不包含已选择单件</span></label></>}
    <Field label="单件收回交接编号"><input name="reference" required maxLength={100}/></Field>
    <Field label="单件实际交回人"><input name="counterparty" required maxLength={200}/></Field>
    <Field label="单件验收及去重依据"><textarea name="note" required maxLength={2000} rows={3}/></Field>
    <p className="form-note">仅合格实收解除在洗占用。待处理单件不会因数量质量改善记录自动解除占用，可从交接明细申请单件现场质量复核，独立确认合格后解除本次占用。</p>
    <div className="modal-actions"><button className="secondary" type="button" onClick={onClose}>返回</button><button className="primary" disabled={busy}>确认逐件实收</button></div>
  </form>}</Modal>;
}
