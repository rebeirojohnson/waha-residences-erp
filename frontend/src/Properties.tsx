import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router-dom";
import { api, json, queryString, thisMonth, type Page } from "./api";
import type { Building, Dashboard, Maintenance, Manager, Room } from "./types";
import {
  Badge, ErrorMessage, Field, Filters, FormActions, ManagerOnly, Modal, PageHeader,
  Pagination, QueryState, useAuth, useBuildings, useParam,
} from "./ui";
import "./properties.css";

type InventoryRoom = Room & { building_status: Building["operational_status"] };
type Repair = Maintenance & { started_at: string | null; completed_at: string | null };
type BuildingStats = Dashboard & { id: number; unresolvedMaintenance: number };
type Report = { month: string; buildings: BuildingStats[] };
const priorities = ["urgent", "high", "medium", "low"];
const roomStates = ["available", "occupied", "reserved", "under_maintenance"] as const;
const currency = new Intl.NumberFormat("en-AE", { style: "currency", currency: "AED" });
const dubaiTime = new Intl.DateTimeFormat("en-AE", {
  dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Dubai",
});
const amount = (value: string | null) => value === null ? "Not recorded" : currency.format(Number(value));
const managerName = (m: Manager) => m.full_name ? `${m.full_name} (${m.username})` : m.username;

function useList<T>(resource: string, params: Record<string, string | number>) {
  return useQuery({
    queryKey: [resource, "list", params],
    queryFn: ({ signal }) => api<Page<T>>(`/api/${resource}/${queryString(params)}`, { signal }),
  });
}

function BuildingSelect({ value, change }: { value: string; change: (id: string) => void }) {
  const buildings = useBuildings();
  if (buildings.error) return <ErrorMessage error={buildings.error} />;
  return <select aria-label="Building" value={value} onChange={e => change(e.target.value)}>
    <option value="">All buildings</option>
    {buildings.data?.results.map(b => <option key={b.id} value={b.id}>{b.code} / {b.name}</option>)}
  </select>;
}

function Metrics({ stats: s, month }: { stats: BuildingStats; month: string }) {
  const rooms = `/rooms?building=${s.id}`;
  const finance = `/finance?building=${s.id}`;
  return <>
    <dl>
      <div><dt>Occupancy</dt><dd>{s.occupancyPercent}%</dd></div>
      <div><dt>Capacity</dt><dd><Link to={rooms}>{s.totalRooms} rooms</Link></dd></div>
      {roomStates.map(state => <div key={state}>
        <dt><Link to={`${rooms}&status=${state}`}>{state.replaceAll("_", " ")}</Link></dt>
        <dd>{state === "under_maintenance" ? s.underMaintenance : s[state]}</dd>
      </div>)}
      <div><dt><Link to={`/maintenance?building=${s.id}&unresolved=true`}>Unresolved repairs</Link></dt><dd>{s.unresolvedMaintenance}</dd></div>
      <div><dt><Link to={`${finance}&payment_status=outstanding`}>Outstanding today</Link></dt><dd>{amount(s.currentOutstanding)}</dd></div>
      <div><dt><Link to={`${finance}&payment_status=overdue`}>Overdue now</Link></dt><dd>{amount(s.overdue)}</dd></div>
    </dl>
    <strong>{month}</strong>
    <dl>
      <div><dt><Link to={`${finance}&month=${month}&tab=expected`}>Expected rent</Link></dt><dd>{amount(s.expectedRent)}</dd></div>
      <div><dt><Link to={`${finance}&month=${month}&tab=payments`}>Collections</Link></dt><dd>{amount(s.collections)}</dd></div>
      <div><dt><Link to={`/expenses?building=${s.id}&month=${month}`}>Expenses</Link></dt><dd>{amount(s.expenses)}</dd></div>
      <div><dt>Est. cash profit</dt><dd>{amount(s.estimatedCashOperatingProfit)}</dd></div>
    </dl>
  </>;
}

