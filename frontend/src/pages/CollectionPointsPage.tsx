import { useCallback, useEffect, useState } from "react";
import { Plus } from "lucide-react";
import { api } from "../api/client";
import type { CollectionPoint } from "../types";
import { EmptyState } from "../components/EmptyState";
import { ErrorBanner, LoadingState } from "../components/LoadingState";
import { Modal } from "../components/Modal";
import { Badge, SampleDataTag } from "../components/StatusBadge";

interface CollectionPointsPageProps {
  onNotify: (kind: "success" | "error", text: string) => void;
}

export function CollectionPointsPage({ onNotify }: CollectionPointsPageProps) {
  const [points, setPoints] = useState<CollectionPoint[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [modalOpen, setModalOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const [name, setName] = useState("");
  const [address, setAddress] = useState("");
  const [contactName, setContactName] = useState("");
  const [contactPhone, setContactPhone] = useState("");
  const [notes, setNotes] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setPoints(await api.listCollectionPoints());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load collection points.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);
    if (!name.trim() || !address.trim()) {
      setFormError("Collection point name and address are required.");
      return;
    }
    setSubmitting(true);
    try {
      await api.createCollectionPoint({
        name: name.trim(),
        address: address.trim(),
        contact_name: contactName.trim(),
        contact_phone: contactPhone.trim(),
        notes: notes.trim(),
      });
      setModalOpen(false);
      setName("");
      setAddress("");
      setContactName("");
      setContactPhone("");
      setNotes("");
      onNotify("success", "Collection point registered.");
      await load();
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Could not register collection point.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleToggleActive = async (cp: CollectionPoint) => {
    try {
      await api.updateCollectionPoint(cp.id, { active: !cp.active });
      onNotify(
        "success",
        `${cp.name} ${cp.active ? "deactivated" : "reactivated"}.`
      );
      await load();
    } catch (err) {
      onNotify("error", err instanceof Error ? err.message : "Could not update status.");
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="font-display text-3xl font-semibold tracking-tight">Collection Points</h1>
          <p className="mt-1 text-sm" style={{ color: "var(--ink-secondary)" }}>
            Community hubs, libraries, and centers holding donated winter supplies.
          </p>
        </div>
        <button type="button" onClick={() => setModalOpen(true)} className="btn-primary">
          <Plus className="h-4 w-4" />
          Register collection point
        </button>
      </div>

      {error && <ErrorBanner message={error} onRetry={load} />}

      {loading && points.length === 0 ? (
        <LoadingState label="Loading collection points..." />
      ) : points.length === 0 ? (
        <EmptyState
          title="No collection points yet"
          description="Register a local drop-off center or community hall so volunteers can collect donated winter essentials."
          action={
            <button type="button" onClick={() => setModalOpen(true)} className="btn-primary">
              Register first collection point
            </button>
          }
        />
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          {points.map((cp) => (
            <article key={cp.id} className="surface-card flex flex-col justify-between p-5">
              <div>
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="min-w-0">
                    <h2 className="text-base font-semibold" style={{ color: "var(--ink-primary)" }}>
                      {cp.name}
                    </h2>
                    <p className="mt-0.5 text-sm" style={{ color: "var(--ink-secondary)" }}>
                      {cp.address}
                    </p>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <SampleDataTag isDemo={cp.is_demo} />
                    <Badge
                      label={cp.active ? "Active" : "Inactive"}
                      tone={cp.active ? "forest" : "neutral"}
                    />
                  </div>
                </div>

                {(cp.contact_name || cp.contact_phone) && (
                  <p className="mt-3 text-xs" style={{ color: "var(--ink-muted)" }}>
                    Contact: {cp.contact_name || "On-site coordinator"}
                    {cp.contact_phone ? ` (${cp.contact_phone})` : ""}
                  </p>
                )}
                {cp.notes && (
                  <p className="mt-2 text-xs leading-relaxed" style={{ color: "var(--ink-secondary)" }}>
                    {cp.notes}
                  </p>
                )}
              </div>

              <div
                className="mt-5 flex flex-wrap items-center justify-between gap-4 border-t pt-4"
                style={{ borderColor: "var(--border-warm)" }}
              >
                <div className="flex gap-5 text-sm">
                  <div>
                    <span className="tabular font-semibold" style={{ color: "var(--forest)" }}>
                      {cp.available_qty}
                    </span>
                    <span className="ml-1 text-xs" style={{ color: "var(--ink-muted)" }}>
                      available
                    </span>
                  </div>
                  <div>
                    <span className="tabular font-semibold" style={{ color: "var(--amber)" }}>
                      {cp.reserved_qty}
                    </span>
                    <span className="ml-1 text-xs" style={{ color: "var(--ink-muted)" }}>
                      reserved
                    </span>
                  </div>
                  <div>
                    <span className="tabular font-semibold" style={{ color: "var(--ink-primary)" }}>
                      {cp.delivered_qty}
                    </span>
                    <span className="ml-1 text-xs" style={{ color: "var(--ink-muted)" }}>
                      delivered
                    </span>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => handleToggleActive(cp)}
                  className={cp.active ? "btn-danger-ghost" : "btn-secondary text-xs"}
                >
                  {cp.active ? "Deactivate" : "Reactivate"}
                </button>
              </div>
            </article>
          ))}
        </div>
      )}

      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title="Register collection point"
        description="Add a drop-off site where winter supplies are stored for volunteer pickup."
      >
        <form onSubmit={handleSubmit} className="space-y-4">
          {formError && <ErrorBanner message={formError} />}
          <div>
            <label className="field-label" htmlFor="cp-name">
              Location name
            </label>
            <input
              id="cp-name"
              type="text"
              className="field-input"
              placeholder="e.g. Eastside Community Center"
              value={name}
              onChange={(e) => setName(e.target.value)}
              required
            />
          </div>
          <div>
            <label className="field-label" htmlFor="cp-address">
              Street address
            </label>
            <input
              id="cp-address"
              type="text"
              className="field-input"
              placeholder="Street, neighborhood, pickup entrance"
              value={address}
              onChange={(e) => setAddress(e.target.value)}
              required
            />
          </div>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label className="field-label" htmlFor="cp-contact">
                Coordinator name
              </label>
              <input
                id="cp-contact"
                type="text"
                className="field-input"
                placeholder="Optional"
                value={contactName}
                onChange={(e) => setContactName(e.target.value)}
              />
            </div>
            <div>
              <label className="field-label" htmlFor="cp-phone">
                Contact phone
              </label>
              <input
                id="cp-phone"
                type="text"
                className="field-input"
                placeholder="Optional"
                value={contactPhone}
                onChange={(e) => setContactPhone(e.target.value)}
              />
            </div>
          </div>
          <div>
            <label className="field-label" htmlFor="cp-notes">
              Pickup notes & hours
            </label>
            <textarea
              id="cp-notes"
              className="field-input"
              rows={3}
              placeholder="Opening hours, loading zone, or contact instructions"
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
            />
          </div>
          <div className="flex justify-end gap-2.5 pt-2">
            <button type="button" onClick={() => setModalOpen(false)} className="btn-secondary">
              Cancel
            </button>
            <button type="submit" disabled={submitting} className="btn-primary">
              {submitting ? "Saving..." : "Register location"}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
