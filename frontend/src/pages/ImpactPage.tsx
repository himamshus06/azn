import { useCallback, useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { api } from "../api/client";
import type { ImpactResponse } from "../types";
import { ErrorBanner, LoadingState } from "../components/LoadingState";
import { ProgressBar } from "../components/ProgressBar";
import { Badge, SampleDataTag } from "../components/StatusBadge";

export function ImpactPage() {
  const [data, setData] = useState<ImpactResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setData(await api.getImpact());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load impact statistics.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  if (loading && !data) return <LoadingState label="Computing impact statistics..." />;
  if (error && !data) return <ErrorBanner message={error} onRetry={load} />;
  if (!data) return null;

  const s = data.summary;

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="font-display text-3xl font-semibold tracking-tight">Impact & Statistics</h1>
          <p className="mt-1 text-sm" style={{ color: "var(--ink-secondary)" }}>
            Verified supply movement derived directly from collection points, requests, and confirmed deliveries.
          </p>
        </div>
        <button type="button" onClick={load} className="btn-secondary">
          <RefreshCw className="h-4 w-4" />
          Refresh
        </button>
      </div>

      {/* Headline figures */}
      <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <div className="surface-card p-5">
          <p className="text-sm font-medium" style={{ color: "var(--ink-secondary)" }}>
            Overall fulfilment
          </p>
          <p className="tabular mt-2 font-display text-4xl font-medium" style={{ color: "var(--forest)" }}>
            {s.overall_fulfilment_pct}%
          </p>
          <p className="mt-2 text-xs" style={{ color: "var(--ink-muted)" }}>
            {s.fulfilled_requests} of {s.total_requests} requests fulfilled
          </p>
        </div>
        <div className="surface-card p-5">
          <p className="text-sm font-medium" style={{ color: "var(--ink-secondary)" }}>
            Total delivered units
          </p>
          <p className="tabular mt-2 font-display text-4xl font-medium" style={{ color: "var(--forest)" }}>
            {s.total_delivered_units}
          </p>
          <p className="mt-2 text-xs tabular" style={{ color: "var(--ink-muted)" }}>
            {s.live_delivered_units} live, {s.demo_delivered_units} sample data
          </p>
        </div>
        <div className="surface-card p-5">
          <p className="text-sm font-medium" style={{ color: "var(--ink-secondary)" }}>
            Reserved in transit
          </p>
          <p className="tabular mt-2 font-display text-4xl font-medium" style={{ color: "var(--amber)" }}>
            {s.total_reserved_units}
          </p>
          <p className="mt-2 text-xs" style={{ color: "var(--ink-muted)" }}>
            {s.active_deliveries} active {s.active_deliveries === 1 ? "delivery" : "deliveries"}
          </p>
        </div>
        <div className="surface-card p-5">
          <p className="text-sm font-medium" style={{ color: "var(--ink-secondary)" }}>
            Available stock
          </p>
          <p className="tabular mt-2 font-display text-4xl font-medium" style={{ color: "var(--ink-primary)" }}>
            {s.total_available_units}
          </p>
          <p className="mt-2 text-xs" style={{ color: "var(--ink-muted)" }}>
            {s.completed_deliveries} completed deliveries
          </p>
        </div>
      </section>

      {/* Supply vs Demand by category */}
      <section className="surface-card overflow-x-auto">
        <div className="border-b px-5 py-4" style={{ borderColor: "var(--border-warm)" }}>
          <h2 className="text-base font-semibold">Supply and demand by category</h2>
          <p className="text-xs" style={{ color: "var(--ink-muted)" }}>
            Compare available unreserved donations against outstanding shelter requests
          </p>
        </div>
        <table className="data-table">
          <thead>
            <tr>
              <th>Category</th>
              <th className="text-right">Available</th>
              <th className="text-right">Reserved</th>
              <th className="text-right">Delivered</th>
              <th className="text-right">Requested</th>
              <th className="text-right">Unfulfilled</th>
              <th className="min-w-[160px]">Fulfilment</th>
            </tr>
          </thead>
          <tbody>
            {data.by_category.map((row) => {
              const pct =
                row.requested_qty > 0
                  ? Math.round((row.delivered_qty / row.requested_qty) * 100)
                  : 0;
              return (
                <tr key={row.category}>
                  <td className="font-medium" style={{ color: "var(--ink-primary)" }}>
                    {row.category}
                  </td>
                  <td className="tabular text-right font-semibold" style={{ color: "var(--forest)" }}>
                    {row.available_qty}
                  </td>
                  <td className="tabular text-right" style={{ color: "var(--amber)" }}>
                    {row.reserved_qty}
                  </td>
                  <td className="tabular text-right">{row.delivered_qty}</td>
                  <td className="tabular text-right">{row.requested_qty}</td>
                  <td
                    className="tabular text-right font-semibold"
                    style={{ color: row.outstanding_qty > 0 ? "var(--danger)" : "var(--forest)" }}
                  >
                    {row.outstanding_qty}
                  </td>
                  <td>
                    <div className="flex items-center gap-2.5">
                      <div className="flex-1">
                        <ProgressBar deliveredPct={pct} height={7} />
                      </div>
                      <span className="tabular w-10 text-right text-xs" style={{ color: "var(--ink-muted)" }}>
                        {pct}%
                      </span>
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </section>

      {/* Shelters & Volunteers */}
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
        <section className="surface-card">
          <div className="border-b px-5 py-4" style={{ borderColor: "var(--border-warm)" }}>
            <h2 className="text-base font-semibold">Shelter fulfilment progress</h2>
          </div>
          <div className="divide-y" style={{ borderColor: "var(--border-warm)" }}>
            {data.by_shelter.map((sh) => {
              const inTransitPct =
                sh.required_qty > 0 ? Math.round((sh.reserved_qty / sh.required_qty) * 100) : 0;
              return (
                <div key={sh.shelter_id} className="px-5 py-4" style={{ borderColor: "var(--border-warm)" }}>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="font-medium" style={{ color: "var(--ink-primary)" }}>
                        {sh.shelter_name}
                      </span>
                      <SampleDataTag isDemo={sh.is_demo} />
                    </div>
                    <span className="tabular text-sm font-semibold" style={{ color: "var(--forest)" }}>
                      {sh.fulfilment_pct}%
                    </span>
                  </div>
                  <div className="mt-2.5">
                    <ProgressBar deliveredPct={sh.fulfilment_pct} inTransitPct={inTransitPct} />
                  </div>
                  <p className="mt-1.5 text-xs tabular" style={{ color: "var(--ink-muted)" }}>
                    {sh.delivered_qty} delivered, {sh.reserved_qty} reserved, {sh.required_qty} requested
                  </p>
                </div>
              );
            })}
            {data.by_shelter.length === 0 && (
              <p className="px-5 py-8 text-sm" style={{ color: "var(--ink-muted)" }}>
                No shelters registered yet.
              </p>
            )}
          </div>
        </section>

        <section className="surface-card overflow-x-auto">
          <div className="border-b px-5 py-4" style={{ borderColor: "var(--border-warm)" }}>
            <h2 className="text-base font-semibold">Volunteer delivery summary</h2>
          </div>
          <table className="data-table">
            <thead>
              <tr>
                <th>Volunteer</th>
                <th>Vehicle</th>
                <th className="text-right">Active</th>
                <th className="text-right">Completed</th>
                <th className="text-right">Units delivered</th>
              </tr>
            </thead>
            <tbody>
              {data.by_volunteer.map((v) => (
                <tr key={v.volunteer_id}>
                  <td>
                    <div className="flex items-center gap-2">
                      <span className="font-medium">{v.name}</span>
                      <SampleDataTag isDemo={v.is_demo} />
                    </div>
                  </td>
                  <td style={{ color: "var(--ink-secondary)" }}>{v.vehicle_type}</td>
                  <td className="tabular text-right" style={{ color: "var(--amber)" }}>
                    {v.active_deliveries}
                  </td>
                  <td className="tabular text-right">{v.completed_deliveries}</td>
                  <td className="tabular text-right font-semibold" style={{ color: "var(--forest)" }}>
                    {v.units_delivered}
                  </td>
                </tr>
              ))}
              {data.by_volunteer.length === 0 && (
                <tr>
                  <td colSpan={5} className="text-center text-sm" style={{ color: "var(--ink-muted)" }}>
                    No volunteers registered yet.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </section>
      </div>

      {/* Collection point throughput */}
      <section className="surface-card overflow-x-auto">
        <div className="border-b px-5 py-4" style={{ borderColor: "var(--border-warm)" }}>
          <h2 className="text-base font-semibold">Collection point contributions</h2>
        </div>
        <table className="data-table">
          <thead>
            <tr>
              <th>Collection point</th>
              <th>Status</th>
              <th className="text-right">Available</th>
              <th className="text-right">Reserved</th>
              <th className="text-right">Delivered</th>
            </tr>
          </thead>
          <tbody>
            {data.by_collection_point.map((cp) => (
              <tr key={cp.collection_point_id}>
                <td>
                  <div className="flex items-center gap-2">
                    <span className="font-medium">{cp.collection_point_name}</span>
                    <SampleDataTag isDemo={cp.is_demo} />
                  </div>
                </td>
                <td>
                  <Badge
                    label={cp.active ? "Active" : "Inactive"}
                    tone={cp.active ? "forest" : "neutral"}
                  />
                </td>
                <td className="tabular text-right font-semibold" style={{ color: "var(--forest)" }}>
                  {cp.available_qty}
                </td>
                <td className="tabular text-right" style={{ color: "var(--amber)" }}>
                  {cp.reserved_qty}
                </td>
                <td className="tabular text-right">{cp.delivered_qty}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
}
