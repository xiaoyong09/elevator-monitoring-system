import { clearSupplyPending } from './SupplyRecovery';
import { clearTaskActionPending } from './TaskActionRecovery';
import { clearInspectionPending } from './InspectionRecovery';
export type ReceptionPending={actor:string;property:string;task:string;key:string;createdAt:number;body:Record<string,unknown>};
const prefix='hotel-reception-pending-v1:';
const slot=(actor:string,property:string,task:string)=>prefix+[actor,property,task].join(':');
export function readReceptionPending(actor:string,property:string,task:string):ReceptionPending|null{
  try{const id=slot(actor,property,task),text=sessionStorage.getItem(id);if(!text)return null;const p=JSON.parse(text) as ReceptionPending;if(p.actor!==actor||p.property!==property||p.task!==task||!p.body||typeof p.key!=='string'||!Number.isFinite(p.createdAt)||Date.now()-p.createdAt>86400000||p.createdAt>Date.now()+60000){sessionStorage.removeItem(id);return null}return p}catch{return null}
}
export function saveReceptionPending(p:ReceptionPending){try{sessionStorage.setItem(slot(p.actor,p.property,p.task),JSON.stringify(p))}catch{throw new Error('暂时无法保存待确认请求，请检查浏览器存储设置后重试。')}}
export function removeReceptionPending(actor:string,property:string,task:string){try{sessionStorage.removeItem(slot(actor,property,task))}catch{/* State is cleared in memory even if storage becomes unavailable. */}}
export function clearReceptionPending(){clearSupplyPending();clearTaskActionPending();clearInspectionPending();try{Object.keys(sessionStorage).filter(key=>key.startsWith(prefix)).forEach(key=>sessionStorage.removeItem(key))}catch{/* Unavailable storage cannot retain an acceptance draft. */}}
