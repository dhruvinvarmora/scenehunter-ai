"use client";

import { useEffect, useState } from "react";
import { Check, Circle, Loader2 } from "lucide-react";
import { mediaUrl, QueueItem, QueueJob } from "@/lib/api";

interface Props {
  activeJob: QueueJob | null;
  activeItem: QueueItem | null;
  activeStage: string;
  etaSec?: number | null;
}

const STAGES = [
  { key: "acquiring", label: "Acquire" },
  { key: "detecting_scenes", label: "Scene Detect" },
  { key: "scanning", label: "AI Face Scan" },
  { key: "extracting", label: "Extract Clips" },
];

function formatSec(sec?: number | null): string {
  if (!sec || sec <= 0) return "—";
  const total = Math.round(sec);
  const m = Math.floor(total / 60);
  const s = total % 60;
  return m > 0 ? `${m}m ${s.toString().padStart(2, "0")}s` : `${s}s`;
}

export function LivePipelineCard({
  activeJob,
  activeItem,
  activeStage,
  etaSec,
}: Props) {
  const [elapsedSec, setElapsedSec] = useState(0);

  useEffect(() => {
    if (!activeItem?.started_at || activeItem.status !== "processing") {
      setElapsedSec(0);
      return;
    }
    const update = () => {
      const startMs = Date.parse(activeItem.started_at || "");
      if (!Number.isNaN(startMs)) {
        setElapsedSec(Math.max(0, Math.floor((Date.now() - startMs) / 1000)));
      }
    };
    update();
    const timer = setInterval(update, 1000);
    return () => clearInterval(timer);
  }, [activeItem?.started_at, activeItem?.status]);

  if (!activeJob || !activeItem) {
    return null;
  }

  const stageIdx = Math.max(
    0,
    STAGES.findIndex((s) => s.key === activeStage)
  );
  const sourceType = activeItem.source_path
    ? "Local File"
    : activeItem.source_url?.startsWith("auto:")
      ? "YouTube Auto"
      : "URL";

  return (
    <section className="rounded-xl border border-[var(--primary)]/35 bg-[var(--surface)] p-5 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          {activeJob.character_reference_url && (
            <img
              src={mediaUrl(activeJob.character_reference_url)}
              alt={activeJob.character_name || "Character"}
              className="h-10 w-10 rounded-full object-cover ring-2 ring-[var(--primary)]/40"
            />
          )}
          <div>
            <div className="flex flex-wrap items-center gap-2 text-xs text-[var(--text-secondary)]">
              <span className="font-semibold text-[var(--primary)]">
                {activeJob.show_name}
              </span>
              <span>&bull;</span>
              <span>{activeJob.character_name || `Char #${activeJob.character_id}`}</span>
              <span className="rounded-md border border-[var(--border)] bg-[var(--surface-2)] px-2 py-0.5 text-[10px] text-[var(--text-secondary)]">
                {sourceType}
              </span>
            </div>
            <div className="text-sm font-semibold text-[var(--text)]">
              Ep {activeItem.episode_number}: {activeItem.episode_title}
            </div>
          </div>
        </div>

        <div className="flex items-center gap-4 text-xs font-mono tabular-nums text-[var(--text-secondary)]">
          <div>
            Elapsed: <span className="text-[var(--primary)]">{formatSec(elapsedSec)}</span>
          </div>
          {etaSec ? (
            <div>
              Batch ETA: <span className="text-[var(--success)]">{formatSec(etaSec)}</span>
            </div>
          ) : null}
          <div className="text-base font-bold text-[var(--primary)]">
            {activeItem.progress_pct}%
          </div>
        </div>
      </div>

      {/* 4-Stage Stepper */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
        {STAGES.map((st, idx) => {
          const isDone = idx < stageIdx;
          const isCurrent = idx === stageIdx;
          return (
            <div
              key={st.key}
              className={`flex items-center gap-2 rounded-lg border px-3 py-2 text-xs font-medium ${
                isDone
                  ? "border-[var(--success)]/35 bg-[var(--success)]/12 text-[var(--success)]"
                  : isCurrent
                    ? "border-[var(--primary)]/45 bg-[var(--primary)]/14 text-[var(--primary)]"
                    : "border-[var(--border)] bg-[var(--surface-2)]/60 text-[var(--muted)]"
              }`}
            >
              {isDone ? (
                <Check className="h-3.5 w-3.5 shrink-0" />
              ) : isCurrent ? (
                <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin" />
              ) : (
                <Circle className="h-3.5 w-3.5 shrink-0" />
              )}
              <span>
                {st.label}
                {isCurrent && st.key === "scanning" ? ` (${activeItem.progress_pct}%)` : ""}
              </span>
            </div>
          );
        })}
      </div>

      <div className="h-2 w-full overflow-hidden rounded-full bg-[var(--surface-2)]">
        <div
          className="h-full bg-gradient-to-r from-[var(--primary)] to-[var(--success)] transition-all duration-300"
          style={{ width: `${Math.max(4, activeItem.progress_pct)}%` }}
        />
      </div>
    </section>
  );
}
