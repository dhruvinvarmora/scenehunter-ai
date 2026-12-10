"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { CheckCircle2, Send, Share2 } from "lucide-react";
import { apiFetch, Compilation, mediaUrl } from "@/lib/api";
import { EmptyState, PageHeader, StatusBadge } from "@/components/ui";

export default function SocialPublishingPage() {
  const [comps, setComps] = useState<Compilation[]>([]);
  const [captions, setCaptions] = useState<Record<number, string>>({});
  const [msg, setMsg] = useState("");

  async function load() {
    const data = await apiFetch<Compilation[]>("/api/compilations");
    setComps(data);
  }

  useEffect(() => {
    load().catch(() => {});
  }, []);

  async function approve(id: number) {
    await apiFetch(`/api/compilations/${id}/approve`, { method: "POST" });
    setMsg(`Compilation #${id} approved for publishing.`);
    load();
  }

  async function publish(id: number, platform: "instagram" | "facebook", dryRun: boolean) {
    setMsg("");
    try {
      const res = await apiFetch<{ status: string; post_id: string }>(
        `/api/compilations/${id}/publish`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            platform,
            caption: captions[id] || "",
            dry_run: dryRun,
          }),
        }
      );
      setMsg(`${platform} (${res.status}): ${res.post_id}`);
      load();
    } catch (err: unknown) {
      setMsg(`Error: ${err instanceof Error ? err.message : "Failed"}`);
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Publishing Center"
        subtitle="Approval-gated publishing for Instagram Reels and Facebook Fan Pages."
        actions={
          <Link
            href="/compilations"
            className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3.5 text-xs font-semibold text-white hover:opacity-90"
          >
            New Compilation
          </Link>
        }
      />

      {msg && (
        <div className="rounded-xl border border-[var(--primary)]/40 bg-[var(--primary)]/10 p-3 text-xs text-[var(--primary)]">
          {msg}
        </div>
      )}

      {!comps.length ? (
        <EmptyState
          icon={<Share2 className="h-5 w-5" />}
          title="No Compilations Yet"
          description="Select clips in Media Library or Compilation Studio to build a Reel or 16:9 compilation."
        />
      ) : (
        <div className="space-y-4">
          {comps.map((c) => (
            <div
              key={c.id}
              className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-5 grid md:grid-cols-2 gap-5"
            >
              <div className="space-y-2.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-sm text-[var(--text)]">{c.title}</span>
                  <StatusBadge status={c.status} />
                </div>
                <video
                  src={mediaUrl(c.video_url)}
                  controls
                  preload="metadata"
                  className="w-full max-h-64 rounded-xl bg-black"
                />
              </div>

              <div className="space-y-3 text-xs">
                <div className="text-[var(--muted)] font-mono">
                  {c.format} ({c.aspect_mode}) &bull; {c.duration_sec.toFixed(1)}s &bull;{" "}
                  {c.clip_ids.length} clips
                </div>
                <textarea
                  rows={3}
                  value={captions[c.id] || ""}
                  onChange={(e) => setCaptions({ ...captions, [c.id]: e.target.value })}
                  placeholder="Write caption & hashtags for Instagram / Facebook..."
                  className="w-full rounded-xl border border-[var(--border)] bg-[var(--bg)] p-3 text-xs text-[var(--text)]"
                />

                <div className="flex flex-wrap gap-2">
                  {c.status === "draft" && (
                    <button
                      type="button"
                      onClick={() => approve(c.id)}
                      className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-[var(--warning)] px-3 font-semibold text-slate-950"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      Approve for Publishing
                    </button>
                  )}
                  <button
                    type="button"
                    disabled={c.status === "draft"}
                    onClick={() => publish(c.id, "instagram", true)}
                    className="h-8 rounded-lg border border-[var(--border)] bg-[var(--elevated)] px-3 font-medium text-[var(--text)] disabled:opacity-40"
                  >
                    Dry-Run IG
                  </button>
                  <button
                    type="button"
                    disabled={c.status === "draft"}
                    onClick={() => publish(c.id, "facebook", true)}
                    className="h-8 rounded-lg border border-[var(--border)] bg-[var(--elevated)] px-3 font-medium text-[var(--text)] disabled:opacity-40"
                  >
                    Dry-Run FB
                  </button>
                  <button
                    type="button"
                    disabled={c.status === "draft"}
                    onClick={() => publish(c.id, "instagram", false)}
                    className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3 font-semibold text-white disabled:opacity-40"
                  >
                    <Send className="h-3 w-3" />
                    Publish IG
                  </button>
                  <button
                    type="button"
                    disabled={c.status === "draft"}
                    onClick={() => publish(c.id, "facebook", false)}
                    className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-[var(--secondary)] px-3 font-semibold text-white disabled:opacity-40"
                  >
                    <Send className="h-3 w-3" />
                    Publish FB
                  </button>
                </div>

                {c.publish_logs?.length > 0 && (
                  <div className="pt-2 border-t border-[var(--border)] space-y-1 text-[11px] text-[var(--muted)]">
                    <div className="font-semibold text-[var(--text)]">Publishing History</div>
                    {c.publish_logs.map((pl) => (
                      <div key={pl.id} className="flex justify-between">
                        <span>
                          {pl.platform} ({pl.status})
                        </span>
                        <span className="font-mono">{pl.post_id || pl.error_message}</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
