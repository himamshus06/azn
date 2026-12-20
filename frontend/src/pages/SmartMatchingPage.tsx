import { useCallback, useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { api } from "../api/client";
import type { MatchResult, MatchingResponse } from "../types";
import type { PageId } from "../components/Layout";
import { EmptyState } from "../components/EmptyState";
import { ErrorBanner, LoadingState } from "../components/LoadingState";
import { ProgressBar } from "../components/ProgressBar";
import {
  Badge,
  MatchStatusBadge,
  SampleDataTag,
  UrgencyBadge,
} from "../components/StatusBadge";

interface SmartMatchingPageProps {
  onNavigate: (page: PageId) => void;
  onNotify: (kind: "success" | "error", text: string) => void;
}

export function SmartMatchingPage({ onNavigate, onNotify }: SmartMatchingPageProps) {
  const [data, setData] = useState<MatchingResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [allocatingId, setAllocatingId] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setData(await api.getMatching(true));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not run matching engine.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const handleAllocate = async (match: MatchResult) => {
    setAllocatingId(match.request_id);
    try {
      const created = await api.allocateFromMatch({
        request_id: match.request_id,
        allocations: match.suggested_allocations.map((a) => ({
          inventory_item_id: a.inventory_item_id,
          quantity: a.proposed_qty,
        })),
      });
      onNotify(
        "success",
        `Created ${created.length} pending ${created.length === 1 ? "delivery task" : "delivery tasks"} for ${match.shelter_name}. Volunteers can now claim and reserve the stock.`
      );
      await load();
    } catch (err) {
      onNotify("error", err instanceof Error ? err.message : "Allocation failed.");
    } finally {
      setAllocatingId(null);
    }
  };

  if (loading && !data) return <LoadingState label="Running deterministic matching engine..." />;
  if (error && !data) return <ErrorBanner message={error} onRetry={load} />;
  if (!data) return null;

  const { summary, matches, algorithm } = data;
  const shortageEntries = Object.entries(summary.shortages_by_category);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="font-display text-3xl font-semibold tracking-tight">Smart Matching</h1>
          <p className="mt-1 text-sm" style={{ color: "var(--ink-secondary)" }}>
            Transparent, deterministic Python algorithm pairing priority requests with unreserved inventory across multiple collection points.
          </p>
        </div>
        <div className="flex gap-2.5">
          <button type="button" onClick={load} className="btn-secondary">
            <RefreshCw className="h-4 w-4" />
            Recompute matches
          </button>
          <button type="button" onClick={() => onNavigate("deliveries")} className="btn-primary">
            View deliveries
          </button>
        </div>
      </div>

      {/* Summary metrics + algorithm rules */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <div className="surface-card grid grid-cols-3 divide-x p-5 lg:col-span-2" style={{ borderColor: "var(--border-warm)" }}>
          <div className="pr-4">
            <p className="text-xs font-medium" style={{ color: "var(--ink-muted)" }}>
              Full matches
            </p>
            <p className="tabular mt-1 font-display text-3xl font-medium" style={{ color: "var(--forest)" }}>
              {summary.full_matches}
            </p>
            <p className="mt-1 text-xs" style={{ color: "var(--ink-secondary)" }}>
              {summary.partial_matches} partial, {summary.no_stock} no stock
            </p>
          </div>
          <div className="px-4" style={{ borderColor: "var(--border-warm)" }}>
            <p className="text-xs font-medium" style={{ color: "var(--ink-muted)" }}>
              Units proposed
            </p>
            <p className="tabular mt-1 font-display text-3xl font-medium" style={{ color: "var(--forest)" }}>
              {summary.total_proposed_units}
            </p>
            <p className="mt-1 text-xs" style={{ color: "var(--ink-secondary)" }}>
              of {summary.total_net_need_units} net units needed
            </p>
          </div>
          <div className="pl-4" style={{ borderColor: "var(--border-warm)" }}>
            <p className="text-xs font-medium" style={{ color: "var(--ink-muted)" }}>
              Total shortage
            </p>
            <p
              className="tabular mt-1 font-display text-3xl font-medium"
              style={{ color: summary.total_shortage_units > 0 ? "var(--danger)" : "var(--forest)" }}
            >
              {summary.total_shortage_units}
            </p>
            <p className="mt-1 text-xs" style={{ color: "var(--ink-secondary)" }}>
              {shortageEntries.length > 0
                ? shortageEntries.map(([cat, qty]) => `${cat}: ${qty}`).join(", ")
                : "No category shortages"}
            </p>
          </div>
        </div>

        <div className="surface-card p-5">
          <p className="text-xs font-medium" style={{ color: "var(--ink-muted)" }}>
            Algorithm policy
          </p>
          <p className="mt-1 text-sm font-semibold" style={{ color: "var(--ink-primary)" }}>
            {algorithm.name}
          </p>
          <p className="mt-1.5 text-xs leading-relaxed" style={{ color: "var(--ink-secondary)" }}>
            Priority: {algorithm.priority_order.join(" → ")}. Sources picked by {algorithm.source_selection}.
          </p>
        </div>
      </div>

      {error && <ErrorBanner message={error} onRetry={load} />}

      {matches.length === 0 ? (
        <EmptyState
          title="No outstanding requests to match"
          description="Every shelter request is fulfilled or closed. New open requests will appear here automatically."
          action={
            <button type="button" onClick={() => onNavigate("requests")} className="btn-primary">
              Go to Shelter Requests
            </button>
          }
        />
      ) : (
        <div className="space-y-4">
          {matches.map((match) => (
            <article key={match.request_id} className="surface-card p-5">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <h2 className="text-lg font-semibold" style={{ color: "var(--ink-primary)" }}>
                      {match.shelter_name}
                    </h2>
                    <Badge label={match.category} tone="neutral" />
                    <SampleDataTag isDemo={match.is_demo} />
                  </div>
                  <p className="mt-0.5 text-xs" style={{ color: "var(--ink-muted)" }}>
                    Deliver to {match.delivery_location}
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <UrgencyBadge urgency={match.urgency} />
                  <MatchStatusBadge status={match.match_status} />
                </div>
              </div>

              {/* Key allocation numbers */}
              <dl
                className="mt-4 grid grid-cols-2 gap-4 rounded-lg border p-3.5 text-sm sm:grid-cols-5"
                style={{
                  backgroundColor: "var(--bg-cream)",
                  borderColor: "var(--border-warm)",
                }}
              >
                <div>
                  <dt className="text-xs" style={{ color: "var(--ink-muted)" }}>
                    Required
                  </dt>
                  <dd className="tabular font-semibold">{match.required_qty}</dd>
                </div>
                <div>
                  <dt className="text-xs" style={{ color: "var(--ink-muted)" }}>
                    Available pool
                  </dt>
                  <dd className="tabular font-semibold">{match.available_pool_qty}</dd>
                </div>
                <div>
                  <dt className="text-xs" style={{ color: "var(--ink-muted)" }}>
                    Proposed allocation
                  </dt>
                  <dd className="tabular font-semibold" style={{ color: "var(--forest)" }}>
                    {match.proposed_allocation_qty}
                  </dd>
                </div>
                <div>
                  <dt className="text-xs" style={{ color: "var(--ink-muted)" }}>
                    Remaining shortage
                  </dt>
                  <dd
                    className="tabular font-semibold"
                    style={{
                      color: match.remaining_shortage > 0 ? "var(--danger)" : "var(--forest)",
                    }}
                  >
                    {match.remaining_shortage}
                  </dd>
                </div>
                <div>
                  <dt className="text-xs" style={{ color: "var(--ink-muted)" }}>
                    Projected coverage
                  </dt>
                  <dd className="tabular font-semibold">{match.projected_fulfilment_pct}%</dd>
                </div>
              </dl>

              <div className="mt-3">
                <ProgressBar
                  deliveredPct={match.current_fulfilment_pct}
                  inTransitPct={Math.max(
                    0,
                    match.projected_fulfilment_pct - match.current_fulfilment_pct
                  )}
                  height={8}
                />
              </div>

              {/* Proposed collection point breakdown */}
              <div className="mt-4">
                {match.suggested_allocations.length > 0 ? (
                  <div className="space-y-2">
                    <p className="text-xs font-medium" style={{ color: "var(--ink-secondary)" }}>
                      Suggested collection points ({match.suggested_allocations.length}{" "}
                      {match.suggested_allocations.length === 1 ? "stop" : "stops"})
                    </p>
                    <div className="overflow-x-auto rounded-lg border" style={{ borderColor: "var(--border-warm)" }}>
                      <table className="data-table">
                        <thead>
                          <tr>
                            <th>Collection point</th>
                            <th>Item</th>
                            <th className="text-right">In stock</th>
                            <th className="text-right">Proposed pickup</th>
                          </tr>
                        </thead>
                        <tbody>
                          {match.suggested_allocations.map((alloc) => (
                            <tr key={alloc.inventory_item_id}>
                              <td>
                                <p className="font-medium" style={{ color: "var(--ink-primary)" }}>
                                  {alloc.collection_point_name}
                                </p>
                                <p className="text-xs" style={{ color: "var(--ink-muted)" }}>
                                  {alloc.collection_point_address}
                                </p>
                              </td>
                              <td style={{ color: "var(--ink-secondary)" }}>{alloc.item_name}</td>
                              <td className="tabular text-right">{alloc.available_qty}</td>
                              <td className="tabular text-right font-semibold" style={{ color: "var(--forest)" }}>
                                {alloc.proposed_qty}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                    <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
                      <p className="text-xs" style={{ color: "var(--ink-muted)" }}>
                        Creates pending delivery task(s). Inventory is reserved atomically when a volunteer claims a task.
                      </p>
                      <button
                        type="button"
                        disabled={allocatingId === match.request_id}
                        onClick={() => handleAllocate(match)}
                        className="btn-primary"
                      >
                        {allocatingId === match.request_id
                          ? "Creating deliveries..."
                          : `Create delivery allocation (${match.proposed_allocation_qty})`}
                      </button>
                    </div>
                  </div>
                ) : match.match_status === "Already Allocated" ? (
                  <p className="text-sm" style={{ color: "var(--ink-secondary)" }}>
                    Full quantity is already covered by delivered, reserved, or pending deliveries ({match.allocated_qty} reserved, {match.pending_qty} pending).
                  </p>
                ) : (
                  <p className="text-sm" style={{ color: "var(--danger)" }}>
                    No unreserved {match.category.toLowerCase()} are currently available for this request. Add inventory at a collection point to resolve the shortage of {match.remaining_shortage} units.
                  </p>
                )}
              </div>
            </article>
          ))}
        </div>
      )}
    </div>
  );
}
