"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { Film, FolderOpen, ListVideo, Scissors, Search, Users, X } from "lucide-react";
import { apiFetch, GlobalSearchResponse, mediaUrl } from "@/lib/api";

interface GlobalSearchModalProps {
  open: boolean;
  onClose: () => void;
}

export function GlobalSearchModal({ open, onClose }: GlobalSearchModalProps) {
  const router = useRouter();
  const [query, setQuery] = useState("");
  const [data, setData] = useState<GlobalSearchResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [activeIndex, setActiveIndex] = useState(0);

  const flatTargets = data
    ? [
        ...data.characters.map((c) => `/character?slug=${encodeURIComponent(c.slug)}`),
        ...data.episodes.map((ep) => `/videos?episode=${encodeURIComponent(ep.episode_slug)}`),
        ...data.appearances.map((a) => `/videos?episode=${encodeURIComponent(a.episode_slug)}`),
        ...data.downloads.map(() => "/videos?tab=downloads"),
        ...data.compilations.map(() => "/publishing"),
      ]
    : [];

  useEffect(() => {
    setActiveIndex(0);
  }, [data]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        onClose();
      } else if (e.key === "ArrowDown" && flatTargets.length > 0) {
        e.preventDefault();
        setActiveIndex((i) => (i + 1) % flatTargets.length);
      } else if (e.key === "ArrowUp" && flatTargets.length > 0) {
        e.preventDefault();
        setActiveIndex((i) => (i - 1 + flatTargets.length) % flatTargets.length);
      } else if (e.key === "Enter" && flatTargets[activeIndex]) {
        e.preventDefault();
        onClose();
        router.push(flatTargets[activeIndex]);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose, flatTargets, activeIndex, router]);

  useEffect(() => {
    if (!open) return;
    const cleaned = query.trim();
    if (!cleaned) {
      setData(null);
      return;
    }
    const timer = setTimeout(() => {
      setLoading(true);
      apiFetch<GlobalSearchResponse>(`/api/search/global?q=${encodeURIComponent(cleaned)}`)
        .then(setData)
        .catch(() => {})
        .finally(() => setLoading(false));
    }, 220);
    return () => clearTimeout(timer);
  }, [query, open]);

  if (!open) return null;

  function go(href: string) {
    onClose();
    router.push(href);
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center bg-black/70 backdrop-blur-xs pt-16 p-4"
      onClick={onClose}
    >
      <div
        className="w-full max-w-2xl rounded-2xl border border-[var(--border)] bg-[var(--surface)] shadow-2xl overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center gap-2.5 border-b border-[var(--border)] px-4 py-3">
          <Search className="h-4 w-4 text-[var(--muted)]" />
          <input
            autoFocus
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search characters, episodes, clips, downloads, compilations..."
            className="flex-1 bg-transparent text-sm text-[var(--text)] placeholder:text-[var(--muted)] focus:outline-none"
          />
          <button
            type="button"
            onClick={onClose}
            className="rounded-md p-1 text-[var(--muted)] hover:text-[var(--text)]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="max-h-[65vh] overflow-y-auto p-3 space-y-4 text-xs">
          {!query.trim() ? (
            <div className="py-8 text-center text-[var(--muted)]">
              Type to search across Characters, Episodes, Clips, Screenshots, Downloads, and Compilations.
            </div>
          ) : loading ? (
            <div className="py-8 text-center text-[var(--muted)]">Searching...</div>
          ) : data ? (
            <>
              {data.characters.length > 0 && (
                <div className="space-y-1">
                  <div className="px-2 text-[10px] font-semibold uppercase tracking-wider text-[var(--muted)]">
                    Characters
                  </div>
                  {data.characters.map((c) => (
                    <button
                      key={c.id}
                      type="button"
                      onClick={() => go(`/character?slug=${encodeURIComponent(c.slug)}`)}
                      className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left hover:bg-[var(--elevated)]"
                    >
                      {c.reference_url ? (
                        <img
                          src={mediaUrl(c.reference_url)}
                          alt={c.name}
                          className="h-7 w-7 rounded-full object-cover"
                        />
                      ) : (
                        <Users className="h-4 w-4 text-[var(--primary)]" />
                      )}
                      <span className="font-medium text-[var(--text)]">{c.name}</span>
                      <span className="text-[var(--muted)]">{c.slug}</span>
                    </button>
                  ))}
                </div>
              )}

              {data.episodes.length > 0 && (
                <div className="space-y-1">
                  <div className="px-2 text-[10px] font-semibold uppercase tracking-wider text-[var(--muted)]">
                    Scanned Episodes
                  </div>
                  {data.episodes.map((ep) => (
                    <button
                      key={ep.id}
                      type="button"
                      onClick={() => go(`/videos?episode=${encodeURIComponent(ep.episode_slug)}`)}
                      className="flex w-full items-center justify-between rounded-lg px-2.5 py-2 text-left hover:bg-[var(--elevated)]"
                    >
                      <span className="flex items-center gap-2 truncate">
                        <ListVideo className="h-4 w-4 text-[var(--primary)] shrink-0" />
                        <span className="truncate font-medium text-[var(--text)]">
                          Ep {Number(ep.episode_number) || ep.episode_number}: {ep.episode_title}
                        </span>
                      </span>
                      <span className="font-mono text-[var(--muted)] shrink-0 ml-2">
                        {ep.clips_count} clips
                      </span>
                    </button>
                  ))}
                </div>
              )}

              {data.appearances.length > 0 && (
                <div className="space-y-1">
                  <div className="px-2 text-[10px] font-semibold uppercase tracking-wider text-[var(--muted)]">
                    Clips &amp; Screenshots
                  </div>
                  {data.appearances.map((a) => (
                    <button
                      key={a.id}
                      type="button"
                      onClick={() => go(`/videos?episode=${encodeURIComponent(a.episode_slug)}`)}
                      className="flex w-full items-center justify-between rounded-lg px-2.5 py-2 text-left hover:bg-[var(--elevated)]"
                    >
                      <span className="flex items-center gap-2 truncate">
                        <Film className="h-4 w-4 text-[var(--success)] shrink-0" />
                        <span className="truncate text-[var(--text)]">
                          {a.character_name} &bull; {a.timestamp_hms} ({a.episode_title})
                        </span>
                      </span>
                      <span className="font-mono text-[var(--muted)]">
                        {(a.confidence * 100).toFixed(0)}%
                      </span>
                    </button>
                  ))}
                </div>
              )}

              {data.downloads.length > 0 && (
                <div className="space-y-1">
                  <div className="px-2 text-[10px] font-semibold uppercase tracking-wider text-[var(--muted)]">
                    Downloaded MP4s
                  </div>
                  {data.downloads.map((d) => (
                    <button
                      key={d.filename}
                      type="button"
                      onClick={() => go("/videos?tab=downloads")}
                      className="flex w-full items-center justify-between rounded-lg px-2.5 py-2 text-left hover:bg-[var(--elevated)]"
                    >
                      <span className="flex items-center gap-2 truncate">
                        <FolderOpen className="h-4 w-4 text-[var(--warning)] shrink-0" />
                        <span className="truncate text-[var(--text)]">{d.filename}</span>
                      </span>
                      <span className="font-mono text-[var(--muted)]">
                        {(d.size_bytes / (1024 * 1024)).toFixed(1)} MB
                      </span>
                    </button>
                  ))}
                </div>
              )}

              {data.compilations.length > 0 && (
                <div className="space-y-1">
                  <div className="px-2 text-[10px] font-semibold uppercase tracking-wider text-[var(--muted)]">
                    Compilations
                  </div>
                  {data.compilations.map((c) => (
                    <button
                      key={c.id}
                      type="button"
                      onClick={() => go("/publishing")}
                      className="flex w-full items-center justify-between rounded-lg px-2.5 py-2 text-left hover:bg-[var(--elevated)]"
                    >
                      <span className="flex items-center gap-2 truncate">
                        <Scissors className="h-4 w-4 text-[var(--secondary)] shrink-0" />
                        <span className="truncate text-[var(--text)]">{c.title}</span>
                      </span>
                      <span className="font-mono text-[var(--muted)]">{c.status}</span>
                    </button>
                  ))}
                </div>
              )}

              {data.characters.length === 0 &&
                data.episodes.length === 0 &&
                data.appearances.length === 0 &&
                data.downloads.length === 0 &&
                data.compilations.length === 0 && (
                  <div className="py-8 text-center text-[var(--muted)]">
                    No matching results for &ldquo;{query}&rdquo;.
                  </div>
                )}
            </>
          ) : null}
        </div>
      </div>
    </div>
  );
}
