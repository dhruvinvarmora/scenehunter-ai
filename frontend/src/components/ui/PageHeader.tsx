"use client";

import React from "react";

interface PageHeaderProps {
  title: string;
  subtitle?: string;
  breadcrumb?: string;
  badge?: React.ReactNode;
  actions?: React.ReactNode;
}

export function PageHeader({
  title,
  subtitle,
  breadcrumb,
  badge,
  actions,
}: PageHeaderProps) {
  return (
    <header className="flex flex-wrap items-start justify-between gap-4 pb-3 border-b border-[var(--border)]/60">
      <div className="min-w-0 space-y-1">
        {breadcrumb && (
          <div className="text-[11px] font-medium uppercase tracking-wider text-[var(--muted)]">
            {breadcrumb}
          </div>
        )}
        <div className="flex flex-wrap items-center gap-2.5">
          <h1 className="text-[26px] sm:text-[28px] leading-tight font-semibold tracking-tight text-[var(--text)]">
            {title}
          </h1>
          {badge}
        </div>
        {subtitle && (
          <p className="text-[13px] text-[var(--text-secondary)] max-w-2xl">
            {subtitle}
          </p>
        )}
      </div>
      {actions && (
        <div className="flex flex-wrap items-center gap-2">{actions}</div>
      )}
    </header>
  );
}
