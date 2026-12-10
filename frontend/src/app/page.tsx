"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  CheckCircle2,
  Download,
  Film,
  FolderOpen,
  Link2,
  Loader2,
  Plus,
  Search,
  Sparkles,
  UserPlus,
  X,
} from "lucide-react";
import {
  apiFetch,
  API_BASE,
  Appearance,
  Character,
  DownloadedVideo,
  mediaUrl,
  YouTubeResult,
} from "@/lib/api";
import { useLiveStudio } from "@/components/LiveStudioContext";
import {
  EmptyState,
  PageHeader,
  ProgressIndicator,
  StatusBadge,
} from "@/components/ui";

interface ScanStatus {
  status: string;
  progress: string;
  result?: {
    seconds_matched?: number;
    episode_slug?: string;
  } | null;
  error?: string | null;
}

export default function StudioPage() {
  const router = useRouter();
  const { activeProject, refreshGlobal, pushNotification } = useLiveStudio();

  // Step 1: Character
  const [characters, setCharacters] = useState<Character[]>([]);
  const [selectedSlug, setSelectedSlug] = useState("");
  const [showAddChar, setShowAddChar] = useState(false);
  const [newCharName, setNewCharName] = useState("");
  const [newCharFile, setNewCharFile] = useState<File | null>(null);
  const [enrolling, setEnrolling] = useState(false);

  // Step 2: Source Videos
  const [sourceTab, setSourceTab] = useState<"search" | "url" | "local">("search");
  const [query, setQuery] = useState("Taarak Mehta Ka Ooltah Chashmah Episode 2");
  const [searching, setSearching] = useState(false);
  const [results, setResults] = useState<YouTubeResult[]>([]);
  const [directUrl, setDirectUrl] = useState("");
  const [localFiles, setLocalFiles] = useState<DownloadedVideo[]>([]);
  const [selectedSource, setSelectedSource] = useState<{
    type: "url" | "local";
    label: string;
    url?: string;
    path?: string;
    title?: string;
  } | null>(null);

  // Step 3: Process
  const [saveAllFrames, setSaveAllFrames] = useState(true);
  const [deleteAfterScan, setDeleteAfterScan] = useState(false);
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [downloadedBanner, setDownloadedBanner] = useState<DownloadedVideo | null>(null);
  const [scanStatus, setScanStatus] = useState<ScanStatus | null>(null);
  const [error, setError] = useState("");

  // Results preview
  const [appearances, setAppearances] = useState<Appearance[]>([]);
  const [selectedClips, setSelectedClips] = useState<number[]>([]);
  const [reelTitle, setReelTitle] = useState("Character Best Moments");
  const [reelFormat, setReelFormat] = useState("9:16");
  const [buildingReel, setBuildingReel] = useState(false);

  async function loadCharacters() {
    const list = await apiFetch<Character[]>("/api/characters");
    setCharacters(list);
    if (list.length && !selectedSlug) {
      setSelectedSlug(list[0].slug);
    }
  }

  async function loadLocalFiles() {
    const list = await apiFetch<DownloadedVideo[]>("/api/youtube/downloads");
    setLocalFiles(list);
  }

  async function loadAppearances(slug: string) {
    if (!slug) {
      setAppearances([]);
      return;
    }
    const items = await apiFetch<Appearance[]>(
      `/api/appearances?character=${encodeURIComponent(slug)}`
    );
    setAppearances(items.slice(0, 8));
  }

  useEffect(() => {
    loadCharacters().catch(() => {});
    loadLocalFiles().catch(() => {});
  }, []);

  useEffect(() => {
    if (selectedSlug) {
      setSelectedClips([]);
      loadAppearances(selectedSlug).catch(() => {});
    }
  }, [selectedSlug]);

  const activeChar = characters.find((c) => c.slug === selectedSlug) || null;

  async function handleEnrollCharacter(e: React.FormEvent) {
    e.preventDefault();
    if (!newCharName.trim() || !newCharFile) return;
    setEnrolling(true);
    setError("");
    try {
      const form = new FormData();
      form.append("name", newCharName.trim());
      form.append("image", newCharFile);
      const res = await fetch(`${API_BASE}/api/characters`, {
        method: "POST",
        body: form,
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Failed to enroll character");
      await loadCharacters();
      refreshGlobal();
      setSelectedSlug(data.slug);
      setNewCharName("");
      setNewCharFile(null);
      setShowAddChar(false);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Character enrollment failed");
    } finally {
      setEnrolling(false);
    }
  }

  async function handleSearch(e: React.FormEvent) {
    e.preventDefault();
    if (!query.trim()) return;
    setSearching(true);
    setError("");
    try {
      const params = new URLSearchParams({ q: query.trim(), max_results: "6" });
      const data = await apiFetch<{ results: YouTubeResult[] }>(
        `/api/youtube/search?${params.toString()}`
      );
      setResults(data.results || []);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Search failed");
    } finally {
      setSearching(false);
    }
  }

  async function handleDownload(
    payload: { query?: string; url?: string; title?: string },
    key: string
  ) {
    setBusyKey(key);
    setError("");
    try {
      const res = await apiFetch<DownloadedVideo>("/api/youtube/download", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      setDownloadedBanner(res);
      setSelectedSource({
        type: "local",
        label: res.title || res.filename,
        path: res.file_path,
        title: res.title || res.filename,
      });
      pushNotification({
        level: "success",
        title: "Download Completed",
        message: `${res.filename} (${(res.size_bytes / (1024 * 1024)).toFixed(1)} MB)`,
      });
      await loadLocalFiles();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Download failed");
    } finally {
      setBusyKey(null);
    }
  }

  async function startScan(
    opts: { videoUrl?: string; videoPath?: string; title?: string },
    key: string
  ) {
    if (!selectedSlug) {
      setError("Please select or enroll a character in Step 1 first.");
      return;
    }
    setBusyKey(key);
    setError("");
    setScanStatus({ status: "running", progress: opts.videoUrl ? "downloading..." : "0%" });

    try {
      const form = new FormData();
      form.append("character_slug", selectedSlug);
      form.append("show_name", activeProject);
      if (opts.videoUrl) form.append("video_url", opts.videoUrl);
      if (opts.videoPath) form.append("video_path", opts.videoPath);
      if (opts.title) form.append("episode_title", opts.title);
      form.append("save_all_frames", String(saveAllFrames));
      form.append("delete_after_scan", String(opts.videoUrl ? deleteAfterScan : false));

      const res = await fetch(`${API_BASE}/api/scan`, {
        method: "POST",
        body: form,
      });
      const startData = await res.json();
      if (!res.ok) throw new Error(startData.detail || "Failed to start extraction");

      const jobId: string = startData.job_id;
      const poll = async (): Promise<void> => {
        const st = await apiFetch<ScanStatus>(`/api/scan/${encodeURIComponent(jobId)}`);
        setScanStatus(st);
        if (st.status === "running") {
          await new Promise((r) => setTimeout(r, 1500));
          return poll();
        }
        if (st.status === "failed") {
          throw new Error(st.error || "Extraction failed");
        }
        pushNotification({
          level: "success",
          title: "Extraction Completed",
          message: `Matched ${st.result?.seconds_matched ?? 0}s for ${activeChar?.name || selectedSlug}.`,
        });
        await loadAppearances(selectedSlug);
        await loadLocalFiles();
        refreshGlobal();
      };
      await poll();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Extraction failed");
    } finally {
      setBusyKey(null);
    }
  }

  function toggleClip(id: number) {
    setSelectedClips((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  }

  async function handleBuildReel() {
    if (!selectedClips.length) return;
    setBuildingReel(true);
    setError("");
    try {
      await apiFetch("/api/compilations", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title: reelTitle.trim() || "Character Reel",
          appearance_ids: selectedClips,
          format: reelFormat,
          aspect_mode: "face_crop",
        }),
      });
      router.push("/publishing");
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to build reel");
    } finally {
      setBuildingReel(false);
    }
  }

  const progressPct =
    scanStatus?.progress && scanStatus.progress.endsWith("%")
      ? parseInt(scanStatus.progress, 10) || 0
      : scanStatus?.status === "completed"
        ? 100
        : 15;

  const currentStep = !selectedSlug ? 1 : !selectedSource && results.length === 0 ? 2 : 3;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Studio"
        subtitle="Guided 3-step AI media workspace: select a character, choose a video source, and download or extract clips & screenshots."
        actions={
          <div className="flex items-center gap-2 text-xs">
            <span className="rounded-lg border border-[var(--border)] bg-[var(--surface)] px-2.5 py-1.5 text-[var(--muted)]">
              Step <strong className="text-[var(--primary)]">{currentStep}</strong> of 3
            </span>
            <Link
              href="/episodes"
              className="rounded-lg border border-[var(--border)] bg-[var(--surface)] px-3 py-1.5 font-medium text-[var(--text)] hover:bg-[var(--elevated)] transition"
            >
              Batch Queue &rarr;
            </Link>
          </div>
        }
      />

      {error && (
        <div className="flex items-center justify-between gap-3 rounded-xl border border-[var(--error)]/40 bg-[var(--error)]/10 px-4 py-3 text-xs text-[var(--error)]">
          <span>{error}</span>
          <button type="button" onClick={() => setError("")} aria-label="Dismiss error">
            <X className="h-4 w-4" />
          </button>
        </div>
      )}

      {/* STEP 1 — CHARACTER */}
      <section className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <span className="flex h-6 w-6 items-center justify-center rounded-full bg-[var(--primary)]/15 text-xs font-bold text-[var(--primary)]">
              1
            </span>
            <div>
              <h2 className="text-sm font-semibold text-[var(--text)]">Character</h2>
              <p className="text-[11px] text-[var(--muted)]">
                512-d ArcFace identity profile used for frame-by-frame recognition
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setShowAddChar((v) => !v)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--elevated)] px-3 py-1.5 text-xs font-medium text-[var(--text)] hover:opacity-90 transition"
          >
            {showAddChar ? <X className="h-3.5 w-3.5" /> : <UserPlus className="h-3.5 w-3.5" />}
            {showAddChar ? "Close" : "Add Character"}
          </button>
        </div>

        <div className="grid lg:grid-cols-3 gap-4 items-start">
          <div className="lg:col-span-2 flex flex-wrap gap-2.5">
            {characters.map((c) => {
              const active = c.slug === selectedSlug;
              return (
                <button
                  key={c.id}
                  type="button"
                  onClick={() => setSelectedSlug(c.slug)}
                  className={`flex items-center gap-2.5 rounded-xl border px-3 py-2 text-left transition ${
                    active
                      ? "border-[var(--primary)] bg-[var(--primary)]/12 text-[var(--text)]"
                      : "border-[var(--border)] bg-[var(--bg)]/60 text-[var(--muted)] hover:text-[var(--text)] hover:bg-[var(--elevated)]"
                  }`}
                >
                  {c.reference_url && (
                    <img
                      src={mediaUrl(c.reference_url)}
                      alt={c.name}
                      className="h-9 w-9 rounded-full object-cover ring-1 ring-[var(--border)]"
                    />
                  )}
                  <div>
                    <div className="text-xs font-semibold text-[var(--text)]">{c.name}</div>
                    <div className="text-[11px] text-[var(--muted)]">{c.slug}</div>
                  </div>
                </button>
              );
            })}
            {characters.length === 0 && (
              <div className="text-xs text-[var(--muted)] py-2">
                No characters enrolled yet. Click &ldquo;Add Character&rdquo; to upload a reference portrait.
              </div>
            )}
          </div>

          {activeChar && (
            <div className="rounded-xl border border-[var(--border)] bg-[var(--bg)]/60 p-3 flex items-center gap-3">
              {activeChar.reference_url && (
                <img
                  src={mediaUrl(activeChar.reference_url)}
                  alt={activeChar.name}
                  className="h-12 w-12 rounded-xl object-cover ring-1 ring-[var(--border)]"
                />
              )}
              <div className="min-w-0 flex-1 space-y-0.5 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <span className="truncate font-semibold text-[var(--text)]">
                    {activeChar.name}
                  </span>
                  <StatusBadge status="active" />
                </div>
                <div className="text-[11px] text-[var(--muted)]">
                  SCRFD 10G + ArcFace R50
                </div>
              </div>
            </div>
          )}
        </div>

        {showAddChar && (
          <form
            onSubmit={handleEnrollCharacter}
            className="grid sm:grid-cols-3 gap-3 pt-4 border-t border-[var(--border)] items-end"
          >
            <div>
              <label className="block text-xs text-[var(--muted)] mb-1">Character Name</label>
              <input
                value={newCharName}
                onChange={(e) => setNewCharName(e.target.value)}
                placeholder="e.g. Jethalal"
                required
                className="h-9 w-full rounded-lg border border-[var(--border)] bg-[var(--bg)] px-3 text-xs text-[var(--text)] focus:border-[var(--primary)] focus:outline-none"
              />
            </div>
            <div>
              <label className="block text-xs text-[var(--muted)] mb-1">Reference Portrait</label>
              <input
                type="file"
                accept="image/*"
                onChange={(e) => setNewCharFile(e.target.files?.[0] || null)}
                required
                className="w-full text-xs text-[var(--muted)] file:mr-3 file:rounded-lg file:border-0 file:bg-[var(--elevated)] file:px-3 file:py-1.5 file:text-xs file:font-medium file:text-[var(--text)]"
              />
            </div>
            <button
              type="submit"
              disabled={enrolling}
              className="inline-flex h-9 items-center justify-center gap-1.5 rounded-lg bg-[var(--primary)] px-4 text-xs font-semibold text-white hover:opacity-90 disabled:opacity-50"
            >
              {enrolling ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Plus className="h-3.5 w-3.5" />}
              {enrolling ? "Enrolling..." : "Enroll Character"}
            </button>
          </form>
        )}
      </section>

      {/* STEP 2 — SOURCE VIDEOS */}
      <section className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <span className="flex h-6 w-6 items-center justify-center rounded-full bg-[var(--secondary)]/15 text-xs font-bold text-[var(--secondary)]">
              2
            </span>
            <div>
              <h2 className="text-sm font-semibold text-[var(--text)]">Source Videos</h2>
              <p className="text-[11px] text-[var(--muted)]">
                Search YouTube, paste a direct URL, or pick an already-downloaded MP4
              </p>
            </div>
          </div>

          <div className="flex rounded-lg border border-[var(--border)] bg-[var(--bg)] p-1 text-xs">
            {[
              { key: "search", label: "Search YouTube", icon: Search },
              { key: "url", label: "Paste URL", icon: Link2 },
              { key: "local", label: `Downloaded MP4s (${localFiles.length})`, icon: FolderOpen },
            ].map((t) => {
              const Icon = t.icon;
              const active = sourceTab === t.key;
              return (
                <button
                  key={t.key}
                  type="button"
                  onClick={() => {
                    setSourceTab(t.key as "search" | "url" | "local");
                    if (t.key === "local") loadLocalFiles().catch(() => {});
                  }}
                  className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 font-medium transition ${
                    active
                      ? "bg-[var(--primary)] text-white"
                      : "text-[var(--muted)] hover:text-[var(--text)]"
                  }`}
                >
                  <Icon className="h-3.5 w-3.5" />
                  {t.label}
                </button>
              );
            })}
          </div>
        </div>

        {sourceTab === "search" && (
          <div className="space-y-4">
            <form onSubmit={handleSearch} className="flex flex-wrap gap-2.5">
              <input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search YouTube by show name or episode..."
                className="h-10 flex-1 min-w-[240px] rounded-lg border border-[var(--border)] bg-[var(--bg)] px-3.5 text-sm text-[var(--text)] focus:border-[var(--primary)] focus:outline-none"
              />
              <button
                type="submit"
                disabled={searching || !query.trim()}
                className="inline-flex h-10 items-center gap-2 rounded-lg bg-[var(--primary)] px-4 text-xs font-semibold text-white hover:opacity-90 disabled:opacity-50"
              >
                {searching ? <Loader2 className="h-4 w-4 animate-spin" /> : <Search className="h-4 w-4" />}
                {searching ? "Searching..." : "Search"}
              </button>
              <button
                type="button"
                disabled={busyKey !== null || !query.trim()}
                onClick={() => handleDownload({ query: query.trim() }, "dl:top")}
                className="inline-flex h-10 items-center gap-2 rounded-lg border border-[var(--success)]/40 bg-[var(--success)]/12 px-4 text-xs font-semibold text-[var(--success)] hover:bg-[var(--success)]/20 disabled:opacity-50"
              >
                {busyKey === "dl:top" ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <Download className="h-4 w-4" />
                )}
                Download Top Match
              </button>
            </form>

            {results.length > 0 && (
              <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-4">
                {results.map((item) => {
                  const isSelected = selectedSource?.url === item.url;
                  return (
                    <div
                      key={item.id}
                      onClick={() =>
                        setSelectedSource({
                          type: "url",
                          label: item.title,
                          url: item.url,
                          title: item.title,
                        })
                      }
                      className={`cursor-pointer rounded-xl border overflow-hidden flex flex-col justify-between transition ${
                        isSelected
                          ? "border-[var(--primary)] bg-[var(--primary)]/8"
                          : "border-[var(--border)] bg-[var(--bg)]/60 hover:border-[var(--muted)]"
                      }`}
                    >
                      <div>
                        <div className="relative aspect-video bg-black">
                          {item.thumbnail && (
                            <img
                              src={item.thumbnail}
                              alt={item.title}
                              loading="lazy"
                              className="h-full w-full object-cover"
                            />
                          )}
                          <span className="absolute bottom-2 right-2 rounded bg-black/80 px-1.5 py-0.5 text-[11px] font-mono text-white">
                            {item.duration_text}
                          </span>
                        </div>
                        <div className="p-3 space-y-1">
                          <div className="text-xs font-semibold line-clamp-2 text-[var(--text)]">
                            {item.title}
                          </div>
                          <div className="text-[11px] text-[var(--muted)] truncate">
                            {item.channel}
                          </div>
                        </div>
                      </div>
                      <div
                        className="px-3 pb-3 flex gap-2"
                        onClick={(e) => e.stopPropagation()}
                      >
                        <button
                          type="button"
                          disabled={busyKey !== null}
                          onClick={() =>
                            handleDownload({ url: item.url, title: item.title }, `dl:${item.id}`)
                          }
                          className="flex-1 inline-flex h-8 items-center justify-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--elevated)] text-[11px] font-medium text-[var(--text)] hover:opacity-90 disabled:opacity-50"
                        >
                          <Download className="h-3 w-3" />
                          {busyKey === `dl:${item.id}` ? "Saving..." : "Download MP4"}
                        </button>
                        <button
                          type="button"
                          disabled={busyKey !== null || !selectedSlug}
                          onClick={() =>
                            startScan({ videoUrl: item.url, title: item.title }, `scan:${item.id}`)
                          }
                          className="flex-1 inline-flex h-8 items-center justify-center gap-1 rounded-lg bg-[var(--primary)] text-[11px] font-semibold text-white hover:opacity-90 disabled:opacity-50"
                        >
                          <Sparkles className="h-3 w-3" />
                          {busyKey === `scan:${item.id}` ? "Scanning..." : "Extract"}
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        )}

        {sourceTab === "url" && (
          <div className="flex flex-wrap gap-2.5">
            <input
              value={directUrl}
              onChange={(e) => {
                setDirectUrl(e.target.value);
                if (e.target.value.trim()) {
                  setSelectedSource({
                    type: "url",
                    label: e.target.value.trim(),
                    url: e.target.value.trim(),
                  });
                }
              }}
              placeholder="Paste YouTube watch URL or direct .mp4 URL..."
              className="h-10 flex-1 min-w-[260px] rounded-lg border border-[var(--border)] bg-[var(--bg)] px-3.5 text-sm text-[var(--text)] focus:border-[var(--primary)] focus:outline-none"
            />
          </div>
        )}

        {sourceTab === "local" && (
          <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-3">
            {localFiles.length === 0 ? (
              <div className="sm:col-span-2 lg:col-span-3">
                <EmptyState
                  icon={<FolderOpen className="h-5 w-5" />}
                  title="No Downloaded MP4s Yet"
                  description="Search YouTube above and click Download MP4 to store local episodes."
                />
              </div>
            ) : (
              localFiles.map((f) => {
                const isSelected = selectedSource?.path === f.file_path;
                return (
                  <div
                    key={f.filename}
                    onClick={() =>
                      setSelectedSource({
                        type: "local",
                        label: f.filename,
                        path: f.file_path,
                        title: f.filename,
                      })
                    }
                    className={`cursor-pointer rounded-xl border p-3 flex items-center justify-between gap-3 transition ${
                      isSelected
                        ? "border-[var(--primary)] bg-[var(--primary)]/10"
                        : "border-[var(--border)] bg-[var(--bg)]/60 hover:bg-[var(--elevated)]"
                    }`}
                  >
                    <div className="min-w-0">
                      <div className="truncate text-xs font-semibold text-[var(--text)]">
                        {f.filename}
                      </div>
                      <div className="text-[11px] font-mono text-[var(--muted)]">
                        {(f.size_bytes / (1024 * 1024)).toFixed(1)} MB
                      </div>
                    </div>
                    <a
                      href={mediaUrl(f.download_url)}
                      target="_blank"
                      rel="noreferrer"
                      onClick={(e) => e.stopPropagation()}
                      className="rounded-lg border border-[var(--border)] bg-[var(--elevated)] px-2.5 py-1 text-[11px] font-medium text-[var(--text)]"
                    >
                      Play
                    </a>
                  </div>
                );
              })
            )}
          </div>
        )}
      </section>

      {/* STEP 3 — PROCESS */}
      <section className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <span className="flex h-6 w-6 items-center justify-center rounded-full bg-[var(--success)]/15 text-xs font-bold text-[var(--success)]">
              3
            </span>
            <div>
              <h2 className="text-sm font-semibold text-[var(--text)]">Process</h2>
              <p className="text-[11px] text-[var(--muted)]">
                {selectedSource
                  ? `Selected source: ${selectedSource.label}`
                  : "Select a video source above or use the current search query"}
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <button
              type="button"
              disabled={busyKey !== null || (!selectedSource?.url && !query.trim())}
              onClick={() =>
                handleDownload(
                  selectedSource?.url
                    ? { url: selectedSource.url, title: selectedSource.title }
                    : { query: query.trim() },
                  "step3:dl"
                )
              }
              className="inline-flex h-9 items-center gap-2 rounded-lg border border-[var(--border)] bg-[var(--elevated)] px-4 text-xs font-semibold text-[var(--text)] hover:opacity-90 disabled:opacity-50"
            >
              <Download className="h-3.5 w-3.5" />
              {busyKey === "step3:dl" ? "Downloading..." : "Download MP4"}
            </button>

            <button
              type="button"
              disabled={busyKey !== null || !selectedSlug || (!selectedSource && !directUrl.trim())}
              onClick={() => {
                if (selectedSource?.path) {
                  startScan({ videoPath: selectedSource.path, title: selectedSource.title }, "step3:scan");
                } else {
                  startScan(
                    {
                      videoUrl: selectedSource?.url || directUrl.trim(),
                      title: selectedSource?.title,
                    },
                    "step3:scan"
                  );
                }
              }}
              className="inline-flex h-9 items-center gap-2 rounded-lg bg-[var(--primary)] px-4 text-xs font-semibold text-white hover:opacity-90 disabled:opacity-50"
            >
              <Sparkles className="h-3.5 w-3.5" />
              {busyKey === "step3:scan" ? "Processing..." : "Extract Clips & Screenshots"}
            </button>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-5 text-xs text-[var(--muted)]">
          <label className="inline-flex items-center gap-2 cursor-pointer text-[var(--text)]">
            <input
              type="checkbox"
              checked={saveAllFrames}
              onChange={(e) => setSaveAllFrames(e.target.checked)}
            />
            Full Coverage (scan &amp; save every matched frame screenshot)
          </label>
          <label className="inline-flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={deleteAfterScan}
              onChange={(e) => setDeleteAfterScan(e.target.checked)}
            />
            Delete temporary source video after extraction
          </label>
        </div>

        {downloadedBanner && (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[var(--success)]/40 bg-[var(--success)]/10 p-3.5 text-xs">
            <div className="flex items-center gap-2.5">
              <CheckCircle2 className="h-4 w-4 text-[var(--success)] shrink-0" />
              <div>
                <div className="font-semibold text-[var(--text)]">
                  Downloaded: {downloadedBanner.title || downloadedBanner.filename}
                </div>
                <div className="text-[var(--muted)]">
                  <code>{downloadedBanner.file_path}</code> (
                  {(downloadedBanner.size_bytes / (1024 * 1024)).toFixed(1)} MB)
                </div>
              </div>
            </div>
            <a
              href={mediaUrl(downloadedBanner.download_url)}
              target="_blank"
              rel="noreferrer"
              download={downloadedBanner.filename}
              className="rounded-lg bg-[var(--success)] px-3 py-1.5 font-semibold text-slate-950"
            >
              Open / Save MP4
            </a>
          </div>
        )}

        {scanStatus && (
          <div className="rounded-xl border border-[var(--primary)]/35 bg-[var(--primary)]/10 p-3.5 space-y-2">
            <ProgressIndicator
              value={progressPct}
              label={`Extraction: ${scanStatus.status.toUpperCase()} (${scanStatus.progress})`}
              tone={scanStatus.status === "completed" ? "success" : "primary"}
            />
            {scanStatus.status === "completed" && scanStatus.result && (
              <div className="text-xs font-medium text-[var(--success)]">
                Matched {scanStatus.result.seconds_matched ?? 0}s of character appearances.
              </div>
            )}
          </div>
        )}
      </section>

      {/* RECENT EXTRACTED CLIPS & QUICK REEL */}
      <section className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-[var(--text)]">
            Latest Extracted Media {activeChar ? `— ${activeChar.name}` : ""}
          </h2>
          <Link
            href="/videos"
            className="inline-flex items-center gap-1 text-xs font-medium text-[var(--primary)] hover:underline"
          >
            <Film className="h-3.5 w-3.5" />
            Open Media Library &rarr;
          </Link>
        </div>

        {selectedClips.length > 0 && (
          <div className="flex flex-wrap items-center gap-3 rounded-xl border border-[var(--success)]/40 bg-[var(--success)]/10 p-3">
            <span className="text-xs font-semibold text-[var(--success)]">
              {selectedClips.length} clip(s) selected
            </span>
            <input
              value={reelTitle}
              onChange={(e) => setReelTitle(e.target.value)}
              className="h-8 rounded-lg border border-[var(--border)] bg-[var(--bg)] px-2.5 text-xs"
            />
            <select
              value={reelFormat}
              onChange={(e) => setReelFormat(e.target.value)}
              className="h-8 rounded-lg border border-[var(--border)] bg-[var(--bg)] px-2.5 text-xs"
            >
              <option value="9:16">9:16 Reel</option>
              <option value="16:9">16:9 Compilation</option>
            </select>
            <button
              type="button"
              disabled={buildingReel}
              onClick={handleBuildReel}
              className="h-8 rounded-lg bg-[var(--success)] px-3.5 text-xs font-semibold text-slate-950 disabled:opacity-50"
            >
              {buildingReel ? "Building..." : "Build Reel & Publish"}
            </button>
          </div>
        )}

        {appearances.length === 0 ? (
          <EmptyState
            icon={<Film className="h-5 w-5" />}
            title="No Clips Extracted Yet"
            description="Select a source video and run Extract Clips & Screenshots above."
          />
        ) : (
          <div className="grid sm:grid-cols-2 md:grid-cols-4 gap-3.5">
            {appearances.map((a) => {
              const checked = selectedClips.includes(a.id);
              return (
                <div
                  key={a.id}
                  onClick={() => toggleClip(a.id)}
                  className={`cursor-pointer rounded-xl border p-2.5 transition space-y-2 ${
                    checked
                      ? "border-[var(--success)] bg-[var(--success)]/10"
                      : "border-[var(--border)] bg-[var(--bg)]/60 hover:border-[var(--muted)]"
                  }`}
                >
                  {a.frame_url && (
                    <img
                      src={mediaUrl(a.frame_url)}
                      alt={a.timestamp_hms}
                      loading="lazy"
                      className="w-full h-28 object-cover rounded-lg"
                    />
                  )}
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-mono font-semibold text-[var(--primary)]">
                      Ep {Number(a.episode_number) || a.episode_number} &bull; {a.timestamp_hms}
                    </span>
                    <span className="font-mono text-[11px] text-[var(--muted)]">
                      {(a.confidence * 100).toFixed(0)}%
                    </span>
                  </div>
                  <div className="truncate text-[11px] text-[var(--muted)]">
                    {a.episode_title}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}
