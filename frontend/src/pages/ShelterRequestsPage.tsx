import { useCallback, useEffect, useState } from "react";
import { Plus } from "lucide-react";
import { api } from "../api/client";
import {
  ITEM_CATEGORIES,
  URGENCY_LEVELS,
  type ItemCategory,
  type Shelter,
  type ShelterRequest,
  type Urgency,
} from "../types";
import { EmptyState } from "../components/EmptyState";
import { ErrorBanner, LoadingState } from "../components/LoadingState";
import { Modal } from "../components/Modal";
import { ProgressBar } from "../components/ProgressBar";
import {
  Badge,
  RequestStatusBadge,
  SampleDataTag,
  UrgencyBadge,
} from "../components/StatusBadge";

interface ShelterRequestsPageProps {
  onNotify: (kind: "success" | "error", text: string) => void;
}

export function ShelterRequestsPage({ onNotify }: ShelterRequestsPageProps) {
  const [shelters, setShelters] = useState<Shelter[]>([]);
  const [requests, setRequests] = useState<ShelterRequest[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [urgencyFilter, setUrgencyFilter] = useState<string>("all");

  // Shelter modal
  const [shelterModal, setShelterModal] = useState(false);
  const [shName, setShName] = useState("");
  const [shAddress, setShAddress] = useState("");
  const [shContact, setShContact] = useState("");
  const [shPhone, setShPhone] = useState("");
  const [shNotes, setShNotes] = useState("");
  const [shError, setShError] = useState<string | null>(null);

  // Request modal
  const [reqModal, setReqModal] = useState(false);
  const [reqShelterId, setReqShelterId] = useState("");
  const [reqCategory, setReqCategory] = useState<ItemCategory>("Blankets");
  const [reqQty, setReqQty] = useState("20");
  const [reqUrgency, setReqUrgency] = useState<Urgency>("High");
  const [reqLocation, setReqLocation] = useState("");
  const [reqDescription, setReqDescription] = useState("");
  const [reqError, setReqError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [shList, reqList] = await Promise.all([
        api.listShelters(),
        api.listRequests(),
      ]);
      setShelters(shList);
      setRequests(reqList);
      if (shList.length > 0 && !reqShelterId) {
        setReqShelterId(shList[0].id);
        setReqLocation(shList[0].address);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load shelter requests.");
    } finally {
      setLoading(false);
    }
  }, [reqShelterId]);

  useEffect(() => {
    load();
  }, [load]);

  const handleCreateShelter = async (e: React.FormEvent) => {
    e.preventDefault();
    setShError(null);
    if (!shName.trim() || !shAddress.trim()) {
      setShError("Shelter name and address are required.");
      return;
    }
    setSubmitting(true);
    try {
      const created = await api.createShelter({
        name: shName.trim(),
        address: shAddress.trim(),
        contact_name: shContact.trim(),
        contact_phone: shPhone.trim(),
        notes: shNotes.trim(),
      });
      setShelterModal(false);
      setShName("");
      setShAddress("");
      setShContact("");
      setShPhone("");
      setShNotes("");
      setReqShelterId(created.id);
      setReqLocation(created.address);
      onNotify("success", `Registered shelter ${created.name}.`);
      await load();
    } catch (err) {
      setShError(err instanceof Error ? err.message : "Could not register shelter.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleCreateRequest = async (e: React.FormEvent) => {
    e.preventDefault();
    setReqError(null);
    const parsedQty = Number(reqQty);
    if (!reqShelterId) {
      setReqError("Select a shelter organization.");
      return;
    }
    if (!Number.isInteger(parsedQty) || parsedQty < 1) {
      setReqError("Required quantity must be a whole number of at least 1.");
      return;
    }
    setSubmitting(true);
    try {
      await api.createRequest({
        shelter_id: reqShelterId,
        category: reqCategory,
        required_qty: parsedQty,
        urgency: reqUrgency,
        delivery_location: reqLocation.trim(),
        description: reqDescription.trim(),
      });
      setReqModal(false);
      setReqQty("20");
      setReqDescription("");
      onNotify("success", `Submitted request for ${parsedQty} ${reqCategory.toLowerCase()}.`);
      await load();
    } catch (err) {
      setReqError(err instanceof Error ? err.message : "Could not submit request.");
    } finally {
      setSubmitting(false);
    }
  };

  const filteredRequests = requests.filter((r) =>
    urgencyFilter === "all" ? true : r.urgency === urgencyFilter
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="font-display text-3xl font-semibold tracking-tight">Shelter Requests</h1>
          <p className="mt-1 text-sm" style={{ color: "var(--ink-secondary)" }}>
            Track required, reserved, delivered, and remaining quantities. Supplies count as fulfilled only after delivery confirmation.
          </p>
        </div>
        <div className="flex flex-wrap gap-2.5">
          <button
            type="button"
            onClick={() => {
              setShError(null);
              setShelterModal(true);
            }}
            className="btn-secondary"
          >
            <Plus className="h-4 w-4" />
            Register shelter
          </button>
          <button
            type="button"
            onClick={() => {
              setReqError(null);
              setReqModal(true);
            }}
            className="btn-primary"
            disabled={shelters.length === 0}
          >
            <Plus className="h-4 w-4" />
            Create request
          </button>
        </div>
      </div>

      {/* Urgency filter */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex flex-wrap gap-1.5" role="tablist" aria-label="Filter by urgency">
          {["all", ...URGENCY_LEVELS].map((lvl) => (
            <button
              key={lvl}
              type="button"
              onClick={() => setUrgencyFilter(lvl)}
              className="rounded-lg border px-3 py-1.5 text-xs font-medium"
              style={{
                backgroundColor: urgencyFilter === lvl ? "var(--forest)" : "var(--bg-surface)",
                color: urgencyFilter === lvl ? "var(--bg-surface)" : "var(--ink-secondary)",
                borderColor: urgencyFilter === lvl ? "var(--forest)" : "var(--border-warm)",
              }}
            >
              {lvl === "all" ? "All urgencies" : `${lvl} urgency`}
            </button>
          ))}
        </div>
        <p className="text-xs" style={{ color: "var(--ink-muted)" }}>
          {shelters.length} registered {shelters.length === 1 ? "shelter" : "shelters"}
        </p>
      </div>

      {error && <ErrorBanner message={error} onRetry={load} />}

      {loading && requests.length === 0 ? (
        <LoadingState label="Loading shelter requests..." />
      ) : filteredRequests.length === 0 ? (
        <EmptyState
          title="No shelter requests found"
          description="Register a shelter organization and submit a supply request to begin matching with available donations."
          action={
            shelters.length === 0 ? (
              <button type="button" onClick={() => setShelterModal(true)} className="btn-primary">
                Register shelter
              </button>
            ) : (
              <button type="button" onClick={() => setReqModal(true)} className="btn-primary">
                Create request
              </button>
            )
          }
        />
      ) : (
        <div className="space-y-3">
          {filteredRequests.map((req) => (
            <article key={req.id} className="surface-card p-5">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <h2 className="text-base font-semibold" style={{ color: "var(--ink-primary)" }}>
                      {req.shelter_name}
                    </h2>
                    <Badge label={req.category} tone="neutral" />
                    <SampleDataTag isDemo={req.is_demo} />
                  </div>
                  <p className="mt-1 text-sm" style={{ color: "var(--ink-secondary)" }}>
                    {req.description || "Winter essential supply request"}
                  </p>
                  <p className="mt-0.5 text-xs" style={{ color: "var(--ink-muted)" }}>
                    Delivery location: {req.delivery_location}
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <UrgencyBadge urgency={req.urgency} />
                  <RequestStatusBadge status={req.status} />
                </div>
              </div>

              <div className="mt-4">
                <ProgressBar
                  deliveredPct={req.fulfilment_pct}
                  inTransitPct={req.in_transit_pct}
                  height={9}
                />
              </div>

              <dl
                className="mt-4 grid grid-cols-2 gap-4 border-t pt-3.5 text-sm sm:grid-cols-5"
                style={{ borderColor: "var(--border-warm)" }}
              >
                <div>
                  <dt className="text-xs" style={{ color: "var(--ink-muted)" }}>
                    Required
                  </dt>
                  <dd className="tabular font-semibold">{req.required_qty}</dd>
                </div>
                <div>
                  <dt className="text-xs" style={{ color: "var(--ink-muted)" }}>
                    Allocated (in transit)
                  </dt>
                  <dd className="tabular font-semibold" style={{ color: "var(--amber)" }}>
                    {req.allocated_qty}
                    {req.pending_qty > 0 && (
                      <span className="ml-1 text-xs font-normal" style={{ color: "var(--ink-muted)" }}>
                        (+{req.pending_qty} pending)
                      </span>
                    )}
                  </dd>
                </div>
                <div>
                  <dt className="text-xs" style={{ color: "var(--ink-muted)" }}>
                    Delivered
                  </dt>
                  <dd className="tabular font-semibold" style={{ color: "var(--forest)" }}>
                    {req.delivered_qty}
                  </dd>
                </div>
                <div>
                  <dt className="text-xs" style={{ color: "var(--ink-muted)" }}>
                    Remaining
                  </dt>
                  <dd className="tabular font-semibold">{req.remaining_qty}</dd>
                </div>
                <div>
                  <dt className="text-xs" style={{ color: "var(--ink-muted)" }}>
                    Fulfilled
                  </dt>
                  <dd className="tabular font-semibold" style={{ color: "var(--forest)" }}>
                    {req.fulfilment_pct}%
                  </dd>
                </div>
              </dl>
            </article>
          ))}
        </div>
      )}

      {/* Register Shelter Modal */}
      <Modal
        open={shelterModal}
        onClose={() => setShelterModal(false)}
        title="Register shelter organization"
        description="Add a shelter or outreach organization that receives winter supplies."
      >
        <form onSubmit={handleCreateShelter} className="space-y-4">
          {shError && <ErrorBanner message={shError} />}
          <div>
            <label className="field-label" htmlFor="sh-name">
              Organization name
            </label>
            <input
              id="sh-name"
              type="text"
              className="field-input"
              placeholder="e.g. Oak Street Night Shelter"
              value={shName}
              onChange={(e) => setShName(e.target.value)}
              required
            />
          </div>
          <div>
            <label className="field-label" htmlFor="sh-address">
              Default delivery address
            </label>
            <input
              id="sh-address"
              type="text"
              className="field-input"
              placeholder="Street, district, entrance details"
              value={shAddress}
              onChange={(e) => setShAddress(e.target.value)}
              required
            />
          </div>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label className="field-label" htmlFor="sh-contact">
                Contact person
              </label>
              <input
                id="sh-contact"
                type="text"
                className="field-input"
                placeholder="Optional"
                value={shContact}
                onChange={(e) => setShContact(e.target.value)}
              />
            </div>
            <div>
              <label className="field-label" htmlFor="sh-phone">
                Phone
              </label>
              <input
                id="sh-phone"
                type="text"
                className="field-input"
                placeholder="Optional"
                value={shPhone}
                onChange={(e) => setShPhone(e.target.value)}
              />
            </div>
          </div>
          <div>
            <label className="field-label" htmlFor="sh-notes">
              Drop-off notes
            </label>
            <textarea
              id="sh-notes"
              className="field-input"
              rows={2}
              value={shNotes}
              onChange={(e) => setShNotes(e.target.value)}
            />
          </div>
          <div className="flex justify-end gap-2.5 pt-2">
            <button type="button" onClick={() => setShelterModal(false)} className="btn-secondary">
              Cancel
            </button>
            <button type="submit" disabled={submitting} className="btn-primary">
              {submitting ? "Saving..." : "Register shelter"}
            </button>
          </div>
        </form>
      </Modal>

      {/* Create Request Modal */}
      <Modal
        open={reqModal}
        onClose={() => setReqModal(false)}
        title="Create supply request"
        description="Specify the category, quantity, urgency, and delivery destination."
      >
        <form onSubmit={handleCreateRequest} className="space-y-4">
          {reqError && <ErrorBanner message={reqError} />}
          <div>
            <label className="field-label" htmlFor="req-shelter">
              Shelter organization
            </label>
            <select
              id="req-shelter"
              className="field-input"
              value={reqShelterId}
              onChange={(e) => {
                const id = e.target.value;
                setReqShelterId(id);
                const sh = shelters.find((s) => s.id === id);
                if (sh) setReqLocation(sh.address);
              }}
              required
            >
              {shelters.map((sh) => (
                <option key={sh.id} value={sh.id}>
                  {sh.name}
                </option>
              ))}
            </select>
          </div>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            <div>
              <label className="field-label" htmlFor="req-cat">
                Category
              </label>
              <select
                id="req-cat"
                className="field-input"
                value={reqCategory}
                onChange={(e) => setReqCategory(e.target.value as ItemCategory)}
              >
                {ITEM_CATEGORIES.map((cat) => (
                  <option key={cat} value={cat}>
                    {cat}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="field-label" htmlFor="req-qty">
                Quantity needed
              </label>
              <input
                id="req-qty"
                type="number"
                min={1}
                step={1}
                className="field-input tabular"
                value={reqQty}
                onChange={(e) => setReqQty(e.target.value)}
                required
              />
            </div>
            <div>
              <label className="field-label" htmlFor="req-urgency">
                Urgency
              </label>
              <select
                id="req-urgency"
                className="field-input"
                value={reqUrgency}
                onChange={(e) => setReqUrgency(e.target.value as Urgency)}
              >
                {URGENCY_LEVELS.map((u) => (
                  <option key={u} value={u}>
                    {u}
                  </option>
                ))}
              </select>
            </div>
          </div>
          <div>
            <label className="field-label" htmlFor="req-loc">
              Delivery location
            </label>
            <input
              id="req-loc"
              type="text"
              className="field-input"
              value={reqLocation}
              onChange={(e) => setReqLocation(e.target.value)}
              placeholder="Address and receiving door"
            />
          </div>
          <div>
            <label className="field-label" htmlFor="req-desc">
              Description
            </label>
            <textarea
              id="req-desc"
              className="field-input"
              rows={2}
              placeholder="Who needs these supplies and any timing details"
              value={reqDescription}
              onChange={(e) => setReqDescription(e.target.value)}
            />
          </div>
          <div className="flex justify-end gap-2.5 pt-2">
            <button type="button" onClick={() => setReqModal(false)} className="btn-secondary">
              Cancel
            </button>
            <button type="submit" disabled={submitting} className="btn-primary">
              {submitting ? "Submitting..." : "Submit request"}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
