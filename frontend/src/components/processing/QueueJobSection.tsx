"use client";

import { useMemo, useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  ChevronRight,
  Play,
  RotateCcw,
  Search,
  SkipForward,
  Trash2,
} from "lucide-react";
import { apiFetch, mediaUrl, QueueItem, QueueJob } from "@/lib/api";
import { ConfirmationDialog } from "@/components/ui/ConfirmationDialog";

interface Props {
  queues: QueueJob[];
  onRefresh: () => void;
  onInspectItem: (jobId: number, itemId: number) => void;
  onError: (msg: string) => void;
}

type StatusFilter =
  | "all"
  | "pending"
  | "processing"
  | "completed"
  | "matched"
  | "empty"
  | "failed"
  | "skipped";

function statusBadge(status: string) {
  switch (status) {
    case "completed":
      return "bg-[var(--success)]/12 text-[var(--success)] border-[var(--success)]/30";
    case "processing":
    case "running":
      return "bg-[var(--primary)]/14 text-[var(--primary)] border-[var(--primary)]/35 animate-pulse";
    case "pausing":
    case "paused":
      return "bg-[var(--warning)]/12 text-[var(--warning)] border-[var(--warning)]/35";
    case "failed":
    case "completed_with_errors":
      return "bg-[var(--error)]/12 text-[var(--error)] border-[var(--error)]/35";
    case "skipped":
      return "bg-[var(--surface-2)] text-[var(--muted)] border-[var(--border)]";
    default:
      return "bg-[var(--warning)]/12 text-[var(--warning)] border-[var(--warning)]/30";
  }
}

