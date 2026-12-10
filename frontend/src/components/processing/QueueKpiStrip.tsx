"use client";

import { LiveProcessingSnapshot } from "@/lib/api";

interface Props {
  snapshot: LiveProcessingSnapshot | null;
}

function formatThroughput(avgSec?: number | null, etaSec?: number | null): string {
  if (!avgSec) return "—";
  const mins = (avgSec / 60).toFixed(1);
  if (!etaSec) return `${mins}m/ep`;
  const etaMins = Math.ceil(etaSec / 60);
  return `${mins}m/ep · ~${etaMins}m left`;
}

export function QueueKpiStrip({ snapshot }: Props) {
  const activeShow = snapshot?.current_show || "Idle";
  const activeEp = snapshot?.current_episode ? `Ep ${snapshot.current_episode}` : "—";
  const queued = snapshot?.total_episodes_queued ?? 0;
  const done = snapshot?.completed_episodes ?? 0;
  const failed = snapshot?.failed_episodes ?? 0;

  return (
    <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-5 gap-3">
      <div className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-4">
        <div className="text-[11px] font-medium uppercase tracking-wider text-[var(--muted)]">
          Active Show / Ep
        </div>
        <div className="mt-1 truncate text-sm font-semibold text-[var(--text)]">{activeShow}</div>
        <div className="text-xs font-mono tabular-nums text-[var(--primary)]">{activeEp}</div>
      </div>

      <div className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-4">
        <div className="text-[11px] font-medium uppercase tracking-wider text-[var(--muted)]">
          Queued / Done / Failed
        </div>
        <div className="mt-1 text-lg font-semibold font-mono tabular-nums">
          <span className="text-[var(--text)]">{queued}</span>
          <span className="text-[var(--muted)]"> / </span>
          <span className="text-[var(--success)]">{done}</span>
          <span className="text-[var(--muted)]"> / </span>
          <span className="text-[var(--error)]">{failed}</span>
        </div>
      </div>

      <div className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-4">
        <div className="text-[11px] font-medium uppercase tracking-wider text-[var(--muted)]">
          Throughput &amp; ETA
        </div>
        <div className="mt-1 text-sm font-semibold font-mono tabular-nums text-[var(--warning)]">
          {formatThroughput(snapshot?.avg_episode_sec, snapshot?.eta_sec)}
        </div>
      </div>

      <div className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-4">
        <div className="text-[11px] font-medium uppercase tracking-wider text-[var(--muted)]">
          Clips Extracted
        </div>
        <div className="mt-1 text-lg font-semibold font-mono tabular-nums text-[var(--primary)]">
          {snapshot?.clips_extracted ?? 0}
        </div>
      </div>

      <div className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-4">
        <div className="text-[11px] font-medium uppercase tracking-wider text-[var(--muted)]">
          Screenshots Saved
        </div>
        <div className="mt-1 text-lg font-semibold font-mono tabular-nums text-[var(--success)]">
          {snapshot?.images_extracted ?? 0}
        </div>
      </div>
    </div>
  );
}
