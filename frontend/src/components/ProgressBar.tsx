export function ProgressBar({
  deliveredPct,
  inTransitPct = 0,
  height = 8,
}: {
  deliveredPct: number;
  inTransitPct?: number;
  height?: number;
}) {
  const safeDelivered = Math.max(0, Math.min(100, deliveredPct));
  const safeTransit = Math.max(0, Math.min(100 - safeDelivered, inTransitPct));
  return (
    <div
      className="flex w-full overflow-hidden rounded-full"
      style={{ backgroundColor: "var(--bg-subtle)", height: `${height}px` }}
      role="progressbar"
      aria-valuenow={Math.round(safeDelivered)}
      aria-valuemin={0}
      aria-valuemax={100}
    >
      {safeDelivered > 0 && (
        <div
          style={{
            width: `${safeDelivered}%`,
            backgroundColor: "var(--forest)",
          }}
          title={`${safeDelivered}% delivered`}
        />
      )}
      {safeTransit > 0 && (
        <div
          style={{
            width: `${safeTransit}%`,
            backgroundColor: "var(--amber)",
          }}
          title={`${safeTransit}% reserved / in transit`}
        />
      )}
    </div>
  );
}
