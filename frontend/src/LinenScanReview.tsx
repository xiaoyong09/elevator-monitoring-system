import { useState } from 'react';
import type { FormEvent } from 'react';
import { api } from './api';
import { SerialDispatch } from './LinenSerialForms';
import type { SerialPiece } from './LinenSerialForms';
import { Field, Message, Modal } from './ui';

type ScanRow={line:number;input:string;uid:string|null;state:string;duplicateOf?:number;asset_id?:string;asset_code?:string;asset_version?:number;spec_name?:string;spec_id?:string;tag_version?:number};
type Result={propertyId:string;checkedAt:string;purpose:string;records:ScanRow[];counts:Record<string,number>;notes:string[]};
const states:Record<string,string>={MATCHED:'可识别',DUPLICATE:'重复',UNKNOWN:'本店未知',UNBOUND:'已解绑',RETIRED:'资产已停用',IN_CUSTODY:'在洗或待处理',INVALID:'格式无效'};

export function LinenScanReview({base,onClose}:{base:string;onClose:()=>void}){
  const [saved,setSaved]=useState(false),[text,setText]=useState(''),[result,setResult]=useState<Result|null>(null),[dispatch,setDispatch]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState('');
  const lines=text.split(/\r?\n/).filter(line=>line.trim());
  async function check(e:FormEvent){
    e.preventDefault();setSaved(false);setResult(null);setError('');
    if(lines.length<1||lines.length>100){setError('每次核对1至100行UID，空行自动跳过');return;}
    if(lines.some(line=>line.length>256)){setError('每行UID最多256字符，请核对原始读出文本');return;}
    setBusy(true);
    try{setResult(await api<Result>(base+'/scan-preview',{method:'POST',body:JSON.stringify({uids:lines})}));}
    catch(e){setError((e as Error).message);}
    finally{setBusy(false);}
  }
  return <Modal title="UID暂存核对" onClose={onClose}>
    <p>逐行录入或粘贴UID文本，按本店当前卡片绑定关系核对。重复UID只识别一件，异常项单独列出。</p>
    <p className="form-note">清单仅在本弹窗暂存，关闭或切换门店后清除。核对不代表完成盘点、送洗或收回；本页没有自动读卡能力。全部为同规格可识别单件时，可另行确认实际送洗。</p>
    <form onSubmit={check}>
      <Field label="待核对UID清单（每行一个）"><textarea rows={6} maxLength={25700} disabled={busy} value={text} onChange={e=>{setText(e.target.value);setResult(null);setError('');}} placeholder={'04:A1:B2:C3\n04D4E5F6'}/></Field>
      <p>{lines.length}/100 行，空行跳过。修改清单后须重新核对。</p>
      <div className="catalog-actions"><button className="primary" disabled={busy||lines.length===0}>{busy?'正在核对…':'核对当前绑定关系'}</button><button type="button" className="secondary" disabled={busy} onClick={()=>{setText('');setResult(null);setError('');}}>清空暂存清单</button></div>
    </form>
    <Message error={error}/>{saved&&<p role="status">单件送洗已登记，请返回“洗涤批次”查看原交接清单及进度。</p>}
    {result&&<section className="nfc-scan-result" aria-label="UID核对结果">
      <h3>核对结果</h3><p>本次核对：{new Date(result.checkedAt).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai'})}</p>
      <p>{Object.entries(states).map(([id,name])=><span key={id} className="nfc-scan-count">{name} {result.counts[id]||0} </span>)}</p>
      {result.records.map(row=><article className="linen-receipt" key={row.line} data-scan-line={row.line} data-scan-state={row.state}>
        <strong>第 {row.line} 行 · {states[row.state]}</strong><p>输入：{row.input}<br/>UID：{row.uid||'无法规范化'}{row.asset_id&&<><br/>资产：{row.asset_code}<br/>规格：{row.spec_name}</>}{row.duplicateOf&&<><br/>与第 {row.duplicateOf} 行重复，不重复计件</>}</p>
      </article>)}
      {result.records.every(r=>r.state==='MATCHED')&&new Set(result.records.map(r=>r.spec_id)).size===1?<button className="primary" onClick={()=>setDispatch(true)}>按此清单登记实际送洗</button>:<p className="form-note">登记单件送洗前，须将清单整理为全部可识别且同规格的单件；重复与异常不会自动剔除后过账。</p>}
      <p className="form-note">{result.notes.join(' ')}需要新结论时，请再次核对当前绑定关系。</p>
    </section>}{dispatch&&result&&<SerialDispatch assetBase={base} pieces={result.records as SerialPiece[]} onClose={()=>setDispatch(false)} onDone={()=>{setDispatch(false);setResult(null);setText('');setError('');setSaved(true);}}/>}
  </Modal>;
}
