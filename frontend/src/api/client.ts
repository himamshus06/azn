import type {
  CollectionPoint,
  DashboardResponse,
  Delivery,
  ImpactResponse,
  InventoryItem,
  ItemCategory,
  MatchingResponse,
  Shelter,
  ShelterRequest,
  Urgency,
  Volunteer,
} from "../types";

const BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/$/, "");

export class ApiError extends Error {
  status: number;
  code: string;

  constructor(message: string, status: number, code = "api_error") {
    super(message);
    this.status = status;
    this.code = code;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE_URL}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
  });

  if (res.status === 204) {
    return undefined as T;
  }

  let data: unknown = null;
  try {
    data = await res.json();
  } catch {
    data = null;
  }

  if (!res.ok) {
    const errPayload = data as { error?: { message?: string; code?: string } } | null;
    const msg = errPayload?.error?.message || `Request failed (${res.status}).`;
    const code = errPayload?.error?.code || "http_error";
    throw new ApiError(msg, res.status, code);
  }

  return data as T;
}

export const api = {
  getDashboard: () => request<DashboardResponse>("/api/dashboard"),
  getImpact: () => request<ImpactResponse>("/api/impact"),

  listCollectionPoints: () =>
    request<{ items: CollectionPoint[] }>("/api/collection-points").then((r) => r.items),
  createCollectionPoint: (payload: {
    name: string;
    address: string;
    contact_name?: string;
    contact_phone?: string;
    notes?: string;
  }) =>
    request<CollectionPoint>("/api/collection-points", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateCollectionPoint: (id: string, payload: Partial<CollectionPoint>) =>
    request<CollectionPoint>(`/api/collection-points/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  listInventory: (params?: { category?: string; collection_point_id?: string }) => {
    const sp = new URLSearchParams();
    if (params?.category) sp.set("category", params.category);
    if (params?.collection_point_id) sp.set("collection_point_id", params.collection_point_id);
    const qs = sp.toString();
    return request<{ items: InventoryItem[] }>(`/api/inventory${qs ? `?${qs}` : ""}`).then(
      (r) => r.items
    );
  },
  createInventoryItem: (payload: {
    collection_point_id: string;
    category: ItemCategory;
    item_name?: string;
    available_qty: number;
    notes?: string;
  }) =>
    request<InventoryItem>("/api/inventory", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateInventoryItem: (
    id: string,
    payload: {
      item_name?: string;
      category?: ItemCategory;
      available_qty?: number;
      notes?: string;
      active?: boolean;
    }
  ) =>
    request<InventoryItem>(`/api/inventory/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  listShelters: () => request<{ items: Shelter[] }>("/api/shelters").then((r) => r.items),
  createShelter: (payload: {
    name: string;
    address: string;
    contact_name?: string;
    contact_phone?: string;
    notes?: string;
  }) =>
    request<Shelter>("/api/shelters", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listRequests: (params?: { status?: string; urgency?: string; category?: string }) => {
    const sp = new URLSearchParams();
    if (params?.status) sp.set("status", params.status);
    if (params?.urgency) sp.set("urgency", params.urgency);
    if (params?.category) sp.set("category", params.category);
    const qs = sp.toString();
    return request<{ items: ShelterRequest[] }>(`/api/requests${qs ? `?${qs}` : ""}`).then(
      (r) => r.items
    );
  },
  createRequest: (payload: {
    shelter_id: string;
    category: ItemCategory;
    required_qty: number;
    urgency: Urgency;
    delivery_location?: string;
    description?: string;
  }) =>
    request<ShelterRequest>("/api/requests", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateRequest: (
    id: string,
    payload: {
      urgency?: Urgency;
      required_qty?: number;
      delivery_location?: string;
      description?: string;
      status?: "Closed";
    }
  ) =>
    request<ShelterRequest>(`/api/requests/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  getMatching: (includeCovered = true) =>
    request<MatchingResponse>(`/api/matching?include_covered=${includeCovered}`),
  allocateFromMatch: (payload: {
    request_id: string;
    allocations?: { inventory_item_id: string; quantity: number }[];
    notes?: string;
  }) =>
    request<{ items: Delivery[] }>("/api/matching/allocate", {
      method: "POST",
      body: JSON.stringify(payload),
    }).then((r) => r.items),

  listVolunteers: () => request<{ items: Volunteer[] }>("/api/volunteers").then((r) => r.items),
  createVolunteer: (payload: {
    name: string;
    phone?: string;
    email?: string;
    vehicle_type?: string;
  }) =>
    request<Volunteer>("/api/volunteers", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listDeliveries: (params?: { status?: string }) => {
    const sp = new URLSearchParams();
    if (params?.status) sp.set("status", params.status);
    const qs = sp.toString();
    return request<{ items: Delivery[] }>(`/api/deliveries${qs ? `?${qs}` : ""}`).then(
      (r) => r.items
    );
  },
  createDelivery: (payload: {
    request_id: string;
    inventory_item_id: string;
    quantity: number;
    notes?: string;
  }) =>
    request<Delivery>("/api/deliveries", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  claimDelivery: (id: string, volunteerId: string) =>
    request<Delivery>(`/api/deliveries/${id}/claim`, {
      method: "POST",
      body: JSON.stringify({ volunteer_id: volunteerId }),
    }),
  pickupDelivery: (id: string, volunteerId?: string | null) =>
    request<Delivery>(`/api/deliveries/${id}/pickup`, {
      method: "POST",
      body: JSON.stringify(volunteerId ? { volunteer_id: volunteerId } : {}),
    }),
  confirmDelivery: (id: string, volunteerId?: string | null) =>
    request<Delivery>(`/api/deliveries/${id}/deliver`, {
      method: "POST",
      body: JSON.stringify(volunteerId ? { volunteer_id: volunteerId } : {}),
    }),
  cancelDelivery: (id: string) =>
    request<Delivery>(`/api/deliveries/${id}/cancel`, {
      method: "POST",
    }),
};
