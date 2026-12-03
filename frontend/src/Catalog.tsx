import { useCallback, useState } from 'react';
import type { FormEvent } from 'react';
import { FileCheck2, Plus, Upload, X } from 'lucide-react';
import type { Property } from './api';
import { defaultApplicability, ScopeEditor, ScopeSummary, failurePriorities } from './InspectionPolicy';
import type { Applicability, CheckQuestion } from './InspectionPolicy';
import { Empty, Field, Message, Modal, useLoad, useMutation } from './ui';

type Place = {id:string;name:string;kind:string;enabled:boolean;version:number};
type Item = {id:string;code:string;name:string;unit:string;enabled:boolean;version:number;reference_price?:number;minimum_quantity:number};
type Question = CheckQuestion;
type Template = {id:string;series_id:string;title:string;kind:string;version:number;state:string;edit_version:number;items:Question[];applicability:Applicability;approver:string|null;published_at:string|null;approval_note:string|null;content_hash:string|null};
type Data = {canConfigure:boolean;locations:Place[];items:Item[]};
const kinds:Record<string,string> = {ROOM:'客房',PUBLIC:'公共区域',STORE:'库位',PLANT:'设备点位'};
const states:Record<string,string> = {DRAFT:'待发布草稿',PUBLISHED:'当前生效',RETIRED:'历史版本'};
const number = (v:unknown) => Number(v).toLocaleString('zh-CN',{maximumFractionDigits:4});


