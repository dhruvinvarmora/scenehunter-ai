"use client";

import Link from "next/link";
import { Pause, Play, Plus } from "lucide-react";

interface Props {
  queueState: "running" | "pausing" | "paused";
  activeEpisode: number | null;
  activeProgressPct: number;
  pendingEpisodes: number;
  busy: boolean;
  onPause: () => void;
  onResume: () => void;
}

export function QueueControlDeck({
  queueState,
  activeEpisode,
  activeProgressPct,
  pendingEpisodes,
  busy,
  onPause,
  onResume,
}: Props) {
  const hasActive = activeEpisode !== null;

  return (
    <section className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-4 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          {queueState === "paused" ? (
            <button
              type="button"
              disabled={busy}
              onClick={onResume}
              className="inline-flex h-9 items-center gap-2 rounded-lg bg-[var(--success)] px-4 text-xs font-semibold text-white hover:brightness-110 disabled:opacity-50 transition"
            >
              <Play className="h-3.5 w-3.5 fill-current" />
              Resume Queue
            </button>
          ) : queueState === "pausing" ? (
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={busy}
                onClick={onResume}
                className="inline-flex h-9 items-center gap-2 rounded-lg bg-[var(--primary)] px-4 text-xs font-semibold text-white hover:brightness-110 disabled:opacity-50 transition"
              >
                <Play className="h-3.5 w-3.5 fill-current" />
                Cancel Pause (Keep Running)
              </button>
              <span className="rounded-lg border border-[var(--warning)]/35 bg-[var(--warning)]/12 px-3 py-1.5 text-xs font-semibold text-[var(--warning)]">
                Pausing...
              </span>
            </div>
          ) : (
            <button
              type="button"
              disabled={busy}
              onClick={onPause}
              className={`inline-flex h-9 items-center gap-2 rounded-lg px-4 text-xs font-semibold transition disabled:opacity-50 ${
                hasActive
                  ? "border border-[var(--warning)]/40 bg-[var(--warning)]/12 text-[var(--warning)] hover:bg-[var(--warning)]/20"
                  : "border border-[var(--border)] bg-[var(--surface-2)] text-[var(--text)] hover:bg-[var(--elevated)]"
              }`}
            >
              <Pause className="h-3.5 w-3.5" />
              {hasActive ? "Pause After Current" : "Pause Queue"}
            </button>
          )}

          <span
            className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold uppercase tracking-wide ${
              queueState === "running"
                ? "border-[var(--success)]/35 bg-[var(--success)]/12 text-[var(--success)]"
                : queueState === "pausing"
                  ? "border-[var(--warning)]/40 bg-[var(--warning)]/12 text-[var(--warning)] animate-pulse"
                  : "border-[var(--warning)]/30 bg-[var(--surface-2)] text-[var(--warning)]"
            }`}
          >
            {queueState}
          </span>
        </div>

        <Link
          href="/episodes"
          className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--surface-2)] px-3 text-xs font-medium text-[var(--text)] hover:bg-[var(--elevated)] transition"
        >
          <Plus className="h-3.5 w-3.5" />
          New Batch
        </Link>
      </div>

      {queueState === "pausing" && (
        <div className="rounded-lg border border-[var(--warning)]/35 bg-[var(--warning)]/10 px-3.5 py-2.5 text-xs text-[var(--text)] flex flex-wrap items-center justify-between gap-2">
          <span>
            Finishing <strong>Episode {activeEpisode ?? "current"}</strong> ({activeProgressPct}%)
            before pausing queue. No new episodes will start.
          </span>
          <button
            type="button"
            disabled={busy}
            onClick={onResume}
            className="font-semibold text-[var(--primary)] underline hover:opacity-80"
          >
            Cancel Pause &amp; Keep Running
          </button>
        </div>
      )}

      {queueState === "paused" && (
        <div className="rounded-lg border border-[var(--warning)]/30 bg-[var(--surface-2)] px-3.5 py-2.5 text-xs text-[var(--text)] flex flex-wrap items-center justify-between gap-2">
          <span>
            Queue paused at episode boundary. <strong>{pendingEpisodes}</strong> pending
            episode(s) waiting.
          </span>
          <button
            type="button"
            disabled={busy}
            onClick={onResume}
            className="font-semibold text-[var(--success)] underline hover:opacity-80"
          >
            Resume Queue
          </button>
        </div>
      )}

      {queueState === "running" && !hasActive && (
        <div className="rounded-lg border border-[var(--border)] bg-[var(--surface-2)]/60 px-3.5 py-2 text-xs text-[var(--text-secondary)]">
          Worker ready &mdash; waiting for queued episodes.
        </div>
      )}
    </section>
  );
}
