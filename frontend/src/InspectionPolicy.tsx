export type Applicability={locationKinds:string[];roles:string[];modes:string[]};
export type CheckQuestion={key:string;label:string;standard?:string;noteRequired?:boolean;failurePriority?:string|null;photoRequired?:boolean};
export const inspectionKinds:Record<string,string>={ROOM:'客房',PUBLIC:'公共区域',STORE:'库位',PLANT:'设备点位'};
export const inspectionRoles:Record<string,string>={MANAGER:'店长',SUPERVISOR:'主管',STAFF:'员工',ENGINEER:'工程',STOREKEEPER:'库管',HQ:'总部'};
export const inspectionModes:Record<string,string>={ROUTINE:'日常检查',SELF:'员工自检',SPOT:'主管抽检'};
export const inspectionOutcomes:Record<string,string>={PASS:'现场检查通过',FAIL:'发现问题',NOT_CHECKABLE:'不可检查',NOT_APPLICABLE:'不适用'};
export const failurePriorities:Record<string,string>={LOW:'低',NORMAL:'普通',HIGH:'高',CRITICAL:'紧急'};
export const defaultApplicability=():Applicability=>({locationKinds:Object.keys(inspectionKinds),roles:Object.keys(inspectionRoles),modes:Object.keys(inspectionModes)});
export function ScopeSummary({rules}:{rules:Applicability}){
  return <p className="form-note">适用位置：{rules.locationKinds.map(k=>inspectionKinds[k]).join('、')}<br/>执行岗位：{rules.roles.map(r=>inspectionRoles[r]).join('、')}<br/>检查方式：{rules.modes.map(m=>inspectionModes[m]).join('、')}</p>;
}
export function ScopeEditor({rules,onChange}:{rules:Applicability;onChange:(rules:Applicability)=>void}){
  function toggle(field:keyof Applicability,id:string,checked:boolean){onChange({...rules,[field]:checked?[...rules[field],id]:rules[field].filter(v=>v!==id)})}
  return <section className="inspection-scope"><h3>适用范围</h3>{([['locationKinds','适用位置类型',inspectionKinds],['roles','可执行岗位',inspectionRoles],['modes','允许检查方式',inspectionModes]] as const).map(([field,label,options])=><fieldset key={field}><legend>{label}</legend><div>{Object.entries(options).map(([id,name])=><label key={id}><input type="checkbox" checked={rules[field].includes(id)} onChange={e=>toggle(field,id,e.target.checked)}/>{name}</label>)}</div></fieldset>)}<p className="form-note">每组至少选择一项。主管抽检仅限管理岗位；这里记录实际抽检，不自动生成抽样计划或计算覆盖率。</p></section>;
}
