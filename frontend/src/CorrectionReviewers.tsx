import { useState } from 'react';
import { api } from './api';
import { Message } from './ui';

export function CorrectionReviewers({base,kind,id}:{base:string;kind:string;id:string}){
  const [data,setData]=useState<{records:{id:string;name:string;role:string}[];message:string}|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState('');
  const property=base.match(/^\/properties\/([^/]+)/)?.[1];
  async function check(){setBusy(true);setData(null);setError('');try{setData(await api(`/properties/${property}/correction-reviewers/${kind}/${id}`))}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
  return <div className="space-top"><button type="button" className="secondary compact" disabled={busy} onClick={check}>检查可用独立复核人</button><Message error={error}/>{data&&<><p>{data.message}</p>{data.records.length>0&&<p>可联系：{data.records.map(r=>r.name).join('、')}</p>}</>}</div>;
}
