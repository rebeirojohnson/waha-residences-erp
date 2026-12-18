import { useRef, useState, type FormEvent, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api, ApiError, json, queryString, type Page } from "./api";
import type { Agreement, Category, Charge, Dashboard, Expense } from "./types";
import {
  Badge, ErrorMessage, Field, Filters, FormActions, ManagerOnly, Modal, PageHeader,
  Pagination, PanelTitle, QueryState, useAuth, useBuildings, useParam,
} from "./ui";
import "./finance.css";

type Rent = Charge & { tenant_name: string; building_code: string };
type Receipt = Pick<Rent, "tenant_name" | "building_code" | "room_number" | "agreement_reference" |
  "charge_reference" | "due_date" | "amount" | "id"> & {
  payment_reference: string; payment_date: string; payment_method: string;
  received_by_name: string; notes: string | null;
};
type Cost = Expense & { recorded_by_name: string };
type DepositKind = "collected" | "refunded" | "withheld";
type Deposit = {
  id: number; transaction_reference: string; transaction_type: DepositKind; transaction_date: string;
  amount: string; payment_method: string | null; notes: string | null;
};
type Balances = Record<DepositKind | "held" | "uncollected", string>;
type Monthly = Pick<Dashboard, "expectedRent" | "collections" | "expenses" | "estimatedCashOperatingProfit">;
type Current = Pick<Dashboard, "currentOutstanding" | "overdue"> & { asOf: string };

const dubaiDate = new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Dubai" });
const today = () => dubaiDate.format(new Date());
const currency = new Intl.NumberFormat("en-AE", { style: "currency", currency: "AED", minimumFractionDigits: 2 });
const money = (value: string) => currency.format(Number(value));
const methodLabel = (value: string) => value.replaceAll("_", " ");

function useLedger<T>(path: string) {
  const { user } = useAuth();
  return useQuery({ queryKey: ["finance", user?.id, path], queryFn: () => api<T>(`/api/${path}`) });
}

function BuildingFilter() {
  const [building, setBuilding] = useParam("building");
  const buildings = useBuildings();
  return <>
    <select aria-label="Building" value={building} onChange={e => setBuilding(e.target.value)}>
      <option value="">All buildings</option>
      {buildings.data?.results.map(b => <option key={b.id} value={b.id}>{b.code} / {b.name}</option>)}
    </select>
    {buildings.error && <ErrorMessage error={buildings.error} />}
  </>;
}

function Summary({ building, month }: { building: string; month: string }) {
  const monthly = useLedger<Monthly>(`finance/summary/${queryString({ building, month })}`);
  const current = useLedger<Current>(`finance/outstanding/${queryString({ building })}`);
  const totals = monthly.data;
  const due = current.data;
  return <section className="panel finance-summary">
    <PanelTitle title={`Monthly cash flow / ${month}`} detail="Building totals across all agreements. Collections include arrears received this month. Deposits are separate." />
    <QueryState loading={monthly.isLoading} error={monthly.error}>
      {totals && <div className="ledger-totals">
        <Link to={`/finance${queryString({ building, month, tab: "expected" })}`}>Expected rent<strong>{money(totals.expectedRent)}</strong></Link>
        <Link to={`/finance${queryString({ building, month, tab: "payments" })}`}>Collections<strong>{money(totals.collections)}</strong></Link>
        <Link to={`/expenses${queryString({ building, month })}`}>Expenses<strong>{money(totals.expenses)}</strong></Link>
        <div>Estimated cash operating profit<strong>{money(totals.estimatedCashOperatingProfit)}</strong></div>
      </div>}
    </QueryState>
    <QueryState loading={current.isLoading} error={current.error}>
      {due && <div className="ledger-totals current-rent">
        <Link to={`/finance${queryString({ building, payment_status: "outstanding" })}`}>
          Current outstanding through {due.asOf}<strong>{money(due.currentOutstanding)}</strong>
        </Link>
        <Link to={`/finance${queryString({ building, payment_status: "overdue" })}`}>
          Overdue before {due.asOf}<strong>{money(due.overdue)}</strong>
        </Link>
      </div>}
    </QueryState>
  </section>;
}

