import { useCallback, useEffect, useState } from "react";
import { Plus } from "lucide-react";
import { api } from "../api/client";
import {
  ITEM_CATEGORIES,
  type CollectionPoint,
  type InventoryItem,
  type ItemCategory,
} from "../types";
import { EmptyState } from "../components/EmptyState";
import { ErrorBanner, LoadingState } from "../components/LoadingState";
import { Modal } from "../components/Modal";
import { Badge, SampleDataTag } from "../components/StatusBadge";

interface InventoryPageProps {
  onNotify: (kind: "success" | "error", text: string) => void;
}

export function InventoryPage({ onNotify }: InventoryPageProps) {
  const [items, setItems] = useState<InventoryItem[]>([]);
  const [points, setPoints] = useState<CollectionPoint[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [categoryFilter, setCategoryFilter] = useState<string>("all");

  // Add modal
  const [addOpen, setAddOpen] = useState(false);
  const [cpId, setCpId] = useState("");
  const [category, setCategory] = useState<ItemCategory>("Blankets");
  const [itemName, setItemName] = useState("");
  const [qty, setQty] = useState("10");
  const [notes, setNotes] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  // Edit modal
  const [editing, setEditing] = useState<InventoryItem | null>(null);
  const [editQty, setEditQty] = useState("");
  const [editNotes, setEditNotes] = useState("");
  const [editError, setEditError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [invData, cpData] = await Promise.all([
        api.listInventory(),
        api.listCollectionPoints(),
      ]);
      setItems(invData);
      setPoints(cpData);
      if (cpData.length > 0 && !cpId) {
        const firstActive = cpData.find((c) => c.active);
        if (firstActive) setCpId(firstActive.id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load inventory.");
    } finally {
      setLoading(false);
    }
  }, [cpId]);

  useEffect(() => {
    load();
  }, [load]);

  const filtered = items.filter((item) =>
    categoryFilter === "all" ? true : item.category === categoryFilter
  );

  const activePoints = points.filter((p) => p.active);

  const handleAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);
    const parsedQty = Number(qty);
    if (!cpId) {
      setFormError("Select an active collection point.");
      return;
    }
    if (!Number.isInteger(parsedQty) || parsedQty < 1) {
      setFormError("Quantity must be a whole number of at least 1.");
      return;
    }
    setSubmitting(true);
    try {
      await api.createInventoryItem({
        collection_point_id: cpId,
        category,
        item_name: itemName.trim() || category,
        available_qty: parsedQty,
        notes: notes.trim(),
      });
      setAddOpen(false);
      setItemName("");
      setQty("10");
      setNotes("");
      onNotify("success", `Added ${parsedQty} ${category.toLowerCase()} to inventory.`);
      await load();
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Could not add inventory listing.");
    } finally {
      setSubmitting(false);
    }
  };

  const openEdit = (item: InventoryItem) => {
    setEditing(item);
    setEditQty(String(item.available_qty));
    setEditNotes(item.notes || "");
    setEditError(null);
  };

  const handleUpdate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editing) return;
    setEditError(null);
    const parsedQty = Number(editQty);
    if (!Number.isInteger(parsedQty) || parsedQty < 0) {
      setEditError("Available quantity must be a whole number of 0 or more.");
      return;
    }
    setSubmitting(true);
    try {
      await api.updateInventoryItem(editing.id, {
        available_qty: parsedQty,
        notes: editNotes.trim(),
      });
      setEditing(null);
      onNotify("success", "Inventory quantity updated.");
      await load();
    } catch (err) {
      setEditError(err instanceof Error ? err.message : "Failed to update inventory.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleToggleActive = async (item: InventoryItem) => {
    try {
      await api.updateInventoryItem(item.id, { active: !item.active });
      onNotify(
        "success",
        `${item.item_name} listing ${item.active ? "deactivated" : "reactivated"}.`
      );
      await load();
    } catch (err) {
      onNotify("error", err instanceof Error ? err.message : "Could not update listing status.");
    }
  };

  const totals = filtered.reduce(
    (acc, i) => {
      if (i.active) {
        acc.available += i.available_qty;
        acc.reserved += i.reserved_qty;
        acc.delivered += i.delivered_qty;
      }
      return acc;
    },
    { available: 0, reserved: 0, delivered: 0 }
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="font-display text-3xl font-semibold tracking-tight">Inventory</h1>
          <p className="mt-1 text-sm" style={{ color: "var(--ink-secondary)" }}>
            Available, reserved, and delivered winter supplies across all collection points.
          </p>
        </div>
        <button
          type="button"
          onClick={() => {
            setFormError(null);
            setAddOpen(true);
          }}
          className="btn-primary"
          disabled={activePoints.length === 0}
        >
          <Plus className="h-4 w-4" />
          Add supplies
        </button>
      </div>

      {/* Category filter + live totals */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex flex-wrap gap-1.5" role="tablist" aria-label="Filter by category">
          <button
            type="button"
            onClick={() => setCategoryFilter("all")}
            className="rounded-lg border px-3 py-1.5 text-xs font-medium"
            style={{
              backgroundColor: categoryFilter === "all" ? "var(--forest)" : "var(--bg-surface)",
              color: categoryFilter === "all" ? "var(--bg-surface)" : "var(--ink-secondary)",
              borderColor: categoryFilter === "all" ? "var(--forest)" : "var(--border-warm)",
            }}
          >
            All categories
          </button>
          {ITEM_CATEGORIES.map((cat) => (
            <button
              key={cat}
              type="button"
              onClick={() => setCategoryFilter(cat)}
              className="rounded-lg border px-3 py-1.5 text-xs font-medium"
              style={{
                backgroundColor: categoryFilter === cat ? "var(--forest)" : "var(--bg-surface)",
                color: categoryFilter === cat ? "var(--bg-surface)" : "var(--ink-secondary)",
                borderColor: categoryFilter === cat ? "var(--forest)" : "var(--border-warm)",
              }}
            >
              {cat}
            </button>
          ))}
        </div>
        <div className="flex gap-5 text-sm tabular">
          <span>
            <strong style={{ color: "var(--forest)" }}>{totals.available}</strong>{" "}
            <span style={{ color: "var(--ink-muted)" }}>available</span>
          </span>
          <span>
            <strong style={{ color: "var(--amber)" }}>{totals.reserved}</strong>{" "}
            <span style={{ color: "var(--ink-muted)" }}>reserved</span>
          </span>
          <span>
            <strong>{totals.delivered}</strong>{" "}
            <span style={{ color: "var(--ink-muted)" }}>delivered</span>
          </span>
        </div>
      </div>

      {error && <ErrorBanner message={error} onRetry={load} />}

      {loading && items.length === 0 ? (
        <LoadingState label="Loading inventory listings..." />
      ) : filtered.length === 0 ? (
        <EmptyState
          title="No inventory listings match this filter"
          description="Add donated winter essentials to an active collection point to make them available for matching."
          action={
            activePoints.length > 0 ? (
              <button type="button" onClick={() => setAddOpen(true)} className="btn-primary">
                Add supplies
              </button>
            ) : undefined
          }
        />
      ) : (
        <div className="surface-card overflow-x-auto">
          <table className="data-table">
            <thead>
              <tr>
                <th>Item & description</th>
                <th>Category</th>
                <th>Collection point</th>
                <th className="text-right">Available</th>
                <th className="text-right">Reserved</th>
                <th className="text-right">Delivered</th>
                <th>Status</th>
                <th className="text-right">Actions</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((item) => (
                <tr key={item.id}>
                  <td>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-medium" style={{ color: "var(--ink-primary)" }}>
                        {item.item_name}
                      </span>
                      <SampleDataTag isDemo={item.is_demo} />
                    </div>
                    {item.notes && (
                      <p className="mt-0.5 text-xs" style={{ color: "var(--ink-muted)" }}>
                        {item.notes}
                      </p>
                    )}
                  </td>
                  <td>
                    <Badge label={item.category} tone="neutral" />
                  </td>
                  <td style={{ color: "var(--ink-secondary)" }}>{item.collection_point_name}</td>
                  <td className="tabular text-right font-semibold" style={{ color: "var(--forest)" }}>
                    {item.available_qty}
                  </td>
                  <td className="tabular text-right font-semibold" style={{ color: "var(--amber)" }}>
                    {item.reserved_qty}
                  </td>
                  <td className="tabular text-right" style={{ color: "var(--ink-primary)" }}>
                    {item.delivered_qty}
                  </td>
                  <td>
                    <Badge
                      label={item.active ? "Active" : "Inactive"}
                      tone={item.active ? "forest" : "neutral"}
                    />
                  </td>
                  <td className="text-right whitespace-nowrap">
                    <div className="inline-flex items-center gap-2">
                      <button
                        type="button"
                        onClick={() => openEdit(item)}
                        className="btn-secondary py-1 px-2.5 text-xs"
                      >
                        Update
                      </button>
                      <button
                        type="button"
                        onClick={() => handleToggleActive(item)}
                        className={item.active ? "btn-danger-ghost py-1 px-2.5" : "btn-secondary py-1 px-2.5 text-xs"}
                      >
                        {item.active ? "Deactivate" : "Activate"}
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Add supply modal */}
      <Modal
        open={addOpen}
        onClose={() => setAddOpen(false)}
        title="Add winter supplies"
        description="Log newly donated stock at an active collection point."
      >
        <form onSubmit={handleAdd} className="space-y-4">
          {formError && <ErrorBanner message={formError} />}
          <div>
            <label className="field-label" htmlFor="inv-cp">
              Collection point
            </label>
            <select
              id="inv-cp"
              className="field-input"
              value={cpId}
              onChange={(e) => setCpId(e.target.value)}
              required
            >
              {activePoints.map((cp) => (
                <option key={cp.id} value={cp.id}>
                  {cp.name}
                </option>
              ))}
            </select>
          </div>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label className="field-label" htmlFor="inv-cat">
                Category
              </label>
              <select
                id="inv-cat"
                className="field-input"
                value={category}
                onChange={(e) => setCategory(e.target.value as ItemCategory)}
              >
                {ITEM_CATEGORIES.map((cat) => (
                  <option key={cat} value={cat}>
                    {cat}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="field-label" htmlFor="inv-qty">
                Quantity available
              </label>
              <input
                id="inv-qty"
                type="number"
                min={1}
                step={1}
                className="field-input tabular"
                value={qty}
                onChange={(e) => setQty(e.target.value)}
                required
              />
            </div>
          </div>
          <div>
            <label className="field-label" htmlFor="inv-name">
              Item label
            </label>
            <input
              id="inv-name"
              type="text"
              className="field-input"
              placeholder={`e.g. Heavy wool ${category.toLowerCase()}`}
              value={itemName}
              onChange={(e) => setItemName(e.target.value)}
            />
          </div>
          <div>
            <label className="field-label" htmlFor="inv-notes">
              Condition & packing notes
            </label>
            <textarea
              id="inv-notes"
              className="field-input"
              rows={2}
              placeholder="Sizes, cleanliness, or pickup guidance"
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
            />
          </div>
          <div className="flex justify-end gap-2.5 pt-2">
            <button type="button" onClick={() => setAddOpen(false)} className="btn-secondary">
              Cancel
            </button>
            <button type="submit" disabled={submitting} className="btn-primary">
              {submitting ? "Adding..." : "Add inventory"}
            </button>
          </div>
        </form>
      </Modal>

      {/* Update modal */}
      <Modal
        open={Boolean(editing)}
        onClose={() => setEditing(null)}
        title="Update inventory"
        description={
          editing
            ? `${editing.item_name} at ${editing.collection_point_name} (${editing.reserved_qty} currently reserved)`
            : undefined
        }
      >
        <form onSubmit={handleUpdate} className="space-y-4">
          {editError && <ErrorBanner message={editError} />}
          <div>
            <label className="field-label" htmlFor="edit-qty">
              Available (unreserved) quantity
            </label>
            <input
              id="edit-qty"
              type="number"
              min={0}
              step={1}
              className="field-input tabular"
              value={editQty}
              onChange={(e) => setEditQty(e.target.value)}
              required
            />
            <p className="mt-1 text-xs" style={{ color: "var(--ink-muted)" }}>
              Reserved quantities in active deliveries are protected and cannot be overwritten here.
            </p>
          </div>
          <div>
            <label className="field-label" htmlFor="edit-notes">
              Notes
            </label>
            <textarea
              id="edit-notes"
              className="field-input"
              rows={2}
              value={editNotes}
              onChange={(e) => setEditNotes(e.target.value)}
            />
          </div>
          <div className="flex justify-end gap-2.5 pt-2">
            <button type="button" onClick={() => setEditing(null)} className="btn-secondary">
              Cancel
            </button>
            <button type="submit" disabled={submitting} className="btn-primary">
              {submitting ? "Updating..." : "Save changes"}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
