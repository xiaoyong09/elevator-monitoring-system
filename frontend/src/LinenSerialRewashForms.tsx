import { useState } from 'react';
import type { FormEvent } from 'react';
import { Field, Message, useMutation } from './ui';
import type { OriginalPiece } from './LinenSerialForms';

type RewashPiece={shortage_release_id:string|null;shortage_reserved:boolean;asset_id:string;asset_code:string;uid:string;receipt_status:string;current_asset_version:number};
export type SerialRewash={id:string;lot_id:string;reference:string;quantity:number;accepted_quantity:number;held_quantity:number;status:string;version:number;expected_day:string;laundry_name:string;contact:string;counterparty:string;fee_arrangement:string;note:string;sender_name:string;assets:RewashPiece[]};
type Source={id:string;pieces:OriginalPiece[]};
const today=()=>new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai'}).format(new Date());

export function SerialRewashes({base,eligible,records,onDone}:{base:string;eligible:OriginalPiece[];records:SerialRewash[];onDone:()=>void}){
  const [send,setSend]=useState<Source|null>(null),[receiving,setReceiving]=useState<SerialRewash|null>(null);
  const sources=new Map<string,OriginalPiece[]>();for(const a of eligible){const key=a.current_quality_lot_id!;sources.set(key,[...(sources.get(key)||[]),a])}
  function done(){setSend(null);setReceiving(null);onDone()}
  return <section className="space-top"><h4>逐件返洗交接与收回</h4><p>按当前待处理来源分组，另外清点的未标识实物仍从数量质量页登记。返洗在途继续占用，只有本次逐件合格实收解除该件占用。</p>
    {[...sources].map(([id,pieces])=><article className="linen-receipt" key={id} data-serial-source={id}><p>当前待处理：{pieces.map(a=>a.asset_code).join('、')}<br/>来源编号：{id}</p><button className="secondary compact" onClick={()=>{setReceiving(null);setSend({id,pieces})}}>按此来源登记单件返洗</button></article>)}
    {records.map(r=><article className="linen-receipt" key={r.id} data-serial-rewash={r.reference}><strong>{r.reference} · {r.status==='RETURNED'?'返洗实物收齐':r.status==='PART_RETURNED'?'部分收回':'返洗在途'}</strong><p>原来源：{r.lot_id}<br/>洗涤方：{r.laundry_name} · {r.contact}<br/>交接：{r.sender_name} → {r.counterparty}<br/>预计收回：{r.expected_day}<br/>收费约定：{r.fee_arrangement}<br/>原交接：{r.note}</p><p>返洗 {r.quantity} 件 · 合格 {r.accepted_quantity} 件 · 再次待处理 {r.held_quantity} 件 · 未收 {r.quantity-r.accepted_quantity-r.held_quantity} 件</p>
      {r.assets.map(a=><p key={a.asset_id}>{a.asset_code} · 原UID {a.uid} · {a.shortage_release_id?'本轮缺失已结案，原未收保留':a.receipt_status==='OUT'?'本轮未收':a.receipt_status==='ACCEPTED'?'本轮合格实收':'本轮再次待处理'}</p>)}
      {r.status!=='RETURNED'&&r.assets.some(a=>a.receipt_status==='OUT'&&!a.shortage_reserved)&&<button className="primary compact" onClick={()=>{setSend(null);setReceiving(r)}}>登记逐件返洗收回</button>}
    </article>)}
    {send&&<SendForm key={send.id} base={base} source={send} onClose={()=>setSend(null)} onDone={done}/>}
    {receiving&&<ReceiptForm key={receiving.id} base={base} record={receiving} onClose={()=>setReceiving(null)} onDone={done}/>}
  </section>;
}
function SendForm({base,source,onClose,onDone}:{base:string;source:Source;onClose:()=>void;onDone:()=>void}){
  const [selected,setSelected]=useState<string[]>(source.pieces.map(a=>a.asset_id)),[error,setError]=useState(''),[busy,setBusy]=useState(false),mutate=useMutation();
  async function submit(e:FormEvent<HTMLFormElement>){e.preventDefault();setError('');setBusy(true);const f=new FormData(e.currentTarget);try{
    await mutate(base+'/serial-rewashes',{lotId:source.id,assets:source.pieces.filter(a=>selected.includes(a.asset_id)).map(a=>({assetId:a.asset_id,assetVersion:a.current_asset_version})),reference:f.get('reference'),laundryName:f.get('laundry'),contact:f.get('contact'),counterparty:f.get('counterparty'),feeArrangement:f.get('fee'),expectedDate:f.get('expected'),note:f.get('note')});onDone();
  }catch(e){setError((e as Error).message)}finally{setBusy(false)}}
  return <form className="panel space-top" onSubmit={submit}><h3>登记单件实际返洗</h3><p>来源 {source.id}。勾选已经实际交出的原单件，件数按清单计算。</p>
    {source.pieces.map(a=><label className="group-price-option" key={a.asset_id}><input type="checkbox" checked={selected.includes(a.asset_id)} onChange={e=>setSelected(v=>e.target.checked?[...v,a.asset_id]:v.filter(id=>id!==a.asset_id))}/><span>{a.asset_code} · 原UID {a.uid}</span></label>)}
    <p>本次返洗：{selected.length} 件</p>
    <Field label="逐件返洗交接编号"><input name="reference" required maxLength={100}/></Field><Field label="逐件返洗洗涤方"><input name="laundry" required maxLength={200}/></Field><Field label="逐件返洗联系安排"><input name="contact" required maxLength={300}/></Field><Field label="逐件返洗对方交接人"><input name="counterparty" required maxLength={200}/></Field><Field label="逐件返洗收费约定"><textarea name="fee" required maxLength={1000} rows={2}/></Field><Field label="逐件返洗预计收回日期"><input name="expected" type="date" required defaultValue={today()}/></Field><Field label="逐件返洗缺陷与交接依据"><textarea name="note" required maxLength={2000} rows={3}/></Field><Message error={error}/><div className="modal-actions"><button type="button" className="secondary" onClick={onClose}>返回原单件清单</button><button className="primary" disabled={busy||!selected.length}>确认单件实际返洗</button></div>
  </form>;
}
function ReceiptForm({base,record:r,onClose,onDone}:{base:string;record:SerialRewash;onClose:()=>void;onDone:()=>void}){
  const [choices,setChoices]=useState<Record<string,string>>({}),[error,setError]=useState(''),[busy,setBusy]=useState(false),mutate=useMutation();
  async function submit(e:FormEvent<HTMLFormElement>){e.preventDefault();setError('');setBusy(true);const f=new FormData(e.currentTarget);try{
    await mutate(base+'/serial-rewashes/'+r.id+'/return',{version:r.version,reference:f.get('reference'),assets:r.assets.filter(a=>a.receipt_status==='OUT'&&!a.shortage_reserved&&choices[a.asset_id]).map(a=>({assetId:a.asset_id,assetVersion:a.current_asset_version,status:choices[a.asset_id]})),counterparty:f.get('counterparty'),note:f.get('note')});onDone();
  }catch(e){setError((e as Error).message)}finally{setBusy(false)}}
  return <form className="panel space-top" onSubmit={submit}><h3>按返洗原清单收回 · {r.reference}</h3><p>未选择的仍为返洗未收。已实收项目保留本轮结论；再次待处理生成新来源，不重复增加原批次实收。</p>{r.assets.map(a=><article className="linen-receipt" key={a.asset_id}><strong>{a.asset_code} · 原UID {a.uid}</strong>{a.receipt_status==='OUT'&&!a.shortage_reserved?<Field label={'本次返洗实收 '+a.asset_code}><select value={choices[a.asset_id]||''} onChange={e=>setChoices(v=>({...v,[a.asset_id]:e.target.value}))}><option value="">本次未收</option><option value="ACCEPTED">合格实收</option><option value="HELD">再次质量待处理</option></select></Field>:<p>{a.receipt_status==='OUT'?'本轮缺失待复核或已结案，原未收保留':a.receipt_status==='ACCEPTED'?'本轮合格实收':'本轮再次待处理'}</p>}</article>)}<Field label="逐件返洗收回编号"><input name="reference" required maxLength={100}/></Field><Field label="逐件返洗实际交回人"><input name="counterparty" required maxLength={200}/></Field><Field label="逐件返洗验收与隔离安排"><textarea name="note" required maxLength={2000} rows={3}/></Field><Message error={error}/><div className="modal-actions"><button type="button" className="secondary" onClick={onClose}>返回返洗记录</button><button className="primary" disabled={busy||!Object.values(choices).some(Boolean)}>确认逐件返洗实收</button></div></form>;
}
