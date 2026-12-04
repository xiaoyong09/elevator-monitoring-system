import { cloneElement, useEffect, useId, useRef, useState } from 'react';
import type { ReactElement, ReactNode } from 'react';
import { Layers3, X } from 'lucide-react';
import { api } from './api';

export function Empty({children='暂无记录'}:{children?:ReactNode}){return <div className="empty"><Layers3 size={30}/><p>{children}</p></div>}
export function Message({error}:{error:string}){return error?<div className="message" role="alert">{error}</div>:null}
export function Modal({title,children,onClose}:{title:string;children:ReactNode;onClose:()=>void}){
  const ref=useRef<HTMLDivElement>(null);
  // Keep the latest handler without resetting focus on every form render.
  const close=useRef(onClose);close.current=onClose;
  useEffect(()=>{const old=document.activeElement as HTMLElement|null;const root=ref.current;root?.querySelector<HTMLElement>('input:enabled,select:enabled,button:enabled')?.focus();const listener=(e:KeyboardEvent)=>{if(e.key==='Escape')close.current();if(e.key==='Tab'&&root){const list=Array.from(root.querySelectorAll<HTMLElement>('button:enabled,input:enabled,select:enabled,textarea:enabled,a[href]')).filter(el=>el.getClientRects().length>0);const first=list[0],last=list.at(-1);if(e.shiftKey&&document.activeElement===first){e.preventDefault();last?.focus();}else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first?.focus();}}};document.addEventListener('keydown',listener);const overflow=document.body.style.overflow;document.body.style.overflow='hidden';return()=>{document.removeEventListener('keydown',listener);document.body.style.overflow=overflow;old?.focus();}},[]);
  return <div className="modal-backdrop" onClick={e=>{if(e.target===e.currentTarget)onClose()}}><div ref={ref} className="modal" role="dialog" aria-modal="true" aria-label={title}><header><h2>{title}</h2><button className="icon-button" aria-label="关闭" onClick={onClose}><X size={20}/></button></header>{children}</div></div>
}
export function Field({label,children}:{label:string;children:ReactElement<{id?:string}>}){const id=useId();return <div className="field"><label htmlFor={id}>{label}</label>{cloneElement(children,{id})}</div>}

export function useLoad<T>(path:string|null,revision=0){
  const key=`${path??''}#${revision}`;
  const [state,setState]=useState<{key:string;data:T|null;error:string}>({key:'',data:null,error:''});
  useEffect(()=>{if(!path)return;let active=true;api<T>(path).then(data=>{if(active)setState({key,data,error:''})}).catch(e=>{if(active)setState({key,data:null,error:e.message})});return()=>{active=false}},[path,revision,key]);
  return state.key===key?{data:state.data,error:state.error}:{data:null,error:''};
}

// Retain a request key when the same form is retried after a connection failure.
export function useMutation(){
  const pending=useRef<{signature:string;key:string}|null>(null);
  return async <T,>(path:string,body:unknown,expectedActor?:string):Promise<T> => {
    const signature=path+JSON.stringify(body);
    if(pending.current?.signature!==signature)pending.current={signature,key:crypto.randomUUID()};
    const result=await api<T>(path,{method:'POST',headers:{'Idempotency-Key':pending.current.key,...(expectedActor?{'X-Expected-Actor':expectedActor}:{})},body:JSON.stringify(body)});
    pending.current=null;return result;
  };
}
