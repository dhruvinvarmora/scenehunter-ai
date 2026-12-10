"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Download,
  ExternalLink,
  Film,
  Image as ImageIcon,
  RefreshCw,
  RotateCcw,
  Sparkles,
  Wrench,
  X,
} from "lucide-react";
import {
  apiFetch,
  EpisodeDetailResponse,
  mediaUrl,
  QueueItem,
} from "@/lib/api";
import { LightboxItem, MediaLightboxModal } from "./MediaLightboxModal";

interface Props {
  jobId: number;
  itemId: number;
  siblingItems: QueueItem[];
  onClose: () => void;
  onSelectSibling: (itemId: number) => void;
  onRetried: () => void;
}

export function EpisodeDetailDrawer({
  jobId,
  itemId,
  siblingItems,
  onClose,
  onSelectSibling,
  onRetried,
}: Props) {
  const router = useRouter();
  const [detail, setDetail] = useState<EpisodeDetailResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [tab, setTab] = useState<"findings" | "screenshots" | "diagnostics">("findings");
  const [sceneFilter, setSceneFilter] = useState<string>("all");
  const [minConf, setMinConf] = useState<number>(0);
  const [expandAllFrames, setExpandAllFrames] = useState<boolean>(false);
  const [selectedClipIds, setSelectedClipIds] = useState<number[]>([]);
  const [reelTitle, setReelTitle] = useState("");
  const [reelFormat, setReelFormat] = useState("9:16");
  const [buildingReel, setBuildingReel] = useState(false);

  // Diagnostics retry form
  const [sourcePathInput, setSourcePathInput] = useState("");
  const [sourceUrlInput, setSourceUrlInput] = useState("");
  const [retrying, setRetrying] = useState(false);

  // Lightbox
  const [lightboxItems, setLightboxItems] = useState<LightboxItem[]>([]);
  const [lightboxIdx, setLightboxIdx] = useState<number | null>(null);

  async function fetchDetail() {
    setLoading(true);
    setError("");
    try {
      const data = await apiFetch<EpisodeDetailResponse>(
        `/api/queues/${jobId}/items/${itemId}/detail`
      );
      setDetail(data);
      setReelTitle(
        `${data.job.character_name || "Character"} - Ep ${data.item.episode_number}`
      );
      setSourcePathInput(data.item.source_path || "");
      setSourceUrlInput(data.item.source_url || "");
      setSelectedClipIds([]);
      setSceneFilter("all");
      if (data.item.status === "failed" || data.item.status === "skipped") {
        setTab("diagnostics");
      } else {
        setTab("findings");
      }
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to load episode details");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    fetchDetail();
  }, [jobId, itemId]);

  const siblingIdx = siblingItems.findIndex((x) => x.id === itemId);
  const prevSibling = siblingIdx > 0 ? siblingItems[siblingIdx - 1] : null;
  const nextSibling =
    siblingIdx >= 0 && siblingIdx < siblingItems.length - 1
      ? siblingItems[siblingIdx + 1]
      : null;

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (lightboxIdx !== null) return;
      if (e.key === "Escape") onClose();
      else if (e.key === "ArrowLeft" && prevSibling) onSelectSibling(prevSibling.id);
      else if (e.key === "ArrowRight" && nextSibling) onSelectSibling(nextSibling.id);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [lightboxIdx, prevSibling, nextSibling, onClose, onSelectSibling]);

  const filteredFindings = useMemo(() => {
    if (!detail) return [];
    return detail.findings.filter((f) => {
      if (sceneFilter !== "all" && f.scene_id !== sceneFilter) return false;
      if (f.confidence < minConf) return false;
      return true;
    });
  }, [detail, sceneFilter, minConf]);

  const galleryFrames = useMemo(() => {
    if (!detail) return [];
    const list: Array<{
      findingId: number;
      timestampHms: string;
      confidence: number;
      bbox: number[];
      url: string;
      filename: string;
      exists: boolean;
      isBest: boolean;
    }> = [];
    for (const f of filteredFindings) {
      const frames = expandAllFrames
        ? f.all_frames
        : f.all_frames.filter((fr) => fr.is_best).slice(0, 1);
      const chosen = frames.length ? frames : f.all_frames.slice(0, 1);
      for (const fr of chosen) {
        list.push({
          findingId: f.id,
          timestampHms: f.timestamp_hms,
          confidence: f.confidence,
          bbox: f.bbox,
          url: fr.url,
          filename: fr.filename,
          exists: fr.exists,
          isBest: fr.is_best,
        });
      }
    }
    return list;
  }, [filteredFindings, expandAllFrames, detail]);

  function openLightboxAt(idx: number) {
    setLightboxItems(
      galleryFrames.map((gf) => ({
        url: gf.url,
        filename: gf.filename,
        timestampHms: gf.timestampHms,
        confidence: gf.confidence,
        bbox: gf.bbox,
        videoWidth: detail?.video?.width,
        videoHeight: detail?.video?.height,
      }))
    );
    setLightboxIdx(idx);
  }

  function toggleClip(id: number) {
    setSelectedClipIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  }

  async function handleBuildReel() {
    if (!selectedClipIds.length) return;
    setBuildingReel(true);
    setError("");
    try {
      await apiFetch("/api/compilations", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title: reelTitle.trim() || "Episode Compilation",
          appearance_ids: selectedClipIds,
          format: reelFormat,
          aspect_mode: "face_crop",
        }),
      });
      router.push("/publishing");
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to build compilation");
    } finally {
      setBuildingReel(false);
    }
  }

  async function handleRetryEpisode(useInputs: boolean) {
    setRetrying(true);
    setError("");
    try {
      await apiFetch(`/api/queues/${jobId}/items/${itemId}/retry`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(
          useInputs
            ? {
                source_path: sourcePathInput.trim() || null,
                source_url: sourceUrlInput.trim() || null,
              }
            : {}
        ),
      });
      onRetried();
      onClose();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Retry failed");
    } finally {
      setRetrying(false);
    }
  }

  const durationSec = Math.max(detail?.video?.duration_sec || 1, 1);

  return (
    <>
      <div
        className="fixed inset-0 z-50 flex justify-end bg-black/70 backdrop-blur-sm"
        onClick={onClose}
      >
        <aside
          className="relative h-full w-full max-w-4xl overflow-y-auto border-l border-[var(--border)] bg-[var(--surface)] p-5 sm:p-6 space-y-5 shadow-2xl"
          onClick={(e) => e.stopPropagation()}
        >
          {/* Header */}
          <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[var(--border)] pb-4">
            <div className="flex items-center gap-3">
              {detail?.job.character_reference_url && (
                <img
                  src={mediaUrl(detail.job.character_reference_url)}
                  alt={detail.job.character_name}
                  className="h-11 w-11 rounded-full object-cover ring-2 ring-[var(--primary)]/40"
                />
              )}
              <div>
                <div className="flex flex-wrap items-center gap-2 text-xs text-[var(--text-secondary)]">
                  <span className="font-semibold text-[var(--primary)]">
                    {detail?.job.show_name || "Loading..."}
                  </span>
                  {detail?.job.character_name && (
                    <>
                      <span>&bull;</span>
                      <span>{detail.job.character_name}</span>
                    </>
                  )}
                  {detail?.video && (
                    <>
                      <span>&bull;</span>
                      <span className="font-mono tabular-nums">
                        {detail.video.width}&times;{detail.video.height} @ {detail.video.fps.toFixed(0)}fps
                      </span>
                    </>
                  )}
                </div>
                <h2 className="text-lg font-semibold text-[var(--text)]">
                  {detail
                    ? `Ep ${detail.item.episode_number}: ${detail.item.episode_title}`
                    : "Loading Episode Details..."}
                </h2>
              </div>
            </div>

            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={!prevSibling}
                onClick={() => prevSibling && onSelectSibling(prevSibling.id)}
                className="rounded-lg border border-[var(--border)] bg-[var(--surface-2)] p-1.5 text-[var(--text-secondary)] hover:bg-[var(--elevated)] hover:text-[var(--text)] disabled:opacity-40"
                title="Previous Episode"
              >
                <ChevronLeft className="h-4 w-4" />
              </button>
              <button
                type="button"
                disabled={!nextSibling}
                onClick={() => nextSibling && onSelectSibling(nextSibling.id)}
                className="rounded-lg border border-[var(--border)] bg-[var(--surface-2)] p-1.5 text-[var(--text-secondary)] hover:bg-[var(--elevated)] hover:text-[var(--text)] disabled:opacity-40"
                title="Next Episode"
              >
                <ChevronRight className="h-4 w-4" />
              </button>
              <button
                type="button"
                onClick={fetchDetail}
                className="rounded-lg border border-[var(--border)] bg-[var(--surface-2)] p-1.5 text-[var(--text-secondary)] hover:bg-[var(--elevated)] hover:text-[var(--text)]"
                title="Refresh"
              >
                <RefreshCw className="h-4 w-4" />
              </button>
              <button
                type="button"
                onClick={onClose}
                className="rounded-lg border border-[var(--border)] bg-[var(--surface-2)] p-1.5 text-[var(--text)] hover:bg-[var(--elevated)]"
                aria-label="Close detail drawer"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
          </div>

          {error && (
            <div className="rounded-xl border border-[var(--error)]/40 bg-[var(--error)]/10 p-3 text-xs text-[var(--error)]">
              {error}
            </div>
          )}

          {loading ? (
            <div className="py-16 text-center text-sm text-slate-400">
              Loading findings, clips, and screenshots...
            </div>
          ) : detail ? (
            <>
              {/* 4 Summary KPIs */}
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3">
                  <div className="text-[11px] text-slate-400">Matched Seconds</div>
                  <div className="text-lg font-bold font-mono text-sky-400">
                    {detail.summary.total_findings}
                  </div>
                </div>
                <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3">
                  <div className="text-[11px] text-slate-400">Extracted Clips</div>
                  <div className="text-lg font-bold font-mono text-emerald-400">
                    {detail.summary.clips_available_on_disk} / {detail.summary.total_clips}
                  </div>
                </div>
                <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3">
                  <div className="text-[11px] text-slate-400">Saved Screenshots</div>
                  <div className="text-lg font-bold font-mono text-violet-400">
                    {detail.summary.screenshots_available_on_disk} / {detail.summary.total_screenshots}
                  </div>
                </div>
                <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3">
                  <div className="text-[11px] text-slate-400">Peak Confidence</div>
                  <div className="text-lg font-bold font-mono text-amber-300">
                    {detail.summary.max_confidence > 0
                      ? `${(detail.summary.max_confidence * 100).toFixed(1)}%`
                      : "—"}
                  </div>
                </div>
              </div>

              {/* Episode Detection Timeline Strip */}
              {detail.video && detail.findings.length > 0 && (
                <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-3 space-y-2">
                  <div className="flex items-center justify-between text-[11px] text-slate-400">
                    <span>Episode Appearance Timeline ({detail.findings.length} hits)</span>
                    <span className="font-mono">
                      {Math.floor(durationSec / 60)}m {Math.round(durationSec % 60)}s total
                    </span>
                  </div>
                  <div className="relative h-5 w-full rounded-lg bg-slate-950 border border-slate-800 overflow-hidden">
                    {detail.findings.map((f) => {
                      const leftPct = Math.min(99, (f.second_offset / durationSec) * 100);
                      return (
                        <button
                          key={f.id}
                          type="button"
                          onClick={() => {
                            setTab("findings");
                            const el = document.getElementById(`finding-${f.id}`);
                            el?.scrollIntoView({ behavior: "smooth", block: "center" });
                          }}
                          title={`${f.timestamp_hms} (${(f.confidence * 100).toFixed(0)}%)`}
                          className="absolute top-0 bottom-0 w-1.5 bg-sky-400 hover:bg-emerald-400 transition"
                          style={{ left: `${leftPct}%` }}
                        />
                      );
                    })}
                  </div>
                </div>
              )}

              {/* Tabs */}
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-3">
                <div className="flex rounded-xl border border-slate-800 bg-slate-900 p-1 text-xs">
                  <button
                    type="button"
                    onClick={() => setTab("findings")}
                    className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-medium transition ${
                      tab === "findings"
                        ? "bg-sky-500 text-slate-950"
                        : "text-slate-300 hover:text-white"
                    }`}
                  >
                    <Film className="h-3.5 w-3.5" />
                    Findings &amp; Clips ({detail.findings.length})
                  </button>
                  <button
                    type="button"
                    onClick={() => setTab("screenshots")}
                    className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-medium transition ${
                      tab === "screenshots"
                        ? "bg-sky-500 text-slate-950"
                        : "text-slate-300 hover:text-white"
                    }`}
                  >
                    <ImageIcon className="h-3.5 w-3.5" />
                    Screenshots ({detail.summary.total_screenshots})
                  </button>
                  <button
                    type="button"
                    onClick={() => setTab("diagnostics")}
                    className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-medium transition ${
                      tab === "diagnostics"
                        ? "bg-sky-500 text-slate-950"
                        : "text-slate-300 hover:text-white"
                    }`}
                  >
                    <Wrench className="h-3.5 w-3.5" />
                    Diagnostics &amp; Source
                  </button>
                </div>

                {detail.video && (
                  <Link
                    href={`/videos?episode=${encodeURIComponent(detail.video.episode_slug)}`}
                    className="inline-flex items-center gap-1 text-xs text-sky-400 hover:underline"
                  >
                    Open in Media Library
                    <ExternalLink className="h-3 w-3" />
                  </Link>
                )}
              </div>

              {/* Scene & Confidence Filters */}
              {tab !== "diagnostics" && detail.findings.length > 0 && (
                <div className="flex flex-wrap items-center gap-3 text-xs">
                  <select
                    value={sceneFilter}
                    onChange={(e) => setSceneFilter(e.target.value)}
                    className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5"
                  >
                    <option value="all">All Scenes ({detail.summary.scenes_matched.length})</option>
                    {detail.summary.scenes_matched.map((s) => (
                      <option key={s.scene_id} value={s.scene_id}>
                        {s.scene_id} ({s.count} hits)
                      </option>
                    ))}
                  </select>
                  <label className="flex items-center gap-2 text-slate-300">
                    <span>Min Confidence: {(minConf * 100).toFixed(0)}%</span>
                    <input
                      type="range"
                      min={0}
                      max={0.9}
                      step={0.05}
                      value={minConf}
                      onChange={(e) => setMinConf(Number(e.target.value))}
                    />
                  </label>
                </div>
              )}

              {/* TAB 1: Findings & Clips */}
              {tab === "findings" && (
                <div className="space-y-4">
                  {detail.item.status === "completed" && detail.findings.length === 0 ? (
                    <div className="rounded-2xl border border-emerald-500/30 bg-emerald-500/5 p-6 text-center space-y-3">
                      <CheckCircle2 className="h-8 w-8 text-emerald-400 mx-auto" />
                      <div className="text-base font-semibold text-white">
                        Scan Completed Cleanly &mdash; 0 Matches Found
                      </div>
                      <p className="text-xs text-slate-300 max-w-md mx-auto">
                        The episode was scanned cleanly
                        {detail.video ? ` (${Math.round(detail.video.duration_sec)}s)` : ""}, and{" "}
                        <strong>{detail.job.character_name}</strong> did not match above the active
                        similarity threshold.
                        {detail.summary.other_characters_matched_count > 0 &&
                          ` (${detail.summary.other_characters_matched_count} other character(s) have matches on this episode.)`}
                      </p>
                      <div className="flex flex-wrap justify-center gap-2 pt-2">
                        <Link
                          href="/settings"
                          className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800"
                        >
                          Adjust Threshold in Settings
                        </Link>
                        <button
                          type="button"
                          onClick={() => setTab("diagnostics")}
                          className="rounded-lg bg-sky-500 px-3 py-1.5 text-xs font-semibold text-slate-950 hover:bg-sky-400"
                        >
                          Retry with Different Source
                        </button>
                      </div>
                    </div>
                  ) : detail.findings.length === 0 ? (
                    <div className="rounded-xl border border-dashed border-slate-800 p-8 text-center text-xs text-slate-400">
                      No findings available for this episode yet (status: {detail.item.status}).
                    </div>
                  ) : (
                    <div className="grid sm:grid-cols-2 gap-4">
                      {filteredFindings.map((f) => {
                        const checked = selectedClipIds.includes(f.id);
                        return (
                          <div
                            id={`finding-${f.id}`}
                            key={f.id}
                            className={`rounded-xl border p-3 space-y-2.5 transition ${
                              checked
                                ? "border-emerald-400 bg-emerald-500/10"
                                : "border-slate-800 bg-slate-900/70"
                            }`}
                          >
                            {f.clip_exists ? (
                              <video
                                src={mediaUrl(f.clip_url)}
                                poster={f.frame_exists ? mediaUrl(f.frame_url) : undefined}
                                controls
                                preload="metadata"
                                className="w-full h-44 rounded-lg bg-black object-cover"
                              />
                            ) : (
                              <div className="flex h-44 flex-col items-center justify-center rounded-lg border border-dashed border-amber-500/40 bg-slate-950 text-xs text-amber-300 p-3 text-center gap-1">
                                <AlertTriangle className="h-5 w-5" />
                                <span>Media file missing on disk (deleted or moved)</span>
                              </div>
                            )}

                            <div className="flex items-center justify-between text-xs">
                              <div className="flex items-center gap-2">
                                <span className="font-mono font-semibold text-sky-400">
                                  {f.timestamp_hms}
                                </span>
                                <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[11px] text-slate-300">
                                  {f.scene_id}
                                </span>
                              </div>
                              <span className="rounded bg-emerald-500/15 px-2 py-0.5 font-mono text-[11px] text-emerald-300">
                                {(f.confidence * 100).toFixed(1)}%
                              </span>
                            </div>

                            <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                              <label className="inline-flex items-center gap-1.5 text-xs text-slate-200 cursor-pointer">
                                <input
                                  type="checkbox"
                                  checked={checked}
                                  onChange={() => toggleClip(f.id)}
                                  className="rounded border-slate-700"
                                />
                                Select for Reel
                              </label>
                              <div className="flex items-center gap-2">
                                <button
                                  type="button"
                                  onClick={() => setTab("screenshots")}
                                  className="rounded-md border border-slate-700 px-2 py-1 text-[11px] text-slate-300 hover:bg-slate-800"
                                >
                                  Screenshots ({f.all_frames.length})
                                </button>
                                {f.clip_exists && (
                                  <a
                                    href={mediaUrl(f.clip_url)}
                                    download={`clip_${f.timestamp_hms}.mp4`}
                                    className="inline-flex items-center gap-1 rounded-md bg-slate-800 px-2 py-1 text-[11px] text-slate-200 hover:bg-slate-700"
                                  >
                                    <Download className="h-3 w-3" />
                                    Clip
                                  </a>
                                )}
                              </div>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  )}

                  {selectedClipIds.length > 0 && (
                    <div className="sticky bottom-0 flex flex-wrap items-center gap-3 rounded-xl border border-emerald-500/40 bg-slate-950/95 p-3 shadow-xl">
                      <span className="text-xs font-semibold text-emerald-300">
                        {selectedClipIds.length} clip(s) selected
                      </span>
                      <input
                        value={reelTitle}
                        onChange={(e) => setReelTitle(e.target.value)}
                        className="flex-1 min-w-[160px] rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs"
                      />
                      <select
                        value={reelFormat}
                        onChange={(e) => setReelFormat(e.target.value)}
                        className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs"
                      >
                        <option value="9:16">9:16 Reel</option>
                        <option value="16:9">16:9 Compilation</option>
                      </select>
                      <button
                        type="button"
                        disabled={buildingReel}
                        onClick={handleBuildReel}
                        className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-500 px-3.5 py-1.5 text-xs font-semibold text-slate-950 hover:bg-emerald-400 disabled:opacity-50"
                      >
                        <Sparkles className="h-3.5 w-3.5" />
                        {buildingReel ? "Building..." : "Build Reel & Publish"}
                      </button>
                    </div>
                  )}
                </div>
              )}

              {/* TAB 2: Screenshots */}
              {tab === "screenshots" && (
                <div className="space-y-4">
                  <div className="flex items-center justify-between text-xs">
                    <span className="text-slate-400">
                      Showing {galleryFrames.length} screenshot(s)
                    </span>
                    <button
                      type="button"
                      onClick={() => setExpandAllFrames((v) => !v)}
                      className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 font-medium text-slate-200 hover:bg-slate-800"
                    >
                      {expandAllFrames
                        ? "Show Best Frame per Second"
                        : `Expand All Frames (${detail.summary.total_screenshots})`}
                    </button>
                  </div>

                  {galleryFrames.length === 0 ? (
                    <div className="rounded-xl border border-dashed border-slate-800 p-8 text-center text-xs text-slate-400">
                      No screenshots saved for this episode.
                    </div>
                  ) : (
                    <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-3">
                      {galleryFrames.map((gf, idx) => (
                        <button
                          key={`${gf.findingId}-${gf.filename}-${idx}`}
                          type="button"
                          onClick={() => gf.exists && openLightboxAt(idx)}
                          className="group rounded-xl border border-slate-800 bg-slate-900/70 p-2 text-left hover:border-sky-500/50 transition space-y-1.5"
                        >
                          {gf.exists ? (
                            <img
                              src={mediaUrl(gf.url)}
                              alt={gf.filename}
                              className="w-full h-28 object-cover rounded-lg group-hover:opacity-90"
                            />
                          ) : (
                            <div className="flex h-28 items-center justify-center rounded-lg bg-slate-950 text-[11px] text-amber-300">
                              Missing on disk
                            </div>
                          )}
                          <div className="flex items-center justify-between text-[11px]">
                            <span className="font-mono text-sky-400">{gf.timestampHms}</span>
                            <span className="text-slate-400">
                              {(gf.confidence * 100).toFixed(0)}%
                            </span>
                          </div>
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              )}

              {/* TAB 3: Diagnostics & Source */}
              {tab === "diagnostics" && (
                <div className="space-y-4 text-xs">
                  {detail.item.error_message && (
                    <div className="rounded-xl border border-red-500/40 bg-red-500/10 p-3.5 text-red-200 space-y-1">
                      <div className="font-semibold text-red-300">Error Details</div>
                      <div className="font-mono break-words">{detail.item.error_message}</div>
                    </div>
                  )}

                  <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 grid sm:grid-cols-2 gap-3">
                    <div>
                      <span className="text-slate-400">Status:</span>{" "}
                      <strong className="text-white uppercase">{detail.item.status}</strong>
                    </div>
                    <div>
                      <span className="text-slate-400">Stage:</span>{" "}
                      <span className="font-mono text-sky-300">{detail.item.stage || "—"}</span>
                    </div>
                    <div>
                      <span className="text-slate-400">Scenes Detected:</span>{" "}
                      <span className="font-mono">{detail.item.scenes_detected ?? 0}</span>
                    </div>
                    <div>
                      <span className="text-slate-400">Processing Time:</span>{" "}
                      <span className="font-mono">
                        {detail.item.processing_duration_sec
                          ? `${detail.item.processing_duration_sec.toFixed(1)}s`
                          : "—"}
                      </span>
                    </div>
                    <div className="sm:col-span-2 truncate">
                      <span className="text-slate-400">Source Path:</span>{" "}
                      <code className="text-slate-200">{detail.item.source_path || "—"}</code>
                    </div>
                    <div className="sm:col-span-2 truncate">
                      <span className="text-slate-400">Source URL:</span>{" "}
                      <code className="text-slate-200">{detail.item.source_url || "—"}</code>
                    </div>
                  </div>

                  <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-3">
                    <div className="font-semibold text-slate-200">
                      Supply Local Path / URL &amp; Retry
                    </div>
                    <div className="grid sm:grid-cols-2 gap-3">
                      <div>
                        <label className="block text-[11px] text-slate-400 mb-1">
                          Local Video Path (optional)
                        </label>
                        <input
                          value={sourcePathInput}
                          onChange={(e) => setSourcePathInput(e.target.value)}
                          placeholder="D:\Dhruvin Projects\image scrap\data\downloads\ep2.mp4"
                          className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs"
                        />
                      </div>
                      <div>
                        <label className="block text-[11px] text-slate-400 mb-1">
                          Source URL (optional)
                        </label>
                        <input
                          value={sourceUrlInput}
                          onChange={(e) => setSourceUrlInput(e.target.value)}
                          placeholder="https://www.youtube.com/watch?v=..."
                          className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs"
                        />
                      </div>
                    </div>
                    <div className="flex flex-wrap gap-2">
                      <button
                        type="button"
                        disabled={retrying || detail.item.status === "processing"}
                        onClick={() => handleRetryEpisode(true)}
                        className="inline-flex items-center gap-1.5 rounded-lg bg-sky-500 px-3.5 py-2 font-semibold text-slate-950 hover:bg-sky-400 disabled:opacity-50"
                      >
                        <RotateCcw className="h-3.5 w-3.5" />
                        {retrying ? "Queuing..." : "Save Source & Retry Episode"}
                      </button>
                      <button
                        type="button"
                        disabled={retrying || detail.item.status === "processing"}
                        onClick={() => handleRetryEpisode(false)}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-950 px-3.5 py-2 font-medium text-slate-200 hover:bg-slate-800 disabled:opacity-50"
                      >
                        Re-scan Same Source
                      </button>
                    </div>
                  </div>
                </div>
              )}
            </>
          ) : null}
        </aside>
      </div>

      {lightboxIdx !== null && (
        <MediaLightboxModal
          items={lightboxItems}
          index={lightboxIdx}
          onClose={() => setLightboxIdx(null)}
          onChangeIndex={setLightboxIdx}
        />
      )}
    </>
  );
}