export function QueueJobSection({
  queues,
  onRefresh,
  onInspectItem,
  onError,
}: Props) {
  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("all");
  const [busyId, setBusyId] = useState<string | null>(null);
  const [confirmDeleteJobId, setConfirmDeleteJobId] = useState<number | null>(null);

  const filterChips: Array<{ key: StatusFilter; label: string }> = [
    { key: "all", label: "All" },
    { key: "pending", label: "Queued" },
    { key: "processing", label: "Processing" },
    { key: "completed", label: "Completed" },
    { key: "matched", label: "With Matches" },
    { key: "empty", label: "0 Matches" },
    { key: "failed", label: "Failed" },
    { key: "skipped", label: "Skipped" },
  ];

  async function runAction(key: string, fn: () => Promise<void>) {
    setBusyId(key);
    onError("");
    try {
      await fn();
      onRefresh();
    } catch (err: unknown) {
      onError(err instanceof Error ? err.message : "Action failed");
    } finally {
      setBusyId(null);
    }
  }

  function itemMatchesFilter(job: QueueJob, it: QueueItem): boolean {
    const q = searchQuery.trim().toLowerCase();
    if (q) {
      const hay = `${it.episode_number} ${it.episode_title} ${job.show_name} ${job.character_name || ""}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    switch (statusFilter) {
      case "pending":
        return it.status === "pending";
      case "processing":
        return it.status === "processing";
      case "completed":
        return it.status === "completed";
      case "matched":
        return it.status === "completed" && it.seconds_matched > 0;
      case "empty":
        return it.status === "completed" && it.seconds_matched === 0;
      case "failed":
        return it.status === "failed";
      case "skipped":
        return it.status === "skipped";
      default:
        return true;
    }
  }

  const filteredQueues = useMemo(() => {
    return queues
      .map((q) => ({
        ...q,
        filteredItems: q.items.filter((it) => itemMatchesFilter(q, it)),
      }))
      .filter((q) => q.filteredItems.length > 0 || (!searchQuery && statusFilter === "all"));
  }, [queues, searchQuery, statusFilter]);

  async function movePendingItem(job: QueueJob, itemId: number, dir: -1 | 1) {
    const pendingItems = job.items.filter((i) => i.status === "pending");
    const idx = pendingItems.findIndex((i) => i.id === itemId);
    const targetIdx = idx + dir;
    if (idx < 0 || targetIdx < 0 || targetIdx >= pendingItems.length) return;
    const reordered = [...pendingItems];
    [reordered[idx], reordered[targetIdx]] = [reordered[targetIdx], reordered[idx]];
    await runAction(`reorder:${job.id}`, async () => {
      await apiFetch(`/api/queues/${job.id}/reorder`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ordered_item_ids: reordered.map((x) => x.id) }),
      });
    });
  }

  return (
    <section className="space-y-4">
      {/* Search & Filter Toolbar */}
      <div className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-4 space-y-3">
        <div className="relative">
          <Search className="absolute left-3 top-2.5 h-4 w-4 text-[var(--muted)]" />
          <input
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Search by episode #, title, show, or character..."
            className="w-full rounded-lg border border-[var(--border)] bg-[var(--bg)] pl-9 pr-3 py-2 text-xs text-[var(--text)] placeholder:text-[var(--muted)] focus:border-[var(--primary)] focus:outline-none"
          />
        </div>
        <div className="flex flex-wrap gap-1.5">
          {filterChips.map((chip) => (
            <button
              key={chip.key}
              type="button"
              onClick={() => setStatusFilter(chip.key)}
              className={`rounded-lg px-2.5 py-1 text-xs font-medium transition ${
                statusFilter === chip.key
                  ? "bg-[var(--primary)] text-white"
                  : "border border-[var(--border)] bg-[var(--surface-2)] text-[var(--text-secondary)] hover:bg-[var(--elevated)] hover:text-[var(--text)]"
              }`}
            >
              {chip.label}
            </button>
          ))}
        </div>
      </div>

      {/* Job Cards */}
      {filteredQueues.length === 0 && (
        <div className="rounded-xl border border-dashed border-[var(--border)] bg-[var(--surface)]/60 p-10 text-center text-sm text-[var(--muted)]">
          No matching episode queues found.
        </div>
      )}

      {filteredQueues.map((q) => {
        const isActiveJob = ["running", "processing", "pausing"].includes(q.status);
        const pendingItems = q.items.filter((i) => i.status === "pending");

        return (
          <div
            key={q.id}
            className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-5 space-y-4"
          >
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-3">
                {q.character_reference_url && (
                  <img
                    src={mediaUrl(q.character_reference_url)}
                    alt={q.character_name || "Character"}
                    className="h-9 w-9 rounded-full object-cover ring-1 ring-[var(--border)]"
                  />
                )}
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-semibold text-[var(--text)]">
                      {q.show_name} &bull; Episodes {q.start_episode}&ndash;{q.end_episode}
                    </span>
                    <span
                      className={`rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${statusBadge(
                        q.status
                      )}`}
                    >
                      {q.status}
                    </span>
                  </div>
                  <div className="text-xs text-[var(--text-secondary)] tabular-nums">
                    Job #{q.id}
                    {q.character_name ? ` • ${q.character_name}` : ""} &bull;{" "}
                    {q.completed_episodes}/{q.total_episodes} done
                    {q.failed_episodes > 0 ? ` • ${q.failed_episodes} failed` : ""}
                  </div>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2 text-xs">
                <span className="font-mono font-semibold tabular-nums text-[var(--primary)] mr-1">
                  {q.processing_percentage}%
                </span>
                {q.status === "paused" && (
                  <button
                    type="button"
                    disabled={busyId !== null}
                    onClick={() =>
                      runAction(`resume:${q.id}`, async () => {
                        await apiFetch("/api/processing/resume", {
                          method: "POST",
                          headers: { "Content-Type": "application/json" },
                          body: JSON.stringify({ job_id: q.id }),
                        });
                      })
                    }
                    className="inline-flex h-7 items-center gap-1 rounded-lg bg-[var(--success)] px-2.5 font-semibold text-white hover:brightness-110 disabled:opacity-50"
                  >
                    <Play className="h-3 w-3 fill-current" />
                    Resume Job
                  </button>
                )}
                {q.failed_episodes > 0 && (
                  <button
                    type="button"
                    disabled={busyId !== null}
                    onClick={() =>
                      runAction(`retry-failed:${q.id}`, async () => {
                        await apiFetch(`/api/queues/${q.id}/retry-failed`, {
                          method: "POST",
                        });
                      })
                    }
                    className="inline-flex h-7 items-center gap-1 rounded-lg border border-[var(--warning)]/40 bg-[var(--warning)]/12 px-2.5 font-semibold text-[var(--warning)] hover:bg-[var(--warning)]/20 disabled:opacity-50"
                  >
                    <RotateCcw className="h-3 w-3" />
                    Retry Failed ({q.failed_episodes})
                  </button>
                )}
                {!isActiveJob && (
                  <button
                    type="button"
                    disabled={busyId !== null}
                    onClick={() => setConfirmDeleteJobId(q.id)}
                    className="inline-flex h-7 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--surface-2)] px-2.5 text-[var(--text-secondary)] hover:bg-[var(--error)]/15 hover:text-[var(--error)] disabled:opacity-50"
                    title="Delete Job"
                  >
                    <Trash2 className="h-3 w-3" />
                  </button>
                )}
              </div>
            </div>

            <div className="h-2 w-full overflow-hidden rounded-full bg-[var(--surface-2)]">
              <div
                className="h-full bg-gradient-to-r from-[var(--primary)] to-[var(--success)] transition-all duration-300"
                style={{ width: `${q.processing_percentage}%` }}
              />
            </div>

            {/* Episode Rows */}
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-[var(--border)] text-[var(--muted)]">
                  <tr>
                    <th className="py-2 pr-3 font-medium">Ep #</th>
                    <th className="py-2 pr-3 font-medium">Title</th>
                    <th className="py-2 pr-3 font-medium">Status</th>
                    <th className="py-2 pr-3 font-medium">Progress</th>
                    <th className="py-2 pr-3 font-medium">Findings</th>
                    <th className="py-2 text-right font-medium">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border)]/60">
                  {q.filteredItems.map((it) => {
                    const isClickable = it.status !== "processing";
                    const pIdx = pendingItems.findIndex((p) => p.id === it.id);
                    const clipsCount = it.clips_extracted ?? it.seconds_matched;
                    const imgsCount = it.images_extracted ?? it.seconds_matched;

                    return (
                      <tr
                        key={it.id}
                        onClick={() => isClickable && onInspectItem(q.id, it.id)}
                        className={`transition ${
                          isClickable
                            ? "cursor-pointer hover:bg-[var(--surface-2)]/70"
                            : "bg-[var(--primary)]/8"
                        }`}
                      >
                        <td className="py-2.5 pr-3 font-mono font-semibold tabular-nums text-[var(--text)]">
                          {it.episode_number}
                        </td>
                        <td className="py-2.5 pr-3">
                          <div className="font-medium text-[var(--text)]">{it.episode_title}</div>
                          {it.error_message && (
                            <div className="text-[11px] text-[var(--error)] truncate max-w-md">
                              {it.error_message}
                            </div>
                          )}
                        </td>
                        <td className="py-2.5 pr-3">
                          <span
                            className={`rounded-full border px-2 py-0.5 text-[11px] ${statusBadge(
                              it.status
                            )}`}
                          >
                            {it.status}
                          </span>
                        </td>
                        <td className="py-2.5 pr-3">
                          <div className="flex items-center gap-2">
                            <div className="w-20 h-1.5 bg-[var(--surface-2)] rounded-full overflow-hidden">
                              <div
                                className="h-full bg-[var(--primary)]"
                                style={{ width: `${it.progress_pct}%` }}
                              />
                            </div>
                            <span className="font-mono tabular-nums text-[var(--text-secondary)]">
                              {it.progress_pct}%
                            </span>
                          </div>
                        </td>
                        <td className="py-2.5 pr-3 font-mono tabular-nums text-[var(--text-secondary)]">
                          {it.status === "completed" ? (
                            <span className="text-[var(--primary)]">
                              {it.seconds_matched}s &bull; {clipsCount}c / {imgsCount}i
                            </span>
                          ) : (
                            "—"
                          )}
                        </td>
                        <td
                          className="py-2.5 text-right"
                          onClick={(e) => e.stopPropagation()}
                        >
                          <div className="inline-flex items-center gap-1">
                            {it.status === "pending" && (
                              <>
                                <button
                                  type="button"
                                  disabled={pIdx <= 0 || busyId !== null}
                                  onClick={() => movePendingItem(q, it.id, -1)}
                                  className="rounded p-1 text-[var(--muted)] hover:bg-[var(--elevated)] hover:text-[var(--text)] disabled:opacity-30"
                                  title="Move Up"
                                >
                                  <ArrowUp className="h-3.5 w-3.5" />
                                </button>
                                <button
                                  type="button"
                                  disabled={
                                    pIdx < 0 || pIdx >= pendingItems.length - 1 || busyId !== null
                                  }
                                  onClick={() => movePendingItem(q, it.id, 1)}
                                  className="rounded p-1 text-[var(--muted)] hover:bg-[var(--elevated)] hover:text-[var(--text)] disabled:opacity-30"
                                  title="Move Down"
                                >
                                  <ArrowDown className="h-3.5 w-3.5" />
                                </button>
                                <button
                                  type="button"
                                  disabled={busyId !== null}
                                  onClick={() =>
                                    runAction(`skip:${it.id}`, async () => {
                                      await apiFetch(
                                        `/api/queues/${q.id}/items/${it.id}/skip`,
                                        { method: "POST" }
                                      );
                                    })
                                  }
                                  className="rounded p-1 text-[var(--warning)] hover:bg-[var(--elevated)]"
                                  title="Skip Episode"
                                >
                                  <SkipForward className="h-3.5 w-3.5" />
                                </button>
                                <button
                                  type="button"
                                  disabled={busyId !== null}
                                  onClick={() =>
                                    runAction(`del-item:${it.id}`, async () => {
                                      await apiFetch(`/api/queues/${q.id}/items/${it.id}`, {
                                        method: "DELETE",
                                      });
                                    })
                                  }
                                  className="rounded p-1 text-[var(--error)] hover:bg-[var(--elevated)]"
                                  title="Remove Episode"
                                >
                                  <Trash2 className="h-3.5 w-3.5" />
                                </button>
                              </>
                            )}
                            {it.status === "failed" && (
                              <button
                                type="button"
                                disabled={busyId !== null}
                                onClick={() =>
                                  runAction(`retry:${it.id}`, async () => {
                                    await apiFetch(
                                      `/api/queues/${q.id}/items/${it.id}/retry`,
                                      { method: "POST" }
                                    );
                                  })
                                }
                                className="inline-flex items-center gap-1 rounded-md bg-[var(--warning)]/15 px-2 py-1 text-[11px] font-semibold text-[var(--warning)] hover:bg-[var(--warning)]/25"
                              >
                                <RotateCcw className="h-3 w-3" />
                                Retry
                              </button>
                            )}
                            {isClickable && (
                              <button
                                type="button"
                                onClick={() => onInspectItem(q.id, it.id)}
                                className="inline-flex items-center gap-0.5 rounded-md border border-[var(--border)] bg-[var(--surface-2)] px-2 py-1 text-[11px] font-medium text-[var(--primary)] hover:bg-[var(--elevated)]"
                              >
                                Inspect
                                <ChevronRight className="h-3 w-3" />
                              </button>
                            )}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        );
      })}

      <ConfirmationDialog
        open={confirmDeleteJobId !== null}
        title="Delete Queue Job"
        message={`Remove Job #${confirmDeleteJobId ?? ""} from the queue history? Extracted clips and screenshots in your library will not be deleted.`}
        confirmLabel="Delete Job"
        danger
        onCancel={() => setConfirmDeleteJobId(null)}
        onConfirm={() => {
          const id = confirmDeleteJobId;
          setConfirmDeleteJobId(null);
          if (id !== null) {
            runAction(`delete:${id}`, async () => {
              await apiFetch(`/api/queues/${id}`, { method: "DELETE" });
            });
          }
        }}
      />
    </section>
  );
}