export function Catalog({property}:{property:Property}){
  const base=`/properties/${property.id}/catalog`;
  const [revision,setRevision]=useState(0);
  const {data,error}=useLoad<Data>(base,revision),{data:templates,error:templateError}=useLoad<Template[]>(base+'/templates',revision);
  const [tab,setTab]=useState('locations'),[modal,setModal]=useState<'location'|'item'|'import'|'template'|null>(null);
  const [item,setItem]=useState<Item|null>(null),[place,setPlace]=useState<Place|null>(null),[template,setTemplate]=useState<Template|null>(null);
  const [approval,setApproval]=useState<Template|null>(null),[view,setView]=useState<Template|null>(null);
  const close=useCallback(()=>{setModal(null);setItem(null);setPlace(null);setTemplate(null);setApproval(null);setView(null)},[]);
  const done=()=>{close();setRevision(value=>value+1)};
  return <>
    <div className="info-banner"><FileCheck2 size={18}/><span>先建立本店位置、物料和检查标准。已发布标准保留历史，变更通过新版本生效。</span></div>
    <Message error={error||templateError}/>
    <div className="catalog-tabs tabs" role="tablist" aria-label="基础资料类别">
      {[['locations','位置与库位'],['items','物料目录'],['templates','检查标准']].map(([id,label])=><button key={id} role="tab" aria-selected={tab===id} className={tab===id?'selected':''} onClick={()=>setTab(id)}>{label}</button>)}
    </div>
    <div className="section-actions">
      <p className="muted">{tab==='templates'?'主管可起草，店长或总部批准后立即生效。':data?.canConfigure?'位置名称、物料编码与基本单位创建后保留，避免历史记录混淆。':'当前岗位可查看资料；维护位置和物料需店长或总部权限。'}</p>
      <div className="catalog-actions">{data?.canConfigure&&tab!=='templates'&&<button className="secondary" onClick={()=>setModal('import')}><Upload size={16}/>批量导入</button>}
      {(tab==='templates'||data?.canConfigure)&&<button className="primary" onClick={()=>setModal(tab==='templates'?'template':tab==='items'?'item':'location')}><Plus size={16}/>{tab==='templates'?'新建标准':tab==='items'?'新建物料':'新建位置'}</button>}</div>
    </div>
    <section className="panel"><div className="table-wrap">
      {tab==='locations'&&<table><thead><tr><th>位置</th><th>类型</th><th>状态</th><th>操作</th></tr></thead><tbody>{data?.locations.map(p=><tr key={p.id}><td><strong>{p.name}</strong></td><td>{kinds[p.kind]}</td><td><span className={`tag ${p.enabled?'closed':'cancelled'}`}>{p.enabled?'可使用':'已停用'}</span></td><td>{data.canConfigure&&<button className="secondary compact" onClick={()=>setPlace(p)}>{p.enabled?'停用位置':'恢复使用'}</button>}</td></tr>)}</tbody></table>}
      {tab==='items'&&<table><thead><tr><th>物料 / 编码</th><th>基本单位</th><th>参考价</th><th>补货参考线</th><th>状态</th><th>操作</th></tr></thead><tbody>{data?.items.map(i=><tr key={i.id}><td><strong>{i.name}</strong><small>{i.code}</small></td><td>{i.unit}</td><td>{i.reference_price===undefined?'当前岗位不可见':`¥${number(i.reference_price)}`}</td><td>{number(i.minimum_quantity)} {i.unit}</td><td><span className={`tag ${i.enabled?'closed':'cancelled'}`}>{i.enabled?'可使用':'已停用'}</span></td><td>{data.canConfigure&&<button className="secondary compact" onClick={()=>setItem(i)}>调整设置</button>}</td></tr>)}</tbody></table>}
      {tab==='templates'&&<table><thead><tr><th>检查标准</th><th>类别</th><th>版本</th><th>状态</th><th>批准信息</th><th>操作</th></tr></thead><tbody>{templates?.map(t=><tr key={t.id}><td><button className="row-link" onClick={()=>setView(t)}>{t.title}</button><small>{t.items.length} 个检查项</small></td><td>{t.kind==='SAFETY'?'安全巡查':'清洁品质'}</td><td>v{t.version}</td><td><span className={`tag ${t.state==='DRAFT'?'review':t.state==='PUBLISHED'?'closed':'cancelled'}`}>{states[t.state]}</span></td><td>{t.approver||'尚无批准记录'}{t.published_at&&<small>{new Date(t.published_at).toLocaleString('zh-CN')}</small>}</td><td><div className="catalog-actions">{t.state==='DRAFT'&&<button className="secondary compact" onClick={()=>setTemplate(t)}>编辑草稿</button>}{t.state==='PUBLISHED'&&<button className="secondary compact" disabled={templates.some(d=>d.series_id===t.series_id&&d.state==='DRAFT')} onClick={()=>setTemplate(t)}>修订新版本</button>}{t.state==='DRAFT'&&data?.canConfigure&&<button className="primary compact" onClick={()=>setApproval(t)}>审核发布</button>}</div></td></tr>)}</tbody></table>}
    </div>{!data&&<Empty>正在读取门店资料…</Empty>}<div className="panel-foot">{tab==='templates'?'发布会替换同一标准的当前版本；历史检查继续显示提交时的标准快照。':'停用不会删除历史；有库存或未完业务时会阻止停用。参考价调整仅影响后续登记，不改写旧流水。'}</div></section>
    {modal==='location'&&<CreateLocation base={base} onClose={close} onDone={done}/>}
    {(modal==='item'||item)&&<ItemForm base={base} item={item} onClose={close} onDone={done}/>}
    {place&&<PlaceAvailability base={base} place={place} onClose={close} onDone={done}/>}
    {(modal==='template'||template)&&<TemplateForm base={base} source={template} onClose={close} onDone={done}/>}
    {approval&&<ApprovalForm base={base} template={approval} onClose={close} onDone={done}/>}
    {view&&<Modal title={`${view.title} · v${view.version}`} onClose={close}><TemplateContent template={view}/><p className="form-note">{view.approval_note||'尚无批准说明。早期样例模板的批准信息未补录。'}</p></Modal>}
    {modal==='import'&&<ImportForm base={base} initialKind={tab==='items'?'ITEMS':'LOCATIONS'} onClose={close} onDone={done}/>}
  </>;
}