export function BuildingsPage() {
  const owner = useAuth().user?.role === "owner";
  const [search, setSearch] = useParam("search");
  const [status, setStatus] = useParam("status");
  const [manager, setManager] = useParam("manager");
  const [month, setMonth] = useParam("month", thisMonth());
  const [page] = useParam("page", "1");
  const [editing, setEditing] = useState<Building | null>(null);
  const buildings = useList<Building>("buildings", { search, status, manager, page });
  const managers = useQuery({
    queryKey: ["managers", "active"], enabled: owner,
    queryFn: () => api<Page<Manager>>("/api/managers/?page_size=100"),
  });
  const report = useQuery({
    queryKey: ["building-report", month],
    queryFn: ({ signal }) => api<Report>(`/api/reporting/buildings/${queryString({ month })}`, { signal }),
    refetchInterval: 30000,
  });
  return <main className="page properties">
    <PageHeader eyebrow="Property portfolio" title="Buildings" detail="Current room mix and balances, with cash activity for the selected month." />
    <Filters>
      <input type="search" aria-label="Search buildings" placeholder="Code, name or address" value={search} onChange={e => setSearch(e.target.value)} />
      <select aria-label="Operating status" value={status} onChange={e => setStatus(e.target.value)}>
        <option value="">All statuses</option><option value="active">Active</option><option value="shutdown">Shutdown</option>
      </select>
      {owner && <select aria-label="Manager" value={manager} onChange={e => setManager(e.target.value)}>
        <option value="">All managers</option>
        {managers.data?.results.map(m => <option key={m.id} value={m.id}>{managerName(m)}</option>)}
      </select>}
      <input aria-label="Report month" type="month" value={month} onChange={e => setMonth(e.target.value)} />
      <Link to="/buildings">Reset filters</Link>
    </Filters>
    {managers.error && <ErrorMessage error={managers.error} />}
    {report.error && <><ErrorMessage error={report.error} /><button onClick={() => report.refetch()}>Retry metrics</button></>}
    <QueryState loading={buildings.isLoading} error={buildings.error} empty={!buildings.data?.count}>
      <div className="card-grid">{buildings.data?.results.map(b => {
        const stats = report.data?.buildings.find(row => row.id === b.id);
        return <article className="property-card" key={b.id}>
          <header><span>{b.code}</span><Badge value={b.operational_status} /></header>
          <h2>{b.name}</h2>
          <p>{b.address} <a href={`https://maps.google.com/?q=${b.latitude},${b.longitude}`} target="_blank" rel="noreferrer">Map</a></p>
          <div>Manager: <strong>{managerName(b.manager)}</strong></div>
          <footer>
            <Link to={`/rooms?building=${b.id}`}>View rooms</Link>
            {owner && <button className="text-button" onClick={() => setEditing(b)}>Reassign</button>}
          </footer>
          {stats && report.data && !report.error ? <Metrics stats={stats} month={report.data.month} /> : <p>{report.isLoading ? "Loading metrics..." : "Metrics unavailable"}</p>}
        </article>;
      })}</div>
      <Pagination page={buildings.data} />
    </QueryState>
    {owner && editing && <AssignmentModal building={editing} managers={managers.data?.results ?? []} close={() => setEditing(null)} />}
  </main>;
}

function AssignmentModal({ building, managers, close }: { building: Building; managers: Manager[]; close: () => void }) {
  const qc = useQueryClient();
  const [managerId, setManagerId] = useState("");
  const choices = managers.filter(m => m.id !== building.manager.id);
  const selected = choices.find(m => String(m.id) === managerId);
  const mutation = useMutation({
    mutationFn: () => api(`/api/buildings/${building.id}/assignment/`, json("PATCH", {
      managerId: Number(managerId), previousManagerId: building.manager.id,
    })),
    onSuccess: close,
    onSettled: () => qc.invalidateQueries(),
  });
  const cancel = () => { if (!mutation.isPending) close(); };
  return <Modal title={`Reassign ${building.name}`} onClose={cancel}>
    <form className="form-grid" onSubmit={e => { e.preventDefault(); if (selected && !mutation.isPending) mutation.mutate(); }}>
      <Field label="New manager"><select required value={managerId} disabled={mutation.isPending} onChange={e => setManagerId(e.target.value)}>
        <option value="">{choices.length ? "Select manager" : "No other active managers"}</option>
        {choices.map(m => <option key={m.id} value={m.id}>{managerName(m)}</option>)}
      </select></Field>
      <p className="form-note" aria-live="polite">{managerName(building.manager)} will immediately lose access to {building.code} and its records. {selected && `${managerName(selected)} will gain access.`}</p>
      {selected && <label key={selected.id} className="check-field"><input type="checkbox" required />Confirm transfer to {managerName(selected)}</label>}
      {mutation.error && <ErrorMessage error={mutation.error} />}
      <FormActions label="Confirm reassignment" pending={mutation.isPending} onCancel={cancel} />
    </form>
  </Modal>;
}

