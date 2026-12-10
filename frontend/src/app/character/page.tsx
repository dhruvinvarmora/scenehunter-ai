"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { Film, Image as ImageIcon, Plus, Users, X } from "lucide-react";
import { apiFetch, API_BASE, Appearance, Character, mediaUrl } from "@/lib/api";
import { useLiveStudio } from "@/components/LiveStudioContext";
import { EmptyState, PageHeader, StatusBadge } from "@/components/ui";

export default function CharactersPage() {
  const { refreshGlobal } = useLiveStudio();
  const [characters, setCharacters] = useState<Character[]>([]);
  const [appearances, setAppearances] = useState<Appearance[]>([]);
  const [showAdd, setShowAdd] = useState(false);
  const [name, setName] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [loading, setLoading] = useState(false);
  const [msg, setMsg] = useState("");
  const [activeChar, setActiveChar] = useState<Character | null>(null);

  async function load() {
    const [chars, apps] = await Promise.all([
      apiFetch<Character[]>("/api/characters"),
      apiFetch<Appearance[]>("/api/appearances"),
    ]);
    setCharacters(chars);
    setAppearances(apps);
    const urlParams = new URLSearchParams(window.location.search);
    const slugParam = urlParams.get("slug");
    if (slugParam) {
      const found = chars.find((c) => c.slug === slugParam);
      if (found) setActiveChar(found);
    }
  }

  useEffect(() => {
    load().catch(() => {});
  }, []);

  async function handleEnroll(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim() || !file) return;
    setLoading(true);
    setMsg("Extracting 512-d ArcFace embedding...");
    try {
      const fd = new FormData();
      fd.append("name", name.trim());
      fd.append("image", file);
      const res = await fetch(`${API_BASE}/api/characters`, { method: "POST", body: fd });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Enrollment failed");
      setMsg(`Enrolled ${data.name} (${data.slug})`);
      setName("");
      setFile(null);
      setShowAdd(false);
      await load();
      refreshGlobal();
    } catch (err: unknown) {
      setMsg(`Error: ${err instanceof Error ? err.message : "Failed"}`);
    } finally {
      setLoading(false);
    }
  }

  const statsBySlug = useMemo(() => {
    const map = new Map<string, { clips: number; episodes: Set<string>; items: Appearance[] }>();
    for (const a of appearances) {
      const cur = map.get(a.character_slug) || {
        clips: 0,
        episodes: new Set<string>(),
        items: [],
      };
      cur.clips += 1;
      cur.episodes.add(a.episode_slug);
      cur.items.push(a);
      map.set(a.character_slug, cur);
    }
    return map;
  }, [appearances]);

  const activeItems = activeChar ? statsBySlug.get(activeChar.slug)?.items || [] : [];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Characters"
        subtitle="Manage enrolled face identity profiles, reference portraits, and per-character appearance history."
        actions={
          <button
            type="button"
            onClick={() => setShowAdd((v) => !v)}
            className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3.5 text-xs font-semibold text-white hover:opacity-90"
          >
            {showAdd ? <X className="h-3.5 w-3.5" /> : <Plus className="h-3.5 w-3.5" />}
            {showAdd ? "Close" : "Add Character"}
          </button>
        }
      />

      {msg && (
        <div className="rounded-xl border border-[var(--primary)]/40 bg-[var(--primary)]/10 p-3 text-xs text-[var(--primary)]">
          {msg}
        </div>
      )}

      {showAdd && (
        <form
          onSubmit={handleEnroll}
          className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-5 grid sm:grid-cols-3 gap-4 items-end"
        >
          <div>
            <label className="block text-xs text-[var(--muted)] mb-1">Character Name</label>
            <input
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. Jethalal"
              required
              className="h-9 w-full rounded-lg border border-[var(--border)] bg-[var(--bg)] px-3 text-xs"
            />
          </div>
          <div>
            <label className="block text-xs text-[var(--muted)] mb-1">Reference Portrait</label>
            <input
              type="file"
              accept="image/*"
              onChange={(e) => setFile(e.target.files?.[0] || null)}
              required
              className="w-full text-xs text-[var(--muted)]"
            />
          </div>
          <button
            type="submit"
            disabled={loading}
            className="h-9 rounded-lg bg-[var(--primary)] px-4 text-xs font-semibold text-white disabled:opacity-50"
          >
            {loading ? "Extracting Embedding..." : "Enroll Character"}
          </button>
        </form>
      )}

      {characters.length === 0 ? (
        <EmptyState
          icon={<Users className="h-5 w-5" />}
          title="No Characters Enrolled"
          description="Upload a clear reference portrait to create a 512-d ArcFace profile."
        />
      ) : (
        <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {characters.map((c) => {
            const st = statsBySlug.get(c.slug);
            return (
              <div
                key={c.id}
                onClick={() => setActiveChar(c)}
                className="cursor-pointer rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-4 space-y-3 hover:border-[var(--primary)]/50 transition"
              >
                <div className="flex items-center gap-3.5">
                  {c.reference_url && (
                    <img
                      src={mediaUrl(c.reference_url)}
                      alt={c.name}
                      className="h-16 w-16 rounded-xl object-cover ring-1 ring-[var(--border)]"
                    />
                  )}
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="flex items-center justify-between gap-2">
                      <h3 className="truncate text-sm font-semibold text-[var(--text)]">
                        {c.name}
                      </h3>
                      <StatusBadge status="active" />
                    </div>
                    <div className="truncate text-xs font-mono text-[var(--muted)]">{c.slug}</div>
                  </div>
                </div>
                <div className="grid grid-cols-3 gap-2 pt-2 border-t border-[var(--border)] text-center text-xs">
                  <div>
                    <div className="font-mono font-semibold text-[var(--primary)]">
                      {st?.episodes.size ?? 0}
                    </div>
                    <div className="text-[10px] text-[var(--muted)]">Episodes</div>
                  </div>
                  <div>
                    <div className="font-mono font-semibold text-[var(--text)]">
                      {st?.clips ?? 0}
                    </div>
                    <div className="text-[10px] text-[var(--muted)]">Clips</div>
                  </div>
                  <div>
                    <div className="font-mono font-semibold text-[var(--success)]">
                      {st?.clips ?? 0}+
                    </div>
                    <div className="text-[10px] text-[var(--muted)]">Screenshots</div>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Character Detail Drawer */}
      {activeChar && (
        <div
          className="fixed inset-0 z-50 flex justify-end bg-black/70 backdrop-blur-xs"
          onClick={() => setActiveChar(null)}
        >
          <aside
            className="h-full w-full max-w-2xl overflow-y-auto border-l border-[var(--border)] bg-[var(--surface)] p-6 space-y-5"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-3 border-b border-[var(--border)] pb-4">
              <div className="flex items-center gap-3.5">
                {activeChar.reference_url && (
                  <img
                    src={mediaUrl(activeChar.reference_url)}
                    alt={activeChar.name}
                    className="h-16 w-16 rounded-xl object-cover"
                  />
                )}
                <div>
                  <h2 className="text-lg font-bold text-[var(--text)]">{activeChar.name}</h2>
                  <div className="text-xs font-mono text-[var(--muted)]">{activeChar.slug}</div>
                  <div className="mt-1 flex gap-2">
                    <StatusBadge status="active" />
                    <span className="text-xs text-[var(--muted)]">
                      {activeItems.length} appearances
                    </span>
                  </div>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setActiveChar(null)}
                className="rounded-lg border border-[var(--border)] p-1.5 text-[var(--muted)] hover:text-[var(--text)]"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="flex gap-2 text-xs">
              <Link
                href={`/videos?character=${encodeURIComponent(activeChar.slug)}`}
                className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3 py-1.5 font-semibold text-white"
              >
                <Film className="h-3.5 w-3.5" />
                Open in Media Library
              </Link>
              <Link
                href="/timeline"
                className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--elevated)] px-3 py-1.5 font-medium text-[var(--text)]"
              >
                <ImageIcon className="h-3.5 w-3.5" />
                View Timeline
              </Link>
            </div>

            <div className="space-y-3">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--muted)]">
                Recent Appearances ({activeItems.length})
              </h3>
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
                {activeItems.slice(0, 12).map((a) => (
                  <div
                    key={a.id}
                    className="rounded-xl border border-[var(--border)] bg-[var(--bg)] p-2 space-y-1.5 text-xs"
                  >
                    <img
                      src={mediaUrl(a.frame_url)}
                      alt={a.timestamp_hms}
                      loading="lazy"
                      className="h-24 w-full rounded-lg object-cover"
                    />
                    <div className="flex justify-between font-mono text-[11px]">
                      <span className="text-[var(--primary)]">
                        Ep {Number(a.episode_number) || a.episode_number} &bull; {a.timestamp_hms}
                      </span>
                      <span className="text-[var(--muted)]">
                        {(a.confidence * 100).toFixed(0)}%
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </aside>
        </div>
      )}
    </div>
  );
}
