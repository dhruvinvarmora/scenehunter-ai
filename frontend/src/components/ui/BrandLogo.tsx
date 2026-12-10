"use client";

interface BrandLogoProps {
  compact?: boolean;
  subtitle?: string;
}

export function BrandLogo({ compact = false, subtitle }: BrandLogoProps) {
  return (
    <div className="flex items-center gap-2.5 min-w-0">
      <div className="relative flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-[var(--border)] bg-[var(--soft-accent)]">
        <svg
          viewBox="0 0 24 24"
          fill="none"
          className="h-5 w-5"
          aria-hidden="true"
        >
          <path
            d="M4 8V5.5C4 4.67157 4.67157 4 5.5 4H8"
            stroke="var(--primary-deep)"
            strokeWidth="1.9"
            strokeLinecap="round"
          />
          <path
            d="M16 4H18.5C19.3284 4 20 4.67157 20 5.5V8"
            stroke="var(--primary-deep)"
            strokeWidth="1.9"
            strokeLinecap="round"
          />
          <path
            d="M20 16V18.5C20 19.3284 19.3284 20 18.5 20H16"
            stroke="var(--primary-deep)"
            strokeWidth="1.9"
            strokeLinecap="round"
          />
          <path
            d="M8 20H5.5C4.67157 20 4 19.3284 4 18.5V16"
            stroke="var(--primary-deep)"
            strokeWidth="1.9"
            strokeLinecap="round"
          />
          <rect
            x="7.75"
            y="7.75"
            width="8.5"
            height="8.5"
            rx="2"
            fill="var(--surface)"
            stroke="var(--primary)"
            strokeWidth="1.4"
          />
          <circle cx="12" cy="12" r="2" fill="var(--primary-deep)" />
        </svg>
      </div>
      {!compact && (
        <div className="min-w-0 leading-tight">
          <div className="flex items-center gap-1.5">
            <span className="truncate text-[13.5px] font-semibold tracking-tight text-[var(--text)]">
              SceneHunter
            </span>
            <span className="rounded bg-[var(--soft-accent)] px-1.5 py-0.5 text-[9px] font-semibold tracking-wider text-[var(--primary-deep)] border border-[var(--border)]">
              AI
            </span>
          </div>
          {subtitle && (
            <div className="truncate text-[11px] text-[var(--text-secondary)]">
              {subtitle}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
