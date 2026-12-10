"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { ChevronRight, Menu, Moon, Search, Settings, Sun } from "lucide-react";
import { useTheme } from "@/components/ThemeProvider";
import { useLiveStudio } from "@/components/LiveStudioContext";
import { NotificationCenter } from "./NotificationCenter";
import { NAV_GROUPS } from "./AppSidebar";

interface AppHeaderProps {
  onOpenMobileMenu: () => void;
  onOpenGlobalSearch: () => void;
}

export function AppHeader({
  onOpenMobileMenu,
  onOpenGlobalSearch,
}: AppHeaderProps) {
  const pathname = usePathname();
  const { theme, toggleTheme } = useTheme();
  const { activeProject, setActiveProject, snapshot, wsConnected, backendOnline } =
    useLiveStudio();

  const isRunning = snapshot?.active_item?.status === "processing";

  let breadcrumbGroup = "Workspace";
  let breadcrumbPage = "Studio";
  for (const g of NAV_GROUPS) {
    const found = g.items.find(
      (item) =>
        item.match.includes(pathname) ||
        (item.href !== "/" && pathname.startsWith(`${item.href}/`))
    );
    if (found) {
      breadcrumbGroup =
        g.title.charAt(0) + g.title.slice(1).toLowerCase();
      breadcrumbPage = found.label;
      break;
    }
  }

  return (
    <header className="sticky top-0 z-30 flex h-14 items-center justify-between gap-3 border-b border-[var(--border)] bg-[var(--header)]/90 backdrop-blur-md px-4 sm:px-6">
      <div className="flex items-center gap-3 min-w-0">
        <button
          type="button"
          onClick={onOpenMobileMenu}
          className="inline-flex lg:hidden h-8 w-8 items-center justify-center rounded-lg border border-[var(--border)] bg-[var(--surface)] text-[var(--muted)] hover:text-[var(--text)]"
          aria-label="Open menu"
        >
          <Menu className="h-4 w-4" />
        </button>

        {/* Quiet Breadcrumb */}
        <nav
          aria-label="Breadcrumb"
          className="hidden xl:flex items-center gap-1.5 text-xs text-[var(--muted)] shrink-0"
        >
          <span>{breadcrumbGroup}</span>
          <ChevronRight className="h-3.5 w-3.5 opacity-60" />
          <span className="font-medium text-[var(--text)]">{breadcrumbPage}</span>
        </nav>

        <div className="hidden xl:block h-4 w-px bg-[var(--border)]" />

        {/* Project / Show selector */}
        <input
          value={activeProject}
          onChange={(e) => setActiveProject(e.target.value)}
          aria-label="Current Show or Project"
          title="Active show / project name"
          className="hidden sm:block h-8 w-44 md:w-56 truncate rounded-lg border border-[var(--border)] bg-[var(--surface-2)] px-2.5 text-xs font-medium text-[var(--text)] focus:border-[var(--primary)] focus:bg-[var(--surface)] focus:outline-none transition"
        />

        {/* Global Search */}
        <button
          type="button"
          onClick={onOpenGlobalSearch}
          className="flex h-8 items-center gap-2 rounded-lg border border-[var(--border)] bg-[var(--surface-2)] px-3 text-xs text-[var(--text-secondary)] hover:text-[var(--text)] hover:border-[var(--primary)]/50 transition duration-150"
        >
          <Search className="h-3.5 w-3.5 shrink-0" />
          <span className="hidden md:inline">Search episodes, clips, characters...</span>
          <span className="md:hidden">Search...</span>
          <kbd className="hidden sm:inline rounded border border-[var(--border)] bg-[var(--surface)] px-1.5 py-0.5 text-[10px] font-mono text-[var(--muted)]">
            Ctrl+K
          </kbd>
        </button>
      </div>

      <div className="flex items-center gap-2 shrink-0">
        <Link
          href="/processing"
          className="hidden md:inline-flex h-8 items-center gap-2 rounded-lg border border-[var(--border)] bg-[var(--surface)] px-2.5 text-xs hover:bg-[var(--elevated)] transition duration-150"
        >
          <span
            className={`h-2 w-2 rounded-full ${
              !backendOnline
                ? "bg-[var(--error)]"
                : isRunning
                  ? "bg-[var(--primary)] animate-pulse"
                  : wsConnected
                    ? "bg-[var(--success)]"
                    : "bg-[var(--warning)]"
            }`}
          />
          <span className="text-[var(--text-secondary)] tabular-nums">
            {!backendOnline
              ? "Offline"
              : isRunning
                ? `Ep ${snapshot?.current_episode ?? ""} · ${snapshot?.active_item?.progress_pct ?? 0}%`
                : snapshot?.queue_state === "paused"
                  ? "Paused"
                  : wsConnected
                    ? "Ready"
                    : "Polling"}
          </span>
        </Link>

        <NotificationCenter />

        <button
          type="button"
          onClick={toggleTheme}
          className="flex h-8 w-8 items-center justify-center rounded-lg border border-[var(--border)] bg-[var(--surface)] text-[var(--text-secondary)] hover:text-[var(--text)] hover:bg-[var(--elevated)] transition duration-150"
          title={theme === "light" ? "Switch to Dark theme" : "Switch to Light theme"}
          aria-label="Toggle theme"
        >
          {theme === "light" ? <Moon className="h-4 w-4" /> : <Sun className="h-4 w-4" />}
        </button>

        <Link
          href="/settings"
          className="flex h-8 w-8 items-center justify-center rounded-lg border border-[var(--border)] bg-[var(--surface)] text-[var(--text-secondary)] hover:text-[var(--text)] hover:bg-[var(--elevated)] transition duration-150"
          title="Settings (Ctrl+,)"
          aria-label="Settings"
        >
          <Settings className="h-4 w-4" />
        </Link>
      </div>
    </header>
  );
}
