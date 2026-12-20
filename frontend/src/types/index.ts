export const ITEM_CATEGORIES = [
  "Blankets",
  "Jackets",
  "Sweaters",
  "Winter clothing",
  "Other essentials",
] as const;

export type ItemCategory = (typeof ITEM_CATEGORIES)[number];

export const URGENCY_LEVELS = ["High", "Medium", "Low"] as const;
export type Urgency = (typeof URGENCY_LEVELS)[number];

export type DeliveryStatus =
  | "Pending"
  | "Claimed"
  | "Picked Up"
  | "Delivered"
  | "Cancelled";

export type RequestStatus =
  | "Open"
  | "In Progress"
  | "Partially Fulfilled"
  | "Fulfilled"
  | "Closed";

export interface CollectionPoint {
  id: string;
  name: string;
  address: string;
  contact_name: string;
  contact_phone: string;
  notes: string;
  active: boolean;
  is_demo: boolean;
  available_qty: number;
  reserved_qty: number;
  delivered_qty: number;
  active_listings: number;
  created_at: string;
  updated_at: string;
}

export interface InventoryItem {
  id: string;
  collection_point_id: string;
  collection_point_name: string;
  category: ItemCategory;
  item_name: string;
  available_qty: number;
  reserved_qty: number;
  delivered_qty: number;
  total_handled_qty: number;
  notes: string;
  active: boolean;
  is_demo: boolean;
  created_at: string;
  updated_at: string;
}

export interface Shelter {
  id: string;
  name: string;
  address: string;
  contact_name: string;
  contact_phone: string;
  notes: string;
  active: boolean;
  is_demo: boolean;
  request_count: number;
  open_requests: number;
  required_qty: number;
  delivered_qty: number;
  created_at: string;
}

export interface ShelterRequest {
  id: string;
  shelter_id: string;
  shelter_name: string;
  delivery_location: string;
  category: ItemCategory;
  required_qty: number;
  allocated_qty: number;
  delivered_qty: number;
  pending_qty: number;
  remaining_qty: number;
  unassigned_qty: number;
  fulfilment_pct: number;
  in_transit_pct: number;
  urgency: Urgency;
  status: RequestStatus;
  description: string;
  is_demo: boolean;
  created_at: string;
  updated_at: string;
}

export interface Volunteer {
  id: string;
  name: string;
  phone: string;
  email: string;
  vehicle_type: string;
  active: boolean;
  is_demo: boolean;
  active_deliveries: number;
  completed_deliveries: number;
  units_delivered: number;
  created_at: string;
}

export interface Delivery {
  id: string;
  request_id: string;
  shelter_id: string;
  shelter_name: string;
  delivery_location: string;
  collection_point_id: string;
  collection_point_name: string;
  collection_point_address: string;
  inventory_item_id: string;
  category: ItemCategory;
  item_name: string;
  quantity: number;
  status: DeliveryStatus;
  volunteer_id: string | null;
  volunteer_name: string | null;
  notes: string;
  is_demo: boolean;
  created_at: string;
  updated_at: string;
  claimed_at: string | null;
  picked_up_at: string | null;
  delivered_at: string | null;
}

export interface SuggestedAllocation {
  collection_point_id: string;
  collection_point_name: string;
  collection_point_address: string;
  inventory_item_id: string;
  item_name: string;
  category: ItemCategory;
  available_qty: number;
  proposed_qty: number;
}

export interface MatchResult {
  request_id: string;
  shelter_id: string;
  shelter_name: string;
  delivery_location: string;
  category: ItemCategory;
  urgency: Urgency;
  description: string;
  request_status: RequestStatus;
  required_qty: number;
  delivered_qty: number;
  allocated_qty: number;
  pending_qty: number;
  remaining_qty: number;
  net_need_qty: number;
  total_category_available_qty: number;
  available_pool_qty: number;
  proposed_allocation_qty: number;
  remaining_shortage: number;
  current_fulfilment_pct: number;
  projected_fulfilment_pct: number;
  match_status: "Full Match" | "Partial Match" | "No Stock" | "Already Allocated";
  suggested_allocations: SuggestedAllocation[];
  is_demo: boolean;
  created_at: string;
}

export interface MatchingResponse {
  matches: MatchResult[];
  summary: {
    outstanding_requests: number;
    full_matches: number;
    partial_matches: number;
    no_stock: number;
    already_allocated: number;
    total_net_need_units: number;
    total_proposed_units: number;
    total_shortage_units: number;
    shortages_by_category: Record<string, number>;
  };
  algorithm: {
    name: string;
    priority_order: string[];
    source_selection: string;
  };
}

export interface ActivityEvent {
  id: string;
  event_type: string;
  summary: string;
  entity_type: string;
  entity_id: string;
  quantity: number | null;
  category: string | null;
  is_demo: boolean;
  created_at: string;
}

export interface DashboardResponse {
  metrics: {
    total_available_supplies: number;
    total_reserved_supplies: number;
    total_delivered_inventory: number;
    outstanding_requests: number;
    high_urgency_requests: number;
    pending_deliveries: number;
    active_deliveries: number;
    completed_deliveries: number;
    total_supplies_delivered: number;
    active_collection_points: number;
    registered_shelters: number;
    active_volunteers: number;
  };
  urgent_requests: ShelterRequest[];
  suggested_matches: MatchResult[];
  matching_summary: MatchingResponse["summary"];
  recent_activity: ActivityEvent[];
  has_demo_data: boolean;
}

export interface ImpactResponse {
  summary: {
    total_requested_units: number;
    total_delivered_units: number;
    live_delivered_units: number;
    demo_delivered_units: number;
    overall_fulfilment_pct: number;
    fulfilled_requests: number;
    total_requests: number;
    completed_deliveries: number;
    active_deliveries: number;
    pending_deliveries: number;
    total_available_units: number;
    total_reserved_units: number;
  };
  by_category: {
    category: string;
    available_qty: number;
    reserved_qty: number;
    delivered_qty: number;
    requested_qty: number;
    outstanding_qty: number;
  }[];
  by_shelter: {
    shelter_id: string;
    shelter_name: string;
    required_qty: number;
    reserved_qty: number;
    delivered_qty: number;
    fulfilment_pct: number;
    is_demo: boolean;
  }[];
  by_collection_point: {
    collection_point_id: string;
    collection_point_name: string;
    available_qty: number;
    reserved_qty: number;
    delivered_qty: number;
    active: boolean;
    is_demo: boolean;
  }[];
  by_volunteer: {
    volunteer_id: string;
    name: string;
    vehicle_type: string;
    completed_deliveries: number;
    active_deliveries: number;
    units_delivered: number;
    is_demo: boolean;
  }[];
}
