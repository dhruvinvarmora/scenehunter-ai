"use client";

import { Suspense, useEffect, useMemo, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { API_BASE, apiFetch, LiveProcessingSnapshot } from "@/lib/api";
import { EpisodeDetailDrawer } from "@/components/processing/EpisodeDetailDrawer";
import { LivePipelineCard } from "@/components/processing/LivePipelineCard";
import { QueueControlDeck } from "@/components/processing/QueueControlDeck";
import { QueueJobSection } from "@/components/processing/QueueJobSection";
import { QueueKpiStrip } from "@/components/processing/QueueKpiStrip";

function ProcessingCenterContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const [snapshot, setSnapshot] = useState<LiveProcessingSnapshot | null>(null);
  const [wsConnected, setWsConnected] = useState(false);
  const [clearing, setClearing] = useState(false);
  const [controlBusy, setControlBusy] = useState(false);
  const [error, setError] = useState("");

  const selectedJobId = Number(searchParams.get("job")) || null;
  const selectedItemId = Number(searchParams.get("item")) || null;

  const loadHttp = () =>
    apiFetch<LiveProcessingSnapshot>("/api/processing/live")
      .then(setSnapshot)
      .catch(() => {});

  useEffect(() => {
    let timer: ReturnType<typeof setInterval> | null = null;
    let ws: WebSocket | null = null;

    loadHttp();

    try {
      const wsUrl = API_BASE.replace(/^http/, "ws") + "/ws/processing";
      ws = new WebSocket(wsUrl);
      ws.onopen = () => setWsConnected(true);
      ws.onmessage = (evt) => {
        try {
          const payload = JSON.parse(evt.data) as LiveProcessingSnapshot;
          setSnapshot(payload);
        } catch {
          // ignore malformed frames
        }
      };
      ws.onerror = () => setWsConnected(false);
      ws.onclose = () => {
        setWsConnected(false);
        timer = setInterval(loadHttp, 2000);
      };
    } catch {
      timer = setInterval(loadHttp, 2000);
    }

    return () => {
      if (ws) ws.close();
      if (timer) clearInterval(timer);
    };
  }, []);

  async function handlePause() {
    setControlBusy(true);
    setError("");
    try {
      const res = await apiFetch<{ snapshot: LiveProcessingSnapshot }>(
        "/api/processing/pause",
        { method: "POST" }
      );
      if (res.snapshot) setSnapshot(res.snapshot);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to pause queue");
    } finally {
      setControlBusy(false);
    }
  }

  async function handleResume() {
    setControlBusy(true);
    setError("");
    try {
      const res = await apiFetch<{ snapshot: LiveProcessingSnapshot }>(
        "/api/processing/resume",
        { method: "POST" }
      );
      if (res.snapshot) setSnapshot(res.snapshot);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to resume queue");
    } finally {
      setControlBusy(false);
    }
  }

  async function handleClearFinished() {
    setClearing(true);
    setError("");
    try {
      await apiFetch("/api/queues/clear-finished", { method: "POST" });
      await loadHttp();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to clear finished jobs");
    } finally {
      setClearing(false);
    }
  }

  function openDrawer(jobId: number, itemId: number) {
    router.replace(`/processing?job=${jobId}&item=${itemId}`, { scroll: false });
  }

  function closeDrawer() {
    router.replace("/processing", { scroll: false });
  }

  const queues = snapshot?.queues ?? [];
  const activeJob = useMemo(
    () =>
      queues.find((q) => ["running", "processing", "pausing"].includes(q.status)) ||
      null,
    [queues]
  );
  const activeItem =
    snapshot?.active_item ||
    activeJob?.items.find((it) => it.status === "processing") ||
    null;

  const hasTerminalJobs = queues.some((q) =>
    ["completed", "completed_with_errors", "failed"].includes(q.status)
  );

  const drawerJob = selectedJobId
    ? queues.find((q) => q.id === selectedJobId) || null
    : null;

  return (
    <div className="space-y-5">
      {/* Zone 1: Header & Global Actions */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[26px] sm:text-[28px] leading-tight font-semibold tracking-tight text-[var(--text)]">
            Processing Queue &amp; Live Monitor
          </h1>
          <p className="text-[13px] text-[var(--text-secondary)]">
            Play/pause at episode boundaries, monitor live stages, and click any episode to inspect clips &amp; screenshots.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {hasTerminalJobs && (
            <button
              type="button"
              onClick={handleClearFinished}
              disabled={clearing}
              className="h-8 rounded-lg border border-[var(--border)] bg-[var(--surface)] px-3 text-xs font-medium text-[var(--text-secondary)] hover:bg-[var(--elevated)] hover:text-[var(--text)] disabled:opacity-50 transition"
            >
              {clearing ? "Clearing..." : "Clear Finished / Failed"}
            </button>
          )}
          <span
            className={`rounded-full border px-2.5 py-1 text-xs font-medium flex items-center gap-1.5 ${
              wsConnected
                ? "bg-[var(--success)]/12 text-[var(--success)] border-[var(--success)]/30"
                : "bg-[var(--warning)]/12 text-[var(--warning)] border-[var(--warning)]/30"
            }`}
          >
            <span
              className={`h-2 w-2 rounded-full ${
                wsConnected ? "bg-[var(--success)] animate-ping" : "bg-[var(--warning)]"
              }`}
            />
            {wsConnected ? "WebSocket Live" : "HTTP Polling"}
          </span>
        </div>
      </div>

      {error && (
        <div className="rounded-xl border border-[var(--error)]/40 bg-[var(--error)]/10 px-4 py-3 text-xs text-[var(--error)]">
          {error}
        </div>
      )}

      {/* Zone 2: Queue Control Deck */}
      <QueueControlDeck
        queueState={snapshot?.queue_state || "running"}
        activeEpisode={activeItem?.episode_number ?? null}
        activeProgressPct={activeItem?.progress_pct ?? 0}
        pendingEpisodes={snapshot?.pending_episodes ?? 0}
        busy={controlBusy}
        onPause={handlePause}
        onResume={handleResume}
      />

      {/* Zone 3: Active Episode Pipeline + KPI Strip */}
      <LivePipelineCard
        activeJob={activeJob}
        activeItem={activeItem}
        activeStage={snapshot?.active_stage || "idle"}
        etaSec={snapshot?.eta_sec}
      />

      <QueueKpiStrip snapshot={snapshot} />

      {/* Zone 4: Filterable Jobs & Clickable Episode Rows */}
      <QueueJobSection
        queues={queues}
        onRefresh={loadHttp}
        onInspectItem={openDrawer}
        onError={setError}
      />

      {selectedJobId && selectedItemId && (
        <EpisodeDetailDrawer
          jobId={selectedJobId}
          itemId={selectedItemId}
          siblingItems={drawerJob?.items || []}
          onClose={closeDrawer}
          onSelectSibling={(newItemId) => openDrawer(selectedJobId, newItemId)}
          onRetried={loadHttp}
        />
      )}
    </div>
  );
}

export default function ProcessingCenterPage() {
  const [mounted, setMounted] = useState(false);

  useEffect(() => {
    setMounted(true);
  }, []);

  if (!mounted) {
    return (
      <div className="p-6 text-sm text-[var(--muted)]">
        Loading Processing Queue...
      </div>
    );
  }

  return (
    <Suspense
      fallback={
        <div className="p-6 text-sm text-[var(--muted)]">
          Loading Processing Queue...
        </div>
      }
    >
      <ProcessingCenterContent />
    </Suspense>
  );
}
