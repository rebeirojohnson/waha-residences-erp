import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { api, money, thisMonth } from './api';
import { ManagerOnly, PageHeader, PanelTitle, QueryState, useAuth, useParam } from './ui';
import type { Dashboard } from './types';

type Metrics=Dashboard & {unresolvedMaintenance:number};
type PropertyRow=Metrics & {id:number;name:string;code:string;manager:{name:string;id:number}};
type Report={totals:Metrics;buildings:PropertyRow[];managers:(Metrics & {id:number;buildingCount:number})[]};
type Alerts=Record<string,{count:number;link:string;pastCount?:number}>;
const refresh={refetchInterval:30000,refetchOnWindowFocus:'always' as const};

export default function DashboardPage(){
 const owner=useAuth().user?.role==='owner';
 const [month,setMonth]=useParam('month',thisMonth());
 const report=useQuery({queryKey:['building-report',month], queryFn:()=>api<Report>(`/api/reporting/buildings/?month=${encodeURIComponent(month)}`),...refresh});
 const alerts=useQuery({queryKey:['alerts'],queryFn:()=>api<Alerts>('/api/reporting/alerts/'),...refresh});
 const data=report.data;
 const totals=data?.totals;
 const buildings=[...(data?.buildings??[])].sort((a,b)=>Number(a.occupancyPercent)-Number(b.occupancyPercent));
 const signals=alerts.data;
 const queue=signals?[
  ['Overdue charges',signals.overdueCharges.count,'/finance?payment_status=overdue'],
  [`Expiring in 30 days or earlier (${signals.expirations.pastCount} past due)`,signals.expirations.count,signals.expirations.link.replace('/api/agreements/','/agreements')],
  ['Reservations',totals?.reserved,'/agreements?status=reserved'],
  ['High and urgent repairs',signals.unresolvedRepairs.count,'/maintenance?important=true&unresolved=true'],
  ['Open room blocks',totals?.underMaintenance,'/maintenance?blocking=true&unresolved=true'],
  ['Expenses of AED 5,000 or more',signals.majorExpenses.count,'/expenses?major=true']
 ] as const:[];
 return <main className="page">
 <PageHeader eyebrow={owner?'Owner / portfolio':'Manager / operations'} title={owner?'Portfolio overview':'Today’s priorities'} detail="Room counts and arrears are current. Cash flow follows the selected month." action={<input className="month-input" aria-label="Reporting month" type="month" value={month} onChange={e=>setMonth(e.target.value)}/>}/>
 <ManagerOnly><nav className="quick-links"><Link to="/rooms?status=available">Onboard a tenant</Link><Link to="/finance?payment_status=outstanding">Collect rent</Link><Link to="/maintenance">Manage repairs</Link><Link to="/expenses">Record expenses</Link></nav></ManagerOnly>
 <QueryState loading={report.isLoading} error={report.error}>
 {data && totals && <>
 <div className="metric-grid">
 {[
 ['Occupancy',`${totals.occupancyPercent}%`,`${buildings.length} buildings / ${totals.totalRooms.toLocaleString()} rooms`,'/buildings'],
 ['Expected rent',money(totals.expectedRent),'Due this period',`/finance?month=${month}&tab=expected`],
 ['Collections',money(totals.collections),'Received this period',`/finance?month=${month}&tab=payments`],
 ['Outstanding',money(totals.currentOutstanding),`${money(totals.overdue)} overdue`,'/finance?payment_status=outstanding'],
 ['Expenses',money(totals.expenses),'Recorded this period',`/expenses?month=${month}`],
 ['Est. cash profit',money(totals.estimatedCashOperatingProfit),'Collections less costs',`/finance?month=${month}`]
 ].map(([label,value,sub,url],index)=><Link to={url} key={label} className={'metric-card '+(index===0?'accent':'')}><span>{label}</span><strong>{value}</strong><small>{sub}</small></Link>)}
 </div>
 <div className="dashboard-grid"><section className="panel"><PanelTitle title="Room availability" detail="Select a state to inspect rooms"/>
 <div className="room-mix">{([['Occupied',totals.occupied,'occupied'],['Vacant',totals.available,'available'],['Reserved',totals.reserved,'reserved'],['Maintenance',totals.underMaintenance,'under_maintenance']] as const).map(([label,n,status])=><Link key={status} to={`/rooms?status=${status}`}><span className={'mix-dot '+label.toLowerCase()}/><strong>{n.toLocaleString()}</strong><small>{label}</small></Link>)}</div>
 <p className="muted">{totals.occupied.toLocaleString()} of {totals.totalRooms.toLocaleString()} rooms occupied</p>
 <progress value={totals.occupied} max={totals.totalRooms||1} aria-label="Occupied rooms"/>
 </section><section className="panel"><PanelTitle title="Action queue" detail="Open a row to review the records"/><QueryState loading={alerts.isLoading} error={alerts.error}><div className="alert-list">{queue.map(([label,count,url])=><Link to={url} key={label}><span>{label}</span><strong>{count}</strong></Link>)}</div></QueryState></section></div>
 <section className="comparison-section"><PanelTitle title="Building comparison" detail="Lowest occupancy first. Highlighted buildings are below your overall occupancy rate."/>
 <div className="panel table-wrap"><table><thead><tr>{['Building','Occupancy','Vacant','Blocked','Outstanding','Overdue','Expected','Collected','Costs','Est. profit','Open repairs'].map(h=><th key={h}>{h}</th>)}</tr></thead>
 <tbody>{buildings.map(b=>{
 const scope=`building=${b.id}`;const period=`${scope}&month=${month}`;
 return <tr key={b.id} className={Number(b.occupancyPercent)<Number(totals.occupancyPercent)?'major-row':''}>
 <td><Link to={`/rooms?${scope}`}><strong>{b.code} / {b.name}</strong></Link><small>{b.manager.name}</small></td>
 <td>{b.occupancyPercent}%<small>{b.occupied}/{b.totalRooms}</small></td>
 <td><Link to={`/rooms?${scope}&status=available`}>{b.available}</Link></td>
 <td><Link to={`/rooms?${scope}&status=under_maintenance`}>{b.underMaintenance}</Link></td>
 <td><Link to={`/finance?${scope}&payment_status=outstanding`}>{money(b.currentOutstanding)}</Link></td>
 <td><Link to={`/finance?${scope}&payment_status=overdue`}>{money(b.overdue)}</Link></td>
 <td><Link to={`/finance?${period}&tab=expected`}>{money(b.expectedRent)}</Link></td>
 <td><Link to={`/finance?${period}&tab=payments`}>{money(b.collections)}</Link></td>
 <td><Link to={`/expenses?${period}`}>{money(b.expenses)}</Link></td>
 <td>{money(b.estimatedCashOperatingProfit)}</td><td><Link to={`/maintenance?${scope}&unresolved=true`}>{b.unresolvedMaintenance}</Link></td></tr>
 })}</tbody></table></div></section>
 {owner && <section className="comparison-section"><PanelTitle title="Manager responsibilities" detail="Current assignments, not historical attribution"/><div className="card-grid">{data.managers.map(m=><Link key={m.id} className="property-card" to={`/buildings?manager=${m.id}`}><strong>{buildings.find(b=>b.manager.id===m.id)?.manager.name}</strong><p>{m.buildingCount} buildings / {m.occupancyPercent}% occupied</p>{money(m.overdue)} overdue<br/>{m.unresolvedMaintenance} open repairs</Link>)}</div></section>}
 </>}
 </QueryState></main>;
}
