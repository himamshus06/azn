import { AlertCircle, CheckCircle2, X } from "lucide-react";

export interface ToastMessage {
  id: number;
  kind: "success" | "error";
  text: string;
}

export function ToastBanner({
  toast,
  onDismiss,
}: {
  toast: ToastMessage | null;
  onDismiss: () => void;
}) {
  if (!toast) return null;
  const isSuccess = toast.kind === "success";
  return (
    <div
      className="fixed bottom-5 right-5 z-50 flex max-w-md items-start gap-3 rounded-lg border px-4 py-3 text-sm"
      role="status"
      aria-live="polite"
      style={{
        backgroundColor: isSuccess ? "var(--forest-soft)" : "var(--danger-soft)",
        borderColor: isSuccess ? "var(--forest-border)" : "var(--danger-border)",
        color: isSuccess ? "var(--forest)" : "var(--danger)",
        boxShadow: "var(--shadow-md)",
      }}
    >
      {isSuccess ? (
        <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
      ) : (
        <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
      )}
      <span className="flex-1 leading-snug">{toast.text}</span>
      <button
        type="button"
        onClick={onDismiss}
        className="rounded p-0.5 opacity-80 hover:opacity-100"
        aria-label="Dismiss notification"
      >
        <X className="h-3.5 w-3.5" />
      </button>
    </div>
  );
}
