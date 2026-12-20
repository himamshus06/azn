import { useCallback, useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { api } from "../api/client";
import type { DashboardResponse } from "../types";
import type { PageId } from "../components/Layout";
import { ErrorBanner, LoadingState } from "../components/LoadingState";
import { ProgressBar } from "../components/ProgressBar";
import {
  MatchStatusBadge,
  SampleDataTag,
  UrgencyBadge,
} from "../components/StatusBadge";
import { formatRelativeTime } from "../lib/format";

interface DashboardPageProps {
  onNavigate: (page: PageId) => void;
  onNotify: (kind: "success" | "error", text: string) => void;
}

export function DashboardPage({ onNavigate, onNotify }: DashboardPageProps) {
  const [data, setData] = useState<DashboardResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [allocatingId, setAllocatingId] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getDashboard();
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load dashboard data.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const handleQuickAllocate = async (requestId: string, shelterName: string) => {
    setAllocatingId(requestId);
    try {
      const created = await api.allocateFromMatch({ request_id: requestId });
      onNotify(
        "success",
        `Created ${created.length} pending ${created.length === 1 ? "delivery" : "deliveries"} for ${shelterName}.`
      );
      await load();
    } catch (err) {
      onNotify("error", err instanceof Error ? err.message : "Failed to create delivery allocation.");
    } finally {
      setAllocatingId(null);
    }
  };

  if (loading && !data) return <LoadingState label="Loading coordination overview..." />;
  if (error && !data) return <ErrorBanner message={error} onRetry={load} />;
  if (!data) return null;

  const m = data.metrics;

  const kpis = [
    {
      label: "Available supplies",
      value: m.total_available_supplies,
      detail: `${m.total_reserved_supplies} reserved in transit`,
      accent: "var(--forest)",
    },
    {
      label: "Outstanding requests",
      value: m.outstanding_requests,
      detail: `${m.high_urgency_requests} high urgency`,
      accent: m.high_urgency_requests > 0 ? "var(--amber)" : "var(--ink-primary)",
    },
    {
      label: "Active deliveries",
      value: m.active_deliveries,
      detail: `${m.pending_deliveries} awaiting volunteer`,
      accent: "var(--amber)",
    },
    {
      label: "Supplies delivered",
      value: m.total_supplies_delivered,
      detail: `${m.completed_deliveries} completed ${m.completed_deliveries === 1 ? "trip" : "trips"}`,
      accent: "var(--forest)",
    },
  ];

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="font-display text-3xl font-semibold tracking-tight" style={{ color: "var(--ink-primary)" }}>
            Coordination Dashboard
          </h1>
          <p className="mt-1 text-sm" style={{ color: "var(--ink-secondary)" }}>
            Live summary of donated stock, urgent shelter requests, and active deliveries.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2.5">
          {data.has_demo_data && <SampleDataTag isDemo />}
          <button type="button" onClick={load} className="btn-secondary">
            <RefreshCw className="h-4 w-4" />
            Refresh
          </button>
          <button type="button" onClick={() => onNavigate("matching")} className="btn-primary">
            Run Smart Matching
          </button>
        </div>
      </div>

      {error && <ErrorBanner message={error} onRetry={load} />}

      {/* KPI summary row */}
      <section
        className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4"
        aria-label="Key coordination figures"
      >
        {kpis.map((kpi) => (
          <div key={kpi.label} className="surface-card p-5">
            <p className="text-sm font-medium" style={{ color: "var(--ink-secondary)" }}>
              {kpi.label}
            </p>
            <p
              className="tabular mt-2 font-display text-4xl font-medium leading-none"
              style={{ color: kpi.accent }}
            >
              {kpi.value}
            </p>
            <p className="mt-2.5 text-xs" style={{ color: "var(--ink-muted)" }}>
              {kpi.detail}
            </p>
          </div>
        ))}
      </section>

      {/* Main split: Urgent requests + Suggested matches */}
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
        {/* Urgent requests */}
        <section className="surface-card flex flex-col">
          <div
            className="flex items-center justify-between border-b px-5 py-4"
            style={{ borderColor: "var(--border-warm)" }}
          >
            <div>
              <h2 className="text-base font-semibold" style={{ color: "var(--ink-primary)" }}>
                Urgent shelter requests
              </h2>
              <p className="text-xs" style={{ color: "var(--ink-muted)" }}>
                High-priority needs awaiting confirmed delivery
              </p>
            </div>
            <button
              type="button"
              onClick={() => onNavigate("requests")}
              className="text-sm font-medium hover:underline"
              style={{ color: "var(--forest)" }}
            >
              View all
            </button>
          </div>

          <div className="divide-y" style={{ borderColor: "var(--border-warm)" }}>
            {data.urgent_requests.length === 0 ? (
              <p className="px-5 py-8 text-sm" style={{ color: "var(--ink-muted)" }}>
                No high-urgency requests are currently open.
              </p>
            ) : (
              data.urgent_requests.map((req) => (
                <div
                  key={req.id}
                  className="px-5 py-4"
                  style={{ borderColor: "var(--border-warm)" }}
                >
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <p className="font-medium" style={{ color: "var(--ink-primary)" }}>
                          {req.shelter_name}
                        </p>
                        <SampleDataTag isDemo={req.is_demo} />
                      </div>
                      <p className="mt-0.5 text-sm" style={{ color: "var(--ink-secondary)" }}>
                        {req.category}: <span className="tabular font-medium">{req.remaining_qty}</span> remaining of{" "}
                        <span className="tabular">{req.required_qty}</span>
                      </p>
                    </div>
                    <UrgencyBadge urgency={req.urgency} />
                  </div>
                  <div className="mt-3">
                    <ProgressBar
                      deliveredPct={req.fulfilment_pct}
                      inTransitPct={req.in_transit_pct}
                    />
                    <div className="mt-1.5 flex justify-between text-xs tabular" style={{ color: "var(--ink-muted)" }}>
                      <span>{req.delivered_qty} delivered</span>
                      <span>
                        {req.allocated_qty} reserved, {req.pending_qty} pending
                      </span>
                    </div>
                  </div>
                </div>
              ))
            )}
          </div>
        </section>

        {/* Suggested matches */}
        <section className="surface-card flex flex-col">
          <div
            className="flex items-center justify-between border-b px-5 py-4"
            style={{ borderColor: "var(--border-warm)" }}
          >
            <div>
              <h2 className="text-base font-semibold" style={{ color: "var(--ink-primary)" }}>
                Suggested matches
              </h2>
              <p className="text-xs" style={{ color: "var(--ink-muted)" }}>
                Deterministic multi-point allocations ready to queue
              </p>
            </div>
            <button
              type="button"
              onClick={() => onNavigate("matching")}
              className="text-sm font-medium hover:underline"
              style={{ color: "var(--forest)" }}
            >
              Open matcher
            </button>
          </div>

          <div className="divide-y" style={{ borderColor: "var(--border-warm)" }}>
            {data.suggested_matches.length === 0 ? (
              <p className="px-5 py-8 text-sm" style={{ color: "var(--ink-muted)" }}>
                All open requests are currently matched or delivered.
              </p>
            ) : (
              data.suggested_matches.map((match) => (
                <div
                  key={match.request_id}
                  className="px-5 py-4"
                  style={{ borderColor: "var(--border-warm)" }}
                >
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0">
                      <p className="font-medium" style={{ color: "var(--ink-primary)" }}>
                        {match.shelter_name}
                      </p>
                      <p className="mt-0.5 text-sm" style={{ color: "var(--ink-secondary)" }}>
                        {match.category} — propose{" "}
                        <span className="tabular font-semibold" style={{ color: "var(--forest)" }}>
                          {match.proposed_allocation_qty}
                        </span>{" "}
                        of <span className="tabular">{match.net_need_qty}</span> needed
                        {match.remaining_shortage > 0 && (
                          <span className="tabular" style={{ color: "var(--danger)" }}>
                            {" "}
                            ({match.remaining_shortage} short)
                          </span>
                        )}
                      </p>
                    </div>
                    <MatchStatusBadge status={match.match_status} />
                  </div>

                  {match.suggested_allocations.length > 0 && (
                    <div className="mt-2.5 flex flex-wrap items-center justify-between gap-3">
                      <p className="text-xs" style={{ color: "var(--ink-muted)" }}>
                        {match.suggested_allocations
                          .map((a) => `${a.collection_point_name.split(" — ")[0]} (${a.proposed_qty})`)
                          .join(" + ")}
                      </p>
                      <button
                        type="button"
                        disabled={allocatingId === match.request_id}
                        onClick={() => handleQuickAllocate(match.request_id, match.shelter_name)}
                        className="btn-secondary py-1.5 text-xs"
                      >
                        {allocatingId === match.request_id ? "Creating..." : "Create delivery"}
                      </button>
                    </div>
                  )}
                </div>
              ))
            )}
          </div>
        </section>
      </div>

      {/* Recent activity + network snapshot */}
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-3">
        <section className="surface-card xl:col-span-2">
          <div
            className="border-b px-5 py-4"
            style={{ borderColor: "var(--border-warm)" }}
          >
            <h2 className="text-base font-semibold" style={{ color: "var(--ink-primary)" }}>
              Recent activity
            </h2>
          </div>
          <div className="divide-y" style={{ borderColor: "var(--border-warm)" }}>
            {data.recent_activity.length === 0 ? (
              <p className="px-5 py-8 text-sm" style={{ color: "var(--ink-muted)" }}>
                Activity will appear here as supplies, requests, and deliveries are recorded.
              </p>
            ) : (
              data.recent_activity.map((event) => (
                <div
                  key={event.id}
                  className="flex items-start justify-between gap-4 px-5 py-3 text-sm"
                  style={{ borderColor: "var(--border-warm)" }}
                >
                  <span style={{ color: "var(--ink-primary)" }}>{event.summary}</span>
                  <span
                    className="shrink-0 text-xs tabular"
                    style={{ color: "var(--ink-muted)" }}
                  >
                    {formatRelativeTime(event.created_at)}
                  </span>
                </div>
              ))
            )}
          </div>
        </section>

        <section className="surface-card p-5">
          <h2 className="text-base font-semibold" style={{ color: "var(--ink-primary)" }}>
            Network capacity
          </h2>
          <p className="mt-0.5 text-xs" style={{ color: "var(--ink-muted)" }}>
            Registered participants coordinating winter warmth
          </p>
          <dl className="mt-5 space-y-3.5 text-sm">
            <div className="flex items-center justify-between border-b pb-3" style={{ borderColor: "var(--border-warm)" }}>
              <dt style={{ color: "var(--ink-secondary)" }}>Active collection points</dt>
              <dd className="tabular font-semibold" style={{ color: "var(--ink-primary)" }}>
                {m.active_collection_points}
              </dd>
            </div>
            <div className="flex items-center justify-between border-b pb-3" style={{ borderColor: "var(--border-warm)" }}>
              <dt style={{ color: "var(--ink-secondary)" }}>Registered shelters</dt>
              <dd className="tabular font-semibold" style={{ color: "var(--ink-primary)" }}>
                {m.registered_shelters}
              </dd>
            </div>
            <div className="flex items-center justify-between border-b pb-3" style={{ borderColor: "var(--border-warm)" }}>
              <dt style={{ color: "var(--ink-secondary)" }}>Active volunteers</dt>
              <dd className="tabular font-semibold" style={{ color: "var(--ink-primary)" }}>
                {m.active_volunteers}
              </dd>
            </div>
            <div className="flex items-center justify-between">
              <dt style={{ color: "var(--ink-secondary)" }}>Unmatched shortage units</dt>
              <dd
                className="tabular font-semibold"
                style={{
                  color:
                    data.matching_summary.total_shortage_units > 0
                      ? "var(--danger)"
                      : "var(--forest)",
                }}
              >
                {data.matching_summary.total_shortage_units}
              </dd>
            </div>
          </dl>
          <button
            type="button"
            onClick={() => onNavigate("impact")}
            className="btn-secondary mt-5 w-full"
          >
            Open Impact & Statistics
          </button>
        </section>
      </div>
    </div>
  );
}
