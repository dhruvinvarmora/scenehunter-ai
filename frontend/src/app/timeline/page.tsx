"use client";

import { useEffect, useState } from "react";
import { Clock, X } from "lucide-react";
import { apiFetch, Appearance, Character, mediaUrl, VideoEpisode } from "@/lib/api";
import { EmptyState, PageHeader } from "@/components/ui";

interface TimelineEpisode {
  show_name: string;
  episode_number: string;
  episode_title: string;
  episode_slug: string;
  appearances: Appearance[];
}

const TRACK_COLORS = [
  "bg-[#55A96B]",
  "bg-[#347D4B]",
  "bg-[#279B60]",
  "bg-[#D99A37]",
  "bg-[#568BC7]",
];

export default function TimelinePage() {
  const [characters, setCharacters] = useState<Character[]>([]);
  const [videos, setVideos] = useState<VideoEpisode[]>([]);
  const [charSlug, setCharSlug] = useState("");
  const [groups, setGroups] = useState<TimelineEpisode[]>([]);
  const [selectedHit, setSelectedHit] = useState<Appearance | null>(null);

  async function loadTimeline(slug = charSlug) {
    const qs = slug ? `?character=${encodeURIComponent(slug)}` : "";
    const data = await apiFetch<TimelineEpisode[]>(`/api/timeline${qs}`);
    setGroups(data);
  }

  useEffect(() => {
    apiFetch<Character[]>("/api/characters").then(setCharacters).catch(() => {});
    apiFetch<VideoEpisode[]>("/api/videos").then(setVideos).catch(() => {});
    loadTimeline("").catch(() => {});
  }, []);

  const durationBySlug = new Map<string, number>();
  for (const v of videos) {
    durationBySlug.set(v.episode_slug, v.duration_sec);
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Character Timeline"
        subtitle="Visual appearance tracks across each episode. Click any marker to preview its clip and screenshot."
        actions={
          <select
            value={charSlug}
            onChange={(e) => {
              setCharSlug(e.target.value);
              loadTimeline(e.target.value);
            }}
            className="h-9 rounded-lg border border-[var(--border)] bg-[var(--surface)] px-3 text-xs"
          >
            <option value="">All Characters</option>
            {characters.map((c) => (
              <option key={c.id} value={c.slug}>{c.name}</option>
            ))}
          </select>
        }
      />

      {!groups.length ? (
        <EmptyState
          icon={<Clock className="h-5 w-5" />}
          title="No Timeline Appearances"
          description="Scan an episode in Studio or Batch Queue to populate timeline tracks."
        />
      ) : (
        <div className="space-y-5">
          {groups.map((ep) => {
            const maxOffset = Math.max(
              durationBySlug.get(ep.episode_slug) || 0,
              ...ep.appearances.map((a) => a.second_offset + 5),
              60
            );
            const byChar = new Map<string, Appearance[]>();
            for (const a of ep.appearances) {
              const list = byChar.get(a.character_name) || [];
              list.push(a);
              byChar.set(a.character_name, list);
            }

            return (
              <section
                key={ep.episode_slug}
                className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-5 space-y-4"
              >
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] pb-3">
                  <div>
                    <h2 className="text-sm font-semibold text-[var(--text)]">
                      Ep {Number(ep.episode_number) || ep.episode_number} &mdash; {ep.episode_title}
                    </h2>
                    <div className="text-xs text-[var(--muted)]">
                      {ep.show_name} &bull; {Math.round(maxOffset / 60)}m duration
                    </div>
                  </div>
                  <span className="rounded-full border border-[var(--border)] bg-[var(--elevated)] px-2.5 py-0.5 font-mono text-xs text-[var(--primary)]">
                    {ep.appearances.length} hits
                  </span>
                </div>

                {/* Multi-character tracks */}
                <div className="space-y-3">
                  {Array.from(byChar.entries()).map(([cname, hits], trackIdx) => {
                    const colorCls = TRACK_COLORS[trackIdx % TRACK_COLORS.length];
                    return (
                      <div key={cname} className="space-y-1">
                        <div className="flex justify-between text-xs">
                          <span className="font-medium text-[var(--text)]">{cname}</span>
                          <span className="font-mono text-[var(--muted)]">
                            {hits.length}s ({hits[0]?.timestamp_hms} &rarr; {hits[hits.length - 1]?.timestamp_hms})
                          </span>
                        </div>
                        <div className="relative h-6 w-full rounded-lg border border-[var(--border)] bg-[var(--surface-2)] overflow-hidden">
                          {hits.map((h) => {
                            const left = Math.min(99, (h.second_offset / maxOffset) * 100);
                            return (
                              <button
                                key={h.id}
                                type="button"
                                onClick={() => setSelectedHit(h)}
                                title={`${cname} @ ${h.timestamp_hms} (${(h.confidence * 100).toFixed(0)}%)`}
                                className={`absolute top-0.5 bottom-0.5 w-1.5 rounded-xs ${colorCls} hover:opacity-80 transition`}
                                style={{ left: `${left}%` }}
                              />
                            );
                          })}
                        </div>
                      </div>
                    );
                  })}
                </div>
              </section>
            );
          })}
        </div>
      )}

      {selectedHit && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 backdrop-blur-xs p-4"
          onClick={() => setSelectedHit(null)}
        >
          <div
            className="w-full max-w-xl rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-4 space-y-3"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between text-xs">
              <div>
                <div className="font-semibold text-[var(--text)]">
                  {selectedHit.character_name} &bull; {selectedHit.timestamp_hms}
                </div>
                <div className="text-[var(--muted)]">
                  {selectedHit.episode_title} &bull; {selectedHit.scene_id} &bull;{" "}
                  {(selectedHit.confidence * 100).toFixed(1)}%
                </div>
              </div>
              <button
                type="button"
                onClick={() => setSelectedHit(null)}
                className="rounded-lg p-1 text-[var(--muted)] hover:text-[var(--text)]"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <video
              src={mediaUrl(selectedHit.clip_url)}
              poster={mediaUrl(selectedHit.frame_url)}
              controls
              autoPlay
              className="w-full max-h-[60vh] rounded-xl bg-black"
            />
          </div>
        </div>
      )}
    </div>
  );
}
