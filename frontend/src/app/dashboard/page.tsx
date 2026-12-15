"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import {
  Activity,
  Cloud,
  Film,
  HardDrive,
  Image as ImageIcon,
  ListVideo,
  Play,
  Sparkles,
  Users,
} from "lucide-react";
import {
  ActivityLog,
  apiFetch,
  Appearance,
  DownloadedVideo,
  mediaUrl,
  SystemInfo,
  VideoEpisode,
} from "@/lib/api";
import { useLiveStudio } from "@/components/LiveStudioContext";
import { PageHeader, ProgressIndicator, StatCard, StatusBadge } from "@/components/ui";

interface DashboardResponse {
  stats: {
    total_characters: number;
    total_episodes_scanned: number;
    total_clips_extracted: number;
    total_images_extracted?: number;
    total_compilations: number;
    total_queue_jobs: number;
  };
  recent_appearances: Appearance[];
}

export default function DashboardPage() {
  const { activeProject, snapshot, driveStatus } = useLiveStudio();
  const [dash, setDash] = useState<DashboardResponse | null>(null);
  const [videos, setVideos] = useState<VideoEpisode[]>([]);
  const [downloads, setDownloads] = useState<DownloadedVideo[]>([]);
  const [logs, setLogs] = useState<ActivityLog[]>([]);
  const [sysInfo, setSysInfo] = useState<SystemInfo | null>(null);

  useEffect(() => {
    apiFetch<DashboardResponse>("/api/dashboard").then(setDash).catch(() => {});
    apiFetch<VideoEpisode[]>("/api/videos").then(setVideos).catch(() => {});
    apiFetch<DownloadedVideo[]>("/api/youtube/downloads").then(setDownloads).catch(() => {});
    apiFetch<ActivityLog[]>("/api/logs?limit=8").then(setLogs).catch(() => {});
    apiFetch<SystemInfo>("/api/system/info").then(setSysInfo).catch(() => {});
  }, []);

  const stats = dash?.stats;
  const completedCount = snapshot?.completed_episodes ?? 0;
  const pendingCount = snapshot?.pending_episodes ?? 0;
  const failedCount = snapshot?.failed_episodes ?? 0;
  const totalQueueEps = snapshot?.total_episodes_queued ?? 0;
  const primaryCp = driveStatus?.checkpoints?.[0];

  // Real character appearance breakdown from scanned videos
  const charCounts = new Map<string, number>();
  for (const v of videos) {
    for (const cname of v.characters) {
      charCounts.set(cname, (charCounts.get(cname) || 0) + v.clips_count);
    }
  }
  const charBars = Array.from(charCounts.entries()).sort((a, b) => b[1] - a[1]);
  const maxCharClips = Math.max(1, ...charBars.map((c) => c[1]));

  const recentVideos = [...videos].slice(-8).reverse();
  const maxEpClips = Math.max(1, ...recentVideos.map((v) => v.clips_count));

  const freeGb = sysInfo ? (sysInfo.storage.free_bytes / 1024 ** 3).toFixed(1) : "—";
  const totalGb = sysInfo ? (sysInfo.storage.total_bytes / 1024 ** 3).toFixed(0) : "—";

  return (
    <div className="space-y-6">
      <PageHeader
        title="Dashboard"
        subtitle={`Operational overview for ${activeProject}`}
        badge={<StatusBadge status={snapshot?.queue_state || "running"} size="md" />}
        actions={
          <>
            <Link
              href="/"
              className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3.5 text-xs font-semibold text-white hover:opacity-90"
            >
              <Sparkles className="h-3.5 w-3.5" />
              Open Studio
            </Link>
            <Link
              href="/processing"
              className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--surface)] px-3.5 text-xs font-medium text-[var(--text)] hover:bg-[var(--elevated)]"
            >
              <Play className="h-3.5 w-3.5" />
              Queue Monitor
            </Link>
          </>
        }
      />

      {/* 8 Real KPI Cards */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3.5">
        <StatCard
          label="Total Episodes (Scanned / Queued)"
          value={`${stats?.total_episodes_scanned ?? 0} / ${totalQueueEps}`}
          tone="primary"
          icon={<ListVideo className="h-4 w-4" />}
        />
        <StatCard
          label="Queue Done / Pending / Failed"
          value={`${completedCount} / ${pendingCount} / ${failedCount}`}
          tone={failedCount > 0 ? "warning" : "success"}
          icon={<Activity className="h-4 w-4" />}
        />
        <StatCard
          label="Characters"
          value={stats?.total_characters ?? 0}
          icon={<Users className="h-4 w-4" />}
        />
        <StatCard
          label="Extracted Clips"
          value={snapshot?.clips_extracted ?? stats?.total_clips_extracted ?? 0}
          tone="primary"
          icon={<Film className="h-4 w-4" />}
        />
        <StatCard
          label="Extracted Screenshots"
          value={snapshot?.images_extracted ?? stats?.total_images_extracted ?? 0}
          tone="success"
          icon={<ImageIcon className="h-4 w-4" />}
        />
        <StatCard
          label="Downloaded MP4s"
          value={downloads.length}
          icon={<HardDrive className="h-4 w-4" />}
        />
        <StatCard
          label="Last Done / Next Pending"
          value={
            primaryCp
              ? `Ep ${primaryCp.last_completed_episode ?? "—"} → ${primaryCp.next_pending_episode ?? "—"}`
              : "—"
          }
          sublabel={primaryCp?.show_name || "No checkpoint yet"}
          icon={<Cloud className="h-4 w-4" />}
        />
        <StatCard
          label="Storage Free"
          value={sysInfo ? `${freeGb} GB` : "—"}
          sublabel={sysInfo ? `of ${totalGb} GB on ${sysInfo.storage.root}` : undefined}
          icon={<HardDrive className="h-4 w-4" />}
        />
      </div>

      {/* Live Processing Overview + Drive/Colab Sync */}
      <div className="grid lg:grid-cols-2 gap-5">
        <section className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-[var(--text)]">
              Live Pipeline Status
            </h2>
            <StatusBadge status={snapshot?.active_stage || "idle"} />
          </div>
          <div className="text-xs text-[var(--muted)]">
            {snapshot?.current_show
              ? `${snapshot.current_show} • Ep ${snapshot.current_episode ?? "—"} • ${snapshot.current_stage}`
              : "No active episode running right now."}
          </div>
          <ProgressIndicator
            value={snapshot?.processing_percentage ?? 0}
            label={
              snapshot?.avg_episode_sec
                ? `Avg ${(snapshot.avg_episode_sec / 60).toFixed(1)}m/ep${snapshot.eta_sec ? ` • ETA ${(snapshot.eta_sec / 60).toFixed(0)}m` : ""}`
                : "Queue Progress"
            }
          />
        </section>

        <section className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-[var(--text)]">
              Google Drive Synchronization
            </h2>
            <StatusBadge
              status={
                driveStatus?.connected
                  ? driveStatus.connection_verified
                    ? "linked"
                    : "warning"
                  : "offline"
              }
            />
          </div>
          <div className="text-xs text-[var(--text-secondary)] space-y-1.5">
            <div className="truncate">
              Account:{" "}
              <strong className="text-[var(--text)]">
                {driveStatus?.connected
                  ? driveStatus.account_email || "Connected"
                  : "Not connected"}
              </strong>
              {driveStatus?.destination_folder ? ` • Folder: ${driveStatus.destination_folder}` : ""}
            </div>
            {driveStatus?.active_upload && (
              <div className="text-[var(--primary-deep)] font-medium truncate">
                Uploading: {driveStatus.active_upload.filename} (Ep{" "}
                {driveStatus.active_upload.episode_number})
              </div>
            )}
            <div className="flex flex-wrap gap-3 font-mono tabular-nums">
              <span>Uploaded: {driveStatus?.uploads?.completed ?? 0}</span>
              <span>Pending: {driveStatus?.uploads?.pending ?? 0}</span>
              <span
                className={
                  (driveStatus?.uploads?.failed ?? 0) > 0 ? "text-[var(--error)]" : ""
                }
              >
                Failed: {driveStatus?.uploads?.failed ?? 0}
              </span>
            </div>
          </div>
          {(() => {
            const done = driveStatus?.uploads?.completed ?? 0;
            const total =
              done +
              (driveStatus?.uploads?.pending ?? 0) +
              (driveStatus?.uploads?.active ?? 0) +
              (driveStatus?.uploads?.failed ?? 0);
            const pct = total > 0 ? Math.round((done / total) * 100) : 0;
            return (
              <ProgressIndicator
                value={pct}
                label={
                  driveStatus?.last_sync_at
                    ? `Last sync: ${new Date(driveStatus.last_sync_at).toLocaleTimeString()}`
                    : "Drive Upload Progress"
                }
              />
            );
          })()}
          <Link
            href="/drive"
            className="inline-block text-xs font-medium text-[var(--primary-deep)] hover:underline"
          >
            Open Google Drive Center &rarr;
          </Link>
        </section>
      </div>

      {/* Charts: Episode Extracted Media & Character Appearance Stats */}
      <div className="grid lg:grid-cols-2 gap-5">
        <section className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-5 space-y-4">
          <h2 className="text-sm font-semibold text-[var(--text)]">
            Extracted Clips per Scanned Episode
          </h2>
          {recentVideos.length === 0 ? (
            <div className="text-xs text-[var(--muted)] py-6 text-center">
              No episodes scanned yet.
            </div>
          ) : (
            <div className="space-y-2.5">
              {recentVideos.map((v) => (
                <div key={v.id} className="space-y-1 text-xs">
                  <div className="flex justify-between">
                    <span className="truncate text-[var(--text)]">
                      Ep {Number(v.episode_number) || v.episode_number} — {v.episode_title}
                    </span>
                    <span className="font-mono text-[var(--muted)] shrink-0 ml-2">
                      {v.clips_count} clips / {v.screenshots_count} imgs
                    </span>
                  </div>
                  <div className="h-2 rounded-full bg-[var(--elevated)] overflow-hidden">
                    <div
                      className="h-full bg-[var(--primary)]"
                      style={{ width: `${Math.max(4, (v.clips_count / maxEpClips) * 100)}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>

        <section className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-5 space-y-4">
          <h2 className="text-sm font-semibold text-[var(--text)]">
            Character Appearance Statistics
          </h2>
          {charBars.length === 0 ? (
            <div className="text-xs text-[var(--muted)] py-6 text-center">
              No character matches recorded yet.
            </div>
          ) : (
            <div className="space-y-2.5">
              {charBars.map(([name, count]) => (
                <div key={name} className="space-y-1 text-xs">
                  <div className="flex justify-between">
                    <span className="font-medium text-[var(--text)]">{name}</span>
                    <span className="font-mono text-[var(--success)]">{count} clips</span>
                  </div>
                  <div className="h-2 rounded-full bg-[var(--elevated)] overflow-hidden">
                    <div
                      className="h-full bg-[var(--success)]"
                      style={{ width: `${Math.max(4, (count / maxCharClips) * 100)}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>

      {/* Recent Activity */}
      <section className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-5 space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold text-[var(--text)]">Recent Activity</h2>
          <Link href="/logs" className="text-xs text-[var(--primary)] hover:underline">
            View All Logs &rarr;
          </Link>
        </div>
        {logs.length === 0 ? (
          <div className="text-xs text-[var(--muted)] py-4">No activity recorded yet.</div>
        ) : (
          <div className="divide-y divide-[var(--border)] text-xs">
            {logs.map((l) => (
              <div key={l.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
                <div className="flex items-center gap-2.5 min-w-0">
                  <StatusBadge status={l.level} />
                  <span className="truncate text-[var(--text)]">{l.description}</span>
                </div>
                <span className="font-mono text-[11px] text-[var(--muted)]">
                  {l.timestamp ? new Date(l.timestamp).toLocaleString() : "—"}
                </span>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
