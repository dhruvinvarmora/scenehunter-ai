"use client";

import { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import {
  ChevronLeft,
  ChevronRight,
  Download,
  Eye,
  Film,
  Grid,
  HardDrive,
  Image as ImageIcon,
  LayoutGrid,
  List,
  Play,
  Sparkles,
  X,
} from "lucide-react";
import {
  apiFetch,
  Appearance,
  Character,
  DownloadedVideo,
  mediaUrl,
} from "@/lib/api";
import { EmptyState, FilterBar, PageHeader, StatusBadge } from "@/components/ui";
import { LightboxItem, MediaLightboxModal } from "@/components/processing/MediaLightboxModal";

const PAGE_SIZE = 36;

export default function MediaLibraryPage() {
  const router = useRouter();
  const [viewTab, setViewTab] = useState<"clips" | "images" | "downloads">("clips");
  const [layoutMode, setLayoutMode] = useState<"comfortable" | "compact" | "list">("comfortable");
  const [characters, setCharacters] = useState<Character[]>([]);
  const [charSlug, setCharSlug] = useState("");
  const [episodeSlug, setEpisodeSlug] = useState("");
  const [showFilter, setShowFilter] = useState("");
  const [query, setQuery] = useState("");
  const [sortBy, setSortBy] = useState<"ep_asc" | "ep_desc" | "conf_desc">("ep_asc");
  const [page, setPage] = useState(1);

  const [items, setItems] = useState<Appearance[]>([]);
  const [allEpisodes, setAllEpisodes] = useState<Array<{ slug: string; label: string; show: string }>>([]);
  const [downloads, setDownloads] = useState<DownloadedVideo[]>([]);

  // Selection & Reel Builder
  const [selected, setSelected] = useState<number[]>([]);
  const [title, setTitle] = useState("Character Best Moments Reel");
  const [format, setFormat] = useState("9:16");
  const [aspectMode, setAspectMode] = useState("face_crop");
  const [buildMsg, setBuildMsg] = useState("");

  // Preview Modals (never preload all original videos in grid!)
  const [activeClipPreview, setActiveClipPreview] = useState<Appearance | null>(null);
  const [activeDownloadPreview, setActiveDownloadPreview] = useState<DownloadedVideo | null>(null);
  const [lightboxIdx, setLightboxIdx] = useState<number | null>(null);

  async function loadClips(epOverride?: string, charOverride?: string) {
    const params = new URLSearchParams();
    const cs = charOverride !== undefined ? charOverride : charSlug;
    const ep = epOverride !== undefined ? epOverride : episodeSlug;
    if (cs) params.set("character", cs);
    if (ep) params.set("episode", ep);
    if (query) params.set("q", query);
    const data = await apiFetch<Appearance[]>(`/api/appearances?${params.toString()}`);
    setItems(data);
    setPage(1);

    if (!ep && !cs && !query) {
      const epMap = new Map<string, { label: string; show: string }>();
      for (const a of data) {
        if (!epMap.has(a.episode_slug)) {
          const epNum = Number(a.episode_number);
          const epPrefix = epNum > 0 ? `Ep ${epNum}` : "Episode";
          epMap.set(a.episode_slug, {
            label: `${epPrefix} — ${a.episode_title}`,
            show: a.show_name,
          });
        }
      }
      setAllEpisodes(
        Array.from(epMap.entries())
          .map(([slug, v]) => ({ slug, label: v.label, show: v.show }))
          .sort((a, b) => a.label.localeCompare(b.label, undefined, { numeric: true }))
      );
    }
  }

  useEffect(() => {
    const urlParams = new URLSearchParams(window.location.search);
    const epParam = urlParams.get("episode") || "";
    const tabParam = urlParams.get("tab");
    if (epParam) setEpisodeSlug(epParam);
    if (tabParam === "images" || tabParam === "downloads") setViewTab(tabParam);

    apiFetch<Character[]>("/api/characters").then(setCharacters).catch(() => {});
    apiFetch<DownloadedVideo[]>("/api/youtube/downloads").then(setDownloads).catch(() => {});
    loadClips(epParam).catch(() => {});
  }, []);

  const shows = useMemo(
    () => Array.from(new Set(allEpisodes.map((e) => e.show))).sort(),
    [allEpisodes]
  );

  const filteredItems = useMemo(() => {
    const list = items.filter((a) => {
      if (showFilter && a.show_name !== showFilter) return false;
      return true;
    });
    return [...list].sort((a, b) => {
      if (sortBy === "conf_desc") return b.confidence - a.confidence;
      if (sortBy === "ep_desc") {
        return Number(b.episode_number) - Number(a.episode_number) || b.second_offset - a.second_offset;
      }
      return Number(a.episode_number) - Number(b.episode_number) || a.second_offset - b.second_offset;
    });
  }, [items, showFilter, sortBy]);

  const totalPages = Math.max(1, Math.ceil(filteredItems.length / PAGE_SIZE));
  const pagedItems = useMemo(
    () => filteredItems.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE),
    [filteredItems, page]
  );

  const lightboxItems: LightboxItem[] = useMemo(
    () =>
      pagedItems.map((a) => ({
        url: a.frame_url,
        filename: `${a.character_slug}_${a.timestamp_hms}.jpg`,
        timestampHms: a.timestamp_hms,
        confidence: a.confidence,
      })),
    [pagedItems]
  );

  function toggle(id: number) {
    setSelected((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  }

  async function buildReel() {
    if (!selected.length) return;
    setBuildMsg("Rendering compilation...");
    try {
      await apiFetch("/api/compilations", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title,
          appearance_ids: selected,
          format,
          aspect_mode: aspectMode,
        }),
      });
      router.push("/publishing");
    } catch (err: unknown) {
      setBuildMsg(err instanceof Error ? err.message : "Failed");
    }
  }

  const gridClass =
    layoutMode === "compact"
      ? "grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6 gap-3"
      : "grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4";

  return (
    <div className="space-y-5">
      <PageHeader
        title="Media Library"
        subtitle="Browse extracted 1-second clips, high-resolution screenshots, and downloaded source MP4s."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <div className="flex rounded-xl border border-[var(--border)] bg-[var(--surface)] p-1 text-xs">
              {[
                { key: "clips", label: `Clips (${filteredItems.length})`, icon: Film },
                { key: "images", label: `Screenshots (${filteredItems.length})`, icon: ImageIcon },
                { key: "downloads", label: `Downloaded MP4s (${downloads.length})`, icon: HardDrive },
              ].map((t) => {
                const Icon = t.icon;
                return (
                  <button
                    key={t.key}
                    type="button"
                    onClick={() => setViewTab(t.key as "clips" | "images" | "downloads")}
                    className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-medium transition ${
                      viewTab === t.key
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

            {viewTab !== "downloads" && (
              <div className="flex rounded-lg border border-[var(--border)] bg-[var(--surface)] p-0.5">
                <button
                  type="button"
                  onClick={() => setLayoutMode("comfortable")}
                  className={`rounded p-1.5 ${
                    layoutMode === "comfortable" ? "bg-[var(--primary)] text-white" : "text-[var(--muted)]"
                  }`}
                  title="Comfortable grid"
                >
                  <LayoutGrid className="h-3.5 w-3.5" />
                </button>
                <button
                  type="button"
                  onClick={() => setLayoutMode("compact")}
                  className={`rounded p-1.5 ${
                    layoutMode === "compact" ? "bg-[var(--primary)] text-white" : "text-[var(--muted)]"
                  }`}
                  title="Compact grid"
                >
                  <Grid className="h-3.5 w-3.5" />
                </button>
                <button
                  type="button"
                  onClick={() => setLayoutMode("list")}
                  className={`rounded p-1.5 ${
                    layoutMode === "list" ? "bg-[var(--primary)] text-white" : "text-[var(--muted)]"
                  }`}
                  title="List view"
                >
                  <List className="h-3.5 w-3.5" />
                </button>
              </div>
            )}
          </div>
        }
      />

      {viewTab !== "downloads" && (
        <FilterBar
          search={query}
          onSearchChange={setQuery}
          searchPlaceholder="Filter by episode, scene, timestamp..."
        >
          <select
            value={charSlug}
            onChange={(e) => {
              setCharSlug(e.target.value);
              loadClips(episodeSlug, e.target.value).catch(() => {});
            }}
            className="h-9 rounded-lg border border-[var(--border)] bg-[var(--bg)] px-2.5 text-xs"
          >
            <option value="">All Characters</option>
            {characters.map((c) => (
              <option key={c.id} value={c.slug}>{c.name}</option>
            ))}
          </select>

          <select
            value={episodeSlug}
            onChange={(e) => {
              setEpisodeSlug(e.target.value);
              loadClips(e.target.value).catch(() => {});
            }}
            className="h-9 max-w-[220px] rounded-lg border border-[var(--border)] bg-[var(--bg)] px-2.5 text-xs"
          >
            <option value="">All Episodes</option>
            {allEpisodes.map((ep) => (
              <option key={ep.slug} value={ep.slug}>{ep.label}</option>
            ))}
          </select>

          {shows.length > 1 && (
            <select
              value={showFilter}
              onChange={(e) => setShowFilter(e.target.value)}
              className="h-9 rounded-lg border border-[var(--border)] bg-[var(--bg)] px-2.5 text-xs"
            >
              <option value="">All Shows</option>
              {shows.map((s) => (
                <option key={s} value={s}>{s}</option>
              ))}
            </select>
          )}

          <select
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value as "ep_asc" | "ep_desc" | "conf_desc")}
            className="h-9 rounded-lg border border-[var(--border)] bg-[var(--bg)] px-2.5 text-xs"
          >
            <option value="ep_asc">Episode ↑</option>
            <option value="ep_desc">Episode ↓</option>
            <option value="conf_desc">Confidence ↓</option>
          </select>

          <button
            type="button"
            onClick={() => loadClips()}
            className="h-9 rounded-lg bg-[var(--primary)] px-3.5 text-xs font-semibold text-white"
          >
            Apply
          </button>
        </FilterBar>
      )}

      {selected.length > 0 && (
        <div className="flex flex-wrap items-center gap-3 rounded-xl border border-[var(--success)]/40 bg-[var(--success)]/10 p-3.5">
          <span className="text-xs font-semibold text-[var(--success)]">
            {selected.length} clip(s) selected
          </span>
          <input
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            className="h-8 rounded-lg border border-[var(--border)] bg-[var(--bg)] px-2.5 text-xs"
          />
          <select
            value={format}
            onChange={(e) => setFormat(e.target.value)}
            className="h-8 rounded-lg border border-[var(--border)] bg-[var(--bg)] px-2.5 text-xs"
          >
            <option value="9:16">9:16 Reel</option>
            <option value="16:9">16:9 Compilation</option>
          </select>
          <select
            value={aspectMode}
            onChange={(e) => setAspectMode(e.target.value)}
            className="h-8 rounded-lg border border-[var(--border)] bg-[var(--bg)] px-2.5 text-xs"
          >
            <option value="face_crop">Face Crop</option>
            <option value="blur_pad">Blur Pad</option>
          </select>
          <button
            type="button"
            onClick={buildReel}
            className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-[var(--success)] px-3.5 text-xs font-semibold text-slate-950"
          >
            <Sparkles className="h-3.5 w-3.5" />
            Build &amp; Send to Publishing
          </button>
          <button
            type="button"
            onClick={() => setSelected([])}
            className="text-xs text-[var(--muted)] hover:text-[var(--text)]"
          >
            Clear
          </button>
          {buildMsg && <span className="text-xs text-[var(--primary)]">{buildMsg}</span>}
        </div>
      )}

      {viewTab === "downloads" ? (
        downloads.length === 0 ? (
          <EmptyState
            icon={<HardDrive className="h-5 w-5" />}
            title="No Downloaded MP4s"
            description="Download videos from Studio to see them here."
          />
        ) : (
          <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-4">
            {downloads.map((d) => (
              <div
                key={d.filename}
                className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-4 space-y-3"
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="truncate text-sm font-semibold text-[var(--text)]">
                      {d.filename}
                    </div>
                    <div className="text-xs font-mono text-[var(--muted)] mt-0.5">
                      {(d.size_bytes / (1024 * 1024)).toFixed(1)} MB
                    </div>
                  </div>
                  <StatusBadge status="completed" />
                </div>
                <div className="truncate text-[11px] text-[var(--muted)]">
                  <code>{d.file_path}</code>
                </div>
                <div className="flex gap-2">
                  <button
                    type="button"
                    onClick={() => setActiveDownloadPreview(d)}
                    className="flex-1 inline-flex h-8 items-center justify-center gap-1.5 rounded-lg bg-[var(--primary)] text-xs font-semibold text-white"
                  >
                    <Play className="h-3.5 w-3.5" />
                    Preview MP4
                  </button>
                  <a
                    href={mediaUrl(d.download_url)}
                    download={d.filename}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex h-8 items-center justify-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--elevated)] px-3 text-xs font-medium text-[var(--text)]"
                  >
                    <Download className="h-3.5 w-3.5" />
                    Save
                  </a>
                </div>
              </div>
            ))}
          </div>
        )
      ) : pagedItems.length === 0 ? (
        <EmptyState
          icon={<Film className="h-5 w-5" />}
          title="No Media Matches Current Filters"
          description="Try clearing the episode or character filter."
        />
      ) : layoutMode === "list" ? (
        <div className="rounded-xl border border-[var(--border)] bg-[var(--surface)] overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-[var(--border)] text-[var(--muted)]">
              <tr>
                <th className="p-3">Preview</th>
                <th className="p-3">Episode</th>
                <th className="p-3">Timestamp</th>
                <th className="p-3">Character</th>
                <th className="p-3">Scene / Conf</th>
                <th className="p-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border)]">
              {pagedItems.map((a, idx) => {
                const isSel = selected.includes(a.id);
                return (
                  <tr key={a.id} className="hover:bg-[var(--elevated)]/60">
                    <td className="p-2.5">
                      <img
                        src={mediaUrl(a.frame_url)}
                        alt={a.timestamp_hms}
                        loading="lazy"
                        className="h-12 w-20 rounded object-cover"
                      />
                    </td>
                    <td className="p-2.5 font-medium text-[var(--text)]">
                      Ep {Number(a.episode_number) || a.episode_number} — {a.episode_title}
                    </td>
                    <td className="p-2.5 font-mono text-[var(--primary)]">{a.timestamp_hms}</td>
                    <td className="p-2.5 text-[var(--muted)]">{a.character_name}</td>
                    <td className="p-2.5 font-mono text-[var(--muted)]">
                      {a.scene_id} &bull; {(a.confidence * 100).toFixed(1)}%
                    </td>
                    <td className="p-2.5 text-right space-x-2">
                      <button
                        type="button"
                        onClick={() =>
                          viewTab === "clips" ? setActiveClipPreview(a) : setLightboxIdx(idx)
                        }
                        className="rounded-md border border-[var(--border)] px-2.5 py-1 text-[var(--text)]"
                      >
                        Preview
                      </button>
                      <button
                        type="button"
                        onClick={() => toggle(a.id)}
                        className={`rounded-md px-2.5 py-1 font-semibold ${
                          isSel
                            ? "bg-[var(--success)] text-slate-950"
                            : "bg-[var(--elevated)] text-[var(--text)]"
                        }`}
                      >
                        {isSel ? "Selected" : "Select"}
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : (
        <div className={gridClass}>
          {pagedItems.map((a, idx) => {
            const isSel = selected.includes(a.id);
            return (
              <div
                key={a.id}
                className={`rounded-xl border p-2.5 space-y-2 transition ${
                  isSel
                    ? "border-[var(--success)] bg-[var(--success)]/10"
                    : "border-[var(--border)] bg-[var(--surface)]"
                }`}
              >
                <div
                  className="group relative aspect-video overflow-hidden rounded-lg bg-black cursor-pointer"
                  onClick={() =>
                    viewTab === "clips" ? setActiveClipPreview(a) : setLightboxIdx(idx)
                  }
                >
                  <img
                    src={mediaUrl(a.frame_url)}
                    alt={`${a.character_name} ${a.timestamp_hms}`}
                    loading="lazy"
                    className="h-full w-full object-cover transition group-hover:scale-105"
                  />
                  <div className="absolute inset-0 flex items-center justify-center bg-black/30 opacity-0 group-hover:opacity-100 transition">
                    <span className="flex h-9 w-9 items-center justify-center rounded-full bg-black/75 text-white">
                      {viewTab === "clips" ? (
                        <Play className="h-4 w-4 fill-current" />
                      ) : (
                        <Eye className="h-4 w-4" />
                      )}
                    </span>
                  </div>
                  <span className="absolute top-1.5 left-1.5 rounded bg-black/80 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-white">
                    Ep {Number(a.episode_number) || a.episode_number}
                  </span>
                  <span className="absolute bottom-1.5 right-1.5 rounded bg-black/80 px-1.5 py-0.5 font-mono text-[10px] text-white">
                    {a.timestamp_hms}
                  </span>
                </div>

                <div className="space-y-0.5 text-xs">
                  <div className="truncate font-semibold text-[var(--text)]" title={a.episode_title}>
                    {a.episode_title}
                  </div>
                  <div className="flex items-center justify-between text-[11px] text-[var(--muted)]">
                    <span className="truncate">{a.character_name}</span>
                    <span className="font-mono">{(a.confidence * 100).toFixed(0)}%</span>
                  </div>
                </div>

                <button
                  type="button"
                  onClick={() => toggle(a.id)}
                  className={`w-full rounded-lg py-1.5 text-[11px] font-semibold transition ${
                    isSel
                      ? "bg-[var(--success)] text-slate-950"
                      : "bg-[var(--elevated)] text-[var(--text)] hover:opacity-90"
                  }`}
                >
                  {isSel ? "Selected" : "Select Clip"}
                </button>
              </div>
            );
          })}
        </div>
      )}

      {/* Pagination */}
      {viewTab !== "downloads" && totalPages > 1 && (
        <div className="flex items-center justify-between border-t border-[var(--border)] pt-4 text-xs">
          <span className="text-[var(--muted)]">
            Page {page} of {totalPages} ({filteredItems.length} total items)
          </span>
          <div className="flex gap-2">
            <button
              type="button"
              disabled={page <= 1}
              onClick={() => setPage((p) => p - 1)}
              className="inline-flex h-8 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--surface)] px-3 disabled:opacity-40"
            >
              <ChevronLeft className="h-3.5 w-3.5" />
              Prev
            </button>
            <button
              type="button"
              disabled={page >= totalPages}
              onClick={() => setPage((p) => p + 1)}
              className="inline-flex h-8 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--surface)] px-3 disabled:opacity-40"
            >
              Next
              <ChevronRight className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      )}

      {/* Clip Video Preview Modal */}
      {activeClipPreview && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 backdrop-blur-xs p-4"
          onClick={() => setActiveClipPreview(null)}
        >
          <div
            className="w-full max-w-2xl rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-4 space-y-3"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between text-xs">
              <div>
                <div className="font-semibold text-[var(--text)]">
                  Ep {Number(activeClipPreview.episode_number) || activeClipPreview.episode_number} &bull;{" "}
                  {activeClipPreview.timestamp_hms}
                </div>
                <div className="text-[var(--muted)]">{activeClipPreview.episode_title}</div>
              </div>
              <button
                type="button"
                onClick={() => setActiveClipPreview(null)}
                className="rounded-lg p-1 text-[var(--muted)] hover:text-[var(--text)]"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <video
              src={mediaUrl(activeClipPreview.clip_url)}
              poster={mediaUrl(activeClipPreview.frame_url)}
              controls
              autoPlay
              className="w-full max-h-[65vh] rounded-xl bg-black"
            />
            <div className="flex items-center justify-between text-xs text-[var(--muted)]">
              <span>
                {activeClipPreview.character_name} &bull; {activeClipPreview.scene_id} &bull;{" "}
                {(activeClipPreview.confidence * 100).toFixed(1)}%
              </span>
              <a
                href={mediaUrl(activeClipPreview.clip_url)}
                download={`clip_${activeClipPreview.timestamp_hms}.mp4`}
                className="inline-flex items-center gap-1 rounded-lg bg-[var(--primary)] px-3 py-1.5 font-semibold text-white"
              >
                <Download className="h-3.5 w-3.5" />
                Download 1s Clip
              </a>
            </div>
          </div>
        </div>
      )}

      {/* Downloaded MP4 Preview Modal */}
      {activeDownloadPreview && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 backdrop-blur-xs p-4"
          onClick={() => setActiveDownloadPreview(null)}
        >
          <div
            className="w-full max-w-3xl rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-4 space-y-3"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between text-xs">
              <div className="font-semibold text-[var(--text)] truncate">
                {activeDownloadPreview.filename}
              </div>
              <button
                type="button"
                onClick={() => setActiveDownloadPreview(null)}
                className="rounded-lg p-1 text-[var(--muted)] hover:text-[var(--text)]"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <video
              src={mediaUrl(activeDownloadPreview.download_url)}
              controls
              autoPlay
              className="w-full max-h-[65vh] rounded-xl bg-black"
            />
          </div>
        </div>
      )}

      {lightboxIdx !== null && (
        <MediaLightboxModal
          items={lightboxItems}
          index={lightboxIdx}
          onClose={() => setLightboxIdx(null)}
          onChangeIndex={setLightboxIdx}
        />
      )}
    </div>
  );
}
