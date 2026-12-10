"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  Film,
  Grid,
  Image as ImageIcon,
  List,
  Plus,
  X,
} from "lucide-react";
import {
  apiFetch,
  Character,
  VideoEpisode,
  YouTubeResult,
} from "@/lib/api";
import { useLiveStudio } from "@/components/LiveStudioContext";
import {
  EmptyState,
  FilterBar,
  PageHeader,
  StatusBadge,
} from "@/components/ui";
import { EpisodeDetailDrawer } from "@/components/processing/EpisodeDetailDrawer";

type EpFilter = "all" | "pending" | "processing" | "completed" | "failed" | "interrupted";

interface UnifiedEpisodeRow {
  key: string;
  episodeNumber: number;
  episodeTitle: string;
  showName: string;
  durationSec: number;
  status: string;
  clipsCount: number;
  screenshotsCount: number;
  characters: string[];
  episodeSlug?: string;
  jobId?: number;
  itemId?: number;
  scannedAt?: string;
}

export default function EpisodesPage() {
  const router = useRouter();
  const { snapshot, activeProject, driveStatus } = useLiveStudio();
  const [characters, setCharacters] = useState<Character[]>([]);
  const [videos, setVideos] = useState<VideoEpisode[]>([]);
  const [mounted, setMounted] = useState(false);

  // Batch Creator drawer/panel (kept open by default so range & continue options stay visible)
  const [showCreator, setShowCreator] = useState(true);
  const [characterSlug, setCharacterSlug] = useState("");
  const [showName, setShowName] = useState(activeProject);
  const [startEp, setStartEp] = useState(1);
  const [endEp, setEndEp] = useState(10);
  const [rangeInitialized, setRangeInitialized] = useState(false);
  const [sourceMode, setSourceMode] = useState<"youtube" | "local" | "licensed">("youtube");
  const [localFolder, setLocalFolder] = useState("");
  const [licensedTemplate, setLicensedTemplate] = useState("");
  const [deleteAfterScan, setDeleteAfterScan] = useState(true);
  const [stagedYt, setStagedYt] = useState<YouTubeResult[]>([]);
  const [statusMsg, setStatusMsg] = useState("");
  const [submitting, setSubmitting] = useState(false);

  // View & Filters
  const [viewMode, setViewMode] = useState<"grid" | "table">("grid");
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<EpFilter>("all");
  const [sortBy, setSortBy] = useState<"ep_asc" | "ep_desc" | "clips_desc">("ep_asc");
  const [drawerTarget, setDrawerTarget] = useState<{ jobId: number; itemId: number } | null>(null);

  useEffect(() => {
    setMounted(true);
    setShowName(activeProject);
    apiFetch<Character[]>("/api/characters")
      .then((list) => {
        setCharacters(list);
        if (list.length) setCharacterSlug(list[0].slug);
      })
      .catch(() => {});
    apiFetch<VideoEpisode[]>("/api/videos").then(setVideos).catch(() => {});
    const raw = localStorage.getItem("scenehunter_yt_queue");
    if (raw) {
      try {
        setStagedYt(JSON.parse(raw));
      } catch {
        // ignore
      }
    }
  }, [activeProject]);

  const lastCompletedEp = useMemo(() => {
    let maxEp = 0;
    const cp = driveStatus?.checkpoints?.find(
      (c) =>
        c.show_name.toLowerCase() === showName.trim().toLowerCase() &&
        (!characterSlug || c.character_slug === characterSlug)
    );
    if (cp?.last_completed_episode != null && cp.last_completed_episode > maxEp) {
      maxEp = cp.last_completed_episode;
    }
    for (const v of videos) {
      const n = Number(v.episode_number);
      if (Number.isFinite(n) && n > maxEp) maxEp = n;
    }
    for (const q of snapshot?.queues || []) {
      for (const it of q.items) {
        if (it.status === "completed" && it.episode_number > maxEp) {
          maxEp = it.episode_number;
        }
      }
    }
    return maxEp;
  }, [driveStatus, videos, snapshot, showName, characterSlug]);

  const nextPendingEp = lastCompletedEp + 1;

  useEffect(() => {
    if (!rangeInitialized && lastCompletedEp > 0) {
      setStartEp(lastCompletedEp + 1);
      setEndEp(lastCompletedEp + 10);
      setRangeInitialized(true);
    }
  }, [lastCompletedEp, rangeInitialized]);

  function applyContinueRange(count: number) {
    setStartEp(nextPendingEp);
    setEndEp(nextPendingEp + count - 1);
    setRangeInitialized(true);
  }

  async function startRangeQueue(e: React.FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    setStatusMsg("Creating sequential episode queue...");
    try {
      await apiFetch("/api/queues", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          show_name: showName,
          character_slug: characterSlug,
          start_episode: Number(startEp),
          end_episode: Number(endEp),
          source_mode: sourceMode,
          local_folder: sourceMode === "local" ? localFolder : null,
          licensed_url_template: sourceMode === "licensed" ? licensedTemplate : null,
          delete_after_scan: deleteAfterScan,
        }),
      });
      router.push("/processing");
    } catch (err: unknown) {
      setStatusMsg(`Error: ${err instanceof Error ? err.message : "Failed"}`);
    } finally {
      setSubmitting(false);
    }
  }

  async function startStagedQueue() {
    if (!stagedYt.length || !characterSlug) return;
    setSubmitting(true);
    setStatusMsg("Starting sequential queue for staged items...");
    try {
      const episodes = stagedYt.map((v, idx) => ({
        episode_number: v.episode_number ?? idx + 1,
        episode_title: v.title,
        source_url: v.url,
        delete_after_scan: true,
      }));
      const epNums = episodes.map((e) => e.episode_number);
      await apiFetch("/api/queues", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          show_name: showName,
          character_slug: characterSlug,
          start_episode: Math.min(...epNums),
          end_episode: Math.max(...epNums),
          episodes,
        }),
      });
      localStorage.removeItem("scenehunter_yt_queue");
      router.push("/processing");
    } catch (err: unknown) {
      setStatusMsg(`Error: ${err instanceof Error ? err.message : "Failed"}`);
    } finally {
      setSubmitting(false);
    }
  }

  const unifiedRows = useMemo(() => {
    const map = new Map<string, UnifiedEpisodeRow>();
    for (const v of videos) {
      const epNum = Number(v.episode_number) || 0;
      const key = `${v.show_name}::${epNum}::${v.episode_slug}`;
      map.set(key, {
        key,
        episodeNumber: epNum,
        episodeTitle: v.episode_title,
        showName: v.show_name,
        durationSec: v.duration_sec,
        status: "completed",
        clipsCount: v.clips_count,
        screenshotsCount: v.screenshots_count,
        characters: v.characters,
        episodeSlug: v.episode_slug,
        scannedAt: v.scanned_at,
      });
    }
    for (const q of snapshot?.queues || []) {
      for (const it of q.items) {
        const isInterrupted =
          it.status === "failed" &&
          (it.error_message || "").toLowerCase().includes("interrupted");
        const existing = Array.from(map.values()).find(
          (r) => r.showName === q.show_name && r.episodeNumber === it.episode_number
        );
        if (existing) {
          existing.jobId = q.id;
          existing.itemId = it.id;
        } else {
          map.set(`q-${q.id}-${it.id}`, {
            key: `q-${q.id}-${it.id}`,
            episodeNumber: it.episode_number,
            episodeTitle: it.episode_title,
            showName: q.show_name,
            durationSec: 0,
            status: isInterrupted ? "interrupted" : it.status,
            clipsCount: it.clips_extracted ?? it.seconds_matched,
            screenshotsCount: it.images_extracted ?? it.seconds_matched,
            characters: q.character_name ? [q.character_name] : [],
            jobId: q.id,
            itemId: it.id,
          });
        }
      }
    }

    let list = Array.from(map.values()).filter((r) => {
      if (statusFilter !== "all" && r.status !== statusFilter) return false;
      if (search.trim()) {
        const q = search.trim().toLowerCase();
        const hay = `${r.episodeNumber} ${r.episodeTitle} ${r.showName} ${r.characters.join(" ")}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    list = list.sort((a, b) => {
      if (sortBy === "ep_desc") return b.episodeNumber - a.episodeNumber;
      if (sortBy === "clips_desc") return b.clipsCount - a.clipsCount;
      return a.episodeNumber - b.episodeNumber;
    });

    return list;
  }, [videos, snapshot?.queues, statusFilter, search, sortBy]);

  if (!mounted) {
    return <div className="p-6 text-sm text-[var(--muted)]">Loading Episodes...</div>;
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Episodes"
        subtitle="Browse scanned and queued episodes, launch sequential 1 → N batch queues, and inspect extracted clips."
        actions={
          <div className="flex items-center gap-2">
            <div className="flex rounded-lg border border-[var(--border)] bg-[var(--surface)] p-0.5 text-xs">
              <button
                type="button"
                onClick={() => setViewMode("grid")}
                className={`rounded-md p-1.5 ${
                  viewMode === "grid"
                    ? "bg-[var(--primary)] text-white"
                    : "text-[var(--muted)]"
                }`}
                title="Grid view"
              >
                <Grid className="h-3.5 w-3.5" />
              </button>
              <button
                type="button"
                onClick={() => setViewMode("table")}
                className={`rounded-md p-1.5 ${
                  viewMode === "table"
                    ? "bg-[var(--primary)] text-white"
                    : "text-[var(--muted)]"
                }`}
                title="Table view"
              >
                <List className="h-3.5 w-3.5" />
              </button>
            </div>
            <button
              type="button"
              onClick={() => setShowCreator((v) => !v)}
              className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3.5 text-xs font-semibold text-white hover:opacity-90"
            >
              {showCreator ? <X className="h-3.5 w-3.5" /> : <Plus className="h-3.5 w-3.5" />}
              {showCreator ? "Close Batch Form" : "New Batch Queue"}
            </button>
          </div>
        }
      />

      {statusMsg && (
        <div className="rounded-xl border border-[var(--primary)]/40 bg-[var(--primary)]/10 p-3 text-xs text-[var(--primary)]">
          {statusMsg}
        </div>
      )}

      {/* Batch Queue Creator */}
      {showCreator && (
        <form
          onSubmit={startRangeQueue}
          className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-5 space-y-4"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-[var(--text)]">
                Sequential Episode Range (1 &rarr; N)
              </h2>
              <p className="text-[11px] text-[var(--text-secondary)]">
                {lastCompletedEp > 0
                  ? `Last completed: Ep ${lastCompletedEp} • Next episode to continue: Ep ${nextPendingEp}`
                  : "No completed episodes yet — starting from Episode 1."}
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {lastCompletedEp > 0 && (
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => applyContinueRange(10)}
                    className="h-8 rounded-lg border border-[var(--primary)]/40 bg-[var(--soft-accent)] px-2.5 text-xs font-semibold text-[var(--primary-deep)] hover:bg-[var(--elevated)] transition"
                  >
                    Continue Ep {nextPendingEp} &rarr; {nextPendingEp + 9}
                  </button>
                  <button
                    type="button"
                    onClick={() => applyContinueRange(20)}
                    className="h-8 rounded-lg border border-[var(--border)] bg-[var(--surface-2)] px-2.5 text-xs font-medium text-[var(--text)] hover:bg-[var(--elevated)] transition"
                  >
                    +20 Eps
                  </button>
                </div>
              )}
              <div className="flex rounded-lg border border-[var(--border)] bg-[var(--bg)] p-1 text-xs">
                {(["youtube", "local", "licensed"] as const).map((m) => (
                  <button
                    key={m}
                    type="button"
                    onClick={() => setSourceMode(m)}
                    className={`rounded-md px-3 py-1 font-medium capitalize ${
                      sourceMode === m
                        ? "bg-[var(--primary)] text-white"
                        : "text-[var(--muted)]"
                    }`}
                  >
                    {m}
                  </button>
                ))}
              </div>
            </div>
          </div>

          <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-3">
            <div>
              <label className="block text-xs text-[var(--muted)] mb-1">Show Name</label>
              <input
                value={showName}
                onChange={(e) => setShowName(e.target.value)}
                required
                className="h-9 w-full rounded-lg border border-[var(--border)] bg-[var(--bg)] px-3 text-xs"
              />
            </div>
            <div>
              <label className="block text-xs text-[var(--muted)] mb-1">Target Character</label>
              <select
                value={characterSlug}
                onChange={(e) => setCharacterSlug(e.target.value)}
                className="h-9 w-full rounded-lg border border-[var(--border)] bg-[var(--bg)] px-3 text-xs"
              >
                {characters.map((c) => (
                  <option key={c.id} value={c.slug}>{c.name}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs text-[var(--muted)] mb-1">Start Ep</label>
              <input
                type="number"
                min={1}
                value={startEp}
                onChange={(e) => setStartEp(Number(e.target.value))}
                className="h-9 w-full rounded-lg border border-[var(--border)] bg-[var(--bg)] px-3 text-xs"
              />
            </div>
            <div>
              <label className="block text-xs text-[var(--muted)] mb-1">End Ep</label>
              <input
                type="number"
                min={1}
                value={endEp}
                onChange={(e) => setEndEp(Number(e.target.value))}
                className="h-9 w-full rounded-lg border border-[var(--border)] bg-[var(--bg)] px-3 text-xs"
              />
            </div>
          </div>

          {sourceMode === "local" && (
            <div>
              <label className="block text-xs text-[var(--muted)] mb-1">Local Folder Path</label>
              <input
                value={localFolder}
                onChange={(e) => setLocalFolder(e.target.value)}
                placeholder="D:\Videos\TMKOC"
                required
                className="h-9 w-full rounded-lg border border-[var(--border)] bg-[var(--bg)] px-3 text-xs"
              />
            </div>
          )}

          {sourceMode === "licensed" && (
            <div>
              <label className="block text-xs text-[var(--muted)] mb-1">URL Template</label>
              <input
                value={licensedTemplate}
                onChange={(e) => setLicensedTemplate(e.target.value)}
                placeholder="https://cdn.example.com/ep_{ep_padded}.mp4"
                required
                className="h-9 w-full rounded-lg border border-[var(--border)] bg-[var(--bg)] px-3 text-xs"
              />
            </div>
          )}

          <div className="flex flex-wrap items-center justify-between gap-3">
            <label className="inline-flex items-center gap-2 text-xs text-[var(--muted)]">
              <input
                type="checkbox"
                checked={deleteAfterScan}
                onChange={(e) => setDeleteAfterScan(e.target.checked)}
              />
              Delete temporary video after extracting clips &amp; screenshots
            </label>
            <button
              type="submit"
              disabled={submitting || !characterSlug}
              className="h-9 rounded-lg bg-[var(--primary)] px-4 text-xs font-semibold text-white hover:opacity-90 disabled:opacity-50"
            >
              {submitting ? "Starting..." : "Start Sequential Queue"}
            </button>
          </div>
        </form>
      )}

      {stagedYt.length > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[var(--primary)]/40 bg-[var(--primary)]/10 p-3.5 text-xs">
          <span>
            <strong>{stagedYt.length}</strong> YouTube video(s) staged from search.
          </span>
          <button
            type="button"
            disabled={submitting || !characterSlug}
            onClick={startStagedQueue}
            className="rounded-lg bg-[var(--primary)] px-3 py-1.5 font-semibold text-white"
          >
            Queue Staged Videos
          </button>
        </div>
      )}

      {/* Filters & Sort */}
      <FilterBar
        search={search}
        onSearchChange={setSearch}
        searchPlaceholder="Search by episode #, title, show, or character..."
      >
        <div className="flex flex-wrap gap-1">
          {(["all", "pending", "processing", "completed", "failed", "interrupted"] as EpFilter[]).map(
            (st) => (
              <button
                key={st}
                type="button"
                onClick={() => setStatusFilter(st)}
                className={`rounded-lg px-2.5 py-1.5 text-xs font-medium capitalize transition ${
                  statusFilter === st
                    ? "bg-[var(--primary)] text-white"
                    : "border border-[var(--border)] bg-[var(--bg)] text-[var(--muted)] hover:text-[var(--text)]"
                }`}
              >
                {st}
              </button>
            )
          )}
        </div>
        <select
          value={sortBy}
          onChange={(e) => setSortBy(e.target.value as "ep_asc" | "ep_desc" | "clips_desc")}
          className="h-9 rounded-lg border border-[var(--border)] bg-[var(--bg)] px-2.5 text-xs"
        >
          <option value="ep_asc">Episode ↑</option>
          <option value="ep_desc">Episode ↓</option>
          <option value="clips_desc">Most Clips</option>
        </select>
      </FilterBar>

      {/* Episode Grid or Table */}
      {unifiedRows.length === 0 ? (
        <EmptyState
          title="No Episodes Found"
          description="Scan an episode in Studio or start a batch queue above."
          action={
            <Link
              href="/"
              className="rounded-lg bg-[var(--primary)] px-4 py-2 text-xs font-semibold text-white"
            >
              Open Studio
            </Link>
          }
        />
      ) : viewMode === "grid" ? (
        <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {unifiedRows.map((ep) => (
            <div
              key={ep.key}
              onClick={() => {
                if (ep.jobId && ep.itemId) {
                  setDrawerTarget({ jobId: ep.jobId, itemId: ep.itemId });
                } else if (ep.episodeSlug) {
                  router.push(`/videos?episode=${encodeURIComponent(ep.episodeSlug)}`);
                }
              }}
              className="cursor-pointer rounded-xl border border-[var(--border)] bg-[var(--surface)] p-4 space-y-3 hover:border-[var(--primary)]/50 transition"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="rounded-md bg-[var(--primary)]/15 px-2 py-0.5 font-mono text-xs font-semibold text-[var(--primary)]">
                  Ep {ep.episodeNumber || "—"}
                </span>
                <StatusBadge status={ep.status} />
              </div>
              <div>
                <div className="font-semibold text-sm text-[var(--text)] line-clamp-2">
                  {ep.episodeTitle}
                </div>
                <div className="text-xs text-[var(--muted)] mt-0.5">{ep.showName}</div>
              </div>
              <div className="flex items-center justify-between pt-2 border-t border-[var(--border)] text-xs text-[var(--muted)]">
                <span className="inline-flex items-center gap-1 font-mono">
                  <Film className="h-3.5 w-3.5 text-[var(--primary)]" />
                  {ep.clipsCount} clips
                </span>
                <span className="inline-flex items-center gap-1 font-mono">
                  <ImageIcon className="h-3.5 w-3.5 text-[var(--success)]" />
                  {ep.screenshotsCount} imgs
                </span>
                <span className="font-mono">
                  {ep.durationSec > 0 ? `${Math.round(ep.durationSec / 60)}m` : "—"}
                </span>
              </div>
            </div>
          ))}
        </div>
      ) : (
        <div className="rounded-xl border border-[var(--border)] bg-[var(--surface)] overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-[var(--border)] text-[var(--muted)]">
              <tr>
                <th className="p-3">Ep #</th>
                <th className="p-3">Title</th>
                <th className="p-3">Show</th>
                <th className="p-3">Status</th>
                <th className="p-3">Clips / Screenshots</th>
                <th className="p-3">Duration</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border)]">
              {unifiedRows.map((ep) => (
                <tr
                  key={ep.key}
                  onClick={() => {
                    if (ep.jobId && ep.itemId) {
                      setDrawerTarget({ jobId: ep.jobId, itemId: ep.itemId });
                    } else if (ep.episodeSlug) {
                      router.push(`/videos?episode=${encodeURIComponent(ep.episodeSlug)}`);
                    }
                  }}
                  className="cursor-pointer hover:bg-[var(--elevated)]/60 transition"
                >
                  <td className="p-3 font-mono font-semibold text-[var(--primary)]">
                    {ep.episodeNumber || "—"}
                  </td>
                  <td className="p-3 font-medium text-[var(--text)]">{ep.episodeTitle}</td>
                  <td className="p-3 text-[var(--muted)]">{ep.showName}</td>
                  <td className="p-3">
                    <StatusBadge status={ep.status} />
                  </td>
                  <td className="p-3 font-mono">
                    {ep.clipsCount} / {ep.screenshotsCount}
                  </td>
                  <td className="p-3 font-mono text-[var(--muted)]">
                    {ep.durationSec > 0 ? `${Math.round(ep.durationSec / 60)}m` : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {drawerTarget && (
        <EpisodeDetailDrawer
          jobId={drawerTarget.jobId}
          itemId={drawerTarget.itemId}
          siblingItems={[]}
          onClose={() => setDrawerTarget(null)}
          onSelectSibling={(itemId) =>
            setDrawerTarget((prev) => (prev ? { ...prev, itemId } : null))
          }
          onRetried={() => {
            apiFetch<VideoEpisode[]>("/api/videos").then(setVideos).catch(() => {});
          }}
        />
      )}
    </div>
  );
}
