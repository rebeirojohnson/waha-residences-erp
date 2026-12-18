import {test,expect,Page} from '@playwright/test';

const button=(p:Page,name:string)=>p.getByRole('button',{name,exact:true});
async function login(page:Page,name:string){
 page.on('pageerror',error=>{throw error});
 await page.goto('/login');
 await page.getByLabel('Username').fill(`${name}@waha.demo`);
 await page.getByLabel('Password').fill(`rehearsal-${name==='owner'?'owner':'manager'}-only`);
 await button(page,'Sign in').click();
 await button(page,'Skip tour').click();
 await expect(page.locator('.metric-card').first()).toBeVisible();
}
async function get(page:Page,path:string){
 const response=await page.request.get(`/api/${path}`);
 expect(response.status()).toBe(200);return response.json();
}
const dashboard=(p:Page)=>get(p,'reporting/dashboard/');
async function pay(p:Page,amount:string){
 await button(p,'Record payment').first().click();
 await p.getByLabel('Amount (AED)').fill(amount);
 await button(p,'Issue receipt').click();
 await expect(p.getByRole('heading',{name:'Rent receipt'})).toBeVisible();
 await button(p,'Close').click();
}

test('1: owner compares nine properties and drills into the weakest',async({page})=>{
 await login(page,'owner');
 await expect(page.locator('tbody tr')).toHaveCount(9);
 expect((await dashboard(page)).totalRooms).toBe(5850);
 const weakest=page.locator('tbody tr').first();
 await expect(weakest).toContainText('WAHA-09');
 await weakest.locator('a[href*="payment_status=overdue"]').click();
 await expect(page.locator('tbody tr').first()).toContainText('WAHA-09');
 await expect(button(page,'Record payment')).toHaveCount(0);
 await button(page,'Sign out').click();await expect(page).toHaveURL(/login/);
});

test('2: onboard a new tenant, take initial rent and reconcile occupancy',async({page, browser})=>{
 const owner=await browser.newPage();await login(owner,'owner');await login(page,'aisha');
 const before=await dashboard(owner);
 await page.goto('/rooms?status=available');
 await page.getByRole('link',{name:'Onboard tenant'}).first().click();
 const room=new URL(page.url()).searchParams.get('room');
 await page.getByLabel('First name').fill('Rehearsal');await page.getByLabel('Last name').fill('Tenant');
 await page.getByLabel('Phone (with country code)').fill('+971500000999');
 await page.getByLabel('Identity type').selectOption('passport');
 await page.getByLabel('Identity number').fill(`TEST-${Date.now()}`);
 await button(page,'Continue').click();await button(page,'Continue').click();
 const end=new Date(Date.now()+45*86400000).toISOString().slice(0,10);
 await page.getByLabel('End date (inclusive)').fill(end);
 await page.getByLabel('Monthly rent (AED)').fill('1234.50');
 await page.getByLabel('Deposit (AED)').fill('300');
 await button(page,'Continue').click();await button(page,'Confirm check-in').click();
 await page.getByText('Record initial payment').click();await pay(page,'734.50');
 const after=await dashboard(owner);
 expect(after.occupied).toBe(before.occupied+1);
 expect(+after.collections-Number(before.collections)).toBeCloseTo(734.5);
 expect(+after.currentOutstanding-Number(before.currentOutstanding)).toBeCloseTo(500);
 const ledger=page.url();
 await page.goto(`/agreements?room=${room}`);
 await button(page,'Renew').click();
 const extended=new Date(Date.now()+95*86400000).toISOString().slice(0,10);
 await page.getByLabel('New end date').fill(extended);
 await button(page,'Confirm renew').click();
 await expect(page.locator('article').filter({hasText:'Rehearsal Tenant'}).first()).toContainText(extended);
 await button(page,'History & deposit').first().click();
 await button(page,'Collect deposit').click();
 await page.locator('dialog form').getByRole('button',{name:'Collect deposit'}).click();
 await expect(button(page,'Refund deposit')).toBeVisible();
 await button(page,'Close').click();
 await button(page,'Check out').click();await button(page,'Confirm check out').click();
 await expect(button(page,'Check out')).toHaveCount(0);
 expect((await get(page,`rooms/${room}/`)).status).toBe('available');
 await page.goto(ledger);await pay(page,'500');
 const settled=await dashboard(owner);
 expect(settled.currentOutstanding).toEqual(before.currentOutstanding);
 expect(settled.available).toEqual(before.available);
 expect(+settled.collections-Number(before.collections)).toBeCloseTo(1234.5);
 await owner.close();
});

