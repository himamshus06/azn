import { useCallback, useEffect, useState } from "react";
import { Plus, RefreshCw } from "lucide-react";
import { api } from "../api/client";
import type { Delivery, Volunteer } from "../types";
import { EmptyState } from "../components/EmptyState";
import { ErrorBanner, LoadingState } from "../components/LoadingState";
import { Modal } from "../components/Modal";
import {
  Badge,
  DeliveryStatusBadge,
  SampleDataTag,
} from "../components/StatusBadge";
import { formatShortDate } from "../lib/format";

interface VolunteerDeliveriesPageProps {
  onNotify: (kind: "success" | "error", text: string) => void;
}

const STATUS_TABS = ["all", "Pending", "Claimed", "Picked Up", "Delivered", "Cancelled"] as const;

export function VolunteerDeliveriesPage({ onNotify }: VolunteerDeliveriesPageProps) {
  const [deliveries, setDeliveries] = useState<Delivery[]>([]);
  const [volunteers, setVolunteers] = useState<Volunteer[]>([]);
  const [activeVolunteerId, setActiveVolunteerId] = useState<string>("");
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  // Add volunteer modal
  const [volModal, setVolModal] = useState(false);
  const [volName, setVolName] = useState("");
  const [volPhone, setVolPhone] = useState("");
  const [volEmail, setVolEmail] = useState("");
  const [volVehicle, setVolVehicle] = useState("Car");
  const [volError, setVolError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [delList, volList] = await Promise.all([
        api.listDeliveries(),
        api.listVolunteers(),
      ]);
      setDeliveries(delList);
      setVolunteers(volList);
      if (volList.length > 0 && !activeVolunteerId) {
        setActiveVolunteerId(volList[0].id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load deliveries.");
    } finally {
      setLoading(false);
    }
  }, [activeVolunteerId]);

  useEffect(() => {
    load();
  }, [load]);

  const handleRegisterVolunteer = async (e: React.FormEvent) => {
    e.preventDefault();
    setVolError(null);
    if (!volName.trim()) {
      setVolError("Volunteer name is required.");
      return;
    }
    setSubmitting(true);
    try {
      const created = await api.createVolunteer({
        name: volName.trim(),
        phone: volPhone.trim(),
        email: volEmail.trim(),
        vehicle_type: volVehicle.trim() || "Car",
      });
      setVolModal(false);
      setVolName("");
      setVolPhone("");
      setVolEmail("");
      setVolVehicle("Car");
      setActiveVolunteerId(created.id);
      onNotify("success", `Registered volunteer ${created.name}.`);
      await load();
    } catch (err) {
      setVolError(err instanceof Error ? err.message : "Could not register volunteer.");
    } finally {
      setSubmitting(false);
    }
  };

  const runAction = async (
    id: string,
    fn: () => Promise<Delivery>,
    successMsg: string
  ) => {
    setBusyId(id);
    try {
      await fn();
      onNotify("success", successMsg);
      await load();
    } catch (err) {
      onNotify("error", err instanceof Error ? err.message : "Action failed.");
      await load();
    } finally {
      setBusyId(null);
    }
  };

  const filtered = deliveries.filter((d) =>
    statusFilter === "all" ? true : d.status === statusFilter
  );

  const selectedVolunteer = volunteers.find((v) => v.id === activeVolunteerId);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="font-display text-3xl font-semibold tracking-tight">Volunteer Deliveries</h1>
          <p className="mt-1 text-sm" style={{ color: "var(--ink-secondary)" }}>
            Claim pending tasks to atomically reserve inventory, then mark picked up and confirm delivery to fulfil requests.
          </p>
        </div>
        <div className="flex flex-wrap gap-2.5">
          <button type="button" onClick={load} className="btn-secondary">
            <RefreshCw className="h-4 w-4" />
            Refresh
          </button>
          <button
            type="button"
            onClick={() => {
              setVolError(null);
              setVolModal(true);
            }}
            className="btn-primary"
          >
            <Plus className="h-4 w-4" />
            Register volunteer
          </button>
        </div>
      </div>

      {/* Active volunteer selector */}
      <div
        className="surface-card flex flex-wrap items-center justify-between gap-4 p-4"
      >
        <div>
          <p className="text-sm font-medium" style={{ color: "var(--ink-primary)" }}>
            Acting as volunteer
          </p>
          <p className="text-xs" style={{ color: "var(--ink-muted)" }}>
            Select the volunteer who is claiming, picking up, or confirming a delivery.
          </p>
        </div>
        {volunteers.length === 0 ? (
          <button type="button" onClick={() => setVolModal(true)} className="btn-secondary text-xs">
            Add first volunteer to claim tasks
          </button>
        ) : (
          <div className="flex flex-wrap items-center gap-3">
            <select
              aria-label="Active volunteer"
              className="field-input w-auto min-w-[220px]"
              value={activeVolunteerId}
              onChange={(e) => setActiveVolunteerId(e.target.value)}
            >
              {volunteers.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.name} ({v.vehicle_type})
                </option>
              ))}
            </select>
            {selectedVolunteer && (
              <span className="text-xs tabular" style={{ color: "var(--ink-muted)" }}>
                {selectedVolunteer.active_deliveries} active · {selectedVolunteer.units_delivered} units delivered
              </span>
            )}
          </div>
        )}
      </div>

      {/* Status filter tabs */}
      <div className="flex flex-wrap gap-1.5" role="tablist" aria-label="Filter deliveries by status">
        {STATUS_TABS.map((status) => (
          <button
            key={status}
            type="button"
            onClick={() => setStatusFilter(status)}
            className="rounded-lg border px-3 py-1.5 text-xs font-medium"
            style={{
              backgroundColor: statusFilter === status ? "var(--forest)" : "var(--bg-surface)",
              color: statusFilter === status ? "var(--bg-surface)" : "var(--ink-secondary)",
              borderColor: statusFilter === status ? "var(--forest)" : "var(--border-warm)",
            }}
          >
            {status === "all" ? "All statuses" : status}
          </button>
        ))}
      </div>

      {error && <ErrorBanner message={error} onRetry={load} />}

      {loading && deliveries.length === 0 ? (
        <LoadingState label="Loading delivery tasks..." />
      ) : filtered.length === 0 ? (
        <EmptyState
          title="No deliveries match this status"
          description="Create delivery allocations from the Smart Matching page to queue new volunteer pickup tasks."
        />
      ) : (
        <div className="space-y-3">
          {filtered.map((del) => {
            const isBusy = busyId === del.id;
            const canClaim = del.status === "Pending" && Boolean(activeVolunteerId);
            const assignedMatchesSelected =
              !activeVolunteerId || !del.volunteer_id || del.volunteer_id === activeVolunteerId;

            return (
              <article key={del.id} className="surface-card p-5">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <h2 className="text-base font-semibold" style={{ color: "var(--ink-primary)" }}>
                        <span className="tabular">{del.quantity}</span> {del.item_name}
                      </h2>
                      <Badge label={del.category} tone="neutral" />
                      <SampleDataTag isDemo={del.is_demo} />
                    </div>
                    <p className="mt-1 text-xs" style={{ color: "var(--ink-muted)" }}>
                      Task ID: <span className="tabular">{del.id}</span>
                      {del.volunteer_name ? ` — Assigned to ${del.volunteer_name}` : " — Unassigned"}
                    </p>
                  </div>
                  <DeliveryStatusBadge status={del.status} />
                </div>

                {/* Pickup -> Destination details */}
                <div
                  className="mt-4 grid grid-cols-1 gap-4 rounded-lg border p-3.5 text-sm sm:grid-cols-2"
                  style={{
                    backgroundColor: "var(--bg-cream)",
                    borderColor: "var(--border-warm)",
                  }}
                >
                  <div>
                    <p className="text-xs font-medium" style={{ color: "var(--ink-muted)" }}>
                      Pickup collection point
                    </p>
                    <p className="mt-0.5 font-medium" style={{ color: "var(--ink-primary)" }}>
                      {del.collection_point_name}
                    </p>
                    <p className="text-xs" style={{ color: "var(--ink-secondary)" }}>
                      {del.collection_point_address}
                    </p>
                  </div>
                  <div>
                    <p className="text-xs font-medium" style={{ color: "var(--ink-muted)" }}>
                      Destination shelter
                    </p>
                    <p className="mt-0.5 font-medium" style={{ color: "var(--ink-primary)" }}>
                      {del.shelter_name}
                    </p>
                    <p className="text-xs" style={{ color: "var(--ink-secondary)" }}>
                      {del.delivery_location}
                    </p>
                  </div>
                </div>

                {del.notes && (
                  <p className="mt-2.5 text-xs" style={{ color: "var(--ink-secondary)" }}>
                    Notes: {del.notes}
                  </p>
                )}

                <div
                  className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t pt-3.5"
                  style={{ borderColor: "var(--border-warm)" }}
                >
                  <div className="flex flex-wrap gap-x-5 gap-y-1 text-xs tabular" style={{ color: "var(--ink-muted)" }}>
                    <span>Created: {formatShortDate(del.created_at)}</span>
                    {del.claimed_at && <span>Claimed: {formatShortDate(del.claimed_at)}</span>}
                    {del.picked_up_at && <span>Picked up: {formatShortDate(del.picked_up_at)}</span>}
                    {del.delivered_at && <span>Delivered: {formatShortDate(del.delivered_at)}</span>}
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    {del.status === "Pending" && (
                      <>
                        <button
                          type="button"
                          disabled={isBusy || !canClaim}
                          onClick={() =>
                            runAction(
                              del.id,
                              () => api.claimDelivery(del.id, activeVolunteerId),
                              `Delivery claimed and ${del.quantity} ${del.category.toLowerCase()} reserved.`
                            )
                          }
                          className="btn-primary text-xs"
                        >
                          {isBusy ? "Reserving..." : "Claim & reserve stock"}
                        </button>
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() =>
                            runAction(
                              del.id,
                              () => api.cancelDelivery(del.id),
                              "Pending delivery cancelled."
                            )
                          }
                          className="btn-danger-ghost"
                        >
                          Cancel
                        </button>
                      </>
                    )}

                    {del.status === "Claimed" && (
                      <>
                        <button
                          type="button"
                          disabled={isBusy || !assignedMatchesSelected}
                          onClick={() =>
                            runAction(
                              del.id,
                              () => api.pickupDelivery(del.id, del.volunteer_id),
                              "Marked as picked up."
                            )
                          }
                          className="btn-amber text-xs"
                        >
                          {isBusy ? "Updating..." : "Mark picked up"}
                        </button>
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() =>
                            runAction(
                              del.id,
                              () => api.cancelDelivery(del.id),
                              `Delivery cancelled and ${del.quantity} units released back to available stock.`
                            )
                          }
                          className="btn-danger-ghost"
                        >
                          Release & cancel
                        </button>
                      </>
                    )}

                    {del.status === "Picked Up" && (
                      <button
                        type="button"
                        disabled={isBusy || !assignedMatchesSelected}
                        onClick={() =>
                          runAction(
                            del.id,
                            () => api.confirmDelivery(del.id, del.volunteer_id),
                            `Confirmed delivery of ${del.quantity} ${del.category.toLowerCase()} to ${del.shelter_name}.`
                          )
                        }
                        className="btn-primary text-xs"
                      >
                        {isBusy ? "Confirming..." : "Confirm delivered"}
                      </button>
                    )}
                  </div>
                </div>
              </article>
            );
          })}
        </div>
      )}

      {/* Register volunteer modal */}
      <Modal
        open={volModal}
        onClose={() => setVolModal(false)}
        title="Register volunteer"
        description="Add a volunteer driver or runner to claim and complete deliveries."
      >
        <form onSubmit={handleRegisterVolunteer} className="space-y-4">
          {volError && <ErrorBanner message={volError} />}
          <div>
            <label className="field-label" htmlFor="vol-name">
              Full name
            </label>
            <input
              id="vol-name"
              type="text"
              className="field-input"
              placeholder="e.g. Jordan Ellis"
              value={volName}
              onChange={(e) => setVolName(e.target.value)}
              required
            />
          </div>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label className="field-label" htmlFor="vol-phone">
                Phone
              </label>
              <input
                id="vol-phone"
                type="text"
                className="field-input"
                placeholder="Optional"
                value={volPhone}
                onChange={(e) => setVolPhone(e.target.value)}
              />
            </div>
            <div>
              <label className="field-label" htmlFor="vol-vehicle">
                Vehicle type
              </label>
              <input
                id="vol-vehicle"
                type="text"
                className="field-input"
                placeholder="Hatchback, SUV, Cargo Van"
                value={volVehicle}
                onChange={(e) => setVolVehicle(e.target.value)}
              />
            </div>
          </div>
          <div>
            <label className="field-label" htmlFor="vol-email">
              Email
            </label>
            <input
              id="vol-email"
              type="email"
              className="field-input"
              placeholder="Optional"
              value={volEmail}
              onChange={(e) => setVolEmail(e.target.value)}
            />
          </div>
          <div className="flex justify-end gap-2.5 pt-2">
            <button type="button" onClick={() => setVolModal(false)} className="btn-secondary">
              Cancel
            </button>
            <button type="submit" disabled={submitting} className="btn-primary">
              {submitting ? "Registering..." : "Register volunteer"}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
