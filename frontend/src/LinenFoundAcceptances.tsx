import { useState } from 'react';
import type { FormEvent } from 'react';
import { Field, Message, Modal, useMutation } from './ui';
import { LinenEvidencePhotos } from './LinenEvidencePhotos';
import type { SerialShortage } from './LinenSerialShortages';

export type FoundAcceptance={id:string;shortage_id:string;asset_id:string;asset_code:string;uid:string;asset_version:number;shortage_version:number;outcome:string;inspection_day:string;reference:string;identity_evidence:string;quality_evidence:string;note:string;status:string;version:number;requested_by:string;requester_name:string;decider_name:string|null;decision_note:string|null;current_asset_version:number;found_by:string;shortage_excluded_actors:string|null};
type Action={kind:'request';shortage:SerialShortage}|{kind:'approve'|'reject'|'cancel';record:FoundAcceptance};
const states:Record<string,string>={REVIEW:'找回实物待独立验收',APPROVED:'已独立批准',REJECTED:'验收申请已驳回',CANCELLED:'验收申请已撤回'};
export function FoundAcceptances({base,shortages,records,actorId,canApprove,onDone}:{base:string;shortages:SerialShortage[];records:FoundAcceptance[];actorId:string;canApprove:boolean;onDone:()=>void}){
  const [action,setAction]=useState<Action|null>(null),[evidenceId,setEvidenceId]=useState<string|null>(null);
  function done(){setAction(null);onDone()}
  return <section className="space-top"><h4>找回实物独立验收</h4><p>先核对原件身份和现场质量，再由独立店长/HQ确认恢复使用或继续隔离。找回人、验收申请人及原交接相关人员不能自审；原未收和缺失结案保持不变。</p>
    {shortages.filter(s=>s.status==='FOUND'&&!s.found_restored&&!s.treatment_blocked&&s.missing_by_shortage_id===s.id&&!records.some(f=>f.shortage_id===s.id&&f.status==='REVIEW')).map(s=><article className="linen-receipt" key={s.id} data-found-candidate={s.asset_code}><strong>{s.asset_code} · 原UID {s.uid}</strong><p>找回凭单：{s.found_reference}<br/>找回证据：{s.found_evidence}</p><button className="secondary compact" onClick={()=>setAction({kind:'request',shortage:s})}>申请找回实物验收</button></article>)}
    {records.map(f=><article className="linen-receipt" key={f.id} data-found-acceptance={f.id}><strong>{f.asset_code} · {states[f.status]}</strong><p>建议结论：{f.outcome==='RESTORE'?'恢复使用':'继续隔离'}<br/>原UID：{f.uid}<br/>实物验收：{f.inspection_day} · {f.reference}<br/>身份依据：{f.identity_evidence}<br/>现场质量：{f.quality_evidence}<br/>申请人：{f.requester_name} · {f.note}</p>{f.decision_note&&<p>独立核对：{f.decider_name} · {f.decision_note}</p>}
      <button type="button" className="secondary compact" onClick={()=>setEvidenceId(f.id)}>查看或补充凭证照片</button>
      {f.status==='APPROVED'&&<p className="message">{f.outcome==='RESTORE'?'该次找回实物已独立验收并恢复使用，后续状态以当前资产台账为准。':'该次验收确认继续隔离，整改后可重新申请；尚不能恢复使用。'}</p>}
      {f.status==='REVIEW'&&<div className="catalog-actions">{canApprove&&actorId!==f.requested_by&&actorId!==f.found_by&&!JSON.parse(f.shortage_excluded_actors||'[]').includes(actorId)&&<><button className="primary compact" onClick={()=>setAction({kind:'approve',record:f})}>独立确认找回实物结论</button><button className="secondary compact" onClick={()=>setAction({kind:'reject',record:f})}>驳回找回验收申请</button></>}{(canApprove||actorId===f.requested_by)&&<button className="secondary compact" onClick={()=>setAction({kind:'cancel',record:f})}>撤回找回验收申请</button>}</div>}
    </article>)}
    {evidenceId&&<Modal title="验收凭证照片" onClose={()=>setEvidenceId(null)}><LinenEvidencePhotos base={base} kind="found-acceptances" ownerId={evidenceId}/></Modal>}
    {action&&<AcceptanceForm key={action.kind+('shortage'in action?action.shortage.id:action.record.id)} base={base} action={action} onClose={()=>setAction(null)} onDone={done}/>}
  </section>;
}
function AcceptanceForm({base,action,onClose,onDone}:{base:string;action:Action;onClose:()=>void;onDone:()=>void}){
  const [evidenceHash,setEvidenceHash]=useState<string|null>(null);
  const [error,setError]=useState(''),[busy,setBusy]=useState(false),mutate=useMutation(),s='shortage'in action?action.shortage:null,f='record'in action?action.record:null,kind=action.kind;
  const today=()=>new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai'}).format(new Date());
  async function submit(e:FormEvent<HTMLFormElement>){e.preventDefault();setError('');setBusy(true);const form=new FormData(e.currentTarget);try{
    await mutate(base+'/found-acceptances'+(f?'/'+f.id+'/'+kind:''),{...(s?{shortageId:s.id,shortageVersion:s.version,assetVersion:s.current_asset_version,outcome:form.get('outcome'),inspectionDate:form.get('date'),reference:form.get('reference'),identityEvidence:form.get('identity'),qualityEvidence:form.get('quality')}:{version:f!.version,assetVersion:f!.current_asset_version,shortageVersion:f!.shortage_version,evidenceSha256:evidenceHash}),note:form.get('note')});onDone();
  }catch(e){setError((e as Error).message)}finally{setBusy(false)}}
  return <form className="panel space-top" onSubmit={submit}><h3>{kind==='request'?'申请找回实物验收':kind==='approve'?'独立确认找回实物结论':kind==='reject'?'驳回找回验收申请':'撤回找回验收申请'} · {s?.asset_code||f?.asset_code}</h3><p>原UID {s?.uid||f?.uid}。{f?'原建议：'+(f.outcome==='RESTORE'?'恢复使用':'继续隔离')+'。':''}请实际核对对应实物；独立验收不代表专业消毒认证，也不改原洗涤验收或财务记录。</p>
    {s&&<><Field label="找回实物建议结论"><select name="outcome" defaultValue="ISOLATE"><option value="ISOLATE">继续隔离，待整改后重新验收</option><option value="RESTORE">现场质量合格，申请恢复使用</option></select></Field><Field label="找回实物验收日期"><input name="date" type="date" required min={s.latest_inspection_day||s.found_day||undefined} max={today()} defaultValue={today()}/></Field><Field label="找回实物验收凭单编号"><input name="reference" required maxLength={100}/></Field><Field label="找回实物身份核对依据"><textarea name="identity" required maxLength={2000} rows={2}/></Field><Field label="找回实物质量观察与依据"><textarea name="quality" required maxLength={2000} rows={3}/></Field></>}
    {f&&<LinenEvidencePhotos base={base} kind="found-acceptances" ownerId={f.id} allowUpload={false} onManifest={setEvidenceHash}/>}
    <Field label="找回实物验收说明"><textarea name="note" required maxLength={2000} rows={3}/></Field><Message error={error}/><div className="modal-actions"><button type="button" className="secondary" onClick={onClose}>返回找回实物验收</button><button className="primary" disabled={busy||!!f&&!evidenceHash}>{kind==='request'?'提交找回实物待验收':kind==='approve'?'确认独立找回验收结论':kind==='reject'?'确认驳回找回验收':'确认撤回找回验收'}</button></div>
  </form>;
}