function CreateLocation({base,onClose,onDone}:{base:string;onClose:()=>void;onDone:()=>void}){
  const mutate=useMutation(),[error,setError]=useState(''),[busy,setBusy]=useState(false);
  async function submit(e:FormEvent<HTMLFormElement>){e.preventDefault();const f=new FormData(e.currentTarget);setBusy(true);setError('');try{await mutate(base+'/locations',{name:String(f.get('name')).trim(),kind:f.get('kind')});onDone()}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
  return <Modal title="新建位置或库位" onClose={onClose}><form onSubmit={submit}><Field label="位置名称"><input name="name" required maxLength={100} placeholder="如：501、三层布草间"/></Field><Field label="位置类型"><select name="kind">{Object.entries(kinds).map(([id,label])=><option value={id} key={id}>{label}</option>)}</select></Field><p className="form-note">库位用于物资流转。客房、公共区域与设备点位用于报事和检查；此处不代表 PMS 实时房态。</p><Message error={error}/><FormActions busy={busy} onClose={onClose} label="保存位置"/></form></Modal>;
}

function ItemForm({base,item,onClose,onDone}:{base:string;item:Item|null;onClose:()=>void;onDone:()=>void}){
  const mutate=useMutation(),[error,setError]=useState(''),[busy,setBusy]=useState(false);
  async function submit(e:FormEvent<HTMLFormElement>){e.preventDefault();const f=new FormData(e.currentTarget);setBusy(true);setError('');const settings={referencePrice:Number(f.get('price')),minimumQuantity:Number(f.get('minimum'))};try{await mutate(item?`${base}/items/${item.id}/settings`:base+'/items',item?{...settings,version:item.version,enabled:f.get('enabled')==='true',note:f.get('note')}:{...settings,code:String(f.get('code')).trim(),name:String(f.get('name')).trim(),unit:String(f.get('unit')).trim()});onDone()}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
  return <Modal title={item?'调整物料设置':'新建物料'} onClose={onClose}><form onSubmit={submit}>{item?<p className="form-intro">{item.name} · {item.code} · 基本单位：{item.unit}</p>:<><Field label="物料名称"><input name="name" required maxLength={100}/></Field><div className="form-grid"><Field label="物料编码"><input name="code" required maxLength={40} pattern="[A-Za-z0-9][A-Za-z0-9_-]{0,39}" placeholder="如：WATER-550"/></Field><Field label="基本单位"><input name="unit" required maxLength={20} placeholder="如：瓶、双、升"/></Field></div></>}
    <div className="form-grid"><Field label="单位参考价（元）"><input name="price" type="number" min="0" max="999999999999" step="0.0001" required defaultValue={item?.reference_price??0}/></Field><Field label="补货参考线（基本单位）"><input name="minimum" type="number" min="0" max="999999999999" step="0.001" required defaultValue={item?.minimum_quantity??0}/></Field></div>
    {item&&<><Field label="可用状态"><select name="enabled" defaultValue={String(item.enabled)}><option value="true">可使用</option><option value="false">停用（需先处理存量）</option></select></Field><Field label="变更原因"><textarea name="note" rows={3} required maxLength={1000}/></Field></>}
    <p className="form-note">参考价用于当前阶段的管理分析，非实际采购计价。调整不改写旧流水；包装换算将在库存后续迭代提供。</p><Message error={error}/><FormActions busy={busy} onClose={onClose} label="保存物料"/></form></Modal>;
}

function PlaceAvailability({base,place,onClose,onDone}:{base:string;place:Place;onClose:()=>void;onDone:()=>void}){
  const mutate=useMutation(),[note,setNote]=useState(''),[error,setError]=useState(''),[busy,setBusy]=useState(false);
  async function submit(e:FormEvent){e.preventDefault();setBusy(true);setError('');try{await mutate(`${base}/locations/${place.id}/availability`,{version:place.version,enabled:!place.enabled,note});onDone()}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
  return <Modal title={place.enabled?'停用位置':'恢复位置'} onClose={onClose}><form onSubmit={submit}><p className="form-intro">{place.name} · {kinds[place.kind]}</p><Field label="操作原因"><textarea required maxLength={1000} rows={3} value={note} onChange={e=>setNote(e.target.value)}/></Field><p className="form-note">存在库存、未完成任务、未退役设备或待复核检查时，不能停用。历史记录保留。</p><Message error={error}/><FormActions busy={busy} onClose={onClose} label={place.enabled?'确认停用':'恢复使用'}/></form></Modal>;
}

function TemplateContent({template}:{template:Template}){
  return <div className="template-content"><ScopeSummary rules={template.applicability}/>{template.items.map((q,i)=><div className="check-item" key={q.key}><strong>{i+1}. {q.label}</strong><p>{q.standard||'早期样例未单列合格条件，请以原检查项文字为准。'}</p><p>不合格优先级：{failurePriorities[q.failurePriority||'HIGH']}{q.noteRequired?' · 每次须填观察说明':''}{q.photoRequired?' · 每次须留本轮照片':''}</p></div>)}</div>;
}

function TemplateForm({base,source,onClose,onDone}:{base:string;source:Template|null;onClose:()=>void;onDone:()=>void}){
  const mutate=useMutation(),[title,setTitle]=useState(source?.title||''),[kind,setKind]=useState(source?.kind||'QUALITY'),[applicability,setApplicability]=useState<Applicability>(source?.applicability||defaultApplicability());
  const [items,setItems]=useState<Question[]>(source?.items.map(q=>({...q,standard:q.standard||q.label}))||[{key:'q_'+crypto.randomUUID().slice(0,8),label:'',standard:''}]);
  const [error,setError]=useState(''),[busy,setBusy]=useState(false);
  async function submit(e:FormEvent<HTMLFormElement>){e.preventDefault();const f=new FormData(e.currentTarget);setBusy(true);setError('');try{await mutate(source?.state==='DRAFT'?`${base}/templates/${source.id}/edit`:`${base}/templates`,source?.state==='DRAFT'?{editVersion:source.edit_version,title,items,applicability,note:f.get('note')}:{sourceTemplateId:source?.id||null,title,kind,items,applicability});onDone()}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
  function change(index:number,field:'label'|'standard'|'noteRequired'|'failurePriority'|'photoRequired',value:string|boolean){setItems(old=>old.map((q,i)=>i===index?{...q,[field]:value}:q))}
  return <Modal title={source?.state==='DRAFT'?'编辑标准草稿':source?'修订新版本':'起草检查标准'} onClose={onClose}><form onSubmit={submit}>
    <Field label="标准名称"><input required maxLength={150} value={title} onChange={e=>setTitle(e.target.value)}/></Field><Field label="标准类别"><select value={kind} disabled={!!source} onChange={e=>setKind(e.target.value)}><option value="QUALITY">清洁品质</option><option value="SAFETY">安全巡查</option></select></Field>
    <ScopeEditor rules={applicability} onChange={setApplicability}/>
    {items.map((q,i)=><div className="catalog-question" key={q.key}><div className="catalog-question-heading"><strong>检查项 {i+1}</strong><button className="icon-button" type="button" aria-label={`移除检查项 ${i+1}`} disabled={items.length===1} onClick={()=>setItems(old=>old.filter((_,index)=>index!==i))}><X size={16}/></button></div><Field label={`第${i+1}项检查对象`}><input required maxLength={200} value={q.label} onChange={e=>change(i,'label',e.target.value)}/></Field><Field label={`第${i+1}项合格条件`}><textarea rows={2} required maxLength={1000} value={q.standard||''} onChange={e=>change(i,'standard',e.target.value)} placeholder="写明现场可核查的合格条件"/></Field><div className="form-grid"><Field label={`第${i+1}项观察说明要求`}><select value={String(q.noteRequired||false)} onChange={e=>change(i,'noteRequired',e.target.value==='true')}><option value="false">仅不合格时必填</option><option value="true">每次检查均必填</option></select></Field><Field label={`第${i+1}项不合格优先级`}><select value={q.failurePriority||'HIGH'} onChange={e=>change(i,'failurePriority',e.target.value)}>{Object.entries(failurePriorities).map(([id,label])=><option key={id} value={id}>{label}</option>)}</select></Field></div>{kind==='QUALITY'&&<Field label={`第${i+1}项照片要求`}><select value={String(q.photoRequired||false)} onChange={e=>change(i,'photoRequired',e.target.value==='true')}><option value="false">照片选填</option><option value="true">每次检查均需本轮照片</option></select></Field>}</div>)}
    <button className="secondary" type="button" disabled={items.length>=50} onClick={()=>setItems(old=>[...old,{key:'q_'+crypto.randomUUID().slice(0,8),label:'',standard:''}])}><Plus size={15}/>增加检查项</button>
    {source?.state==='DRAFT'&&<Field label="修改说明"><textarea name="note" rows={2} required maxLength={1000}/></Field>}
    <p className="form-note">保存后仍是草稿，不会出现在员工执行列表。需店长或总部核对具体版本并批准发布；专业巡查条件应由相应负责人制定。</p><Message error={error}/><FormActions busy={busy} onClose={onClose} label="保存草稿"/>
  </form></Modal>;
}

function ApprovalForm({base,template,onClose,onDone}:{base:string;template:Template;onClose:()=>void;onDone:()=>void}){
  const mutate=useMutation(),[note,setNote]=useState(''),[error,setError]=useState(''),[busy,setBusy]=useState(false);
  async function submit(e:FormEvent){e.preventDefault();setBusy(true);setError('');try{await mutate(`${base}/templates/${template.id}/publish`,{editVersion:template.edit_version,note});onDone()}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
  return <Modal title={`审核发布 · ${template.title} v${template.version}`} onClose={onClose}><form onSubmit={submit}><TemplateContent template={template}/><Field label="批准说明"><textarea required maxLength={1000} rows={3} value={note} onChange={e=>setNote(e.target.value)} placeholder="记录适用范围和审核依据"/></Field><p className="form-note">批准后立即替换当前版本。若草稿被其他人修改，本次批准将被拒绝，需重新查看内容；旧检查仍保留原标准。</p><Message error={error}/><FormActions busy={busy} onClose={onClose} label="批准并立即发布"/></form></Modal>;
}

type Preview = {batchId:string;valid:boolean;expiresAt:string;rows:{row:number;values:Record<string,string>;errors:string[]}[]};
function ImportForm({base,initialKind,onClose,onDone}:{base:string;initialKind:string;onClose:()=>void;onDone:()=>void}){
  const mutate=useMutation(),[kind,setKind]=useState(initialKind),[content,setContent]=useState(''),[preview,setPreview]=useState<Preview|null>(null),[note,setNote]=useState('');
  const [error,setError]=useState(''),[busy,setBusy]=useState(false),[fileName,setFileName]=useState('');
  const fields=kind==='LOCATIONS'?['name','kind']:['code','name','unit','referencePrice','minimumQuantity'];
  const sample=kind==='LOCATIONS'?'name,kind\n501,ROOM\n三层物料库,STORE':'code,name,unit,referencePrice,minimumQuantity\nWATER-550,瓶装水550ml,瓶,1.2,20';
  function invalidate(value:string){setContent(value);setPreview(null);setError('')}
  async function loadFile(file:File){setPreview(null);if(file.size>300_000){setError('文件过大，请限制在300KB以内');return}setFileName(file.name);invalidate(await file.text())}
  async function check(){setBusy(true);setError('');setPreview(null);try{const rows=parseImport(content,fields);setPreview(await mutate<Preview>(base+'/import/preview',{kind,rows}))}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
  async function commit(e:FormEvent){e.preventDefault();if(!preview?.valid)return;setBusy(true);setError('');try{await mutate(base+'/import/commit',{batchId:preview.batchId,note});onDone()}catch(e){setError((e as Error).message);setPreview(null)}finally{setBusy(false)}}
  function downloadTemplate(){const url=URL.createObjectURL(new Blob(['\uFEFF'+sample],{type:'text/csv;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download=kind==='LOCATIONS'?'位置导入模板.csv':'物料导入模板.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}
  return <Modal title="批量导入基础资料" onClose={onClose}><Field label="导入类型"><select value={kind} disabled={busy} onChange={e=>{setKind(e.target.value);invalidate('');setFileName('')}}><option value="LOCATIONS">位置与库位</option><option value="ITEMS">物料目录</option></select></Field>
    <div className="catalog-actions"><button type="button" className="secondary" onClick={downloadTemplate}>下载填写模板</button><label className="secondary catalog-file">选择CSV文件<input type="file" accept=".csv,.tsv,text/csv,text/tab-separated-values" disabled={busy} onChange={e=>{const file=e.target.files?.[0];if(file)void loadFile(file);e.target.value=''}}/></label></div>
    <p className="form-note">{fileName||'支持 UTF-8 CSV，也可粘贴带表头的制表符数据。每批最多200行，只新增，不覆盖已有资料。'}{kind==='LOCATIONS'?' 类型：ROOM客房、PUBLIC公区、STORE库位、PLANT设备点位。':' 参考价最多4位小数，补货参考线最多3位小数。'}</p>
    <Field label="导入内容"><textarea rows={7} maxLength={300_000} disabled={busy} value={content} onChange={e=>invalidate(e.target.value)} placeholder={sample}/></Field><button className="secondary" type="button" disabled={busy||!content.trim()} onClick={check}>逐行预检</button>
    {preview&&<div className="space-top"><p className="form-note">{preview.valid?`预检通过，共${preview.rows.length}行，提交前请核对。`:'存在错误，整批不会写入；修正后重新预检。'} 预检有效至 {new Date(preview.expiresAt).toLocaleTimeString('zh-CN')}。</p><div className="table-wrap import-preview"><table><thead><tr><th>数据行</th><th>内容</th><th>校验</th></tr></thead><tbody>{preview.rows.map(r=><tr key={r.row}><td>{r.row}</td><td>{Object.values(r.values).join(' / ')}</td><td className={r.errors.length?'import-errors':''}>{r.errors.join('；')||'通过'}</td></tr>)}</tbody></table></div><form onSubmit={commit}><Field label="导入说明"><textarea rows={2} required maxLength={1000} value={note} onChange={e=>setNote(e.target.value)} placeholder="记录资料来源与核对人"/></Field><button className="primary" disabled={busy||!preview.valid||!note.trim()}>{busy?'正在提交…':'核对后整批导入'}</button></form></div>}
    <Message error={error}/>
  </Modal>;
}

export function parseImport(source:string,fields:string[]):Record<string,string>[] {
  const text=source.replace(/^\uFEFF/,'').replace(/\r\n/g,'\n').replace(/\r/g,'\n');
  const firstLine=text.split('\n',1)[0],separator=firstLine.includes('\t')?'\t':',';
  const rows:string[][]=[];let row:string[]=[],cell='',quoted=false,afterQuote=false;
  for(let i=0;i<text.length;i++){
    const c=text[i];
    if(quoted){if(c==='"'){if(text[i+1]==='"'){cell+='"';i++}else{quoted=false;afterQuote=true}}else cell+=c;continue}
    if(c==='"'){if(cell||afterQuote)throw new Error('引号格式不正确，请使用CSV模板');quoted=true}
    else if(c===separator){row.push(cell);cell='';afterQuote=false}
    else if(c==='\n'){row.push(cell);if(row.some(x=>x.trim()))rows.push(row);row=[];cell='';afterQuote=false}
    else {if(afterQuote)throw new Error('引号后存在多余字符，请检查CSV格式');cell+=c}
  }
  if(quoted)throw new Error('CSV引号未闭合');row.push(cell);if(row.some(x=>x.trim()))rows.push(row);
  const headers=rows.shift()?.map(x=>x.trim());
  if(!headers||headers.length!==fields.length||new Set(headers).size!==headers.length||fields.some(f=>!headers.includes(f)))throw new Error('表头不匹配，请下载当前导入模板');
  if(!rows.length||rows.length>200)throw new Error('每批应包含1至200行资料');
  return rows.map((r,i)=>{if(r.length!==headers.length)throw new Error(`第${i+1}行列数与表头不符`);return Object.fromEntries(headers.map((key,index)=>[key,r[index].trim()]))});
}

function FormActions({busy,onClose,label}:{busy:boolean;onClose:()=>void;label:string}){
  return <div className="modal-actions"><button type="button" className="secondary" disabled={busy} onClick={onClose}>取消</button><button className="primary" disabled={busy}>{busy?'正在保存…':label}</button></div>;
}
