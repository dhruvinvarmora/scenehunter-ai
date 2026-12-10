"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Activity,
  ChevronLeft,
  ChevronRight,
  Clapperboard,
  Clock,
  Cloud,
  Cpu,
  FileText,
  Film,
  LayoutDashboard,
  ListVideo,
  Scissors,
  Settings,
  Share2,
  Users,
} from "lucide-react";
import { useLiveStudio } from "@/components/LiveStudioContext";
import { BrandLogo } from "@/components/ui/BrandLogo";

interface AppSidebarProps {
  collapsed: boolean;
  onToggleCollapse: () => void;
  mobileOpen: boolean;
  onCloseMobile: () => void;
}

export const NAV_GROUPS = [
  {
    title: "WORKSPACE",
    items: [
      { href: "/", label: "Studio", icon: Clapperboard, match: ["/", "/studio", "/search"] },
      { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard, match: ["/dashboard"] },
      { href: "/episodes", label: "Episodes", icon: ListVideo, match: ["/episodes"] },
      { href: "/processing", label: "Processing Queue", icon: Activity, match: ["/processing"] },
    ],
  },
  {
    title: "MEDIA",
    items: [
      { href: "/videos", label: "Media Library", icon: Film, match: ["/videos", "/images"] },
      { href: "/character", label: "Characters", icon: Users, match: ["/character"] },
      { href: "/timeline", label: "Timeline", icon: Clock, match: ["/timeline"] },
      { href: "/compilations", label: "Compilations", icon: Scissors, match: ["/compilations"] },
    ],
  },
  {
    title: "SYSTEM",
    items: [
      { href: "/device", label: "Device & Performance", icon: Cpu, match: ["/device"] },
      { href: "/drive", label: "Google Drive & Colab", icon: Cloud, match: ["/drive"] },
      { href: "/publishing", label: "Publishing", icon: Share2, match: ["/publishing"] },
      { href: "/logs", label: "Activity Logs", icon: FileText, match: ["/logs", "/reports"] },
      { href: "/settings", label: "Settings", icon: Settings, match: ["/settings"] },
    ],
  },
];

export function AppSidebar({
  collapsed,
  onToggleCollapse,
  mobileOpen,
  onCloseMobile,
}: AppSidebarProps) {
  const pathname = usePathname();
  const { snapshot, backendOnline, activeProject } = useLiveStudio();

  const isProcessing =
    snapshot?.active_item?.status === "processing" ||
    snapshot?.queue_state === "pausing";

  return (
    <>
      {mobileOpen && (
        <div
          className="fixed inset-0 z-40 bg-black/60 backdrop-blur-xs lg:hidden"
          onClick={onCloseMobile}
        />
      )}

      <aside
        className={`fixed inset-y-0 left-0 z-50 flex flex-col border-r border-[var(--border)] bg-[var(--sidebar)] transition-[width,transform] duration-200 lg:static ${
          collapsed ? "w-[72px]" : "w-[250px]"
        } ${mobileOpen ? "translate-x-0" : "-translate-x-full lg:translate-x-0"}`}
      >
        {/* Brand */}
        <div className="flex h-14 items-center justify-between border-b border-[var(--border)] px-3.5">
          <Link
            href="/"
            className="flex items-center min-w-0"
            onClick={onCloseMobile}
            title="SceneHunter AI Studio"
          >
            <BrandLogo compact={collapsed} subtitle={activeProject} />
          </Link>
        </div>

        {/* Navigation Groups */}
        <nav className="flex-1 overflow-y-auto px-2.5 py-3.5 space-y-5" aria-label="Main navigation">
          {NAV_GROUPS.map((group) => (
            <div key={group.title} className="space-y-0.5">
              {!collapsed ? (
                <div className="px-2.5 pb-1.5 text-[10px] font-semibold tracking-wider text-[var(--muted)]">
                  {group.title}
                </div>
              ) : (
                <div className="mx-3 my-1.5 h-px bg-[var(--border)]/60" />
              )}
              {group.items.map((item) => {
                const active =
                  item.match.includes(pathname) ||
                  (item.href !== "/" && pathname.startsWith(`${item.href}/`));
                const Icon = item.icon;
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    onClick={onCloseMobile}
                    title={collapsed ? item.label : undefined}
                    aria-current={active ? "page" : undefined}
                    className={`group relative flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-[13px] font-medium transition-colors duration-150 ${
                      active
                        ? "bg-[var(--soft-accent)] text-[var(--primary-deep)]"
                        : "text-[var(--text)] hover:bg-[var(--surface-2)]"
                    } ${collapsed ? "justify-center px-0" : ""}`}
                  >
                    {active && (
                      <span
                        aria-hidden="true"
                        className="absolute left-0 top-1.5 bottom-1.5 w-[3px] rounded-r-full bg-[var(--primary)]"
                      />
                    )}
                    <Icon
                      className={`h-4 w-4 shrink-0 transition-colors ${
                        active
                          ? "text-[var(--primary-deep)]"
                          : "text-[var(--text-secondary)] group-hover:text-[var(--text)]"
                      }`}
                    />
                    {!collapsed && <span className="truncate">{item.label}</span>}
                  </Link>
                );
              })}
            </div>
          ))}
        </nav>

        {/* Bottom Status & Collapse */}
        <div className="border-t border-[var(--border)] p-3 space-y-2.5 text-[11px]">
          {!collapsed && (
            <div className="rounded-lg border border-[var(--border)] bg-[var(--surface)] px-2.5 py-2 space-y-1">
              <div className="flex items-center justify-between">
                <span className="text-[var(--muted)]">Backend</span>
                <span className="inline-flex items-center gap-1.5 font-medium text-[var(--text)]">
                  <span
                    className={`h-1.5 w-1.5 rounded-full ${
                      backendOnline ? "bg-[var(--success)]" : "bg-[var(--error)]"
                    }`}
                  />
                  {backendOnline ? "Online" : "Offline"}
                </span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-[var(--muted)]">Automation</span>
                <span
                  className={`font-medium tabular-nums ${
                    isProcessing ? "text-[var(--primary)]" : "text-[var(--text-secondary)]"
                  }`}
                >
                  {isProcessing
                    ? `Ep ${snapshot?.current_episode ?? ""} (${snapshot?.active_item?.progress_pct ?? 0}%)`
                    : snapshot?.queue_state === "paused"
                      ? "Paused"
                      : "Idle"}
                </span>
              </div>
            </div>
          )}

          <div className="flex items-center justify-between px-1">
            {!collapsed && (
              <span className="font-mono text-[10px] text-[var(--muted)] tabular-nums">
                v2.0.0
              </span>
            )}
            <button
              type="button"
              onClick={onToggleCollapse}
              className={`hidden lg:inline-flex items-center justify-center rounded-lg border border-[var(--border)] bg-[var(--surface)] p-1.5 text-[var(--muted)] hover:text-[var(--text)] hover:bg-[var(--elevated)] transition duration-150 ${
                collapsed ? "mx-auto" : "ml-auto"
              }`}
              title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
              aria-label="Toggle sidebar"
            >
              {collapsed ? (
                <ChevronRight className="h-3.5 w-3.5" />
              ) : (
                <ChevronLeft className="h-3.5 w-3.5" />
              )}
            </button>
          </div>
        </div>
      </aside>
    </>
  );
}