export function RoomsPage() {
  const [building, setBuilding] = useParam("building");
  const [floor, setFloor] = useParam("floor");
  const [status, setStatus] = useParam("status");
  const [search, setSearch] = useParam("search");
  const [page] = useParam("page", "1");
  const [repair, setRepair] = useState<InventoryRoom | null>(null);
  const rooms = useList<InventoryRoom>("rooms", { building, floor, status, search, page });
  return <main className="page properties">
    <PageHeader eyebrow="Inventory" title="Rooms" detail="Available rooms have no active rental, reservation or blocking repair." />
    <Filters>
      <BuildingSelect value={building} change={setBuilding} />
      <input aria-label="Floor" type="number" min="-10" max="200" placeholder="Floor" value={floor} onChange={e => setFloor(e.target.value)} />
      <select aria-label="Room status" value={status === "vacant" ? "available" : status} onChange={e => setStatus(e.target.value)}>
        <option value="">All room states</option>
        {roomStates.map(s => <option key={s} value={s}>{s.replaceAll("_", " ")}</option>)}
      </select>
      <input aria-label="Room number" type="search" placeholder="Room number" value={search} onChange={e => setSearch(e.target.value)} />
      <Link to="/rooms">Reset filters</Link>
    </Filters>
    <QueryState loading={rooms.isLoading} error={rooms.error} empty={!rooms.data?.count}>
      <div className="room-grid">{rooms.data?.results.map(r => <article key={r.id}>
        <span>{r.building_code} / Floor {r.floor}</span><strong>{r.number}</strong><Badge value={r.status} />
        <footer>
          {r.building_status === "shutdown" ? <Badge value="shutdown" /> : <ManagerOnly>
            {r.status === "available" && <Link to={`/onboard?room=${r.id}`}>Onboard tenant</Link>}
            <button className="text-button" onClick={() => setRepair(r)}>Open request</button>
          </ManagerOnly>}
          <Link to={`/agreements?room=${r.id}`}>View history</Link>
          <Link to={`/maintenance?room=${r.id}`}>Maintenance</Link>
        </footer>
      </article>)}</div>
      <Pagination page={rooms.data} />
    </QueryState>
    {repair && <ManagerOnly><RequestModal initialRoom={repair} close={() => setRepair(null)} /></ManagerOnly>}
  </main>;
}

function FlagFilter({ name, label, yes, no }: { name: string; label: string; yes: string; no: string }) {
  const [value, change] = useParam(name);
  return <select aria-label={label} value={value} onChange={e => change(e.target.value)}>
    <option value="">{label}</option><option value="true">{yes}</option><option value="false">{no}</option>
  </select>;
}

