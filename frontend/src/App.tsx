import { useEffect, useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { Navigate, NavLink, Route, Routes, useLocation } from 'react-router-dom';
import { api, ApiError, json, shortDate, today } from './api';
import { AuthContext, ErrorMessage, Field } from './ui';
import type { User } from './types';
import Tutorial from './Tutorial';
import DashboardPage from './Dashboard';
import { TenantsPage, AgreementsPage, OnboardPage } from './Rentals';
import { FinancePage, ExpensesPage } from './Finance';
import { BuildingsPage, RoomsPage, MaintenancePage } from './Properties';

function LoginPage() {
 const login=useMutation({mutationFn:(data:FormData)=>api('/api/auth/login/',json('POST',Object.fromEntries(data))),onSuccess:()=>location.replace('/')});
 return <main className="login-shell">
 <section className="login-story"><div><p className="eyebrow">Waha Residences</p><h1>Every residence.<br/>One clear view.</h1></div><p>Operations, rent, repairs and portfolio performance in a single workspace.</p></section>
 <section className="login-panel"><form className="login-form" onSubmit={event=>{event.preventDefault();login.mutate(new FormData(event.currentTarget))}}>
 <div><p className="eyebrow">Secure workspace</p><h2>Welcome back</h2><p className="muted">Sign in with your owner or manager account.</p></div>
 <Field label="Username"><input autoFocus name="username" autoComplete="username" required/></Field>
 <Field label="Password"><input name="password" type="password" autoComplete="current-password" required/></Field>
 {login.error && <ErrorMessage error={login.error}/>}
 <button className="button primary wide" disabled={login.isPending}>{login.isPending?'Signing in...':'Sign in'}</button></form></section></main>;
}

const navigation=[['/','Overview'],['/buildings','Buildings'],['/rooms','Rooms'],['/tenants','Tenants'],['/agreements','Agreements'],['/finance','Rent & payments'],['/expenses','Expenses'],['/maintenance','Maintenance']];
function Workspace({user}:{user:User}) {
 const [open,setOpen]=useState(false);
 const {pathname}=useLocation();
 useEffect(()=>{window.scrollTo(0,0);setOpen(false)},[pathname]);
 const logout=useMutation({mutationFn:()=>api('/api/auth/logout/',json('POST')),onSuccess:()=>location.replace('/login')});
 return <AuthContext.Provider value={{user}}><div className="app-shell">
 <aside className={`sidebar ${open?'open':''}`}><div className="brand"><span className="brand-mark">W</span><div><strong>Waha</strong><small>Residences ERP</small></div></div>
 <nav>{navigation.map(([to,label],i)=><NavLink key={to} to={to} end={to==='/'} onClick={()=>setOpen(false)}><span aria-hidden>0{i+1}</span>{label}</NavLink>)}</nav>
 <div className="sidebar-foot"><span className="role-pill">{user.role}</span><strong>{user.firstName || user.username} {user.lastName}</strong><small>{user.email}</small>{logout.error && <ErrorMessage error={logout.error}/>}<button disabled={logout.isPending} className="text-button" onClick={()=>logout.mutate()}>Sign out</button></div></aside>
 {open && <button className="backdrop" aria-label="Close menu" onClick={()=>setOpen(false)}/>}
 <section className="app-main"><header className="topbar"><button className="menu-button" aria-expanded={open} onClick={()=>setOpen(true)}>Menu</button><div><span className="live-dot"/>{user.role==='owner'?'Portfolio':'Assigned buildings'} / Dubai</div><span>{shortDate(today())}</span><Tutorial user={user}/></header>
 <Routes>
 <Route path="/" element={<DashboardPage/>}/><Route path="/buildings" element={<BuildingsPage/>}/><Route path="/rooms" element={<RoomsPage/>}/>
 <Route path="/tenants" element={<TenantsPage/>}/><Route path="/agreements" element={<AgreementsPage/>}/>
 {user.role==='manager' && <Route path="/onboard" element={<OnboardPage/>}/>}
 <Route path="/finance" element={<FinancePage/>}/><Route path="/expenses" element={<ExpensesPage/>}/><Route path="/maintenance" element={<MaintenancePage/>}/>
 <Route path="*" element={<Navigate to="/" replace/>}/></Routes></section></div></AuthContext.Provider>;
}

export default function App(){
 const session=useQuery({queryKey:['me'],queryFn:async()=>{
  try{return (await api<{user:User}>('/api/auth/me/')).user}
  catch(error){if(error instanceof ApiError && error.status===401)return null;throw error}
 },retry:false,refetchOnWindowFocus:'always',refetchInterval:30000});
 const user=session.data;
 const [initial]=useState<{identity?:string}>({});
 useEffect(()=>{
   if(user===undefined)return;
   const identity=user?`${user.id}:${user.role}`:'anonymous';
   if(initial.identity && initial.identity!==identity) location.replace(user?'/':'/login');
   initial.identity=identity;
 },[user,initial]);
 const {refetch}=session;
 useEffect(()=>{const check=()=>void refetch();window.addEventListener('session-check',check);return()=>window.removeEventListener('session-check',check)},[refetch]);
 if(session.isLoading)return <main className="full-state">Opening workspace...</main>;
 if(session.error)return <main className="full-state"><ErrorMessage error={session.error}/><button className="button primary" onClick={()=>refetch()}>Retry</button></main>;
 if(!user)return <Routes><Route path="/login" element={<LoginPage/>}/><Route path="*" element={<Navigate to="/login" replace/>}/></Routes>;
 return <Workspace user={user}/>;
}
