"use client";

import { useState } from "react";
import Link from "next/link";
import { apiFetch, mediaUrl, YouTubeResult } from "@/lib/api";

interface DownloadedVideo {
  id: string;
  title: string;
  channel: string;
  webpage_url: string;
  file_path: string;
  filename: string;
  size_bytes: number;
  download_url: string;
}

interface ComparisonRow {
  method: string;
  label: string;
  results: number;
  relevant_results: number;
  duplicate_results: number;
  status: string;
  source: string;
  error?: string | null;
}

interface CompareResponse {
  show_name: string;
  episode_number: number;
  api_key_configured: boolean;
  comparison_table: ComparisonRow[];
  methods: Record<
    string,
    {
      method: string;
      label: string;
      queries: string[];
      source: string;
      status: string;
      total_results: number;
      relevant_results: number;
      duplicate_results: number;
      results: Array<YouTubeResult & { relevance_score?: number }>;
      error?: string | null;
    }
  >;
  merged_ranked_results: Array<YouTubeResult & { relevance_score?: number }>;
  total_unique_results: number;
  total_duplicates_removed: number;
}

export default function ShowSearchPage() {
  const [query, setQuery] = useState("Taarak Mehta Ka Ooltah Chashmah Episode 1");
  const [duration, setDuration] = useState("any");
  const [definition, setDefinition] = useState("high");
  const [order, setOrder] = useState("relevance");
  const [results, setResults] = useState<YouTubeResult[]>([]);
  const [source, setSource] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [selected, setSelected] = useState<Record<string, YouTubeResult>>({});
  const [queuedMsg, setQueuedMsg] = useState("");

  // Direct Text Search & Download state
  const [downloadQuery, setDownloadQuery] = useState("");
  const [downloadingText, setDownloadingText] = useState(false);
  const [downloadedVideo, setDownloadedVideo] = useState<DownloadedVideo | null>(null);
  const [downloadingItemId, setDownloadingItemId] = useState<string | null>(null);
  const [downloadedById, setDownloadedById] = useState<Record<string, DownloadedVideo>>({});

  // 5-Method Comparison state
  const [showName, setShowName] = useState("Taarak Mehta Ka Ooltah Chashmah");
  const [episodeNum, setEpisodeNum] = useState(1);
  const [manualUrl, setManualUrl] = useState("");
  const [comparing, setComparing] = useState(false);
  const [compareData, setCompareData] = useState<CompareResponse | null>(null);
  const [activeTab, setActiveTab] = useState<string>("merged");

  async function handleSearch(e: React.FormEvent) {
    e.preventDefault();
    setLoading(true);
    setError("");
    try {
      const params = new URLSearchParams({
        q: query,
        duration,
        definition,
        order,
        max_results: "12",
      });
      const data = await apiFetch<{ source: string; results: YouTubeResult[] }>(
        `/api/youtube/search?${params.toString()}`
      );
      setResults(data.results);
      setSource(data.source);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Search failed");
    } finally {
      setLoading(false);
    }
  }

  async function handleCompareMethods(e: React.FormEvent) {
    e.preventDefault();
    setComparing(true);
    setError("");
    try {
      const data = await apiFetch<CompareResponse>("/api/youtube/compare", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          show_name: showName,
          episode_number: episodeNum,
          manual_url: manualUrl.trim() || null,
          max_results: 8,
          allow_ytdlp_fallback: true,
        }),
      });
      setCompareData(data);
      setActiveTab("merged");
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Comparison failed");
    } finally {
      setComparing(false);
    }
  }

  function toggleSelect(item: YouTubeResult) {
    setSelected((prev) => {
      const copy = { ...prev };
      if (copy[item.id]) delete copy[item.id];
      else copy[item.id] = item;
      return copy;
    });
  }

  async function handleTextDownload(e: React.FormEvent) {
    e.preventDefault();
    const cleaned = downloadQuery.trim();
    if (!cleaned) return;
    setDownloadingText(true);
    setError("");
    setDownloadedVideo(null);
    try {
      const res = await apiFetch<DownloadedVideo>("/api/youtube/download", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ query: cleaned }),
      });
      setDownloadedVideo(res);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Download failed");
    } finally {
      setDownloadingText(false);
    }
  }

  async function handleDownloadResult(item: YouTubeResult) {
    setDownloadingItemId(item.id);
    setError("");
    try {
      const res = await apiFetch<DownloadedVideo>("/api/youtube/download", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url: item.url, title: item.title }),
      });
      setDownloadedById((prev) => ({ ...prev, [item.id]: res }));
      setDownloadedVideo(res);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Download failed");
    } finally {
      setDownloadingItemId(null);
    }
  }

  function saveToEpisodeQueue() {
    const chosen = Object.values(selected);
    if (!chosen.length) return;
    const existingRaw = localStorage.getItem("scenehunter_yt_queue") || "[]";
    const existing: YouTubeResult[] = JSON.parse(existingRaw);
    const mergedMap = new Map<string, YouTubeResult>();
    [...existing, ...chosen].forEach((x) => mergedMap.set(x.id, x));
    localStorage.setItem(
      "scenehunter_yt_queue",
      JSON.stringify(Array.from(mergedMap.values()))
    );
    setQueuedMsg(`Added ${chosen.length} video(s) to Episode Manager staging queue.`);
    setSelected({});
  }

  const displayedResults: Array<YouTubeResult & { relevance_score?: number }> =
    compareData && activeTab !== "single"
      ? activeTab === "merged"
        ? compareData.merged_ranked_results
        : compareData.methods[activeTab]?.results ?? []
      : results;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold">YouTube Episode Discovery &amp; Search</h1>
        <p className="text-sm text-slate-400">
          Search YouTube across 5 discovery methods, compare results, deduplicate, and manually select the correct episode.
          Discovery results are never auto-downloaded; use an authorized source file for processing.
        </p>
      </div>

      {/* Direct Text Search & Download (uses yt-dlp + JS runtime to avoid 403) */}
      <form
        onSubmit={handleTextDownload}
        className="rounded-xl border border-emerald-500/30 bg-slate-900/70 p-4 space-y-3"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <div className="text-sm font-semibold text-emerald-400">
              Search Text &amp; Download MP4
            </div>
            <p className="text-xs text-slate-400">
              Enter a video title or search text to find the top YouTube match and download it directly to{" "}
              <code className="text-slate-300">data/downloads/</code> using Node/Deno JS runtime (prevents HTTP 403).
            </p>
          </div>
        </div>
        <div className="flex flex-wrap gap-3 items-center">
          <input
            value={downloadQuery}
            onChange={(e) => setDownloadQuery(e.target.value)}
            placeholder="Enter video title to search & download (e.g. Taarak Mehta Ka Ooltah Chashmah Episode 1)"
            className="flex-1 min-w-[260px] rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm"
          />
          <button
            type="submit"
            disabled={downloadingText || !downloadQuery.trim()}
            className="rounded-lg bg-emerald-500 px-4 py-2 text-sm font-semibold text-slate-950 hover:bg-emerald-400 disabled:opacity-50"
          >
            {downloadingText ? "Searching & Downloading..." : "Search & Download"}
          </button>
        </div>

        {downloadedVideo && (
          <div className="rounded-lg border border-emerald-500/40 bg-emerald-500/10 p-3 text-xs text-emerald-200 flex flex-wrap items-center justify-between gap-3">
            <div className="space-y-0.5">
              <div className="font-semibold text-sm text-emerald-300">
                Downloaded: {downloadedVideo.title}
              </div>
              <div className="text-slate-300">
                File: <code className="text-emerald-200">{downloadedVideo.file_path}</code>{" "}
                ({(downloadedVideo.size_bytes / (1024 * 1024)).toFixed(1)} MB)
              </div>
            </div>
            {downloadedVideo.download_url && (
              <a
                href={mediaUrl(downloadedVideo.download_url)}
                target="_blank"
                rel="noreferrer"
                download={downloadedVideo.filename}
                className="rounded-md bg-emerald-500 px-3 py-1.5 text-xs font-semibold text-slate-950 hover:bg-emerald-400"
              >
                Save / Open MP4
              </a>
            )}
          </div>
        )}
      </form>

      {/* 5-Method Comparison Panel */}
      <form
        onSubmit={handleCompareMethods}
        className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-3"
      >
        <div className="text-sm font-semibold text-sky-400">
          5-Method Episode Search &amp; Comparison
        </div>
        <div className="grid md:grid-cols-5 gap-3 items-end">
          <div className="md:col-span-2">
            <label className="block text-xs text-slate-400 mb-1">TV Show Name</label>
            <input
              value={showName}
              onChange={(e) => setShowName(e.target.value)}
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs text-slate-400 mb-1">Episode #</label>
            <input
              type="number"
              min={1}
              value={episodeNum}
              onChange={(e) => setEpisodeNum(Number(e.target.value) || 1)}
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs text-slate-400 mb-1">
              Method E: Manual URL (Optional)
            </label>
            <input
              value={manualUrl}
              onChange={(e) => setManualUrl(e.target.value)}
              placeholder="https://youtube.com/watch?v=..."
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm"
            />
          </div>
          <button
            type="submit"
            disabled={comparing}
            className="rounded-lg bg-emerald-500 px-4 py-2 text-sm font-semibold text-slate-950 hover:bg-emerald-400 disabled:opacity-50"
          >
            {comparing ? "Comparing..." : "Compare All 5 Methods"}
          </button>
        </div>
      </form>

      {/* Single-Query Quick Search */}
      <form
        onSubmit={handleSearch}
        className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 grid md:grid-cols-6 gap-3 items-end"
      >
        <div className="md:col-span-2">
          <label className="block text-xs text-slate-400 mb-1">Quick Single Query</label>
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="e.g. Taarak Mehta Ka Ooltah Chashmah Episode 1"
            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm"
          />
        </div>
        <div>
          <label className="block text-xs text-slate-400 mb-1">Duration Filter</label>
          <select
            value={duration}
            onChange={(e) => setDuration(e.target.value)}
            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm"
          >
            <option value="any">Any Duration</option>
            <option value="short">Short (&lt; 4 min)</option>
            <option value="medium">Medium (4&ndash;20 min)</option>
            <option value="long">Long (&gt; 20 min)</option>
          </select>
        </div>
        <div>
          <label className="block text-xs text-slate-400 mb-1">Quality</label>
          <select
            value={definition}
            onChange={(e) => setDefinition(e.target.value)}
            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm"
          >
            <option value="high">HD Only</option>
            <option value="any">Any Quality</option>
            <option value="standard">SD Only</option>
          </select>
        </div>
        <div>
          <label className="block text-xs text-slate-400 mb-1">Sort Order</label>
          <select
            value={order}
            onChange={(e) => setOrder(e.target.value)}
            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm"
          >
            <option value="relevance">Relevance</option>
            <option value="date">Upload Date</option>
            <option value="viewCount">View Count</option>
          </select>
        </div>
        <button
          type="submit"
          disabled={loading}
          onClick={() => setActiveTab("single")}
          className="rounded-lg bg-sky-500 px-4 py-2 text-sm font-semibold text-slate-950 hover:bg-sky-400 disabled:opacity-50"
        >
          {loading ? "Searching..." : "Search YouTube"}
        </button>
      </form>

      {error && (
        <div className="rounded-lg border border-red-500/40 bg-red-500/10 p-3 text-sm text-red-300">
          {error}
        </div>
      )}

      {compareData && (
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="text-sm font-semibold">
              Method Comparison ({compareData.total_unique_results} unique,{" "}
              {compareData.total_duplicates_removed} duplicates removed)
            </div>
            <span className="text-xs text-slate-400">
              Data API Key: {compareData.api_key_configured ? "Configured" : "Not set (yt-dlp discovery fallback)"}
            </span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="text-slate-400 border-b border-slate-800">
                <tr>
                  <th className="py-2 pr-3">Method</th>
                  <th className="py-2 pr-3">Results</th>
                  <th className="py-2 pr-3">Relevant</th>
                  <th className="py-2 pr-3">Duplicates</th>
                  <th className="py-2 pr-3">Status</th>
                  <th className="py-2">Notes</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60">
                {compareData.comparison_table.map((row) => (
                  <tr key={row.method}>
                    <td className="py-2 pr-3 font-medium">{row.label}</td>
                    <td className="py-2 pr-3 font-mono">{row.results}</td>
                    <td className="py-2 pr-3 font-mono text-sky-400">{row.relevant_results}</td>
                    <td className="py-2 pr-3 font-mono text-amber-400">{row.duplicate_results}</td>
                    <td className="py-2 pr-3">{row.status}</td>
                    <td className="py-2 text-slate-400">{row.error || row.source}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="flex flex-wrap gap-2 pt-2">
            <button
              type="button"
              onClick={() => setActiveTab("merged")}
              className={`rounded-lg px-3 py-1.5 text-xs font-semibold ${
                activeTab === "merged"
                  ? "bg-sky-500 text-slate-950"
                  : "bg-slate-800 text-slate-300"
              }`}
            >
              Merged Ranked ({compareData.total_unique_results})
            </button>
            {compareData.comparison_table.map((row) => (
              <button
                key={row.method}
                type="button"
                onClick={() => setActiveTab(row.method)}
                className={`rounded-lg px-3 py-1.5 text-xs font-semibold ${
                  activeTab === row.method
                    ? "bg-sky-500 text-slate-950"
                    : "bg-slate-800 text-slate-300"
                }`}
              >
                {row.label} ({row.results})
              </button>
            ))}
          </div>
        </div>
      )}

      {queuedMsg && (
        <div className="rounded-lg border border-emerald-500/40 bg-emerald-500/10 p-3 text-sm text-emerald-300 flex justify-between items-center">
          <span>{queuedMsg}</span>
          <Link href="/episodes" className="underline font-semibold">
            Go to Episode Manager &rarr;
          </Link>
        </div>
      )}

      {Object.keys(selected).length > 0 && (
        <div className="flex items-center justify-between rounded-xl border border-sky-500/30 bg-sky-500/10 p-3">
          <span className="text-sm font-medium">
            {Object.keys(selected).length} video(s) selected
          </span>
          <button
            onClick={saveToEpisodeQueue}
            className="rounded-lg bg-sky-500 px-4 py-1.5 text-sm font-semibold text-slate-950 hover:bg-sky-400"
          >
            Add Selected to Episode Queue
          </button>
        </div>
      )}

      {source && activeTab === "single" && (
        <div className="text-xs text-slate-400">
          Discovery Provider: <span className="text-sky-400 font-mono">{source}</span>
        </div>
      )}

      <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-4">
        {displayedResults.map((item) => {
          const isSel = Boolean(selected[item.id]);
          return (
            <div
              key={item.id}
              className={`rounded-xl border p-3 transition ${
                isSel
                  ? "border-sky-400 bg-sky-500/10"
                  : "border-slate-800 bg-slate-900/70"
              }`}
            >
              <div className="relative">
                {item.thumbnail && (
                  <img
                    src={item.thumbnail}
                    alt={item.title}
                    className="w-full h-40 object-cover rounded-lg"
                  />
                )}
                <span className="absolute bottom-2 right-2 rounded bg-black/80 px-2 py-0.5 text-xs font-mono">
                  {item.duration_text}
                </span>
                {item.episode_number !== null && (
                  <span className="absolute top-2 left-2 rounded bg-sky-500 px-2 py-0.5 text-xs font-semibold text-slate-950">
                    Ep {item.episode_number}
                  </span>
                )}
                {item.relevance_score !== undefined && (
                  <span className="absolute top-2 right-2 rounded bg-emerald-500/90 px-2 py-0.5 text-xs font-semibold text-slate-950">
                    Score {item.relevance_score}
                  </span>
                )}
              </div>
              <div className="mt-3 space-y-1">
                <div className="font-medium text-sm line-clamp-2">{item.title}</div>
                <div className="text-xs text-slate-400">
                  {item.channel} {item.published_at ? `• ${item.published_at}` : ""}
                </div>
                <div className="flex items-center justify-between gap-2 pt-2">
                  <a
                    href={item.url}
                    target="_blank"
                    rel="noreferrer"
                    className="text-xs text-sky-400 hover:underline"
                  >
                    YouTube Link &nearr;
                  </a>
                  <div className="flex items-center gap-2">
                    {downloadedById[item.id]?.download_url ? (
                      <a
                        href={mediaUrl(downloadedById[item.id].download_url)}
                        target="_blank"
                        rel="noreferrer"
                        download={downloadedById[item.id].filename}
                        className="rounded-md bg-emerald-500 px-2.5 py-1 text-xs font-semibold text-slate-950 hover:bg-emerald-400"
                      >
                        Open MP4
                      </a>
                    ) : (
                      <button
                        type="button"
                        disabled={downloadingItemId === item.id}
                        onClick={() => handleDownloadResult(item)}
                        className="rounded-md bg-emerald-600/80 px-2.5 py-1 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
                      >
                        {downloadingItemId === item.id ? "Downloading..." : "Download"}
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => toggleSelect(item)}
                      className={`rounded-md px-3 py-1 text-xs font-semibold ${
                        isSel
                          ? "bg-sky-500 text-slate-950"
                          : "bg-slate-800 text-slate-200 hover:bg-slate-700"
                      }`}
                    >
                      {isSel ? "Selected" : "+ Select"}
                    </button>
                  </div>
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