export function MaintenancePage() {
  const [building, setBuilding] = useParam("building");
  const [room, setRoom] = useParam("room");
  const [status, setStatus] = useParam("status");
  const [priority, setPriority] = useParam("priority");
  const [search, setSearch] = useParam("search");
  const [blocking] = useParam("blocking");
  const [unresolved] = useParam("unresolved");
  const [important] = useParam("important");
  const [page] = useParam("page", "1");
  const [adding, setAdding] = useState(false);
  const [updated, setUpdated] = useState<Repair | null>(null);
  const [action, setAction] = useState<{ repair: Repair; kind: "start" | "complete" } | null>(null);
  const requests = useList<Repair>("maintenance-requests", { building, room, status, priority, search, blocking, unresolved, important, page });
  const selected = useQuery({
    queryKey: ["rooms", "detail", room], enabled: /^[0-9]{1,19}$/.test(room),
    queryFn: ({ signal }) => api<InventoryRoom>(`/api/rooms/${room}/`, { signal }),
  });
  return <main className="page properties">
    <PageHeader eyebrow="Facilities queue" title="Maintenance" detail="Times in Dubai. Only positive actual costs post an expense."
      action={<ManagerOnly><button className="button primary" disabled={!!room && (!selected.data || selected.isError || selected.data.building_status === "shutdown")} onClick={() => setAdding(true)}>Open request</button></ManagerOnly>} />
    <Filters>
      {room ? <button className="button ghost" onClick={() => setRoom("")}>{selected.data && !selected.error ? `${selected.data.building_code} / Room ${selected.data.number}` : "Room filter"} (clear)</button>
        : <BuildingSelect value={building} change={setBuilding} />}
      <input type="search" aria-label="Search requests" placeholder="Reference, room, work or team" value={search} onChange={e => setSearch(e.target.value)} />
      <select aria-label="Request status" value={status} onChange={e => setStatus(e.target.value)}>
        <option value="">All states</option><option value="open">Open</option><option value="in_progress">In progress</option><option value="completed">Completed</option>
      </select>
      <select aria-label="Priority" value={priority} onChange={e => setPriority(e.target.value)}>
        <option value="">All priorities</option>{priorities.map(p => <option key={p}>{p}</option>)}
      </select>
      <FlagFilter name="unresolved" label="Any resolution" yes="Unresolved" no="Resolved" />
      <FlagFilter name="important" label="Any urgency" yes="High or urgent" no="Low or medium" />
      <FlagFilter name="blocking" label="Any room impact" yes="Blocking" no="Non-blocking" />
      <Link to="/maintenance">Reset filters</Link>
    </Filters>
    {selected.error && <ErrorMessage error={selected.error} />}
    {updated && <div className="repair-notice" role="status">
      <span>{updated.request_reference} is now {updated.status.replaceAll("_", " ")}.</span>
      {updated.expense_id && <Link to={`/expenses?maintenance_request=${updated.id}`}>View linked expense ({amount(updated.actual_cost)})</Link>}
      <button className="text-button" onClick={() => setUpdated(null)}>Dismiss</button>
    </div>}
    <QueryState loading={requests.isLoading} error={requests.error} empty={!requests.data?.count}>
      <div className="maintenance-grid">{requests.data?.results.map(r => <article key={r.id} className="maintenance-card">
        <header><Badge value={r.priority} /><Badge value={r.status} /></header>
        <span>{r.request_reference}</span>
        <h2><Link to={`/maintenance?room=${r.room}`}>{r.building_code} / Room {r.room_number}</Link></h2>
        <p className="repair-description">{r.description}</p>
        <dl>
          <div><dt>Assignee</dt><dd>{r.assignee || "Unassigned"}</dd></div>
          <div><dt>Room impact</dt><dd>{r.blocks_room ? r.status === "completed" ? "Block released" : "Blocks room" : "No block"}</dd></div>
          <div><dt>Estimate</dt><dd>{amount(r.estimated_cost)}</dd></div>
          <div><dt>Actual</dt><dd>{amount(r.actual_cost)}</dd></div>
          <div><dt>Opened</dt><dd>{dubaiTime.format(new Date(r.created_at))}</dd></div>
          {r.started_at && <div><dt>Started</dt><dd>{dubaiTime.format(new Date(r.started_at))}</dd></div>}
          {r.completed_at && <div><dt>Completed</dt><dd>{dubaiTime.format(new Date(r.completed_at))}</dd></div>}
        </dl>
        <footer>
          <ManagerOnly>
            {r.status === "open" && <button onClick={() => setAction({ repair: r, kind: "start" })}>Start work</button>}
            {r.status !== "completed" && <button onClick={() => setAction({ repair: r, kind: "complete" })}>Complete</button>}
          </ManagerOnly>
          {r.expense_id && <Link to={`/expenses?maintenance_request=${r.id}`}>Expense #{r.expense_id}</Link>}
          <Link to={`/agreements?room=${r.room}`}>Room history</Link>
        </footer>
      </article>)}</div>
      <Pagination page={requests.data} />
    </QueryState>
    <ManagerOnly>
      {adding && <RequestModal initialRoom={selected.data} initialBuilding={building} close={() => setAdding(false)} />}
      {action && <ActionModal {...action} close={() => setAction(null)} notify={setUpdated} />}
    </ManagerOnly>
  </main>;
}

function ActionModal({ repair, kind, close, notify }: {
  repair: Repair; kind: "start" | "complete"; close: () => void; notify: (repair: Repair) => void;
}) {
  const qc = useQueryClient();
  const [cost, setCost] = useState("");
  const completing = kind === "complete";
  const mutation = useMutation({
    mutationFn: () => api<Repair>(`/api/maintenance-requests/${repair.id}/${kind}/`, json("POST", completing ? { actual_cost: cost } : {})),
    onSuccess: result => { notify(result); close(); },
    onSettled: () => qc.invalidateQueries(),
  });
  const cancel = () => { if (!mutation.isPending) close(); };
  return <Modal title={completing ? "Complete request" : "Start work"} onClose={cancel}>
    <form className="form-grid" onSubmit={e => { e.preventDefault(); if (!mutation.isPending) mutation.mutate(); }}>
      <strong>{repair.request_reference} / {repair.building_code} / Room {repair.room_number}</strong>
      <p className="repair-description">{repair.description}</p>
      {completing ? <>
        <p>Estimate: {amount(repair.estimated_cost)}</p>
        <Field label="Actual cost (AED)"><input type="number" required min="0" max="9999999999.99" step="0.01" value={cost} onChange={e => setCost(e.target.value)} /></Field>
        <p aria-live="polite" className="form-note">{repair.blocks_room && "Completion releases the room block. "}
          {cost === "" ? "Enter zero if no cost was incurred." : Number(cost) > 0 ? `Post one linked expense for ${amount(cost)}.` : "No expense will be posted."} Completion is final.</p>
      </> : <p className="form-note">Move this request to in progress? This does not affect availability or post any expense.</p>}
      {mutation.error && <ErrorMessage error={mutation.error} />}
      <FormActions label={completing ? "Confirm completion" : "Confirm start"} pending={mutation.isPending} onCancel={cancel} />
    </form>
  </Modal>;
}

function RoomPicker({ initialBuilding, choose }: { initialBuilding: string; choose: (r: InventoryRoom) => void }) {
  const [building, setBuilding] = useState(initialBuilding);
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const rooms = useList<InventoryRoom>("rooms", { building, search, page, page_size: 10 });
  return <div className="form-grid">
    <BuildingSelect value={building} change={id => { setPage(1); setBuilding(id); }} />
    <Field label="Search room number"><input type="search" value={search} onChange={e => { setPage(1); setSearch(e.target.value); }} /></Field>
    <QueryState loading={rooms.isLoading} error={rooms.error} empty={!rooms.data?.count}>
      <div className="repair-picker">{rooms.data?.results.map(r => <button key={r.id} className="button ghost" disabled={r.building_status === "shutdown"} onClick={() => choose(r)}>
        {r.building_code} / Room {r.number} <Badge value={r.building_status === "shutdown" ? "shutdown" : r.status} />
      </button>)}</div>
      <div className="form-actions">
        <button className="button ghost" disabled={!rooms.data?.previous} onClick={() => setPage(page - 1)}>Previous</button>
        <span aria-live="polite">Page {page}</span>
        <button className="button ghost" disabled={!rooms.data?.next} onClick={() => setPage(page + 1)}>Next</button>
      </div>
    </QueryState>
  </div>;
}

function RequestModal({ initialRoom, initialBuilding = "", close }: { initialRoom?: InventoryRoom; initialBuilding?: string; close: () => void }) {
  const [room, setRoom] = useState(initialRoom);
  const [block, setBlock] = useState(false);
  const navigate = useNavigate();
  const qc = useQueryClient();
  const mutation = useMutation({
    mutationFn: (form: FormData) => api<Repair>("/api/maintenance-requests/", json("POST", {
      room_id: room?.id, description: form.get("description"), assignee: form.get("assignee"),
      priority: form.get("priority"), estimated_cost: form.get("estimate") || null, blocks_room: block,
    })),
    onSuccess: created => { close(); navigate(`/maintenance?room=${created.room}`); },
    onSettled: () => qc.invalidateQueries(),
  });
  const cancel = () => { if (!mutation.isPending) close(); };
  if (!room) return <Modal title="Choose a room" onClose={cancel}><RoomPicker initialBuilding={initialBuilding} choose={setRoom} /></Modal>;
  return <Modal title="Open maintenance request" onClose={cancel}>
    <form className="form-grid two" onSubmit={e => { e.preventDefault(); if (!mutation.isPending) mutation.mutate(new FormData(e.currentTarget)); }}>
        <p className="form-note">{room.building_code} / Room {room.number} / {room.status.replaceAll("_", " ")}</p>
      <Field label="Priority"><select name="priority" defaultValue="medium">{priorities.map(p => <option key={p}>{p}</option>)}</select></Field>
      <Field label="Assignee/team"><input name="assignee" maxLength={150} /></Field>
      <Field label="Estimated cost (AED)"><input name="estimate" type="number" min="0" max="9999999999.99" step="0.01" /></Field>
      <Field label="Description"><textarea name="description" required maxLength={1000} rows={4} /></Field>
      <label className="check-field"><input type="checkbox" checked={block} onChange={e => setBlock(e.target.checked)} />
        <span><strong>Block this room</strong><small>Prevents new reservations and check-ins until completion. Leave unchecked for ordinary repairs.</small></span>
      </label>
      {block && <p className="form-note" role="status">
        {room.status === "occupied" ? "Check out the active agreement first." : room.status === "reserved" ? "Cancel the reservation first." : room.status === "under_maintenance" ? "A repair already blocks this room." : "This will make the room unavailable."}
        {" "}<Link to={`/agreements?room=${room.id}`}>Room history</Link>
      </p>}
      {mutation.error && <ErrorMessage error={mutation.error} />}
      <FormActions label={block ? "Confirm room block" : "Open request"} pending={mutation.isPending} onCancel={cancel} />
    </form>
  </Modal>;
}
