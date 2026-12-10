"use client";

interface StatusBadgeProps {
  status: string;
  size?: "sm" | "md";
}

export function StatusBadge({ status, size = "sm" }: StatusBadgeProps) {
  const s = status.toLowerCase();
  let cls = "border-[var(--border)] bg-[var(--surface-2)] text-[var(--text-secondary)]";
  let dotCls = "bg-[var(--muted)]";
  if (["completed", "approved", "published", "success", "optimal", "active", "linked", "online"].includes(s)) {
    cls = "border-[var(--success)]/30 bg-[var(--success)]/12 text-[var(--success)]";
    dotCls = "bg-[var(--success)]";
  } else if (["running", "processing", "scanning", "extracting", "acquiring"].includes(s)) {
    cls = "border-[var(--primary)]/35 bg-[var(--primary)]/14 text-[var(--primary)]";
    dotCls = "bg-[var(--primary)] animate-pulse";
  } else if (["pending", "pausing", "paused", "warning", "draft", "interrupted"].includes(s)) {
    cls = "border-[var(--warning)]/35 bg-[var(--warning)]/12 text-[var(--warning)]";
    dotCls = "bg-[var(--warning)]";
  } else if (["failed", "error", "completed_with_errors", "offline"].includes(s)) {
    cls = "border-[var(--error)]/35 bg-[var(--error)]/12 text-[var(--error)]";
    dotCls = "bg-[var(--error)]";
  } else if (["info"].includes(s)) {
    cls = "border-[var(--info)]/35 bg-[var(--info)]/12 text-[var(--info)]";
    dotCls = "bg-[var(--info)]";
  }

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border font-medium capitalize ${cls} ${
        size === "sm" ? "px-2 py-0.5 text-[11px]" : "px-2.5 py-1 text-xs"
      }`}
    >
      <span className={`h-1.5 w-1.5 rounded-full shrink-0 ${dotCls}`} />
      {status.replace(/_/g, " ")}
    </span>
  );
}
