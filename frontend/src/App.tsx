import { FormEvent, ReactNode, createContext, useContext, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { NavLink, Navigate, Outlet, Route, Routes, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { ApiError, Page, api, bootstrapCsrf, json, money, queryString, shortDate, thisMonth, today } from "./api";
import type { Agreement, Assignment, Building, Category, Charge, Dashboard, Expense, Maintenance, Manager, Room, Tenant, User } from "./types";

type AuthValue = { user: User | null; loading: boolean; setUser: (user: User | null) => void };
const AuthContext = createContext<AuthValue>({ user: null, loading: true, setUser: () => undefined });
const useAuth = () => useContext(AuthContext);

function errorText(error: unknown) {
  if (!(error instanceof ApiError)) return error instanceof Error ? error.message : "Something went wrong.";
  if (error.body.detail) return String(error.body.detail);
  const first = Object.values(error.body)[0];
  return Array.isArray(first) ? String(first[0]) : String(first ?? error.message);
}

function App() {
  const [user, setUser] = useState<User | null>(null);
  const me = useQuery({
    queryKey: ["me"],
    queryFn: async () => {
      await bootstrapCsrf();
      return api<{ user: User }>("/api/auth/me/");
    },
    retry: false,
  });
  const resolvedUser = user ?? me.data?.user ?? null;
  return (
    <AuthContext.Provider value={{ user: resolvedUser, loading: me.isLoading, setUser }}>
      <Routes>
        <Route path="/login" element={resolvedUser ? <Navigate to="/" replace /> : <LoginPage />} />
        <Route element={<ProtectedLayout />}>
          <Route index element={<DashboardPage />} />
          <Route path="buildings" element={<BuildingsPage />} />
          <Route path="rooms" element={<RoomsPage />} />
          <Route path="tenants" element={<TenantsPage />} />
          <Route path="agreements" element={<AgreementsPage />} />
          <Route path="finance" element={<FinancePage />} />
          <Route path="expenses" element={<ExpensesPage />} />
          <Route path="maintenance" element={<MaintenancePage />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </AuthContext.Provider>
  );
}

function LoginPage() {
  const { setUser } = useAuth();
  const navigate = useNavigate();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const login = useMutation({
    mutationFn: () => api<{ user: User }>("/api/auth/login/", json("POST", { username, password })),
    onSuccess: ({ user }) => { setUser(user); navigate("/"); },
  });
  return (
    <main className="login-shell">
      <section className="login-story">
        <div><p className="eyebrow">Waha Residences</p><h1>Every residence.<br />One clear view.</h1></div>
        <p>Operations, rent, repairs and portfolio performance in a single workspace.</p>
      </section>
      <section className="login-panel">
        <form className="login-form" onSubmit={(event) => { event.preventDefault(); login.mutate(); }}>
          <div><p className="eyebrow">Secure workspace</p><h2>Welcome back</h2><p className="muted">Sign in with your owner or manager account.</p></div>
          <Field label="Username"><input autoFocus autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} required /></Field>
          <Field label="Password"><input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required /></Field>
          {login.error && <ErrorMessage error={login.error} />}
          <button className="button primary wide" disabled={login.isPending}>{login.isPending ? "Signing in…" : "Sign in"}</button>
        </form>
      </section>
    </main>
  );
}

const nav = [
  ["/", "Overview", "01"], ["/buildings", "Buildings", "02"], ["/rooms", "Rooms", "03"],
  ["/tenants", "Tenants", "04"], ["/agreements", "Agreements", "05"], ["/finance", "Rent & payments", "06"],
  ["/expenses", "Expenses", "07"], ["/maintenance", "Maintenance", "08"],
];

function ProtectedLayout() {
  const { user, loading, setUser } = useAuth();
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  if (loading) return <FullPageState text="Opening your workspace…" />;
  if (!user) return <Navigate to="/login" replace />;
  const logout = async () => { await api("/api/auth/logout/", json("POST")); queryClient.clear(); setUser(null); };
  return (
    <div className="app-shell">
      <aside className={`sidebar ${open ? "open" : ""}`}>
        <div className="brand"><span className="brand-mark">W</span><div><strong>Waha</strong><small>Residences ERP</small></div></div>
        <nav>{nav.map(([to, label, number]) => <NavLink key={to} to={to} end={to === "/"} onClick={() => setOpen(false)}><span>{number}</span>{label}</NavLink>)}</nav>
        <div className="sidebar-foot"><span className="role-pill">{user.role}</span><strong>{user.firstName || user.username} {user.lastName}</strong><small>{user.email}</small><button className="text-button" onClick={logout}>Sign out</button></div>
      </aside>
      {open && <button className="backdrop" aria-label="Close menu" onClick={() => setOpen(false)} />}
      <section className="app-main">
        <header className="topbar"><button className="menu-button" onClick={() => setOpen(true)}>Menu</button><div><span className="live-dot" /> Live portfolio data</div><span>{new Intl.DateTimeFormat("en-AE", { weekday: "short", day: "2-digit", month: "short" }).format(new Date())}</span></header>
        <Outlet />
      </section>
    </div>
  );
}

function PageHeader({ eyebrow, title, detail, action }: { eyebrow: string; title: string; detail?: string; action?: ReactNode }) {
  return <header className="page-header"><div><p className="eyebrow">{eyebrow}</p><h1>{title}</h1>{detail && <p className="page-detail">{detail}</p>}</div>{action}</header>;
}
function Field({ label, children }: { label: string; children: ReactNode }) { return <label className="field"><span>{label}</span>{children}</label>; }
function ErrorMessage({ error }: { error: unknown }) { return <div className="error-box" role="alert">{errorText(error)}</div>; }
function FullPageState({ text }: { text: string }) { return <main className="full-state"><span className="loader" /><p>{text}</p></main>; }
function QueryState({ loading, error, empty, children }: { loading: boolean; error: unknown; empty?: boolean; children: ReactNode }) {
  if (loading) return <div className="panel state-panel"><span className="loader" /> Loading current records…</div>;
  if (error) return <div className="panel state-panel"><ErrorMessage error={error} /></div>;
  if (empty) return <div className="panel state-panel"><strong>No records found</strong><span>Adjust the filters or add the first record.</span></div>;
  return <>{children}</>;
}
function Badge({ value }: { value: string }) { return <span className={`badge ${value}`}>{value.replaceAll("_", " ")}</span>; }
function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  return <div className="modal-layer"><button className="modal-backdrop" onClick={onClose} aria-label="Close" /><section className="modal"><header><div><p className="eyebrow">Waha workflow</p><h2>{title}</h2></div><button className="icon-button" onClick={onClose}>×</button></header>{children}</section></div>;
}
function Filters({ children }: { children: ReactNode }) { return <div className="filters">{children}</div>; }
function useParam(name: string, fallback = "") {
  const [params, setParams] = useSearchParams();
  return [params.get(name) ?? fallback, (value: string) => { const next = new URLSearchParams(params); value ? next.set(name, value) : next.delete(name); next.delete("page"); setParams(next); }] as const;
}

function DashboardPage() {
  const { user } = useAuth();
  const [month, setMonth] = useParam("month", thisMonth());
  const report = useQuery({ queryKey: ["dashboard", month], queryFn: () => api<Dashboard>(`/api/reporting/dashboard/${queryString({ month })}`), refetchInterval: 30_000 });
  const alerts = useQuery({ queryKey: ["alerts"], queryFn: () => api<Record<string, unknown>>("/api/reporting/alerts/"), refetchInterval: 30_000 });
  const comparison = useQuery({
    queryKey: ["building-report", month],
    queryFn: () => api<{ month: string; buildings: Array<Dashboard & { id: number; code: string; name: string; manager: { name: string }; unresolvedMaintenance: number }> }>(`/api/reporting/buildings/${queryString({ month })}`),
    enabled: user?.role === "owner",
    refetchInterval: 30_000,
  });
  const cards = report.data ? [
    ["Occupancy", `${report.data.occupancyPercent}%`, `${report.data.occupied} of ${report.data.totalRooms} rooms`],
    ["Available", String(report.data.available), `${report.data.reserved} reserved`],
    ["Collections", money(report.data.collections), `Expected ${money(report.data.expectedRent)}`],
    ["Outstanding", money(report.data.currentOutstanding), `${money(report.data.overdue)} overdue`],
    ["Expenses", money(report.data.expenses), `For ${month}`],
    ["Cash profit", money(report.data.estimatedCashOperatingProfit), "Collections less expenses"],
  ] : [];
  return <main className="page"><PageHeader eyebrow={`${user?.role} workspace`} title={user?.role === "owner" ? "Portfolio at a glance" : "Today’s operating picture"} detail="Live building, rental and financial performance." action={<input className="month-input" type="month" value={month} onChange={(e) => setMonth(e.target.value)} />} />
    <QueryState loading={report.isLoading} error={report.error}>
      <div className="metric-grid">{cards.map(([label, value, sub], i) => <article className={`metric-card ${i === 0 ? "accent" : ""}`} key={label}><span>{label}</span><strong>{value}</strong><small>{sub}</small></article>)}</div>
      <div className="dashboard-grid"><section className="panel"><PanelTitle title="Room mix" detail="Current operational state" /><div className="room-mix">{[["Occupied", report.data?.occupied], ["Available", report.data?.available], ["Reserved", report.data?.reserved], ["Maintenance", report.data?.underMaintenance]].map(([label, value]) => <div key={String(label)}><span className={`mix-dot ${String(label).toLowerCase()}`} /><strong>{value}</strong><small>{label}</small></div>)}</div></section>
      <section className="panel"><PanelTitle title="Action signals" detail="Requires attention" /><QueryState loading={alerts.isLoading} error={alerts.error}><AlertSummary data={alerts.data ?? {}} /></QueryState></section></div>
      {user?.role === "owner" && <section className="comparison-section"><PanelTitle title="Building comparison" detail="Current ownership and operating performance" /><QueryState loading={comparison.isLoading} error={comparison.error} empty={!comparison.data?.buildings.length}><div className="panel table-wrap"><table><thead><tr><th>Building</th><th>Manager</th><th>Occupancy</th><th>Available</th><th>Collections</th><th>Overdue</th><th>Open repairs</th></tr></thead><tbody>{comparison.data?.buildings.map((building) => <tr key={building.id}><td><strong>{building.code}</strong><small>{building.name}</small></td><td>{building.manager.name}</td><td>{building.occupancyPercent}%<small>{building.occupied}/{building.totalRooms} rooms</small></td><td>{building.available}</td><td>{money(building.collections)}</td><td className={Number(building.overdue) > 0 ? "danger-text" : ""}>{money(building.overdue)}</td><td>{building.unresolvedMaintenance}</td></tr>)}</tbody></table></div></QueryState></section>}
    </QueryState>
  </main>;
}
function PanelTitle({ title, detail, action }: { title: string; detail?: string; action?: ReactNode }) { return <header className="panel-title"><div><h2>{title}</h2>{detail && <p>{detail}</p>}</div>{action}</header>; }
function AlertSummary({ data }: { data: Record<string, unknown> }) {
  const entries = Object.entries(data)
    .filter(([, value]) => typeof value === "object" && value !== null && "count" in value)
    .slice(0, 5);
  if (!entries.length) return <p className="muted">No urgent alerts in your current scope.</p>;
  return <div className="alert-list">{entries.map(([key, value]) => <div key={key}><span>{key.replace(/([A-Z])/g, " $1")}</span><strong>{String((value as { count: number }).count)}</strong></div>)}</div>;
}

function BuildingsPage() {
  const { user } = useAuth(); const [search, setSearch] = useParam("search"); const [status, setStatus] = useParam("status"); const [editing, setEditing] = useState<Building | null>(null);
  const buildings = useQuery({ queryKey: ["buildings", search, status], queryFn: () => api<Page<Building>>(`/api/buildings/${queryString({ search, status })}`) });
  return <main className="page"><PageHeader eyebrow="Property portfolio" title="Buildings" detail="Current assignments, status and location." />
    <Filters><input placeholder="Search code, name or address" value={search} onChange={(e) => setSearch(e.target.value)} /><select value={status} onChange={(e) => setStatus(e.target.value)}><option value="">All statuses</option><option value="active">Active</option><option value="shutdown">Shutdown</option></select></Filters>
    <QueryState loading={buildings.isLoading} error={buildings.error} empty={!buildings.data?.count}><div className="card-grid">{buildings.data?.results.map((building) => <article className="property-card" key={building.id}><header><span>{building.code}</span><Badge value={building.operational_status} /></header><h2>{building.name}</h2><p>{building.address}</p><dl><div><dt>Manager</dt><dd>{building.manager.full_name || building.manager.username}</dd></div><div><dt>Coordinates</dt><dd><a href={`https://maps.google.com/?q=${building.latitude},${building.longitude}`} target="_blank">View map</a></dd></div></dl><footer><NavLink to={`/rooms?building=${building.id}`}>View rooms</NavLink>{user?.role === "owner" && <button className="text-button" onClick={() => setEditing(building)}>Reassign</button>}</footer></article>)}</div></QueryState>
    {editing && <AssignmentModal building={editing} onClose={() => setEditing(null)} />}
  </main>;
}
function AssignmentModal({ building, onClose }: { building: Building; onClose: () => void }) {
  const qc = useQueryClient(); const managers = useQuery({ queryKey: ["managers"], queryFn: () => api<Page<Manager>>("/api/managers/") }); const [managerId, setManagerId] = useState("");
  const mutation = useMutation({ mutationFn: () => api(`/api/buildings/${building.id}/assignment/`, json("PATCH", { managerId: Number(managerId) })), onSuccess: () => { qc.invalidateQueries({ queryKey: ["buildings"] }); onClose(); } });
  return <Modal title={`Reassign ${building.name}`} onClose={onClose}><form className="form-grid" onSubmit={(e) => { e.preventDefault(); mutation.mutate(); }}><p className="form-note">Access changes immediately for both managers without a new login.</p><Field label="New manager"><select value={managerId} onChange={(e) => setManagerId(e.target.value)} required><option value="">Select manager</option>{managers.data?.results.filter((m) => m.id !== building.manager.id).map((m) => <option value={m.id} key={m.id}>{m.full_name || m.username}</option>)}</select></Field>{mutation.error && <ErrorMessage error={mutation.error} />}<FormActions onCancel={onClose} pending={mutation.isPending} label="Confirm reassignment" /></form></Modal>;
}

function RoomsPage() {
  const [building, setBuilding] = useParam("building"); const [floor, setFloor] = useParam("floor"); const [status, setStatus] = useParam("status"); const [search, setSearch] = useParam("search");
  const buildings = useBuildings(); const rooms = useQuery({ queryKey: ["rooms", building, floor, status, search], queryFn: () => api<Page<Room>>(`/api/rooms/${queryString({ building, floor, status, search })}`) });
  return <main className="page"><PageHeader eyebrow="Inventory" title="Rooms" detail="Availability is derived from rentals and blocking repairs." /><Filters><select value={building} onChange={(e) => setBuilding(e.target.value)}><option value="">All buildings</option>{buildings.data?.results.map((b) => <option key={b.id} value={b.id}>{b.code}</option>)}</select><input type="number" placeholder="Floor" value={floor} onChange={(e) => setFloor(e.target.value)} /><select value={status} onChange={(e) => setStatus(e.target.value)}><option value="">All states</option>{["available", "reserved", "occupied", "under_maintenance"].map((x) => <option value={x} key={x}>{x.replaceAll("_", " ")}</option>)}</select><input placeholder="Room number" value={search} onChange={(e) => setSearch(e.target.value)} /></Filters><QueryState loading={rooms.isLoading} error={rooms.error} empty={!rooms.data?.count}><div className="room-grid">{rooms.data?.results.map((room) => <article key={room.id}><span>{room.building_code} · Floor {room.floor}</span><strong>{room.number}</strong><Badge value={room.status} /><footer>{room.status === "available" ? <NavLink to={`/agreements?room=${room.id}`}>Onboard tenant</NavLink> : <NavLink to={`/agreements?room=${room.id}`}>View history</NavLink>}</footer></article>)}</div></QueryState></main>;
}

function TenantsPage() {
  const { user } = useAuth(); const [search, setSearch] = useParam("search"); const [adding, setAdding] = useState(false); const [assigning, setAssigning] = useState<Tenant | null>(null); const tenants = useQuery({ queryKey: ["tenants", search], queryFn: () => api<Page<Tenant>>(`/api/tenants/${queryString({ search })}`) });
  return <main className="page"><PageHeader eyebrow="Resident directory" title="Tenants" detail="Global identities with building movement history." action={<ManagerOnly><button className="button primary" onClick={() => setAdding(true)}>Register tenant</button></ManagerOnly>} /><Filters><input placeholder="Search name, phone, identity or reference" value={search} onChange={(e) => setSearch(e.target.value)} /></Filters><QueryState loading={tenants.isLoading} error={tenants.error} empty={!tenants.data?.count}><div className="panel table-wrap"><table><thead><tr><th>Tenant</th><th>Reference</th><th>Phone</th><th>Identity</th><th /></tr></thead><tbody>{tenants.data?.results.map((tenant) => <tr key={tenant.id}><td><strong>{tenant.first_name} {tenant.last_name}</strong><small>{tenant.email || "No email"}</small></td><td>{tenant.tenant_reference}</td><td>{tenant.phone_number}</td><td>{tenant.identity_type.replace("_", " ")} · {tenant.identity_number}</td><td>{user?.role === "manager" && <button className="text-button" onClick={() => setAssigning(tenant)}>Assign building</button>}</td></tr>)}</tbody></table></div></QueryState>{adding && <TenantModal onClose={() => setAdding(false)} />}{assigning && <TenantAssignModal tenant={assigning} onClose={() => setAssigning(null)} />}</main>;
}
function TenantModal({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient(); const [form, setForm] = useState({ first_name: "", last_name: "", email: "", phone_number: "+971", identity_type: "emirates_id", identity_number: "" });
  const mutation = useMutation({ mutationFn: () => api("/api/tenants/", json("POST", form)), onSuccess: () => { qc.invalidateQueries({ queryKey: ["tenants"] }); onClose(); } });
  const set = (key: string, value: string) => setForm((old) => ({ ...old, [key]: value }));
  return <Modal title="Register tenant" onClose={onClose}><form className="form-grid two" onSubmit={(e) => { e.preventDefault(); mutation.mutate(); }}><Field label="First name"><input value={form.first_name} onChange={(e) => set("first_name", e.target.value)} required /></Field><Field label="Last name"><input value={form.last_name} onChange={(e) => set("last_name", e.target.value)} required /></Field><Field label="Email"><input type="email" value={form.email} onChange={(e) => set("email", e.target.value)} /></Field><Field label="Phone (E.164)"><input value={form.phone_number} onChange={(e) => set("phone_number", e.target.value)} required /></Field><Field label="Identity type"><select value={form.identity_type} onChange={(e) => set("identity_type", e.target.value)}><option value="emirates_id">Emirates ID</option><option value="passport">Passport</option></select></Field><Field label="Identity number"><input value={form.identity_number} onChange={(e) => set("identity_number", e.target.value)} required /></Field>{mutation.error && <ErrorMessage error={mutation.error} />}<FormActions onCancel={onClose} pending={mutation.isPending} label="Create tenant" /></form></Modal>;
}
function TenantAssignModal({ tenant, onClose }: { tenant: Tenant; onClose: () => void }) {
  const qc = useQueryClient(); const buildings = useBuildings(); const [buildingId, setBuildingId] = useState("");
  const mutation = useMutation({ mutationFn: () => api(`/api/tenants/${tenant.id}/assign/`, json("POST", { buildingId: Number(buildingId) })), onSuccess: () => { qc.invalidateQueries({ queryKey: ["assignments"] }); onClose(); } });
  return <Modal title={`Assign ${tenant.first_name} ${tenant.last_name}`} onClose={onClose}><form className="form-grid" onSubmit={(e) => { e.preventDefault(); mutation.mutate(); }}><p className="form-note">The responsible manager is retained in the tenant’s movement history.</p><Field label="Building"><select value={buildingId} onChange={(e) => setBuildingId(e.target.value)} required><option value="">Select building</option>{buildings.data?.results.filter((b) => b.operational_status === "active").map((b) => <option key={b.id} value={b.id}>{b.code} · {b.name}</option>)}</select></Field>{mutation.error && <ErrorMessage error={mutation.error} />}<FormActions onCancel={onClose} pending={mutation.isPending} label="Assign tenant" /></form></Modal>;
}

function AgreementsPage() {
  const [status, setStatus] = useParam("status"); const [building, setBuilding] = useParam("building"); const [creating, setCreating] = useState(false); const buildings = useBuildings();
  const agreements = useQuery({ queryKey: ["agreements", status, building], queryFn: () => api<Page<Agreement>>(`/api/agreements/${queryString({ status, building })}`) });
  return <main className="page"><PageHeader eyebrow="Rental lifecycle" title="Agreements" detail="Reservations, active terms, renewals and preserved checkout history." action={<ManagerOnly><button className="button primary" onClick={() => setCreating(true)}>New agreement</button></ManagerOnly>} /><Filters><select value={building} onChange={(e) => setBuilding(e.target.value)}><option value="">All buildings</option>{buildings.data?.results.map((b) => <option key={b.id} value={b.id}>{b.code}</option>)}</select><select value={status} onChange={(e) => setStatus(e.target.value)}><option value="">All states</option>{["reserved", "active", "cancelled", "checked_out"].map((x) => <option key={x} value={x}>{x.replaceAll("_", " ")}</option>)}</select></Filters><QueryState loading={agreements.isLoading} error={agreements.error} empty={!agreements.data?.count}><div className="panel table-wrap"><table><thead><tr><th>Agreement</th><th>Tenant / room</th><th>Term</th><th>Monthly rent</th><th>Status</th><th /></tr></thead><tbody>{agreements.data?.results.map((a) => <AgreementRow key={a.id} agreement={a} />)}</tbody></table></div></QueryState>{creating && <AgreementModal onClose={() => setCreating(false)} />}</main>;
}
function AgreementRow({ agreement }: { agreement: Agreement }) {
  const qc = useQueryClient(); const mutation = useMutation({ mutationFn: (action: string) => api(`/api/agreements/${agreement.id}/${action}/`, json("POST", action === "renew" ? { new_end_date: window.prompt("New end date (YYYY-MM-DD)") } : {})), onSuccess: () => { qc.invalidateQueries({ queryKey: ["agreements"] }); qc.invalidateQueries({ queryKey: ["rooms"] }); } });
  const deposit = useMutation({ mutationFn: () => { const amount = window.prompt("Deposit amount (AED)", agreement.deposit); if (!amount) throw new Error("Deposit collection cancelled."); return api(`/api/agreements/${agreement.id}/deposit-transactions/`, json("POST", { transaction_type: "collected", transaction_date: today(), amount, payment_method: "bank_transfer", request_key: crypto.randomUUID() })); }, onSuccess: () => qc.invalidateQueries() });
  return <tr><td><strong>{agreement.agreement_reference}</strong><small>{agreement.building_code}</small></td><td>{agreement.tenant.first_name} {agreement.tenant.last_name}<small>Room {agreement.room_number}</small></td><td>{shortDate(agreement.start_date)}<small>to {shortDate(agreement.end_date)}</small></td><td>{money(agreement.monthly_rent)}</td><td><Badge value={agreement.status} /></td><td><div className="row-actions">{agreement.status === "reserved" && <><button onClick={() => mutation.mutate("check-in")}>Check in</button><button onClick={() => mutation.mutate("cancel")}>Cancel</button></>}{agreement.status === "active" && <><button onClick={() => mutation.mutate("renew")}>Renew</button><button onClick={() => mutation.mutate("checkout")}>Checkout</button></>}<ManagerOnly><button onClick={() => deposit.mutate()}>Deposit</button></ManagerOnly></div></td></tr>;
}
function AgreementModal({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient(); const [form, setForm] = useState({ tenant_assignment_id: "", room_id: "", start_date: today(), end_date: "", monthly_rent: "", deposit: "0", action: "reserve" });
  const assignments = useQuery({ queryKey: ["assignments"], queryFn: () => api<Page<Assignment>>("/api/tenant-assignments/?current=true&page_size=100") }); const rooms = useQuery({ queryKey: ["available-rooms"], queryFn: () => api<Page<Room>>("/api/rooms/?status=available&page_size=100") });
  const mutation = useMutation({ mutationFn: () => api("/api/agreements/", json("POST", { ...form, tenant_assignment_id: Number(form.tenant_assignment_id), room_id: Number(form.room_id) })), onSuccess: () => { qc.invalidateQueries(); onClose(); } }); const set = (key: string, value: string) => setForm((old) => ({ ...old, [key]: value }));
  return <Modal title="Reserve or check in" onClose={onClose}><form className="form-grid two" onSubmit={(e) => { e.preventDefault(); mutation.mutate(); }}><Field label="Tenant assignment"><select value={form.tenant_assignment_id} onChange={(e) => set("tenant_assignment_id", e.target.value)} required><option value="">Select tenant</option>{assignments.data?.results.map((a) => <option key={a.id} value={a.id}>{a.tenant.first_name} {a.tenant.last_name} · {a.building_code}</option>)}</select></Field><Field label="Available room"><select value={form.room_id} onChange={(e) => set("room_id", e.target.value)} required><option value="">Select room</option>{rooms.data?.results.map((r) => <option key={r.id} value={r.id}>{r.building_code} · {r.number}</option>)}</select></Field><Field label="Start date"><input type="date" value={form.start_date} onChange={(e) => set("start_date", e.target.value)} required /></Field><Field label="End date"><input type="date" value={form.end_date} onChange={(e) => set("end_date", e.target.value)} required /></Field><Field label="Monthly rent (AED)"><input type="number" min="0.01" step="0.01" value={form.monthly_rent} onChange={(e) => set("monthly_rent", e.target.value)} required /></Field><Field label="Deposit (AED)"><input type="number" min="0" step="0.01" value={form.deposit} onChange={(e) => set("deposit", e.target.value)} required /></Field><Field label="Arrival state"><select value={form.action} onChange={(e) => set("action", e.target.value)}><option value="reserve">Reserve</option><option value="check_in">Check in now</option></select></Field>{mutation.error && <ErrorMessage error={mutation.error} />}<FormActions onCancel={onClose} pending={mutation.isPending} label={form.action === "reserve" ? "Reserve room" : "Check in tenant"} /></form></Modal>;
}

function FinancePage() {
  const [month, setMonth] = useParam("month", thisMonth()); const [payment, setPayment] = useState<Charge | null>(null); const summary = useQuery({ queryKey: ["finance-summary", month], queryFn: () => api<Record<string, string>>(`/api/finance/summary/${queryString({ month })}`), refetchInterval: 30_000 }); const outstanding = useQuery({ queryKey: ["outstanding"], queryFn: () => api<Record<string, string>>("/api/finance/outstanding/"), refetchInterval: 30_000 }); const charges = useQuery({ queryKey: ["charges"], queryFn: () => api<Page<Charge>>("/api/rent-charges/?page_size=100") });
  return <main className="page"><PageHeader eyebrow="Rent ledger" title="Rent & payments" detail="Selected-month cash flow and charge-level balances." action={<input className="month-input" type="month" value={month} onChange={(e) => setMonth(e.target.value)} />} /><QueryState loading={summary.isLoading || outstanding.isLoading} error={summary.error || outstanding.error}><div className="metric-grid compact">{[["Expected", summary.data?.expectedRent], ["Collections", summary.data?.collections], ["Expenses", summary.data?.expenses], ["Cash profit", summary.data?.estimatedCashOperatingProfit], ["Outstanding", outstanding.data?.currentOutstanding], ["Overdue", outstanding.data?.overdue]].map(([label, value]) => <article className="metric-card" key={label}><span>{label}</span><strong>{money(value)}</strong></article>)}</div></QueryState><PanelTitle title="Rent charges" detail="Partial and closed-agreement payments remain collectible" /><QueryState loading={charges.isLoading} error={charges.error} empty={!charges.data?.count}><div className="panel table-wrap"><table><thead><tr><th>Charge</th><th>Room</th><th>Due</th><th>Amount</th><th>Remaining</th><th>Status</th><th /></tr></thead><tbody>{charges.data?.results.map((c) => <tr key={c.id}><td>{c.charge_reference}<small>{c.agreement_reference}</small></td><td>{c.room_number}</td><td>{shortDate(c.due_date)}</td><td>{money(c.amount)}</td><td><strong>{money(c.remaining_amount)}</strong></td><td><Badge value={c.payment_status} /></td><td>{Number(c.remaining_amount) > 0 && !c.cancelled_at && <ManagerOnly><button className="text-button" onClick={() => setPayment(c)}>Record payment</button></ManagerOnly>}</td></tr>)}</tbody></table></div></QueryState>{payment && <PaymentModal charge={payment} onClose={() => setPayment(null)} />}</main>;
}
function PaymentModal({ charge, onClose }: { charge: Charge; onClose: () => void }) { const qc = useQueryClient(); const [amount, setAmount] = useState(charge.remaining_amount); const [method, setMethod] = useState("bank_transfer"); const mutation = useMutation({ mutationFn: () => api(`/api/rent-charges/${charge.id}/payments/`, json("POST", { payment_date: today(), amount, payment_method: method, request_key: crypto.randomUUID() })), onSuccess: () => { qc.invalidateQueries(); onClose(); } }); return <Modal title="Record rent payment" onClose={onClose}><form className="form-grid" onSubmit={(e) => { e.preventDefault(); mutation.mutate(); }}><p className="form-note">{charge.charge_reference} · Remaining {money(charge.remaining_amount)}</p><Field label="Amount (AED)"><input type="number" min="0.01" max={charge.remaining_amount} step="0.01" value={amount} onChange={(e) => setAmount(e.target.value)} required /></Field><Field label="Payment method"><select value={method} onChange={(e) => setMethod(e.target.value)}><option value="bank_transfer">Bank transfer</option><option value="cash">Cash</option><option value="card">Card</option><option value="other">Other</option></select></Field>{mutation.error && <ErrorMessage error={mutation.error} />}<FormActions onCancel={onClose} pending={mutation.isPending} label="Issue receipt" /></form></Modal>; }

function ExpensesPage() { const { user } = useAuth(); const [month, setMonth] = useParam("month", thisMonth()); const [adding, setAdding] = useState(false); const expenses = useQuery({ queryKey: ["expenses", month], queryFn: () => api<Page<Expense>>(`/api/expenses/${queryString({ month })}`) }); return <main className="page"><PageHeader eyebrow="Operating costs" title="Expenses" detail="Manual and maintenance-linked building costs." action={user?.role === "manager" ? <button className="button primary" onClick={() => setAdding(true)}>Add expense</button> : undefined} /><Filters><input type="month" value={month} onChange={(e) => setMonth(e.target.value)} /></Filters><QueryState loading={expenses.isLoading} error={expenses.error} empty={!expenses.data?.count}><div className="panel table-wrap"><table><thead><tr><th>Reference</th><th>Building</th><th>Category</th><th>Date</th><th>Description</th><th>Amount</th></tr></thead><tbody>{expenses.data?.results.map((e) => <tr className={Number(e.amount) >= 5000 ? "major-row" : ""} key={e.id}><td>{e.expense_reference}{e.maintenance_request && <small>System generated</small>}</td><td>{e.building_code}</td><td>{e.category_name}</td><td>{shortDate(e.expense_date)}</td><td>{e.description}</td><td><strong>{money(e.amount)}</strong></td></tr>)}</tbody></table></div></QueryState>{adding && <ExpenseModal onClose={() => setAdding(false)} />}</main>; }
function ExpenseModal({ onClose }: { onClose: () => void }) { const qc = useQueryClient(); const buildings = useBuildings(); const categories = useQuery({ queryKey: ["categories"], queryFn: () => api<Category[]>("/api/expense-categories/") }); const [form, setForm] = useState({ building_id: "", category_id: "", expense_date: today(), amount: "", description: "" }); const set = (key: string, value: string) => setForm((old) => ({ ...old, [key]: value })); const mutation = useMutation({ mutationFn: () => api("/api/expenses/", json("POST", { ...form, building_id: Number(form.building_id), category_id: Number(form.category_id) })), onSuccess: () => { qc.invalidateQueries({ queryKey: ["expenses"] }); onClose(); } }); return <Modal title="Record operating expense" onClose={onClose}><form className="form-grid two" onSubmit={(e) => { e.preventDefault(); mutation.mutate(); }}><Field label="Building"><select value={form.building_id} onChange={(e) => set("building_id", e.target.value)} required><option value="">Select building</option>{buildings.data?.results.filter((b) => b.operational_status === "active").map((b) => <option key={b.id} value={b.id}>{b.code} · {b.name}</option>)}</select></Field><Field label="Category"><select value={form.category_id} onChange={(e) => set("category_id", e.target.value)} required><option value="">Select category</option>{categories.data?.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></Field><Field label="Expense date"><input type="date" value={form.expense_date} onChange={(e) => set("expense_date", e.target.value)} required /></Field><Field label="Amount (AED)"><input type="number" min="0.01" step="0.01" value={form.amount} onChange={(e) => set("amount", e.target.value)} required /></Field><Field label="Description"><textarea value={form.description} onChange={(e) => set("description", e.target.value)} required /></Field>{mutation.error && <ErrorMessage error={mutation.error} />}<FormActions onCancel={onClose} pending={mutation.isPending} label="Record expense" /></form></Modal>; }

function MaintenancePage() { const [status, setStatus] = useParam("status"); const [priority, setPriority] = useParam("priority"); const [adding, setAdding] = useState(false); const requests = useQuery({ queryKey: ["maintenance", status, priority], queryFn: () => api<Page<Maintenance>>(`/api/maintenance-requests/${queryString({ status, priority })}`) }); return <main className="page"><PageHeader eyebrow="Facilities queue" title="Maintenance" detail="Ordinary work, room blocks and linked actual costs." action={<ManagerOnly><button className="button primary" onClick={() => setAdding(true)}>Open request</button></ManagerOnly>} /><Filters><select value={status} onChange={(e) => setStatus(e.target.value)}><option value="">All states</option>{["open", "in_progress", "completed"].map((x) => <option key={x} value={x}>{x.replaceAll("_", " ")}</option>)}</select><select value={priority} onChange={(e) => setPriority(e.target.value)}><option value="">All priorities</option>{["urgent", "high", "medium", "low"].map((x) => <option key={x} value={x}>{x}</option>)}</select></Filters><QueryState loading={requests.isLoading} error={requests.error} empty={!requests.data?.count}><div className="maintenance-grid">{requests.data?.results.map((request) => <MaintenanceCard key={request.id} request={request} />)}</div></QueryState>{adding && <MaintenanceModal onClose={() => setAdding(false)} />}</main>; }
function MaintenanceCard({ request }: { request: Maintenance }) { const qc = useQueryClient(); const mutation = useMutation({ mutationFn: (action: "start" | "complete") => api(`/api/maintenance-requests/${request.id}/${action}/`, json("POST", action === "complete" ? { actual_cost: window.prompt("Actual cost (AED)", request.estimated_cost ?? "0") } : {})), onSuccess: () => { qc.invalidateQueries(); } }); return <article className="maintenance-card"><header><Badge value={request.priority} /><Badge value={request.status} /></header><span>{request.building_code} · Room {request.room_number}</span><h2>{request.description}</h2><dl><div><dt>Assignee</dt><dd>{request.assignee || "Unassigned"}</dd></div><div><dt>Room impact</dt><dd>{request.blocks_room ? "Blocks room" : "No occupancy impact"}</dd></div><div><dt>Estimate</dt><dd>{request.estimated_cost ? money(request.estimated_cost) : "—"}</dd></div></dl><footer>{request.status === "open" && <ManagerOnly><button onClick={() => mutation.mutate("start")}>Start work</button></ManagerOnly>}{request.status !== "completed" && <ManagerOnly><button className="button primary small" onClick={() => mutation.mutate("complete")}>Complete</button></ManagerOnly>}{request.expense_id && <NavLink to="/expenses">Expense #{request.expense_id}</NavLink>}</footer></article>; }
function MaintenanceModal({ onClose }: { onClose: () => void }) { const qc = useQueryClient(); const rooms = useQuery({ queryKey: ["maintenance-rooms"], queryFn: () => api<Page<Room>>("/api/rooms/?page_size=100") }); const [form, setForm] = useState({ room_id: "", description: "", priority: "medium", assignee: "", blocks_room: false, estimated_cost: "" }); const set = (key: string, value: string | boolean) => setForm((old) => ({ ...old, [key]: value })); const mutation = useMutation({ mutationFn: () => api("/api/maintenance-requests/", json("POST", { ...form, room_id: Number(form.room_id), estimated_cost: form.estimated_cost || null })), onSuccess: () => { qc.invalidateQueries(); onClose(); } }); return <Modal title="Open maintenance request" onClose={onClose}><form className="form-grid two" onSubmit={(e) => { e.preventDefault(); mutation.mutate(); }}><Field label="Room"><select value={form.room_id} onChange={(e) => set("room_id", e.target.value)} required><option value="">Select room</option>{rooms.data?.results.map((r) => <option key={r.id} value={r.id}>{r.building_code} · {r.number} ({r.status})</option>)}</select></Field><Field label="Priority"><select value={form.priority} onChange={(e) => set("priority", e.target.value)}>{["low", "medium", "high", "urgent"].map((x) => <option key={x}>{x}</option>)}</select></Field><Field label="Assignee/team"><input value={form.assignee} onChange={(e) => set("assignee", e.target.value)} /></Field><Field label="Estimated cost (AED)"><input type="number" min="0" step="0.01" value={form.estimated_cost} onChange={(e) => set("estimated_cost", e.target.value)} /></Field><Field label="Description"><textarea value={form.description} onChange={(e) => set("description", e.target.value)} required /></Field><label className="check-field"><input type="checkbox" checked={form.blocks_room} onChange={(e) => set("blocks_room", e.target.checked)} /><span><strong>Block this room</strong><small>Occupied rooms require checkout; reservations require cancellation.</small></span></label>{mutation.error && <ErrorMessage error={mutation.error} />}<FormActions onCancel={onClose} pending={mutation.isPending} label="Open request" /></form></Modal>; }

function FormActions({ onCancel, pending, label }: { onCancel: () => void; pending: boolean; label: string }) { return <div className="form-actions"><button type="button" className="button ghost" onClick={onCancel}>Cancel</button><button className="button primary" disabled={pending}>{pending ? "Saving…" : label}</button></div>; }
function ManagerOnly({ children }: { children: ReactNode }) { return useAuth().user?.role === "manager" ? <>{children}</> : null; }
function useBuildings() { return useQuery({ queryKey: ["building-options"], queryFn: () => api<Page<Building>>("/api/buildings/?page_size=100") }); }

export default App;
