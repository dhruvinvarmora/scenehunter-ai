"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";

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

interface ReportsResponse {
  latest_search_comparison: {
    show_name: string;
    episode_number: number;
    api_key_configured: boolean;
    total_unique_results: number;
    total_duplicates_removed: number;
    comparison_table: ComparisonRow[];
  } | null;
  episode_reports: Array<{
    generated_at: string;
    show_name: string;
    character_name: string;
    episode_number: number;
    video_duration_sec: number;
    video_resolution: string;
    video_fps: number;
    matched_seconds_count: number;
    clips_extracted: number;
    images_extracted: number;
    sections_skipped: boolean;
  }>;
  stats: Record<string, number>;
}

export default function ReportsPage() {
  const [data, setData] = useState<ReportsResponse | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    apiFetch<ReportsResponse>("/api/reports")
      .then(setData)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load reports"));
  }, []);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold">Reports &amp; Search Comparison</h1>
        <p className="text-sm text-slate-400">
          Actual search method comparison results and full-episode character analysis reports.
        </p>
      </div>

      {error && (
        <div className="rounded-lg border border-red-800 bg-red-950/40 p-3 text-sm text-red-300">
          {error}
        </div>
      )}

      <section className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-semibold">YouTube 5-Method Search Comparison</h2>
          {data?.latest_search_comparison && (
            <span className="text-xs text-slate-400">
              {data.latest_search_comparison.show_name} &bull; Ep{" "}
              {data.latest_search_comparison.episode_number} &bull; API Key:{" "}
              {data.latest_search_comparison.api_key_configured ? "Configured" : "Not set (fallback)"}
            </span>
          )}
        </div>

        {!data?.latest_search_comparison ? (
          <p className="text-sm text-slate-400">
            No comparison run yet. Go to <strong>YouTube Search</strong> and run the 5-method comparison.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-xs text-slate-400 border-b border-slate-800">
                <tr>
                  <th className="py-2 pr-4">Method</th>
                  <th className="py-2 pr-4">Results</th>
                  <th className="py-2 pr-4">Relevant results</th>
                  <th className="py-2 pr-4">Duplicate results</th>
                  <th className="py-2 pr-4">Status</th>
                  <th className="py-2">Notes</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60">
                {data.latest_search_comparison.comparison_table.map((row) => (
                  <tr key={row.method}>
                    <td className="py-2 pr-4 font-medium">{row.label}</td>
                    <td className="py-2 pr-4 font-mono">{row.results}</td>
                    <td className="py-2 pr-4 font-mono text-sky-400">{row.relevant_results}</td>
                    <td className="py-2 pr-4 font-mono text-amber-400">{row.duplicate_results}</td>
                    <td className="py-2 pr-4">
                      <span
                        className={`rounded px-2 py-0.5 text-xs font-semibold ${
                          row.status === "Pass"
                            ? "bg-emerald-500/20 text-emerald-300"
                            : "bg-red-500/20 text-red-300"
                        }`}
                      >
                        {row.status}
                      </span>
                    </td>
                    <td className="py-2 text-xs text-slate-400">
                      {row.error || row.source}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 space-y-4">
        <h2 className="text-lg font-semibold">Episode Character Analysis Reports</h2>
        {!data?.episode_reports?.length ? (
          <p className="text-sm text-slate-400">
            No SceneHunter episode reports generated yet.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-xs text-slate-400 border-b border-slate-800">
                <tr>
                  <th className="py-2 pr-4">Show</th>
                  <th className="py-2 pr-4">Character</th>
                  <th className="py-2 pr-4">Ep</th>
                  <th className="py-2 pr-4">Resolution / FPS</th>
                  <th className="py-2 pr-4">Matched Secs</th>
                  <th className="py-2 pr-4">Clips / Images</th>
                  <th className="py-2">Full Scan</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60">
                {data.episode_reports.map((ep, idx) => (
                  <tr key={idx}>
                    <td className="py-2 pr-4">{ep.show_name}</td>
                    <td className="py-2 pr-4">{ep.character_name}</td>
                    <td className="py-2 pr-4 font-mono">{ep.episode_number}</td>
                    <td className="py-2 pr-4 text-xs">
                      {ep.video_resolution} @ {ep.video_fps} fps
                    </td>
                    <td className="py-2 pr-4 font-mono text-sky-400">{ep.matched_seconds_count}</td>
                    <td className="py-2 pr-4 font-mono">
                      {ep.clips_extracted} / {ep.images_extracted}
                    </td>
                    <td className="py-2 text-xs text-emerald-400">
                      {ep.sections_skipped ? "Skipped" : "Complete (No Skips)"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
