"use client";

import { useEffect, useState } from "react";
import { apiFetch, Appearance, Character, mediaUrl } from "@/lib/api";

export default function ImageGalleryPage() {
  const [characters, setCharacters] = useState<Character[]>([]);
  const [charSlug, setCharSlug] = useState("");
  const [items, setItems] = useState<Appearance[]>([]);

  async function loadImages(slug = charSlug) {
    const params = new URLSearchParams();
    if (slug) params.set("character", slug);
    const data = await apiFetch<Appearance[]>(`/api/appearances?${params.toString()}`);
    setItems(data);
  }

  useEffect(() => {
    apiFetch<Character[]>("/api/characters").then(setCharacters).catch(() => {});
    loadImages("").catch(() => {});
  }, []);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap justify-between items-center gap-3">
        <div>
          <h1 className="text-2xl font-bold">Image Gallery</h1>
          <p className="text-sm text-slate-400">
            Every extracted frame/screenshot from matching seconds, tagged with episode and timestamp.
          </p>
        </div>
        <select
          value={charSlug}
          onChange={(e) => {
            setCharSlug(e.target.value);
            loadImages(e.target.value);
          }}
          className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm"
        >
          <option value="">All Characters</option>
          {characters.map((c) => (
            <option key={c.id} value={c.slug}>{c.name}</option>
          ))}
        </select>
      </div>

      <div className="grid sm:grid-cols-2 md:grid-cols-4 gap-4">
        {items.map((a) => (
          <div
            key={a.id}
            className="rounded-xl border border-slate-800 bg-slate-900/70 p-2.5"
          >
            <a href={mediaUrl(a.frame_url)} target="_blank" rel="noreferrer">
              <img
                src={mediaUrl(a.frame_url)}
                alt={`${a.character_name} ${a.timestamp_hms}`}
                className="w-full h-44 object-cover rounded-lg"
              />
            </a>
            <div className="mt-2 text-xs">
              <div className="font-semibold">
                {a.character_name} &bull; {a.timestamp_hms}
              </div>
              <div className="text-slate-400">
                {a.show_name} Ep {a.episode_number} &bull; {a.scene_id}
              </div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
