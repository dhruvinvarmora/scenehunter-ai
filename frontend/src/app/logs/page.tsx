"use client";

import { useEffect, useMemo, useState } from "react";
import { ChevronDown, ChevronRight, Copy, FileText, RefreshCw } from "lucide-react";
import { ActivityLog, apiFetch } from "@/lib/api";
import { EmptyState, FilterBar, PageHeader, StatusBadge, useToast } from "@/components/ui";

export default function ActivityLogsPage() {
  const { pushToast } = useToast();
  const [logs, setLogs] = useState<ActivityLog[]>([]);
  const [levelFilter, setLevelFilter] = useState<"all" | "info" | "success" | "warning" | "error">("all");
  const [search, setSearch] = useState("");
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  async function load() {
    const data = await apiFetch<ActivityLog[]>("/api/logs?limit=150");
    setLogs(data);
  }

  useEffect(() => {
    load().catch(() => {});
  }, []);

  const filtered = useMemo(() => {
    return logs.filter((l) => {
      if (levelFilter !== "all" && l.level !== levelFilter) return false;
      if (search.trim()) {
        const q = search.trim().toLowerCase();
        const hay = `${l.episode} ${l.character} ${l.description} ${l.details}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [logs, levelFilter, search]);

  function copyDiagnostics() {
    navigator.clipboard.writeText(JSON.stringify(filtered.slice(0, 50), null, 2));
    setCopied(true);
    pushToast({ kind: "success", title: "Diagnostics copied", description: "Latest 50 filtered log entries copied to clipboard." });
    setTimeout(() => setCopied(false), 1800);
  }

  return (
    <div className="space-y-5">
      <PageHeader
        breadcrumb="System / Diagnostics"
        title="Activity Logs"
        subtitle="Real-time execution history, warnings, compilation events, and error diagnostics."
        actions={
          <div className="flex gap-2">
            <button
              type="button"
              onClick={copyDiagnostics}
              className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--surface)] px-3 text-xs font-medium text-[var(--text)] hover:bg-[var(--elevated)]"
            >
              <Copy className="h-3.5 w-3.5" />
              {copied ? "Copied!" : "Copy Diagnostics"}
            </button>
            <button
              type="button"
              onClick={load}
              className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--surface)] px-3 text-xs font-medium text-[var(--text)] hover:bg-[var(--elevated)]"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh
            </button>
          </div>
        }
      />

      <FilterBar
        search={search}
        onSearchChange={setSearch}
        searchPlaceholder="Search logs by episode, character, or message..."
      >
        <div className="flex flex-wrap gap-1">
          {(["all", "info", "success", "warning", "error"] as const).map((lvl) => (
            <button
              key={lvl}
              type="button"
              onClick={() => setLevelFilter(lvl)}
              className={`rounded-lg px-2.5 py-1.5 text-xs font-medium capitalize transition ${
                levelFilter === lvl
                  ? "bg-[var(--primary)] text-white"
                  : "border border-[var(--border)] bg-[var(--bg)] text-[var(--muted)]"
              }`}
            >
              {lvl}
            </button>
          ))}
        </div>
      </FilterBar>

      {filtered.length === 0 ? (
        <EmptyState
          icon={<FileText className="h-5 w-5" />}
          title="No Activity Logs"
          description="Logs will appear as episodes, compilations, and publishing actions run."
        />
      ) : (
        <div className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] divide-y divide-[var(--border)]">
          {filtered.map((log) => {
            const isOpen = expandedId === log.id;
            return (
              <div key={log.id} className="p-3.5 text-xs">
                <div
                  className="flex flex-wrap items-center justify-between gap-2 cursor-pointer"
                  onClick={() => setExpandedId(isOpen ? null : log.id)}
                >
                  <div className="flex items-center gap-2.5 min-w-0">
                    {log.details ? (
                      isOpen ? (
                        <ChevronDown className="h-3.5 w-3.5 text-[var(--muted)] shrink-0" />
                      ) : (
                        <ChevronRight className="h-3.5 w-3.5 text-[var(--muted)] shrink-0" />
                      )
                    ) : null}
                    <StatusBadge status={log.level} />
                    <span className="font-mono text-[var(--primary)]">{log.episode}</span>
                    {log.character && (
                      <span className="text-[var(--muted)]">&bull; {log.character}</span>
                    )}
                    {log.job_id !== null && (
                      <span className="font-mono text-[11px] text-[var(--muted)]">
                        Job #{log.job_id}
                      </span>
                    )}
                    <span className="truncate font-medium text-[var(--text)]">
                      {log.description}
                    </span>
                  </div>
                  <span className="font-mono text-[11px] text-[var(--muted)]">
                    {log.timestamp ? new Date(log.timestamp).toLocaleString() : "—"}
                  </span>
                </div>
                {isOpen && log.details && (
                  <pre className="mt-2.5 overflow-x-auto rounded-lg border border-[var(--border)] bg-[var(--bg)] p-3 font-mono text-[11px] text-[var(--muted)]">
                    {log.details}
                  </pre>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
