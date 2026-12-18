import { useEffect, useRef, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import type { User } from './types';

type Step = {
  path: string;
  title: string;
  detail: string;
  features: string[];
  tip?: string;
};

const ownerSteps: Step[] = [
  {
    path: '/',
    title: 'Executive dashboard',
    detail: 'This is the live health check for the full portfolio. Current room and debt balances are separated from the selected month’s cash activity.',
    features: ['Portfolio occupancy and availability', 'Expected rent, collections, expenses and cash profit', 'Action queue and manager comparison'],
    tip: 'Select any metric or building value to open the records behind it.',
  },
  {
    path: '/buildings',
    title: 'Buildings and responsibility',
    detail: 'Review all nine properties, their current managers and monthly operating performance.',
    features: ['Search and status filters', 'Building-level room and finance drill-downs', 'Owner-only manager reassignment'],
    tip: 'A reassignment changes both managers’ access immediately, including sessions already open.',
  },
  {
    path: '/rooms',
    title: 'Room inventory',
    detail: 'Browse thousands of rooms without excessive scrolling. Status is derived from rentals and blocking maintenance, not manually edited.',
    features: ['Building, floor, status and room search', 'Available, occupied, reserved and maintenance states', 'Agreement and maintenance history links'],
  },
  {
    path: '/tenants',
    title: 'Tenant directory',
    detail: 'Review synthetic tenant identities and their dated building-assignment history.',
    features: ['Search by name, phone, identity or reference', 'Current and historical building assignments', 'Protected personal and historical records'],
  },
  {
    path: '/agreements',
    title: 'Rental agreements',
    detail: 'Inspect reservations, active rentals, renewals, cancellations and checkout history across the portfolio.',
    features: ['Status and expiry filters', 'Agreement and renewal history', 'Deposits and rent-ledger drill-downs'],
    tip: 'Owner access is intentionally read-only for operating transactions.',
  },
  {
    path: '/finance?payment_status=overdue',
    title: 'Rent and outstanding balances',
    detail: 'Reconcile charges and receipts from their source records. Checked-out tenants can still owe and pay rent.',
    features: ['Expected rent and monthly collections', 'Current outstanding versus overdue', 'Partial payments and printable receipts'],
  },
  {
    path: '/expenses?major=true',
    title: 'Operating expenses',
    detail: 'Review manual and maintenance-generated costs. Significant expenses are highlighted at AED 5,000 or more.',
    features: ['Building, category and month filters', 'Major expense review', 'Linked maintenance source'],
  },
  {
    path: '/maintenance?unresolved=true',
    title: 'Maintenance oversight',
    detail: 'Track unresolved work, priority, room impact, responsible team and actual cost.',
    features: ['Open, in-progress and completed work', 'Blocking and non-blocking repairs', 'Completion dates and linked expenses'],
  },
];

const managerSteps: Step[] = [
  {
    path: '/',
    title: 'Your operating dashboard',
    detail: 'The dashboard is scoped to your current buildings and refreshes automatically.',
    features: ['Today’s arrears and expiring agreements', 'Vacant and blocked room counts', 'Quick links to common actions'],
  },
  {
    path: '/buildings',
    title: 'Assigned buildings',
    detail: 'Review only the buildings currently assigned to you and drill into their rooms and operating figures.',
    features: ['Monthly property performance', 'Room and finance drill-downs', 'Search and operating-status filters'],
  },
  {
    path: '/rooms?status=available',
    title: 'Room inventory and onboarding',
    detail: 'Start with an available room, then choose Onboard tenant to launch the guided workflow.',
    features: ['Building, floor, status and room search', 'Paginated inventory for hundreds of rooms', 'Direct rental and maintenance actions'],
    tip: 'Reserved or occupied rooms cannot receive a second live agreement.',
  },
  {
    path: '/tenants',
    title: 'Tenant registration and assignments',
    detail: 'Search first, then register or update a tenant and manage the tenant’s building movement history.',
    features: ['Validated contact and identity fields', 'Assign and exit building history', 'Scoped tenant access'],
  },
  {
    path: '/agreements',
    title: 'Rental lifecycle',
    detail: 'Reservations hold rooms without billing. Check-in creates charges; renewal extends them; checkout preserves debt.',
    features: ['Reserve, check in, renew, cancel and check out', 'Agreement and renewal history', 'Security deposit ledger'],
  },
  {
    path: '/finance?payment_status=overdue',
    title: 'Rent charges and payments',
    detail: 'Select the correct charge, record a partial or final payment and issue a receipt.',
    features: ['Expected, outstanding and overdue filters', 'Retry-safe payments', 'Post-checkout debt collection'],
  },
  {
    path: '/expenses',
    title: 'Building expenses',
    detail: 'Record manual operating expenses and review repair costs posted automatically by maintenance.',
    features: ['Active expense categories', 'Building and month filters', 'Major and maintenance-linked expenses'],
  },
  {
    path: '/maintenance',
    title: 'Maintenance workflow',
    detail: 'Open, assign, start and complete repair work while preserving the correct room state.',
    features: ['Priority, team and cost tracking', 'Ordinary versus blocking repairs', 'Exactly one expense for a positive actual cost'],
    tip: 'Cancel a reservation or check out an occupant before blocking a room.',
  },
];

export default function Tutorial({ user }: { user: User }) {
  const key = `waha:tour:v1:${user.id}:${user.role}`;
  const steps = user.role === 'owner' ? ownerSteps : managerSteps;
  const [index, setIndex] = useState(() => {
    try { return localStorage.getItem(key) ? -1 : 0; } catch { return 0; }
  });
  const location = useLocation();
  const navigate = useNavigate();
  const origin = useRef(location.pathname + location.search);
  const dialog = useRef<HTMLDialogElement>(null);
  const active = index >= 0;

  useEffect(() => {
    if (!active) return;
    const element = dialog.current!;
    element.showModal();
    return () => element.close();
  }, [active]);

  function go(next: number) {
    setIndex(next);
    navigate(steps[next].path, { replace: true });
    window.scrollTo(0, 0);
  }

  function finish() {
    try { localStorage.setItem(key, 'seen'); } catch { /* Storage is optional. */ }
    setIndex(-1);
    navigate(origin.current, { replace: true });
  }

  const step = steps[index];
  return <>
    <button className="button ghost tutorial-button" onClick={() => {
      origin.current = location.pathname + location.search;
      go(0);
    }}>Tutorial</button>
    {active && <dialog className="tutorial" aria-labelledby="tour-title" ref={dialog} onCancel={event => {
      event.preventDefault();
      finish();
    }}>
      <section aria-live="polite">
        <p className="eyebrow">{user.role} feature tour / {index + 1} of {steps.length}</p>
        <h2 id="tour-title">{step.title}</h2>
        <p>{step.detail}</p>
        <ul>{step.features.map(feature => <li key={feature}>{feature}</li>)}</ul>
        {step.tip && <p className="form-note"><strong>Tip:</strong> {step.tip}</p>}
      </section>
      <footer>
        <button className="text-button" onClick={finish}>Skip tour</button>
        {index > 0 && <button className="button ghost" onClick={() => go(index - 1)}>Back</button>}
        {index === steps.length - 1
          ? <button className="button primary" onClick={finish}>Finish</button>
          : <button className="button primary" onClick={() => go(index + 1)}>Next</button>}
      </footer>
    </dialog>}
  </>;
}