export function FinancePage() {
  const [building] = useParam("building");
  const [month, setMonth] = useParam("month", today().slice(0, 7));
  const [agreement, setAgreement] = useParam("agreement");
  const [tab] = useParam("tab", "charges");
  const [receipt, setReceipt] = useState<Receipt>();
  const [charge, setCharge] = useState<Rent>();
  const scope = { building, month: month || today().slice(0, 7), agreement };
  return <main className="page finance-page">
    <PageHeader eyebrow="Monthly rent" title="Finance" detail="Dubai business dates / AED. Closed agreements remain payable." />
    <Filters>
      <BuildingFilter />
      <input aria-label="Summary and ledger month" type="month" value={scope.month} onChange={e => setMonth(e.target.value)} />
      <Link className="button ghost" to="/finance">Reset filters</Link>
    </Filters>
    <Summary building={building} month={scope.month} />
    <nav className="ledger-tabs" aria-label="Finance records">
      {[["charges", "All charges"], ["expected", "Expected rent"], ["payments", "Payments & receipts"]].map(([value, label]) =>
        <Link key={value} aria-current={tab === value ? "page" : undefined} to={`/finance${queryString({ ...scope, tab: value })}`}>{label}</Link>)}
    </nav>
    <Filters>
      <input type="number" min="1" aria-label="Agreement ID" placeholder="All agreement IDs" value={agreement} onChange={e => setAgreement(e.target.value)} />
      {tab === "charges" && <ChargeFilters />}
    </Filters>
    {tab === "payments" ? <Payments {...scope} show={setReceipt} /> :
      <Charges {...scope} expected={tab === "expected"} pay={setCharge} />}
    {charge && <Entry<Receipt> title="Record rent payment" label="Issue receipt" path={`rent-charges/${charge.id}/payments/`}
      dateField="payment_date" maximum={charge.remaining_amount} close={() => setCharge(undefined)} saved={setReceipt}>
      <p className="form-note">{charge.tenant_name} / {charge.charge_reference} / Due {charge.due_date}<br />Remaining {money(charge.remaining_amount)}</p>
    </Entry>}
    {receipt && <Modal title="Rent receipt" onClose={() => setReceipt(undefined)}>
      <article className="form-grid ledger-receipt">
        <strong>{receipt.payment_reference}</strong>
        <div>{receipt.tenant_name}<br />{receipt.building_code} / Room {receipt.room_number} / {receipt.agreement_reference}</div>
        <div>{receipt.charge_reference} / Due {receipt.due_date}</div>
        <div><strong>{money(receipt.amount)}</strong> received {receipt.payment_date} by {receipt.received_by_name} via {methodLabel(receipt.payment_method)}</div>
        {receipt.notes && <div>{receipt.notes}</div>}
        <button className="button primary" onClick={() => window.print()}>Print receipt</button>
      </article>
    </Modal>}
  </main>;
}

function ChargeFilters() {
  const [status, setStatus] = useParam("payment_status");
  const [before, setBefore] = useParam("due_before");
  return <>
    <select aria-label="Payment status" value={status} onChange={e => setStatus(e.target.value)}>
      <option value="">All payment statuses</option>
      {["overdue", "outstanding", "unpaid", "partially_paid", "paid", "cancelled"].map(s => <option key={s} value={s}>{methodLabel(s)}</option>)}
    </select>
    <Field label="Due on or before"><input type="date" value={before} onChange={e => setBefore(e.target.value)} /></Field>
  </>;
}

type Scope = { building: string; month: string; agreement: string };

