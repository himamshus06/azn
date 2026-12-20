import React from "react";

type Tone = "forest" | "amber" | "danger" | "neutral";

const TONE_STYLES: Record<Tone, React.CSSProperties> = {
  forest: {
    backgroundColor: "var(--forest-soft)",
    color: "var(--forest)",
    borderColor: "var(--forest-border)",
  },
  amber: {
    backgroundColor: "var(--amber-soft)",
    color: "var(--amber)",
    borderColor: "var(--amber-border)",
  },
  danger: {
    backgroundColor: "var(--danger-soft)",
    color: "var(--danger)",
    borderColor: "var(--danger-border)",
  },
  neutral: {
    backgroundColor: "var(--slate-soft)",
    color: "var(--slate-ink)",
    borderColor: "var(--border-warm)",
  },
};

export function Badge({
  label,
  tone = "neutral",
}: {
  label: string;
  tone?: Tone;
}) {
  return (
    <span
      className="inline-flex items-center rounded-md border px-2 py-0.5 text-xs font-medium whitespace-nowrap"
      style={TONE_STYLES[tone]}
    >
      {label}
    </span>
  );
}

export function UrgencyBadge({ urgency }: { urgency: string }) {
  const tone: Tone =
    urgency === "High" ? "danger" : urgency === "Medium" ? "amber" : "neutral";
  return <Badge label={`${urgency} urgency`} tone={tone} />;
}

export function DeliveryStatusBadge({ status }: { status: string }) {
  const tone: Tone =
    status === "Delivered"
      ? "forest"
      : status === "Claimed" || status === "Picked Up"
        ? "amber"
        : status === "Cancelled"
          ? "danger"
          : "neutral";
  return <Badge label={status} tone={tone} />;
}

export function RequestStatusBadge({ status }: { status: string }) {
  const tone: Tone =
    status === "Fulfilled"
      ? "forest"
      : status === "Partially Fulfilled" || status === "In Progress"
        ? "amber"
        : status === "Closed"
          ? "neutral"
          : "neutral";
  return <Badge label={status} tone={tone} />;
}

export function MatchStatusBadge({ status }: { status: string }) {
  const tone: Tone =
    status === "Full Match"
      ? "forest"
      : status === "Partial Match"
        ? "amber"
        : status === "No Stock"
          ? "danger"
          : "neutral";
  return <Badge label={status} tone={tone} />;
}

export function SampleDataTag({ isDemo }: { isDemo?: boolean }) {
  if (!isDemo) return null;
  return (
    <span
      className="inline-flex items-center rounded border px-1.5 py-0.5 text-[11px] font-medium whitespace-nowrap"
      style={{
        backgroundColor: "var(--bg-subtle)",
        color: "var(--ink-muted)",
        borderColor: "var(--border-warm)",
      }}
      title="Seeded demonstration record"
    >
      Sample data
    </span>
  );
}
