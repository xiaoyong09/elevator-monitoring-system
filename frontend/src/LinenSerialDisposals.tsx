import { useState } from 'react';
import type { FormEvent } from 'react';
import { Field, Message, useMutation } from './ui';
import { reasons, methods, states } from './LinenDisposals';
import type { OriginalPiece } from './LinenSerialForms';

export type SerialDisposal={id:string;asset_id:string;asset_code:string;uid:string;lot_id:string;current_asset_version:number;reason:string;method:string;note:string;status:string;version:number;requested_by:string;receiver_id:string;original_receiver_id:string;requester_name:string;decided_by:string|null;decider_name:string|null;decision_note:string|null;disposer_name:string|null;disposal_day:string|null;reference:string|null;witness:string|null;evidence:string|null;disposal_note:string|null};
type Action={kind:'request';piece:OriginalPiece}|{kind:'approve'|'reject'|'cancel'|'dispose';record:SerialDisposal};
export function SerialDisposals({base,batchId,eligible,records,actorId,canApprove,onDone}:{base:string;batchId:string;eligible:OriginalPiece[];records:SerialDisposal[];actorId:string;canApprove:boolean;onDone:()=>void}){
  const [action,setAction]=useState<Action|null>(null);
  function done(){setAction(null);onDone()}
  return <section className="space-top"><h4>单件报损与实际处置</h4><p>每份申请固定一件原实物。申请和批准保持占用；独立批准后，另一人登记实际处置才解除占用并永久停用该件。原验收和UID保留。</p>
    {eligible.map(a=><article className="linen-receipt" key={a.asset_id} data-disposal-eligible={a.asset_code}><strong>{a.asset_code} · 原UID {a.uid}</strong><p>当前来源：{a.current_quality_lot_id}</p><button className="secondary compact" onClick={()=>setAction({kind:'request',piece:a})}>申请单件报损</button></article>)}
    {records.map(r=><article className="linen-receipt" key={r.id} data-serial-disposal={r.id}><strong>{r.asset_code} · {states[r.status]}</strong><p>原UID：{r.uid}<br/>来源：{r.lot_id}<br/>原因：{reasons[r.reason]} · 处置方式：{methods[r.method]}<br/>申请人：{r.requester_name}<br/>申请依据：{r.note}</p>{r.decision_note&&<p>审核/撤回：{r.decider_name} · {r.decision_note}</p>}
      {r.status==='APPROVED'&&<p className="linen-alert">已批准，仍保持占用，须登记该件实际处置。</p>}
      {r.status==='DISPOSED'&&<p className="message">已实际处置并永久停用，原验收保留。<br/>登记人：{r.disposer_name} · {r.disposal_day}<br/>凭单：{r.reference}<br/>见证/接收人：{r.witness}<br/>凭证依据：{r.evidence}<br/>{r.disposal_note}</p>}
      <div className="catalog-actions">{r.status==='REVIEW'&&<>{canApprove&&actorId!==r.requested_by&&actorId!==r.receiver_id&&actorId!==r.original_receiver_id&&<><button className="primary compact" onClick={()=>setAction({kind:'approve',record:r})}>独立批准单件报损</button><button className="secondary compact" onClick={()=>setAction({kind:'reject',record:r})}>驳回单件报损</button></>}{(canApprove||actorId===r.requested_by)&&<button className="secondary compact" onClick={()=>setAction({kind:'cancel',record:r})}>撤回单件报损</button>}</>}{r.status==='APPROVED'&&actorId!==r.decided_by&&<button className="primary compact" onClick={()=>setAction({kind:'dispose',record:r})}>登记单件实际处置</button>}</div>
    </article>)}
    {action&&<DisposalForm key={action.kind+('piece'in action?action.piece.asset_id:action.record.id)} base={base} batchId={batchId} action={action} onClose={()=>setAction(null)} onDone={done}/>}
  </section>;
}
function DisposalForm({base,batchId,action,onClose,onDone}:{base:string;batchId:string;action:Action;onClose:()=>void;onDone:()=>void}){
  const [error,setError]=useState(''),[busy,setBusy]=useState(false),mutate=useMutation(),r='record'in action?action.record:null,piece='piece'in action?action.piece:null,kind=action.kind;
  const title={request:'申请单件报损',approve:'独立批准单件报损',reject:'驳回单件报损',cancel:'撤回单件报损',dispose:'登记单件实际处置'}[kind];
  const today=()=>new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai'}).format(new Date());
  async function submit(e:FormEvent<HTMLFormElement>){e.preventDefault();setError('');setBusy(true);const f=new FormData(e.currentTarget);try{
    await mutate(base+'/serial-disposals'+(r?'/'+r.id+'/'+kind:''),{...(piece?{batchId,assetId:piece.asset_id,assetVersion:piece.current_asset_version,reason:f.get('reason'),method:f.get('method')}:{version:r!.version,assetVersion:r!.current_asset_version}),note:f.get('note'),...(kind==='dispose'?{disposalDate:f.get('date'),reference:f.get('reference'),witness:f.get('witness'),evidence:f.get('evidence')}:{})});onDone();
  }catch(e){setError((e as Error).message)}finally{setBusy(false)}}
  return <form className="panel space-top" onSubmit={submit}><h3>{title} · {piece?.asset_code||r?.asset_code}</h3><p>仅此单件1件，原UID {piece?.uid||r?.uid}。{kind==='dispose'?'确认该件已按批准方式实际处理；提交后永久停用，不能恢复或改绑。':'原待处理验收保留，申请和批准不代表已实际处置。'}</p>
    {piece&&<><Field label="单件报损原因"><select name="reason">{Object.entries(reasons).map(([value,label])=><option value={value} key={value}>{label}</option>)}</select></Field><Field label="单件拟处置方式"><select name="method">{Object.entries(methods).map(([value,label])=><option value={value} key={value}>{label}</option>)}</select></Field></>}
    {kind==='dispose'&&<><p>批准方式：{methods[r!.method]}</p><Field label="单件实际处置日期"><input name="date" type="date" required max={today()} defaultValue={today()}/></Field><Field label="单件实际处置凭单编号"><input name="reference" required maxLength={100}/></Field><Field label="单件现场见证或接收人"><input name="witness" required maxLength={200}/></Field><Field label="单件处置凭证及核对依据"><textarea name="evidence" required maxLength={1000} rows={2}/></Field></>}
    <Field label="单件报损处置说明"><textarea name="note" required maxLength={2000} rows={3}/></Field><Message error={error}/><div className="modal-actions"><button className="secondary" type="button" onClick={onClose}>返回单件报损记录</button><button className="primary" disabled={busy}>{kind==='request'?'提交单件报损申请':kind==='approve'?'确认单件批准待处置':kind==='reject'?'确认驳回单件报损':kind==='cancel'?'确认撤回单件报损':'确认单件已实际处置'}</button></div>
  </form>;
}