function Charges({ building, month, agreement, expected, pay }: Scope & { expected: boolean; pay: (charge: Rent) => void }) {
  const [page] = useParam("page", "1");
  const [payment_status] = useParam("payment_status");
  const [due_before] = useParam("due_before");
  const filters = expected ? { month, payment_status: "expected" } : { payment_status, due_before };
  const query = useLedger<Page<Rent>>(`rent-charges/${queryString({ building, agreement, page, ...filters })}`);
  const now = today();
  return <>
    <PanelTitle title={expected ? `Noncancelled rent due in ${month}` : "Rent charges / all months"}
      detail="Outstanding includes today. Overdue excludes today. Select a due charge to record full or partial payment." />
    <QueryState loading={query.isLoading} error={query.error} empty={!query.data?.count}>
      <div className="panel table-wrap"><table>
        <thead><tr><th>Tenant / Room</th><th>Charge / Agreement</th><th>Due</th><th>Rent</th><th>Paid</th><th>Remaining</th><th>Status</th><th>Action</th></tr></thead>
        <tbody>{query.data?.results.map(row => {
          const payable = !row.cancelled_at && Number(row.remaining_amount) > 0 && row.due_date <= now;
          return <tr key={row.id}>
            <td>{row.tenant_name}<small>{row.building_code} / {row.room_number}</small></td>
            <td>{row.charge_reference}<small><Link to={`/finance${queryString({ building: row.building_id, agreement: row.agreement })}`}>{row.agreement_reference}</Link></small></td>
            <td>{row.due_date}{payable && row.due_date < now && <small><Badge value="overdue" /></small>}</td>
            <td>{money(row.amount)}</td><td>{money(row.paid_amount)}</td><td><strong>{row.cancelled_at ? "N/A" : money(row.remaining_amount)}</strong></td>
            <td><Badge value={row.payment_status} /></td>
            <td>{payable && <ManagerOnly><button className="button primary small" onClick={() => pay(row)}>Record payment</button></ManagerOnly>}
              {Number(row.paid_amount) > 0 && <small><Link to={`/finance${queryString({ tab: "payments", building, agreement: row.agreement, rent_charge: row.id })}`}>Receipts</Link></small>}
            </td>
          </tr>;
        })}</tbody>
      </table></div>
      <Pagination page={query.data} />
    </QueryState>
  </>;
}

function Payments({ building, agreement, month, show }: Scope & { show: (receipt: Receipt) => void }) {
  const [page] = useParam("page", "1");
  const [charge, setCharge] = useParam("rent_charge");
  const query = useLedger<Page<Receipt>>(`payments/${queryString({ building, agreement, page, month: charge ? undefined : month, rent_charge: charge })}`);
  return <>
    <PanelTitle title={charge ? `Charge #${charge} receipts / all months` : `Payments received in ${month}`}
      action={charge && <button className="button ghost" onClick={() => setCharge("")}>Clear charge</button>} />
    <QueryState loading={query.isLoading} error={query.error} empty={!query.data?.count}>
      <div className="panel table-wrap"><table>
        <thead><tr><th>Receipt</th><th>Tenant / Room</th><th>Charge / Agreement</th><th>Received</th><th>Method</th><th>Amount</th></tr></thead>
        <tbody>{query.data?.results.map(row => <tr key={row.id}>
          <td><button className="button ghost small" onClick={() => show(row)}>{row.payment_reference}</button></td>
          <td>{row.tenant_name}<small>{row.building_code} / {row.room_number}</small></td>
          <td>{row.charge_reference}<small>{row.agreement_reference}</small></td>
          <td>{row.payment_date}<small>{row.received_by_name}</small></td><td>{methodLabel(row.payment_method)}</td><td>{money(row.amount)}</td>
        </tr>)}</tbody>
      </table></div>
      <Pagination page={query.data} />
    </QueryState>
  </>;
}

type EntryProps<T> = {
  path: string; title: string; label: string; children: ReactNode;
  dateField: "expense_date" | "transaction_date" | "payment_date";
  maximum?: string; kind?: DepositKind; close: () => void; saved: (record: T) => void;
};

