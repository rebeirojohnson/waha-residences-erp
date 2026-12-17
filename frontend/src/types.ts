export type User = {
  id: number;
  username: string;
  email: string;
  phoneNumber: string;
  firstName: string;
  lastName: string;
  role: "owner" | "manager";
};

export type Manager = { id: number; username: string; full_name: string; email: string; phone_number: string };
export type Building = {
  id: number; code: string; name: string; address: string; latitude: string; longitude: string;
  operational_status: "active" | "shutdown"; manager: Manager; created_at: string; updated_at: string;
};
export type Room = { id: number; building: number; building_code: string; floor: number; number: string; status: string };
export type Tenant = {
  id: number; tenant_reference: string; first_name: string; last_name: string; email: string | null;
  phone_number: string; identity_type: string; identity_number: string;
};
export type Assignment = { id: number; tenant: Tenant; building: number; building_code: string; started_at: string; ended_at: string | null };
export type Agreement = {
  id: number; agreement_reference: string; tenant_assignment: number; tenant: Tenant; room: number; room_number: string;
  building_id: number; building_code: string; status: string; start_date: string; end_date: string;
  actual_start_date: string | null; actual_end_date: string | null; monthly_rent: string; deposit: string;
};
export type Charge = {
  id: number; charge_reference: string; agreement: number; agreement_reference: string; building_id: number;
  room_number: string; due_date: string; amount: string; paid_amount: string; remaining_amount: string;
  payment_status: string; cancelled_at: string | null;
};
export type Category = { id: number; code: string; name: string; description: string | null; is_active: boolean };
export type Expense = {
  id: number; expense_reference: string; building: number; building_code: string; category: number;
  category_name: string; expense_date: string; amount: string; description: string; maintenance_request: number | null;
};
export type Maintenance = {
  id: number; request_reference: string; room: number; room_number: string; building_id: number; building_code: string;
  description: string; priority: string; assignee: string | null; status: string; blocks_room: boolean;
  estimated_cost: string | null; actual_cost: string | null; expense_id: number | null; created_at: string;
};

export type Dashboard = {
  totalRooms: number; occupied: number; available: number; reserved: number; underMaintenance: number;
  occupancyPercent: number | string; expectedRent: string; collections: string; currentOutstanding: string;
  overdue: string; expenses: string; estimatedCashOperatingProfit: string;
};
