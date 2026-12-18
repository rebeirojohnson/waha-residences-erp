import { createContext, ReactNode, useContext, useEffect, useId, useRef } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useSearchParams } from 'react-router-dom';
import { api, ApiError, Page } from './api';
import type { Building, User } from './types';

export const AuthContext = createContext<{user: User|null}>({user:null});
export const useAuth = () => useContext(AuthContext);
export function ManagerOnly({children}:{children:ReactNode}) {
  return useAuth().user?.role === 'manager' ? <>{children}</> : null;
}
export function useBuildings() {
  return useQuery({queryKey:['building-options'],queryFn:()=>api<Page<Building>>('/api/buildings/?page_size=100')});
}
export function useParam(name:string, fallback='') {
  const [params,setParams] = useSearchParams();
  return [params.get(name) ?? fallback,(value:string)=>{
    const next=new URLSearchParams(params);
    if(value) next.set(name,value); else next.delete(name);
    if(name!=='page') next.delete('page');
    setParams(next,{replace:name==='search'});
  }] as const;
}
export function Pagination<T>({page}:{page?:Page<T>}) {
  const [current,setPage]=useParam('page','1');
  if(!page) return null;
  const go=(offset:number)=>{setPage(String(Number(current)+offset));window.scrollTo(0,0)};
  return <nav className="pagination" aria-label="Results pages">
    <span>{page.count.toLocaleString()} records</span>
    <button className="button ghost" disabled={!page.previous} onClick={()=>go(-1)}>Previous</button>
    <span>Page {current}</span><button className="button ghost" disabled={!page.next} onClick={()=>go(1)}>Next</button>
  </nav>;
}
type Heading={title:string;detail?:string;action?:ReactNode};
export function PageHeader({eyebrow,title,detail,action}:Heading & {eyebrow:string}) {
 return <header className="page-header"><div><p className="eyebrow">{eyebrow}</p><h1>{title}</h1>{detail && <p className="page-detail">{detail}</p>}</div>{action}</header>;
}
export function PanelTitle({title,detail,action}:Heading) {
 return <header className="panel-title"><div><h2>{title}</h2>{detail && <p>{detail}</p>}</div>{action}</header>;
}
export function Field({label,children}:{label:string;children:ReactNode}) {return <label className="field"><span>{label}</span>{children}</label>}
export function Filters({children}:{children:ReactNode}) {return <div className="filters">{children}</div>}
export function Badge({value}:{value:string}) {return <span className={`badge ${value}`}>{value.replaceAll('_',' ')}</span>}
export function FormActions({onCancel,pending,label}:{onCancel:()=>void;pending:boolean;label:string}) {
 return <div className="form-actions"><button type="button" disabled={pending} className="button ghost" onClick={onCancel}>Cancel</button><button type="submit" className="button primary" disabled={pending}>{pending?'Saving...':label}</button></div>;
}
function explain(value:unknown):string {
 if(Array.isArray(value)) return value.map(explain).join(' ');
 if(value && typeof value==='object') return Object.entries(value).map(([key,v])=>`${key==='detail'?'':key.replaceAll('_',' ')+': '}${explain(v)}`).join(' ');
 return String(value);
}
export function errorText(error:unknown) {
 if(error instanceof ApiError){
  if(error.status===404) return 'Record or page unavailable. Check your filters or building access.';
  return explain(error.body) || `Request failed (${error.status}). Please try again.`;
 }
 return error instanceof Error?error.message:'Unable to complete this operation.';
}
export function ErrorMessage({error}:{error:unknown}) {return <div className="error-box" role="alert">{errorText(error)}</div>}
export function QueryState({loading,error,empty,children}:{loading:boolean;error:unknown;empty?:boolean;children:ReactNode}) {
 const client=useQueryClient();
 const [params,setParams]=useSearchParams();
 if(loading) return <div role="status" className="panel state-panel"><span className="loader"/>Loading records...</div>;
 if(error || empty) return <div className="panel state-panel">{error ? <><ErrorMessage error={error}/><button className="button ghost" onClick={()=>client.refetchQueries({type:'active'})}>Retry</button></>:<strong>No records found</strong>}{params.size>0 && <button className="text-button" onClick={()=>setParams({})}>Clear filters</button>}</div>;
 return <>{children}</>;
}
export function Modal({title,onClose,children}:{title:string;onClose:()=>void;children:ReactNode}) {
 const dialog=useRef<HTMLDialogElement>(null); const id=useId();
 useEffect(()=>{const node=dialog.current!;node.showModal();return ()=>node.close()},[]);
 return <dialog ref={dialog} aria-labelledby={id} className="modal" onCancel={e=>{e.preventDefault();onClose()}}>
   <header><div><p className="eyebrow">Waha Residences</p><h2 id={id}>{title}</h2></div><button type="button" className="icon-button" aria-label="Close" onClick={onClose}>×</button></header>{children}
 </dialog>;
}
