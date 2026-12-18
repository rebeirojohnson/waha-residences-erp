import {useEffect,useRef,useState} from 'react';
import {useLocation,useNavigate} from 'react-router-dom';
import type {User} from './types';

const ownerSteps=[
 ['/','Review the portfolio','Compare occupancy and current arrears. Change the month for collections, expenses and profit. Current balances always use today.'],
 ['/','Find a building to investigate','The comparison starts with the lowest occupancy. Open its vacancy count or overdue balance to see the records behind it.'],
 ['/buildings','Review responsibility','Open a building to explore its rooms. Reassign changes manager access immediately, so confirm the new manager carefully.'],
 ['/finance?payment_status=overdue','Review overdue rent','Check the tenant and agreement before following up. A checked-out tenant can still owe rent.'],
 ['/expenses?major=true','Check significant spending','Review expenses of AED 5,000 or more. Compare the building, category and business date.'],
 ['/maintenance?unresolved=true','Follow up on repairs','Check priority and room blocks. Managers complete work and record actual costs. Your review is read-only except for reassignment.']
];
const managerSteps=[
 ['/','Plan your day','Start with your assigned buildings. The action queue links to overdue rent, upcoming expirations, vacancies and repairs.'],
 ['/rooms?status=available','Find an available room','Choose a building, search by room number or filter by floor. Start onboarding from an available room.'],
 ['/tenants','Register a tenant','Search before registering to avoid duplicate identities. You can also register a new tenant during room onboarding.'],
 ['/agreements','Reserve or check in','A reservation holds the room without rent. Check-in starts monthly charges. Renew to extend a term or check out to release the room.'],
 ['/finance?payment_status=overdue','Collect a balance','Match the tenant and due date. Enter a partial or final payment and check the receipt. Checkout does not erase debt.'],
 ['/maintenance','Manage repairs','Ordinary repairs keep the tenant in place. Block only an available room. Completing with a positive cost posts one expense.'],
 ['/expenses','Record operating costs','Use the building and category filters to review costs. Record manual expenses here, but do not re-enter repairs already posted.']
];
export default function Tutorial({user}:{user:User}){
 const key=`waha:tour:v1:${user.id}:${user.role}`;
 const steps=user.role==='owner'?ownerSteps:managerSteps;
 const [index,setIndex]=useState(()=>{try{return localStorage.getItem(key)?-1:0}catch{return 0}});
 const location=useLocation(); const navigate=useNavigate();
 const origin=useRef(location.pathname+location.search);
 const dialog=useRef<HTMLDialogElement>(null);
 const active=index>=0;
 useEffect(()=>{if(!active)return; const el=dialog.current!;el.showModal();return()=>el.close()},[active]);
 function go(next:number){
   setIndex(next);navigate(steps[next][0],{replace:true}); window.scrollTo(0,0);
 }
 function finish(){
   try{localStorage.setItem(key,'seen')}catch{/* Storage is optional. */}
   setIndex(-1);navigate(origin.current,{replace:true});
 }
 return <><button className="button ghost" onClick={()=>{origin.current=location.pathname+location.search;go(0)}}>Tutorial</button>
 {active && <dialog className="tutorial" aria-labelledby="tour-title" ref={dialog} onCancel={e=>{e.preventDefault();finish()}}>
 <section aria-live="polite"><p className="eyebrow">{user.role} tutorial / {index+1} of {steps.length}</p>
 <h2 id="tour-title">{steps[index][1]}</h2><p>{steps[index][2]}</p></section>
 <footer><button className="text-button" onClick={finish}>Skip tour</button>{index>0 && <button className="button ghost" onClick={()=>go(index-1)}>Back</button>}
 {index===steps.length-1?<button className="button primary" onClick={finish}>Finish</button>:<button className="button primary" onClick={()=>go(index+1)}>Next</button>}</footer>
 </dialog>}</>;
}