function Entry<T>({ path, title, label, children, dateField, maximum, kind, close, saved }: EntryProps<T>) {
  const client = useQueryClient();
  const busy = useRef(false);
  const [key] = useState(() => crypto.randomUUID());
  const post = useMutation({
    mutationFn: (body: Record<string, unknown>) => api<T>(`/api/${path}`, json("POST", body)),
    onSuccess: record => {
      void client.invalidateQueries();
      saved(record);
      close();
    },
    onSettled: () => { busy.current = false; },
  });
  // A lost response can mean a committed transaction. Replay its exact payload.
  const uncertain = post.isError && (!(post.error instanceof ApiError) || post.error.status >= 500);
  const cancel = () => {
    if (!busy.current && (!uncertain || window.confirm("The result is unknown. Check the ledger before submitting another entry. Close anyway?"))) close();
  };
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy.current) return;
    busy.current = true;
    post.mutate(uncertain && post.variables ? post.variables : {
      ...Object.fromEntries(new FormData(event.currentTarget)), request_key: key, transaction_type: kind,
    });
  }
  return <Modal title={title} onClose={cancel}>
    <form onSubmit={submit}>
      <fieldset className="form-grid ledger-fields" disabled={post.isPending || uncertain}>
        {children}
        <Field label={dateField === "expense_date" ? "Expense date" : kind ? "Transaction date" : "Payment date"}>
          <input type="date" name={dateField} defaultValue={today()} max={today()} required />
        </Field>
        <Field label="Amount (AED)"><input type="number" name="amount" min="0.01" max={maximum ?? "9999999999.99"} step="0.01" defaultValue={maximum} required /></Field>
        {dateField !== "expense_date" && kind !== "withheld" && <Field label="Payment method">
          <select name="payment_method" defaultValue="bank_transfer">
            <option value="bank_transfer">Bank transfer</option><option value="cash">Cash</option>
            <option value="card">Card</option><option value="other">Other</option>
          </select>
        </Field>}
        {dateField === "expense_date" ? <Field label="Description"><textarea name="description" maxLength={500} required /></Field> :
          <Field label="Notes"><textarea name="notes" maxLength={255} /></Field>}
      </fieldset>
      <div className="form-grid ledger-submit">
        {post.error && <ErrorMessage error={post.error} />}
        {uncertain && <p className="form-note">Result unknown. Retry the same entry to recover its reference without posting twice.</p>}
        <FormActions onCancel={cancel} pending={post.isPending} label={uncertain ? "Retry same entry" : label} />
      </div>
    </form>
  </Modal>;
}

export function DepositPanel({ agreement }: { agreement: Agreement }) {
  return <DepositLedger key={agreement.id} agreement={agreement} />;
}

const depositActions = { collected: "Collect", refunded: "Refund", withheld: "Withhold" };

function DepositLedger({ agreement }: { agreement: Agreement }) {
  const [page, setPage] = useState(1);
  const [kind, setKind] = useState<DepositKind>();
  const query = useLedger<Page<Deposit> & { balances: Balances }>(
    `deposit-transactions/${queryString({ agreement: agreement.id, page, page_size: 5 })}`,
  );
  const balances = query.data?.balances;
  return <section className="deposit-ledger">
    <PanelTitle title="Security deposit" detail={`${agreement.agreement_reference} / Agreed ${money(agreement.deposit)}. Excluded from rental income.`} />
    <QueryState loading={query.isLoading} error={query.error}>
      {balances && <>
        <div className="ledger-totals">
          {Object.entries(balances).map(([name, amount]) => <div key={name}>{name}<strong>{money(amount)}</strong></div>)}
        </div>
        <ManagerOnly><div className="ledger-tabs">
          {(Object.keys(depositActions) as DepositKind[]).map(type => {
            const possible = type === "collected" ? Number(balances.uncollected) > 0 && agreement.status !== "cancelled" : Number(balances.held) > 0;
            return possible && <button className="button ghost small" key={type} onClick={() => setKind(type)}>{depositActions[type]} deposit</button>;
          })}
        </div></ManagerOnly>
        {kind && <Entry<Deposit> title={`${depositActions[kind]} deposit`} label={`${depositActions[kind]} deposit`}
          kind={kind} path={`agreements/${agreement.id}/deposit-transactions/`} dateField="transaction_date"
          maximum={kind === "collected" ? balances.uncollected : balances.held} close={() => setKind(undefined)} saved={() => setPage(1)}>
          <p className="form-note">{agreement.tenant.first_name} {agreement.tenant.last_name} / {agreement.agreement_reference}<br />Currently held: {money(balances.held)}</p>
        </Entry>}
      </>}
      {!query.data?.count ? <p className="muted">No deposit transactions yet.</p> : <div className="table-wrap"><table>
        <thead><tr><th>Date / Reference</th><th>Type</th><th>Amount</th><th>Notes</th></tr></thead>
        <tbody>{query.data.results.map(row => <tr key={row.id}>
          <td>{row.transaction_date}<small>{row.transaction_reference}</small></td>
          <td>{row.transaction_type}<small>{row.payment_method && methodLabel(row.payment_method)}</small></td>
          <td>{money(row.amount)}</td><td>{row.notes}</td>
        </tr>)}</tbody>
      </table></div>}
      {(query.data?.next || query.data?.previous) && <div className="ledger-tabs">
        <button className="button ghost small" disabled={!query.data.previous} onClick={() => setPage(page - 1)}>Previous</button>
        <span>Deposits / Page {page}</span>
        <button className="button ghost small" disabled={!query.data.next} onClick={() => setPage(page + 1)}>Next</button>
      </div>}
    </QueryState>
  </section>;
}

