"use client";

import React from "react";

interface StatCardProps {
  label: string;
  value: string | number;
  sublabel?: string;
  icon?: React.ReactNode;
  tone?: "default" | "primary" | "success" | "warning" | "error" | "info";
}

const TONE_CLASSES: Record<NonNullable<StatCardProps["tone"]>, string> = {
  default: "text-[var(--text)]",
  primary: "text-[var(--primary)]",
  success: "text-[var(--success)]",
  warning: "text-[var(--warning)]",
  error: "text-[var(--error)]",
  info: "text-[var(--info)]",
};

export function StatCard({
  label,
  value,
  sublabel,
  icon,
  tone = "default",
}: StatCardProps) {
  return (
    <div className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-4 transition duration-150 hover:border-[var(--primary)]/30 hover:bg-[var(--surface-2)]">
      <div className="flex items-center justify-between gap-2">
        <span className="text-[11px] font-medium uppercase tracking-wider text-[var(--muted)]">
          {label}
        </span>
        {icon && (
          <span className="flex h-6 w-6 items-center justify-center rounded-md bg-[var(--surface-2)] text-[var(--text-secondary)]">
            {icon}
          </span>
        )}
      </div>
      <div
        className={`mt-2 text-2xl font-semibold tracking-tight tabular-nums ${TONE_CLASSES[tone]}`}
      >
        {value}
      </div>
      {sublabel && (
        <div className="mt-1 truncate text-[12px] text-[var(--text-secondary)]">
          {sublabel}
        </div>
      )}
    </div>
  );
}
