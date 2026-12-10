"use client";

interface ProgressIndicatorProps {
  value: number;
  label?: string;
  tone?: "primary" | "success" | "warning" | "error";
}

export function ProgressIndicator({
  value,
  label,
  tone = "primary",
}: ProgressIndicatorProps) {
  const clamped = Math.max(0, Math.min(100, value));
  const barColor =
    tone === "success"
      ? "bg-[var(--success)]"
      : tone === "warning"
        ? "bg-[var(--warning)]"
        : tone === "error"
          ? "bg-[var(--error)]"
          : "bg-[var(--primary)]";

  return (
    <div className="space-y-1.5">
      {label && (
        <div className="flex items-center justify-between text-xs text-[var(--muted)]">
          <span>{label}</span>
          <span className="font-mono text-[var(--text)]">{clamped}%</span>
        </div>
      )}
      <div className="h-1.5 w-full overflow-hidden rounded-full bg-[var(--elevated)]">
        <div
          className={`h-full transition-all duration-300 ${barColor}`}
          style={{ width: `${clamped}%` }}
        />
      </div>
    </div>
  );
}