export function ExpensesPage() {
  const [building] = useParam("building");
  const [month, setMonth] = useParam("month");
  const [category, setCategory] = useParam("category");
  const [major, setMajor] = useParam("major");
  const [source, setSource] = useParam("maintenance_request");
  const [page] = useParam("page", "1");
  const [adding, setAdding] = useState(false);
  const [saved, setSaved] = useState<Cost>();
  const buildings = useBuildings();
  const categories = useLedger<Category[]>("expense-categories/");
  const query = useLedger<Page<Cost>>(`expenses/${queryString({ building, month, category, major, maintenance_request: source, page })}`);
  return <main className="page finance-page">
    <PageHeader eyebrow="Operating costs" title="Expenses" detail="Manual and maintenance costs by expense date. Leave month blank for all months."
      action={<ManagerOnly><button className="button primary" onClick={() => setAdding(true)}>Add expense</button></ManagerOnly>} />
    <Filters>
      <BuildingFilter />
      <input type="month" aria-label="Expense month" value={month} onChange={e => setMonth(e.target.value)} />
      <select aria-label="Expense category" value={category} onChange={e => setCategory(e.target.value)}>
        <option value="">All categories</option>
        {categories.data?.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
      </select>
      <select aria-label="Expense size" value={major} onChange={e => setMajor(e.target.value)}>
        <option value="">All amounts</option><option value="true">Major: AED 5,000+</option>
      </select>
      <input aria-label="Maintenance request ID" type="number" min="1" placeholder="Maintenance request ID" value={source} onChange={e => setSource(e.target.value)} />
      <Link className="button ghost" to="/expenses">Reset filters</Link>
    </Filters>
    {categories.error && <ErrorMessage error={categories.error} />}
    {saved && <p className="form-note" role="status">Recorded {saved.expense_reference} / {saved.building_code} / {money(saved.amount)}. <Link to={`/expenses${queryString({ building: saved.building, month: saved.expense_date.slice(0, 7) })}`}>View expense month</Link></p>}
    <PanelTitle title={month || "All months"} detail={source ? `Maintenance request #${source}` : "Major expenses are highlighted."} />
    <QueryState loading={query.isLoading} error={query.error} empty={!query.data?.count}>
      <div className="panel table-wrap"><table>
        <thead><tr><th>Reference / Source</th><th>Building</th><th>Category</th><th>Date</th><th>Description</th><th>Recorded by</th><th>Amount</th></tr></thead>
        <tbody>{query.data?.results.map(row => <tr key={row.id} className={Number(row.amount) >= 5000 ? "major-row" : ""}>
          <td>{row.expense_reference}<small>{row.maintenance_request ? `Maintenance #${row.maintenance_request}` : "Manual"}</small></td>
          <td>{row.building_code}</td><td>{row.category_name}</td><td>{row.expense_date}</td>
          <td>{row.description}</td><td>{row.recorded_by_name}</td><td><strong>{money(row.amount)}</strong></td>
        </tr>)}</tbody>
      </table></div>
      <Pagination page={query.data} />
    </QueryState>
    {adding && <Entry<Cost> path="expenses/" title="Record operating expense" label="Record expense" dateField="expense_date" close={() => setAdding(false)} saved={setSaved}>
      <Field label="Building"><select name="building_id" defaultValue={building} required>
        <option value="">Select building</option>
        {buildings.data?.results.filter(b => b.operational_status === "active").map(b => <option key={b.id} value={b.id}>{b.code} / {b.name}</option>)}
      </select></Field>
      <Field label="Category"><select name="category_id" defaultValue={category} required>
        <option value="">Select category</option>
        {categories.data?.filter(c => c.is_active).map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
      </select></Field>
    </Entry>}
  </main>;
}
