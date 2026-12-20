export function LoadingState({ label = "Loading data..." }: { label?: string }) {
  return (
    <div className="space-y-4 py-8" aria-busy="true" aria-label={label}>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {[1, 2, 3, 4].map((n) => (
          <div
            key={n}
            className="h-24 rounded-lg border"
            style={{
              backgroundColor: "var(--bg-surface)",
              borderColor: "var(--border-warm)",
              opacity: 0.7,
            }}
          />
        ))}
      </div>
      <div
        className="h-48 rounded-lg border"
        style={{
          backgroundColor: "var(--bg-surface)",
          borderColor: "var(--border-warm)",
          opacity: 0.7,
        }}
      />
      <p className="text-sm" style={{ color: "var(--ink-muted)" }}>
        {label}
      </p>
    </div>
  );
}

export function ErrorBanner({
  message,
  onRetry,
}: {
  message: string;
  onRetry?: () => void;
}) {
  return (
    <div
      className="flex flex-wrap items-center justify-between gap-3 rounded-lg border px-4 py-3 text-sm"
      role="alert"
      style={{
        backgroundColor: "var(--danger-soft)",
        borderColor: "var(--danger-border)",
        color: "var(--danger)",
      }}
    >
      <span>{message}</span>
      {onRetry && (
        <button type="button" onClick={onRetry} className="btn-secondary text-xs">
          Retry
        </button>
      )}
    </div>
  );
}
