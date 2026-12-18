import { useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api, ApiError, json, queryString, type Page } from './api';
import type { Agreement, Assignment, Room, Tenant } from './types';
import { DepositPanel } from './Finance';
import {
  Badge, ErrorMessage, Field, Filters, FormActions, ManagerOnly, Modal, PageHeader,
  Pagination, PanelTitle, QueryState, useAuth, useBuildings, useParam,
} from './ui';
import './rentals.css';

type Profile = Tenant & { current_building: number | null; can_edit: boolean };
type Stay = Assignment & { assigned_by_manager_name: string; exited_by_manager_name?: string };
type Renewal = { id: number; previous_end_date: string; new_end_date: string; monthly_rent: string; renewed_at: string; renewed_by_manager: number };
type Lease = Agreement & { cancelled_at: string | null };
const blankTenant = { first_name: '', last_name: '', email: '', phone_number: '', identity_type: 'emirates_id', identity_number: '' };
type Draft = typeof blankTenant;
const nameOf = (t: Pick<Tenant, 'first_name' | 'last_name'>) => `${t.first_name} ${t.last_name}`;
const dubai = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Dubai' });
const today = () => dubai.format(new Date());
const nextDay = (date: string) => new Date(Date.parse(date) + 86400000).toISOString().slice(0, 10);
const amount = (value: string) => `AED ${Number(value).toLocaleString('en-AE', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

function useList<T>(resource: string, params: Record<string, string | number>) {
  const url = `/api/${resource}/${queryString(params)}`;
  return useQuery({ queryKey: ['rentals', url], queryFn: () => api<Page<T>>(url) });
}

function Records<T>({ query, children, setPage, page = 1 }: {
  query: ReturnType<typeof useList<T>>; children: ReactNode; setPage?: (page: number) => void; page?: number;
}) {
  const data = query.data;
  return <>
    <QueryState loading={query.isLoading} error={query.error} empty={!data?.count}>
      <div className="rental-list">{children}</div>
      {setPage ? <div className="rental-actions">
        <button type="button" disabled={!data?.previous} onClick={() => setPage(page - 1)}>Previous</button>
        Page {page} ({data?.count} total)
        <button type="button" disabled={!data?.next} onClick={() => setPage(page + 1)}>Next</button>
      </div> : <Pagination page={data} />}
    </QueryState>
  </>;
}

function BuildingSelect({ value, change, assign = false }: { value: string; change: (id: string) => void; assign?: boolean }) {
  const buildings = useBuildings();
  return <>
    <select aria-label="Building" required={assign} value={value} onChange={e => change(e.target.value)}>
      <option value="">{assign ? 'Choose an active building' : 'All buildings'}</option>
      {buildings.data?.results.filter(b => !assign || b.operational_status === 'active').map(b =>
        <option key={b.id} value={b.id}>{b.code} / {b.name}</option>)}
    </select>
    {buildings.error && <ErrorMessage error={buildings.error} />}
  </>;
}

function TenantFields({ draft, change }: { draft: Draft; change: (next: Draft) => void }) {
  const bind = (key: keyof Draft) => ({ value: draft[key], onChange: (e: { target: { value: string } }) => change({ ...draft, [key]: e.target.value }) });
  return <>
    <Field label="First name"><input required maxLength={100} {...bind('first_name')} /></Field>
    <Field label="Last name"><input required maxLength={100} {...bind('last_name')} /></Field>
    <Field label="Phone (with country code)"><input type="tel" required pattern="\+[1-9][0-9]{7,14}" placeholder="+971501234567" {...bind('phone_number')} /></Field>
    <Field label="Email (optional)"><input type="email" {...bind('email')} /></Field>
    <Field label="Identity type"><select {...bind('identity_type')}><option value="emirates_id">Emirates ID</option><option value="passport">Passport</option></select></Field>
    <Field label="Identity number"><input required maxLength={50} {...bind('identity_number')} /></Field>
  </>;
}

function Confirm({ title, label, close, path, body, edit, children, saved }: {
  title: string; label: string; close: () => void; path: string; body: unknown; edit?: boolean;
  children: ReactNode; saved?: () => void;
}) {
  const client = useQueryClient();
  const mutation = useMutation({
    mutationFn: () => api(`/api/${path}/`, json(edit ? 'PATCH' : 'POST', body)),
    onSuccess: () => { saved?.(); close(); },
    onSettled: () => { void client.invalidateQueries(); },
  });
  const dismiss = () => { if (!mutation.isPending) close(); };
  return <Modal title={title} onClose={dismiss}>
    <form className="form-grid two" onSubmit={e => { e.preventDefault(); if (!mutation.isPending) mutation.mutate(); }}>
      {children}
      {mutation.error && <ErrorMessage error={mutation.error} />}
      <FormActions pending={mutation.isPending} onCancel={dismiss} label={label} />
    </form>
  </Modal>;
}

function ProfileForm({ tenant, close }: { tenant?: Tenant; close: () => void }) {
  const [draft, setDraft] = useState<Draft>(() => tenant ? {
    first_name: tenant.first_name, last_name: tenant.last_name, email: tenant.email ?? '',
    phone_number: tenant.phone_number, identity_type: tenant.identity_type, identity_number: tenant.identity_number,
  } : blankTenant);
  return <Confirm title={tenant ? 'Edit tenant' : 'Register tenant'} label="Save tenant" close={close}
    path={tenant ? `tenants/${tenant.id}` : 'tenants'} edit={!!tenant} body={draft}>
    <TenantFields draft={draft} change={setDraft} />
  </Confirm>;
}

function Assignments({ tenant, close }: { tenant: Profile; close: () => void }) {
  const [page, setPage] = useState(1);
  const [exit, setExit] = useState<Stay>();
  const [assign, setAssign] = useState(false);
  const [building, setBuilding] = useState('');
  const history = useList<Stay>('tenant-assignments', { tenant: tenant.id, page });
  if (exit) return <Confirm title="Exit building" label="Confirm exit" close={() => setExit(undefined)}
    path={`tenant-assignments/${exit.id}/exit`} body={{}}>
    <p className="form-note">End {nameOf(tenant)}'s assignment at {exit.building_code}? Cancel or check out all live agreements first. Past records and debts are kept.</p>
  </Confirm>;
  if (assign) return <Confirm title="Assign building" label="Confirm assignment" close={() => setAssign(false)}
    path={`tenants/${tenant.id}/assign`} body={{ buildingId: Number(building) }} saved={() => setPage(1)}>
    <p className="form-note">Start a building assignment for {nameOf(tenant)}. This does not reserve a room.</p>
    <BuildingSelect value={building} change={setBuilding} assign />
  </Confirm>;
  return <Modal title={nameOf(tenant)} onClose={close}>
    <div className="rental-detail">
      <p>{tenant.tenant_reference} / {tenant.identity_type === 'passport' ? 'Passport' : 'Emirates ID'}: {tenant.identity_number}</p>
      <PanelTitle title="Building history" action={!tenant.current_building && <ManagerOnly>
        <button className="button primary" onClick={() => setAssign(true)}>Assign building</button>
      </ManagerOnly>} />
      <Records query={history} page={page} setPage={setPage}>
        {history.data?.results.map(a => <article key={a.id}>
          <div><strong>{a.building_code}</strong><small>Assigned {dubai.format(new Date(a.started_at))} by {a.assigned_by_manager_name || 'manager'}</small>
            {a.ended_at && <small>Exited {dubai.format(new Date(a.ended_at))} by {a.exited_by_manager_name || 'manager'}</small>}</div>
          {!a.ended_at && <div className="rental-actions"><Badge value="current" /><ManagerOnly><button onClick={() => setExit(a)}>Exit building</button></ManagerOnly></div>}
        </article>)}
      </Records>
      <Link to={`/agreements?tenant=${tenant.id}`}>View agreement history</Link>
    </div>
  </Modal>;
}

export function TenantsPage() {
  const [search, setSearch] = useParam('search');
  const [building, setBuilding] = useParam('building');
  const [page] = useParam('page', '1');
  const query = useList<Profile>('tenants', { search, building, page });
  const [edit, setEdit] = useState<Profile | 'new'>();
  const [history, setHistory] = useState<number>();
  const selected = query.data?.results.find(t => t.id === history);
  const buildings = useBuildings();
  return <main className="page rentals">
    <PageHeader eyebrow="Residents" title="Tenants" detail="Search profiles and review current and past building assignments."
      action={<ManagerOnly><button className="button primary" onClick={() => setEdit('new')}>Register tenant</button></ManagerOnly>} />
    <Filters>
      <input type="search" aria-label="Search tenants" placeholder="Name, phone, ID or reference" value={search} onChange={e => setSearch(e.target.value)} />
      <BuildingSelect value={building} change={setBuilding} />
      <Link to="/tenants">Clear filters</Link>
    </Filters>
    <Records query={query}>
      {query.data?.results.map(t => <article key={t.id}>
        <div><strong>{nameOf(t)}</strong><small>{t.tenant_reference}</small></div>
        <div>{t.phone_number}<small>{t.email || 'No email'}</small></div>
        <div>{t.current_building ? buildings.data?.results.find(b => b.id === t.current_building)?.code ?? `Building ${t.current_building}` : 'No current assignment in view'}</div>
        <div className="rental-actions">
          <button onClick={() => setHistory(t.id)}>Assignments</button>
          <Link to={`/agreements?tenant=${t.id}`}>Agreements</Link>
          {t.can_edit && <ManagerOnly><button onClick={() => setEdit(t)}>Edit</button></ManagerOnly>}
        </div>
      </article>)}
    </Records>
    {selected && !query.error && <Assignments tenant={selected} close={() => setHistory(undefined)} />}
    {edit && <ManagerOnly><ProfileForm tenant={edit === 'new' ? undefined : edit} close={() => setEdit(undefined)} /></ManagerOnly>}
  </main>;
}

const actions = {
  'check-in': ['Check in', 'Occupy this room and generate monthly rent charges from arrival.'],
  cancel: ['Cancel reservation', 'Release the room immediately without charging rent.'],
  renew: ['Renew', 'Extend the term at the same monthly rent and add any new charges.'],
  checkout: ['Check out', 'Release the room and cancel future charges. Existing balances and the building assignment remain.'],
} as const;
type Action = keyof typeof actions;

function Lifecycle({ lease, action, close, saved }: { lease: Agreement; action: Action; close: () => void; saved: () => void }) {
  const renewal = action === 'renew';
  const arrival = action === 'check-in';
  const min = renewal ? nextDay(lease.end_date) : arrival ? lease.start_date : lease.actual_start_date ?? lease.start_date;
  const max = renewal ? undefined : arrival && lease.end_date < today() ? lease.end_date : today();
  const [date, setDate] = useState(renewal ? '' : max ?? '');
  const [label, message] = actions[action];
  return <Confirm title={label} label={`Confirm ${label.toLowerCase()}`} close={close} saved={saved}
    path={`agreements/${lease.id}/${action}`} body={action === 'cancel' ? {} : { [renewal ? 'new_end_date' : 'date']: date }}>
    <p className="form-note">{nameOf(lease.tenant)} / {lease.building_code} / Room {lease.room_number}<br />
      {lease.start_date} to {lease.end_date} at {amount(lease.monthly_rent)} monthly. {message}</p>
    {action !== 'cancel' && <Field label={renewal ? 'New end date' : arrival ? 'Actual check-in' : 'Actual checkout'}>
      <input type="date" required min={min} max={max} value={date} onChange={e => setDate(e.target.value)} />
    </Field>}
  </Confirm>;
}

function LeaseDetails({ lease, close }: { lease: Lease; close: () => void }) {
  const [page, setPage] = useState(1);
  const renewals = useList<Renewal>(`agreements/${lease.id}/renewals`, { page });
  return <Modal title={lease.agreement_reference} onClose={close}>
    <div className="rental-detail">
      <strong>{nameOf(lease.tenant)} / {lease.building_code} / Room {lease.room_number}</strong>
      <p>Term: {lease.start_date} to {lease.end_date} at {amount(lease.monthly_rent)} monthly<br />
        Check-in: {lease.actual_start_date ?? 'None'} / Checkout: {lease.actual_end_date ?? 'None'}
        {lease.cancelled_at && ` / Cancelled ${dubai.format(new Date(lease.cancelled_at))}`}</p>
      <PanelTitle title="Renewal history" />
      <Records query={renewals} page={page} setPage={setPage}>
        {renewals.data?.results.map(r => <article key={r.id}>
          <div>End extended from {r.previous_end_date} to {r.new_end_date}<small>{dubai.format(new Date(r.renewed_at))} / Manager #{r.renewed_by_manager}</small></div>
          <strong>{amount(r.monthly_rent)} monthly</strong>
        </article>)}
      </Records>
      <DepositPanel agreement={lease} />
      <Link to={`/finance?agreement=${lease.id}`}>View rent and payments</Link>
    </div>
  </Modal>;
}

export function AgreementsPage() {
  const [building, setBuilding] = useParam('building');
  const [room, setRoom] = useParam('room');
  const [tenant, setTenant] = useParam('tenant');
  const [status, setStatus] = useParam('status');
  const [ending, setEnding] = useParam('ending_before');
  const [page] = useParam('page', '1');
  const query = useList<Lease>('agreements', { room, building, tenant, status, ending_before: ending, page });
  const [dialog, setDialog] = useState<{ id: number; action?: Action }>();
  const [payment, setPayment] = useState<number>();
  const selected = query.data?.results.find(a => a.id === dialog?.id);
  const close = () => setDialog(undefined);
  return <main className="page rentals">
    <PageHeader eyebrow="Rental lifecycle" title="Agreements" detail="Reservations hold rooms. Rent begins on check-in."
      action={<ManagerOnly><Link className="button primary" to={room ? `/onboard?room=${encodeURIComponent(room)}` : '/rooms?status=available'}>New agreement</Link></ManagerOnly>} />
    <Filters>
      <BuildingSelect value={building} change={setBuilding} />
      <select aria-label="Agreement status" value={status} onChange={e => setStatus(e.target.value)}>
        <option value="">All statuses</option>
        {['reserved', 'active', 'cancelled', 'checked_out'].map(s => <option key={s} value={s}>{s.replace('_', ' ')}</option>)}
      </select>
      <Field label="Ending on or before"><input type="date" value={ending} onChange={e => setEnding(e.target.value)} /></Field>
      {room && <button onClick={() => setRoom('')}>Remove room ID {room}</button>}
      {tenant && <button onClick={() => setTenant('')}>Remove tenant ID {tenant}</button>}
      <Link to="/agreements">Clear filters</Link>
    </Filters>
    {payment && <p role="status" className="form-note">Checked in. <Link to={`/finance?agreement=${payment}`}>Record initial payment</Link></p>}
    <Records query={query}>
      {query.data?.results.map(a => {
        const options: Action[] = a.status === 'reserved' ? ['check-in', 'cancel'] : a.status === 'active' ? ['renew', 'checkout'] : [];
        const days = (Date.parse(a.end_date) - Date.parse(today())) / 86400000;
        return <article key={a.id}>
          <div><strong>{nameOf(a.tenant)}</strong><small>{a.agreement_reference}</small>
            <Link to={`/agreements?room=${a.room}`}>{a.building_code} / Room {a.room_number}</Link></div>
          <div><Badge value={a.status} /><small>{a.start_date} to {a.end_date}</small>
            {a.status === 'active' && days <= 30 && <strong className="rental-alert">{days < 0 ? 'Past end date' : days === 0 ? 'Ends today' : `Ends in ${days} days`}</strong>}</div>
          <div>{amount(a.monthly_rent)} monthly<small>Deposit {amount(a.deposit)}</small></div>
          <div className="rental-actions">
            <button onClick={() => setDialog({ id: a.id })}>History &amp; deposit</button>
            <Link to={`/finance?agreement=${a.id}`}>Finance</Link>
            <ManagerOnly>{options.map(action => <button key={action} disabled={action === 'check-in' && a.start_date > today()}
              onClick={() => setDialog({ id: a.id, action })}>{actions[action][0]}</button>)}</ManagerOnly>
          </div>
        </article>;
      })}
    </Records>
    {selected && !query.error && (dialog?.action ? <ManagerOnly><Lifecycle lease={selected} action={dialog.action} close={close}
      saved={() => setPayment(dialog.action === 'check-in' ? selected.id : undefined)} /></ManagerOnly> : <LeaseDetails lease={selected} close={close} />)}
  </main>;
}

function TenantPicker({ room, choose }: { room: Room; choose: (tenant: Profile) => void }) {
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);
  const tenants = useList<Profile>('tenants', { search, page, page_size: 8 });
  return <div className="rental-picker">
    <Field label="Search by name, phone, identity or reference">
      <input type="search" value={search} onChange={e => { setSearch(e.target.value); setPage(1); }} />
    </Field>
    <Records query={tenants} page={page} setPage={setPage}>
      {tenants.data?.results.map(t => {
        const elsewhere = !!t.current_building && t.current_building !== room.building;
        return <article key={t.id}>
          <div>{nameOf(t)}<small>{t.tenant_reference} / {t.phone_number}</small></div>
          {elsewhere ? <span>Exit the other building first</span> : <button onClick={() => choose(t)}>Select tenant</button>}
        </article>;
      })}
    </Records>
  </div>;
}

export function OnboardPage() {
  const [id] = useParam('room');
  const { user } = useAuth();
  if (user?.role !== 'manager') return <main className="page">Only managers can onboard tenants.</main>;
  return <main className="page rentals">
    <PageHeader eyebrow="New agreement" title="Onboard tenant" action={<Link to="/rooms?status=available">Choose another room</Link>} />
    {/^[1-9]\d*$/.test(id) ? <Onboard key={id} id={id} /> : <Link to="/rooms?status=available">Select an available room to begin</Link>}
  </main>;
}

function Onboard({ id }: { id: string }) {
  const client = useQueryClient();
  const query = useQuery({ queryKey: ['onboard-room', id], queryFn: () => api<Room & { building_status: string }>(`/api/rooms/${id}/`) });
  const room = query.data;
  const [step, setStep] = useState(0);
  const [existing, setExisting] = useState(false);
  const [tenant, setTenant] = useState<Profile>();
  const [draft, setDraft] = useState(blankTenant);
  const [terms, setTerms] = useState({ action: 'check_in', start_date: today(), end_date: '', actual_start_date: today(), monthly_rent: '', deposit: '0' });
  const bind = (key: keyof typeof terms) => ({ value: terms[key], onChange: (e: { target: { value: string } }) => setTerms({ ...terms, [key]: e.target.value }) });
  const checkIn = terms.action === 'check_in';
  const label = checkIn ? 'check-in' : 'reservation';
  const mutation = useMutation({
    mutationFn: () => api<Agreement>('/api/agreements/onboard/', json('POST', {
      ...terms, actual_start_date: checkIn ? terms.actual_start_date : undefined,
      room_id: Number(id), ...(existing ? { tenant_id: tenant?.id } : { tenant: draft }),
    })),
    onSettled: () => { void client.invalidateQueries(); },
  });
  const result = mutation.data;
  if (result) return <section className="panel rental-detail" role="status">
    <PanelTitle title={result.status === 'active' ? 'Checked in' : 'Room reserved'} detail={`${result.agreement_reference} / ${nameOf(result.tenant)} / ${result.building_code} / Room ${result.room_number}`} />
    {result.status === 'active' ? <Link className="button primary" to={`/finance?agreement=${result.id}`}>Record initial payment</Link>
      : <p>The room is held. Check in on arrival to generate rent charges.</p>}
    <Link to={`/agreements?room=${id}`}>View room agreements</Link>
  </section>;
  const unavailable = room && (room.status !== 'available' || room.building_status !== 'active');
  const conflict = mutation.error instanceof ApiError && mutation.error.status === 409;
  return <QueryState loading={query.isLoading} error={query.error}>
    {room && <section className="panel rental-detail">
      <PanelTitle title={`${room.building_code} / Room ${room.number}`} detail={`Floor ${room.floor}`} action={<Badge value={room.building_status === 'active' ? room.status : 'shutdown'} />} />
      {mutation.error && <ErrorMessage error={mutation.error} />}
      {unavailable ? <p role="alert">This room cannot be booked. Choose another available room.</p> : <>
        <ol className="rental-steps">{['Tenant', 'Assignment', 'Terms', 'Review'].map((s, i) =>
          <li key={s} aria-current={i === step ? 'step' : undefined}>{i + 1}. {s}</li>)}</ol>
        {step === 0 && <div className="rental-actions">
          <button aria-pressed={!existing} onClick={() => setExisting(false)}>New tenant</button>
          <button aria-pressed={existing} onClick={() => setExisting(true)}>Existing tenant</button>
        </div>}
        {step === 0 && existing ? <TenantPicker room={room} choose={t => { setTenant(t); setStep(1); }} /> :
          <form key={step} className="form-grid two" onSubmit={e => {
            e.preventDefault();
            if (step < 3) setStep(step + 1);
            else if (!mutation.isPending) mutation.mutate();
          }}>
            {step === 0 && <TenantFields draft={draft} change={setDraft} />}
            {step > 0 && <p className="form-note"><strong>{nameOf(existing && tenant ? tenant : draft)}</strong> / {existing ? tenant?.tenant_reference : draft.phone_number}<br />
              {existing && tenant?.current_building === room.building ? `Reuse the current assignment at ${room.building_code}.` :
                `${existing ? 'Assign this tenant' : 'Register and assign this tenant'} to ${room.building_code} on confirmation.`}
            </p>}
            {step === 1 && <p className="form-note">Room {room.number} is not held until you confirm the agreement. Nothing has been saved yet.</p>}
            {step === 2 && <>
              <Field label="Agreement action"><select {...bind('action')}><option value="check_in">Check in</option><option value="reserve">Reserve</option></select></Field>
              <Field label="Start date"><input required type="date" min={checkIn ? undefined : today()} max={checkIn ? today() : undefined} {...bind('start_date')} /></Field>
              <Field label="End date (inclusive)"><input required type="date" min={terms.start_date} {...bind('end_date')} /></Field>
              {checkIn && <Field label="Actual check-in date"><input required type="date" min={terms.start_date} max={terms.end_date && terms.end_date < today() ? terms.end_date : today()} {...bind('actual_start_date')} /></Field>}
              <Field label="Monthly rent (AED)"><input type="number" required min="0.01" step="0.01" {...bind('monthly_rent')} /></Field>
              <Field label="Deposit (AED)"><input type="number" required min="0" step="0.01" {...bind('deposit')} /></Field>
            </>}
            {step === 3 && <div className="form-note">
              <strong>Confirm {label} / {terms.start_date} to {terms.end_date}</strong>
              <p>{amount(terms.monthly_rent)} monthly / {amount(terms.deposit)} deposit</p>
              {checkIn ? `Rent charges begin ${terms.actual_start_date}. Record payment separately after check-in.` : 'Reserve immediately. No rent is charged until check-in.'}
            </div>}
            <div className="form-actions">
              {step > 0 && <button type="button" className="button ghost" disabled={mutation.isPending} onClick={() => { mutation.reset(); setStep(step - 1); }}>Back</button>}
              <button className="button primary" type="submit" disabled={mutation.isPending || (conflict && query.isFetching)}>
                {mutation.isPending ? 'Saving...' : step === 3 ? `Confirm ${label}` : 'Continue'}
              </button>
            </div>
          </form>}
      </>}
    </section>}
  </QueryState>;
}
