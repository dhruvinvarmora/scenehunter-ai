"use client";

import { useEffect, useState } from "react";
import { Cloud, FolderOpen, HardDrive, RefreshCw } from "lucide-react";
import { apiFetch, DriveStatus, SystemInfo } from "@/lib/api";
import { EmptyState, PageHeader, StatCard, StatusBadge } from "@/components/ui";

export default function DriveColabCenterPage() {
  const [drive, setDrive] = useState<DriveStatus | null>(null);
  const [sysInfo, setSysInfo] = useState<SystemInfo | null>(null);
  const [loading, setLoading] = useState(true);

  async function load() {
    setLoading(true);
    try {
      const [d, s] = await Promise.all([
        apiFetch<DriveStatus>("/api/drive/status"),
        apiFetch<SystemInfo>("/api/system/info"),
      ]);
      setDrive(d);
      setSysInfo(s);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load().catch(() => {});
  }, []);

  const totalCompleted =
    drive?.checkpoints.reduce((acc, c) => acc + c.completed_count, 0) ?? 0;
  const totalFailed =
    drive?.checkpoints.reduce((acc, c) => acc + c.failed_count, 0) ?? 0;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Google Drive & Colab Center"
        subtitle="Unified checkpoint synchronization between Local PC and Google Colab on your shared 5 TB Google Drive."
        badge={
          <StatusBadge
            status={drive?.is_shared_drive ? "linked" : "local"}
            size="md"
          />
        }
        actions={
          <button
            type="button"
            onClick={load}
            className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--surface)] px-3 text-xs font-medium text-[var(--text)] hover:bg-[var(--elevated)]"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </button>
        }
      />

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard
          label="Connection State"
          value={drive?.is_shared_drive ? "Linked" : "Local"}
          sublabel={drive?.shared_root}
          icon={<Cloud className="h-4 w-4" />}
          tone={drive?.is_shared_drive ? "success" : "warning"}
        />
        <StatCard
          label="Checkpointed Done"
          value={totalCompleted}
          icon={<FolderOpen className="h-4 w-4" />}
          tone="primary"
        />
        <StatCard
          label="Failed Checkpoints"
          value={totalFailed}
          tone={totalFailed > 0 ? "error" : "default"}
        />
        <StatCard
          label="Drive Volume Free"
          value={
            sysInfo
              ? `${(sysInfo.storage.free_bytes / 1024 ** 3).toFixed(1)} GB`
              : "—"
          }
          sublabel={
            sysInfo
              ? `of ${(sysInfo.storage.total_bytes / 1024 ** 3).toFixed(0)} GB`
              : undefined
          }
          icon={<HardDrive className="h-4 w-4" />}
        />
      </div>

      {/* Paths Card */}
      {drive && (
        <section className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-5 space-y-2.5 text-xs">
          <h2 className="text-sm font-semibold text-[var(--text)]">
            Shared Paths &amp; Execution Mode
          </h2>
          <div className="grid sm:grid-cols-2 gap-3">
            <div className="rounded-xl border border-[var(--border)] bg-[var(--bg)] p-3">
              <div className="text-[11px] text-[var(--muted)]">Shared Root</div>
              <code className="text-[var(--primary)] break-all">{drive.shared_root}</code>
            </div>
            <div className="rounded-xl border border-[var(--border)] bg-[var(--bg)] p-3">
              <div className="text-[11px] text-[var(--muted)]">Shared SQLite DB</div>
              <code className="text-[var(--text)] break-all">{drive.db_path}</code>
            </div>
            <div className="rounded-xl border border-[var(--border)] bg-[var(--bg)] p-3">
              <div className="text-[11px] text-[var(--muted)]">Shared Library Output</div>
              <code className="text-[var(--text)] break-all">{drive.library_dir}</code>
            </div>
            <div className="rounded-xl border border-[var(--border)] bg-[var(--bg)] p-3">
              <div className="text-[11px] text-[var(--muted)]">Drive Inbox Folder</div>
              <code className="text-[var(--text)] break-all">{drive.inbox_dir}</code>
            </div>
          </div>
        </section>
      )}

      {/* Checkpoints */}
      <section className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-5 space-y-4">
        <h2 className="text-sm font-semibold text-[var(--text)]">
          Shared Episode Checkpoints (Colab &amp; Local)
        </h2>
        {!drive?.checkpoints.length ? (
          <EmptyState
            icon={<Cloud className="h-5 w-5" />}
            title="No Checkpoints Yet"
            description="Run run_local_drive_worker.bat or colab_drive_worker.ipynb to create a persistent episode checkpoint."
          />
        ) : (
          <div className="space-y-3">
            {drive.checkpoints.map((cp) => (
              <div
                key={cp.file}
                className="rounded-xl border border-[var(--border)] bg-[var(--bg)] p-4 flex flex-wrap items-center justify-between gap-4 text-xs"
              >
                <div className="space-y-1">
                  <div className="font-semibold text-sm text-[var(--text)]">
                    {cp.show_name} &bull; {cp.character_slug}
                  </div>
                  <div className="text-[var(--muted)]">
                    File: <code>{cp.file}</code> &bull; Updated:{" "}
                    {cp.updated_at ? new Date(cp.updated_at).toLocaleString() : "—"}
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-4 font-mono">
                  <div className="text-center">
                    <div className="text-base font-bold text-[var(--success)]">
                      Ep {cp.last_completed_episode ?? "—"}
                    </div>
                    <div className="text-[10px] text-[var(--muted)]">Last Done</div>
                  </div>
                  <div className="text-center">
                    <div className="text-base font-bold text-[var(--primary)]">
                      Ep {cp.next_pending_episode ?? "—"}
                    </div>
                    <div className="text-[10px] text-[var(--muted)]">Next Pending</div>
                  </div>
                  <div className="text-center">
                    <div className="text-base font-bold text-[var(--text)]">
                      {cp.completed_count}
                    </div>
                    <div className="text-[10px] text-[var(--muted)]">Completed</div>
                  </div>
                  <div className="text-center">
                    <div className="text-base font-bold text-[var(--error)]">
                      {cp.failed_count}
                    </div>
                    <div className="text-[10px] text-[var(--muted)]">Failed</div>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
