"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Film,
  ListVideo,
  Settings,
  Share2,
  Sparkles,
} from "lucide-react";

const NAV_ITEMS = [
  { href: "/", label: "Studio", icon: Sparkles, match: ["/", "/studio", "/search", "/character"] },
  { href: "/episodes", label: "Batch & Queue", icon: ListVideo, match: ["/episodes", "/processing"] },
  { href: "/videos", label: "Media Library", icon: Film, match: ["/videos", "/images", "/timeline", "/reports"] },
  { href: "/publishing", label: "Publish", icon: Share2, match: ["/publishing"] },
];

export function Sidebar() {
  const pathname = usePathname();

  return (
    <aside className="w-full md:w-60 shrink-0 border-b md:border-b-0 md:border-r border-slate-800/80 bg-slate-950/75 backdrop-blur-md p-4 flex flex-col justify-between gap-4">
      <div>
        <Link href="/" className="flex items-center gap-2.5 px-2 mb-4 md:mb-6">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-sky-400 to-emerald-400 text-slate-950 font-black text-sm">
            SH
          </div>
          <div>
            <div className="text-sm font-bold tracking-tight text-white">
              SceneHunter AI
            </div>
            <div className="text-[11px] text-slate-400">
              Fast Media Studio
            </div>
          </div>
        </Link>

        <nav className="flex md:flex-col gap-1 overflow-x-auto pb-1 md:pb-0">
          {NAV_ITEMS.map((item) => {
            const active = item.match.includes(pathname);
            const Icon = item.icon;
            return (
              <Link
                key={item.href}
                href={item.href}
                className={`flex items-center gap-2.5 whitespace-nowrap rounded-xl px-3 py-2.5 text-sm font-medium transition ${
                  active
                    ? "bg-sky-500/15 text-sky-300 border border-sky-500/30 shadow-sm"
                    : "text-slate-300 hover:bg-slate-900/90 hover:text-white border border-transparent"
                }`}
              >
                <Icon className="h-4 w-4 shrink-0" />
                <span>{item.label}</span>
              </Link>
            );
          })}
        </nav>
      </div>

      <div className="hidden md:flex flex-col gap-2">
        <Link
          href="/settings"
          className={`flex items-center gap-2.5 rounded-xl px-3 py-2 text-xs font-medium transition ${
            pathname === "/settings"
              ? "bg-slate-800 text-white"
              : "text-slate-400 hover:bg-slate-900 hover:text-slate-200"
          }`}
        >
          <Settings className="h-3.5 w-3.5" />
          <span>Settings &amp; API Keys</span>
        </Link>
        <div className="rounded-xl border border-slate-800/80 bg-slate-900/50 p-2.5 text-[11px] leading-relaxed text-slate-400">
          Authorized sources only. Respect copyright &amp; platform terms.
        </div>
      </div>
    </aside>
  );
}