test('3: pay overdue rent and confirm owner balances',async({page,browser})=>{
 const owner=await browser.newPage();await login(owner,'owner');await login(page,'bilal');
 const before=await dashboard(owner);
 await page.getByText('Overdue charges',{exact:true}).click();await pay(page,'10.25');
 const after=await dashboard(owner);expect(+before.overdue-Number(after.overdue)).toBeCloseTo(10.25);
 expect(+before.currentOutstanding-Number(after.currentOutstanding)).toBeCloseTo(10.25);
 await owner.reload();await expect(owner.locator('.metric-card').filter({hasText:'Outstanding'})).toBeVisible();await owner.close();
});

test('4: block a room and post a single maintenance expense',async({page})=>{
 await login(page,'celine');const before=await dashboard(page);
 await page.goto('/rooms?status=available');await button(page,'Open request').first().click();
 const work=`Rehearsal ${Date.now()}`;
 await page.getByLabel('Description').fill(work);await page.getByLabel('Assignee/team').fill('Engineering');
 await page.getByRole('checkbox').check();await button(page,'Confirm room block').click();
 const card=page.locator('.maintenance-card').filter({hasText:work});await expect(card).toBeVisible();
 expect((await dashboard(page)).available).toBe(before.available-1);
 await card.getByText('Start work').click();await button(page,'Confirm start').click();
 await expect(card.getByText('in progress')).toBeVisible();await card.getByText('Complete',{exact:true}).click();
 await page.getByLabel('Actual cost (AED)').fill('120.50');await button(page,'Confirm completion').click();
 await expect(card.locator('a[href*="maintenance_request"]')).toBeVisible();
 const after=await dashboard(page);expect(after.available).toBe(before.available);expect(+after.expenses-Number(before.expenses)).toBeCloseTo(120.5);
 await card.locator('a[href*="maintenance_request"]').click();await expect(page.locator('tbody tr')).toHaveCount(1);
});

test('5: deny foreign access then transfer and restore without re-login',async({page,browser})=>{
 const manager=await browser.newPage();await login(manager,'bilal');await login(page,'owner');
 const building=(await get(page,'buildings/?search=WAHA-01')).results[0];
 const access=async()=> (await manager.request.get(`/api/buildings/${building.id}/`)).status();
 expect(await access()).toBe(404);
 const csrf=await get(manager,'auth/csrf/');
 const room=(await get(page,`rooms/?building=${building.id}`)).results[0];
 const denied=await manager.request.post('/api/maintenance-requests/',{headers:{'X-CSRFToken':csrf.csrfToken},data:{room_id:room.id,description:'Not permitted',priority:'low'}});
 expect(denied.status()).toBe(404);
 async function transfer(name:string){
   await page.goto('/buildings?search=WAHA-01');await button(page,'Reassign').click();
   await page.getByLabel('New manager').selectOption({label:name});await page.getByRole('checkbox').check();
   await button(page,'Confirm reassignment').click();await expect(page.getByRole('dialog')).toHaveCount(0);
 }
 await transfer('Bilal Khan (bilal@waha.demo)');
 try{expect(await access()).toBe(200)}finally{await transfer('Aisha Rahman (aisha@waha.demo)')}
 expect(await access()).toBe(404);await manager.close();
});

test('mobile: replay tutorial, check navigation and second inventory page',async({page})=>{
 await page.setViewportSize({width:375,height:812});await login(page,'aisha');
 await page.reload();await button(page,'Tutorial').click();
 const tour=page.getByRole('dialog');
 for(let i=0;i<20 && await tour.getByText('Next',{exact:true}).isVisible();i++)await tour.getByText('Next',{exact:true}).click();
 await button(page,'Finish').click();await expect(page).toHaveURL(/18080\/$/);
 for(const route of ['','buildings','tenants','agreements','finance','expenses','maintenance','rooms']){
   await page.goto('/'+route);await expect(page.locator('main h1')).toBeVisible();
   await expect(page.locator('main .loader')).toHaveCount(0);
   await expect(page.getByRole('alert')).toHaveCount(0);
   expect(await page.evaluate(()=>document.documentElement.scrollWidth),route).toBeLessThanOrEqual(375);
 }
 await button(page,'Next').click();await expect(page).toHaveURL(/page=2/);
 await expect(page.locator('.room-grid article').first()).toBeVisible();
});
